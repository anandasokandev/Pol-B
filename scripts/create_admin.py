"""Secure CLI command to create the first Super Admin user."""

import argparse
import asyncio
import getpass
import re
import sys

from app.common.constants import MIN_PASSWORD_LENGTH
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal, close_db_engine
from app.modules.users.models import User
from app.modules.users.repository import UserRepository

PHONE_PATTERN = re.compile(r"^\+?\d{10,15}$")


async def create_superadmin(
    name: str,
    phone: str,
    password: str,
    email: str | None = None,
) -> None:
    """Create a Super Admin account with an Argon2-hashed password."""
    clean_phone = phone.strip()
    if not PHONE_PATTERN.match(clean_phone):
        raise ValueError("Phone number must be 10 to 15 digits (optionally starting with '+').")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")

    normalized_email = email.strip().lower() if email and email.strip() else None

    async with AsyncSessionLocal() as session:
        repo = UserRepository(session)
        existing_phone = await repo.get_by_phone(clean_phone)
        if existing_phone is not None:
            print(f"User with phone '{clean_phone}' already exists.", file=sys.stderr)
            sys.exit(1)

        if normalized_email is not None:
            existing_email = await repo.get_by_email(normalized_email)
            if existing_email is not None:
                print(f"User with email '{normalized_email}' already exists.", file=sys.stderr)
                sys.exit(1)

        superadmin = User(
            name=name.strip(),
            phone=clean_phone,
            email=normalized_email,
            password_hash=hash_password(password),
            is_superadmin=True,
            is_active=True,
        )
        await repo.create(superadmin)
        await session.commit()
        print(
            f"Super Admin '{superadmin.name}' (phone={superadmin.phone}, "
            f"id={superadmin.id}) created successfully."
        )


def main() -> None:
    """Parse CLI arguments and prompt securely for password."""
    parser = argparse.ArgumentParser(description="Create the first Super Admin user.")
    parser.add_argument("--name", help="Super Admin full name")
    parser.add_argument("--phone", help="Super Admin phone number (e.g., 9876543210)")
    parser.add_argument("--email", default=None, help="Optional email address")
    args = parser.parse_args()

    name = args.name or input("Super Admin name: ").strip()
    phone = args.phone or input("Phone number: ").strip()
    email = (
        args.email
        if args.email is not None
        else input("Email (optional, press Enter to skip): ").strip()
    )
    password = getpass.getpass("Password: ")
    confirm = getpass.getpass("Confirm password: ")

    if password != confirm:
        print("Passwords do not match.", file=sys.stderr)
        sys.exit(1)

    async def _runner() -> None:
        try:
            await create_superadmin(
                name=name,
                phone=phone,
                password=password,
                email=email or None,
            )
        finally:
            await close_db_engine()

    asyncio.run(_runner())


if __name__ == "__main__":
    main()
