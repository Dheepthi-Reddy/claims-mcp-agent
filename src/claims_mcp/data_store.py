import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

def load_policyholders(path: Path | None = None) -> dict[str, dict]:
    path = path or DATA_DIR / "policyholders.json"
    with path.open(encoding = "utf-8") as f:
        return json.load(f)
    