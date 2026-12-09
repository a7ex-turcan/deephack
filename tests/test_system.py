import asyncio
import io
import json
import struct
import zlib

import pytest

from deephack import device
from deephack.modes import system

SNAPSHOT = {
    "CPU Temperature": {"Unit": "C", "Value": 75.5}, "CPU Usage": {"Unit": "%", "Value": 34.57},
    "CPU Power": {"Unit": "W", "Value": 143.9}, "Gpu temperature": {"Unit": "C", "Value": 0},
    "Gpu usage": {"Unit": "%", "Value": 0.0}, "Memory Load": {"Unit": "%", "Value": 51.8},
    "Memory Used": {"Unit": "MB", "Value": 33533.0}, "Memory Available": {"Unit": "MB", "Value": 31123.0},
    "Fan list": {"AIO Pump": 3341.0, "CPU": 1700.0, "CHA_FAN1": 0.0}, "WiFi Status": {"Unit": "", "Value": "on"},
}


def _answer(kind, seq, payload):
    body = json.dumps(payload).encode()
    return b"DCS2" + bytes((2, kind, 0, 0)) + struct.pack("<III", len(body), seq, zlib.crc32(body)) + body


@pytest.fixture(autouse=True)
def nothing_kept_about_the_service(monkeypatch):
    """What BridgeClient keeps for every client (the later pipes it found, the service's GPUs) starts empty."""
    monkeypatch.setattr(system.BridgeClient, "_looked", float("-inf"))
    monkeypatch.setattr(system.BridgeClient, "_later", ())
    monkeypatch.setattr(system.BridgeClient, "_gpus", None)


class FakePipe:
    """The sensor service: answers each request, with an event pushed in front of the snapshot. It knows
    its GPUs (GET_SYSTEM_INFO) when it is given them, and refuses the request otherwise."""

    def __init__(self, snapshot_body=SNAPSHOT, gpus=None):
        self.out = io.BytesIO()
        self.snapshot_body = snapshot_body
        self.gpus = gpus
        self.ops = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def write(self, data):
        kind, seq, request = system.read_frame(io.BytesIO(data))
        assert kind == 1
        self.ops.append(request["op"])
        pos = self.out.tell()
        self.out.seek(0, io.SEEK_END)
        if request["op"] == "GET_SENSOR_SNAPSHOT":
            self.out.write(_answer(3, 0, {"event": "SENSOR_SNAPSHOT", "body": {}}))
            self.out.write(_answer(2, seq, {"ok": True, "op": request["op"], "body": self.snapshot_body}))
        elif request["op"] == "GET_SYSTEM_INFO" and self.gpus is None:
            self.out.write(_answer(2, seq, {"ok": False, "op": request["op"], "error": {"code": "UNKNOWN_OPERATION"}}))
        elif request["op"] == "GET_SYSTEM_INFO":
            self.out.write(_answer(2, seq, {"ok": True, "op": request["op"],
                                            "body": {"cpuName": "a CPU", "deviceName": "a PC", "gpuInfo": self.gpus}}))
        else:
            self.out.write(_answer(2, seq, {"ok": True, "op": request["op"], "body": {"server": "SensorBridge"}}))
        self.out.seek(pos)

    def close(self):
        pass

    def read(self, n):
        return self.out.read(min(n, 7))            # in dribs and drabs, like a pipe may


def test_frames_round_trip_and_are_checked():
    kind, seq, payload = system.read_frame(io.BytesIO(system._frame(5, "HELLO")))
    assert (kind, seq, payload) == (1, 5, {"op": "HELLO", "body": {}})
    broken = bytearray(system._frame(5, "HELLO"))
    broken[-2] ^= 1
    with pytest.raises(ValueError):
        system.read_frame(io.BytesIO(bytes(broken)))
    with pytest.raises(OSError):
        system.read_frame(io.BytesIO(system._frame(5, "HELLO")[:30]))


def test_read_bridge(monkeypatch):
    pipe = FakePipe()
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    assert system.read_bridge() == SNAPSHOT and pipe.ops == ["HELLO", "GET_SENSOR_SNAPSHOT"]


