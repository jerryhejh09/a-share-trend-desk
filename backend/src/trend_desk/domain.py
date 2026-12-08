from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class MarketRegimeKind(str, Enum):
    OFFENSIVE = "OFFENSIVE"
    ROTATION = "ROTATION"
    DEFENSIVE = "DEFENSIVE"


class TrendSetupKind(str, Enum):
    BREAKOUT_CONFIRMED = "BREAKOUT_CONFIRMED"
    VCP_TIGHT_BASE = "VCP_TIGHT_BASE"
    PULLBACK_RETEST = "PULLBACK_RETEST"


class WatchlistStatus(str, Enum):
    WATCHING = "WATCHING"
    TRIGGERED = "TRIGGERED"
    ACTIVE = "ACTIVE"
    DROPPED = "DROPPED"
    INVALIDATED = "INVALIDATED"
    EXITED = "EXITED"

    @property
    def is_live(self) -> bool:
        return self in {
            WatchlistStatus.WATCHING,
            WatchlistStatus.TRIGGERED,
            WatchlistStatus.ACTIVE,
        }


class OhlcvBar(BaseModel):
    trade_date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    turnover_cny: float


class IndexSeries(BaseModel):
    code: str
    name: str
    bars: list[OhlcvBar]


class SectorSnapshot(BaseModel):
    code: str
    name: str
    bars: list[OhlcvBar]
    constituent_symbols: list[str] = Field(default_factory=list)


class StockSnapshot(BaseModel):
    symbol: str
    name: str
    exchange: str  # "SH", "SZ", "BJ"
    sector_code: str
    sector_name: str
    is_st: bool = False
    is_suspended: bool = False
    listed_days: int = 250
    bars: list[OhlcvBar]


class MarketBreadth(BaseModel):
    advancing: int
    declining: int
    flat: int = 0
    limit_up: int
    limit_down: int
    total_turnover_cny: float
    avg_20d_turnover_cny: float


class RawMarketSnapshot(BaseModel):
    trade_date: str
    benchmark: IndexSeries
    indices: list[IndexSeries] = Field(default_factory=list)
    breadth: MarketBreadth
    sectors: list[SectorSnapshot] = Field(default_factory=list)
    stocks: list[StockSnapshot] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    label: str
    value: str
    interpretation: str


class MarketRegimeAssessment(BaseModel):
    regime: MarketRegimeKind
    max_total_exposure_pct: float
    max_single_position_pct: float
    score: float
    summary: str
    discipline_rules: list[str]
    evidence: list[EvidenceItem]


class LeadingSectorAssessment(BaseModel):
    sector_code: str
    sector_name: str
    rps_20d: float
    momentum_20d_pct: float
    volume_ratio_5d_vs_20d: float
    pct_above_ma20: float
    score: float
    is_leading: bool
    evidence: list[EvidenceItem]


class TradePlan(BaseModel):
    setup_kind: TrendSetupKind
    pivot_price: float
    stop_loss: float
    risk_pct: float
    suggested_position_pct: float
    entry_trigger: str
    trailing_exit_rule: str
    invalidation_conditions: list[str]
    evidence: list[EvidenceItem]


class WatchlistEntry(BaseModel):
    symbol: str
    name: str
    sector_code: str
    sector_name: str
    status: WatchlistStatus
    entered_date: str
    last_updated_date: str
    days_in_watching: int = 0
    close_price: float
    rps_20d: float
    score: float
    trade_plan: TradePlan
    status_reason: str


class WatchlistTransition(BaseModel):
    symbol: str
    name: str
    from_status: WatchlistStatus | None
    to_status: WatchlistStatus
    reason: str


class DailyBriefing(BaseModel):
    trade_date: str
    market_regime: MarketRegimeAssessment
    leading_sectors: list[LeadingSectorAssessment]
    all_sectors: list[LeadingSectorAssessment]
    active_watchlist: list[WatchlistEntry]
    archived_entries: list[WatchlistEntry]
    transitions: list[WatchlistTransition]
    trader_memo: str


class TraderNote(BaseModel):
    trade_date: str
    symbol: str | None = None
    content: str
    updated_at: str
