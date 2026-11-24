
import { expect } from "chai";
import { network } from "hardhat";

const { ethers } = await network.create();

const HASH = "0x" + "11".repeat(32);

describe("EarthquakeOracle", function () {
  async function setup() {
    const [operator, outsider] = await ethers.getSigners();

    const oracle = await ethers.deployContract(
      "EarthquakeOracle",
      [operator.address, 8000, 3]
    );

    await oracle.waitForDeployment();

    return { oracle, operator, outsider };
  }

  it("records a supported and sufficiently corroborated event", async function () {
    const { oracle } = await setup();

    await expect(
      oracle.submitEarthquake(
        "test-quake",
        68,
        9200,
        4,
        HASH
      )
    ).to.emit(oracle, "EarthquakeRecorded");

    // Explicitly call the Solidity function.
    // ethers v6 also has an internal getEvent() method.
    const rec = await oracle.getFunction(
      "getEvent(string)"
    )("test-quake");

    expect(rec.exists).to.equal(true);
    expect(rec.magnitudeX10).to.equal(68n);
    expect(rec.confidenceBps).to.equal(9200n);
    expect(rec.independentPublishers).to.equal(4n);
    expect(rec.evidenceHash).to.equal(HASH);
  });

  it("rejects unauthorized submissions", async function () {
    const { oracle, outsider } = await setup();

    await expect(
      oracle.connect(outsider).submitEarthquake(
        "x",
        68,
        9000,
        3,
        HASH
      )
    ).to.be.revertedWithCustomError(
      oracle,
      "Unauthorized"
    );
  });

  it("rejects insufficient confidence", async function () {
    const { oracle } = await setup();

    await expect(
      oracle.submitEarthquake(
        "x",
        68,
        7999,
        4,
        HASH
      )
    ).to.be.revertedWithCustomError(
      oracle,
      "InsufficientConfidence"
    );
  });

  it("rejects insufficient independent publishers", async function () {
    const { oracle } = await setup();

    await expect(
      oracle.submitEarthquake(
        "x",
        68,
        9000,
        2,
        HASH
      )
    ).to.be.revertedWithCustomError(
      oracle,
      "InsufficientPublishers"
    );
  });

  it("rejects zero hash, invalid magnitude, and empty event ID", async function () {
    const { oracle } = await setup();

    await expect(
      oracle.submitEarthquake(
        "x",
        68,
        9000,
        3,
        ethers.ZeroHash
      )
    ).to.be.revertedWithCustomError(
      oracle,
      "EmptyEvidenceHash"
    );

    await expect(
      oracle.submitEarthquake(
        "x",
        0,
        9000,
        3,
        HASH
      )
    ).to.be.revertedWithCustomError(
      oracle,
      "InvalidMagnitude"
    );

    await expect(
      oracle.submitEarthquake(
        "",
        68,
        9000,
        3,
        HASH
      )
    ).to.be.revertedWithCustomError(
      oracle,
      "InvalidEventId"
    );
  });

  it("prevents overwriting an already recorded earthquake", async function () {
    const { oracle } = await setup();

    await oracle.submitEarthquake(
      "x",
      68,
      9000,
      3,
      HASH
    );

    await expect(
      oracle.submitEarthquake(
        "x",
        69,
        9100,
        4,
        HASH
      )
    ).to.be.revertedWithCustomError(
      oracle,
      "AlreadyRecorded"
    );
  });
});



