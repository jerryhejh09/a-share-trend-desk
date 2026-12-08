from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    EvidenceItem,
    LeadingSectorAssessment,
    MarketRegimeAssessment,
    MarketRegimeKind,
    RawMarketSnapshot,
    StockSnapshot,
    TradePlan,
    TrendSetupKind,
    WatchlistEntry,
    WatchlistStatus,
    WatchlistTransition,
)
from trend_desk.engine.indicators import atr, closes, cross_sectional_rps, pct_change, sma, volumes


@dataclass(frozen=True)
class SetupSignal:
    setup_kind: TrendSetupKind
    initial_status: WatchlistStatus
    pivot_price: float
    stop_loss: float
    bonus_score: float
    entry_trigger: str
    trailing_exit_rule: str
    invalidation_conditions: list[str]
    evidence: list[EvidenceItem]
    status_reason: str


class SetupDetector(Protocol):
    def detect(self, stock: StockSnapshot, config: StrategyConfig) -> SetupSignal | None: ...


def is_eligible_stock(stock: StockSnapshot, config: StrategyConfig) -> bool:
    if stock.exchange.upper() in config.excluded_exchanges:
        return False
    if stock.symbol.upper().endswith(".BJ"):
        return False
    if stock.is_st or "ST" in stock.name.upper():
        return False
    if stock.is_suspended:
        return False
    if stock.listed_days < config.min_listed_days:
        return False
    if len(stock.bars) < 65:
        return False
    if stock.bars[-1].turnover_cny < config.min_daily_turnover_cny:
        return False
    return True


def _is_stage2_uptrend(stock: StockSnapshot, config: StrategyConfig) -> tuple[bool, float, float]:
    c = closes(stock.bars)
    last_close = c[-1]
    ma20 = sma(c, 20)
    ma60 = sma(c, 60)
    ma120 = sma(c, 120) or ma60
    ma60_prev = sma(c[:-5], 60) if len(c) >= 65 else ma60

    if ma20 is None or ma60 is None or ma120 is None or ma60_prev is None:
        return False, 0.0, 0.0

    extension_pct = (last_close - ma20) / ma20 * 100.0
    in_uptrend = (
        last_close > ma20
        and ma20 > ma60
        and ma60 >= ma120 * 0.99
        and ma60 >= ma60_prev
    )
    not_overextended = extension_pct <= config.max_extension_above_ma20_pct
    return (in_uptrend and not_overextended), ma20, extension_pct


def _clamp_stop_loss(entry_ref: float, raw_stop: float, config: StrategyConfig) -> float:
    min_stop = entry_ref * (1.0 - config.max_stop_loss_pct / 100.0)
    max_stop = entry_ref * (1.0 - config.min_stop_loss_pct / 100.0)
    clamped = max(min_stop, min(max_stop, raw_stop))
    return round(clamped, 2)


class BreakoutConfirmedDetector:
    def detect(self, stock: StockSnapshot, config: StrategyConfig) -> SetupSignal | None:
        bars = stock.bars
        lookback = config.breakout_lookback_days
        if len(bars) < lookback + 2:
            return None

        prior = bars[-(lookback + 1) : -1]
        today = bars[-1]
        pivot = max(b.high for b in prior)
        avg_vol_20 = sma(volumes(bars[:-1]), 20) or today.volume
        vol_ratio = today.volume / avg_vol_20 if avg_vol_20 > 0 else 1.0

        if today.close <= pivot or vol_ratio < config.breakout_min_volume_ratio:
            return None

        base_low = min(b.low for b in prior[-10:])
        atr_val = atr(bars, 14) or (today.close * 0.03)
        raw_stop = max(base_low * 0.99, today.close - 1.8 * atr_val)
        stop_loss = _clamp_stop_loss(today.close, raw_stop, config)

        return SetupSignal(
            setup_kind=TrendSetupKind.BREAKOUT_CONFIRMED,
            initial_status=WatchlistStatus.TRIGGERED,
            pivot_price=round(pivot, 2),
            stop_loss=stop_loss,
            bonus_score=22.0,
            entry_trigger=f"已放量突破 {lookback} 日箱体上沿 {pivot:.2f}，次日回踩不破 {pivot:.2f} 或站稳开盘可按计划介入",
            trailing_exit_rule="脱离成本区 8% 后止损上移至成本价；趋势延续期以收盘有效跌破 MA20 作为移动止盈线",
            invalidation_conditions=[
                f"收盘跌破硬止损位 {stop_loss:.2f} 无条件离场",
                f"次日放量反包跌回突破位 {pivot:.2f} 下方视为假突破，取消跟踪",
            ],
            evidence=[
                EvidenceItem(
                    label="突破结构",
                    value=f"收盘 {today.close:.2f} > {lookback}日高点 {pivot:.2f} (+{(today.close - pivot) / pivot * 100:.1f}%)",
                    interpretation="有效站上中期箱体阻力位",
                ),
                EvidenceItem(
                    label="突破量能",
                    value=f"当日量比 {vol_ratio:.2f}x（较20日均量）",
                    interpretation="真金白银放量确认，非无量虚破",
                ),
            ],
            status_reason=f"放量 {vol_ratio:.2f}x 突破 {lookback} 日高点 {pivot:.2f}，触发突破信号",
        )


