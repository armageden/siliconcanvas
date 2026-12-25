#!/usr/bin/env python3
"""Lightweight documentation check for SiliconCanvas.

Checks local Markdown links, required repo paths, and the AGENTS.md budget.
This is intentionally smaller than a full docs/NN-* validator because this
repository uses the Micro tier: README plus two reference docs and AGENTS.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
IGNORED_PREFIXES = ("http://", "https://", "mailto:", "#")
REQUIRED_PATHS = (
    "README.md",
    "AGENTS.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "LICENSE",
    "pyproject.toml",
    "bin/siliconcanvas",
    "bin/siliconcanvas.cmd",
    "siliconcanvas/cli.py",
    "siliconcanvas/gui/__init__.py",
    "siliconcanvas/data/default.rul",
    "scripts/verify.py",
    "scripts/docs-check.py",
    "docs/FORMATS.md",
    "docs/REVERSE_ENGINEERING.md",
    "docs/DESIGN_RESEARCH.md",
    "tests",
)
EXECUTABLE_PATHS = ("bin/siliconcanvas", "scripts/verify.py", "scripts/docs-check.py")
AGENTS_MAX_LINES = 120


def markdown_files(root: Path) -> list[Path]:
    names = ("README.md", "AGENTS.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md", "CHANGELOG.md")
    files = [root / name for name in names]
    docs = root / "docs"
    if docs.is_dir():
        excluded = {"site", "_build", "build", "node_modules", "assets"}
        for path in sorted(docs.rglob("*.md")):
            rel_parts = path.relative_to(docs).parts[:-1]
            if any(part in excluded for part in rel_parts):
                continue
            files.append(path)
    return [p for p in files if p.is_file()]


def check(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for rel in REQUIRED_PATHS:
        if not (root / rel).exists():
            errors.append(f"missing required path: {rel}")
    for rel in EXECUTABLE_PATHS:
        p = root / rel
        if p.is_file() and not os.access(p, os.X_OK):
            errors.append(f"not executable: {rel}")

    readme = root / "README.md"
    if readme.is_file():
        text = readme.read_text(encoding="utf-8")
        for target in ("docs/FORMATS.md", "docs/REVERSE_ENGINEERING.md", "docs/DESIGN_RESEARCH.md"):
            if target not in text:
                errors.append(f"README.md does not reference {target}")

    agents = root / "AGENTS.md"
    if agents.is_file():
        lines = agents.read_text(encoding="utf-8").splitlines()
        if len(lines) > AGENTS_MAX_LINES:
            errors.append(f"AGENTS.md is {len(lines)} lines (limit {AGENTS_MAX_LINES})")

    for doc in markdown_files(root):
        text = doc.read_text(encoding="utf-8")
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip()
            if not target or target.startswith(IGNORED_PREFIXES):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            candidate = (doc.parent / path_part).resolve()
            if not candidate.exists():
                rel_doc = doc.relative_to(root)
                errors.append(f"{rel_doc}: broken link {target}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check SiliconCanvas documentation links and paths")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    errors = check(root)
    result = {
        "ok": not errors,
        "root": str(root),
        "markdown_files": [str(p.relative_to(root)) for p in markdown_files(root)],
        "errors": errors,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        count = len(result["markdown_files"])
        if errors:
            for err in errors:
                print(f"error: {err}", file=sys.stderr)
            print(f"docs-check: FAIL ({count} markdown files, {len(errors)} errors)")
        else:
            print(f"docs-check: OK ({count} markdown files, 0 errors)")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
