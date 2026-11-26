import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

def _load_json(filename: str, path: Path | None) -> dict:
    path = path or DATA_DIR / filename
    with path.open(encoding="utf-8") as f:
        return json.load(f)

def load_policyholders(path: Path | None = None) -> dict[str, dict]:
    return _load_json("policyholders.json", path)

def load_policies(path: Path | None = None) -> dict[str, dict]:
    return _load_json("policies.json", path)