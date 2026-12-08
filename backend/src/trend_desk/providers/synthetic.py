from __future__ import annotations

from datetime import date, timedelta

from trend_desk.domain import (
    IndexSeries,
    MarketBreadth,
    OhlcvBar,
    RawMarketSnapshot,
    SectorSnapshot,
    StockSnapshot,
)


def _trading_calendar(total_days: int = 138) -> list[str]:
    dates: list[str] = []
    d = date(2026, 5, 18)
    while len(dates) < total_days:
        if d.weekday() < 5:
            dates.append(d.isoformat())
        d += timedelta(days=1)
    return dates


def _build_series(
    dates: list[str],
    base_prices: list[float],
    volumes: list[float],
    high_mults: list[float] | None = None,
    low_mults: list[float] | None = None,
) -> list[OhlcvBar]:
    bars: list[OhlcvBar] = []
    for i, dt in enumerate(dates):
        c = round(base_prices[i], 2)
        prev = base_prices[i - 1] if i > 0 else c
        o = round((prev + c) / 2.0, 2)
        hm = high_mults[i] if high_mults else 1.012
        lm = low_mults[i] if low_mults else 0.988
        h = round(max(o, c) * hm, 2)
        lo = round(min(o, c) * lm, 2)
        v = round(volumes[i], 2)
        bars.append(
            OhlcvBar(
                trade_date=dt,
                open=o,
                high=h,
                low=lo,
                close=c,
                volume=v,
                turnover_cny=round(v * c, 2),
            )
        )
    return bars


