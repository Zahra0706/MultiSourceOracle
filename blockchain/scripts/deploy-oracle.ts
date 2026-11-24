
import { network } from "hardhat";

async function main() {
  const { ethers } = await network.create();

  const [operator] = await ethers.getSigners();

  console.log("Oracle operator:", operator.address);

  const oracle = await ethers.deployContract(
    "EarthquakeOracle",
    [
      operator.address,
      8000, // Minimum confidence: 80%
      3     // Minimum independent publishers
    ]
  );

  await oracle.waitForDeployment();

  const address = await oracle.getAddress();

  console.log("EarthquakeOracle deployed at:", address);
  console.log("Network:", await ethers.provider.getNetwork());
}

await main();
