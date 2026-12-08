from fastapi.testclient import TestClient

from trend_desk.api import create_app
from trend_desk.providers.synthetic import SyntheticAShareProvider
from trend_desk.store.sqlite import SqliteJournalStore


def test_end_to_end_multi_session_api_and_notes() -> None:
    provider = SyntheticAShareProvider()
    store = SqliteJournalStore(":memory:")
    app = create_app(provider=provider, store=store)
    client = TestClient(app)

    # 1. List available trading sessions
    res = client.get("/api/sessions")
    assert res.status_code == 200
    sessions = res.json()["sessions"]
    assert len(sessions) >= 6

    # 2. Run post-market analysis sequentially across sessions
    for trade_date in sessions:
        run_res = client.post(f"/api/sessions/{trade_date}/run")
        assert run_res.status_code == 200
        body = run_res.json()
        assert body["trade_date"] == trade_date
        assert "market_regime" in body
        assert "leading_sectors" in body

    # 3. Verify historical briefings list & latest briefing retrieval
    list_res = client.get("/api/briefings")
    assert list_res.status_code == 200
    items = list_res.json()["briefings"]
    assert len(items) == len(sessions)

    latest_date = sessions[-1]
    detail_res = client.get(f"/api/briefings/{latest_date}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["trade_date"] == latest_date

    # Verify cross-session lifecycle actually happened (some transitions occurred across sessions)
    any_transitions = False
    for d in sessions:
        b = client.get(f"/api/briefings/{d}").json()
        if b["transitions"]:
            any_transitions = True
            break
    assert any_transitions is True

    # 4. Save and retrieve trader note
    note_res = client.post(
        "/api/notes",
        json={
            "trade_date": latest_date,
            "symbol": None,
            "content": "盘后纪律：只聚焦算力与半导体主线，弱势杂毛一律放弃。",
        },
    )
    assert note_res.status_code == 200
    notes_res = client.get(f"/api/notes/{latest_date}")
    assert notes_res.status_code == 200
    assert any("盘后纪律" in n["content"] for n in notes_res.json()["notes"])

    # 5. Fetch stock K-line bars for chart rendering
    first_briefing = client.get(f"/api/briefings/{sessions[0]}").json()
    sample_symbol = (
        first_briefing["active_watchlist"][0]["symbol"]
        if first_briefing["active_watchlist"]
        else "300308.SZ"
    )
    bars_res = client.get(f"/api/stocks/{sample_symbol}/bars", params={"trade_date": latest_date})
    assert bars_res.status_code == 200
    bars_payload = bars_res.json()
    assert bars_payload["symbol"] == sample_symbol
    assert len(bars_payload["bars"]) >= 60