def test_read_bridge_unwraps_enveloped_snapshot(monkeypatch):
    """DeepCool's app 1.2.16 answers with the readings under body.snapshot.data, where 1.2.15 had them
    as the body itself: every reading was nought (#61)."""
    body = {
        "event": "SENSOR_SNAPSHOT",
        "sessionId": "test-session",
        "snapshot": {
            "collectedAtMs": 1_800_000_000_000,
            "sequence": 1,
            "data": SNAPSHOT,
        },
    }
    pipe = FakePipe(body)
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    assert system.read_bridge() == SNAPSHOT
    assert pipe.ops == ["HELLO", "GET_SENSOR_SNAPSHOT"]


def test_read_bridge_rejects_malformed_enveloped_snapshot(monkeypatch):
    body = {"event": "SENSOR_SNAPSHOT", "snapshot": {"data": []}}
    pipe = FakePipe(body)
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    assert system.read_bridge() is None


def test_read_bridge_without_the_service():
    assert system.read_bridge("\\\\.\\pipe\\deephack-test-no-such-pipe") is None


def _pipes_there(monkeypatch, *there, busy=()):
    """A PC whose only sensor pipes are these names. The opened ones, and how often its pipes were listed."""
    opened, listed = [], []

    def fake_open(path, *args, **kwargs):
        name = path[len(system.PIPE_DIR):]
        opened.append(name)
        if name in busy:
            raise PermissionError(13, "All pipe instances are busy")
        if name not in there:
            raise FileNotFoundError(2, "No such file or directory")
        return FakePipe()

    def fake_listdir(path):
        assert path == system.PIPE_DIR
        listed.append(path)
        return ["InitShutdown", "lsass", "jzfs_display_service_v2", *there, *busy]

    monkeypatch.setattr(system, "open", fake_open, raising=False)
    monkeypatch.setattr(system.os, "listdir", fake_listdir)
    return opened, listed


def test_the_sensor_service_is_found_under_the_name_of_its_version(monkeypatch):
    """DeepCool's app 1.2.17 named the pipe jzfs_sensor_bridge_v3; deephack asked for ..._v2 alone and showed
    "no sensor service" on a PC whose service ran (#85)."""
    opened, listed = _pipes_there(monkeypatch, "jzfs_sensor_bridge_v3")
    assert system.read_bridge() == SNAPSHOT and opened == ["jzfs_sensor_bridge_v3"] and not listed

    opened, listed = _pipes_there(monkeypatch, "jzfs_sensor_bridge_v2")           # 1.2.16 and before
    client = system.BridgeClient()
    assert client.snapshot() == SNAPSHOT and client.pipe.endswith("_v2") and not listed
    assert opened == ["jzfs_sensor_bridge_v3", "jzfs_sensor_bridge_v2"]
    assert client.snapshot() == SNAPSHOT and len(opened) == 2                       # kept open

    # a name of a later version is tried, with the requests known; an older or another one is not
    opened, listed = _pipes_there(monkeypatch, "jzfs_sensor_bridge_v1", "jzfs_sensor_bridge_v12", "jzfs_sensor_bridge_v4",
                                  "jzfs_sensor_bridge_v5_test")
    assert system.read_bridge() == SNAPSHOT
    assert opened == ["jzfs_sensor_bridge_v3", "jzfs_sensor_bridge_v2", "jzfs_sensor_bridge_v12"] and len(listed) == 1


def test_a_pc_without_the_sensor_service_is_not_searched_every_second(monkeypatch):
    opened, listed = _pipes_there(monkeypatch)
    clock = [1000.0]
    monkeypatch.setattr(system.time, "monotonic", lambda: clock[0])
    client = system.BridgeClient()
    for _ in range(20):
        assert client.snapshot() is None and system.read_bridge() is None
        clock[0] += 1.0
    assert len(listed) == 1 and set(opened) == {"jzfs_sensor_bridge_v3", "jzfs_sensor_bridge_v2"}
    clock[0] += system.PIPE_LOOK_SECONDS
    assert client.snapshot() is None and len(listed) == 2

    opened, listed = _pipes_there(monkeypatch)                                      # a pipe that was named is the only one asked
    assert system.read_bridge(system.PIPE_DIR + "another") is None and opened == ["another"] and not listed

    # a service that is there and has no place free is not taken for one that is missing
    opened, listed = _pipes_there(monkeypatch, "jzfs_sensor_bridge_v2", busy=("jzfs_sensor_bridge_v3",))
    assert system.read_bridge() is None and opened == ["jzfs_sensor_bridge_v3"] and not listed


