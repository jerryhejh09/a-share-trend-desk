from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
import os
import time
import httpx

from trend_desk.domain import (
    IndexSeries,
    MarketBreadth,
    OhlcvBar,
    RawMarketSnapshot,
    SectorSnapshot,
    StockSnapshot,
)

UNCLASSIFIED_SECTOR_CODE = "MARKET_UNCLASSIFIED"
UNCLASSIFIED_SECTOR_NAME = "全市场强势股"


def normalize_hub_symbol(raw_symbol: str) -> tuple[str, str]:
    """Convert hub symbol like 'sh600519' -> ('600519.SH', 'SH')."""
    s = raw_symbol.strip().lower()
    if s.startswith(("sh", "sz", "bj")) and len(s) >= 8:
        exch = s[:2].upper()
        code = s[2:]
        return f"{code}.{exch}", exch
    if "." in s:
        code, exch = s.split(".", 1)
        return f"{code}.{exch.upper()}", exch.upper()
    exch = "SH" if s.startswith("6") else "BJ" if s.startswith(("4", "8", "9")) else "SZ"
    return f"{s}.{exch}", exch


def to_hub_symbol(symbol: str) -> str:
    """Convert '600519.SH' -> 'sh600519'."""
    if "." in symbol:
        code, exch = symbol.split(".", 1)
        return f"{exch.lower()}{code}"
    return symbol.lower()


def _to_bar(row: dict) -> OhlcvBar:
    return OhlcvBar(
        trade_date=str(row["date"]),
        open=float(row["open"]),
        high=float(row["high"]),
        low=float(row["low"]),
        close=float(row["close"]),
        volume=float(row.get("volume") or 0.0),
        turnover_cny=float(row.get("amount") or 0.0),
    )


