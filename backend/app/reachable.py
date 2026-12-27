"""`python -m app.reachable` exits with 0 when the database answers. Used by start.sh."""
import asyncio
import sys

from sqlalchemy import text

from app.database import engine


async def reachable() -> bool:
    try:
        async with asyncio.timeout(30), engine.connect() as conn:  # a sleeping Neon database needs a moment to wake
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        print(f"Database not reachable: {type(e).__name__}", file=sys.stderr)
        return False


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(reachable()) else 1)
