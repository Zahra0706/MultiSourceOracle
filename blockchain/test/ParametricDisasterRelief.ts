import { expect } from "chai";
import { network } from "hardhat";

const { ethers } = await network.connect();
const HASH = "0x" + "22".repeat(32);

describe("ParametricDisasterRelief", function () {
  async function setup() {
    const [administrator, beneficiary, outsider] = await ethers.getSigners();
    const oracle = await ethers.deployContract("EarthquakeOracle", [administrator.address, 8000, 3]);
    const relief = await ethers.deployContract("ParametricDisasterRelief", [await oracle.getAddress(), 65, ethers.parseEther("0.1")]);
    await administrator.sendTransaction({ to: await relief.getAddress(), value: ethers.parseEther("1") });
    return { oracle, relief, administrator, beneficiary, outsider };
  }

  it("pays a beneficiary for a qualifying recorded earthquake", async function () {
    const { oracle, relief, beneficiary } = await setup();
    await oracle.submitEarthquake("major", 68, 9000, 3, HASH);
    await expect(relief.disburse("major", beneficiary.address))
      .to.emit(relief, "ReliefPaid");
    const key = ethers.keccak256(ethers.toUtf8Bytes("major"));
    expect(await relief.paidEvents(key)).to.equal(true);
  });

  it("does not pay if the event is not recorded", async function () {
    const { relief, beneficiary } = await setup();
    await expect(relief.disburse("unknown", beneficiary.address))
      .to.be.revertedWithCustomError(relief, "OracleEventMissing");
  });

  it("does not pay below the parametric threshold", async function () {
    const { oracle, relief, beneficiary } = await setup();
    await oracle.submitEarthquake("small", 59, 9000, 3, HASH);
    await expect(relief.disburse("small", beneficiary.address))
      .to.be.revertedWithCustomError(relief, "BelowTrigger");
  });

  it("blocks duplicate payouts", async function () {
    const { oracle, relief, beneficiary } = await setup();
    await oracle.submitEarthquake("major", 68, 9000, 3, HASH);
    await relief.disburse("major", beneficiary.address);
    await expect(relief.disburse("major", beneficiary.address))
      .to.be.revertedWithCustomError(relief, "AlreadyPaid");
  });

  it("allows only the designated administrator to disburse", async function () {
    const { oracle, relief, beneficiary, outsider } = await setup();
    await oracle.submitEarthquake("major", 68, 9000, 3, HASH);
    await expect(relief.connect(outsider).disburse("major", beneficiary.address))
      .to.be.revertedWithCustomError(relief, "Unauthorized");
  });
});
