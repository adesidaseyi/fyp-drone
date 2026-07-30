"""One-off CLI to create an operator account.

There's no signup endpoint on purpose — this is the only way accounts get
created. Run it once for the pilot, again for any observer/admin accounts.

Usage:
    uv run python -m app.seed_user <username> <password> <role> [--force]

role is one of: pilot, observer, admin. Since exactly one account may hold
the pilot role, re-seeding a pilot requires --force (which replaces the
existing pilot account) rather than silently creating a second one.
"""

from __future__ import annotations

import sys

from dotenv import load_dotenv

load_dotenv()  # must run before `app.auth` (imported below) reads JWT_SECRET at import time

from app.auth import hash_password
from app.db import create_user, delete_user, get_user_by_username, init_db, list_usernames_by_role

VALID_ROLES = ("pilot", "observer", "admin")


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--force"]
    force = "--force" in argv

    if len(args) != 3:
        print("Usage: uv run python -m app.seed_user <username> <password> <role> [--force]")
        print(f"  role must be one of: {', '.join(VALID_ROLES)}")
        return 1

    username, password, role = args
    if role not in VALID_ROLES:
        print(f"Invalid role {role!r} — must be one of: {', '.join(VALID_ROLES)}")
        return 1

    init_db()

    if get_user_by_username(username) is not None:
        print(f"User {username!r} already exists.")
        return 1

    if role == "pilot":
        existing = list_usernames_by_role("pilot")
        if existing and not force:
            print(f"A pilot account already exists ({', '.join(existing)}). Re-run with --force to replace it.")
            return 1
        if existing and force:
            for name in existing:
                delete_user(name)
            print(f"Removed existing pilot account(s): {', '.join(existing)}")

    create_user(username, hash_password(password), role)
    print(f"Created {role} account {username!r}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
