// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @notice Stores audited earthquake magnitude claims submitted by a trusted off-chain oracle.
/// @dev An EVM contract cannot inspect source articles or verify the human Ed25519 signature;
///      the authorized operator must enforce those checks before submitting.
contract EarthquakeOracle {
    address public immutable operator;
    uint16 public immutable minimumConfidenceBps;
    uint16 public immutable minimumPublishers;

    struct Record {
        uint16 magnitudeX10;
        uint16 confidenceBps;
        uint16 independentPublishers;
        bytes32 evidenceHash;
        uint64 recordedAt;
        bool exists;
    }

    mapping(bytes32 => Record) private records;

    error Unauthorized();
    error InvalidConfiguration();
    error InvalidEventId();
    error InvalidMagnitude();
    error InvalidConfidence();
    error InsufficientConfidence();
    error InsufficientPublishers();
    error EmptyEvidenceHash();
    error AlreadyRecorded();

    event EarthquakeRecorded(
        string eventId,
        bytes32 indexed eventKey,
        uint16 magnitudeX10,
        uint16 confidenceBps,
        uint16 independentPublishers,
        bytes32 indexed evidenceHash
    );

    constructor(address operator_, uint16 confidenceThresholdBps_, uint16 minimumPublishers_) {
        if (operator_ == address(0) || confidenceThresholdBps_ > 10000 || minimumPublishers_ < 3) {
            revert InvalidConfiguration();
        }
        operator = operator_;
        minimumConfidenceBps = confidenceThresholdBps_;
        minimumPublishers = minimumPublishers_;
    }

    function eventKey(string memory eventId) public pure returns (bytes32) {
        uint256 len = bytes(eventId).length;
        if (len == 0 || len > 128) revert InvalidEventId();
        return keccak256(bytes(eventId));
    }

    function submitEarthquake(
        string calldata eventId,
        uint16 magnitudeX10,
        uint16 confidenceBps,
        uint16 independentPublishers,
        bytes32 evidenceHash
    ) external {
        if (msg.sender != operator) revert Unauthorized();
        if (magnitudeX10 == 0 || magnitudeX10 > 100) revert InvalidMagnitude();
        if (confidenceBps > 10000) revert InvalidConfidence();
        if (confidenceBps < minimumConfidenceBps) revert InsufficientConfidence();
        if (independentPublishers < minimumPublishers) revert InsufficientPublishers();
        if (evidenceHash == bytes32(0)) revert EmptyEvidenceHash();

        bytes32 key = eventKey(eventId);
        if (records[key].exists) revert AlreadyRecorded();

        records[key] = Record({
            magnitudeX10: magnitudeX10,
            confidenceBps: confidenceBps,
            independentPublishers: independentPublishers,
            evidenceHash: evidenceHash,
            recordedAt: uint64(block.timestamp),
            exists: true
        });
        emit EarthquakeRecorded(eventId, key, magnitudeX10, confidenceBps, independentPublishers, evidenceHash);
    }

    function getEvent(string calldata eventId) external view returns (Record memory) {
        return records[eventKey(eventId)];
    }
}
