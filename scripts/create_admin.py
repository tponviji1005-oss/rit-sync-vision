"""
Create an admin account for RIT-Sync Vision.

Usage:
    python scripts/create_admin.py --username admin --email admin@example.edu
    (the password is asked for interactively, or read from RIT_ADMIN_PASSWORD)

Uses DATABASE_URL from .env / the environment, like the backend.
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an admin user")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", default="System Administrator")
    args = parser.parse_args()

    password = os.environ.get("RIT_ADMIN_PASSWORD")
    if not password:
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Repeat password: "):
            print("Passwords do not match.", file=sys.stderr)
            return 1

    from backend.app.core.bootstrap import create_admin
    from backend.app.database.session import get_db

    gen = get_db()
    db = next(gen)
    try:
        user = create_admin(db, args.username, password, args.email, args.full_name)
    except ValueError as exc:
        print(f"Admin not created: {exc}", file=sys.stderr)
        return 1
    finally:
        gen.close()
    print(f"Admin '{user.username}' created (id {user.id}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
