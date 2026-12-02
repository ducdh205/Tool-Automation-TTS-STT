"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from tts_stt_tool.config import Settings
from tts_stt_tool.device.adb import Adb
from tts_stt_tool.device.goios import GoIos
from tts_stt_tool.device.ios import IosHub
from tts_stt_tool.device.wda_launcher import WdaLauncher
from tts_stt_tool.jobs.runner import JobRunner
from tts_stt_tool.pipeline.rounds import migrate_rounds
from tts_stt_tool.store.db import Store
from tts_stt_tool.stt.server_manager import REPO_ROOT, WyomingServerManager, default_wyoming_launch
from tts_stt_tool.stt.wyoming_client import SttEngine
from tts_stt_tool.tts.base import TtsEngine, VoiceInfo
from tts_stt_tool.tts.cache import AudioCache
from tts_stt_tool.tts.gpu import GpuSetup

_LOG = logging.getLogger(__name__)
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


@dataclass
class AppContext:
    settings: Settings
    store: Store
    cache: AudioCache
    voice_preview_cache: AudioCache
    runner: JobRunner
    tts: TtsEngine
    stt: SttEngine
    wyoming: WyomingServerManager | None
    voices: list[VoiceInfo] | None = None
    voice_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    wyoming_error: str | None = None
    background: set = field(default_factory=set)
    adb: Adb = field(default_factory=Adb)
    ios: IosHub = field(default_factory=lambda: IosHub(GoIos(enabled=False)))  # iPhones (go-ios + WDA)
    wda_launcher: WdaLauncher | None = None  # "Kết nối iPhone": starts WDA + port forward
    device_factory: Callable[[str], Awaitable[Any]] | None = None  # serial -> DeviceDriver
    player: Any = None  # AudioPlayer
    busy_serials: set[str] = field(default_factory=set)  # phones driven by a running block 2 job
    gpu: GpuSetup = field(default_factory=GpuSetup)  # NVIDIA / torch CUDA checks + installer
    exports: dict[str, tuple[Path, str]] = field(default_factory=dict)  # one-time token -> (zip, download name)
    engines: dict[tuple[str, str], Any] = field(default_factory=dict)  # ("tts"|"stt", provider) -> engine, see providers.py
    vbee_transport: Any = None  # httpx transport for Vbee calls (tests inject a mock)
    vbee_status: dict[str, Any] = field(default_factory=lambda: {"ok": None, "message": None})
    voices_mode: Any = None  # the TTS engine mode ctx.voices was listed in (Vbee drops to fewer voices in sync)
    # held while rules / the Block 1 threshold are saved and rows scored again, and while a Block 1 job starts
    rules_lock: threading.Lock = field(default_factory=threading.Lock)

    def start_wyoming(self) -> None:
        """Start the reference STT server in the background; /health shows a failure."""
        if self.wyoming is None:
            return
        wyoming = self.wyoming

        async def start() -> None:
            try:
                await wyoming.ensure_running()
                self.wyoming_error = None
            except Exception as e:  # app keeps running; /health shows it
                self.wyoming_error = str(e)
                _LOG.error("wyoming: %s", e)

        task = asyncio.create_task(start())
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    @property
    def profiles_dir(self) -> Path:
        return self.settings.data_dir / "profiles"

    async def device(self, serial: str) -> Any:
        if self.device_factory is not None:
            return await self.device_factory(serial)
        if await self.ios.is_ios(serial):
            return await self.ios.driver(serial)
        from tts_stt_tool.pipeline.block2 import AdbDriver

        return await AdbDriver.connect(self.adb, serial)

    @property
    def uploads(self) -> Path:
        return self.settings.data_dir / "uploads"

    @property
    def sources(self) -> Path:
        """A copy of each audio set's input file: ``sources/<set_id>/<file name>``."""
        return self.settings.data_dir / "sources"

    @property
    def reports(self) -> Path:
        return self.settings.data_dir / "reports"

    @property
    def exports_dir(self) -> Path:
        """Session zips waiting for their one-time download."""
        return self.reports / "exports"

    def run_dir(self, run_id: int) -> Path:
        """Files produced while an app run executes (screenshots)."""
        return self.settings.data_dir / "app_runs" / str(run_id)


