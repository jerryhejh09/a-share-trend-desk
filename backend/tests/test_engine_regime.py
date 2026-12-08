from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    IndexSeries,
    MarketBreadth,
    MarketRegimeKind,
    OhlcvBar,
    RawMarketSnapshot,
)
from trend_desk.engine import analyze_session


def _make_trend_bars(start: float, step: float, count: int = 130) -> list[OhlcvBar]:
    bars: list[OhlcvBar] = []
    for i in range(count):
        close = round(start + step * i, 2)
        bars.append(
            OhlcvBar(
                trade_date=f"2026-01-{i + 1:03d}",
                open=round(close - step * 0.3, 2),
                high=round(close * 1.01, 2),
                low=round(close * 0.99, 2),
                close=close,
                volume=1_000_000.0,
                turnover_cny=1e11,
            )
        )
    return bars


def test_offensive_regime_when_index_uptrend_and_broad_participation() -> None:
    bars = _make_trend_bars(start=3000.0, step=4.0, count=130)
    snapshot = RawMarketSnapshot(
        trade_date=bars[-1].trade_date,
        benchmark=IndexSeries(code="000300.SH", name="沪深300", bars=bars),
        indices=[IndexSeries(code="000300.SH", name="沪深300", bars=bars)],
        breadth=MarketBreadth(
            advancing=3600,
            declining=1100,
            flat=200,
            limit_up=85,
            limit_down=6,
            total_turnover_cny=1.35e12,
            avg_20d_turnover_cny=1.05e12,
        ),
    )

    briefing = analyze_session(snapshot, previous_watchlist=[], config=StrategyConfig())

    assert briefing.market_regime.regime == MarketRegimeKind.OFFENSIVE
    assert briefing.market_regime.max_total_exposure_pct == 80.0
    assert briefing.market_regime.max_single_position_pct == 20.0
    assert len(briefing.market_regime.evidence) >= 3


def test_defensive_regime_caps_exposure_to_zero_when_downtrend_and_weak_breadth() -> None:
    bars = _make_trend_bars(start=3600.0, step=-4.0, count=130)
    snapshot = RawMarketSnapshot(
        trade_date=bars[-1].trade_date,
        benchmark=IndexSeries(code="000300.SH", name="沪深300", bars=bars),
        indices=[IndexSeries(code="000300.SH", name="沪深300", bars=bars)],
        breadth=MarketBreadth(
            advancing=900,
            declining=3900,
            flat=100,
            limit_up=12,
            limit_down=65,
            total_turnover_cny=6.8e11,
            avg_20d_turnover_cny=9.5e11,
        ),
    )

    briefing = analyze_session(snapshot, previous_watchlist=[], config=StrategyConfig())

    assert briefing.market_regime.regime == MarketRegimeKind.DEFENSIVE
    assert briefing.market_regime.max_total_exposure_pct == 0.0
    assert briefing.market_regime.max_single_position_pct == 0.0
    assert any("空仓" in rule or "禁" in rule for rule in briefing.market_regime.discipline_rules)
