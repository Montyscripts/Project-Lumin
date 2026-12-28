#!/usr/bin/env python3
"""One-shot USER.md name check for the note-import flow (Dec 27, 2026).

POST /api/context/import runs this script on an imported USER.md so
the import can warn — plainly, at import time — when the Name line
would not parse. It uses the EXACT parser the agent answers from
(core.profile.parse_user_profile), so the check can never disagree
with what "what is my name?" will do later: a one-word name
("Name: Jordan"), a placeholder, or a missing Name line all yield
name=null here, just as they do in the agent.

Usage:
    python tools/profile_name_check.py <user-md-file>

Prints exactly one JSON object to stdout:
    {"name": "Jordan Parker" | null, "location": "..." | null}
Errors go to stderr and exit non-zero, so the server can report the
check itself as unavailable instead of guessing at the result.
"""

import json
import os
import sys
from typing import NoReturn

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def fail(message: str, code: int = 1) -> NoReturn:
    print(f"profile_name_check: {message}", file=sys.stderr)
    raise SystemExit(code)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        fail("usage: profile_name_check.py <user-md-file>")
    path = args[0]
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        fail(f"could not read {path}: {exc}")

    try:
        from core.profile import parse_user_profile
    except Exception as exc:  # the parser itself is unavailable
        fail(f"profile parser unavailable: {exc}")

    profile = parse_user_profile(text)
    facts = profile.identity_facts()
    name, location = facts if facts else (None, None)
    print(json.dumps({"name": name, "location": location}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
