import argparse
import asyncio
import getpass
import sys
from collections.abc import Sequence

from app.core.clock import utc_now
from app.db.session import dispose_engine, get_sessionmaker
from app.modules.auth.service import (
    CompanionNotFoundError,
    WeakPasswordError,
    reset_companion_password,
)


class PasswordMismatchError(ValueError):
    """Raised when the two prompted passwords differ."""


def _prompt_new_password() -> str:
    first = getpass.getpass("New password: ")
    second = getpass.getpass("Repeat new password: ")
    if first != second:
        raise PasswordMismatchError
    return first


async def _run_password_reset(username: str, new_password: str) -> None:
    try:
        async with get_sessionmaker()() as session:
            await reset_companion_password(
                session,
                username=username,
                new_password=new_password,
                now=utc_now(),
            )
    finally:
        await dispose_engine()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    reset = subparsers.add_parser(
        "reset-companion-password",
        help="Reset a companion password and revoke their sessions.",
    )
    reset.add_argument("--username", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command != "reset-companion-password":
        return 2

    try:
        new_password = _prompt_new_password()
    except PasswordMismatchError:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("Password entry cancelled.", file=sys.stderr)
        return 1

    try:
        asyncio.run(_run_password_reset(args.username, new_password))
    except CompanionNotFoundError:
        print("Companion account not found.", file=sys.stderr)
        return 1
    except WeakPasswordError:
        print("Password must be 8 to 128 characters.", file=sys.stderr)
        return 1
    except Exception:
        print("Password reset failed.", file=sys.stderr)
        return 1

    print("Companion password updated; all companion sessions were revoked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
