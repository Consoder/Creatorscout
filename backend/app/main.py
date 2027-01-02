from contextlib import asynccontextmanager
from threading import Event, Thread

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import helper
from .config import get_settings
from .db import AT_ONCE, SessionLocal
from .discovery.http import SourceError
from .guard import Bulkhead, Guard, setup_logs
from .pipeline import TransitionError
from .routers import ask, auth, campaigns, community, creators, operations, outreach
from .services.creators import BadAddress
from .services.jobs import AfterResponse, keep_sweeping
from .services.outreach import OutreachError


@asynccontextmanager
async def lifespan(_):
    setup_logs()
    stop = Event()
    if get_settings().task_mode == "thread":
        Thread(target=keep_sweeping, args=(stop,), daemon=True).start()
    Thread(target=helper.ranked, args=("warm up",), daemon=True).start()  # so the first visitor does not wait for it to load
    yield
    stop.set()


LIVE = get_settings().environment == "production"  # a public site does not publish the list of its endpoints
app = FastAPI(title="CreatorScout AI", version="0.1.0", lifespan=lifespan, docs_url=None if LIVE else "/api/docs", redoc_url=None, openapi_url=None if LIVE else "/api/openapi.json",
              description="Creator discovery, outreach and growth operations. Independent portfolio project.")
app.add_middleware(Bulkhead, at_once=AT_ONCE)
app.add_middleware(AfterResponse)
app.add_middleware(Guard)  # added last, so it runs first
for r in (ask, auth, campaigns, creators, outreach, community, operations):
    app.include_router(r.router, prefix="/api")


@app.exception_handler(TransitionError)
@app.exception_handler(OutreachError)
async def conflict(_: Request, e: Exception):
    return JSONResponse({"detail": str(e)}, 409)


@app.exception_handler(BadAddress)
@app.exception_handler(SourceError)
async def bad_source(_: Request, e: Exception):
    return JSONResponse({"detail": str(e)}, 422)


@app.get("/api/health")
def health():
    with SessionLocal() as db:
        db.execute(text("select 1"))
    return {"status": "ok"}
