"""Operational reference-data I/O stays outside the pure domain layer."""

import hashlib
from functools import lru_cache
from pathlib import Path

import pycountry
import yaml

from remotefit.domain.eligibility import Policy
from remotefit.domain.gazetteer import Gazetteer

ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=1)
def load_policy() -> Policy:
    content = (ROOT / "config/signals.yaml").read_bytes()
    digest = hashlib.sha256(content + (ROOT / "data/regions.yaml").read_bytes()).hexdigest()[:12]
    policy = Policy.model_validate(yaml.safe_load(content))
    return policy.model_copy(update={"version": f"{policy.version}:{digest}"})


@lru_cache(maxsize=1)
def load_gazetteer() -> Gazetteer:
    data = yaml.safe_load((ROOT / "data/regions.yaml").read_text())
    countries = {c.alpha_2: c.name for c in pycountry.countries}
    return Gazetteer(countries, {key: set(values) for key, values in data["regions"].items()})
