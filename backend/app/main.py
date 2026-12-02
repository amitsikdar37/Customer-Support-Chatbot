from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db.postgres import check_postgres_health, close_db, init_db
from app.db.redis_client import close_redis, get_redis
from app.routes.mock_store import router as mock_store_router
from app.routes.ops import router as ops_router
from app.routes.webhooks import router as webhooks_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield
    await close_db()
    await close_redis()


app = FastAPI(title="Privacy-First WhatsApp Front Desk", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(mock_store_router)
app.include_router(ops_router)
app.include_router(webhooks_router)


@app.get("/health")
async def health():
    pg_ok = await check_postgres_health()
    try:
        redis_ok = bool(await get_redis().ping())
    except Exception:
        redis_ok = False
    return {"status": "ok" if (pg_ok and redis_ok) else "degraded", "postgres": pg_ok, "redis": redis_ok}