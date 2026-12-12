import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config.json"

_config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

MULTICAST_GROUP: str = _config["MULTICAST_GROUP"]
INTERFACE_IP: str = _config["INTERFACE_IP"]
SD_PORT: int = _config["SD_PORT"]
FIRST_PORT: int = _config.get("FIRST_PORT", 30501)
MULTICAST: bool = _config.get("MULTICAST", True)
ADVERTISED_IP = _config.get("ADVERTISED_IP")

SERVICE_TTL_S = 5
CYCLIC_OFFER_DELAY_MS = 1000


def definitions_dir() -> Path:
    path = ROOT.parent / "system_definition/someip"
    if not any(path.rglob("*.json")):
        raise SystemExit(f"{path} not found: clone system_definition next to srp-simulations (README)")
    return path
