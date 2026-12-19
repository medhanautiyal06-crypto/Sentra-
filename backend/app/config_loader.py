"""Read the YAML config files once and hand out plain dicts.

Engine functions take the config as a parameter (defaulting to these files),
so tests and the weight-sensitivity analysis can pass modified copies.
"""
from functools import lru_cache

import yaml

from .settings import CONFIG_DIR


@lru_cache
def triage_rules() -> dict:
    return yaml.safe_load((CONFIG_DIR / "triage_rules.yaml").read_text(encoding="utf-8"))


@lru_cache
def scoring() -> dict:
    return yaml.safe_load((CONFIG_DIR / "scoring.yaml").read_text(encoding="utf-8"))
