from collections.abc import AsyncGenerator
import uuid
from fastapi import Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal

# Deterministic default user for development/local chief-of-staff mode
DEFAULT_DEV_USER_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


def get_current_user_id(
    x_user_id: str | None = Header(default=None, alias="X-User-ID"),
) -> uuid.UUID:
    """Extract authenticated user_id from headers.
    Falls back to deterministic default user for local single-tenant mode.
    """
    if x_user_id:
        try:
            return uuid.UUID(x_user_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid X-User-ID header format. Must be a valid UUID.",
            )
    return DEFAULT_DEV_USER_ID
