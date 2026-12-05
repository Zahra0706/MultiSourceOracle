"""Payment guardrails: isolated tests, no RPC or real transactions."""
import json
from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from web3 import Web3
from oracle_service import relief_bridge as b

ADMIN = '0x' + '1'*40
RECIPIENT = '0x' + '2'*40
ORACLE = '0x' + '3'*40
RELIEF = '0x' + '4'*40
PAYOUT = 10**16
NOW = 1700000000

@pytest.fixture
def ctx(monkeypatch, tmp_path):
    monkeypatch.setattr(b.time, 'time', lambda: NOW)
    monkeypatch.setattr(b, '_PENDING_PREVIEWS', {})
    w = MagicMock()
    w.provider.endpoint_uri = b.LOCAL_RPC
    w.is_connected.return_value = True
    w.eth.chain_id = 31337
    w.eth.block_number = 5
    w.eth.get_block.return_value.hash = bytes.fromhex('ab'*32)
    w.to_checksum_address.side_effect = Web3.to_checksum_address
    w.keccak.side_effect = Web3.keccak
    w.to_hex.side_effect = Web3.to_hex
    w.from_wei.side_effect = Web3.from_wei
    r = MagicMock()
    r.address = RELIEF
    r.functions.earthquakeOracle().call.return_value = ORACLE
    r.functions.administrator().call.return_value = ADMIN
    r.functions.triggerMagnitudeX10().call.return_value = 65
    r.functions.payoutWei().call.return_value = PAYOUT
    r.functions.paidEvents().call.side_effect = [False, True]
    p = dict(preview_id='test-preview', chain_id=31337, rpc=b.LOCAL_RPC,
             genesis_hash='ab'*32, snapshot_block_number=5,
             snapshot_block_hash='ab'*32, oracle_address=ORACLE,
             relief_address=RELIEF, administrator=ADMIN, event_id='test-event',
             evidence_hash='0x'+'cd'*32, magnitude_x10=70, confidence_bps=9000,
             independent_publishers=3, trigger_magnitude_x10=65,
             recipient=RECIPIENT, payout_wei=PAYOUT, estimated_gas=72000,
             estimated_fee_wei=72000*10**9, created_at=NOW, expires_at=NOW+300)
    preview = dict(payload=p, preview_hash=b.compute_preview_hash(p))
    assert set(p) == b.PREVIEW_FIELDS
    monkeypatch.setattr(b, 'validate_relief_deployment', MagicMock(return_value=r))
    monkeypatch.setattr(b, 'authenticate_relief_admin', lambda password: password == 'test-only')
    fresh = MagicMock(return_value=dict(p))
    monkeypatch.setattr(b, 'dry_run_disbursement', fresh)
    path = tmp_path/'local_relief_deployment.json'
    (tmp_path/'local_oracle_deployment.json').write_text(json.dumps(dict(chain_id=31337, oracle_address=ORACLE)))
    f = r.functions.disburse.return_value
    f.estimate_gas.return_value = 72000
    f.transact.return_value = bytes.fromhex('ef'*32)
    w.eth.gas_price = 10**9
    w.eth.get_balance.side_effect = [10**18, 10**22, 10**18, 10**18-PAYOUT, 10**22+PAYOUT]
    receipt = dict(status=1, to=RELIEF, gasUsed=72000, effectiveGasPrice=10**9, blockNumber=6)
    w.eth.wait_for_transaction_receipt.return_value = receipt
    logs = [dict(address=RELIEF, args=dict(eventId=p['event_id'], recipient=RECIPIENT, amount=PAYOUT))]
    r.events.ReliefPaid().process_receipt.return_value = logs
    b.register_payment_preview(preview)
    yield w, r, preview, f, path, fresh, receipt, logs


def execute(ctx, **overrides):
    w, _, p, _, path, *_ = ctx
    args = dict(w3=w, preview=p, trusted_preview_hash=p['preview_hash'],
                package_path='package.json', approval_path='approval.json',
                trusted_public_key='public.pem', administrator_password='test-only',
                confirmed_event_id='test-event', confirmation=True, deployment_path=path)
    args.update(overrides)
    return b.execute_relief_payment(**args)


def test_preview_valid(ctx):
    w, _, p, f, path, *_ = ctx
    assert b.validate_payment_preview(w,p,p['preview_hash'],path)['preview_valid']
    f.transact.assert_not_called()