GPUS = [{"index": 0, "name": "an integrated one", "type": "Integrated", "memorySize": 512, "bus": "PCIe"},
        {"index": 1, "name": "a card", "type": "Discrete", "memorySize": 16376, "bus": "PCIe"}]


def _per_gpu(temperature, usage=None, power=None):
    """A snapshot as DeepCool's app 1.2.17 gives it: the GPU's readings for every GPU, by the GPU's index."""
    each = lambda values, unit: {i: {"Unit": unit, "Value": v} for i, v in (values or {}).items()}
    data = {**SNAPSHOT, "Gpu temperature": each(temperature, "C"), "Gpu usage": each(usage, "%"),
            "Gpu power": each(power, "W"), "Core GPU Clock": {"Unit": "-", "Value": 0}}
    return {"event": "SENSOR_SNAPSHOT", "sessionId": "a-session",
            "snapshot": {"collectedAtMs": 1_800_000_000_000, "sequence": 7, "data": data}}


def test_readings_for_every_gpu_become_the_one_cards(monkeypatch):
    """From 1.2.17 the service has each GPU reading as {"0": {...}, "1": {...}} and its app picks the GPU.
    deephack shows the discrete card's (#85)."""
    pipe = FakePipe(_per_gpu({"0": 45.0, "1": 62.5}, {"0": 3.0, "1": 97.0}, {"1": 280.0}), GPUS)
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    client = system.BridgeClient()
    body = client.snapshot()
    assert body["Gpu temperature"] == {"Unit": "C", "Value": 62.5} and body["Gpu usage"]["Value"] == 97.0
    assert body["Gpu power"]["Value"] == 280.0 and body["CPU Temperature"] == SNAPSHOT["CPU Temperature"]
    assert body["Core GPU Clock"] == {"Unit": "-", "Value": 0} and body["Fan list"] == SNAPSHOT["Fan list"]
    reading = system.parse_snapshot(body, 100.0)
    assert (reading.gpu_temp, reading.gpu_load, reading.gpu_power, reading.cpu_temp) == (62.5, 97.0, 280.0, 75.5)
    assert pipe.ops == ["HELLO", "GET_SENSOR_SNAPSHOT", "GET_SYSTEM_INFO"]
    assert client.snapshot()["Gpu temperature"]["Value"] == 62.5                    # the list of GPUs is asked for once,
    assert system.read_bridge()["Gpu temperature"]["Value"] == 62.5                 # by a client made later as well
    assert pipe.ops.count("GET_SYSTEM_INFO") == 1
    assert system.BridgeClient._gpus[2] == [{k: g[k] for k in ("index", "type", "memorySize")} for g in GPUS]   # no names kept
    monkeypatch.setattr(system.time, "monotonic", lambda now=system.time.monotonic(): now + system.GPUS_SECONDS + 1)
    assert system.read_bridge()["Gpu temperature"]["Value"] == 62.5 and pipe.ops.count("GET_SYSTEM_INFO") == 2

    # a reading the chosen GPU has none of is no reading, not another GPU's
    monkeypatch.setattr(system.BridgeClient, "_gpus", None)
    pipe = FakePipe(_per_gpu({"0": 45.0, "1": 62.5}, {"0": 3.0}), GPUS)
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    reading = system.parse_snapshot(system.read_bridge(), 100.0)
    assert (reading.gpu_temp, reading.gpu_load, reading.gpu_power) == (62.5, None, None)


