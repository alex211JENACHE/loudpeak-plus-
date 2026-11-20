"""Profil: unde se salveaza si cum se incarca maparea butoanelor."""
import json
import os
import sys
from pathlib import Path


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / "EMMADeck"
    d.mkdir(parents=True, exist_ok=True)
    return d


def user_profile_path() -> Path:
    return config_dir() / "profile.json"


def load(path=None) -> dict:
    p = Path(path) if path else user_profile_path()
    if not p.exists():
        return {"device_match": "loupedeck", "lr_port": 58321, "bindings": []}
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("device_match", "loupedeck")
    data.setdefault("lr_port", 58321)
    data.setdefault("bindings", [])
    return data


def save(data: dict, path=None) -> Path:
    p = Path(path) if path else user_profile_path()
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, p)  # scriere atomica: profilul nu se corupe daca pica curentul
    return p
