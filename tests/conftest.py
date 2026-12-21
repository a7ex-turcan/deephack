import threading
import time

import pytest

from deephack import device, filters, update, ytdlp
from deephack.modes import claude_usage, now_playing, video

from cooler import CoolerModel   # tests/ is on sys.path (pytest rootdir-relative imports)


@pytest.fixture(autouse=True)
def no_watching(monkeypatch):
    """Modes read the usage snapshot for some seconds when it was written lately, which the real one on a
    developer's PC always was. Not in tests."""
    monkeypatch.setattr(claude_usage, "WATCH_SECONDS", 0.0)


@pytest.fixture(autouse=True)
def no_fetched_yt_dlp(monkeypatch, tmp_path_factory):
    """deephack keeps a newer yt-dlp it has fetched in the user's settings folder, and uses it in place of
    its own. Not in tests: one that stands yt-dlp in would be talking to the real thing on a PC where the
    app has fetched one (seen 24 Nov 2026, the day after the app here did)."""
    empty = tmp_path_factory.getbasetemp() / "no-settings"
    monkeypatch.setattr(ytdlp, "config_dir", lambda: empty)
    monkeypatch.setattr(ytdlp, "_loaded_from", None)
    # Nor is this PC's deno or Node run to hear its version, which the window does when it is made (#52),
    # or used: a test's link is asked for as on a PC that has neither, and what one test's links needed
    # is not known to the next.
    monkeypatch.setattr(ytdlp, "_says", lambda program: "")
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: False)
    monkeypatch.setattr(ytdlp, "_needed", {})
    monkeypatch.setattr(ytdlp, "_in_a_row", 0)
    monkeypatch.setattr(ytdlp, "_runtime_until", 0.0)
    # ... and no stream is asked whether it may be read: a test's addresses are nowhere on the net.
    monkeypatch.setattr(ytdlp, "refused_to_read", lambda info: False)


@pytest.fixture(autouse=True)
def no_kept_places(monkeypatch, tmp_path_factory):
    """The Video mode writes down where a video was, in the user's settings folder, and goes on there the
    next time (#55). Not in tests: each has a folder of its own for that, empty at first."""
    empty = tmp_path_factory.mktemp("no-places")
    monkeypatch.setattr(video, "config_dir", lambda: empty)


@pytest.fixture(autouse=True)
def no_kept_lyrics(monkeypatch, tmp_path_factory):
    """Now Playing keeps the lyrics it found, and the music videos, in the user's settings folder. Not in
    tests: a folder of their own, empty at first."""
    empty = tmp_path_factory.mktemp("no-lyrics")
    monkeypatch.setattr(now_playing, "config_dir", lambda: empty)


class NoSound:
    """audio.Listener as it is on a PC with no sound output: it hears nothing."""
    available = False
    taps: list = []

    def levels(self):
        return 0.0, 0.0

    def ask(self):
        pass


@pytest.fixture(autouse=True)
def no_listening(monkeypatch):
    """Now Playing listens to what the PC plays, for its lights on the beat. Not in tests: what this PC
    plays is not theirs, and a CI machine has no sound output. A test that wants it gives the mode its own."""
    monkeypatch.setattr(now_playing, "LISTENER", NoSound())


@pytest.fixture(autouse=True)
def no_real_updates(monkeypatch, tmp_path_factory):
    """deephack asks GitHub for a newer version of itself and keeps what it found in the user's settings
    folder. Not in tests: nothing is asked, and nothing found by the app on this PC is seen."""
    empty = tmp_path_factory.mktemp("no-update")             # (a new one each time: it also keeps what was said once)

    def no_net(url, largest=0):
        raise OSError("tests do not ask GitHub")

    monkeypatch.setattr(update, "config_dir", lambda: empty)
    monkeypatch.setattr(update, "fetch", no_net)
    monkeypatch.delenv(update.FEED_ENV, raising=False)


@pytest.fixture(autouse=True)
def no_question_from_windows(monkeypatch):
    """deephack can have Windows start the cooler's USB device anew, for which Windows puts its question
    about an administrator's rights on the screen. Not in tests: one that gets there fails."""
    def asked(program, arguments, wait):
        raise AssertionError(f"a test was about to run {program} {arguments} as an administrator")

    monkeypatch.setattr(device, "_elevated", asked)


@pytest.fixture
def collector(monkeypatch):
    """For a test that counts what the collector frees after `filters.dropped()`: the run that is sent for
    waits until the test says `run()`.

    Counting is `gc.get_objects()`, which holds every object there is for as long as the count takes, and a
    run of the collector in that moment frees none of them. There is one run for a drop, so they stay. A
    test of the graphs failed that way in a release's build (28 Nov 2026), and its body did 11 times in 30
    with half a million objects about, which a whole run of the tests has. So the test counts first, lets
    the run through, and counts again when it is over."""
    whole, go, ran = filters.collect_now, threading.Event(), threading.Event()

    def collect_now() -> bool:
        go.wait(10)
        done = whole()
        if done:
            ran.set()
        return done

    class Collector:
        @staticmethod
        def now() -> None:
            """A run here and now, and a whole one: one that another thread is in the middle of is waited for."""
            until = time.monotonic() + 10
            while not whole() and time.monotonic() < until:
                time.sleep(0.01)

        @staticmethod
        def run(within: float = 5.0) -> bool:
            """Let the run through that was sent for. False when none came: nobody said `dropped()`."""
            go.set()
            return ran.wait(within)

    monkeypatch.setattr(filters, "collect_now", collect_now)
    yield Collector
    go.set()                                     # whoever still waits here goes on, with the real thing


@pytest.fixture
def cooler(monkeypatch):
    """The real driver talking to a model of the cooler (tests/cooler.py). Fails the test on any violation."""
    model = CoolerModel()
    monkeypatch.setattr(device.libusb_package, "find", lambda **kwargs: model)
    for name in ("claim_interface", "release_interface"):
        monkeypatch.setattr(device.usb.util, name, lambda dev, interface: None)
    monkeypatch.setattr(device.usb.util, "dispose_resources", lambda dev: None)
    monkeypatch.setattr(device.time, "sleep", lambda seconds: setattr(model, "now", model.now + seconds))
    monkeypatch.setattr(device.Mystique, "_now", lambda self: model.now)        # the driver's waits take no time
                                                                                # of ours: they are the cooler's clock
    yield model
    assert not model.violations, "the cooler model saw: " + "; ".join(model.violations)
