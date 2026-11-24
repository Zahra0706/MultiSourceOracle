"""Run: python -m oracle_service.approval_cli {keygen,inspect,approve,verify} ..."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from .approve import generate_keypair, sign_approval, verify_approval
from .evidence import evidence_hash, load_package
from .validate import validate_oracle_package


def main() -> None:
    parser = argparse.ArgumentParser(description="MultiSourceOracle phase-2 local audit and sign-off")
    subs = parser.add_subparsers(dest="cmd", required=True)
    keygen = subs.add_parser("keygen", help="Generate local demo Ed25519 signing keys")
    keygen.add_argument("--private", required=True)
    keygen.add_argument("--public", required=True)
    inspect = subs.add_parser("inspect", help="Validate and hash an existing NLP package")
    inspect.add_argument("--package", required=True)
    approve = subs.add_parser("approve", help="Sign ONLY a valid LIVE oracle candidate")
    approve.add_argument("--package", required=True)
    approve.add_argument("--private", required=True)
    approve.add_argument("--approver", required=True)
    approve.add_argument("--output", required=True)
    verify = subs.add_parser("verify", help="Check signed approval against exact current package")
    verify.add_argument("--package", required=True)
    verify.add_argument("--public", required=True)
    verify.add_argument("--approval", required=True)
    args = parser.parse_args()
    if args.cmd == "keygen":
        generate_keypair(args.private, args.public)
        print("Created signing keys; keep the private key outside your repository.")
    elif args.cmd == "inspect":
        package = load_package(args.package)
        valid, reason, candidate = validate_oracle_package(package)
        print(json.dumps({"event_id": package.get("usgs_reference", {}).get("event_id"),
            "mode": package.get("mode"), "evidence_hash": evidence_hash(package),
            "eligible_for_review": valid, "reason": reason, "candidate": candidate}, indent=2))
    elif args.cmd == "approve":
        package = load_package(args.package)
        record = sign_approval(package, args.private, args.approver)
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as f:  # no overwrite
            json.dump(record, f, indent=2, ensure_ascii=False)
        print("Signed local review approval:", output)
    elif args.cmd == "verify":
        package = load_package(args.package)
        with Path(args.approval).open("r", encoding="utf-8") as f:
            record = json.load(f)
        ok, reason = verify_approval(package, record, args.public)
        print("Approval verification:", ok, "|", reason)
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
