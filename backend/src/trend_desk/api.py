from __future__ import annotations

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

logger = logging.getLogger("trend_desk.api")

from trend_desk.config import StrategyConfig
from trend_desk.engine import analyze_session
from trend_desk.engine.indicators import closes, sma
from trend_desk.providers.base import MarketDataProvider
from trend_desk.providers.synthetic import SyntheticAShareProvider
from trend_desk.providers.vps_http import VpsHttpProvider
from trend_desk.store.sqlite import SqliteJournalStore


class NoteUpsertRequest(BaseModel):
    trade_date: str
    symbol: str | None = None
    content: str


def create_app(
    provider: MarketDataProvider | None = None,
    store: SqliteJournalStore | None = None,
    config: StrategyConfig | None = None,
    static_dir: str | Path | None = None,
    admin_token: str | None = None,
) -> FastAPI:
    if provider is None:
        if os.getenv("MARKET_HUB_URL") or os.getenv("VPS_DATA_BASE_URL"):
            provider = VpsHttpProvider()
        else:
            provider = SyntheticAShareProvider()

    if store is None:
        default_db = Path(__file__).resolve().parents[2] / "data" / "trend_desk.db"
        store = SqliteJournalStore(os.getenv("TREND_DESK_DB_PATH", str(default_db)))

    cfg = config or StrategyConfig()
    resolved_admin_token = (
        admin_token
        if admin_token is not None
        else os.getenv("TREND_DESK_ADMIN_TOKEN", "")
    ).strip()

    def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
        if not resolved_admin_token:
            return
        if not x_admin_token or not secrets.compare_digest(
            x_admin_token, resolved_admin_token
        ):
            raise HTTPException(
                status_code=401,
                detail="Read-only public mode: valid X-Admin-Token required for write actions",
            )

    def _query_data_status() -> dict:
        if hasattr(provider, "get_data_status"):
            return provider.get_data_status()
        dates = provider.list_trading_dates()
        latest = dates[-1] if dates else None
        return {
            "source": "synthetic",
            "reachable": True,
            "sync_running": False,
            "server_time": None,
            "latest_date": latest,
            "indices_latest_date": latest,
            "sectors_latest_date": latest,
            "stocks_latest_date": latest,
            "is_stale": False,
            "message": f"本地仿真数据源（最新 {latest}）",
        }

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        status = _query_data_status()
        level = logging.WARNING if status.get("is_stale") else logging.INFO
        logger.log(level, "[Startup Data Check] %s", status.get("message"))
        print(f"[A-Share Trend Desk] 启动数据检查: {status.get('message')}", flush=True)
        yield

    app = FastAPI(title="A-Share Trend Desk", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/auth/mode")
    def auth_mode() -> dict:
        return {"read_only_protected": bool(resolved_admin_token)}

    @app.get("/api/data-status")
    def data_status() -> dict:
        return _query_data_status()

    @app.post("/api/data-status/refresh", dependencies=[Depends(require_admin)])
    def refresh_data_status() -> dict:
        if hasattr(provider, "clear_cache"):
            provider.clear_cache()
        status = _query_data_status()
        sessions = provider.list_trading_dates() if status.get("reachable") else []
        return {"status": status, "sessions": sessions}

    @app.get("/api/sessions")
    def list_sessions() -> dict:
        return {"sessions": provider.list_trading_dates()}

    def _run_and_persist(trade_date: str):
        snapshot = provider.get_session_snapshot(trade_date)
        prev_watchlist = store.get_previous_active_watchlist(trade_date)
        briefing = analyze_session(snapshot, previous_watchlist=prev_watchlist, config=cfg)
        store.save_briefing(briefing)
        return briefing

    @app.post("/api/sessions/{trade_date}/run", dependencies=[Depends(require_admin)])
    def run_session(trade_date: str) -> dict:
        try:
            briefing = _run_and_persist(trade_date)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return briefing.model_dump()

    @app.post("/api/sessions/run-all", dependencies=[Depends(require_admin)])
    def run_all_sessions() -> dict:
        results = []
        for trade_date in provider.list_trading_dates():
            briefing = _run_and_persist(trade_date)
            results.append(
                {
                    "trade_date": trade_date,
                    "regime": briefing.market_regime.regime.value,
                    "active_count": len(briefing.active_watchlist),
                    "archived_count": len(briefing.archived_entries),
                }
            )
        return {"runs": results}

    @app.get("/api/briefings")
    def list_briefings() -> dict:
        return {"briefings": store.list_briefings()}

    @app.get("/api/briefings/{trade_date}")
    def get_briefing(trade_date: str) -> dict:
        briefing = store.get_briefing(trade_date)
        if briefing is None:
            raise HTTPException(status_code=404, detail=f"Briefing not found for {trade_date}")
        return briefing.model_dump()

    @app.get("/api/stocks/{symbol}/bars")
    def get_stock_bars(
        symbol: str,
        trade_date: str = Query(..., description="Session trade date"),
        limit: int = Query(60, ge=20, le=200),
    ) -> dict:
        try:
            snapshot = provider.get_session_snapshot(trade_date)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        stock = next((s for s in snapshot.stocks if s.symbol == symbol), None)
        if stock is None and hasattr(provider, "get_single_stock_snapshot"):
            stock = provider.get_single_stock_snapshot(symbol, trade_date)
        if stock is None:
            raise HTTPException(status_code=404, detail=f"Stock not found: {symbol}")

        all_bars = stock.bars
        all_closes = closes(all_bars)
        start = max(0, len(all_bars) - limit)
        enriched = []
        for idx in range(start, len(all_bars)):
            bar = all_bars[idx]
            ma20 = sma(all_closes[: idx + 1], 20)
            ma60 = sma(all_closes[: idx + 1], 60)
            enriched.append(
                {
                    **bar.model_dump(),
                    "ma20": round(ma20, 2) if ma20 is not None else None,
                    "ma60": round(ma60, 2) if ma60 is not None else None,
                }
            )

        return {
            "symbol": stock.symbol,
            "name": stock.name,
            "sector_name": stock.sector_name,
            "bars": enriched,
        }

    @app.post("/api/notes", dependencies=[Depends(require_admin)])
    def upsert_note(req: NoteUpsertRequest) -> dict:
        note = store.upsert_note(req.trade_date, req.symbol, req.content)
        return note.model_dump()

    @app.get("/api/notes/{trade_date}")
    def list_notes(trade_date: str) -> dict:
        return {"notes": [n.model_dump() for n in store.list_notes(trade_date)]}

    resolved_static: Path | None = None
    if static_dir is not None:
        resolved_static = Path(static_dir)
    elif os.getenv("TREND_DESK_STATIC_DIR"):
        resolved_static = Path(os.environ["TREND_DESK_STATIC_DIR"])
    else:
        default_dist = Path(__file__).resolve().parents[3] / "frontend" / "dist"
        if default_dist.is_dir():
            resolved_static = default_dist

    if resolved_static and (resolved_static / "index.html").is_file():
        assets_dir = resolved_static / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        index_file = resolved_static / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (resolved_static / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and resolved_static.resolve() in candidate.parents
            ):
                return FileResponse(str(candidate))
            return FileResponse(str(index_file))

    return app


app = create_app()
