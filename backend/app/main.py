from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.db.postgres import check_postgres_health, close_db, init_db
from app.db.redis_client import close_redis, get_redis
from app.routes.mock_store import router as mock_store_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Runs once when FastAPI starts
    await init_db()
    yield
    # Runs once when FastAPI shuts down
    await close_db()
    await close_redis()


app = FastAPI(title="Privacy-First WhatsApp Front Desk", lifespan=lifespan)
app.include_router(mock_store_router)


@app.get("/health")
async def health():
    pg_ok = await check_postgres_health()
    try:
        redis_ok = bool(await get_redis().ping())
    except Exception:
        redis_ok = False
    return {"status": "ok" if (pg_ok and redis_ok) else "degraded", "postgres": pg_ok, "redis": redis_ok}