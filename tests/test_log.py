"""deephack/log.py: the few lines about the cooler that are kept next to the settings."""
import re

from deephack import log


def test_a_line_has_the_pcs_date_and_time_and_is_one_line(tmp_path):
    now = [1_800_000_000.0]
    kept = log.Log(tmp_path / log.NAME, clock=lambda: now[0])
    kept.note("the cooler was opened: firmware 2.70, patch 17")
    now[0] += 61
    kept.note("an error\nover two lines,   with room in it")
    first, second = (tmp_path / "device.log").read_text(encoding="utf-8").splitlines()
    assert re.fullmatch(r"20\d\d-\d\d-\d\d \d\d:\d\d:\d\d the cooler was opened: firmware 2.70, patch 17", first)
    assert second.endswith(" an error over two lines, with room in it") and second[:19] != first[:19]


def test_what_is_said_again_and_again_is_written_once_and_counted(tmp_path):
    kept = log.Log(tmp_path / log.NAME)
    for took in (1510, 1502, 1498):
        kept.note(f"the first command failed after {took} ms", about="opening")      # the same, numbers aside
    kept.note("woken: no", about="waking")
    kept.note("the first command failed after 1500 ms", about="opening")
    kept.note("the cooler was not opened: not found", about="opening")
    kept.note("the cooler was not opened: not found", about="opening")
    kept.note("the same words about nothing in particular")
    kept.note("the same words about nothing in particular")
    kept.fresh()                                             # the cooler was opened: what comes now is news again
    kept.note("the cooler was not opened: not found", about="opening")
    told = [line[20:] for line in (tmp_path / "device.log").read_text(encoding="utf-8").splitlines()]
    assert told == ["the first command failed after 1510 ms", "woken: no", "(opening: the same 3 more times)",
                    "the cooler was not opened: not found", "the same words about nothing in particular",
                    "the same words about nothing in particular", "(opening: the same 1 more times)",
                    "the cooler was not opened: not found"]


def test_a_full_file_loses_its_older_half_from_a_lines_beginning(tmp_path):
    kept = log.Log(tmp_path / log.NAME, most=2000)
    for n in range(200):
        kept.note(f"line {n:03d}")
    text = (tmp_path / "device.log").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert len(text) <= 2000 and lines[-1].endswith("line 199") and len(lines) >= 30
    assert all(re.fullmatch(r"20\d\d-\d\d-\d\d \d\d:\d\d:\d\d line \d\d\d", line) for line in lines)
    numbers = [int(line[-3:]) for line in lines]
    assert numbers == list(range(numbers[0], 200))           # the newest, with none missing among them


def test_a_log_that_cannot_be_written_stops_nothing(tmp_path):
    kept = log.Log(tmp_path / "no such folder" / log.NAME)
    kept.note("nobody reads this")
    kept.note("nor this", about="opening")
    kept.fresh()
    assert not (tmp_path / "no such folder").exists()
