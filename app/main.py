"""PambalaTech API - FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import auth, categories, codigo, products, seller
from app.core.config import settings
from app.core.database import get_engine

app = FastAPI(
    title="PambalaTech API",
    description="Marketplace angolano - backend API",
    version="0.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(categories.router, prefix=settings.API_V1_PREFIX)
app.include_router(products.router, prefix=settings.API_V1_PREFIX)
app.include_router(codigo.router, prefix=settings.API_V1_PREFIX)
app.include_router(seller.router, prefix=settings.API_V1_PREFIX)


@app.get("/health")
def health_check() -> JSONResponse:
    """Liveness/readiness probe.

    Returns 200 when the database is reachable, 503 otherwise. Never exposes
    connection strings, credentials or internal error details.
    """
    database_status = "connected"
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        database_status = "unavailable"

    if database_status == "connected":
        return JSONResponse(
            status_code=200,
            content={
                "status": "healthy",
                "service": settings.APP_NAME,
                "database": database_status,
            },
        )
    return JSONResponse(
        status_code=503,
        content={
            "status": "degraded",
            "service": settings.APP_NAME,
            "database": database_status,
        },
    )
