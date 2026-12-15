"""The words of what plays, line by line as they are sung: synced lyrics from LRCLIB.

For the Now Playing mode, which can show them where the title and the artist are. LRCLIB (lrclib.net) is
a free collection of lyrics that anyone can add to, asked without a key. Its `get` takes a track's artist,
title, album and length, and answers with the track it has under those within two seconds of that length.
It is forgiving of what players add to a title: "Bohemian Rhapsody - Remastered 2011" and "Get Lucky
(feat. Pharrell Williams and Nile Rodgers)" were both found, on 15 Dec 2026, in a tenth to a third of a
second. An album it does not know makes it find nothing, so where it has nothing its search is asked too,
for the title's words (musicvideo.words) and the first artist, and a track is taken from what it answers
that has those words, that artist and the track's length within CLOSE seconds (`pick`).

**What a player says a track's length is, is not always the track's.** Spotify, going from one track
into the next as it does, says a track ends where it leaves it: on 15 Dec 2026 a track of 3:35 (by
Wikipedia, and by LRCLIB) was 3:10.8 by its timeline, another 13 s short, and of eight tracks in a row
one had timed lyrics by the length it said. A track left before its end has its lines where they were
up to there. So where no version is of the track's length, one up to LONGER seconds longer is taken,
the closest. A shorter one never is: a version that leaves a part out (a radio edit) has its lines at
other times after that part.

Only lyrics with times are taken ("synced"): LRC, the time a line's singing begins in front of every line
(`parse`). Without times nothing says which line is sung. An empty line among them is a pause in the
singing, and so is the time after a line that nothing follows for HOLD seconds: `sung` says no line is
sung there, and the mode shows the title and the artist again.

What was found is kept (`Kept`), also that nothing was (believed for a week): a track is asked for once.
"""
from __future__ import annotations

import bisect
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__, musicvideo, net

API = "https://lrclib.net/api/"
AGENT = f"deephack/{__version__}"
TIMEOUT = 10.0
CLOSE = 3.0             # seconds a found track's length may differ from the one that plays
LONGER = 30.0           # ... or how much longer it may be, where none is that close: what a player says is not
                        # always the whole track (see the head of this file)
LEAD = 0.2              # seconds a line is on before its singing begins: read as it is sung, not after
HOLD = 10.0             # seconds a line stays at the most, when nothing follows it sooner (the last one)
KEEP, FORGET_NONE = 400, 7 * 86400.0        # tracks remembered; a "none found" is believed for a week

