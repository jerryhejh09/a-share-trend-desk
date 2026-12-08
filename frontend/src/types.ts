export type MarketRegimeKind = "OFFENSIVE" | "ROTATION" | "DEFENSIVE";
export type TrendSetupKind = "BREAKOUT_CONFIRMED" | "VCP_TIGHT_BASE" | "PULLBACK_RETEST";
export type WatchlistStatus =
  | "WATCHING"
  | "TRIGGERED"
  | "ACTIVE"
  | "DROPPED"
  | "INVALIDATED"
  | "EXITED";

export interface EvidenceItem {
  label: string;
  value: string;
  interpretation: string;
}

export interface MarketRegimeAssessment {
  regime: MarketRegimeKind;
  max_total_exposure_pct: number;
  max_single_position_pct: number;
  score: number;
  summary: string;
  discipline_rules: string[];
  evidence: EvidenceItem[];
}

export interface LeadingSectorAssessment {
  sector_code: string;
  sector_name: string;
  rps_20d: number;
  momentum_20d_pct: number;
  volume_ratio_5d_vs_20d: number;
  pct_above_ma20: number;
  score: number;
  is_leading: boolean;
  evidence: EvidenceItem[];
}

export interface TradePlan {
  setup_kind: TrendSetupKind;
  pivot_price: number;
  stop_loss: number;
  risk_pct: number;
  suggested_position_pct: number;
  entry_trigger: string;
  trailing_exit_rule: string;
  invalidation_conditions: string[];
  evidence: EvidenceItem[];
}

export interface WatchlistEntry {
  symbol: string;
  name: string;
  sector_code: string;
  sector_name: string;
  status: WatchlistStatus;
  entered_date: string;
  last_updated_date: string;
  days_in_watching: number;
  close_price: number;
  rps_20d: number;
  score: number;
  trade_plan: TradePlan;
  status_reason: string;
}

export interface WatchlistTransition {
  symbol: string;
  name: string;
  from_status: WatchlistStatus | null;
  to_status: WatchlistStatus;
  reason: string;
}

export interface DailyBriefing {
  trade_date: string;
  market_regime: MarketRegimeAssessment;
  leading_sectors: LeadingSectorAssessment[];
  all_sectors: LeadingSectorAssessment[];
  active_watchlist: WatchlistEntry[];
  archived_entries: WatchlistEntry[];
  transitions: WatchlistTransition[];
  trader_memo: string;
}

export interface BriefingSummaryItem {
  trade_date: string;
  regime: MarketRegimeKind;
  score: number;
  active_count: number;
  archived_count: number;
  updated_at: string;
}

export interface EnrichedBar {
  trade_date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  turnover_cny: number;
  ma20: number | null;
  ma60: number | null;
}

export interface TraderNote {
  trade_date: string;
  symbol: string | null;
  content: string;
  updated_at: string;
}

export interface DataStatus {
  source: string;
  reachable: boolean;
  sync_running: boolean;
  server_time: string | null;
  latest_date: string | null;
  indices_latest_date: string | null;
  sectors_latest_date: string | null;
  stocks_latest_date: string | null;
  is_stale: boolean;
  message: string;
}