class VpsHttpProvider:
    """Real China A-share provider backed by the user's Aliyun VPS Data Hub.

    Reads MARKET_HUB_URL and MARKET_HUB_API_KEY (or fallback VPS_DATA_BASE_URL)
    from environment variables. Never hardcode credentials in source code.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float = 25.0,
        recent_sessions: int = 8,
        candidate_pool_limit: int = 160,
        index_cache_ttl_sec: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (
            base_url
            or os.getenv("MARKET_HUB_URL")
            or os.getenv("VPS_DATA_BASE_URL", "")
        ).rstrip("/")
        self.api_key = (
            api_key
            or os.getenv("MARKET_HUB_API_KEY")
            or os.getenv("VPS_DATA_API_KEY", "")
        )
        self.timeout_sec = timeout_sec
        self.recent_sessions = recent_sessions
        self.candidate_pool_limit = candidate_pool_limit
        self.index_cache_ttl_sec = index_cache_ttl_sec
        self._client = client
        self._index_bars_cache: list[OhlcvBar] | None = None
        self._index_cache_loaded_at: float = 0.0
        self._snapshot_cache: dict[str, RawMarketSnapshot] = {}

    def clear_cache(self) -> None:
        self._index_bars_cache = None
        self._index_cache_loaded_at = 0.0
        self._snapshot_cache.clear()

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers

    def _get(self, path: str, params: dict | None = None) -> dict:
        if not self.base_url:
            raise RuntimeError("MARKET_HUB_URL is not configured")
        if self._client is not None:
            resp = self._client.get(
                f"{self.base_url}{path}",
                params=params,
                headers=self._headers(),
                timeout=self.timeout_sec,
            )
        else:
            resp = httpx.get(
                f"{self.base_url}{path}",
                params=params,
                headers=self._headers(),
                timeout=self.timeout_sec,
            )
        resp.raise_for_status()
        return resp.json()

    def _load_benchmark_bars(self, force_refresh: bool = False) -> list[OhlcvBar]:
        now = time.monotonic()
        expired = (now - self._index_cache_loaded_at) >= self.index_cache_ttl_sec
        if force_refresh or self._index_bars_cache is None or expired:
            start = (date.today() - timedelta(days=320)).isoformat()
            payload = self._get(
                "/api/indices/daily",
                params={"symbol": "sh000985", "start_date": start},
            )
            bars = [_to_bar(r) for r in payload.get("data", [])]
            bars.sort(key=lambda b: b.trade_date)
            self._index_bars_cache = bars
            self._index_cache_loaded_at = now
        return self._index_bars_cache

    def get_data_status(self, now_dt: datetime | None = None) -> dict:
        """Inspect Data Hub /health to report freshness, sync state, and potential network delay."""
        try:
            health = self._get("/health")
        except Exception as exc:
            return {
                "source": "vps_data_hub",
                "reachable": False,
                "sync_running": False,
                "server_time": None,
                "latest_date": None,
                "indices_latest_date": None,
                "sectors_latest_date": None,
                "stocks_latest_date": None,
                "is_stale": True,
                "message": f"无法连接 Data Hub（可能网络延迟或服务不可达）：{exc}",
            }

        tables = health.get("tables", {})
        stocks_db = health.get("stocks_db", {})
        idx_dt = tables.get("indices_daily", {}).get("latest_date")
        sec_dt = tables.get("sectors_daily", {}).get("latest_date")
        stk_dt = stocks_db.get("latest_date")
        sync_info = health.get("sync", {})
        sync_running = bool(sync_info.get("running", False))
        server_time_str = health.get("server_time")

        valid_dates = [d for d in (idx_dt, sec_dt, stk_dt) if d]
        latest_date = min(valid_dates) if valid_dates else None
        dates_misaligned = len(set(valid_dates)) > 1

        ref_dt = now_dt
        if ref_dt is None and server_time_str:
            try:
                ref_dt = datetime.strptime(server_time_str, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                ref_dt = datetime.now()
        if ref_dt is None:
            ref_dt = datetime.now()

        today_str = ref_dt.date().isoformat()
        is_weekday_post_close = ref_dt.weekday() < 5 and (
            ref_dt.hour > 15 or (ref_dt.hour == 15 and ref_dt.minute >= 35)
        )
        behind_today = bool(is_weekday_post_close and latest_date and latest_date < today_str)
        is_stale = sync_running or dates_misaligned or behind_today

        universe_cnt = stocks_db.get("universe_count")
        if sync_running:
            msg = f"Data Hub 正在同步中（当前最新 {latest_date}），请稍后刷新检查"
        elif dates_misaligned:
            msg = f"各表日期尚未完全对齐（指数 {idx_dt} / 行业 {sec_dt} / 个股 {stk_dt}），可能仍在同步"
        elif behind_today:
            msg = f"当前已过收盘时间但数据仍停留在 {latest_date}（今日 {today_str} 尚未更新，可能网络延迟或同步未完成）"
        else:
            cnt_text = f" · {universe_cnt} 只A股" if universe_cnt else ""
            msg = f"数据已同步至 {latest_date}{cnt_text}"

        return {
            "source": "vps_data_hub",
            "reachable": True,
            "sync_running": sync_running,
            "server_time": server_time_str,
            "latest_date": latest_date,
            "indices_latest_date": idx_dt,
            "sectors_latest_date": sec_dt,
            "stocks_latest_date": stk_dt,
            "is_stale": is_stale,
            "message": msg,
        }

    def list_trading_dates(self) -> list[str]:
        bars = self._load_benchmark_bars()
        dates = [b.trade_date for b in bars]
        return dates[-self.recent_sessions :]

    def _compute_breadth(
        self,
        trade_date: str,
        prev_date: str | None,
        bench_bars: list[OhlcvBar],
    ) -> tuple[MarketBreadth, list[dict], dict[str, float]]:
        today_rows = self._get(
            "/api/stocks/daily", params={"date": trade_date}
        ).get("data", [])
        prev_close_map: dict[str, float] = {}
        if prev_date:
            prev_rows = self._get(
                "/api/stocks/daily", params={"date": prev_date}
            ).get("data", [])
            for r in prev_rows:
                prev_close_map[str(r["symbol"]).lower()] = float(r["close"])

        advancing = 0
        declining = 0
        flat = 0
        limit_up = 0
        limit_down = 0
        total_amount = 0.0

        for r in today_rows:
            sym = str(r["symbol"]).lower()
            close = float(r["close"])
            amt = float(r.get("amount") or 0.0)
            total_amount += amt

            prev_c = prev_close_map.get(sym)
            if prev_c and prev_c > 0:
                pct = (close - prev_c) / prev_c * 100.0
                if pct > 0.05:
                    advancing += 1
                elif pct < -0.05:
                    declining += 1
                else:
                    flat += 1

                is_20pct = sym.startswith(("sz300", "sz301", "sh688", "sh689"))
                limit_thresh = 19.6 if is_20pct else 9.7
                if pct >= limit_thresh:
                    limit_up += 1
                elif pct <= -limit_thresh:
                    limit_down += 1

        # Prefer benchmark index total amount & 20-day avg for consistent volume ratio
        bench_today_amt = bench_bars[-1].turnover_cny if bench_bars else total_amount
        effective_today = bench_today_amt if bench_today_amt > 0 else total_amount
        recent_20 = [b.turnover_cny for b in bench_bars[-20:] if b.turnover_cny > 0]
        avg_20d = sum(recent_20) / len(recent_20) if recent_20 else effective_today

        breadth = MarketBreadth(
            advancing=advancing,
            declining=declining,
            flat=flat,
            limit_up=limit_up,
            limit_down=limit_down,
            total_turnover_cny=round(effective_today, 2),
            avg_20d_turnover_cny=round(avg_20d, 2),
        )
        return breadth, today_rows, prev_close_map

    def _load_sectors(self, trade_date: str) -> tuple[list[SectorSnapshot], dict[str, str]]:
        dt = date.fromisoformat(trade_date)
        start = (dt - timedelta(days=120)).isoformat()
        daily_rows = self._get(
            "/api/sectors/daily",
            params={"start_date": start, "end_date": trade_date},
        ).get("data", [])

        grouped: dict[str, list[OhlcvBar]] = defaultdict(list)
        for r in daily_rows:
            sec_name = str(r["sector"])
            grouped[sec_name].append(_to_bar(r))

        lead_name_to_sector: dict[str, str] = {}
        try:
            snap_rows = self._get(
                "/api/sectors/snapshot", params={"date": trade_date}
            ).get("data", [])
            for sr in snap_rows:
                lead = str(sr.get("lead_stock") or "").strip()
                sec = str(sr.get("sector") or "").strip()
                if lead and sec:
                    lead_name_to_sector[lead] = sec
        except Exception:
            pass

        sectors: list[SectorSnapshot] = []
        for sec_name, bars in grouped.items():
            bars.sort(key=lambda b: b.trade_date)
            if len(bars) >= 25:
                sectors.append(
                    SectorSnapshot(
                        code=sec_name,
                        name=sec_name,
                        bars=bars,
                        constituent_symbols=[],
                    )
                )
        return sectors, lead_name_to_sector

    def _select_candidate_symbols(
        self,
        today_rows: list[dict],
        prev_close_map: dict[str, float],
        lead_name_to_sector: dict[str, str],
    ) -> list[tuple[str, str, str]]:
        """Fast cross-sectional pre-filter on 5500+ stocks before batched history fetch."""
        scored: list[tuple[float, str, str, str]] = []
        for r in today_rows:
            raw_sym = str(r["symbol"]).lower()
            name = str(r.get("name") or "")
            amt = float(r.get("amount") or 0.0)
            vol = float(r.get("volume") or 0.0)
            close = float(r.get("close") or 0.0)

            if raw_sym.startswith("bj"):
                continue
            if "ST" in name.upper():
                continue
            if vol <= 0 or amt < 1e8:
                continue

            prev_c = prev_close_map.get(raw_sym)
            pct = ((close - prev_c) / prev_c * 100.0) if (prev_c and prev_c > 0) else 0.0
            is_sector_lead = name in lead_name_to_sector
            sec_name = lead_name_to_sector.get(name, UNCLASSIFIED_SECTOR_NAME)

            # Prioritize sector leaders + strong positive movers with active liquidity
            priority = (100.0 if is_sector_lead else 0.0) + pct * 3.0 + min(amt / 5e8, 10.0)
            scored.append((priority, raw_sym, name, sec_name))

        scored.sort(key=lambda x: x[0], reverse=True)
        top = scored[: self.candidate_pool_limit]
        return [(sym, name, sec) for _, sym, name, sec in top]

    def _fetch_batched_stocks(
        self,
        candidates: list[tuple[str, str, str]],
        trade_date: str,
    ) -> list[StockSnapshot]:
        if not candidates:
            return []
        dt = date.fromisoformat(trade_date)
        start = (dt - timedelta(days=220)).isoformat()

        meta_map = {raw_sym: (name, sec) for raw_sym, name, sec in candidates}
        grouped: dict[str, list[OhlcvBar]] = defaultdict(list)

        batch_size = 45
        raw_syms = [c[0] for c in candidates]
        for i in range(0, len(raw_syms), batch_size):
            batch = raw_syms[i : i + batch_size]
            payload = self._get(
                "/api/stocks/daily",
                params={
                    "symbols": ",".join(batch),
                    "start_date": start,
                    "end_date": trade_date,
                },
            )
            for row in payload.get("data", []):
                sym_key = str(row["symbol"]).lower()
                grouped[sym_key].append(_to_bar(row))

        snapshots: list[StockSnapshot] = []
        for raw_sym, bars in grouped.items():
            bars.sort(key=lambda b: b.trade_date)
            if len(bars) < 65:
                continue
            norm_sym, exch = normalize_hub_symbol(raw_sym)
            name, sec_name = meta_map.get(raw_sym, (raw_sym, UNCLASSIFIED_SECTOR_NAME))
            sec_code = (
                UNCLASSIFIED_SECTOR_CODE
                if sec_name == UNCLASSIFIED_SECTOR_NAME
                else sec_name
            )
            snapshots.append(
                StockSnapshot(
                    symbol=norm_sym,
                    name=name,
                    exchange=exch,
                    sector_code=sec_code,
                    sector_name=sec_name,
                    is_st="ST" in name.upper(),
                    is_suspended=bars[-1].volume <= 0,
                    listed_days=len(bars),
                    bars=bars,
                )
            )
        return snapshots

    def get_session_snapshot(self, trade_date: str) -> RawMarketSnapshot:
        if trade_date in self._snapshot_cache:
            return self._snapshot_cache[trade_date]

        all_bench = self._load_benchmark_bars()
        all_dates = [b.trade_date for b in all_bench]
        if trade_date not in all_dates:
            raise KeyError(f"Unknown trading date: {trade_date}")

        idx = all_dates.index(trade_date)
        bench_slice = all_bench[: idx + 1]
        prev_date = all_dates[idx - 1] if idx > 0 else None

        breadth, today_rows, prev_close_map = self._compute_breadth(
            trade_date, prev_date, bench_slice
        )
        sectors, lead_name_to_sector = self._load_sectors(trade_date)
        candidates = self._select_candidate_symbols(
            today_rows, prev_close_map, lead_name_to_sector
        )
        stocks = self._fetch_batched_stocks(candidates, trade_date)

        # Attach constituent symbols for sector leaders so breadth reflects real stocks
        stocks_by_sector: dict[str, list[str]] = defaultdict(list)
        for st in stocks:
            if st.sector_code != UNCLASSIFIED_SECTOR_CODE:
                stocks_by_sector[st.sector_code].append(st.symbol)
        enriched_sectors = [
            s.model_copy(update={"constituent_symbols": stocks_by_sector.get(s.code, [])})
            for s in sectors
        ]

        benchmark = IndexSeries(code="000985.SH", name="中证全指", bars=bench_slice)
        snapshot = RawMarketSnapshot(
            trade_date=trade_date,
            benchmark=benchmark,
            indices=[benchmark],
            breadth=breadth,
            sectors=enriched_sectors,
            stocks=stocks,
        )
        self._snapshot_cache[trade_date] = snapshot
        return snapshot

    def get_single_stock_snapshot(self, symbol: str, trade_date: str) -> StockSnapshot | None:
        """Fallback single-stock K-line fetch for any symbol in historical briefings."""
        hub_sym = to_hub_symbol(symbol)
        dt = date.fromisoformat(trade_date)
        start = (dt - timedelta(days=220)).isoformat()
        try:
            payload = self._get(
                f"/api/stock/{hub_sym}",
                params={"start_date": start, "end_date": trade_date},
            )
        except Exception:
            return None
        rows = payload.get("data", [])
        if not rows:
            return None
        bars = [_to_bar(r) for r in rows]
        bars.sort(key=lambda b: b.trade_date)
        norm_sym, exch = normalize_hub_symbol(str(payload.get("symbol") or hub_sym))
        name = str(payload.get("name") or norm_sym)
        return StockSnapshot(
            symbol=norm_sym,
            name=name,
            exchange=exch,
            sector_code=UNCLASSIFIED_SECTOR_CODE,
            sector_name=UNCLASSIFIED_SECTOR_NAME,
            is_st="ST" in name.upper(),
            is_suspended=bars[-1].volume <= 0,
            listed_days=len(bars),
            bars=bars,
        )
