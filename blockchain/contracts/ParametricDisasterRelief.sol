// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface IEarthquakeOracle {
    struct Record {
        uint16 magnitudeX10;
        uint16 confidenceBps;
        uint16 independentPublishers;
        bytes32 evidenceHash;
        uint64 recordedAt;
        bool exists;
    }
    function getEvent(string calldata eventId) external view returns (Record memory);
}

/// @notice Classroom demonstration: an administrator pays a selected beneficiary
///         after an approved oracle event reaches a parametric magnitude threshold.
/// @dev This is NOT a complete disaster insurance, entitlement or beneficiary verification system.
contract ParametricDisasterRelief {
    IEarthquakeOracle public immutable earthquakeOracle;
    address public immutable administrator;
    uint16 public immutable triggerMagnitudeX10;
    uint256 public immutable payoutWei;
    mapping(bytes32 => bool) public paidEvents;

    error Unauthorized();
    error InvalidConfiguration();
    error InvalidRecipient();
    error OracleEventMissing();
    error BelowTrigger();
    error AlreadyPaid();
    error InsufficientBalance();
    error TransferFailed();

    event Funded(address indexed sender, uint256 amount);
    event ReliefPaid(string eventId, address indexed recipient, uint256 amount);

    constructor(address oracle_, uint16 triggerMagnitudeX10_, uint256 payoutWei_) {
        if (oracle_ == address(0) || triggerMagnitudeX10_ == 0 || triggerMagnitudeX10_ > 100 || payoutWei_ == 0) {
            revert InvalidConfiguration();
        }
        earthquakeOracle = IEarthquakeOracle(oracle_);
        administrator = msg.sender;
        triggerMagnitudeX10 = triggerMagnitudeX10_;
        payoutWei = payoutWei_;
    }

    receive() external payable {
        emit Funded(msg.sender, msg.value);
    }

    function disburse(string calldata eventId, address payable recipient) external {
        if (msg.sender != administrator) revert Unauthorized();
        if (recipient == address(0)) revert InvalidRecipient();
        bytes32 key = keccak256(bytes(eventId));
        if (paidEvents[key]) revert AlreadyPaid();

        IEarthquakeOracle.Record memory record = earthquakeOracle.getEvent(eventId);
        if (!record.exists) revert OracleEventMissing();
        if (record.magnitudeX10 < triggerMagnitudeX10) revert BelowTrigger();
        if (address(this).balance < payoutWei) revert InsufficientBalance();

        paidEvents[key] = true;
        (bool success,) = recipient.call{value: payoutWei}("");
        if (!success) revert TransferFailed();
        emit ReliefPaid(eventId, recipient, payoutWei);
    }
}
