from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    EvidenceItem,
    IndexSeries,
    MarketBreadth,
    OhlcvBar,
    RawMarketSnapshot,
    SectorSnapshot,
    StockSnapshot,
    TradePlan,
    TrendSetupKind,
    WatchlistEntry,
    WatchlistStatus,
)
from trend_desk.engine import analyze_session


def _bars_with_last(base_close: float, last_close: float, last_vol: float = 5_000_000.0) -> list[OhlcvBar]:
    bars: list[OhlcvBar] = []
    for i in range(129):
        c = round(base_close * (0.85 + 0.15 * i / 128), 2)
        bars.append(
            OhlcvBar(
                trade_date=f"2026-01-{i + 1:03d}",
                open=round(c * 0.995, 2),
                high=round(c * 1.01, 2),
                low=round(c * 0.99, 2),
                close=c,
                volume=4_000_000.0,
                turnover_cny=4_000_000.0 * c,
            )
        )
    bars.append(
        OhlcvBar(
            trade_date="2026-01-130",
            open=last_close,
            high=round(last_close * 1.01, 2),
            low=round(last_close * 0.99, 2),
            close=last_close,
            volume=last_vol,
            turnover_cny=last_vol * last_close,
        )
    )
    return bars


def _entry(
    symbol: str,
    status: WatchlistStatus,
    pivot: float = 40.0,
    stop: float = 38.0,
    days_watching: int = 1,
) -> WatchlistEntry:
    return WatchlistEntry(
        symbol=symbol,
        name=f"测试_{symbol}",
        sector_code="BK_AI",
        sector_name="算力光模块",
        status=status,
        entered_date="2026-01-120",
        last_updated_date="2026-01-129",
        days_in_watching=days_watching,
        close_price=39.5,
        rps_20d=85.0,
        score=82.0,
        trade_plan=TradePlan(
            setup_kind=TrendSetupKind.VCP_TIGHT_BASE,
            pivot_price=pivot,
            stop_loss=stop,
            risk_pct=5.0,
            suggested_position_pct=15.0,
            entry_trigger="突破介入",
            trailing_exit_rule="沿MA20移动止盈",
            invalidation_conditions=["跌破止损离场"],
            evidence=[EvidenceItem(label="测试", value="ok", interpretation="ok")],
        ),
        status_reason="初始入池",
    )


def _snapshot(stocks: list[StockSnapshot]) -> RawMarketSnapshot:
    bench = _bars_with_last(3500.0, 3550.0)
    sec = _bars_with_last(1500.0, 1550.0)
    return RawMarketSnapshot(
        trade_date="2026-01-130",
        benchmark=IndexSeries(code="000300.SH", name="沪深300", bars=bench),
        breadth=MarketBreadth(
            advancing=3400,
            declining=1200,
            limit_up=75,
            limit_down=6,
            total_turnover_cny=1.25e12,
            avg_20d_turnover_cny=1.0e12,
        ),
        sectors=[
            SectorSnapshot(
                code="BK_AI",
                name="算力光模块",
                bars=sec,
                constituent_symbols=[s.symbol for s in stocks],
            )
        ],
        stocks=stocks,
    )


