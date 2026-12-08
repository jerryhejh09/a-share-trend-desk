from __future__ import annotations

from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    EvidenceItem,
    MarketRegimeAssessment,
    MarketRegimeKind,
    RawMarketSnapshot,
)
from trend_desk.engine.indicators import closes, sma


def evaluate_market_regime(
    snapshot: RawMarketSnapshot, config: StrategyConfig
) -> MarketRegimeAssessment:
    bars = snapshot.benchmark.bars
    price_series = closes(bars)
    last_close = price_series[-1]
    ma20 = sma(price_series, 20) or last_close
    ma60 = sma(price_series, 60) or ma20
    ma120 = sma(price_series, 120) or ma60
    ma60_prev = sma(price_series[:-5], 60) if len(price_series) >= 65 else ma60

    # 1. Index trend structure (0 - 40 pts)
    trend_pts = 0.0
    if last_close > ma20:
        trend_pts += 12.0
    if ma20 > ma60:
        trend_pts += 12.0
    if ma60 > ma120:
        trend_pts += 8.0
    if ma60_prev is not None and ma60 >= ma60_prev:
        trend_pts += 8.0

    # 2. Breadth (0 - 25 pts)
    breadth = snapshot.breadth
    total_active = max(breadth.advancing + breadth.declining, 1)
    adv_ratio = breadth.advancing / total_active
    breadth_pts = min(25.0, max(0.0, adv_ratio * 25.0))

    # 3. Sentiment / Limit-up vs Limit-down (0 - 20 pts)
    limit_total = breadth.limit_up + breadth.limit_down
    if limit_total == 0:
        sentiment_ratio = 0.5
    else:
        sentiment_ratio = breadth.limit_up / limit_total
    sentiment_pts = min(20.0, max(0.0, sentiment_ratio * 20.0))

    # 4. Volume participation (0 - 15 pts)
    vol_ratio = (
        breadth.total_turnover_cny / breadth.avg_20d_turnover_cny
        if breadth.avg_20d_turnover_cny > 0
        else 1.0
    )
    if vol_ratio >= 1.15:
        volume_pts = 15.0
    elif vol_ratio >= 0.95:
        volume_pts = 10.0
    elif vol_ratio >= 0.8:
        volume_pts = 5.0
    else:
        volume_pts = 0.0

    total_score = round(trend_pts + breadth_pts + sentiment_pts + volume_pts, 1)

    if total_score >= config.offensive_score_threshold:
        regime = MarketRegimeKind.OFFENSIVE
        max_total = config.offensive_max_total_exposure_pct
        max_single = config.offensive_max_single_position_pct
        summary = (
            f"{snapshot.benchmark.name}多头结构完整、赚钱效应扩散，市场处于进攻窗口，"
            f"可围绕主线板块执行右侧趋势突破，总仓位上限 {max_total:.0f}%。"
        )
        discipline_rules = [
            f"总仓位上限 {max_total:.0f}%，单票上限 {max_single:.0f}%，单笔风险控制在账户净值 {config.risk_per_trade_pct:.1f}% 以内。",
            "只做主线板块内符合第二阶段结构的突破或缩量回踩，拒绝远离 20 日线的追高。",
            "任何新仓必须先设好硬止损位再下单，收盘跌破止损无条件执行。",
        ]
    elif total_score >= config.defensive_score_threshold:
        regime = MarketRegimeKind.ROTATION
        max_total = config.rotation_max_total_exposure_pct
        max_single = config.rotation_max_single_position_pct
        summary = (
            f"盘面呈结构性震荡轮动（综合评分 {total_score}），指数与广度存在分歧，"
            f"仅允许聚焦最强主线精选试错，总仓位压缩至 {max_total:.0f}% 以内。"
        )
        discipline_rules = [
            f"总仓位上限 {max_total:.0f}%，单票上限 {max_single:.0f}%，降低试错频率。",
            "优先选择缩量紧致整理（VCP）与回踩支撑，减少对高乖离放量阳线的追击。",
            "若次日不能迅速脱离成本区，严防假突破回落。",
        ]
    else:
        regime = MarketRegimeKind.DEFENSIVE
        max_total = config.defensive_max_total_exposure_pct
        max_single = config.defensive_max_single_position_pct
        summary = (
            f"大盘处于空头/弱势派发期（综合评分 {total_score}），涨跌广度与量能均不支持趋势突破，"
            "纪律要求防守空仓等待右侧信号重现，绝不硬找交易机会。"
        )
        discipline_rules = [
            "禁止开新仓（总仓位上限 0%），管住手保存本金是当前最高优先级。",
            "仅对已有持仓执行硬止损与移动止盈管理，破位果断离场。",
            "每日继续记录强势抗跌标的，等待大盘重返 MA20 且广度修复后再出手。",
        ]

    structure_desc = (
        "多头排列"
        if last_close > ma20 > ma60 > ma120
        else "空头压制"
        if last_close < ma20 < ma60
        else "均线纠缠/震荡"
    )
    evidence = [
        EvidenceItem(
            label=f"{snapshot.benchmark.name}均线结构",
            value=f"收 {last_close:.2f} | MA20 {ma20:.2f} | MA60 {ma60:.2f} | MA120 {ma120:.2f}",
            interpretation=f"趋势结构：{structure_desc}（得分 {trend_pts:.0f}/40）",
        ),
        EvidenceItem(
            label="全市场涨跌广度",
            value=f"涨 {breadth.advancing} / 跌 {breadth.declining}（上涨占比 {adv_ratio * 100:.1f}%）",
            interpretation=(
                "普涨格局，容错率高"
                if adv_ratio >= 0.6
                else "普跌亏钱效应明显"
                if adv_ratio <= 0.35
                else "结构分化，个股轮动"
            ),
        ),
        EvidenceItem(
            label="涨跌停情绪比",
            value=f"涨停 {breadth.limit_up} / 跌停 {breadth.limit_down}",
            interpretation=(
                "短线接力情绪活跃"
                if breadth.limit_up >= max(breadth.limit_down * 3, 40)
                else "恐慌盘涌出，风险偏好骤降"
                if breadth.limit_down >= 25
                else "情绪中性偏谨慎"
            ),
        ),
        EvidenceItem(
            label="两市成交量能",
            value=f"{breadth.total_turnover_cny / 1e12:.2f} 万亿（较20日均量 {vol_ratio:.2f}x）",
            interpretation=(
                "增量资金进场确认"
                if vol_ratio >= 1.15
                else "缩量观望，缺乏持续推力"
                if vol_ratio < 0.85
                else "存量温和换手"
            ),
        ),
    ]

    return MarketRegimeAssessment(
        regime=regime,
        max_total_exposure_pct=max_total,
        max_single_position_pct=max_single,
        score=total_score,
        summary=summary,
        discipline_rules=discipline_rules,
        evidence=evidence,
    )
