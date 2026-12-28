import logging, threading
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from .config import settings
from .db import SessionLocal
from .models import Document
from .routers import auth, documents, knowledge, practice
from .services import ingest

logging.basicConfig(level=logging.INFO)


def resume():
    """Finish documents that were interrupted by a restart."""
    with SessionLocal() as db:
        ids = list(db.scalars(select(Document.id).where(Document.status.in_(["queued", "processing"]))))
    for i in ids:
        ingest.process(i)


@asynccontextmanager
async def lifespan(app):
    threading.Thread(target=resume, daemon=True).start()
    yield


prod = settings.environment == "production"
app = FastAPI(title="LexiCore API", version="0.1.0", lifespan=lifespan, docs_url=None if prod else "/api/docs", openapi_url=None if prod else "/api/openapi.json", redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()], allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
    if prod:
        r.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return r


@app.get("/api/health")
def health():
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok"}


for m in (auth, practice, documents, knowledge):
    app.include_router(m.router)
