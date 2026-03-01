import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

# Configure siege loggers to INFO level
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("siege").setLevel(logging.INFO)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import settings
from .ws_manager import ws_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .memory import init_memory

    init_memory(settings.supermemory_api_key)
    yield


app = FastAPI(title="Siege", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Models ---


class StartRunRequest(BaseModel):
    target_url: str


class StartRunResponse(BaseModel):
    run_id: str


# --- Routes ---


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/run", response_model=StartRunResponse)
async def start_run(body: StartRunRequest):
    from .run_manager import run_manager

    if run_manager.is_running:
        raise HTTPException(status_code=409, detail="A run is already in progress")
    run_id = await run_manager.start_run(body.target_url)
    return StartRunResponse(run_id=run_id)


@app.get("/api/run/{run_id}")
async def get_run(run_id: str):
    from .run_manager import run_manager

    state = run_manager.get_run(run_id)
    if not state:
        return {"error": "Run not found"}
    return {
        "run_id": state.run_id,
        "target_url": state.target_url,
        "status": state.status,
        "phase": state.phase,
        "findings_count": len(state.findings),
        "created_at": state.created_at,
    }


@app.post("/api/run/{run_id}/cancel")
async def cancel_run(run_id: str):
    from .run_manager import run_manager

    ok = await run_manager.cancel_run(run_id)
    return {"cancelled": ok}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)


# Mount frontend static files (catch-all, must be last)
frontend_dist = Path(__file__).parent.parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