def test_watchlist_drops_stale_watching_promotes_confirmed_and_exits_broken() -> None:
    # 1. Stale watching (already 4 days, today makes 5 without breakout) -> DROPPED
    stale = _entry("300001.SZ", WatchlistStatus.WATCHING, pivot=40.0, stop=38.0, days_watching=4)
    stale_stock = StockSnapshot(
        symbol="300001.SZ",
        name="磨叽横盘",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_bars_with_last(39.4, 39.5, last_vol=3_500_000.0),
    )

    # 2. Watching breaks out on volume -> TRIGGERED
    breaking = _entry("300002.SZ", WatchlistStatus.WATCHING, pivot=40.0, stop=38.0, days_watching=2)
    breaking_stock = StockSnapshot(
        symbol="300002.SZ",
        name="放量点火",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_bars_with_last(39.5, 41.2, last_vol=7_000_000.0),
    )

    # 3. Triggered holds above pivot -> ACTIVE
    confirming = _entry("300003.SZ", WatchlistStatus.TRIGGERED, pivot=40.0, stop=38.0)
    confirming_stock = StockSnapshot(
        symbol="300003.SZ",
        name="确认站稳",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_bars_with_last(41.0, 41.8, last_vol=5_000_000.0),
    )

    # 4. Triggered fails below stop -> INVALIDATED
    failed = _entry("300004.SZ", WatchlistStatus.TRIGGERED, pivot=40.0, stop=38.0)
    failed_stock = StockSnapshot(
        symbol="300004.SZ",
        name="假突破止损",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_bars_with_last(40.2, 37.5, last_vol=6_500_000.0),
    )

    # 5. Active breaks below MA20 -> EXITED
    broken_active = _entry("300005.SZ", WatchlistStatus.ACTIVE, pivot=40.0, stop=38.0)
    broken_active_stock = StockSnapshot(
        symbol="300005.SZ",
        name="跌破均线离场",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_bars_with_last(44.0, 39.0, last_vol=6_000_000.0),
    )

    snap = _snapshot(
        [stale_stock, breaking_stock, confirming_stock, failed_stock, broken_active_stock]
    )
    briefing = analyze_session(
        snap,
        previous_watchlist=[stale, breaking, confirming, failed, broken_active],
        config=StrategyConfig(max_watching_days=5),
    )

    active_by_sym = {e.symbol: e for e in briefing.active_watchlist}
    archived_by_sym = {e.symbol: e for e in briefing.archived_entries}

    assert "300001.SZ" not in active_by_sym
    assert archived_by_sym["300001.SZ"].status == WatchlistStatus.DROPPED

    assert active_by_sym["300002.SZ"].status == WatchlistStatus.TRIGGERED
    assert active_by_sym["300003.SZ"].status == WatchlistStatus.ACTIVE

    assert "300004.SZ" not in active_by_sym
    assert archived_by_sym["300004.SZ"].status == WatchlistStatus.INVALIDATED

    assert "300005.SZ" not in active_by_sym
    assert archived_by_sym["300005.SZ"].status == WatchlistStatus.EXITED


def test_defensive_regime_blocks_watching_trigger_caps_position_and_drops_suspended() -> None:
    watching = _entry("300002.SZ", WatchlistStatus.WATCHING, pivot=40.0, stop=38.0, days_watching=1)
    watching_stock = StockSnapshot(
        symbol="300002.SZ",
        name="防守期假点火",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_bars_with_last(39.5, 41.2, last_vol=7_000_000.0),
    )
    suspended = _entry("300006.SZ", WatchlistStatus.ACTIVE, pivot=40.0, stop=38.0)
    suspended_stock = StockSnapshot(
        symbol="300006.SZ",
        name="停牌标的",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        is_suspended=True,
        bars=_bars_with_last(41.0, 41.0, last_vol=0.0),
    )

    # Defensive market snapshot (downtrend + weak breadth)
    bench_down = [
        OhlcvBar(
            trade_date=f"2026-01-{i + 1:03d}",
            open=3600.0 - i * 4.0,
            high=3610.0 - i * 4.0,
            low=3590.0 - i * 4.0,
            close=3600.0 - i * 4.0,
            volume=1_000_000.0,
            turnover_cny=1e11,
        )
        for i in range(130)
    ]
    snap = RawMarketSnapshot(
        trade_date="2026-01-130",
        benchmark=IndexSeries(code="000300.SH", name="沪深300", bars=bench_down),
        breadth=MarketBreadth(
            advancing=800,
            declining=4000,
            limit_up=10,
            limit_down=65,
            total_turnover_cny=6.5e11,
            avg_20d_turnover_cny=1.0e12,
        ),
        sectors=[
            SectorSnapshot(
                code="BK_AI",
                name="算力光模块",
                bars=_bars_with_last(1500.0, 1480.0),
                constituent_symbols=["300002.SZ", "300006.SZ"],
            )
        ],
        stocks=[watching_stock, suspended_stock],
    )

    briefing = analyze_session(snap, previous_watchlist=[watching, suspended], config=StrategyConfig())
    active_by_sym = {e.symbol: e for e in briefing.active_watchlist}
    archived_by_sym = {e.symbol: e for e in briefing.archived_entries}

    # Defensive regime must NOT promote WATCHING to TRIGGERED and must cap position to 0%
    assert active_by_sym["300002.SZ"].status == WatchlistStatus.WATCHING
    assert active_by_sym["300002.SZ"].trade_plan.suggested_position_pct == 0.0

    # Suspended stock must be dropped out of active watchlist
    assert "300006.SZ" not in active_by_sym
    assert archived_by_sym["300006.SZ"].status == WatchlistStatus.DROPPED