STAMP = re.compile(r"\s*\[(\d+):(\d{1,2}(?:[.:]\d{1,3})?)\]")
OFFSET = re.compile(r"^\s*\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE | re.MULTILINE)
WORD = re.compile(r"<\d+:\d{1,2}(?:[.:]\d{1,3})?>")         # "enhanced" LRC: a time in front of every word
ARTISTS = re.compile(r"\s*(?:,|;|&|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b|\bwith\b)\s*", re.IGNORECASE)    # (not "/": AC/DC)


def parse(lrc: str) -> list[tuple[float, str]]:
    """LRC as (seconds, line), in the order they are sung. A line with several times is there once for
    each; lines without a time (the tags of who and what: [ar:...]) are left out, and so are the times of
    single words. `[offset:+500]` puts every line that many milliseconds sooner."""
    found = OFFSET.search(lrc or "")
    shift = int(found.group(1)) / 1000 if found else 0.0
    lines = []
    for raw in (lrc or "").splitlines():
        times, end = [], 0
        while stamp := STAMP.match(raw, end):
            minutes, seconds = stamp.groups()
            times.append(int(minutes) * 60 + float(seconds.replace(":", ".")) - shift)
            end = stamp.end()
        text = " ".join(WORD.sub("", raw[end:]).split())
        lines += [(max(0.0, at), text) for at in times]
    lines.sort(key=lambda line: line[0])
    return lines


def sung(lines: list[tuple[float, str]], seconds: float) -> tuple[int | None, float | None]:
    """Which line is sung that far into the track: its index in `lines`, None in a pause (before the
    first, at an empty one, HOLD after one that nothing follows); and in how many seconds that changes,
    None when it does not any more."""
    at = seconds + LEAD
    index = bisect.bisect_right(lines, at, key=lambda line: line[0]) - 1
    following = lines[index + 1][0] if index + 1 < len(lines) else None
    if index >= 0:
        begun, text = lines[index]
        if text and at < begun + HOLD:
            return index, min(begun + HOLD, following if following is not None else begun + HOLD) - at
    return None, None if following is None else following - at


def first_artist(artist: str) -> str:
    """The first of a track's artists as players say them: "A, B", "A & B", "A feat. B" ... -> "A"."""
    return ARTISTS.split(artist or "", maxsplit=1)[0].strip() or (artist or "").strip()


def pick(found, artist: str, title: str, seconds: float) -> str:
    """The synced lyrics of the track in a search's answer that is this one: the title's words, the
    artist among its artists, and its length within CLOSE seconds, or else up to LONGER seconds longer
    (of several, the closest). "" for none."""
    want, who, best = musicvideo.words(title), f" {musicvideo.plain(artist)} ", None
    for item in found if isinstance(found, list) else []:
        if not isinstance(item, dict) or not item.get("syncedLyrics") or item.get("instrumental"):
            continue
        try:
            over = float(item.get("duration") or 0.0) - seconds
        except (TypeError, ValueError):
            continue
        rank = (0, abs(over)) if abs(over) <= CLOSE else (1, over) if 0 < over <= LONGER else None
        if rank is None or musicvideo.words(str(item.get("trackName") or "")) != want:
            continue
        if who.strip() and who not in f" {musicvideo.plain(str(item.get('artistName') or ''))} ":
            continue
        if best is None or rank < best[0]:
            best = (rank, item["syncedLyrics"])
    return best[1] if best else ""


def ask(path: str, **params):
    """LRCLIB's answer to a question (JSON), None for its "not found". Raises when it cannot be asked."""
    request = urllib.request.Request(API + path + "?" + urllib.parse.urlencode(params), headers={"User-Agent": AGENT})
    try:
        with net.urlopen(request, timeout=TIMEOUT) as answer:
            return json.loads(answer.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def find(artist: str, title: str, album: str, seconds: float, ask=ask) -> str:
    """The track's synced lyrics (LRC), "" when LRCLIB has none for it: not the words (an instrumental),
    or no times to them. Raises when LRCLIB cannot be asked (no net): that is not an answer to keep."""
    given = {"album_name": album} if album else {}
    got = ask("get", artist_name=artist, track_name=title, duration=round(seconds), **given)
    if isinstance(got, dict) and got.get("instrumental"):
        return ""
    if isinstance(got, dict) and got.get("syncedLyrics"):
        return got["syncedLyrics"]
    first = first_artist(artist)
    return pick(ask("search", track_name=" ".join(musicvideo.words(title)) or title, artist_name=first), first, title, seconds)


class Kept:
    """What was found for which track, kept in a file: a track is asked for once."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        try:
            self._known: dict[str, list] = json.loads(path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            self._known = {}

    def get(self, artist: str, title: str, seconds: float, now: float | None = None) -> str | None:
        """The lyrics kept for a track; "" for "it has none"; None when it has not been asked for (lately)."""
        with self._lock:
            kept = self._known.get(musicvideo.Found.key(artist, title, seconds))
        if not isinstance(kept, list) or len(kept) < 2:
            return None
        lrc, when = kept[0], kept[1]
        if not lrc and (time.time() if now is None else now) - when > FORGET_NONE:
            return None                                                  # perhaps somebody has added them by now
        return lrc

    def put(self, artist: str, title: str, seconds: float, lrc: str, now: float | None = None) -> None:
        with self._lock:
            key = musicvideo.Found.key(artist, title, seconds)
            self._known.pop(key, None)                                   # (the newest last: the oldest go first)
            self._known[key] = [lrc, time.time() if now is None else now]
            while len(self._known) > KEEP:
                self._known.pop(next(iter(self._known)))
            try:
                self.path.write_text(json.dumps(self._known), encoding="utf8")
            except OSError:
                pass
