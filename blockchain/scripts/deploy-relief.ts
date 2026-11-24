
import { network } from "hardhat";

async function main() {
  const { ethers } = await network.create();

  const chain = await ethers.provider.getNetwork();

  if (chain.chainId !== 31337n) {
    throw new Error(
      "Deployment allowed only on local Hardhat chain 31337"
    );
  }

  const oracleAddress = process.env.ORACLE_ADDRESS;

  if (!oracleAddress || !ethers.isAddress(oracleAddress)) {
    throw new Error(
      "ORACLE_ADDRESS is missing or invalid"
    );
  }

  const oracleCode = await ethers.provider.getCode(
    oracleAddress
  );

  if (oracleCode === "0x") {
    throw new Error(
      "EarthquakeOracle is not deployed at this address"
    );
  }

  const [administrator] = await ethers.getSigners();

  const triggerMagnitudeX10 = 65;
  const payoutWei = ethers.parseEther("0.01");

  console.log("Network chain ID:", chain.chainId.toString());
  console.log("Administrator:", administrator.address);
  console.log("Oracle address:", oracleAddress);
  console.log("Magnitude threshold:", triggerMagnitudeX10);
  console.log("Payout in wei:", payoutWei.toString());

  const relief = await ethers.deployContract(
    "ParametricDisasterRelief",
    [
      oracleAddress,
      triggerMagnitudeX10,
      payoutWei
    ],
    administrator
  );

  await relief.waitForDeployment();

  const reliefAddress = await relief.getAddress();

  console.log("Relief contract deployed:", reliefAddress);

  // Verify that this contract points to the correct Oracle.
  const configuredOracle = await relief.earthquakeOracle();

  if (
    configuredOracle.toLowerCase() !==
    oracleAddress.toLowerCase()
  ) {
    throw new Error("Incorrect Oracle configuration");
  }

  // Fund the relief contract with 1 local test ETH.
  const fundingAmount = ethers.parseEther("1");

  const fundingTx = await administrator.sendTransaction({
    to: reliefAddress,
    value: fundingAmount
  });

  const fundingReceipt = await fundingTx.wait();

  if (!fundingReceipt || fundingReceipt.status !== 1) {
    throw new Error("Funding transaction failed");
  }

  const balance = await ethers.provider.getBalance(
    reliefAddress
  );

  console.log(
    "Relief contract balance:",
    ethers.formatEther(balance),
    "ETH"
  );

  console.log("RELIEF_ADDRESS=" + reliefAddress);
}

await main();
