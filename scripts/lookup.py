"""Search local Lean trees for literal text without loading any modules."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re

DECL = re.compile(r"^(?:@\[.*?\]\s*)*(?:(?:private|protected|noncomputable|public)\s+)*"
                  r"(?:theorem|lemma|def|abbrev|instance|structure|class|axiom)\b")


def paths(root):
    if root.is_file() and root.suffix == ".lean":
        yield root
        return
    if not root.is_dir():
        raise ValueError(f"expected a Lean file or source directory: {root}")

    def fail(error):
        raise error

    for directory, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            path = Path(directory) / name
            if name.endswith(".lean") and not path.is_symlink() and path.is_file():
                yield path


def lookup(roots, terms, limit=10):
    """Limit each root separately so a broad Mathlib hit cannot hide a smaller project."""
    if limit < 1 or not terms or any(not t.strip() for t in terms):
        raise ValueError("supply nonblank terms and a positive --limit")
    needles = [t.casefold() for t in terms]
    results = []
    for root in roots:
        declarations, mentions = [], []
        scanned = hits = 0
        for path in paths(root):
            scanned += 1
            digest = hashlib.sha256()
            first_decl, first_mention = len(declarations), len(mentions)
            with path.open("rb") as source:
                for number, raw in enumerate(source, 1):
                    digest.update(raw)
                    line = raw.decode("utf-8")
                    folded = line.casefold()
                    if not all(term in folded for term in needles):
                        continue
                    hits += 1
                    text = line.strip()
                    bucket = declarations if DECL.match(text) else mentions
                    if len(bucket) < limit:
                        bucket.append({"path": str(path), "line": number, "text": text})
            for hit in declarations[first_decl:] + mentions[first_mention:]:
                hit["sha256"] = digest.hexdigest()
        results.append({"root": str(root), "files": scanned, "hits": hits,
                        "matches": (declarations + mentions)[:limit]})
    return {"terms": terms, "sources": results}
