from __future__ import annotations

from trend_desk.config import StrategyConfig
from trend_desk.domain import DailyBriefing, RawMarketSnapshot, WatchlistEntry, WatchlistStatus
from trend_desk.engine.memo import synthesize_trader_memo
from trend_desk.engine.regime import evaluate_market_regime
from trend_desk.engine.sectors import rank_sectors
from trend_desk.engine.setups import scan_new_candidates
from trend_desk.engine.watchlist import advance_watchlist


def analyze_session(
    snapshot: RawMarketSnapshot,
    previous_watchlist: list[WatchlistEntry],
    config: StrategyConfig | None = None,
) -> DailyBriefing:
    cfg = config or StrategyConfig()
    regime = evaluate_market_regime(snapshot, cfg)
    leading_sectors, all_sectors = rank_sectors(snapshot, cfg)

    live_existing, archived_entries, existing_transitions = advance_watchlist(
        previous_watchlist, snapshot, regime, leading_sectors, cfg
    )
    handled_symbols = {e.symbol for e in live_existing} | {e.symbol for e in archived_entries}

    scanned_entries, scanned_transitions = scan_new_candidates(
        snapshot, regime, leading_sectors, cfg
    )
    new_entries = [e for e in scanned_entries if e.symbol not in handled_symbols]
    new_transitions = [t for t in scanned_transitions if t.symbol not in handled_symbols]

    remaining_slots = max(0, cfg.max_active_watchlist_size - len(live_existing))
    new_entries = new_entries[:remaining_slots]
    kept_new_symbols = {e.symbol for e in new_entries}
    new_transitions = [t for t in new_transitions if t.symbol in kept_new_symbols]

    status_order = {
        WatchlistStatus.TRIGGERED: 0,
        WatchlistStatus.ACTIVE: 1,
        WatchlistStatus.WATCHING: 2,
    }
    active_watchlist = sorted(
        [*live_existing, *new_entries],
        key=lambda e: (status_order.get(e.status, 3), -e.score),
    )
    all_transitions = [*existing_transitions, *new_transitions]
    memo = synthesize_trader_memo(
        trade_date=snapshot.trade_date,
        regime=regime,
        leading_sectors=leading_sectors,
        active_watchlist=active_watchlist,
        archived_entries=archived_entries,
        transitions=all_transitions,
    )

    return DailyBriefing(
        trade_date=snapshot.trade_date,
        market_regime=regime,
        leading_sectors=leading_sectors,
        all_sectors=all_sectors,
        active_watchlist=active_watchlist,
        archived_entries=archived_entries,
        transitions=all_transitions,
        trader_memo=memo,
    )
