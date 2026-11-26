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

ESCALATIONS_PATH = Path(__file__).resolve().parents[2] / "escalations.json"


def load_escalations(path: Path | None = None) -> list[dict]:
    path = path or ESCALATIONS_PATH
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def append_escalation(record: dict, path: Path | None = None) -> None:
    path = path or ESCALATIONS_PATH
    records = load_escalations(path)
    records.append(record)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, indent=2), encoding="utf-8")
    tmp.replace(path)