class VcpTightBaseDetector:
    def detect(self, stock: StockSnapshot, config: StrategyConfig) -> SetupSignal | None:
        bars = stock.bars
        lookback = config.breakout_lookback_days
        if len(bars) < lookback + 2:
            return None

        recent = bars[-10:]
        today = bars[-1]
        pivot = max(b.high for b in bars[-lookback:])
        range_high = max(b.high for b in recent)
        range_low = min(b.low for b in recent)
        range_pct = (range_high - range_low) / max(range_low, 0.01) * 100.0
        dist_to_pivot = (pivot - today.close) / max(pivot, 0.01) * 100.0

        vol_5 = sma(volumes(bars), 5) or today.volume
        vol_20 = sma(volumes(bars), 20) or vol_5
        vol_ratio = vol_5 / vol_20 if vol_20 > 0 else 1.0

        if not (
            0.0 < dist_to_pivot <= config.vcp_max_distance_to_pivot_pct
            and range_pct <= config.vcp_max_range_pct
            and vol_ratio <= config.vcp_max_volume_ratio
        ):
            return None

        stop_loss = _clamp_stop_loss(pivot, range_low * 0.99, config)
        return SetupSignal(
            setup_kind=TrendSetupKind.VCP_TIGHT_BASE,
            initial_status=WatchlistStatus.WATCHING,
            pivot_price=round(pivot, 2),
            stop_loss=stop_loss,
            bonus_score=16.0,
            entry_trigger=f"等待放量（≥{config.breakout_min_volume_ratio:.1f}x）向上突破 Pivot {pivot:.2f} 再触发介入，未突破前保持观察",
            trailing_exit_rule="突破确认后脱离成本区上移止损至保本，趋势段沿 MA20 移动止盈",
            invalidation_conditions=[
                f"收盘跌破紧致整理箱体下沿 {range_low:.2f} 立即移出观察池",
                f"连续 {config.max_watching_days} 个交易日未能突破 {pivot:.2f} 自动淘汰",
            ],
            evidence=[
                EvidenceItem(
                    label="VCP 波动收缩",
                    value=f"近10日振幅 {range_pct:.1f}%，距突破位 {pivot:.2f} 仅 {dist_to_pivot:.1f}%",
                    interpretation="筹码锁定良好，处于突破临界点",
                ),
                EvidenceItem(
                    label="缩量蓄势",
                    value=f"5日/20日量比 {vol_ratio:.2f}x",
                    interpretation="抛压枯竭，等待增量资金点火",
                ),
            ],
            status_reason=f"近10日缩量紧致整理（振幅 {range_pct:.1f}%），临近突破位 {pivot:.2f}",
        )


class PullbackRetestDetector:
    def detect(self, stock: StockSnapshot, config: StrategyConfig) -> SetupSignal | None:
        bars = stock.bars
        if len(bars) < 30:
            return None

        c = closes(bars)
        today = bars[-1]
        ma20 = sma(c, 20) or today.close
        dist_ma20 = (today.close - ma20) / ma20 * 100.0
        vol_20 = sma(volumes(bars[:-1]), 20) or today.volume
        vol_ratio = today.volume / vol_20 if vol_20 > 0 else 1.0
        prior_20_high = max(b.high for b in bars[-20:-1])

        if not (
            0.0 <= dist_ma20 <= config.pullback_max_distance_to_ma20_pct
            and vol_ratio <= config.pullback_max_volume_ratio
            and today.close < prior_20_high * 0.98
        ):
            return None

        pivot = round(max(b.high for b in bars[-5:]), 2)
        stop_loss = _clamp_stop_loss(today.close, ma20 * 0.975, config)
        return SetupSignal(
            setup_kind=TrendSetupKind.PULLBACK_RETEST,
            initial_status=WatchlistStatus.WATCHING,
            pivot_price=pivot,
            stop_loss=stop_loss,
            bonus_score=14.0,
            entry_trigger=f"缩量回踩 MA20 ({ma20:.2f}) 获支撑，等待放量站上近5日高点 {pivot:.2f} 确认转强",
            trailing_exit_rule="站稳转强后沿 MA20 持有，有效跌破 MA20 离场",
            invalidation_conditions=[
                f"放量跌破 MA20 与硬止损位 {stop_loss:.2f} 立即淘汰",
                f"连续 {config.max_watching_days} 日无法重拾升势自动移出",
            ],
            evidence=[
                EvidenceItem(
                    label="回踩支撑位置",
                    value=f"收盘 {today.close:.2f}，距 MA20 ({ma20:.2f}) +{dist_ma20:.1f}%",
                    interpretation="低风险回踩均线支撑区，盈亏比友好",
                ),
                EvidenceItem(
                    label="回调缩量",
                    value=f"当日量比 {vol_ratio:.2f}x",
                    interpretation="获利盘温和清洗，主力未明显派发",
                ),
            ],
            status_reason=f"缩量回踩 MA20 附近（+{dist_ma20:.1f}%），等待放量转强突破 {pivot:.2f}",
        )


