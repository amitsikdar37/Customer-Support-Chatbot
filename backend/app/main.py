from fastapi import FastAPI
from app.routes.mock_store import router as mock_store_router

app = FastAPI(title="Privacy-First WhatsApp Front Desk")
app.include_router(mock_store_router)


@app.get("/health")
def health():
    return {"status": "ok"}