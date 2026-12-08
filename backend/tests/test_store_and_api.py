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


def test_spa_static_hosting_serves_index_without_shadowing_api(tmp_path) -> None:
    (tmp_path / "index.html").write_text("<html><body>Trend Desk SPA</body></html>", encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log('ok');", encoding="utf-8")

    app = create_app(
        provider=SyntheticAShareProvider(),
        store=SqliteJournalStore(":memory:"),
        static_dir=tmp_path,
    )
    client = TestClient(app)

    assert client.get("/").status_code == 200
    assert "Trend Desk SPA" in client.get("/").text
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/nonexistent").status_code == 404


def test_public_read_only_mode_allows_reads_and_protects_writes() -> None:
    app = create_app(
        provider=SyntheticAShareProvider(),
        store=SqliteJournalStore(":memory:"),
        admin_token="secret-admin-key",
    )
    client = TestClient(app)

    assert client.get("/api/auth/mode").json() == {"read_only_protected": True}
    assert client.get("/api/sessions").status_code == 200
    assert client.get("/api/briefings").status_code == 200

    # Write endpoints reject missing or wrong token
    sessions = client.get("/api/sessions").json()["sessions"]
    assert client.post(f"/api/sessions/{sessions[0]}/run").status_code == 401
    assert (
        client.post(
            "/api/notes",
            json={"trade_date": sessions[0], "symbol": None, "content": "spam"},
            headers={"X-Admin-Token": "wrong"},
        ).status_code
        == 401
    )

    # Valid admin token succeeds
    ok_run = client.post(
        f"/api/sessions/{sessions[0]}/run",
        headers={"X-Admin-Token": "secret-admin-key"},
    )
    assert ok_run.status_code == 200
    assert client.get(f"/api/briefings/{sessions[0]}").status_code == 200
