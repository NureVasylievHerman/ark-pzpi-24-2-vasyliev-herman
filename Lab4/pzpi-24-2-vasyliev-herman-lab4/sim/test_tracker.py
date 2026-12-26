import json
import pytest
from demo_https import Simulator


@pytest.fixture
def sim():
    s = Simulator()
    try:
        assert s.send("plan 7 0 20000 2") == "ok"
        yield s.send
    finally:
        s.close()


def pulse(sim, start, width=35):
    for time, level in [(start, 1), (start+width, 1), (start+width+1, 0), (start+width+31, 0)]:
        assert sim(f"tick {time} {level} 0 0") == "ok"


def pop(sim, route="/passages"):
    path, raw = sim("peek").split(" ", 1)
    assert path == route
    event = json.loads(raw)
    assert sim(f"ack {event['event_id']} 201") == "ok"
    return event


def test_noise_and_stability(sim):
    pulse(sim, 100, 28)
    assert sim("peek") == "empty"
    pulse(sim, 500, 30)
    assert pop(sim)["observed_at"].endswith("00.530Z")


def test_blocked_and_unstable_release(sim):
    for t, bit in [(1, 1), (31, 1), (1000, 1), (1050, 0), (1060, 1), (1100, 1)]:
        sim(f"tick {t} {bit} 0 0")
    assert sim("status") == "passages=1 queued=1 lost=0"


def test_minimum_separation(sim):
    for t in (100, 200, 350):
        pulse(sim, t)
    assert sim("status") == "passages=2 queued=2 lost=0"


def test_no_stop_before_first_part(sim):
    sim("tick 19900 0 1 1")
    sim("tick 20000 0 1 1")
    assert sim("peek") == "empty"


def test_no_zero_length_stop(sim):
    pulse(sim, 100)
    pulse(sim, 2100)
    pop(sim)
    pop(sim)
    assert sim("peek") == "empty"


def test_gap_and_context(sim):
    sim("set reason 8")
    pulse(sim, 100)
    sim("tick 2200 0 1 1")
    sim("tick 2230 0 1 1")
    pulse(sim, 5100)
    pop(sim)
    event = pop(sim, "/stops")
    assert event["reason_id"] == 8 and event["vibration"] and event["shift_id"] == 7
    assert event["starts_at"].endswith("02.135Z") and event["ends_at"].endswith("05.135Z")
    assert "action" not in event
    pop(sim)


def test_close_at_shift_end_and_ignore_chatter(sim):
    pulse(sim, 100)
    sim("tick 3000 0 1 1")
    sim("tick 3010 0 0 0")
    sim("tick 20100 0 0 0")
    sim("tick 25000 0 0 0")
    pop(sim)
    event = pop(sim, "/stops")
    assert event["ends_at"].endswith("20.000Z")
    assert event["reason_id"] is None and not event["vibration"]
    assert sim("peek") == "empty"


def test_shift_boundary_resets_gap(sim):
    pulse(sim, 100)
    sim("plan 8 20000 30000 1")
    pulse(sim, 26000)
    pop(sim)
    assert pop(sim, "/stops")["shift_id"] == 7
    pop(sim)
    assert sim("peek") == "empty"


def test_server_threshold_applies_to_next_cycle(sim):
    pulse(sim, 100)
    sim("plan 7 0 20000 1")
    pulse(sim, 1500)
    pulse(sim, 3600)
    pop(sim)
    pop(sim)
    assert pop(sim, "/stops")["starts_at"].endswith("02.535Z")


def test_offline_fifo_and_ack(sim):
    pulse(sim, 10)
    pulse(sim, 3100)
    for route in ["/passages", "/stops", "/passages"]:
        original = sim("peek")
        assert original.startswith(route)
        key = json.loads(original.split(" ", 1)[1])["event_id"]
        for ack in ["wrong 201", key+" 503", key+" 409", key+" -1"]:
            assert sim("ack "+ack) == "retry"
            assert sim("peek") == original
        assert sim(f"ack {key} 200") == "ok"
    assert sim("peek") == "empty"


def test_queue_limit(sim):
    for i in range(65):
        pulse(sim, 100 + i * 260)
    assert sim("status") == "passages=65 queued=64 lost=1"
    assert pop(sim)["observed_at"].endswith("00.135Z")


def test_settings(sim):
    for value in ["api http://localhost", "api https://", "stable 0", "interval -1",
                  "device 0", "threshold 86401", "retry 0", "heartbeat xxx", "wrong 1"]:
        assert sim("set "+value) == "error"
    for value in ["api https://example.test:8443", "device 12", "stable 50", "retry 5",
                  "interval 120", "ssid Example", "heartbeat 10"]:
        assert sim("set "+value) == "ok"
    pulse(sim, 100, 35)
    assert sim("peek") == "empty"
    pulse(sim, 500, 55)
    assert pop(sim)["device_id"] == 12


def test_clock_rollback(sim):
    pulse(sim, 1000)
    pulse(sim, 1)
    assert sim("status") == "passages=1 queued=1 lost=0"
