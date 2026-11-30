"""Offline security and workflow tests for the local Oracle submission UI.

No Streamlit server, signer, Hardhat node, or Web3 package is required here.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "web" / "components" / "oracle_submission.py"


def load_ui_module():
    originals = {}
    names = [
        "streamlit", "oracle_service", "oracle_service.bridge", "oracle_service.evidence",
        "web", "web.components", "web.components.human_approval",
        "scripts", "scripts.verify_onchain_oracle",
    ]
    for name in names:
        originals[name] = sys.modules.get(name)
        sys.modules[name] = types.ModuleType(name)
    try:
        bridge = sys.modules["oracle_service.bridge"]
        bridge.BridgeRejected = type("BridgeRejected", (ValueError,), {})
        bridge.check_onchain = MagicMock()
        bridge.find_artifact = MagicMock()
        bridge.get_contract = MagicMock()
        bridge.send_local_transaction = MagicMock()
        bridge.verify_for_submission = MagicMock()
        sys.modules["oracle_service.evidence"].evidence_hash = MagicMock()
        sys.modules["oracle_service.evidence"].load_package = MagicMock()
        human = sys.modules["web.components.human_approval"]
        human._authenticated = MagicMock()
        human._check_password = MagicMock()
        human._config = MagicMock()
        sys.modules["scripts.verify_onchain_oracle"].compare_record = MagicMock()
        spec = importlib.util.spec_from_file_location("_mso_submission_test", MODULE_PATH)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        del sys.modules[spec.name]
        return module
    finally:
        for name, old in originals.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old


class OracleSubmissionUiTests(unittest.TestCase):
    def setUp(self):
        self.ui = load_ui_module()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.folder = self.root / "outputs" / "events" / "eq001"
        self.folder.mkdir(parents=True)
        (self.folder / "oracle_package.json").write_text("{}")

    def tearDown(self):
        self.temp.cleanup()

    def test_package_path_must_be_in_outputs_events(self):
        self.assertEqual(self.ui._safe_package_path(self.root, self.folder), self.folder / "oracle_package.json")
        outside = self.root / "notebooks" / "events" / "eq001"
        outside.mkdir(parents=True)
        (outside / "oracle_package.json").write_text("{}")
        with self.assertRaises(self.ui.SubmissionBlocked):
            self.ui._safe_package_path(self.root, outside)

    def test_deployment_rejects_nonlocal_chain(self):
        record = self.root / "outputs" / "local_oracle_deployment.json"
        record.write_text(json.dumps({"chain_id": 1, "oracle_address": "0xabc"}))
        with self.assertRaises(self.ui.SubmissionBlocked):
            self.ui._get_deployment(self.root)
        record.write_text(json.dumps({"chain_id": 31337, "oracle_address": "0xabc"}))
        self.assertEqual(self.ui._get_deployment(self.root)["oracle_address"], "0xabc")

    def test_dry_run_requires_unlocked_operator(self):
        w3 = MagicMock()
        w3.to_checksum_address.side_effect = lambda address: address.lower()
        w3.eth.accounts = ["0xabc"]
        contract = MagicMock()
        candidate = {"event_id": "eq001", "magnitude_x10": 70,
                     "confidence_bps": 8875, "independent_publishers": 3,
                     "evidence_hash": "0x" + "11" * 32}
        ctx = self.ui.SubmissionContext(self.folder / "oracle_package.json", self.folder,
                                        candidate, w3, contract, "genesis")
        with patch.object(self.ui, "check_onchain", return_value={"operator": "0xdef"}):
            with self.assertRaises(self.ui.SubmissionBlocked):
                self.ui.dry_run(ctx)
        with patch.object(self.ui, "check_onchain", return_value={"operator": "0xabc"}):
            contract.functions.submitEarthquake.return_value.estimate_gas.return_value = 52000
            self.assertEqual(self.ui.dry_run(ctx)["estimated_gas"], 52000)

    def test_existing_record_prevents_double_submission(self):
        w3 = MagicMock()
        contract = MagicMock()
        contract.address = "0xabc"
        w3.eth.chain_id = 31337
        record = (70, 8875, 3, b"\x11" * 32, 1, True)
        contract.functions.getEvent.return_value.call.return_value = record
        candidate = {"event_id": "eq001"}
        ctx = self.ui.SubmissionContext(self.folder / "oracle_package.json", self.folder,
                                        candidate, w3, contract, "genesis")
        compare = MagicMock(return_value={"verified": True, "exists": True})
        with patch.dict(sys.modules, {"scripts": types.ModuleType("scripts"),
                                      "scripts.verify_onchain_oracle": types.SimpleNamespace(compare_record=compare)}):
            result = self.ui.read_onchain(ctx)
        self.assertTrue(result["verified"])
        compare.assert_called_once_with(record, candidate)

    def test_receipt_is_not_overwritten(self):
        ctx = self.ui.SubmissionContext(self.folder / "oracle_package.json", self.folder,
                                        {"event_id": "eq001"}, None, None, "genesis")
        out = self.ui._write_receipt(ctx, {"status": "CONFIRMED"}, {"verified": True})
        self.assertTrue(out.is_file())
        with self.assertRaises(FileExistsError):
            self.ui._write_receipt(ctx, {}, {})


if __name__ == "__main__":
    unittest.main()
