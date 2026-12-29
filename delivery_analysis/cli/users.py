"""`delivery-analysis users`: manage who may sign in to the web app from the command line.

The administrator is created here (`users add EMAIL --admin`); `--role admin|viewer_all|viewer_qa|viewer_delivery` sets the role; the admin screen in the app manages everyone else.
"""
from __future__ import annotations

import argparse

from delivery_analysis.settings import Settings
from delivery_analysis.store import app_users
from delivery_analysis.store.db import connect, migrate


def register(commands) -> None:
    users = commands.add_parser("users", help="Manage who may sign in to the web app")
    actions = users.add_subparsers(dest="users_command", metavar="<action>", required=True)
    add = actions.add_parser("add", help="Allow an email and print its one-time password")
    add.add_argument("email")
    add.add_argument("--admin", action="store_true", help="Shorthand for --role admin")
    add.add_argument(
        "--role", choices=app_users.ROLES, default=None,
        help="admin, viewer_all (default), viewer_qa (QA pages only) or viewer_delivery (Delivery and QA pages only)",
    )
    actions.add_parser("list", help="Show allowed emails")
    reset = actions.add_parser("reset", help="Print a new one-time password for an email and sign it out")
    reset.add_argument("email")
    remove = actions.add_parser("remove", help="Stop allowing an email and sign it out")
    remove.add_argument("email")


def run(args: argparse.Namespace, settings: Settings) -> int:
    conn = connect(settings.db_path)
    try:
        migrate(conn)
        action = args.users_command
        if action == "list":
            users = app_users.list_users(conn)
            if not users:
                print("Nobody is allowed yet. Add the administrator with: users add EMAIL --admin")
            for user in users:
                role = user.get("role") or ("admin" if user["is_admin"] else "viewer_all")
                flags = [role] + (["must change password"] if user["must_change_password"] else [])
                print(user["email"] + (f"  ({', '.join(flags)})" if flags else ""))
            return 0
        if action == "add":
            password = app_users.add_user(conn, args.email, is_admin=args.admin, role=args.role)
            as_admin = args.admin or args.role == "admin"
            role_note = " as administrator" if as_admin else f" as {args.role or 'viewer_all'}"
            print(f"Added {app_users.normalise_email(args.email)}{role_note}.")
            print(f"One-time password (shown once, must be changed at first sign-in): {password}")
            return 0
        if action == "reset":
            password = app_users.reset_password(conn, args.email)
            print(f"New one-time password for {args.email.strip().lower()} (shown once): {password}")
            return 0
        if action == "remove":
            print("Removed." if app_users.remove_user(conn, args.email) else "Not on the list.")
            return 0
        raise ValueError(f"Unknown users action {action!r}.")
    except (ValueError, LookupError) as exc:
        print(str(exc))
        return 2
    finally:
        conn.close()
