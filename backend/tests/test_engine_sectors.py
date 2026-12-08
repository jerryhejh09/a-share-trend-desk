from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    IndexSeries,
    MarketBreadth,
    OhlcvBar,
    RawMarketSnapshot,
    SectorSnapshot,
    StockSnapshot,
)
from trend_desk.engine import analyze_session


def _series(start: float, step: float, count: int = 130, vol_tail_mult: float = 1.0) -> list[OhlcvBar]:
    bars: list[OhlcvBar] = []
    for i in range(count):
        close = round(start + step * i, 2)
        vol = 1_000_000.0 * (vol_tail_mult if i >= count - 5 else 1.0)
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
    return bars


def test_ranks_strong_expanding_sector_as_leading_and_excludes_weak_sector() -> None:
    bench_bars = _series(3000.0, 2.0)
    strong_sec_bars = _series(1000.0, 5.0, vol_tail_mult=1.6)
    weak_sec_bars = _series(1500.0, -3.0, vol_tail_mult=0.7)

    strong_stock = StockSnapshot(
        symbol="688981.SH",
        name="中芯示例",
        exchange="SH",
        sector_code="BK_SEMI",
        sector_name="半导体设备",
        bars=_series(50.0, 0.4, vol_tail_mult=1.5),
    )
    weak_stock = StockSnapshot(
        symbol="600001.SH",
        name="传统弱势",
        exchange="SH",
        sector_code="BK_WEAK",
        sector_name="弱势周期",
        bars=_series(20.0, -0.05, vol_tail_mult=0.7),
    )

    snapshot = RawMarketSnapshot(
        trade_date=bench_bars[-1].trade_date,
        benchmark=IndexSeries(code="000300.SH", name="沪深300", bars=bench_bars),
        breadth=MarketBreadth(
            advancing=3200,
            declining=1500,
            limit_up=70,
            limit_down=8,
            total_turnover_cny=1.2e12,
            avg_20d_turnover_cny=1.0e12,
        ),
        sectors=[
            SectorSnapshot(
                code="BK_WEAK",
                name="弱势周期",
                bars=weak_sec_bars,
                constituent_symbols=["600001.SH"],
            ),
            SectorSnapshot(
                code="BK_SEMI",
                name="半导体设备",
                bars=strong_sec_bars,
                constituent_symbols=["688981.SH"],
            ),
        ],
        stocks=[strong_stock, weak_stock],
    )

    briefing = analyze_session(snapshot, previous_watchlist=[], config=StrategyConfig())

    assert len(briefing.leading_sectors) == 1
    assert briefing.leading_sectors[0].sector_code == "BK_SEMI"
    assert briefing.leading_sectors[0].is_leading is True
    assert briefing.leading_sectors[0].rps_20d > 50.0
    assert briefing.leading_sectors[0].pct_above_ma20 == 100.0
    assert len(briefing.all_sectors) == 2
    assert briefing.all_sectors[0].score > briefing.all_sectors[1].score