def _wyoming_manager(settings: Settings) -> WyomingServerManager:
    if settings.wyoming_cmd:
        return WyomingServerManager(settings.wyoming_cmd, settings.wyoming_host, settings.wyoming_port,
                                    log_path=settings.data_dir / "wyoming" / "server.log")
    cmd, cwd, env = default_wyoming_launch(settings.data_dir, settings.wyoming_port)
    return WyomingServerManager(cmd, settings.wyoming_host, settings.wyoming_port, cwd=cwd, env=env,
                                log_path=settings.data_dir / "wyoming" / "server.log",
                                start_timeout_s=300)


def create_app(
    settings: Settings,
    *,
    tts: TtsEngine | None = None,
    stt: SttEngine | None = None,
    manage_wyoming: bool = True,
    device_factory: Callable[[str], Awaitable[Any]] | None = None,
    player: Any = None,
    gpu: GpuSetup | None = None,
    ios: IosHub | None = None,
    vbee_transport: Any = None,
) -> FastAPI:
    from tts_stt_tool.api.routes import router
    from tts_stt_tool.api.ws import ws_router
    from tts_stt_tool.providers import STT_PROVIDERS, TTS_PROVIDERS, use_providers

    if settings.tts_provider not in TTS_PROVIDERS:  # hand-edited settings.json
        settings.tts_provider = "vieneu"
    if settings.stt_provider not in STT_PROVIDERS:
        settings.stt_provider = "wyoming"
    engines: dict[tuple[str, str], Any] = {}
    if tts is not None:  # tests inject engines for the provider in use
        engines[("tts", settings.tts_provider)] = tts
    if stt is not None:
        engines[("stt", settings.stt_provider)] = stt
    store = Store(settings.data_dir / "tool.db")
    migrate_rounds(store, settings.data_dir, settings.wer_threshold)  # once: Round 1 without rules, Round 2 filled
    ctx = AppContext(
        settings=settings,
        store=store,
        cache=AudioCache(settings.data_dir / "audio"),
        voice_preview_cache=AudioCache(settings.data_dir / "voice-previews"),
        runner=JobRunner(),
        tts=tts,  # type: ignore[arg-type]  # set by use_providers below
        stt=stt,  # type: ignore[arg-type]
        wyoming=_wyoming_manager(settings) if manage_wyoming else None,
        device_factory=device_factory,
        player=player,
        gpu=gpu or GpuSetup(),
        engines=engines,
        vbee_transport=vbee_transport,
    )
    use_providers(ctx, settings.tts_provider, settings.stt_provider)
    if ios is not None:
        ctx.ios = ios
    elif device_factory is None:  # tests inject a fake phone: never touch a real iPhone there
        ctx.ios = IosHub(GoIos(), wda_url=settings.wda_url)
    if ctx.ios.available:
        ctx.wda_launcher = WdaLauncher(ctx.ios.goios, ctx.ios.wda, settings.data_dir / "ios", wda_url=settings.wda_url)
    if ctx.player is None:
        from tts_stt_tool.device.player import WinSoundPlayer

        ctx.player = WinSoundPlayer()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if ctx.settings.stt_provider == "wyoming":  # Vbee STT needs no local server
            ctx.start_wyoming()
        from tts_stt_tool.providers import refresh_vbee_status, vbee_ready

        if vbee_ready(ctx):
            task = asyncio.create_task(refresh_vbee_status(ctx))
            ctx.background.add(task)
            task.add_done_callback(ctx.background.discard)
        yield
        if ctx.wda_launcher is not None:
            ctx.wda_launcher.stop()
        if ctx.wyoming is not None:
            ctx.wyoming.stop()

    app = FastAPI(title="TTS-STT Automation Test", lifespan=lifespan)
    app.state.ctx = ctx
    app.include_router(router, prefix="/api")
    app.include_router(ws_router)
    if FRONTEND_DIST.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="ui")
    return app
