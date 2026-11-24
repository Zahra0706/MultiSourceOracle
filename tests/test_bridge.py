from copy import deepcopy
from pathlib import Path

import pytest
from oracle_service.approve import generate_keypair, sign_approval
from oracle_service.bridge import BridgeRejected, verify_for_submission, send_local_transaction


def ready_package():
    return {
        'mode': 'LIVE',
        'usgs_reference': {'event_id': 'integration-fixture'},
        'field_consensus': {'magnitude': {'value': 6.8, 'confidence': 0.92,
                'publisher_count': 4, 'status': 'CONSENSUS_READY'}},
        'decision': {'analysis_status': 'CONSENSUS_READY', 'eligible_for_blockchain_proposal': True}
    }


def keys(tmp_path):
    private = tmp_path / 'reviewer.key.pem'
    public = tmp_path / 'reviewer.pub.pem'
    generate_keypair(private, public)
    return private, public


def test_valid_signed_candidate(tmp_path):
    p = ready_package()
    private, public = keys(tmp_path)
    approval = sign_approval(p, private, 'Reviewer')
    c = verify_for_submission(p, approval, public)
    assert c['event_id'] == 'integration-fixture'
    assert c['magnitude_x10'] == 68
    assert c['confidence_bps'] == 9200
    assert c['independent_publishers'] == 4
    assert len(c['evidence_hash']) == 66


def test_changed_package_is_blocked(tmp_path):
    p = ready_package()
    private, public = keys(tmp_path)
    approval = sign_approval(p, private, 'Reviewer')
    changed = deepcopy(p)
    changed['field_consensus']['magnitude']['value'] = 6.9
    with pytest.raises(BridgeRejected, match='Approval rejected'):
        verify_for_submission(changed, approval, public)


def test_wrong_event_is_blocked(tmp_path):
    p = ready_package()
    private, public = keys(tmp_path)
    approval = sign_approval(p, private, 'Reviewer')
    changed = deepcopy(p)
    changed['usgs_reference']['event_id'] = 'another-event'
    with pytest.raises(BridgeRejected):
        verify_for_submission(changed, approval, public)


def test_insufficient_real_data_is_blocked(tmp_path):
    p = ready_package()
    p['field_consensus']['magnitude']['status'] = 'REVIEW_REQUIRED'
    private, public = keys(tmp_path)
    with pytest.raises(ValueError, match='rejected'):
        sign_approval(p, private, 'Reviewer')
    with pytest.raises(BridgeRejected, match='Validation rejected'):
        verify_for_submission(p, {}, public)


def test_synthetic_package_is_blocked(tmp_path):
    p = ready_package()
    p['mode'] = 'SIMULATION'
    private, public = keys(tmp_path)
    with pytest.raises(BridgeRejected, match='Only LIVE'):
        verify_for_submission(p, {}, public)


def test_local_send_requires_explicit_confirmation():
    with pytest.raises(BridgeRejected, match='confirm-send'):
        send_local_transaction(None, None, {}, confirmation=False)
