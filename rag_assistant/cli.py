from __future__ import annotations

import argparse
import getpass

from .core import add_user, initialize_database, validate_role


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage Role-Based RAG Assistant users.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create_user = subparsers.add_parser("create-user", help="Create a user account")
    create_user.add_argument("username")
    create_user.add_argument("--role", required=True, type=validate_role)
    args = parser.parse_args()

    initialize_database()
    password = getpass.getpass("Password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match.")
    try:
        add_user(args.username, password, args.role)
    except ValueError as error:
        parser.error(str(error))
    print(f"Created {args.role} user {args.username}.")
