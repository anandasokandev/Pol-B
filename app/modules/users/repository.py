"""Database repository for user queries."""

import uuid

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import SortOrder
from app.modules.users.models import User
from app.modules.users.schemas import UserSortField


class UserRepository:
    """Encapsulates all database operations for the User model."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        """Fetch a user by UUID."""
        stmt = select(User).where(User.id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_phone(self, phone: str) -> User | None:
        """Fetch a user by phone number."""
        stmt = select(User).where(User.phone == phone.strip())
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        """Fetch a user by normalized email."""
        stmt = select(User).where(func.lower(User.email) == email.lower())
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_users(
        self,
        *,
        offset: int,
        limit: int,
        search: str | None = None,
        is_active: bool | None = None,
        is_superadmin: bool | None = None,
        sort_by: UserSortField = UserSortField.CREATED_AT,
        sort_order: SortOrder = SortOrder.DESC,
    ) -> tuple[list[User], int]:
        """Return paginated users and total matching count."""
        filters = []

        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    User.name.ilike(pattern),
                    User.phone.ilike(pattern),
                    User.email.ilike(pattern),
                )
            )
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if is_superadmin is not None:
            filters.append(User.is_superadmin.is_(is_superadmin))

        count_stmt = select(func.count(User.id)).where(*filters)
        total_records = (await self.session.execute(count_stmt)).scalar_one()

        sort_column_map = {
            UserSortField.CREATED_AT: User.created_at,
            UserSortField.UPDATED_AT: User.updated_at,
            UserSortField.NAME: User.name,
            UserSortField.PHONE: User.phone,
            UserSortField.IS_ACTIVE: User.is_active,
        }
        sort_col = sort_column_map[sort_by]
        order_expr = asc(sort_col) if sort_order == SortOrder.ASC else desc(sort_col)

        data_stmt = select(User).where(*filters).order_by(order_expr).offset(offset).limit(limit)
        users = list((await self.session.execute(data_stmt)).scalars().all())
        return users, total_records

    async def create(self, user: User) -> User:
        """Persist a new User instance."""
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user