def test_one_gpu_is_not_asked_about_and_a_service_that_tells_nothing_gets_the_first_warm_one(monkeypatch):
    pipe = FakePipe(_per_gpu({"0": 51.0}, {"0": 12.0}), GPUS)
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    assert system.read_bridge()["Gpu temperature"]["Value"] == 51.0 and pipe.ops == ["HELLO", "GET_SENSOR_SNAPSHOT"]

    pipe = FakePipe(_per_gpu({}), GPUS)                                             # a PC with no GPU the service knows
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    body = system.read_bridge()
    assert body["Gpu temperature"] == {} and system.parse_snapshot(body, 0).gpu_temp is None
    assert system.parse_snapshot(body, 0).cpu_temp == 75.5 and pipe.ops == ["HELLO", "GET_SENSOR_SNAPSHOT"]

    pipe = FakePipe(_per_gpu({"0": 0, "2": 48.0, "10": 70.0}))                      # GET_SYSTEM_INFO refused
    monkeypatch.setattr(system, "open", lambda *args, **kwargs: pipe, raising=False)
    client = system.BridgeClient()
    assert client.snapshot()["Gpu temperature"]["Value"] == 48.0
    assert client.snapshot()["Gpu temperature"]["Value"] == 48.0 and pipe.ops.count("GET_SYSTEM_INFO") == 1
    assert pipe.ops == ["HELLO", "GET_SENSOR_SNAPSHOT", "GET_SYSTEM_INFO", "GET_SENSOR_SNAPSHOT"]   # and the pipe stayed open

    assert system.pick_gpu(["0", "1"], {}, []) == "0" and system.pick_gpu([], {}, GPUS) is None
    assert system.pick_gpu(["0", "1"], {}, [{"index": 0, "memorySize": 8192}, {"index": 1, "memorySize": 24576}]) == "1"
    assert system.pick_gpu(["0", "1", "2"], {}, [{"index": 1, "type": "discrete", "memorySize": 8192},
                                                  {"index": 2, "type": "Discrete", "memorySize": 8192},
                                                  {"index": 0, "type": "Integrated", "memorySize": 65536}]) == "1"
    assert system.pick_gpu(["3", "4"], {"4": {"Value": 50}}, GPUS) == "4"           # a list that is of other GPUs
    assert system.per_gpu({"Unit": "C", "Value": 60}) is None and system.per_gpu({"0": 60}) is None


def test_parse_snapshot():
    r = system.parse_snapshot(SNAPSHOT, 100.0)
    assert (r.cpu_temp, r.cpu_load, r.cpu_power) == (75.5, 34.57, 143.9)
    assert r.gpu_temp is None and r.gpu_load == 0.0                       # 0 °C: no such sensor
    assert r.mem_load == 51.8 and r.mem_total == 33533.0 + 31123.0
    assert r.fans == (("AIO Pump", 3341.0), ("CPU", 1700.0)) and r.sensors
    assert not system.parse_snapshot({"CPU Usage": {"Value": True}, "Fan list": []}, 0).sensors


def test_windows_counters():
    counters = system.WindowsCounters()
    counters.cpu_load()
    load = counters.cpu_load()
    assert load is None or 0 <= load <= 100
    mem_load, used, total = counters.memory()
    assert 0 < mem_load <= 100 and 0 < used < total


def test_history_keeps_three_hours_and_survives_a_restart(tmp_path, monkeypatch):
    path, now, keep = tmp_path / "history.json", 1_800_000_000.0, system.KEEP_SECONDS
    monkeypatch.setattr(system.time, "time", lambda: now)
    h = system.History(path)
    for t in (-keep - 100, -keep - 50, -keep + 50):
        h.add(system.Reading(now + t, cpu_load=1.0))
    h.add(system.Reading(now, cpu_temp=60.0, fans=(("AIO Pump", 3000.0),)))
    assert [r.t - now for r in h.readings] == [-keep + 50, 0]          # older than three hours: dropped
    h.save()
    assert list(system.History(path).readings) == list(h.readings)    # fans come back as tuples too
    monkeypatch.setattr(system.time, "time", lambda: now + 100)
    assert [r.t - now for r in system.History(path).readings] == [0]  # loading drops what has aged out since
    path.write_text("not json")
    assert not system.History(path).readings


class SyncJob:
    def __init__(self, fn, *args):
        self.result = fn(*args)
        self.done = type("Done", (), {"is_set": lambda self: True})()


