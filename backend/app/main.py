from fastapi import FastAPI

app = FastAPI(title="Privacy-First WhatsApp Front Desk")


@app.get("/health")
def health():
    return {"status": "ok"}