"""KERNEL AI — Plant Intelligence Core for KERN LIEBERS. FastAPI entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .routers.api import router
from .store import store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")



@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        store.data()
        from .actions import ensure_tables
        ensure_tables()
        import threading

        def _warm():   # pre-compute the heavy chapters so the first demo click is instant
            try:
                from .analytics import council, diagnose, foresee, pulse
                for f in (pulse.thread, pulse.sankey, pulse.unusual, pulse.replay, pulse.speed_loss, diagnose.loss_dna,
                          diagnose.fix_library, foresee.reliability, foresee.tournament, foresee.truth_index, foresee.coil_risk,
                          council.council):
                    f()
                from .analytics import mybrief
                mybrief._facts()
                logging.getLogger("kernel").info("Story chapters warmed")
            except Exception as e:  # noqa: BLE001
                logging.getLogger("kernel").warning("warm-up failed: %s", e)
        threading.Thread(target=_warm, daemon=True).start()
        logging.getLogger("kernel").info("Data cache warmed (window %s → %s). LLM: %s",
                                         *store.window, "on" if settings.llm_enabled else "off (built-in engine)")
    except Exception as e:  # noqa: BLE001
        logging.getLogger("kernel").error("Could not load data from Neon: %s", e)
    yield


app = FastAPI(title="KERNEL AI · Plant Intelligence Core", version="1.0.0", lifespan=lifespan,
              description="OEE, losses, tool life, scrap, forecasting and AI agents for KERN LIEBERS India.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins + ["http://127.0.0.1:5173"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


@app.get("/api/health")
def health():
    ok = True
    try:
        store.data()
    except Exception:  # noqa: BLE001
        ok = False
    return {"ok": ok, "llm": settings.llm_enabled, "window": [str(x) for x in store.window] if ok else None}
