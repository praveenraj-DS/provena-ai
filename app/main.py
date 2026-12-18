from fastapi import FastAPI
from app.config import get_settings

app = FastAPI(title="Provena AI")

@app.get("/health")
def health():
    return {"status": "ok", "app": get_settings().app_name}