def test_tick_samples_every_ten_seconds(monkeypatch):
    calls = []
    monkeypatch.setattr(system, "_Job", SyncJob)
    monkeypatch.setattr(system, "take_reading", lambda windows: calls.append(1) or system.Reading(len(calls), cpu_load=10.0))
    h = system.History(None)
    for t in (0.0, 0.5, 5.0, 10.0, 10.5, 20.0):
        h.tick(1000 + t)
    h.tick(1030)
    assert len(calls) == 4 and len(h.readings) == 3                     # the 4th is collected on the next tick


def test_working_hard():
    now = 10_000.0
    busy = [system.Reading(now - i * 10, cpu_load=20.0, gpu_load=90.0) for i in range(12)]
    calm = [system.Reading(now - i * 10, cpu_load=40.0, gpu_load=10.0) for i in range(12)]
    assert system.working_hard(busy, now) and not system.working_hard(calm, now)
    assert not system.working_hard(busy[:3], now)                     # too few readings to tell


def test_gaps_break_the_lines():
    readings = [system.Reading(t, cpu_temp=v) for t, v in ((0, 50), (10, 51), (20, None), (30, 52), (200, 53), (210, 54))]
    assert system._segments(readings, "cpu_temp") == [[(0, 50), (10, 51)], [(30, 52)], [(200, 53), (210, 54)]]


def test_render():
    now = 50_000.0
    full = [system.Reading(now - 3600 + i * 10, cpu_temp=50 + i % 30, cpu_load=float(i % 100), cpu_power=90.0,
                           gpu_temp=40.0, gpu_load=5.0, gpu_power=30.0, mem_load=52.0, mem_used=33000.0, mem_total=64000.0,
                           fans=(("CPU", 1600.0), ("AIO Pump", 3300.0))) for i in range(360)]
    bare = [system.Reading(now - 10 * i, cpu_load=12.0, mem_load=50.0, mem_used=1.0, mem_total=2.0) for i in range(30)]
    for readings, span in ((full, 3600), (bare, 1800), ([], 10800)):
        img = system.render_system(readings, now, span)
        assert img.size == (device.WIDTH, device.HEIGHT) and img.mode == "RGB"
    assert system.status_line(full[-1]) == "CPU 79° 59% · GPU 40° 5% · RAM 52%"
    assert system.status_line(bare[-1]) == "CPU 12% · RAM 50%"


def test_mode_draws_at_its_interval(monkeypatch):
    monkeypatch.setattr(system, "_Job", SyncJob)
    monkeypatch.setattr(system, "take_reading", lambda windows: system.Reading(system.time.time(), cpu_temp=60.0, cpu_load=30.0))
    clock = [100.0]
    monkeypatch.setattr(system.time, "monotonic", lambda: clock[0])
    m = system.SystemMonitor({"refresh": "5"}, history=system.History(None))
    for i in range(system.MIN_POINTS):                # saved history, enough for the normal interval
        m.history.add(system.Reading(system.time.time() - 600 + i, cpu_load=30.0))

    async def run():
        first = await m.frame()                   # saved readings only: waits for a current one
        second = await m.frame()
        clock[0] += 60
        third = await m.frame()
        clock[0] += 5 * 60
        return first, second, third, await m.frame()

    first, second, third, fourth = asyncio.run(run())
    assert first is None and second is not None and third is None and fourth is not None
    assert m.status == "CPU 60° 30%" and not m.active


def test_first_start_redraws_early(monkeypatch):
    monkeypatch.setattr(system, "_Job", SyncJob)
    monkeypatch.setattr(system, "take_reading", lambda windows: system.Reading(system.time.time(), cpu_load=30.0))
    clock = [100.0]
    monkeypatch.setattr(system.time, "monotonic", lambda: clock[0])
    m = system.SystemMonitor({"refresh": "30"}, history=system.History(None))

    async def run():
        await m.frame()
        assert await m.frame() is not None                # a nearly empty graph...
        clock[0] += system.EARLY_REDRAW + 1
        return await m.frame()

    assert asyncio.run(run()) is not None                 # ...is redrawn after two minutes, not thirty


# ------------------------------------------------------------------ live: the direct drawing firmware
class FakeFeed:
    """The once-a-second readings, handed out by the test."""

    def __init__(self):
        self.kept = []

    def latest(self):
        return self.kept[-1] if self.kept else None

    def recent(self):
        return list(self.kept)

    def push(self, **values):
        t = 70_000.0 + len(self.kept)
        self.kept.append((t, system.Reading(t, **values)))


