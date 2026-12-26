"""Count distinct complete, directly deliverable problems per million recorded tokens."""

import argparse
import json
from pathlib import Path
import re

from priorities import BUDGET


def summarize_batch(batch):
    if not isinstance(batch, dict) or not isinstance(batch.get("checks"), list):
        raise ValueError("supply a batch object with a checks array")
    tokens = batch.get("total_tokens")
    if tokens is not None and (type(tokens) is not int or tokens <= 0):
        raise ValueError("total_tokens must be a positive integer or null")
    ready = set()
    for row in batch["checks"]:
        if not isinstance(row, dict) or not isinstance(row.get("problem"), str):
            raise ValueError("each check needs a problem ID")
        slug = row["problem"].strip().lower()
        if re.fullmatch(r"a[0-9]{6}", slug):
            slug = "oeis-" + slug
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            continue  # For example, a reduction branch ending in .R1.H2.
        size = row.get("proof_bytes")
        # direct_ready is a separate human review of the full target and current rules.
        if (row.get("direct_ready") is True and row.get("accepted") is True
                and row.get("verdict") == "accepted" and row.get("unchanged") is True
                and type(row.get("exit_code")) is int and row["exit_code"] == 0
                and type(size) is int and 0 < size <= BUDGET
                and isinstance(row.get("sha256"), str)
                and re.fullmatch(r"[a-fA-F0-9]{64}", row["sha256"])):
            ready.add(slug)
    return dict(total_tokens=tokens, ready_count=len(ready), problems=sorted(ready),
                per_million_tokens=round(len(ready) * 1_000_000 / tokens, 6) if tokens else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(summarize_batch(json.loads(args.batch.read_text(encoding="utf-8")))))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
