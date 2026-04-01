"""Command-line interface for the Momence API client."""

import argparse
import json
import os
import sys

from momence.client import MomenceClient


def _get_client() -> MomenceClient:
    email = os.environ.get("MOMENCE_EMAIL")
    password = os.environ.get("MOMENCE_PASSWORD")
    if not email or not password:
        print(
            "Error: MOMENCE_EMAIL and MOMENCE_PASSWORD environment variables are required.",
            file=sys.stderr,
        )
        sys.exit(1)
    return MomenceClient(email, password)


def cmd_list_sessions(args: argparse.Namespace) -> None:
    """List available sessions for a studio."""
    client = _get_client()
    sessions = client.list_sessions(
        host_id=args.host_id,
        start=args.start,
        end=args.end,
    )
    json.dump(sessions, sys.stdout, indent=2)


def cmd_list_dates(args: argparse.Namespace) -> None:
    """List dates with available sessions."""
    client = _get_client()
    data = client.list_dates(host_id=args.host_id)
    json.dump(data, sys.stdout, indent=2)


def cmd_book(args: argparse.Namespace) -> None:
    """Book a session."""
    client = _get_client()
    result = client.book(
        session_id=args.session_id,
        host_id=args.host_id,
        membership_id=args.membership_id,
    )
    json.dump(result, sys.stdout, indent=2)


def cmd_cancel(args: argparse.Namespace) -> None:
    """Cancel a booking."""
    client = _get_client()
    result = client.cancel(booking_id=args.booking_id)
    json.dump(result, sys.stdout, indent=2)


def cmd_my_bookings(args: argparse.Namespace) -> None:
    """List upcoming bookings."""
    client = _get_client()
    data = client.my_bookings(host_id=args.host_id)
    json.dump(data, sys.stdout, indent=2)


def cmd_user(args: argparse.Namespace) -> None:
    """Show current user info."""
    client = _get_client()
    info = client.get_user()
    json.dump(info, sys.stdout, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="momence",
        description="Unofficial Momence API client — book and manage fitness classes",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # list-sessions
    ls = sub.add_parser("list-sessions", help="List available sessions for a studio")
    ls.add_argument("--host-id", required=True, type=int, help="Momence host (studio) ID")
    ls.add_argument("--start", help="Start date (YYYY-MM-DD), defaults to today")
    ls.add_argument("--end", help="End date (YYYY-MM-DD), defaults to 7 days from start")
    ls.set_defaults(func=cmd_list_sessions)

    # list-dates
    ld = sub.add_parser("list-dates", help="List dates with available sessions")
    ld.add_argument("--host-id", required=True, type=int, help="Momence host (studio) ID")
    ld.set_defaults(func=cmd_list_dates)

    # book
    bk = sub.add_parser("book", help="Book a session using your membership")
    bk.add_argument("--session-id", required=True, type=int, help="Session ID to book")
    bk.add_argument("--host-id", required=True, type=int, help="Momence host (studio) ID")
    bk.add_argument("--membership-id", type=int, help="Bought membership ID (auto-detected if omitted)")
    bk.set_defaults(func=cmd_book)

    # cancel
    cn = sub.add_parser("cancel", help="Cancel a booking")
    cn.add_argument("--booking-id", required=True, type=int, help="Session booking ID to cancel")
    cn.set_defaults(func=cmd_cancel)

    # my-bookings
    mb = sub.add_parser("my-bookings", help="List upcoming bookings")
    mb.add_argument("--host-id", type=int, help="Filter to a specific studio (optional)")
    mb.set_defaults(func=cmd_my_bookings)

    # user
    usr = sub.add_parser("user", help="Show current user info")
    usr.set_defaults(func=cmd_user)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
