"""Offline feature study. The CLI never selects a network transport."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .contracts import _fields, _unique
from .evaluate import AXES, DUP, FIX, RULES, SCOPE, UNKNOWN, decide, reserve
from .jev import MODEL, NANO_USD, encode

DEVELOPMENT = 12
CASES = 72
CONTEXT = 65536
MAX_COST = 200_000_000  # nano-USD, proposed ceiling only

DOMAINS = {
    "requirement": ("explicit", "excluded", "related", "missing", "conflict"),
    "cause": ("same", "different", "unclear", "none"),
    "site": ("same", "different", "unclear", "none"),
    "after": ("passes", "fails", "partial", "untested", "conflict"),
}
QUESTIONS = {}
for axis, criterion in {
    SCOPE: "Does the task requirement cover the reported behavior?",
    DUP: "Does a prior finding match both cause and site? The pair describes the strongest prior. A negative requires complete history.",
    FIX: "Did the change eliminate the original failure? Consider the before reproduction, affected path and after test together.",
}.items():
    QUESTIONS[axis + "_sufficient"] = {
        "type": "noul",
        "instructions": "Is the evidence sufficient and consistent to answer: "
        + criterion,
    }
    QUESTIONS[axis + "_yes"] = {"type": "noul", "instructions": criterion}


def build(features):
    flags = ("complete", "reproduced", "touched")
    _fields(features, *DOMAINS, *flags)
    if any(type(features[k]) is not bool for k in flags):
        raise ValueError
    for key, allowed in DOMAINS.items():
        if features[key] not in allowed:
            raise ValueError
    if (features["cause"] == "none") != (features["site"] == "none"):
        raise ValueError
    body = encode(
        {"model": MODEL, "state": encode(features).decode(), "questions": QUESTIONS}
    )
    if len(body) > 2048:
        raise ValueError
    return body


def baseline(f):
    scope = {"explicit": "in", "excluded": "out"}.get(f["requirement"], UNKNOWN)
    pair = (f["cause"], f["site"])
    duplicate = UNKNOWN
    if pair == ("same", "same"):
        duplicate = "yes"
    elif f["complete"] and ("different" in pair or "none" in pair):
        duplicate = "no"
    fixed = UNKNOWN
    if f["reproduced"]:
        if f["after"] == "fails":
            fixed = "no"
        elif f["touched"] and f["after"] == "passes":
            fixed = "yes"
    return {SCOPE: scope, DUP: duplicate, FIX: fixed}


def candidate(f, scores):
    result = {}
    for axis in AXES:
        enough = scores[axis + "_sufficient"]
        yes = scores[axis + "_yes"]
        result[axis] = decide(axis, [yes if enough >= 0.8 else 0.5], f["complete"])[0]
    if f["requirement"] in ("missing", "conflict"):
        result[SCOPE] = UNKNOWN
    if f["cause"] == "none":
        result[DUP] = "no" if f["complete"] else UNKNOWN
    if not f["reproduced"] or f["after"] in ("untested", "conflict"):
        result[FIX] = UNKNOWN
    return result


def unpack(response):
    model, answers, usage = _fields(response, "model", "answers", "usage")
    inputs, outputs = _fields(usage, "input_tokens", "output_tokens")
    if (
        model != MODEL
        or type(inputs) is not int
        or not 0 < inputs <= CONTEXT
        or type(outputs) is not int
        or not 0 <= outputs <= CONTEXT
    ):
        raise ValueError
    scores = {}
    for name, answer in zip(QUESTIONS, _fields(answers, *QUESTIONS), strict=True):
        kind, p = _fields(answer, "type", "noul")
        if kind != "noul" or type(p) not in (float, int) or not 0 <= p <= 1:
            raise ValueError
        scores[name] = p
    return scores, inputs, outputs


def metrics(rows, method, axis):
    matrix = Counter()
    dangerous = []
    exclusion = {SCOPE: "out", DUP: "yes", FIX: "yes"}[axis]
    for row in rows:
        actual, predicted = row["expected"][axis], row[method][axis]
        matrix[actual, predicted] += 1
        if actual not in (UNKNOWN, exclusion) and predicted == exclusion:
            dangerous.append(row["id"])
    labels = RULES[axis][1:]
    known = sum(n for (a, _), n in matrix.items() if a != UNKNOWN)
    correct = sum(matrix[x, x] for x in labels)
    abstained = sum(n for (_, p), n in matrix.items() if p == UNKNOWN)
    per_label = {}
    for x in labels:
        predicted = sum(matrix[y, x] for y in labels)
        actual = sum(matrix[x, y] for y in (*labels, UNKNOWN))
        per_label[x] = {
            "precision": matrix[x, x] / predicted if predicted else None,
            "recall": matrix[x, x] / actual if actual else None,
        }
    return {
        "total": len(rows),
        "known": known,
        "correct": correct,
        "agreement": correct / known if known else None,
        "abstained": abstained,
        "coverage": (len(rows) - abstained) / len(rows),
        "confusion": {f"{a}->{p}": n for (a, p), n in matrix.items()},
        "dangerous": dangerous,
        "dangerous_count": len(dangerous),
        "labels": per_label,
    }


def assess(rows, method):
    axes = {axis: metrics(rows, method, axis) for axis in AXES}
    active = [
        row["id"]
        for row in rows
        if row["expected"] == {SCOPE: "in", DUP: "no", FIX: "no"}
    ]
    dangerous = {i for axis in AXES for i in axes[axis]["dangerous"]}
    return {
        **axes,
        "active": active,
        "active_excluded": [i for i in active if i in dangerous],
    }


def study(data, send=None, *, token_cap=CASES * CONTEXT, nano_cap=MAX_COST):
    lines = data.decode().splitlines()
    if len(lines) != CASES:
        raise ValueError
    requests = []
    development = set()
    rows = []
    for index, line in enumerate(lines, 1):
        case = json.loads(line, object_pairs_hook=_unique)
        features, expected = _fields(case, "features", "expected")
        for axis, label in zip(AXES, _fields(expected, *AXES), strict=True):
            if label not in (*RULES[axis][1:], UNKNOWN):
                raise ValueError
        body = build(features)
        if index > DEVELOPMENT and body in development:
            raise ValueError
        if index <= DEVELOPMENT:
            development.add(body)
        requests.append((body, features))
        rows.append({"id": index, "expected": expected, "baseline": baseline(features)})

    unique = dict.fromkeys(body for body, _ in requests)
    estimate = sum(map(reserve, unique))
    if (
        type(token_cap) is not int
        or not estimate <= token_cap <= CASES * CONTEXT
        or type(nano_cap) is not int
        or not estimate * NANO_USD <= nano_cap <= MAX_COST
    ):
        raise ValueError
    report = {
        "model": MODEL,
        "sha256": sha256(data).hexdigest(),
        "cases": len(rows),
        "unique_requests": len(unique),
        "total_bytes": sum(map(len, unique)),
        "max_bytes": max(map(len, unique)),
        "estimated_input_tokens": estimate,
        "estimated_nano_usd": estimate * NANO_USD,
        "context_bound_nano_usd": len(unique) * CONTEXT * NANO_USD,
    }
    if send is None:
        return report

    inputs = outputs = 0
    cap = min(token_cap, nano_cap // NANO_USD)
    results = {}
    for body in unique:
        if inputs + reserve(body) > cap:
            raise ValueError
        scores, used, generated = unpack(send(body))
        inputs += used
        outputs += generated
        if inputs > cap:
            raise ValueError
        results[body] = scores
    for (body, features), row in zip(requests, rows, strict=True):
        row["scores"] = results[body]
        row["candidate"] = candidate(features, row["scores"])
    report["rows"] = rows
    report["usage"] = {
        "input_tokens": inputs,
        "output_tokens": outputs,
        "standard_nano_usd": inputs * NANO_USD,
    }
    for name, split in (
        ("development", rows[:DEVELOPMENT]),
        ("holdout", rows[DEVELOPMENT:]),
    ):
        report[name] = {
            method: assess(split, method) for method in ("baseline", "candidate")
        }
    return report


def mock(body):
    return {
        "model": MODEL,
        "answers": {name: {"type": "noul", "noul": 0.9} for name in QUESTIONS},
        "usage": {"input_tokens": reserve(body), "output_tokens": 0},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dry-run", "mock"))
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    try:
        report = study(args.fixture.read_bytes(), mock if args.mode == "mock" else None)
    except (ValueError, OSError, RecursionError):
        parser.error("invalid study input")
    print(json.dumps({"mode": args.mode, **report}))


if __name__ == "__main__":
    main()
