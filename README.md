# MultiSourceOracle

**MultiSourceOracle: An Evidence-Aware Platform for Multi-Source Consensus,
NLP-Based Information Extraction and Blockchain Integration**

![Version](https://img.shields.io/badge/version-v1.0.1-blue)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

MultiSourceOracle is an academic, open-source research prototype that connects multi-source earthquake evidence to an Ethereum-compatible local blockchain. It discovers public Web and PDF reports for an event identified by the United States Geological Survey (USGS), extracts reported measurements using natural-language processing and a locally hosted Ollama language model, evaluates agreement across editorial publishers, and records sufficiently supported results only after a human reviewer has approved and digitally signed the evidence package. A separate parametric relief contract demonstrates a controlled test-ETH payment on Hardhat.

> **Research prototype, not an operational disaster-relief service.** The system does not establish the identity of affected people, evaluate physical damage, certify the scientific independence of the underlying seismic measurements, or send real funds. Hardhat accounts and balances are local test data.

## Highlights

- **Earthquake discovery:** Search USGS events by event identifier, period, magnitude, and location through the Streamlit interface.
- **Multi-source retrieval:** Discover and process Web pages, news results, and PDF documents; retain diagnostics when retrieval fails.
- **Evidence-aware extraction:** Combine rule-based NLP with a required locally running Ollama model (configured in the project as `qwen3.5:4b`); verify numeric values against source quotations and screen for event/date/location/time mismatches.
- **Publisher-level consensus:** Deduplicate observations, consider editorial provenance, identify atypical votes, and compute a transparent heuristic confidence score.
- **Fail-closed Oracle policy:** Require at least three contributing editorial publishers and a confidence score of at least 0.80 before an eligible proposal can proceed; unsupported analyses remain review-required or insufficient.
- **Human approval:** Review evidence, sign a canonical package with Ed25519, and verify the signature before submission.
- **Blockchain recording:** Submit through a validated Python Web3 bridge to `EarthquakeOracle.sol`, with explicit confirmation and independent on-chain verification.
- **Parametric relief:** Check threshold, balance, authorization, beneficiary, and duplicate-payment state before an administrator confirms a local test-ETH disbursement.
- **Experiments and audit trail:** Compare consensus estimators against USGS reference magnitudes and inspect the evidence-to-payment chain in the dashboard.

## How it works

```text
USGS earthquake identification
            |
            v
Web / news / PDF discovery and collection
            |
            v
Rule-based extraction + local Ollama
            |
            v
Quotation, event identity and provenance checks
            |
            v
Publisher votes, robust consensus and confidence
            |
            v
oracle_package.json (off-chain evidence)
            |
            v
Human review + Ed25519 approval
            |
            v
Validated Web3 submission to EarthquakeOracle.sol
            |
            v
On-chain verification
            |
            v
Administrator-authorized ParametricDisasterRelief.sol
            |
            v
Verified test-ETH payment and audit trail
```

**Trust model.** The USGS record anchors event identity and provides a reference magnitude for comparison; it is not counted as an independent publisher vote. Distinct publishers may quote the same measurement agency, so *editorial corroboration is not equivalent to independent seismological measurement*. The confidence score is a heuristic consistency score, **not a calibrated probability of truth**. The Solidity Oracle enforces on-chain permission and threshold checks; signed approval and source verification occur off-chain before the authorized operator submits the record.

## Application Screenshots

The Streamlit application exposes the main stages of the earthquake verification and local relief workflow. The screenshots below illustrate the interface; they are not substitutes for the underlying evidence files or independently verified blockchain transactions.

### Earthquake search and NLP analysis

Select a USGS earthquake and inspect the articles, PDFs, and evidence passages retrieved and processed using rule-based NLP and the locally hosted Ollama model.

![Earthquake search and NLP analysis](docs/screenshots/earthquake-analysis.png)

### Publisher-level consensus

Review the admissible publisher votes, excluded observations, robust magnitude estimate, confidence score, and the resulting consensus decision.

![Multi-source earthquake consensus](docs/screenshots/consensus.png)

### Human approval and Oracle verification

Inspect the reviewed evidence package and the independent verification of its corresponding Oracle record. Human approval uses a local Ed25519 signature before the authorized blockchain submission.

![Human approval](docs/screenshots/human-approval.png)

![Oracle on-chain verification](docs/screenshots/oracle-verification.png)

### Parametric relief and experimental comparison

Examine the local Hardhat test-ETH disbursement workflow, including eligibility checks and verification, and compare the five consensus estimation methods against USGS reference magnitudes.

![Parametric disaster relief](docs/screenshots/disaster-relief.png)

![Consensus evaluation dashboard](docs/screenshots/experiments.png)


## Repository layout

| Path | Purpose |
| --- | --- |
| `notebooks/` | Research notebook(s), analysis development, and reproducible experiments. |
| `pipeline/earthquake_pipeline.py` | Reusable USGS, discovery, extraction, evidence checking, and consensus engine. |
| `oracle_service/schema.py` | Conversion of measurements and confidence to Solidity integer representations. |
| `oracle_service/validate.py` | Evidence package validation and submission policy. |
| `oracle_service/evidence.py` | Canonical evidence hashing (Keccak-256 for the Oracle workflow). |
| `oracle_service/approve.py`, `approval_cli.py` | Ed25519 reviewer signatures and verification. |
| `oracle_service/bridge.py` | Authorized Web3 Oracle submission. |
| `oracle_service/relief_auth.py`, `relief_bridge.py` | Relief administrator authorization and contract interaction. |
| `blockchain/contracts/EarthquakeOracle.sol` | Permissioned earthquake recording with confidence, publisher, and duplicate-event checks. |
| `blockchain/contracts/ParametricDisasterRelief.sol` | Test-ETH disbursement against stored events and relief conditions. |
| `blockchain/scripts/` | Hardhat deployment and demonstration scripts. |
| `web/app.py`, `web/components/`, `web/i18n.py` | Streamlit application, feature views, and interface translations. |
| `experiments/` | Comparison methodology and experiment code. |
| `scripts/` | Local deployment, verification and administrative utilities. |
| `tests/`, `blockchain/test/` | Python and Hardhat tests. |
| `outputs/` | **Local generated artifacts:** evidence, approvals, deployment metadata, transaction receipts (normally ignored by Git). |

The v1.0.1 source is identified by the Git tag [`v1.0.1`](https://github.com/Zahra0706/MultiSourceOracle/tree/v1.0.1). Research citations should identify a specific software version or commit.

## Requirements

- **Python 3.11** and Conda (recommended) or a virtual environment.
- **Ollama** running locally with the model configured by the pipeline (currently `qwen3.5:4b`). Model size and CPU/GPU requirements depend on the host hardware.
- **Node.js and npm** compatible with the version of Hardhat declared in `blockchain/package.json`.
- Internet access for USGS and public source discovery.
- Windows PowerShell is used in the examples; equivalent commands can be used on Linux/macOS.

### 1. Clone and configure Python

```powershell
git clone https://github.com/Zahra0706/MultiSourceOracle.git
cd MultiSourceOracle
conda create -n multisourceoracle python=3.11 -y
conda activate multisourceoracle
python -m pip install --upgrade pip
```

### Install Python dependencies

The repository provides two dependency files:

- [`requirements.txt`](requirements.txt) declares the Python dependencies and supported version ranges for the application.
- [`requirements-lock.txt`](requirements-lock.txt) records the exact packages installed in the development environment used for validation. Because it was generated with `pip freeze`, it may include packages beyond those strictly required by MultiSourceOracle.

For a standard installation, use:

```powershell
python -m pip install -r requirements.txt
python -m pip check
```

For an environment matching the recorded Python package versions, create a **fresh Python 3.11 environment** first, then install from the lock file instead:

```powershell
python -m pip install -r requirements-lock.txt
python -m pip check
```

Use one installation route or the other; do not install both files sequentially. The lock file captures Python packages, not the Ollama model, Node.js, or Hardhat dependencies. It may include platform-specific packages and is primarily intended to describe the tested development environment. JavaScript dependencies are installed separately with `npm ci` using `blockchain/package-lock.json`.

### 2. Start the local language model

```powershell
ollama pull qwen3.5:4b
ollama list
```

Ollama must be reachable by the pipeline. If the service is not running automatically, start it in a separate terminal with `ollama serve`. The current pipeline requires Ollama for live analysis rather than silently disabling it when unavailable.

### 3. Start the local blockchain

```powershell
cd blockchain
npm ci
npx hardhat compile
npx hardhat test
npx hardhat node
```

Keep the Hardhat node running. In a **second terminal**, return to the repository root, activate the Python environment, and deploy the Oracle and relief contracts using the project deployment scripts:

```powershell
python -m scripts.deploy_local_oracle --blockchain-dir blockchain --minimum-confidence-bps 8000 --minimum-publishers 3
python -m scripts.deploy_local_relief --blockchain-dir blockchain --trigger-magnitude-x10 65 --payout-eth 0.01 --fund-eth 1 --account-index 0
```

**Do not reuse an address from a previous Hardhat session.** A restarted in-memory node usually requires fresh deployment, and the relief contract must point to the Oracle currently deployed on that chain.

### 4. Configure reviewer and administrator access

Approval keys and application passwords are **local secrets**. Create reviewer keys with the repository's approval CLI and configure `.streamlit/secrets.toml` according to the deployed UI and its authentication modules. The following CLI operation is available in the Oracle service:

```powershell
python -m oracle_service.approval_cli keygen --private "PATH_TO_PRIVATE_KEY.pem" --public "PATH_TO_PUBLIC_KEY.pem"
```

Use the local password-hash setup utility where available (`scripts/create_reviewer_password_hash.py`). The relief administrator uses distinct authorization controls; do not reuse a reviewer credential for administrator access. Never commit private keys, passwords, `.streamlit/secrets.toml`, generated approvals, or live deployment credentials.

### 5. Run the interface

```powershell
python -m streamlit run web/app.py --server.address 127.0.0.1
```

Open `http://127.0.0.1:8501` and follow the application workflow: select an earthquake, run the evidence analysis, inspect sources and consensus, obtain human approval, perform Oracle submission and verification, then independently authorize and verify a *local test-ETH* relief transaction.

## Research methodology

### Evidence aggregation

Each admissible publisher contributes a consolidated vote rather than one vote per retrieved article. The aggregation computes a median, screens magnitude outliers using a configured tolerance (0.35 in the documented experiment), and takes the median of the retained votes. An explicit time conflict with the selected USGS event can invalidate a passage; absence of a stated hour is assessed with the available event/date/location evidence instead of being treated as proof of a mismatch.

The heuristic confidence combines publisher coverage ($C$), agreement ($A$), and numerical consistency ($K$):

\[
S = 0.45 C + 0.35 A + 0.20 K.
\]

Coverage is capped at four publishers for this component. A ready consensus is subject to the configured minimum of three retained publishers and a threshold of 0.80. These parameters represent an application policy, not a statistical calibration of correctness.

### Comparative evaluation

The experiment module compares **Single Source**, **Mean**, **Median**, **Majority Binned**, and **Proposed Robust** using the same admissible publisher votes and the USGS magnitude as reference. Per-event absolute error is $|\widehat{M} - M_{USGS}|$; mean absolute error (MAE) is computed across comparable events.

In the updated four-event pilot (USGS event IDs `us6000u18k`, `us6000u43g`, `us6000ue3p`, and `us6000aevl`), the reported MAE was **0.0750** for Single Source, Median, and Proposed Robust; **0.3107** for Mean; and **0.1250** for Majority Binned. **Three of the four events met the consensus admission criteria**. These are preliminary, sample-specific research results; the proposed estimator did not outperform the Single Source or Median baselines on this pilot. Reproduction of the non-robust baseline MAEs requires the recorded publisher-level votes and experiment configuration, which may differ from new live retrievals.

### Verified local workflow example

A recorded local demonstration used USGS event `us6000u43g`: consensus magnitude **7.0**, confidence **0.8875**, and **three** contributing publishers. After human approval, the event was independently verified in the Oracle contract. A local relief run then transferred **0.01 test ETH** at the **6.5** magnitude threshold and verified the `ReliefPaid` event and duplicate-payment protection. These transactions occurred on a local Hardhat chain (chain ID **31337**), not on Ethereum mainnet. This demonstration and the updated four-event pilot use distinct saved analysis states. The pilot score of 95.00% (6/7 retained votes) is not attributed to the recorded local blockchain transaction.

## Testing

```powershell
python -m pytest -q
cd blockchain
npx hardhat test
```

In the documented local validation run, **101 Python tests** and **16 Hardhat tests** (3 Solidity and 13 Mocha) passed. These results describe that test run, not a guarantee of future results on other hosts or software versions. The Python and Solidity test suites cover different trust boundaries. Live evidence collection and LLM outputs also depend on changing external content and the local model configuration. Record test commands, dependency versions, the evaluation sample, and the exact commit when reporting reproducibility.

## Security and privacy

- Keep `.streamlit/secrets.toml`, signing keys, administrator credentials, and local transaction secrets out of source control.
- Human Ed25519 signatures are verified **off-chain**; smart contracts do not independently establish the authenticity of a news article.
- Reviewers approve evidence; administrators separately authorize relief payments.
- Dry runs are not payments. Explicit confirmation is required for state-changing transactions.
- Oracle submissions and payouts are protected against duplicate event processing at the relevant contract boundary.
- Hardhat state is temporary by default, even when local JSON receipts remain on disk.

## Known limitations

Web discovery may fail or be rate-limited; articles can duplicate an agency's measurements; extracted passages can lack event-specific timestamps; a heuristic confidence score is not a scientific probability; and the small set of evaluated events limits generalization. The relief example pays a designated test address under a magnitude rule and does not verify claims, damage or legal eligibility. Deploying on a public network requires additional security, governance and operational controls not established by this prototype.

## Reproducibility

MultiSourceOracle is developed as an open-source research platform. The repository provides the source code, NLP pipeline, experimental methods, smart contracts, and instructions required to reproduce the software workflow.

Reproducible experiments are associated with an identifiable Git revision, documented dependencies, and the evidence collected for each event. Version **v1.0.1** updates the author metadata without changing the research implementation. The source snapshot is identified by Git tag [`v1.0.1`](https://github.com/Zahra0706/MultiSourceOracle/tree/v1.0.1).

Experimental results depend on the selected earthquake events, available Web sources, the locally installed Ollama model, and software configuration. The recorded dependency versions, event identifiers, evidence files, and experiment settings support repeatability; live retrieval can nevertheless produce different source sets over time.

See the [Research Citation](#research-citation) section and [`CITATION.cff`](CITATION.cff) for citation information.

## Authors

- **Zahra Chokri** - [zahraechokrii@gmail.com](mailto:zahraechokrii@gmail.com)
- **Yasmina Badi** - [yasminabadi03@gmail.com](mailto:yasminabadi03@gmail.com)
- **Majda Razzouk** - [mrazzouk233@gmail.com](mailto:mrazzouk233@gmail.com)
- **Mohamed Hanine** - [hanine.m@ucd.ac.ma](mailto:hanine.m@ucd.ac.ma)


## Research Citation

If you use MultiSourceOracle in academic work or research, please cite the software. Citation metadata is also provided in [`CITATION.cff`](CITATION.cff).

```bibtex
@software{multisourceoracle2026,
  title   = {MultiSourceOracle: An Evidence-Aware Platform for Multi-Source Consensus, NLP-Based Information Extraction and Blockchain Integration},
  author  = {Chokri, Zahra and Badi, Yasmina and Razzouk, Majda and Hanine, Mohamed},
  year    = {2026},
  version = {1.0.1},
  url     = {https://github.com/Zahra0706/MultiSourceOracle/tree/v1.0.1}
}
```
## License

MultiSourceOracle is released under the **MIT License**.

See the [LICENSE](LICENSE) file for the full terms. Third-party libraries, language models, and external data sources remain subject to their respective licences and terms of use.

## Acknowledgements

MultiSourceOracle was developed as a collaborative academic research project at Chouaïb Doukkali University, Morocco. The authors acknowledge the academic environment and resources that supported the development and evaluation of the platform.
