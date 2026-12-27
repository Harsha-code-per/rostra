import logging
from contextlib import asynccontextmanager
from fastapi.encoders import jsonable_encoder
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from app.config import settings
from app.database import engine, Base
from app.api.router import api_router
from app.bootstrap import bootstrap_super_admin
from app.core.limiter import limiter
from app.mcp_server import attach, mcp_app
from app.seed import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.is_production:
        # Schema is managed by Alembic; no demo data in production.
        try:
            await bootstrap_super_admin()
        except Exception:
            logging.exception("Could not check for the platform owner; the next start tries again")
    else:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await seed_database()
    async with mcp_app.router.lifespan_context(mcp_app):
        yield
    await engine.dispose()


logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s: %(message)s")

_docs = settings.API_DOCS_ENABLED or not settings.is_production

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json" if _docs else None,
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS
origins = settings.CORS_ORIGINS if isinstance(settings.CORS_ORIGINS, list) else [settings.CORS_ORIGINS]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins if "*" not in origins else ["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# Exception handlers
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": jsonable_encoder(exc.errors(), custom_encoder={Exception: str}), "message": "Validation Error"},
    )


# Mount API Router
app.include_router(api_router, prefix=settings.API_V1_STR)
attach(app)


@app.get("/", tags=["Health"])
async def root():
    return {
        "service": "Rostra API",
        "version": settings.VERSION,
        "status": "online",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", tags=["Health"])
async def health_check():
    """Hosts call this every few seconds. It must not touch the database, which could then never go to sleep."""
    return {"status": "healthy", "environment": settings.ENVIRONMENT}


@app.get("/health/database", tags=["Health"])
async def database_check():
    """For people looking into a problem, not for monitors."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unhealthy", "database": "unreachable"})
    return {"status": "healthy", "database": "connected"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
