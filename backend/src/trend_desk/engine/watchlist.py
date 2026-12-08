from __future__ import annotations

from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    LeadingSectorAssessment,
    MarketRegimeAssessment,
    MarketRegimeKind,
    RawMarketSnapshot,
    WatchlistEntry,
    WatchlistStatus,
    WatchlistTransition,
)
from trend_desk.engine.indicators import closes, sma, volumes


def advance_watchlist(
    previous_watchlist: list[WatchlistEntry],
    snapshot: RawMarketSnapshot,
    regime: MarketRegimeAssessment,
    leading_sectors: list[LeadingSectorAssessment],
    config: StrategyConfig,
) -> tuple[list[WatchlistEntry], list[WatchlistEntry], list[WatchlistTransition]]:
    stocks_by_symbol = {s.symbol: s for s in snapshot.stocks}
    leading_codes = {sec.sector_code for sec in leading_sectors}

    live: list[WatchlistEntry] = []
    archived: list[WatchlistEntry] = []
    transitions: list[WatchlistTransition] = []

    for entry in previous_watchlist:
        if not entry.status.is_live:
            continue

        stock = stocks_by_symbol.get(entry.symbol)
        if stock is None or stock.is_suspended or not stock.bars:
            updated = entry.model_copy(
                update={
                    "status": WatchlistStatus.DROPPED,
                    "last_updated_date": snapshot.trade_date,
                    "status_reason": "当日行情缺失或股票停牌，移出活跃池",
                }
            )
            archived.append(updated)
            transitions.append(
                WatchlistTransition(
                    symbol=entry.symbol,
                    name=entry.name,
                    from_status=entry.status,
                    to_status=WatchlistStatus.DROPPED,
                    reason=updated.status_reason,
                )
            )
            continue

        bars = stock.bars
        c = closes(bars)
        v = volumes(bars)
        last_close = round(c[-1], 2)
        ma20 = sma(c, 20) or last_close
        avg_vol_20 = sma(v[:-1], 20) if len(v) > 20 else (sma(v, len(v)) or v[-1])
        vol_ratio = v[-1] / avg_vol_20 if avg_vol_20 and avg_vol_20 > 0 else 1.0

        pivot = entry.trade_plan.pivot_price
        stop_loss = entry.trade_plan.stop_loss
        new_status = entry.status
        new_days_watching = entry.days_in_watching
        reason = entry.status_reason

        if entry.status == WatchlistStatus.WATCHING:
            if last_close < stop_loss:
                new_status = WatchlistStatus.DROPPED
                reason = f"收盘 {last_close:.2f} 跌破基底止损 {stop_loss:.2f}，结构破坏淘汰"
            elif (
                regime.regime != MarketRegimeKind.DEFENSIVE
                and last_close > pivot
                and vol_ratio >= config.breakout_min_volume_ratio
            ):
                new_status = WatchlistStatus.TRIGGERED
                reason = f"收盘 {last_close:.2f} 放量 {vol_ratio:.2f}x 突破 Pivot {pivot:.2f}，触发买点"
            else:
                new_days_watching = entry.days_in_watching + 1
                if new_days_watching >= config.max_watching_days:
                    new_status = WatchlistStatus.DROPPED
                    reason = (
                        f"已观察 {new_days_watching} 个交易日仍未有效突破 {pivot:.2f}，"
                        "未走出趋势，自动移出"
                    )
                elif leading_codes and entry.sector_code not in leading_codes and last_close < ma20:
                    new_status = WatchlistStatus.DROPPED
                    reason = "所属板块掉出主线且个股跌破 MA20，动能衰减移出"
                elif regime.regime == MarketRegimeKind.DEFENSIVE and last_close > pivot:
                    reason = (
                        f"大盘处于防守空仓期，屏蔽 {last_close:.2f} 突破触发信号，继续观察"
                        f"（第 {new_days_watching}/{config.max_watching_days} 日）"
                    )
                else:
                    reason = (
                        f"继续观察（第 {new_days_watching}/{config.max_watching_days} 日），"
                        f"收盘 {last_close:.2f}，距突破位 {pivot:.2f} {(pivot - last_close) / pivot * 100:.1f}%"
                    )

        elif entry.status == WatchlistStatus.TRIGGERED:
            if last_close < stop_loss:
                new_status = WatchlistStatus.INVALIDATED
                reason = f"突破失败，收盘 {last_close:.2f} 跌破硬止损 {stop_loss:.2f}，止损出局"
            elif last_close >= pivot * 0.99:
                new_status = WatchlistStatus.ACTIVE
                reason = f"突破次日站稳 Pivot {pivot:.2f} 上方（收 {last_close:.2f}），转入趋势跟踪"
            else:
                new_status = WatchlistStatus.INVALIDATED
                reason = f"假突破回落至 Pivot {pivot:.2f} 下方（收 {last_close:.2f}），取消跟踪"

        elif entry.status == WatchlistStatus.ACTIVE:
            breakeven_floor = pivot if max(b.high for b in bars[-10:]) >= pivot * 1.08 else stop_loss
            trailing_stop = round(max(stop_loss, breakeven_floor, ma20), 2)
            if last_close < stop_loss:
                new_status = WatchlistStatus.INVALIDATED
                reason = f"收盘 {last_close:.2f} 跌破硬止损 {stop_loss:.2f}，强制离场"
            elif last_close < trailing_stop:
                new_status = WatchlistStatus.EXITED
                reason = f"收盘 {last_close:.2f} 有效跌破移动止盈保护位 {trailing_stop:.2f}（MA20 {ma20:.2f}），趋势终结离场"
            else:
                reason = f"趋势延续（收 {last_close:.2f} > 保护位 {trailing_stop:.2f} / MA20 {ma20:.2f}）"

        # Tighten suggested position cap when market regime downgrades
        capped_pos = round(
            min(entry.trade_plan.suggested_position_pct, regime.max_single_position_pct),
            1,
        )
        updated_plan = entry.trade_plan.model_copy(
            update={"suggested_position_pct": capped_pos}
        )

        updated = entry.model_copy(
            update={
                "status": new_status,
                "last_updated_date": snapshot.trade_date,
                "days_in_watching": new_days_watching,
                "close_price": last_close,
                "trade_plan": updated_plan,
                "status_reason": reason,
            }
        )

        if new_status != entry.status:
            transitions.append(
                WatchlistTransition(
                    symbol=entry.symbol,
                    name=entry.name,
                    from_status=entry.status,
                    to_status=new_status,
                    reason=reason,
                )
            )

        if new_status.is_live:
            live.append(updated)
        else:
            archived.append(updated)

    return live, archived, transitions
