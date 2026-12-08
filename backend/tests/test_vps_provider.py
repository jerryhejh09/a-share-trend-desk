import httpx

from trend_desk.providers.vps_http import VpsHttpProvider, normalize_hub_symbol


def test_normalize_hub_symbol() -> None:
    assert normalize_hub_symbol("sh600519") == ("600519.SH", "SH")
    assert normalize_hub_symbol("sz300308") == ("300308.SZ", "SZ")
    assert normalize_hub_symbol("bj920000") == ("920000.BJ", "BJ")


def test_vps_http_provider_maps_real_hub_schema_and_filters_bse_st() -> None:
    dates = [f"2026-09-{d:02d}" for d in range(1, 31)] + [f"2026-10-{d:02d}" for d in range(1, 31)] + [f"2026-11-{d:02d}" for d in range(1, 16)]
    last_date = dates[-1]
    prev_date = dates[-2]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-API-Key") == "test-key"
        path = request.url.path
        params = dict(request.url.params)

        if path == "/api/indices/daily":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "symbol": "sh000985",
                            "name": "中证全指",
                            "date": d,
                            "open": 4900 + i,
                            "high": 4920 + i,
                            "low": 4880 + i,
                            "close": 4910 + i,
                            "volume": 1e11,
                            "amount": 1.8e12,
                        }
                        for i, d in enumerate(dates)
                    ]
                },
            )
        if path == "/api/sectors/daily":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "sector": "半导体",
                            "date": d,
                            "open": 1000 + i * 2,
                            "high": 1010 + i * 2,
                            "low": 995 + i * 2,
                            "close": 1005 + i * 2,
                            "volume": 5e8,
                            "amount": 5e10,
                        }
                        for i, d in enumerate(dates)
                    ]
                },
            )
        if path == "/api/sectors/snapshot":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "sector": "半导体",
                            "date": last_date,
                            "lead_stock": "北方华创",
                        }
                    ]
                },
            )
        if path == "/api/stocks/daily" and "date" in params:
            if params["date"] == prev_date:
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {"symbol": "sz002371", "name": "北方华创", "date": prev_date, "open": 400, "high": 405, "low": 398, "close": 400.0, "volume": 1e6, "amount": 4e8},
                            {"symbol": "bj920000", "name": "北交测试", "date": prev_date, "open": 10, "high": 10.5, "low": 9.9, "close": 10.0, "volume": 2e7, "amount": 2e8},
                            {"symbol": "sh600001", "name": "*ST测试", "date": prev_date, "open": 5, "high": 5.1, "low": 4.9, "close": 5.0, "volume": 3e7, "amount": 1.5e8},
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"symbol": "sz002371", "name": "北方华创", "date": last_date, "open": 402, "high": 440, "low": 401, "close": 440.0, "volume": 2e6, "amount": 8.8e8},
                        {"symbol": "bj920000", "name": "北交测试", "date": last_date, "open": 10.2, "high": 11.0, "low": 10.0, "close": 10.9, "volume": 2e7, "amount": 2.2e8},
                        {"symbol": "sh600001", "name": "*ST测试", "date": last_date, "open": 5.0, "high": 5.2, "low": 4.9, "close": 5.1, "volume": 3e7, "amount": 1.5e8},
                    ]
                },
            )
        if path == "/api/stocks/daily" and "symbols" in params:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "symbol": "sz002371",
                            "name": "北方华创",
                            "date": d,
                            "open": 350 + i,
                            "high": 355 + i,
                            "low": 348 + i,
                            "close": 352 + i,
                            "volume": 1.5e6,
                            "amount": 5.5e8,
                        }
                        for i, d in enumerate(dates)
                    ]
                },
            )
        raise AssertionError(f"Unexpected request: {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = VpsHttpProvider(
        base_url="http://mock-hub:8765",
        api_key="test-key",
        recent_sessions=5,
        client=client,
    )

    sessions = provider.list_trading_dates()
    assert len(sessions) == 5
    assert sessions[-1] == last_date

    snap = provider.get_session_snapshot(last_date)
    assert snap.benchmark.code == "000985.SH"
    assert snap.breadth.advancing == 3
    assert snap.breadth.limit_up == 1
    assert [s.symbol for s in snap.stocks] == ["002371.SZ"]
    assert snap.stocks[0].sector_name == "半导体"


def test_vps_provider_ttl_refresh_and_data_status_freshness() -> None:
    from datetime import datetime

    call_count = {"indices": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/indices/daily":
            call_count["indices"] += 1
            dates = (
                ["2026-12-03", "2026-12-04"]
                if call_count["indices"] == 1
                else ["2026-12-03", "2026-12-04", "2026-12-07"]
            )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "symbol": "sh000985",
                            "name": "中证全指",
                            "date": d,
                            "open": 4900,
                            "high": 4920,
                            "low": 4880,
                            "close": 4910,
                            "volume": 1e11,
                            "amount": 1.8e12,
                        }
                        for d in dates
                    ]
                },
            )
        if request.url.path == "/health":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "server_time": "2026-12-07 16:10:00",
                    "sync": {"running": False},
                    "tables": {
                        "indices_daily": {"latest_date": "2026-12-04"},
                        "sectors_daily": {"latest_date": "2026-12-04"},
                    },
                    "stocks_db": {"latest_date": "2026-12-04", "universe_count": 5583},
                },
            )
        raise AssertionError(f"Unexpected: {request.url}")

    provider = VpsHttpProvider(
        base_url="http://mock-hub:8765",
        api_key="test-key",
        index_cache_ttl_sec=0.0,  # expire immediately
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    assert provider.list_trading_dates()[-1] == "2026-12-04"
    assert provider.list_trading_dates()[-1] == "2026-12-07"

    # Weekday post-close (Monday 2026-12-07 16:10) while data is still 2026-12-04 -> stale
    status = provider.get_data_status(now_dt=datetime(2026, 12, 7, 16, 10, 0))
    assert status["reachable"] is True
    assert status["is_stale"] is True
    assert status["latest_date"] == "2026-12-04"
    assert "尚未更新" in status["message"]