def _live_mode(monkeypatch, values):
    monkeypatch.setattr(system, "_Job", SyncJob)
    monkeypatch.setattr(system, "take_reading", lambda windows: system.Reading(system.time.time(), cpu_load=30.0))
    drawn = []
    real = system.render_system
    monkeypatch.setattr(system, "render_system", lambda *a: drawn.append(a) or real(*a))
    m = system.SystemMonitor(values, history=system.History(None), feed=FakeFeed())
    return m, drawn


def test_drawn_pictures_follow_every_reading(monkeypatch):
    m, drawn = _live_mode(monkeypatch, {"window": "5"})
    m.direct = True
    assert asyncio.run(m.frame()) is None                             # no reading yet
    m.feed.push(cpu_temp=61.0, cpu_load=20.0)
    first = asyncio.run(m.frame())
    assert first.size == (device.WIDTH, device.HEIGHT) and m.status == "CPU 61° 20%"
    assert asyncio.run(m.frame()) is None                             # the same reading: nothing new to show
    m.feed.push(cpu_temp=64.0, cpu_load=80.0)
    second = asyncio.run(m.frame())
    assert second is not None and second.tobytes() != first.tobytes() and m.status == "CPU 64° 80%"
    readings, now, span, live = drawn[-1]
    assert [r.cpu_temp for r in readings] == [61.0, 64.0] and (now, span, live) == (70_001.0, 300, True)


def test_a_long_graph_is_the_trend_with_the_line_drawn_up_to_this_second(monkeypatch):
    m, drawn = _live_mode(monkeypatch, {"window": "60"})
    m.direct = True
    for i in range(3):
        m.history.add(system.Reading(70_000.0 - 30 + 10 * i, cpu_temp=50.0 + i))
    m.history.add(system.Reading(70_000.0 - 2 * 3600, cpu_temp=10.0))  # older than the graph
    m.feed.push(cpu_temp=61.0)
    assert asyncio.run(m.frame()) is not None
    readings, now, span, live = drawn[-1]
    assert [r.cpu_temp for r in readings][-4:] == [50.0, 51.0, 52.0, 61.0] and 10.0 not in [r.cpu_temp for r in readings]
    assert (span, live) == (3600, True)


def test_stored_pictures_keep_their_interval_and_show_half_an_hour_at_least(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(system.time, "monotonic", lambda: clock[0])
    m, drawn = _live_mode(monkeypatch, {"window": "1", "refresh": "5"})
    m.feed.push(cpu_temp=61.0)                                        # not looked at: pictures are stored here

    async def run():
        await m.frame()
        first = await m.frame()
        clock[0] += 60
        return first, await m.frame()

    first, second = asyncio.run(run())
    assert first is not None and second is None
    assert drawn[-1][2] == 30 * 60 and len(drawn[-1]) == 3            # not live: no seconds on the clock


def test_the_live_page_shows_seconds():
    now = 50_000.0
    readings = [system.Reading(now - 60 + i, cpu_temp=50.0, cpu_load=10.0) for i in range(60)]
    assert system.render_system(readings, now, 60, True).tobytes() != system.render_system(readings, now, 60).tobytes()


def test_feed_keeps_the_newest_readings_and_stops_when_unused(monkeypatch):
    import time
    monkeypatch.setattr(system, "FEED_IDLE", 1.0)       # (long enough for a busy PC to start the thread in)
    count = iter(range(1000))
    feed = system.Feed(None, read=lambda: (next(count),), keep=2)
    nap = time.sleep
    monkeypatch.setattr(system.time, "sleep", lambda seconds: nap(0.01))   # a reading every moment, not every second
    assert feed.recent() == [] and feed.latest() is None       # (in this order: asking for the latest starts the readings)
    deadline = time.monotonic() + 10
    while len(feed.recent()) < 2 and time.monotonic() < deadline:
        feed.latest()
        nap(0.02)
    recent = feed.recent()
    assert len(recent) == 2 and recent[1][1] == recent[0][1] + 1 and feed.latest()[1] >= recent[1][1]
    thread = feed._thread
    thread.join(5)
    assert not thread.is_alive()
