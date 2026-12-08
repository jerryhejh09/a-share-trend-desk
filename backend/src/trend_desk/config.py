from __future__ import annotations

from pydantic import BaseModel


class StrategyConfig(BaseModel):
    """Explicit, tunable parameters for the trend-breakout analysis engine."""

    # Universe filter
    excluded_exchanges: tuple[str, ...] = ("BJ",)
    min_listed_days: int = 60
    min_daily_turnover_cny: float = 1e8  # 1 亿元

    # Market regime exposure caps
    offensive_score_threshold: float = 68.0
    defensive_score_threshold: float = 40.0
    offensive_max_total_exposure_pct: float = 80.0
    offensive_max_single_position_pct: float = 20.0
    rotation_max_total_exposure_pct: float = 40.0
    rotation_max_single_position_pct: float = 12.0
    defensive_max_total_exposure_pct: float = 0.0
    defensive_max_single_position_pct: float = 0.0

    # Sector leadership
    max_leading_sectors: int = 3
    min_leading_sector_score: float = 55.0

    # Stock trend & setup thresholds
    min_stock_rps_20d: float = 70.0
    max_extension_above_ma20_pct: float = 12.0  # 超过 MA20 12% 视为追高透支
    breakout_lookback_days: int = 20
    breakout_min_volume_ratio: float = 1.4
    vcp_max_range_pct: float = 8.0
    vcp_max_distance_to_pivot_pct: float = 4.0
    vcp_max_volume_ratio: float = 0.9
    pullback_max_distance_to_ma20_pct: float = 3.0
    pullback_max_volume_ratio: float = 0.85

    # Risk & position sizing
    risk_per_trade_pct: float = 1.0  # 单笔最大账户净值风险 1%
    max_stop_loss_pct: float = 8.0  # 单票硬止损不超过 8%
    min_stop_loss_pct: float = 2.0

    # Watchlist dynamic lifecycle
    max_watching_days: int = 5
    max_active_watchlist_size: int = 12