class SyntheticAShareProvider:
    """Deterministic multi-session A-share market dataset covering offensive, rotation, and defensive regimes."""

    def __init__(self) -> None:
        self._dates = _trading_calendar(138)
        # Last 8 sessions are exposed as runnable post-market trading days
        self._sessions = self._dates[-8:]
        self._full_benchmark, self._full_sectors, self._full_stocks = self._generate_universe()

    def list_trading_dates(self) -> list[str]:
        return list(self._sessions)

    def _generate_universe(
        self,
    ) -> tuple[IndexSeries, list[SectorSnapshot], list[StockSnapshot]]:
        n = len(self._dates)
        # Benchmark: 130 days uptrend, then 8-day arc: 4 offensive, 2 rotation, 2 defensive pullback
        bench_prices: list[float] = []
        for i in range(n - 8):
            bench_prices.append(3150.0 + i * 3.1)
        # Sessions 0..7
        tail_bench = [3560.0, 3585.0, 3608.0, 3622.0, 3590.0, 3555.0, 3440.0, 3380.0]
        bench_prices.extend(tail_bench)
        bench_vols = [1.0e8] * (n - 8) + [1.28e8, 1.32e8, 1.25e8, 1.18e8, 0.96e8, 0.90e8, 0.78e8, 0.72e8]
        benchmark = IndexSeries(
            code="000300.SH",
            name="沪深300",
            bars=_build_series(self._dates, bench_prices, bench_vols),
        )

        # Sectors
        ai_prices = [1200.0 + i * 5.2 for i in range(n - 8)] + [1895.0, 1930.0, 1975.0, 2005.0, 1995.0, 1980.0, 1910.0, 1860.0]
        ai_vols = [5e7] * (n - 8) + [7.8e7, 8.2e7, 8.0e7, 7.6e7, 6.2e7, 5.8e7, 5.1e7, 4.6e7]

        semi_prices = [1100.0 + i * 4.6 for i in range(n - 8)] + [1715.0, 1745.0, 1780.0, 1802.0, 1795.0, 1775.0, 1710.0, 1670.0]
        semi_vols = [4.5e7] * (n - 8) + [6.8e7, 7.1e7, 7.2e7, 6.9e7, 5.7e7, 5.3e7, 4.7e7, 4.2e7]

        defense_prices = [1000.0 + i * 1.4 for i in range(n - 8)] + [1185.0, 1188.0, 1192.0, 1190.0, 1182.0, 1170.0, 1140.0, 1120.0]
        defense_vols = [3e7] * (n - 8) + [3.1e7, 3.0e7, 3.2e7, 3.0e7, 2.8e7, 2.7e7, 2.5e7, 2.4e7]

        consumer_prices = [1600.0 - i * 1.6 for i in range(n - 8)] + [1385.0, 1378.0, 1370.0, 1362.0, 1355.0, 1345.0, 1320.0, 1300.0]
        consumer_vols = [3.5e7] * (n - 8) + [2.6e7] * 8

        # Helper to craft Stage-2 base + 8-day story
        def stage2_base(start: float, base_top: float, tail_p: list[float], tail_v: list[float], base_vol: float = 5e6) -> list[OhlcvBar]:
            prices: list[float] = []
            vols: list[float] = []
            hm: list[float] = []
            lm: list[float] = []
            # 110 days uptrend to base_top * 0.97
            for i in range(n - 28):
                prices.append(start + (base_top * 0.97 - start) * i / (n - 28))
                vols.append(base_vol)
                hm.append(1.012)
                lm.append(0.988)
            # 20 days tight consolidation below base_top
            for j in range(20):
                p = base_top * (0.972 + (0.012 if j % 2 == 0 else -0.006))
                prices.append(p)
                vols.append(base_vol * (0.72 if j >= 12 else 0.95))
                hm.append(1.015 if j < 10 else 1.008)
                lm.append(0.992)
            prices.extend(tail_p)
            vols.extend(tail_v)
            hm.extend([1.012] * len(tail_p))
            lm.extend([0.990] * len(tail_p))
            return _build_series(self._dates, prices, vols, hm, lm)

        stocks: list[StockSnapshot] = [
            # 1. Clean breakout on Session 0 -> Confirmed ACTIVE -> Eventually exits on Session 7 crash
            StockSnapshot(
                symbol="300308.SZ",
                name="中际旭创(示例)",
                exchange="SZ",
                sector_code="BK_AI",
                sector_name="算力光模块",
                bars=stage2_base(
                    82.0,
                    140.0,
                    tail_p=[145.2, 148.6, 152.0, 154.5, 153.2, 151.0, 146.0, 137.5],
                    tail_v=[1.05e7, 8.2e6, 7.6e6, 7.2e6, 5.5e6, 5.2e6, 6.4e6, 7.8e6],
                    base_vol=5.0e6,
                ),
            ),
            # 2. VCP tight base on Session 0 -> Breaks out on Session 2 -> Confirmed ACTIVE
            StockSnapshot(
                symbol="688981.SH",
                name="中芯国际(示例)",
                exchange="SH",
                sector_code="BK_SEMI",
                sector_name="半导体设备",
                bars=stage2_base(
                    46.0,
                    80.0,
                    tail_p=[78.8, 79.1, 83.2, 85.0, 86.2, 85.8, 84.1, 82.0],
                    tail_v=[3.1e6, 2.9e6, 9.8e6, 7.5e6, 6.8e6, 5.4e6, 5.0e6, 4.8e6],
                    base_vol=4.8e6,
                ),
            ),
            # 3. VCP watching on Session 0 -> Stays flat for 5 days -> Auto DROPPED (未走出趋势!)
            StockSnapshot(
                symbol="002371.SZ",
                name="北方华创(示例)",
                exchange="SZ",
                sector_code="BK_SEMI",
                sector_name="半导体设备",
                bars=stage2_base(
                    220.0,
                    360.0,
                    tail_p=[354.5, 355.0, 353.8, 354.2, 353.5, 352.0, 344.0, 338.0],
                    tail_v=[1.4e6, 1.3e6, 1.35e6, 1.25e6, 1.2e6, 1.3e6, 1.6e6, 1.7e6],
                    base_vol=2.1e6,
                ),
            ),
            # 4. Breakout on Session 0 -> False breakout plunge on Session 1 -> INVALIDATED
            StockSnapshot(
                symbol="300502.SZ",
                name="新易盛(示例)",
                exchange="SZ",
                sector_code="BK_AI",
                sector_name="算力光模块",
                bars=stage2_base(
                    60.0,
                    100.0,
                    tail_p=[103.5, 93.2, 92.0, 91.5, 90.0, 89.0, 86.0, 84.0],
                    tail_v=[9.5e6, 1.1e7, 6.0e6, 5.2e6, 4.8e6, 4.5e6, 5.0e6, 5.2e6],
                    base_vol=4.5e6,
                ),
            ),
            # 5. Breakout on Session 1 in AI sector -> Strong runner
            StockSnapshot(
                symbol="601138.SH",
                name="工业富联(示例)",
                exchange="SH",
                sector_code="BK_AI",
                sector_name="算力光模块",
                bars=stage2_base(
                    16.0,
                    26.0,
                    tail_p=[25.6, 27.1, 27.9, 28.4, 28.1, 27.8, 26.8, 25.2],
                    tail_v=[1.2e7, 3.6e7, 2.8e7, 2.4e7, 1.9e7, 1.8e7, 2.0e7, 2.3e7],
                    base_vol=1.8e7,
                ),
            ),
            # 6. Overextended stock (rejected by anti-chase filter)
            StockSnapshot(
                symbol="688012.SH",
                name="中微公司(过热示例)",
                exchange="SH",
                sector_code="BK_SEMI",
                sector_name="半导体设备",
                bars=stage2_base(
                    110.0,
                    180.0,
                    tail_p=[216.0, 224.0, 228.0, 220.0, 210.0, 202.0, 192.0, 185.0],
                    tail_v=[9.0e6, 9.5e6, 8.8e6, 7.5e6, 6.8e6, 6.2e6, 6.0e6, 5.8e6],
                    base_vol=4.0e6,
                ),
            ),
            # 7. Weak/flat peers across sectors for realistic RPS distribution
            StockSnapshot(
                symbol="600893.SH",
                name="航发动力(示例)",
                exchange="SH",
                sector_code="BK_DEFENSE",
                sector_name="军工电子",
                bars=_build_series(self._dates, [34.0 + i * 0.03 for i in range(n)], [4e6] * n),
            ),
            StockSnapshot(
                symbol="000768.SZ",
                name="中航西飞(示例)",
                exchange="SZ",
                sector_code="BK_DEFENSE",
                sector_name="军工电子",
                bars=_build_series(self._dates, [25.0 + i * 0.01 for i in range(n)], [4.5e6] * n),
            ),
            StockSnapshot(
                symbol="600519.SH",
                name="传统白酒(弱势示例)",
                exchange="SH",
                sector_code="BK_CONS",
                sector_name="传统消费",
                bars=_build_series(self._dates, [1680.0 - i * 1.3 for i in range(n)], [2.5e5] * n),
            ),
            StockSnapshot(
                symbol="000858.SZ",
                name="消费蓝筹(弱势示例)",
                exchange="SZ",
                sector_code="BK_CONS",
                sector_name="传统消费",
                bars=_build_series(self._dates, [155.0 - i * 0.14 for i in range(n)], [2.0e6] * n),
            ),
            # 8. Excluded universe examples (must NEVER enter watchlist)
            StockSnapshot(
                symbol="830799.BJ",
                name="北交算力(应剔除)",
                exchange="BJ",
                sector_code="BK_AI",
                sector_name="算力光模块",
                bars=stage2_base(
                    18.0,
                    30.0,
                    tail_p=[31.5, 32.0, 32.5, 33.0, 32.8, 32.2, 31.0, 30.0],
                    tail_v=[9.0e6] * 8,
                    base_vol=4.0e6,
                ),
            ),
            StockSnapshot(
                symbol="000999.SZ",
                name="*ST科技(应剔除)",
                exchange="SZ",
                sector_code="BK_AI",
                sector_name="算力光模块",
                is_st=True,
                bars=stage2_base(
                    6.0,
                    10.0,
                    tail_p=[10.6, 10.9, 11.2, 11.4, 11.2, 11.0, 10.5, 10.0],
                    tail_v=[1.5e7] * 8,
                    base_vol=7.0e6,
                ),
            ),
        ]

        sectors = [
            SectorSnapshot(
                code="BK_AI",
                name="算力光模块",
                bars=_build_series(self._dates, ai_prices, ai_vols),
                constituent_symbols=["300308.SZ", "300502.SZ", "601138.SH"],
            ),
            SectorSnapshot(
                code="BK_SEMI",
                name="半导体设备",
                bars=_build_series(self._dates, semi_prices, semi_vols),
                constituent_symbols=["688981.SH", "002371.SZ", "688012.SH"],
            ),
            SectorSnapshot(
                code="BK_DEFENSE",
                name="军工电子",
                bars=_build_series(self._dates, defense_prices, defense_vols),
                constituent_symbols=["600893.SH", "000768.SZ"],
            ),
            SectorSnapshot(
                code="BK_CONS",
                name="传统消费",
                bars=_build_series(self._dates, consumer_prices, consumer_vols),
                constituent_symbols=["600519.SH", "000858.SZ"],
            ),
        ]
        return benchmark, sectors, stocks

    def _breadth_for_session_index(self, session_idx: int) -> MarketBreadth:
        # 0..3: Offensive, 4..5: Rotation, 6..7: Defensive
        profiles = [
            MarketBreadth(advancing=3650, declining=1100, flat=180, limit_up=88, limit_down=5, total_turnover_cny=1.36e12, avg_20d_turnover_cny=1.05e12),
            MarketBreadth(advancing=3480, declining=1280, flat=170, limit_up=79, limit_down=7, total_turnover_cny=1.32e12, avg_20d_turnover_cny=1.06e12),
            MarketBreadth(advancing=3320, declining=1420, flat=190, limit_up=72, limit_down=9, total_turnover_cny=1.26e12, avg_20d_turnover_cny=1.07e12),
            MarketBreadth(advancing=3100, declining=1650, flat=180, limit_up=65, limit_down=11, total_turnover_cny=1.18e12, avg_20d_turnover_cny=1.08e12),
            MarketBreadth(advancing=2150, declining=2580, flat=200, limit_up=42, limit_down=18, total_turnover_cny=9.6e11, avg_20d_turnover_cny=1.08e12),
            MarketBreadth(advancing=1980, declining=2760, flat=190, limit_up=36, limit_down=22, total_turnover_cny=9.0e11, avg_20d_turnover_cny=1.07e12),
            MarketBreadth(advancing=920, declining=3880, flat=130, limit_up=14, limit_down=58, total_turnover_cny=7.4e11, avg_20d_turnover_cny=1.05e12),
            MarketBreadth(advancing=780, declining=4040, flat=110, limit_up=11, limit_down=72, total_turnover_cny=6.8e11, avg_20d_turnover_cny=1.03e12),
        ]
        return profiles[session_idx]

    def get_session_snapshot(self, trade_date: str) -> RawMarketSnapshot:
        if trade_date not in self._sessions:
            raise KeyError(f"Unknown trading date: {trade_date}")

        end_idx = self._dates.index(trade_date) + 1
        session_idx = self._sessions.index(trade_date)

        bench = IndexSeries(
            code=self._full_benchmark.code,
            name=self._full_benchmark.name,
            bars=self._full_benchmark.bars[:end_idx],
        )
        sectors = [
            SectorSnapshot(
                code=s.code,
                name=s.name,
                bars=s.bars[:end_idx],
                constituent_symbols=list(s.constituent_symbols),
            )
            for s in self._full_sectors
        ]
        stocks = [
            st.model_copy(update={"bars": st.bars[:end_idx]})
            for st in self._full_stocks
        ]

        return RawMarketSnapshot(
            trade_date=trade_date,
            benchmark=bench,
            indices=[bench],
            breadth=self._breadth_for_session_index(session_idx),
            sectors=sectors,
            stocks=stocks,
        )
