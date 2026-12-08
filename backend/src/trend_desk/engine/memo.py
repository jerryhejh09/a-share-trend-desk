from __future__ import annotations

from trend_desk.domain import (
    LeadingSectorAssessment,
    MarketRegimeAssessment,
    WatchlistEntry,
    WatchlistStatus,
    WatchlistTransition,
)


def synthesize_trader_memo(
    trade_date: str,
    regime: MarketRegimeAssessment,
    leading_sectors: list[LeadingSectorAssessment],
    active_watchlist: list[WatchlistEntry],
    archived_entries: list[WatchlistEntry],
    transitions: list[WatchlistTransition],
) -> str:
    """Deterministic trader-grade post-market briefing memo (LLM slot can wrap this later)."""
    sec_text = (
        "、".join(f"{s.sector_name}(RPS {s.rps_20d:.0f})" for s in leading_sectors)
        if leading_sectors
        else "暂无符合主线标准的领涨板块"
    )
    triggered = [e for e in active_watchlist if e.status == WatchlistStatus.TRIGGERED]
    watching = [e for e in active_watchlist if e.status == WatchlistStatus.WATCHING]
    active = [e for e in active_watchlist if e.status == WatchlistStatus.ACTIVE]

    lines = [
        f"【{trade_date} 盘后交易员备忘录】",
        f"1. 大盘定性与仓位：{regime.summary}",
        f"2. 主线共识方向：{sec_text}。",
        (
            f"3. 备选池结构：当前活跃池共 {len(active_watchlist)} 只"
            f"（突破触发 {len(triggered)} / 临近观察 {len(watching)} / 趋势跟踪 {len(active)}），"
            f"本日淘汰/离场归档 {len(archived_entries)} 只。"
        ),
    ]
    if transitions:
        top_changes = "；".join(
            f"{t.name}({t.symbol}) {t.from_status.value if t.from_status else 'NEW'}→{t.to_status.value}"
            for t in transitions[:5]
        )
        lines.append(f"4. 关键状态变化：{top_changes}。")
    else:
        lines.append("4. 关键状态变化：今日无新增触发或淘汰变化，按既有计划执行。")

    return "\n".join(lines)
