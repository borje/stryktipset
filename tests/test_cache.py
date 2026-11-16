import httpx
import pytest

from stryktipset import svenskaspel as ss


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    ss.clear_cache()
    c = Clock()
    monkeypatch.setattr(ss.time, "monotonic", c)
    yield c
    ss.clear_cache()


def counting(monkeypatch, name, values):
    calls = []

    def fake(*args):
        calls.append(args)
        v = values[min(len(calls), len(values)) - 1]
        if isinstance(v, Exception):
            raise v
        return v

    monkeypatch.setattr(ss, name, fake)
    return calls


def test_draw_cached_until_ttl(monkeypatch, clock):
    calls = counting(monkeypatch, "_fetch_current_draw", [{"drawNumber": 1}, {"drawNumber": 2}])
    assert ss.fetch_current_draw()["drawNumber"] == 1
    clock.t += ss.DRAW_TTL - 1
    assert ss.fetch_current_draw()["drawNumber"] == 1
    assert len(calls) == 1
    clock.t += 2
    assert ss.fetch_current_draw()["drawNumber"] == 2
    assert len(calls) == 2


def test_live_result_short_ttl_final_long(monkeypatch, clock):
    calls = counting(monkeypatch, "_fetch_result", [{"final": False}, {"final": True}, {"final": False}])
    assert ss.fetch_result(5)["final"] is False
    clock.t += ss.LIVE_TTL + 1
    assert ss.fetch_result(5)["final"] is True
    clock.t += ss.LIVE_TTL * 10
    assert ss.fetch_result(5)["final"] is True
    assert len(calls) == 2


def test_results_cached_per_draw(monkeypatch, clock):
    calls = counting(monkeypatch, "_fetch_result", [{"final": True}])
    ss.fetch_result(1)
    ss.fetch_result(2)
    ss.fetch_result(1)
    assert calls == [(1,), (2,)]


def test_stale_value_on_http_error(monkeypatch, clock):
    counting(monkeypatch, "_fetch_current_draw", [{"drawNumber": 1}, httpx.ConnectError("nere")])
    ss.fetch_current_draw()
    clock.t += ss.DRAW_TTL + 1
    assert ss.fetch_current_draw()["drawNumber"] == 1


def test_errors_not_cached(monkeypatch, clock):
    calls = counting(monkeypatch, "_fetch_current_draw", [LookupError("stängt"), {"drawNumber": 3}])
    with pytest.raises(LookupError):
        ss.fetch_current_draw()
    assert ss.fetch_current_draw()["drawNumber"] == 3
    assert len(calls) == 2


def test_size_limit(monkeypatch, clock):
    monkeypatch.setattr(ss, "MAX_ENTRIES", 3)
    counting(monkeypatch, "_fetch_result", [{"final": True}])
    for nr in range(10):
        clock.t += 1
        ss.fetch_result(nr)
    assert len(ss._cache) == 3
    assert set(ss._cache) == {("result", 7), ("result", 8), ("result", 9)}
