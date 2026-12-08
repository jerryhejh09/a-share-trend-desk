from __future__ import annotations

from trend_desk.config import StrategyConfig
from trend_desk.domain import (
    EvidenceItem,
    LeadingSectorAssessment,
    RawMarketSnapshot,
)
from trend_desk.engine.indicators import closes, cross_sectional_rps, pct_change, sma, volumes


def rank_sectors(
    snapshot: RawMarketSnapshot, config: StrategyConfig
) -> tuple[list[LeadingSectorAssessment], list[LeadingSectorAssessment]]:
    if not snapshot.sectors:
        return [], []

    bench_mom = pct_change(snapshot.benchmark.bars, 20) or 0.0
    stocks_by_symbol = {s.symbol: s for s in snapshot.stocks}

    raw_metrics: list[dict] = []
    for sector in snapshot.sectors:
        mom_20 = pct_change(sector.bars, 20) or 0.0
        excess_20 = mom_20 - bench_mom
        c = closes(sector.bars)
        v = volumes(sector.bars)
        last_close = c[-1]
        ma20 = sma(c, 20) or last_close
        ma60 = sma(c, 60) or ma20
        vol5 = sma(v, 5) or 1.0
        vol20 = sma(v, 20) or vol5
        vol_ratio = vol5 / vol20 if vol20 > 0 else 1.0

        # Constituent breadth
        constituents = [
            stocks_by_symbol[sym]
            for sym in sector.constituent_symbols
            if sym in stocks_by_symbol
        ]
        if not constituents:
            constituents = [s for s in snapshot.stocks if s.sector_code == sector.code]

        if constituents:
            above_ma20_count = 0
            for st in constituents:
                sc = closes(st.bars)
                st_ma20 = sma(sc, 20) or sc[-1]
                if sc[-1] > st_ma20:
                    above_ma20_count += 1
            pct_above_ma20 = above_ma20_count / len(constituents) * 100.0
        else:
            pct_above_ma20 = 100.0 if last_close > ma20 else 0.0

        raw_metrics.append(
            {
                "sector": sector,
                "mom_20": mom_20,
                "excess_20": excess_20,
                "last_close": last_close,
                "ma20": ma20,
                "ma60": ma60,
                "vol_ratio": vol_ratio,
                "pct_above_ma20": pct_above_ma20,
            }
        )

    # Compute cross-sectional RPS (0 - 100) from 20d excess return
    rps_map = cross_sectional_rps([(m["sector"].code, m["excess_20"]) for m in raw_metrics])

    assessments: list[LeadingSectorAssessment] = []
    for m in raw_metrics:
        rps = rps_map[m["sector"].code]

        rps_pts = rps * 0.40
        trend_pts = 0.0
        if m["last_close"] > m["ma20"]:
            trend_pts += 12.0
        if m["ma20"] > m["ma60"]:
            trend_pts += 8.0

        vol_ratio = m["vol_ratio"]
        if vol_ratio >= 1.3:
            vol_pts = 20.0
        elif vol_ratio >= 1.05:
            vol_pts = 14.0
        elif vol_ratio >= 0.9:
            vol_pts = 8.0
        else:
            vol_pts = 2.0

        breadth_pts = m["pct_above_ma20"] * 0.20
        score = round(rps_pts + trend_pts + vol_pts + breadth_pts, 1)

        sec = m["sector"]
        evidence = [
            EvidenceItem(
                label="20日相对强度 (RPS)",
                value=f"RPS {rps:.1f}（20日涨幅 {m['mom_20']:+.1f}%，超额 {m['excess_20']:+.1f}%）",
                interpretation="显著跑赢基准" if m["excess_20"] > 2.0 else "弱于或持平基准",
            ),
            EvidenceItem(
                label="量能扩张比 (5日/20日)",
                value=f"{vol_ratio:.2f}x",
                interpretation="资金持续流入" if vol_ratio >= 1.2 else "量能一般或萎缩",
            ),
            EvidenceItem(
                label="板块内部趋势广度",
                value=f"{m['pct_above_ma20']:.0f}% 成分股站上 MA20",
                interpretation="板块形成群体共振" if m["pct_above_ma20"] >= 60.0 else "缺乏板块共振",
            ),
        ]

        assessments.append(
            LeadingSectorAssessment(
                sector_code=sec.code,
                sector_name=sec.name,
                rps_20d=rps,
                momentum_20d_pct=round(m["mom_20"], 2),
                volume_ratio_5d_vs_20d=round(vol_ratio, 2),
                pct_above_ma20=round(m["pct_above_ma20"], 1),
                score=score,
                is_leading=False,
                evidence=evidence,
            )
        )

    assessments.sort(key=lambda a: a.score, reverse=True)

    # Mark top qualifying sectors as leading
    leading: list[LeadingSectorAssessment] = []
    # Re-lookup trend condition for strict leadership
    metrics_by_code = {m["sector"].code: m for m in raw_metrics}
    updated_all: list[LeadingSectorAssessment] = []
    for item in assessments:
        m = metrics_by_code[item.sector_code]
        qualifies = (
            len(leading) < config.max_leading_sectors
            and item.score >= config.min_leading_sector_score
            and m["last_close"] > m["ma20"]
            and m["mom_20"] > 0
        )
        if qualifies:
            item = item.model_copy(update={"is_leading": True})
            leading.append(item)
        updated_all.append(item)

    return leading, updated_all