DEFAULT_DETECTORS: tuple[SetupDetector, ...] = (
    BreakoutConfirmedDetector(),
    VcpTightBaseDetector(),
    PullbackRetestDetector(),
)


def compute_stock_rps_map(stocks: list[StockSnapshot], benchmark_mom_20: float) -> dict[str, float]:
    excess_list: list[tuple[str, float]] = []
    for st in stocks:
        mom = pct_change(st.bars, 20)
        if mom is not None:
            excess_list.append((st.symbol, mom - benchmark_mom_20))
    return cross_sectional_rps(excess_list)


def scan_new_candidates(
    snapshot: RawMarketSnapshot,
    regime: MarketRegimeAssessment,
    leading_sectors: list[LeadingSectorAssessment],
    config: StrategyConfig,
    detectors: tuple[SetupDetector, ...] = DEFAULT_DETECTORS,
) -> tuple[list[WatchlistEntry], list[WatchlistTransition]]:
    # Defensive regime strictly prohibits opening new positions
    if regime.regime == MarketRegimeKind.DEFENSIVE or regime.max_single_position_pct <= 0:
        return [], []

    eligible = [s for s in snapshot.stocks if is_eligible_stock(s, config)]
    if not eligible:
        return [], []

    bench_mom = pct_change(snapshot.benchmark.bars, 20) or 0.0
    rps_map = compute_stock_rps_map(eligible, bench_mom)
    leading_codes = {sec.sector_code for sec in leading_sectors}

    candidates: list[WatchlistEntry] = []
    for stock in eligible:
        in_leading = stock.sector_code in leading_codes
        is_unclassified = stock.sector_code == "MARKET_UNCLASSIFIED"
        if leading_codes and not in_leading and not is_unclassified:
            continue

        ok_trend, ma20, extension_pct = _is_stage2_uptrend(stock, config)
        if not ok_trend:
            continue

        stock_rps = rps_map.get(stock.symbol, 0.0)
        if stock_rps < config.min_stock_rps_20d:
            continue

        signal: SetupSignal | None = None
        for detector in detectors:
            signal = detector.detect(stock, config)
            if signal is not None:
                break

        if signal is None:
            continue

        last_close = stock.bars[-1].close
        entry_ref = (
            last_close
            if signal.setup_kind == TrendSetupKind.BREAKOUT_CONFIRMED
            else signal.pivot_price
        )
        risk_pct = round((entry_ref - signal.stop_loss) / max(entry_ref, 0.01) * 100.0, 2)
        risk_pct = max(risk_pct, 0.5)

        raw_pos = config.risk_per_trade_pct / risk_pct * 100.0
        suggested_pos = round(min(raw_pos, regime.max_single_position_pct), 1)

        evidence = [
            EvidenceItem(
                label="第二阶段趋势与防追高",
                value=f"RPS {stock_rps:.1f} | 收 {last_close:.2f} 距 MA20 ({ma20:.2f}) +{extension_pct:.1f}%",
                interpretation="处于主线板块上升趋势且未过度乖离",
            ),
            *signal.evidence,
            EvidenceItem(
                label="风控与仓位测算",
                value=f"止损 {signal.stop_loss:.2f}（单笔风险 {risk_pct:.1f}%）→ 建议仓位 ≤ {suggested_pos:.1f}%",
                interpretation=f"按单笔净值风险 {config.risk_per_trade_pct:.1f}% 倒推，受大盘单票上限 {regime.max_single_position_pct:.0f}% 约束",
            ),
        ]

        plan = TradePlan(
            setup_kind=signal.setup_kind,
            pivot_price=signal.pivot_price,
            stop_loss=signal.stop_loss,
            risk_pct=risk_pct,
            suggested_position_pct=suggested_pos,
            entry_trigger=signal.entry_trigger,
            trailing_exit_rule=signal.trailing_exit_rule,
            invalidation_conditions=signal.invalidation_conditions,
            evidence=evidence,
        )

        score = round(min(100.0, stock_rps * 0.65 + signal.bonus_score + (10.0 if in_leading else 0.0)), 1)
        candidates.append(
            WatchlistEntry(
                symbol=stock.symbol,
                name=stock.name,
                sector_code=stock.sector_code,
                sector_name=stock.sector_name,
                status=signal.initial_status,
                entered_date=snapshot.trade_date,
                last_updated_date=snapshot.trade_date,
                days_in_watching=1 if signal.initial_status == WatchlistStatus.WATCHING else 0,
                close_price=round(last_close, 2),
                rps_20d=stock_rps,
                score=score,
                trade_plan=plan,
                status_reason=signal.status_reason,
            )
        )

    candidates.sort(key=lambda e: e.score, reverse=True)
    candidates = candidates[: config.max_active_watchlist_size]
    transitions = [
        WatchlistTransition(
            symbol=e.symbol,
            name=e.name,
            from_status=None,
            to_status=e.status,
            reason=e.status_reason,
        )
        for e in candidates
    ]
    return candidates, transitions
