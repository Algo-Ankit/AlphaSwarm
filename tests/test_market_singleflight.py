"""Concurrent identical bar requests share one source fetch; history is bounded."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from app.domain.market_data import Bar
from app.services import market_data as md


def _bar() -> Bar:
    return Bar(
        symbol="AAPL",
        exchange="NASDAQ",
        timeframe="1d",
        timestamp=datetime(2026, 1, 2, tzinfo=timezone.utc),
        open=Decimal("1"),
        high=Decimal("1"),
        low=Decimal("1"),
        close=Decimal("1"),
        volume=1,
    )


def test_concurrent_requests_share_one_fetch(monkeypatch):
    calls = 0

    async def slow_fetch(*args, **kwargs):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return [_bar()]

    monkeypatch.setattr(md, "_fetch_source", slow_fetch)

    async def run():
        return await asyncio.gather(
            *(md.get_bars("AAPL", "NASDAQ", "1d", limit=400) for _ in range(3))
        )

    results = asyncio.run(run())
    assert calls == 1
    assert all(len(r) == 1 for r in results)
    assert md._inflight == {}


def test_daily_history_is_bounded():
    assert md._YF_PARAMS["1d"] == ("1d", "5y")
    assert md._YF_PARAMS["1w"][1] != "max"
