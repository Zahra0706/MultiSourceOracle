
import { network } from "hardhat";

async function main() {
  const { ethers } = await network.create();

  const chain = await ethers.provider.getNetwork();

  if (chain.chainId !== 31337n) {
    throw new Error("Demo allowed only on Hardhat chain 31337");
  }

  if (process.env.MSO_LOCAL_DEMO !== "YES") {
    throw new Error(
      "Set MSO_LOCAL_DEMO=YES to run this local demonstration"
    );
  }

  const oracleAddress = process.env.ORACLE_ADDRESS;
  const reliefAddress = process.env.RELIEF_ADDRESS;

  if (
    !oracleAddress ||
    !reliefAddress ||
    !ethers.isAddress(oracleAddress) ||
    !ethers.isAddress(reliefAddress)
  ) {
    throw new Error(
      "ORACLE_ADDRESS and RELIEF_ADDRESS are required"
    );
  }

  const [operator, beneficiary] = await ethers.getSigners();

  // These contract instances use the ABIs compiled by Hardhat.
  const oracle = await ethers.getContractAt(
    "EarthquakeOracle",
    oracleAddress,
    operator
  );

  const relief = await ethers.getContractAt(
    "ParametricDisasterRelief",
    reliefAddress,
    operator
  );

  if (
    (await ethers.provider.getCode(oracleAddress)) === "0x" ||
    (await ethers.provider.getCode(reliefAddress)) === "0x"
  ) {
    throw new Error("One of the contracts is not deployed");
  }

  // Confirm that the administrator and configured Oracle match.
  const administrator = await relief.administrator();
  const configuredOracle = await relief.earthquakeOracle();
  const trigger = await relief.triggerMagnitudeX10();
  const payout = await relief.payoutWei();

  if (
    administrator.toLowerCase() !==
    operator.address.toLowerCase()
  ) {
    throw new Error("Signer is not the relief administrator");
  }

  if (
    configuredOracle.toLowerCase() !==
    oracleAddress.toLowerCase()
  ) {
    throw new Error("Relief uses another Oracle contract");
  }

  // Unique, explicitly fictional identifier.
  const eventId = `DEMO-LOCAL-${Date.now()}`;

  // This is a DEMONSTRATION HASH, NOT a verified evidence hash.
  const demoHash = ethers.keccak256(
    ethers.toUtf8Bytes(`SYNTHETIC:${eventId}`)
  );

  const magnitudeX10 = 68;
  const confidenceBps = 9200;
  const independentPublishers = 4;

  console.log("\n=== LOCAL DEMONSTRATION ===");
  console.log("Chain ID:", chain.chainId.toString());
  console.log("Event ID:", eventId);
  console.log("Magnitude:", magnitudeX10 / 10);
  console.log("Confidence:", confidenceBps / 100, "%");
  console.log("Demo hash:", demoHash);
  console.log("Trigger:", Number(trigger) / 10);
  console.log("Payout:", ethers.formatEther(payout), "ETH");

  // 1. Record the fictional event in the Oracle.
  const submitTx = await oracle.submitEarthquake(
    eventId,
    magnitudeX10,
    confidenceBps,
    independentPublishers,
    demoHash
  );

  const submitReceipt = await submitTx.wait();

  if (!submitReceipt || submitReceipt.status !== 1) {
    throw new Error("Oracle transaction failed");
  }

  console.log(
    "\nOracle transaction:",
    submitReceipt.hash
  );

  // Explicit signature avoids ethers v6 getEvent() conflict.
  const record = await oracle.getFunction(
    "getEvent(string)"
  )(eventId);

  if (!record.exists) {
    throw new Error("Event was not registered");
  }

  if (
    record.magnitudeX10 !== BigInt(magnitudeX10) ||
    record.confidenceBps !== BigInt(confidenceBps) ||
    record.evidenceHash.toLowerCase() !==
      demoHash.toLowerCase()
  ) {
    throw new Error("Oracle record mismatch");
  }

  console.log("Oracle record verified:", record.exists);

  // 2. Measure balances before payment.
  const beneficiaryBefore =
    await ethers.provider.getBalance(beneficiary.address);

  const reliefBefore =
    await ethers.provider.getBalance(reliefAddress);

  if (reliefBefore < payout) {
    throw new Error("Relief contract needs more test ETH");
  }

  // 3. Disburse local test ETH to the fictional beneficiary.
  const disburseTx = await relief.disburse(
    eventId,
    beneficiary.address
  );

  const disburseReceipt = await disburseTx.wait();

  if (!disburseReceipt || disburseReceipt.status !== 1) {
    throw new Error("Relief transaction failed");
  }

  console.log(
    "Relief transaction:",
    disburseReceipt.hash
  );

  // 4. Confirm the transfer and the replay protection.
  const beneficiaryAfter =
    await ethers.provider.getBalance(beneficiary.address);

  const reliefAfter =
    await ethers.provider.getBalance(reliefAddress);

  const eventKey = ethers.keccak256(
    ethers.toUtf8Bytes(eventId)
  );

  const alreadyPaid = await relief.paidEvents(eventKey);

  if (!alreadyPaid) {
    throw new Error("Event not marked as paid");
  }

  if (beneficiaryAfter - beneficiaryBefore !== payout) {
    throw new Error("Incorrect beneficiary balance change");
  }

  if (reliefBefore - reliefAfter !== payout) {
    throw new Error("Incorrect relief balance change");
  }

  console.log("\n=== VERIFIED RESULTS ===");
  console.log("Event registered:", record.exists);
  console.log("Paid event:", alreadyPaid);
  console.log(
    "Beneficiary received:",
    ethers.formatEther(beneficiaryAfter - beneficiaryBefore),
    "ETH"
  );
  console.log(
    "Relief remaining balance:",
    ethers.formatEther(reliefAfter),
    "ETH"
  );
  console.log("LOCAL BLOCKCHAIN DEMO SUCCESS");
}

await main();
