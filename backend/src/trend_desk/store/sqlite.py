from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from trend_desk.domain import DailyBriefing, TraderNote, WatchlistEntry


class SqliteJournalStore:
    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS briefings (
                trade_date TEXT PRIMARY KEY,
                regime TEXT NOT NULL,
                score REAL NOT NULL,
                active_count INTEGER NOT NULL,
                archived_count INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS trader_notes (
                trade_date TEXT NOT NULL,
                symbol_key TEXT NOT NULL,
                symbol TEXT,
                content TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (trade_date, symbol_key)
            );
            """
        )
        self._conn.commit()

    def save_briefing(self, briefing: DailyBriefing) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            INSERT INTO briefings (
                trade_date, regime, score, active_count, archived_count, payload_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(trade_date) DO UPDATE SET
                regime = excluded.regime,
                score = excluded.score,
                active_count = excluded.active_count,
                archived_count = excluded.archived_count,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (
                briefing.trade_date,
                briefing.market_regime.regime.value,
                briefing.market_regime.score,
                len(briefing.active_watchlist),
                len(briefing.archived_entries),
                briefing.model_dump_json(),
                now,
            ),
        )
        self._conn.commit()

    def get_briefing(self, trade_date: str) -> DailyBriefing | None:
        row = self._conn.execute(
            "SELECT payload_json FROM briefings WHERE trade_date = ?",
            (trade_date,),
        ).fetchone()
        if row is None:
            return None
        return DailyBriefing.model_validate_json(row["payload_json"])

    def list_briefings(self) -> list[dict]:
        rows = self._conn.execute(
            """
            SELECT trade_date, regime, score, active_count, archived_count, updated_at
            FROM briefings
            ORDER BY trade_date DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def get_previous_active_watchlist(self, before_trade_date: str) -> list[WatchlistEntry]:
        row = self._conn.execute(
            """
            SELECT payload_json FROM briefings
            WHERE trade_date < ?
            ORDER BY trade_date DESC
            LIMIT 1
            """,
            (before_trade_date,),
        ).fetchone()
        if row is None:
            return []
        prev = DailyBriefing.model_validate_json(row["payload_json"])
        return list(prev.active_watchlist)

    def upsert_note(self, trade_date: str, symbol: str | None, content: str) -> TraderNote:
        now = datetime.now(timezone.utc).isoformat()
        symbol_key = symbol or "__MARKET__"
        self._conn.execute(
            """
            INSERT INTO trader_notes (trade_date, symbol_key, symbol, content, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(trade_date, symbol_key) DO UPDATE SET
                content = excluded.content,
                updated_at = excluded.updated_at
            """,
            (trade_date, symbol_key, symbol, content, now),
        )
        self._conn.commit()
        return TraderNote(
            trade_date=trade_date,
            symbol=symbol,
            content=content,
            updated_at=now,
        )

    def list_notes(self, trade_date: str) -> list[TraderNote]:
        rows = self._conn.execute(
            """
            SELECT trade_date, symbol, content, updated_at
            FROM trader_notes
            WHERE trade_date = ?
            ORDER BY updated_at DESC
            """,
            (trade_date,),
        ).fetchall()
        return [
            TraderNote(
                trade_date=r["trade_date"],
                symbol=r["symbol"],
                content=r["content"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]
