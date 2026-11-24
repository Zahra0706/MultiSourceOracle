
import json
from pathlib import Path

from oracle_service.validate import validate_oracle_package

# Racine du projet, indépendamment du dossier courant
PROJECT_ROOT = Path(__file__).resolve().parents[1]

EVENT_ID = "us6000tzl3"

package_path = (
    PROJECT_ROOT
    / "notebooks"
    / "multisource_oracle_new"
    / "events"
    / EVENT_ID
    / "oracle_package.json"
)

print("Looking for package:", package_path)

if not package_path.is_file():
    raise FileNotFoundError(
        f"Oracle package not found: {package_path}"
    )

with package_path.open("r", encoding="utf-8") as f:
    package = json.load(f)

valid, reason, candidate = validate_oracle_package(package)

print("\nUSGS Event ID:", package["usgs_reference"]["event_id"])
print("Validation result:", valid)
print("Reason:", reason)
print("Oracle candidate:", candidate)
