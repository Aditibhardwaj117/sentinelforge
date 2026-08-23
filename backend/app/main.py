from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from app.core.db import Base, engine, SessionLocal
from app.core.config import settings
from app.api.routes import router
from app.services.bootstrap import bootstrap
from app.mcp.server import mcp

Base.metadata.create_all(bind=engine)

with SessionLocal() as db:
    bootstrap(db)

app = FastAPI(
    title="SentinelForge API",
    version="1.0.0",
    description="Privacy-first AI developer platform",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://sentinelforge-web.onrender.com",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
)


@app.middleware("http")
async def request_id(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or __import__("uuid").uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


app.include_router(router)

if mcp is not None:
    try:
        app.mount("/mcp", mcp.streamable_http_app())
    except AttributeError:
        pass


@app.get("/")
def root():
    return {
        "name": "SentinelForge",
        "docs": "/docs",
        "mcp": "/mcp",
    }