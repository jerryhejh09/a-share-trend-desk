from __future__ import annotations

from typing import Protocol

from trend_desk.domain import RawMarketSnapshot


class MarketDataProvider(Protocol):
    def list_trading_dates(self) -> list[str]: ...

    def get_session_snapshot(self, trade_date: str) -> RawMarketSnapshot: ...
