from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    IndexSeries,
    MarketBreadth,
    OhlcvBar,
    RawMarketSnapshot,
    SectorSnapshot,
    StockSnapshot,
    TrendSetupKind,
    WatchlistStatus,
)
from trend_desk.engine import analyze_session


def _uptrend_bars(start: float, step: float, count: int = 130, turnover: float = 3e8) -> list[OhlcvBar]:
    bars: list[OhlcvBar] = []
    for i in range(count):
        close = round(start + step * i, 2)
        vol = turnover / close
        bars.append(
            OhlcvBar(
                trade_date=f"2026-01-{i + 1:03d}",
                open=round(close * 0.995, 2),
                high=round(close * 1.01, 2),
                low=round(close * 0.99, 2),
                close=close,
                volume=vol,
                turnover_cny=turnover,
            )
        )
    return bars


def _breakout_bars(count: int = 130, extended: bool = False) -> list[OhlcvBar]:
    """Build a Stage-2 uptrend with a 20-day tight base followed by a volume breakout."""
    bars: list[OhlcvBar] = []
    # First 109 bars: steady uptrend from 20 -> 40
    for i in range(count - 21):
        close = round(20.0 + (20.0 / (count - 21)) * i, 2)
        vol = 5_000_000.0
        bars.append(
            OhlcvBar(
                trade_date=f"2026-01-{i + 1:03d}",
                open=round(close * 0.995, 2),
                high=round(close * 1.01, 2),
                low=round(close * 0.99, 2),
                close=close,
                volume=vol,
                turnover_cny=vol * close,
            )
        )
    # Next 20 bars: tight consolidation between 39.2 and 40.5
    for j in range(20):
        idx = count - 21 + j
        close = round(39.6 + (0.4 if j % 2 == 0 else -0.2), 2)
        vol = 4_000_000.0
        bars.append(
            OhlcvBar(
                trade_date=f"2026-01-{idx + 1:03d}",
                open=round(close - 0.1, 2),
                high=40.5,
                low=39.2,
                close=close,
                volume=vol,
                turnover_cny=vol * close,
            )
        )
    # Final bar: breakout above 40.5 on 2.0x volume
    final_close = 47.8 if extended else 42.0
    final_vol = 9_500_000.0
    bars.append(
        OhlcvBar(
            trade_date=f"2026-01-{count:03d}",
            open=40.4,
            high=final_close * 1.01,
            low=40.2,
            close=final_close,
            volume=final_vol,
            turnover_cny=final_vol * final_close,
        )
    )
    return bars


def _offensive_snapshot(stocks: list[StockSnapshot]) -> RawMarketSnapshot:
    bench = _uptrend_bars(3000.0, 2.0)
    sec_bars = _uptrend_bars(1000.0, 5.0)
    return RawMarketSnapshot(
        trade_date=bench[-1].trade_date,
        benchmark=IndexSeries(code="000300.SH", name="沪深300", bars=bench),
        breadth=MarketBreadth(
            advancing=3600,
            declining=1100,
            limit_up=85,
            limit_down=5,
            total_turnover_cny=1.3e12,
            avg_20d_turnover_cny=1.0e12,
        ),
        sectors=[
            SectorSnapshot(
                code="BK_AI",
                name="算力光模块",
                bars=sec_bars,
                constituent_symbols=[s.symbol for s in stocks],
            )
        ],
        stocks=stocks,
    )


def test_selects_clean_breakout_with_actionable_plan_and_filters_invalid_universe() -> None:
    good_breakout = StockSnapshot(
        symbol="300308.SZ",
        name="中际示例",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_breakout_bars(extended=False),
    )
    bse_stock = StockSnapshot(
        symbol="830799.BJ",
        name="北交示例",
        exchange="BJ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_breakout_bars(extended=False),
    )
    st_stock = StockSnapshot(
        symbol="000999.SZ",
        name="*ST示例",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        is_st=True,
        bars=_breakout_bars(extended=False),
    )
    overextended_stock = StockSnapshot(
        symbol="300502.SZ",
        name="追高过热示例",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_breakout_bars(extended=True),
    )
    weak_peer_1 = StockSnapshot(
        symbol="600100.SH",
        name="弱势同行甲",
        exchange="SH",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_uptrend_bars(15.0, -0.02),
    )
    weak_peer_2 = StockSnapshot(
        symbol="600101.SH",
        name="弱势同行乙",
        exchange="SH",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_uptrend_bars(18.0, 0.0),
    )
    weak_peer_3 = StockSnapshot(
        symbol="600102.SH",
        name="弱势同行丙",
        exchange="SH",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_uptrend_bars(22.0, -0.01),
    )

    snapshot = _offensive_snapshot(
        [good_breakout, bse_stock, st_stock, overextended_stock, weak_peer_1, weak_peer_2, weak_peer_3]
    )
    briefing = analyze_session(snapshot, previous_watchlist=[], config=StrategyConfig())

    symbols = [e.symbol for e in briefing.active_watchlist]
    assert symbols == ["300308.SZ"]

    entry = briefing.active_watchlist[0]
    assert entry.status == WatchlistStatus.TRIGGERED
    assert entry.trade_plan.setup_kind == TrendSetupKind.BREAKOUT_CONFIRMED
    assert entry.trade_plan.pivot_price == 40.5
    assert entry.trade_plan.stop_loss < entry.close_price
    assert 0 < entry.trade_plan.suggested_position_pct <= 20.0
    assert len(entry.trade_plan.evidence) >= 3
    assert len(entry.trade_plan.invalidation_conditions) >= 2


def test_defensive_regime_blocks_new_watchlist_entries() -> None:
    bench_down = _uptrend_bars(3600.0, -4.0)
    sec_bars = _uptrend_bars(1000.0, 4.0)
    good_breakout = StockSnapshot(
        symbol="300308.SZ",
        name="中际示例",
        exchange="SZ",
        sector_code="BK_AI",
        sector_name="算力光模块",
        bars=_breakout_bars(extended=False),
    )
    snapshot = RawMarketSnapshot(
        trade_date=bench_down[-1].trade_date,
        benchmark=IndexSeries(code="000300.SH", name="沪深300", bars=bench_down),
        breadth=MarketBreadth(
            advancing=800,
            declining=4000,
            limit_up=10,
            limit_down=60,
            total_turnover_cny=6.5e11,
            avg_20d_turnover_cny=1.0e12,
        ),
        sectors=[
            SectorSnapshot(
                code="BK_AI",
                name="算力光模块",
                bars=sec_bars,
                constituent_symbols=["300308.SZ"],
            )
        ],
        stocks=[good_breakout],
    )

    briefing = analyze_session(snapshot, previous_watchlist=[], config=StrategyConfig())
    assert briefing.active_watchlist == []
