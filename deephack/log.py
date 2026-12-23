"""A few lines about the cooler, kept next to the settings: when it was opened, when it stopped answering,
what was tried then and what that said.

deephack runs without a console, so what its engine printed about a cooler that failed went nowhere.
Three times a screen that stood still was looked at the morning after with nothing to go by but what the
cooler itself still said (docs/firmware-analysis.md, "Version 17" and "Silent again"). Now there is
`device.log` in the settings folder: a line a time, with the PC's date and time, and at most `MOST` bytes
of them: the older half goes when the file is full. No serial number is written there and no address on
the net.
"""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

NAME = "device.log"
MOST = 200_000              # bytes the file may have: some two thousand lines
_NUMBERS = re.compile(r"\d+")


class Log:
    """`note(text)` adds a line. Nothing it does raises: a log that cannot be written is no reason for
    anything else to stop."""

    def __init__(self, path: Path, most: int = MOST, clock=time.time):
        self.path, self._most, self._clock = Path(path), most, clock
        self._lock = threading.Lock()
        self._last: dict[str, list] = {}        # what a line was about -> [the line without its numbers, times left out]

    def note(self, text: str, about: str | None = None) -> None:
        """`about`: what the line is about, for lines that may come again and again (a cooler that is tried
        every few seconds): one that says the same as the last one about it, numbers aside, is counted and
        not written, and the count is written when another comes."""
        with self._lock:
            if about is not None:
                same, last = _NUMBERS.sub("#", text), self._last.get(about)
                if last is not None and last[0] == same:
                    last[1] += 1
                    return
                if last is not None and last[1]:
                    self._write(f"({about}: the same {last[1]} more times)")
                self._last[about] = [same, 0]
            self._write(text)

    def fresh(self) -> None:
        """Something else has happened since: a line that says what an earlier one said is written again
        from here on. What was counted and not written is said first."""
        with self._lock:
            for about, (_, left_out) in self._last.items():
                if left_out:
                    self._write(f"({about}: the same {left_out} more times)")
            self._last.clear()

    def _write(self, text: str) -> None:
        line = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self._clock())) + " " + " ".join(text.split()) + "\n"
        try:
            if self.path.exists() and self.path.stat().st_size + len(line) > self._most:
                kept = self.path.read_bytes()[-self._most // 2:]
                self.path.write_bytes(kept[kept.find(b"\n") + 1:])       # from a line's beginning
            with self.path.open("a", encoding="utf-8") as out:
                out.write(line)
        except OSError:
            pass
