from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.formparsers import MultiPartParser

from app.config import settings
from app.middleware import RequestGuard
from app.routers import analyze, health
from app.services import model_loader

# Logging is deliberately configured to never include request bodies —
# PRD rule 13 ("Do not log raw images or sensitive image content").
logging.basicConfig(level=logging.INFO)

# Starlette writes uploads over 1 MB to a temp file. Photos must stay in
# memory, so raise that above the largest upload RequestGuard lets through.
# (The attribute was renamed in newer Starlette versions; set both.)
_IN_MEMORY_LIMIT = settings.max_upload_size_bytes + 1024 * 1024
MultiPartParser.max_file_size = _IN_MEMORY_LIMIT
MultiPartParser.spool_max_size = _IN_MEMORY_LIMIT


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    threading.Thread(target=model_loader.warm_up, daemon=True).start()
    yield


app = FastAPI(title=settings.app_name, version=settings.api_version, lifespan=lifespan)

# Last added runs first, so CORS wraps RequestGuard.
app.add_middleware(RequestGuard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(health.router, tags=["health"])
app.include_router(analyze.router, tags=["analyze"])
