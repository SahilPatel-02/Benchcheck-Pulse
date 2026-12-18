"""Model profiles: pick a YAML file in profiles/ by matching DMI strings.

Each profile is merged on top of generic.yaml, so it only lists what is
different. A unit with no match gets generic.yaml, which shows every tile
and expects nothing. Detection then decides what the unit has.
"""
import os
import re
from pathlib import Path

import yaml

PROFILES_DIR = Path(os.environ.get("BENCHCHECK_PROFILES", Path(__file__).resolve().parent.parent / "profiles"))


def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def load_all():
    profiles = {}
    for f in sorted(PROFILES_DIR.glob("*.yaml")):
        with open(f, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        data["id"] = f.stem
        profiles[f.stem] = data
    return profiles


def _normalize(prof):
    # YAML 1.1 turns bare yes/no into booleans; the UI expects the words.
    exp = prof.get("expect", {})
    for k, v in exp.items():
        if isinstance(v, bool):
            exp[k] = "yes" if v else "no"
    prof["checklist"] = list(prof.get("checklist", [])) + list(prof.get("checklist_extra", []))
    return prof


def match(dmi: dict):
    return _normalize(_match(dmi))


def _match(dmi: dict):
    profiles = load_all()
    generic = profiles.get("generic", {"id": "generic", "name": "Generic"})
    haystack = " ".join(dmi.get(k, "") for k in ("sys_vendor", "product_name", "product_version",
                                                 "product_family", "board_name", "product_sku"))
    for pid, prof in profiles.items():
        if pid == "generic":
            continue
        for pat in prof.get("match", []):
            if re.search(pat, haystack, re.IGNORECASE):
                return _merge(generic, prof)
    return generic
