"""Replay the production decision function offline without calling an external model."""

import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
from zipfile import ZipFile

from app.agent.language import detect
from app.agent.outcome import decide


def predict(row, day):
    lang = {"hinglish": "hi-Latn"}.get(row["language"], row["language"])
    reason = row["reason_code"]
    state = {
        "pending": {"CUSTOMER_REFUSED": "rto", "COD_NOT_READY": "prepaid"}.get(reason)
    }
    if not row["customer_turns"]:
        return "no_reply"
    for turn in row["customer_turns"]:
        lang = detect(turn, lang)
        action, state, _ = decide(
            turn,
            lang,
            reason,
            state,
            {"city": row["city"]},
            lambda pin: True,
            day,
            use_model=False,
        )
        if action:
            return action
    return state.get("topic", "pending")


def run(lines, day, cost):
    groups = defaultdict(list)
    rescued = 0
    for line in lines:
        if not line.strip():
            continue
        row = json.loads(line)
        predicted = predict(row, day)
        correct = predicted == row["gold"]["action"]
        rescued += int(
            correct and predicted in {"reattempt", "address_update", "prepaid"}
        )
        for key in ("overall", row["language"], row["reason_code"]):
            groups[key].append(correct)
    for key, values in sorted(groups.items()):
        print(f"{key}: {sum(values)}/{len(values)} ({sum(values)/len(values):.2%})")
    print("Correct rescue actions:", rescued)
    print("INR per rescue:", round(cost / rescued, 4) if rescued else "undefined")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "source", nargs="?", type=Path, default=Path("data/sample_conversations.jsonl")
    )
    parser.add_argument("--day", type=date.fromisoformat, default=date(2026, 12, 21))
    parser.add_argument("--total-inr", type=float, default=0.0)
    args = parser.parse_args()
    if args.source.suffix == ".zip":
        with ZipFile(args.source) as pack, pack.open(
            "sample_conversations.jsonl"
        ) as lines:
            run(lines, args.day, args.total_inr)
    else:
        with args.source.open(encoding="utf8") as lines:
            run(lines, args.day, args.total_inr)
