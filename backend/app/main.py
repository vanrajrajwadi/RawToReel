from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import analysis, config, db, edits, media, projects, renders, system


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    media.clear_partial_uploads()
    analysis.start()
    renders.start()
    yield
    renders.stop()
    analysis.stop()


app = FastAPI(title="RawToReel", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Filename"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)
app.include_router(projects.router)
app.include_router(media.router)
app.include_router(edits.router)
app.include_router(system.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
