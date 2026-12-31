"""FastAPI main application entrypoint for NOVA AI — SmartRoom AI."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import build_router
from backend.config import PROJECT_ROOT, Settings, get_settings
from backend.database.db import Database
from backend.services.room_controller import RoomController
from backend.services.ws_manager import ConnectionManager
from voice_assistant.session_manager import JarvisSessionManager

FRONTEND_DIR = PROJECT_ROOT / "frontend"


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or get_settings()
    db = Database(settings.resolved_db_path)
    controller = RoomController(settings, db)
    session_manager = JarvisSessionManager(duration_seconds=float(settings.jarvis_session_seconds))
    controller.session_manager = session_manager
    ws_manager = ConnectionManager()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop_event = asyncio.Event()

        async def poll_loop() -> None:
            tick = 0
            while not stop_event.is_set():
                try:
                    tick += 1
                    timeout_msg = session_manager.check_timeout()
                    state = await controller.step()
                    # Single aligned 5-minute IST Telegram reporter (non-blocking worker thread)
                    if tick % 2 == 0 and controller.notifier.is_enabled():
                        asyncio.create_task(asyncio.to_thread(controller.run_scheduled_report_tick))
                    await ws_manager.broadcast({"type": "state", "data": state})
                    if timeout_msg:
                        await ws_manager.broadcast(
                            {"type": "session_timeout", "message": timeout_msg, "data": session_manager.snapshot()}
                        )
                    # Refresh cached Ollama + internet availability asynchronously (auto-start Ollama on real boot tick 1)
                    asst = getattr(controller, "assistant", None)
                    if asst is not None and asst.ai_engine._http_client_factory is None and (tick == 1 or (tick > 1 and tick % 12 == 0)):
                        asyncio.create_task(asst.ai_engine.probe_ollama(allow_lazy_start=(tick == 1)))
                        asyncio.create_task(asst.ai_engine.probe_internet())
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(
                        stop_event.wait(), timeout=settings.esp32_poll_interval_seconds
                    )
                except asyncio.TimeoutError:
                    continue

        controller.attach_ws_notifier(asyncio.get_running_loop(), ws_manager.broadcast)
        controller.start_hardware_bridge()
        task = asyncio.create_task(poll_loop())
        try:
            yield
        finally:
            stop_event.set()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            controller.stop_hardware_bridge()

    app = FastAPI(
        title="JARVIS AI — SmartRoom AI",
        version="0.2.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(build_router(controller, db, ws_manager))

    if FRONTEND_DIR.exists():
        app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
        app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
        app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR / "assets")), name="assets")

        @app.get("/", include_in_schema=False)
        async def serve_index() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "index.html"))

        @app.get("/manifest.webmanifest", include_in_schema=False)
        async def serve_manifest() -> FileResponse:
            return FileResponse(
                str(FRONTEND_DIR / "manifest.webmanifest"),
                media_type="application/manifest+json",
            )

        @app.get("/sw.js", include_in_schema=False)
        async def serve_sw() -> FileResponse:
            return FileResponse(
                str(FRONTEND_DIR / "sw.js"),
                media_type="application/javascript",
            )

    app.state.settings = settings
    app.state.controller = controller
    app.state.session_manager = session_manager
    app.state.db = db
    app.state.ws_manager = ws_manager
    return app


app = create_app()
