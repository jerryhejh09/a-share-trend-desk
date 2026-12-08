from __future__ import annotations

from trend_desk.domain import OhlcvBar


def sma(values: list[float], period: int) -> float | None:
    if len(values) < period or period <= 0:
        return None
    return sum(values[-period:]) / period


def closes(bars: list[OhlcvBar]) -> list[float]:
    return [b.close for b in bars]


def volumes(bars: list[OhlcvBar]) -> list[float]:
    return [b.volume for b in bars]


def pct_change(bars: list[OhlcvBar], lookback: int) -> float | None:
    if len(bars) <= lookback or lookback <= 0:
        return None
    prev = bars[-(lookback + 1)].close
    if prev <= 0:
        return None
    return (bars[-1].close - prev) / prev * 100.0


def atr(bars: list[OhlcvBar], period: int = 14) -> float | None:
    if len(bars) < period + 1:
        return None
    trs: list[float] = []
    for i in range(len(bars) - period, len(bars)):
        cur = bars[i]
        prev_close = bars[i - 1].close
        tr = max(
            cur.high - cur.low,
            abs(cur.high - prev_close),
            abs(cur.low - prev_close),
        )
        trs.append(tr)
    return sum(trs) / len(trs)


def cross_sectional_rps(excess_pairs: list[tuple[str, float]]) -> dict[str, float]:
    """Compute 0-100 cross-sectional RPS percentile rank from excess returns."""
    if not excess_pairs:
        return {}
    sorted_vals = sorted(val for _, val in excess_pairs)
    n = len(sorted_vals)
    result: dict[str, float] = {}
    for key, val in excess_pairs:
        if n == 1:
            result[key] = 85.0 if val > 0 else 30.0
        else:
            rank = sum(1 for x in sorted_vals if x < val)
            result[key] = round((rank + 1) / n * 100.0, 1)
    return result
