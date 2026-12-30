"""CLI script to wipe all organisation, centre, subscription, and tenant data.

Keeps Super Admin accounts, subscription plans, and platform settings intact.
"""

import argparse
import asyncio
import sys

from sqlalchemy import delete, text

from app.db.session import AsyncSessionLocal, close_db_engine
from app.modules.users.models import User


async def cleanup_tenants() -> None:
    """Delete all tenant/organisation data while preserving Super Admins and plans."""
    async with AsyncSessionLocal() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE "
                "insurance_policies, "
                "insurance_enquiries, "
                "owner_settings, "
                "customers, "
                "bills, "
                "daily_closings, "
                "finance_transactions, "
                "puc_records, "
                "subscription_events, "
                "subscriptions, "
                "centre_staff, "
                "centres, "
                "organisations, "
                "refresh_tokens "
                "RESTART IDENTITY CASCADE"
            )
        )
        await session.execute(delete(User).where(User.is_superadmin.is_(False)))
        await session.commit()
    print(
        "Cleaned all organisations, centres, subscriptions, non-superadmin users, and tenant data."
    )


def main() -> None:
    """Confirm and run tenant data cleanup."""
    parser = argparse.ArgumentParser(
        description="Wipe all organisation, centre, subscription, and tenant data."
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip interactive confirmation prompt.",
    )
    args = parser.parse_args()

    if not args.yes:
        confirm = input(
            "This will DELETE ALL organisations, centres, subscriptions, and tenant records. "
            "Type 'DELETE' to confirm: "
        ).strip()
        if confirm != "DELETE":
            print("Aborted.", file=sys.stderr)
            sys.exit(1)

    async def _runner() -> None:
        try:
            await cleanup_tenants()
        finally:
            await close_db_engine()

    asyncio.run(_runner())


if __name__ == "__main__":
    main()
