# Glossary

## TradingSession
A single completed China A-share trading day (`YYYY-MM-DD`). Every post-market analysis, persisted briefing, and trader note is anchored to a `TradingSession`.

## MarketRegime
The post-market classification of overall A-share trend health and profit effect for a `TradingSession`:
- **OFFENSIVE**: Broad uptrend with healthy volume and breadth; permits the highest portfolio exposure cap.
- **ROTATION**: Mixed index structure or narrow leadership; restricts exposure to a moderate cap and demands higher selectivity.
- **DEFENSIVE**: Downtrend or broad distribution; caps exposure near zero and instructs the trader to preserve capital rather than force setups.

## LeadingSector
An industry or theme sector demonstrating superior relative strength (RPS), expanding participation volume, and broad internal trend health (high share of constituents above key moving averages) compared to the broad market.

## UniverseFilter
The hard eligibility boundary applied before any setup evaluation: excludes Beijing Stock Exchange (BSE), ST / *ST special-treatment stocks, suspended stocks, newly listed stocks without sufficient trading history, and illiquid stocks below the minimum turnover threshold.

## TrendSetup
A structured, evidence-backed breakout pattern detected on an eligible Stage-2 uptrend stock that is not overextended from its moving averages:
- **BREAKOUT_CONFIRMED**: Price closes above a multi-week resistance pivot on expanding volume.
- **VCP_TIGHT_BASE**: Price consolidates tightly near resistance with contracting volatility and drying volume, poised for a breakout.
- **PULLBACK_RETEST**: Price pulls back on lighter volume toward a prior breakout pivot or key moving average while holding trend structure.

## TradePlan
An actionable execution plan attached to a candidate stock. Must specify an entry trigger (`pivot_price`), hard invalidation level (`stop_loss`), single-trade risk percentage, maximum position size bounded by the current `MarketRegime`, trailing exit rule, explicit invalidation conditions, and the raw price/volume evidence behind every judgment.

## WatchlistEntry
A tracked stock inside the cross-session dynamic funnel. Its lifecycle evolves each `TradingSession`:
- **WATCHING**: Monitoring for breakout trigger. Automatically archived as **DROPPED** if it fails to break out within the maximum waiting window, breaks base support, or loses leading-sector backing.
- **TRIGGERED**: Breakout trigger fired on the current session; awaits follow-through confirmation.
- **ACTIVE**: Confirmed uptrend under ongoing trailing-stop management.
- **DROPPED**: Removed from the active pool because it failed to develop a trend in time.
- **INVALIDATED**: Removed from the active pool due to a failed breakout or hard stop-loss breach.
- **EXITED**: Removed from the active pool after trailing stop-loss or trend-structure breakdown.

## DailyBriefing
The immutable post-market analysis snapshot persisted for a `TradingSession`, capturing `MarketRegime`, `LeadingSector` rankings, active `WatchlistEntry` items, state transitions, and any attached `TraderNote`.

## TraderNote
A free-form post-market journal entry written by the trader for a `TradingSession` (either market-wide or attached to a specific stock symbol) and persisted alongside the `DailyBriefing`.