@pytest.mark.parametrize('field,value', [('payout_wei',1),('recipient',ADMIN)])
def test_preview_tampered(ctx, field, value):
    w, _, p, f, path, *_ = ctx
    p['payload'][field] = value
    with pytest.raises(b.ReliefRejected, match='integrity'):
        b.validate_payment_preview(w,p,p['preview_hash'],path)
    f.transact.assert_not_called()


def test_rehashed_preview(ctx):
    w, _, p, f, path, *_ = ctx
    trusted = p['preview_hash']
    p['payload']['payout_wei'] = 1
    p['preview_hash'] = b.compute_preview_hash(p['payload'])
    with pytest.raises(b.ReliefRejected, match='trusted reference'):
        b.validate_payment_preview(w,p,trusted,path)
    with pytest.raises(b.ReliefRejected, match='server reference'):
        execute(ctx)
    f.transact.assert_not_called()


def test_expired(ctx, monkeypatch):
    monkeypatch.setattr(b.time,'time',lambda: NOW+300)
    with pytest.raises(b.ReliefRejected, match='expired'):
        execute(ctx)
    ctx[3].transact.assert_not_called()

@pytest.mark.parametrize('field,value,reason', [
    ('confirmation',False,'Explicit payment confirmation'),
    ('administrator_password','wrong','authentication failed'),
    ('confirmed_event_id','wrong-event','Event confirmation'),
])
def test_confirmation_guards(ctx, field, value, reason):
    with pytest.raises(b.ReliefRejected, match=reason):
        execute(ctx, **{field:value})
    ctx[3].transact.assert_not_called()


def test_wrong_chain(ctx):
    ctx[0].eth.chain_id = 1
    with pytest.raises(b.ReliefRejected, match='network mismatch'):
        execute(ctx)
    ctx[3].transact.assert_not_called()


def test_wrong_rpc(ctx):
    ctx[0].provider.endpoint_uri = 'http://example.invalid'
    with pytest.raises(b.ReliefRejected, match='Invalid RPC'):
        execute(ctx)
    ctx[3].transact.assert_not_called()


def test_consumed_preview(ctx):
    b.consume_payment_preview(ctx[2]['payload']['preview_id'])
    with pytest.raises(b.ReliefRejected, match='already used'):
        execute(ctx)
    ctx[3].transact.assert_not_called()


def test_changed_payment(ctx):
    ctx[5].return_value['payout_wei'] = 1
    with pytest.raises(b.ReliefRejected, match='parameters changed'):
        execute(ctx)
    ctx[3].transact.assert_not_called()


def test_already_paid_before_send(ctx):
    ctx[1].functions.paidEvents().call.side_effect = [True]
    with pytest.raises(b.ReliefRejected, match='already paid'):
        execute(ctx)
    ctx[3].transact.assert_not_called()


def test_success_and_no_replay(ctx):
    result = execute(ctx)
    assert result['verified'] is True
    assert result['paid_events'] is True
    assert result['receipt_status'] == 1
    assert result['payout_wei'] == PAYOUT
    assert result['recipient_balance_increase_wei'] == PAYOUT
    assert result['contract_balance_after_wei'] == 10**18-PAYOUT
    with pytest.raises(b.ReliefRejected, match='already used'):
        execute(ctx)
    ctx[3].transact.assert_called_once()


def test_failed_receipt(ctx):
    ctx[6]['status'] = 0
    with pytest.raises(b.ReliefRejected, match='reverted'):
        execute(ctx)
    ctx[3].transact.assert_called_once()


def test_missing_payment_log(ctx):
    ctx[7].clear()
    with pytest.raises(b.ReliefRejected, match='exactly one ReliefPaid'):
        execute(ctx)
    ctx[3].transact.assert_called_once()


def test_wrong_payment_log(ctx):
    ctx[7][0]['args']['amount'] = 1
    with pytest.raises(b.ReliefRejected, match='does not match'):
        execute(ctx)
    ctx[3].transact.assert_called_once()


def test_paid_state_not_updated(ctx):
    ctx[1].functions.paidEvents().call.side_effect = [False, False]
    with pytest.raises(b.ReliefRejected, match='state verification failed'):
        execute(ctx)
    ctx[3].transact.assert_called_once()


def test_receipt_timeout_no_retry(ctx):
    ctx[0].eth.wait_for_transaction_receipt.side_effect = TimeoutError()
    with pytest.raises(b.ReliefRejected, match='Receipt unavailable'):
        execute(ctx)
    with pytest.raises(b.ReliefRejected, match='already used'):
        execute(ctx)
    ctx[3].transact.assert_called_once()
