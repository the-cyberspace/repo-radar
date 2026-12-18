#!/usr/bin/env python3
"""Release checks (run in CI and before every release).

    python3 scripts/check_release.py [--tag vX.Y.Z] [--extra-words FILE]

* manifest version == CHANGELOG top entry (== tag when given)
* required attribution strings are present
* no private IP addresses, local paths or e-mail addresses in the published files
* --extra-words: a local, NOT committed file with words that must never appear
  (for example the maintainer's own address); one word per line
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
COMP = ROOT / "custom_components" / "notifier_for_github"
PUBLISHED = [
    *COMP.rglob("*.py"),
    *COMP.rglob("*.json"),
    *COMP.rglob("*.yaml"),
    *(ROOT / "tests").rglob("*.py"),
    ROOT / "README.md",
    ROOT / "CHANGELOG.md",
    ROOT / "hacs.json",
    *(ROOT / "docs").glob("*.md"),
    *(ROOT / "blueprints").rglob("*.yaml"),
    *(ROOT / "scripts").glob("*.py"),
]
PRIVATE_IP = re.compile(
    r"\b(?:10|127|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\b"
)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}(?:\.[a-z]{2,})*\b")
ALLOWED_EMAILS: set[str] = set()
IMAGE_SUFFIXES = (".png", ".jpg", ".svg")
TRADEMARK = "GitHub is a trademark of GitHub, Inc."
ATTRIBUTION = {
    ROOT / "README.md": [TRADEMARK, "not affiliated with", "Notifier for GitHub"],
    COMP / "manifest.json": ["Notifier for GitHub"],
}


def main() -> None:
    """Run all checks; exit non-zero on failure."""
    fail: list[str] = []
    version = json.loads((COMP / "manifest.json").read_text())["version"]
    top = re.search(r"^## (\d+\.\d+\.\d+)", (ROOT / "CHANGELOG.md").read_text(), re.M)
    if not top or top.group(1) != version:
        fail.append(f"CHANGELOG top entry does not match manifest version {version}")
    if "--tag" in sys.argv:
        tag = sys.argv[sys.argv.index("--tag") + 1]
        if tag.lstrip("v") != version:
            fail.append(f"tag {tag} does not match manifest version {version}")
    for path, needles in ATTRIBUTION.items():
        text = path.read_text(encoding="utf-8")
        fail.extend(
            f"{path.name}: attribution missing: {n}" for n in needles if n not in text
        )
    words: list[str] = []
    if "--extra-words" in sys.argv:
        src = Path(sys.argv[sys.argv.index("--extra-words") + 1])
        words = [w.strip().lower() for w in src.read_text().splitlines() if w.strip()]
    for path in PUBLISHED:
        if path.name == "check_release.py":
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT)
        if PRIVATE_IP.search(text):
            fail.append(f"{rel}: private IP address")
        for bad in ("/config/", "/local/", "/media/", "/root/", "/home/"):
            if bad in text:
                fail.append(f"{rel}: local path {bad}")
        for mail in EMAIL.findall(text):
            if mail.endswith(IMAGE_SUFFIXES) or mail in ALLOWED_EMAILS:
                continue
            if not mail.endswith("noreply.github.com"):
                fail.append(f"{rel}: e-mail address {mail}")
        low = text.lower()
        fail.extend(
            f"{rel}: forbidden word #{i}" for i, w in enumerate(words) if w in low
        )
    if fail:
        sys.exit("release checks failed:\n  " + "\n  ".join(fail))
    print(f"release checks OK ({version}, {len(PUBLISHED)} files)")


if __name__ == "__main__":
    main()
