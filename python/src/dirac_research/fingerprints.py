"""Compare immutable research inputs without changing the 08C schema."""
import json
import math
import re
import sqlite3
from datetime import date
from decimal import Decimal
from hashlib import sha256

from . import exit_policy

SCHEMA = "dirac.experiment.v1"


def number(raw):
    value = float(raw)
    if not math.isfinite(value) or Decimal(str(value)) != Decimal(raw):
        raise ValueError("Nonfinite or lossy JSON number")
    return int(Decimal(raw)) if value.is_integer() else value


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))


def validate(p):
    required = {"schema", "method", "legs", "dataset_sha256", "start", "split",
                "end_exclusive", "lookback_hours", "entry", "exit", "costs_bps"}
    if not required <= p.keys():
        raise ValueError(f"Missing spec fields {sorted(required - p.keys())}")
    extra = p.keys() - required - {"settings"}
    if extra or not isinstance(p.get("settings", {}), dict):
        raise ValueError("Put additional model inputs in a settings object")
    for key, rule in (("method", r"[a-z0-9][a-z0-9_.-]*"), ("dataset_sha256", r"[0-9a-f]{64}")):
        if not isinstance(p[key], str) or not re.fullmatch(rule, p[key]):
            raise ValueError(f"Invalid {key}")
    legs = p["legs"]
    if not isinstance(legs, list) or not legs or not all(
            isinstance(x, str) and x and x.strip() == x for x in legs):
        raise ValueError("Specify ordered instrument legs")
    days = [p["start"], p["end_exclusive"]]
    if p["split"] is not None:
        days.insert(1, p["split"])
    if not all(isinstance(s, str) and date.fromisoformat(s).isoformat() == s for s in days):
        raise ValueError("Use ISO dates")
    if days != sorted(set(days)):
        raise ValueError("Expected start < split < end_exclusive")
    if type(p["lookback_hours"]) is not int or p["lookback_hours"] <= 0:
        raise ValueError("Invalid lookback")
    for key in ("entry", "exit", "costs_bps"):
        if not isinstance(p[key], dict) or not p[key]:
            raise ValueError(f"Expected nonempty {key} object")
    if any(type(x) not in (float, int) for x in p["costs_bps"].values()):
        raise ValueError("Costs must be numeric")
    if p["method"] == exit_policy.METHOD or str(p["exit"].get("schema", "")).startswith("dirac.spot-exit."):
        exit_policy.validate_spec(p)


def identity(strategy, revision, raw):
    p = json.loads(raw, parse_float=number)
    scope = ["legacy", strategy]
    if p.get("schema") == SCHEMA:
        validate(p)
        scope = [SCHEMA]
    design = sha256(encode(["dirac-design-v1", scope, p]).encode()).hexdigest()
    exact = sha256(encode(["dirac-run-v1", design, revision]).encode()).hexdigest()
    return {"design": design, "fingerprint": exact, "scope": scope[0]}


def _exit_family(raw):
    params = json.loads(raw, parse_float=number)
    if params.get("schema") == SCHEMA and params.get("method") == exit_policy.METHOD:
        return encode({k: v for k, v in params.items() if k != "exit"})
    return None


def compare(db, strategy, revision, raw):
    if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", revision):
        raise ValueError("Need full Git ID")
    target = identity(strategy, revision, raw)
    family = _exit_family(raw)
    exact, related, variants = [], [], []
    for row in db.execute("SELECT * FROM latest ORDER BY seq DESC"):
        prev = identity(row["strategy"], row["revision"], row["params"])
        if target["design"] != prev["design"]:
            if family is not None and family == _exit_family(row["params"]):
                variants.append({k: row[k] for k in ("id", "strategy", "revision", "state")})
            continue
        group = exact if target["fingerprint"] == prev["fingerprint"] else related
        group.append({k: row[k] for k in ("id", "strategy", "revision", "state", "reason",
                                          "note", "review", "condition")})
    status = "DUPLICATE" if exact else "CHANGED_REVISION" if related else "NEW"
    if family is not None:
        target["other_exits"] = variants
    return {**target, "status": status, "exact": exact, "other_revisions": related}


def guard(db, a, raw):
    result = compare(db, a.strategy, a.revision, raw)
    hits = result["exact"]
    if hits and not any(x["id"] == a.parent and x["strategy"] == a.strategy for x in hits):
        match = hits[0]
        raise sqlite3.IntegrityError(
            f"Duplicate experiment {match['id']} ({match['state']}, {match['reason']}). "
            "Use preflight for history or link an intentional repeat with --parent.")
    if hits:
        result["status"] = "REPEAT"
    return result
