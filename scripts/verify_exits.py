#!/usr/bin/env python3
"""Verify each synthetic observation against independent implementations and expected states."""
import argparse
import csv
import io
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import astuple, fields
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python" / "src"))

from dirac_research import fingerprints as fp
from dirac_research.exit_policy import SCHEMA, SpotPlan, experiment, require
from dirac_research.exit_replay import Event, Replay, State
from dirac_research.quote_contract import strict_json


def line(*args):
    return " ".join(map(str, args))


def replay(plans, raw):
    rows, wire, cases = [], [], {}
    for n, text in enumerate(raw.decode("ascii").splitlines(), 1):
        text = text.split("#", 1)[0].strip()
        if not text:
            continue
        if text.startswith("case "):
            _, case, variant = text.split()
            require(case not in cases, "repeated case")
            cases[case] = variant
            plan = plans[variant]
            engine = Replay(plan)
            base = plan.created_ms
            wire.append(line("plan", SCHEMA, plan.lots, plan.limit_ticks, base, *astuple(plan.exit)))
            continue
        command, expected = text.split("|")
        if command.strip() == "restart":
            engine = engine.restart()
            status = "restart"
            event_id = ""
            wire.append(status)
        else:
            key, ms, kind, *tokens = command.split()
            event_id, now = int(key), base + int(ms)
            args = list(map(int, tokens))
            if kind == "bid":
                args[1] += base
            wire.append(line(event_id, now, kind, *args))
            event = Event(event_id, now, kind, tuple(args))
            before = engine.state.row()
            try:
                status = engine.apply(event)
            except ValueError:
                status = "reject"
            if status in ("duplicate", "reject"):
                require(before == engine.state.row(), "non-atomic transition")
        s = engine.state
        observed = line(status, s.position, s.reserved, s.covered, s.signal, s.desired_sale)
        require(observed == expected.strip(), f"{case} line {n}: {observed} vs {expected}")
        rows.append([case, variant, n, event_id, command.strip(), status, *s.row()])
    require(rows and set(cases.values()) == plans.keys(), "missing policy coverage")
    return rows, wire, cases


def verify(out=None, revision=None):
    config = strict_json(ROOT / "fixtures/exit10a.json")
    raw = (ROOT / "fixtures/exit10a.txt").read_bytes()
    require(set(config) == {"entry", "exit", "variants"}, "unknown fixture fields")
    plans = {name: SpotPlan.parse(config["entry"], {**config["exit"], **changes})
             for name, changes in config["variants"].items()}
    require(all(re.fullmatch("[a-z_]+", name) for name in plans), "bad variant")
    rows, wire, cases = replay(plans, raw)
    rust = subprocess.run(
        ["cargo", "run", "--quiet", "--locked", "--offline", "-p", "dirac-strategy",
         "--example", "exit_replay"], cwd=ROOT, input="\n".join(wire)+"\n",
        capture_output=False, stdout=subprocess.PIPE, check=True, text=True)
    for row, other in zip(rows, rust.stdout.splitlines(), strict=True):
        expected = line(*row[5:])
        require(expected == other, f"{row[:5]} Python {expected} Rust {other}")

    trace = io.StringIO()
    writer = csv.writer(trace, lineterminator="\n")
    writer.writerow(["case", "variant", "line", "event_id", "input", "status",
                     *(f.name for f in fields(State)), "open", "shortfall", "closed"])
    writer.writerows(rows)
    files = {"states.csv": trace.getvalue().encode()}
    # The input identity excludes the hand-written oracle and whitespace.
    inputs = [" ".join(x.split("|")[0].split()) for x in raw.decode().splitlines()
              if x.strip() and not x.strip().startswith("#")]
    files["events.txt"] = ("\n".join(inputs)+"\n").encode()
    dataset = sha256(files["events.txt"]).hexdigest()
    designs = {}
    if revision:
        require(re.fullmatch(r"[a-f0-9]{40}([a-f0-9]{24})?", revision), "need full revision")
    for name, plan in plans.items():
        spec = fp.encode(experiment(plan, dataset))
        files[f"{name}.json"] = (spec+"\n").encode()
        keys = fp.identity("synthetic-spot", revision or "", spec)
        if not revision:
            del keys["fingerprint"]
        designs[name] = keys
    require(len({x["design"] for x in designs.values()}) == len(plans), "duplicate design")
    report = dict(schema="dirac.exit-verification.v1", execution_authorized=False,
                  synthetic=True, revision=revision, designs=designs, cases=cases,
                  rows=len(rows), statuses=Counter(row[5] for row in rows),
                  reference_design=designs["one_hour"]["design"],
                  files={k: sha256(v).hexdigest() for k, v in files.items()})
    if out is not None:
        out.mkdir(parents=True, exist_ok=False)
        for name, content in files.items():
            (out / name).write_bytes(content)
        (out / "report.json").write_text(json.dumps(report, sort_keys=True, indent=2)+"\n")
    print(f"PASS: {len(cases)} synthetic spot cases, {len(rows)} matching Python/Rust states, "
          f"{len(designs)} exit designs, {report['statuses']['restart']} restart checks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--revision", help="Full Git ID for a committed run. Omit for design preview.")
    args = parser.parse_args()
    verify(args.out, args.revision)
