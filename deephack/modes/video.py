"""Video: a YouTube link or a video file, playing on the cooler, with its sound from the PC if wanted.

Needs the direct drawing firmware: a cooler that stores every picture before it shows it cannot play
anything. That one gets a single picture of the video and a line that says why.

How it works:

- **Nothing is downloaded first.** The video is read from its address as it plays (PyAV, which is
  ffmpeg). For a YouTube link yt-dlp asks YouTube for that address: the stream of 720 lines when the
  picture fills the screen's 640, the one of 480 when it is shown whole (it is 270 lines tall then). A
  video file on the PC is read the same way, whatever its size.
- **The clock decides which frame shows.** A thread (`Player`) decodes at the video's own pace and keeps
  the newest frame; the mode hands the engine that one whenever it asks. The cooler takes some fifteen
  pictures a second, so about every other frame of a 30 a second video is left out. Nothing queues up,
  and the video never runs slow. When the connection cannot keep up, the picture stands until it can.
- **It reads only while somebody looks.** No frame asked for in three seconds (another mode has the
  screen, deephack is paused): the stream is closed, and opened again where it was when frames are wanted.
- At its end the video starts again. A stream that breaks off, or an address that has expired (YouTube's
  last some hours), is opened afresh at the same place.
- **A link to a YouTube playlist plays its videos one after the other** (`Playlist`; a setting has it
  play the one video as before), and the first again after the last. A link to a video in a playlist
  ("watch?v=…&list=…") begins with that video, at once: its list is asked for meanwhile, by a thread of
  its own, and until it has come there is the one video. A link to the playlist alone waits for the
  list and begins with its first. The list is the videos' names and links (yt-dlp's `extract_flat`:
  one question for a hundred of them, 1 to 2.4 s on 18 Dec 2026 for one of fourteen); where a video's
  stream is gets asked as it comes up, as for any link. One of YouTube's mixes ("list=RD…") has no end,
  and its first fifty are taken. A video that is not there (private, removed, not for this country) is
  passed over, and one whose stream will not open three times in a row; a site that answers nothing at
  all (no connection, YouTube's check for bots) is asked again for the same video. Previous and Next
  (`act`) go through the list; without one, Previous is the video's beginning.
  **Where the next video is gets asked half a minute before this one ends** (`AHEAD`), by a thread of
  its own, so that the next one opens when this one is over. Asked only then, the last picture stood
  for as long as YouTube took to say: on the cooler on 18 Dec 2026, a day YouTube wanted a login from
  this PC, 9.0 s at the end of a video, and 4.9 to 8.9 s after Next and Previous (one of the videos
  took YouTube 8.7 s both times it was asked for, another 3.3 and 3.8; why is not known); asked
  ahead, 0.1 and 0.7 s at the ends of the next two.
- **One that will not open is tried again**, five seconds later, then ten, twenty and so on, every two
  minutes at the most (`RETRY_MOST`): YouTube's check for bots, once it has this PC down as one, refuses
  every video for hours, and asking it every few seconds does not help that. From the second failure in
  a row the cooler shows why, as the window does, in place of the video's last picture, which would
  stand there as if the app had hung.

- **Sound** is off unless switched on. It comes from the PC's speakers (sound.py), and the picture goes
  by it: the frame on screen is the one that belongs to what is being heard, chosen a tenth of a second
  ahead because that is how long a frame needs to get to the cooler's screen (`LEAD`). A YouTube video's sound is a
  stream of its own, read by a second thread; a file is opened a second time for it; where one address
  on the net holds both (TikTok), both are read from it at once, the sound a little ahead. Only the
  mode on the cooler sounds, not one that is merely looked at in the window.

- **Pause, and ten seconds back or forward** (`act`), from the app's buttons or from keys that work in
  any window. A paused video holds its picture and its sound at once; the mode then stops asking for
  frames, so after three seconds the stream is closed like any that nobody looks at, and going on opens
  it again where it was. A jump opens the video anew at the other place: a second or two for a link, whose
  address is not asked for again while it is young (`Kept`; 1.1 to 1.6 s on 4 Dec 2026, where asking
  YouTube first made it 2.6 to 3.2, and a second more with its JavaScript run).

- **It goes on where it was** (issue #55). Where the video is gets written down every twenty seconds and
  when the mode is closed, which the engine does when the app is closed: `Places`, a file in the
  settings folder, for the ten videos played last. The next player for the same link or file starts
  there: after the app was closed, after another video, after a setting of the mode was changed, after
  a crash (twenty seconds lost). It is the opening in the middle that a pause's end has always been, so
  the sound starts there too. Not for a place in the first or last fifteen seconds, a video shorter
  than two minutes or a live stream (it has no length): those start from the beginning. Not for TikTok.
  Against YouTube on 4 Dec 2026: closed at 1:02 of ten minutes, the next picture was from 1:02, 1.3 s
  after the mode was made; a place 1:02:05 into a video of two hours, 4 s. For a playlist it is which
  of its videos played and where that was; that video then, whatever the place in it.

- **Black bars that are part of the video's picture are cut off** (`Bars`; a setting leaves them). A film
  in a wide format is a picture of 1280 x 536 in a frame of 1280 x 720, and filling the screen with the
  frame leaves a sixth of the screen black above it and a sixth below. The bars are found from the frames
  as they play, and it is the picture between them that fills the screen or is shown whole.

Not done: the turn that phone videos ask for (one filmed upright plays on its side).
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
import urllib.parse
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from PIL import Image

from .. import filters, ytdlp
from ..config import config_dir
from ..render import H, W, message
from ..sound import FRAME, RATE, Speaker
from .base import Mode, Setting

TICK = 0.02                 # seconds between pictures asked of the mode: more often than any video has one. (It was
                            # 0.06 at first, and a video got 16 pictures a second for it, whatever its size: the
                            # cooler was waiting for the app, not the other way round.)
QUALITY = 65                # JPEG quality of its pictures at best. A frame of a crowd is 65 KB at 85, which the cooler takes
                            # eleven of a second; at 65 it is 47 KB
LEAST_QUALITY = 45          # ... and at worst: see `quality_for`
# How fast the cooler takes a picture, measured with tools/drawbench.py: its bytes at 820,000 a second
# and some 6 ms more until it says "go ahead" again. That is the patch's version 2; versions 3 to 8 were
# slower for anything over 26 KB.
BUS, TAKING = 820_000, 0.006
# From version 9 the bytes go at 997,000 a second, whatever the frame's size. What limits the pictures
# then is the panel: it shows a new one every 36.1 ms and no sooner, so a frame that is all there within
# that is on the glass at the next turn, and one that is not waits for the turn after. 32.7 KB went 27.3
# times a second on the cooler and 39.8 KB 18.3: so this much, whatever the video's rate.
FAST_ROOM = 32_000
FAST_QUALITY = 80           # ... and with that much room a calm video may be sharper than QUALITY
# From version 12 a picture is on the glass at the panel's next turn, every 18 ms, and not every second
# one: so a frame has the whole time the video gives it, and what counts is how fast its bytes go. That
# is 874,000 a second on the cooler with versions 13 to 15 (26 to 90 KB, to the kilobyte; why not 997,000
# as with 9 is not known). A video of 30 a second has 28 KB a picture then and is shown 30 times a second,
# where 32 KB were shown 27 times; one of 24 has 35.
FAST_BUS = 870_000
QUICK = 0.03                # a Mode.turn under this is the panel's every turn
MOST_A_SECOND = 30.0        # pictures a second that are tried for (a video of 60 is shown as one of 30)
DECODERS = 4                # threads that decode a video: enough for any that plays here, and not one for every core,
                            # each with pictures of its own in memory
IDLE = 3.0                  # seconds without anybody asking for a frame: the stream is closed
BEHIND = 0.3                # a frame this late means the reading cannot keep up: the clock is set anew, nothing is skipped
RETRY = 5.0                 # seconds before a video that would not open is tried again
ADDRESS_GOOD = 1200.0       # seconds a link's address is used again without asking the site (Kept)
RETRY_NEXT = 1.0            # ... and before the next one is tried, where there is a next one (`on_error`)
RETRY_MOST = 120.0          # ... twice as long after every failure in a row, up to this: a site that refuses this PC
                            # (YouTube's "not a bot" check) is not asked every few seconds for hours
SAID_AFTER = 2              # failures in a row after which the cooler says so, in place of the last picture standing
BOT = "YouTube takes this PC for a bot and wants it to sign in"
REFUSED = "YouTube will not let this PC read the video (403)"
# Where a video was, kept for the next time it is played (Places)
PLACES_NAME = "video-places.json"
PLACE_EVERY = 20.0          # seconds between two notes of where the video is, while it plays: what a crash can lose
PLACE_EDGE = 15.0           # a place this near to a video's beginning or its end is not kept: from the beginning
PLACE_LEAST = 120.0         # ... nor one in a video shorter than this
PLACES = 10                 # videos whose place is kept: those played last
# A playlist (Playlist)
LIST_MOST = 1000            # videos of a playlist that are asked for: ten questions to YouTube, a hundred each
MIX_MOST = 50               # ... and of one of YouTube's mixes ("list=RD…"), which has no end
LIST_RETRY = 60.0           # seconds before a list that would not come is asked for again
LIST_GOOD = 3600.0          # seconds a list is good for: after that it is asked for anew when its last video has played
AHEAD = 30.0                # seconds before a video's end at which the next one's address is asked for: YouTube took
                            # 3 to 9 s to say it on 18 Dec 2026 (with a login, which it wanted of this PC that
                            # day), and the last picture stood for as long
AHEAD_WAIT = 30.0           # ... and how long the next video waits for that asking, when its turn comes first
GONE_MOST = 5               # videos in a row that are passed over at one opening because they are not there
STUCK = 3                   # openings in a row that failed, of a video the site did hand out: on to the next one
WATCH = "https://www.youtube.com/watch?v="
NOT_THERE = ("[Private video]", "[Deleted video]")       # what YouTube's list calls such a video
EMPTY = "This playlist has no videos that can be played"
# what yt-dlp says of a video that is not there for us, and will not be in a minute either. (Not "Requested
# format is not available", which is YouTube not handing out streams, and not its check for bots.)
GONE = re.compile(r"video unavailable|video is(n't| not| no longer) available|private video|video has been removed|"
                  r"confirm your age|members|premieres in|will begin in|blocked it|in your country|been terminated", re.I)
OPEN_TIMEOUT = (15.0, 15.0)     # seconds to open the address, and to wait for more of it
# what to ask YouTube for: H.264 when there is one (every ffmpeg decodes it, fast), and no more lines than needed
FORMATS = "bestvideo[height<={0}][vcodec^=avc1]/bestvideo[height<={0}]/best[height<={0}]/best"
# ... and with its sound, which YouTube keeps in a stream of its own. In two channels if there is such a one:
# with a JavaScript runtime yt-dlp has a second of YouTube's player programs, whose best sound is in six.
SOUND = "bestaudio[audio_channels<=?2]"
FORMATS_SOUND = (f"bestvideo[height<={{0}}][vcodec^=avc1]+{SOUND}/bestvideo[height<={{0}}]+{SOUND}/"
                 "bestvideo[height<={0}][vcodec^=avc1]+bestaudio/bestvideo[height<={0}]+bestaudio/"
                 "best[height<={0}]/best")
LINES = {"fill": 720, "fit": 480}            # on the cooler the whole of deephack took 13 % of a CPU core for the
                                             # first and 10 % for the second
NETWORK = {"reconnect": "1", "reconnect_streamed": "1", "reconnect_delay_max": "5"}
# Sound
LEAD = 0.10                 # seconds the picture is chosen ahead of what is heard. Measured on the cooler: a frame of a
                            # real video is 40 to 45 ms on its way from here until the cooler has taken it (65 to 70
                            # while pictures were only asked for every 60 ms), and the speaker's count is some 15 ms
                            # behind what is heard. Then the cooler has to show it: that cannot be measured from here
                            # and is taken as 35 ms
SOUND_AHEAD = 0.4           # seconds of sound kept ready in the speaker
SOUND_WAIT = 3.0            # the picture waits this long at most for the sound to begin
JUMP = 10.0                 # seconds Back and Forward go
PEEK = 15.0                 # seconds a paused video is given to show the place it was sent to
HUSH = 0.5                  # seconds without anybody asking for a frame: the sound pauses (after IDLE it all closes)
PENDING, PENDING_BYTES = 45, 64 << 20        # frames that may wait while the reading runs ahead for the sound
SOUND_LEVELS = (("0", "Off"), ("20", "20 %"), ("40", "40 %"), ("60", "60 %"), ("80", "80 %"), ("100", "100 %"))


def room_for(rate: float, fast: bool = False, turn: float = 0.0361, most: float = MOST_A_SECOND) -> int:
    """The bytes a picture may have for the cooler to take one in the time a video of `rate` pictures a
    second shows one. `fast`: the cooler's patch is version 9 or later (Mode.fast); `turn`: how often it
    shows a new picture (Mode.turn). `most`: the pictures a second that are tried for."""
    rate = min(most, rate if rate > 0 else most)
    if fast and turn < QUICK:
        return int(FAST_BUS / rate) - 1000
    if fast:
        return FAST_ROOM
    return int((1 / rate - TAKING) * BUS)


def quality_for(quality: int, sent: int, rate: float, fast: bool = False, turn: float = 0.0361, most: float = MOST_A_SECOND) -> int:
    """The JPEG quality for the next picture, given the last one's and how large that came out: a little
    less when it was too large for the cooler to keep up with the video, a little more again when there
    is room. A video that is all movement is shown less sharp and not in fewer pictures; one that is
    calm is as sharp as it gets."""
    room = room_for(rate, fast, turn, most)
    if sent > room * 1.06:
        return max(LEAST_QUALITY, quality - 3)
    if 0 < sent < room * 0.85:
        return max(quality, min(FAST_QUALITY if fast else QUALITY, quality + 1))
    return quality


def clock_text(seconds: float) -> str:
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def is_file(source: str) -> bool:
    return "://" not in source and Path(source).expanduser().is_file()


def read_twice(address: str) -> bool:
    """A file is opened a second time for its sound, which costs nothing. An address on the net is read
    once, picture and sound together."""
    return "://" not in address


class LinkError(RuntimeError):
    """The site would not say where the video is. (YouTube may have changed: a newer yt-dlp can help.)"""


def named(source: str) -> tuple[str, str]:
    """The playlist and the video a YouTube link names: their ids, "" for what it does not name. A link to
    another site names neither here, and neither does a file."""
    if not ytdlp.of_youtube(source):
        return "", ""
    link = source.strip()
    parts = urllib.parse.urlsplit(link if "://" in link else "https://" + link)
    query = urllib.parse.parse_qs(parts.query)
    path = [part for part in parts.path.split("/") if part]
    video = (query.get("v") or [""])[0]
    if not video and path and (parts.hostname or "").lower().endswith("youtu.be"):
        video = path[0]
    elif not video and len(path) > 1 and path[0] in ("shorts", "embed", "live", "v") and path[1] != "videoseries":
        video = path[1]
    return (query.get("list") or [""])[0], video


@dataclass(frozen=True)
class Entry:
    """A video of a playlist."""
    id: str
    link: str
    title: str = ""
    seconds: float = 0.0


def listing(source: str, most: int | None = None) -> tuple[str, list[Entry]]:
    """A playlist's name and its videos, the first `most` of them: what they are called and their links,
    as the site's list has them. Where their streams are is not asked (yt-dlp's `extract_flat`): that
    would be a question for every one of them. The videos the list itself calls private or deleted are
    left out. No videos: the link is to no playlist."""
    if most is None:
        most = MIX_MOST if named(source)[0].startswith("RD") else LIST_MOST
    info = ytdlp.extract(source, noplaylist=False, extract_flat="in_playlist", playlistend=most)
    entries = [Entry(str(entry["id"]), entry["url"], entry.get("title") or "", float(entry.get("duration") or 0))
               for entry in info.get("entries") or () if entry and entry.get("id") and entry.get("url")
               and entry.get("title") not in NOT_THERE]
    return info.get("title") or "", entries


def _ask(source: str, wanted: str) -> dict:
    """What yt-dlp finds out about a link."""
    listed, video = named(source)
    if listed and not video:                                 # a playlist, and none of its videos named: its first.
        first = listing(source, 1)[1]                        # (Asked as a video, the whole list is gone through.)
        if first:
            source = first[0].link
    return ytdlp.extract(source, noplaylist=True, format=wanted)         # (yt-dlp takes a second to load: only now)


def resolve(source: str, lines: int = 720, sound: bool = False) -> tuple[str, dict, str, str | None]:
    """Where to read the video from: (address, options for opening it, title, address of its sound). A
    file on this PC is its own address; for anything else yt-dlp asks the site (YouTube and a great many
    others) for a stream of at most that many lines. The sound's address is None when it was not asked
    for, and when it is in the same stream as the picture. Of a playlist it is one video: the one the
    link names, or the first (`Playlist` is what plays them all)."""
    if is_file(source):
        path = Path(source).expanduser()
        return str(path), {}, path.stem, None
    wanted = (FORMATS_SOUND if sound else FORMATS).format(lines)
    ytdlp.keep_current()                                     # once a day, if that is switched on (Settings)
    try:
        info = _ask(source, wanted)
    except Exception as error:                               # noqa: BLE001  (whatever a site can do wrong)
        if not ytdlp.keep_current(ytdlp.HOUR):               # ... and now, since a link will not open
            raise LinkError(brief(error)) from error
        try:
            info = _ask(source, wanted)                      # with the newer one
        except Exception as again:                           # noqa: BLE001
            raise LinkError(brief(again)) from again
    if info.get("entries"):                                  # a playlist after all (another site's): its first video
        info = next(iter(info["entries"]))
    ytdlp.wait_until_ready(info)                             # (an address that is opened too soon answers 403)
    parts = info.get("requested_formats") or [info]          # picture and sound apart, or one stream with both
    picture_part = next((part for part in parts if part.get("vcodec") not in (None, "none")), parts[0])
    sound_part = next((part for part in parts if part is not picture_part and part.get("acodec") not in (None, "none")), None)
    headers = "".join(f"{name}: {value}\r\n" for name, value in
                      (picture_part.get("http_headers") or info.get("http_headers") or {}).items())
    return (picture_part["url"], {**NETWORK, "headers": headers}, info.get("title") or "",
            sound_part["url"] if sound_part else None)


class Kept:
    """`resolve` for a player, with what a link's addresses were found to be used again for some minutes.

    A player asks where its video is at every opening: a jump, the end of a pause, the video's end, the
    screen coming back from another mode. Asking YouTube takes a second (and some more with its
    JavaScript run, ytdlp.py) and the answer is good for hours, so the same one is given again while it
    is young. `how()` is what else `resolve` is asked with (the lines, the sound): another answer for
    another `how`. A player calls `forget()` when a video would not open or broke off, since the address
    may be what was wrong: they expire, and are no good from another network."""

    def __init__(self, resolve, how=tuple, good: float | None = None, clock=time.monotonic):
        self._resolve, self._how, self._good, self._clock = resolve, how, good, clock
        self._kept: tuple | None = None                      # (what was asked, when, the answer)

    def __call__(self, source: str) -> tuple:
        asked, now, kept = (source, *self._how()), self._clock(), self._kept
        if kept is None or kept[0] != asked or now - kept[1] > (ADDRESS_GOOD if self._good is None else self._good):
            kept = self._kept = (asked, now, self._resolve(*asked))
        return kept[2]

    def forget(self) -> None:
        self._kept = None

    def give(self, asked: tuple, when: float, answer: tuple) -> None:
        """An answer somebody else has asked for (a playlist's next video, ahead of its time): what
        `resolve` was asked with, when, and what it said. Used like one that was kept."""
        self._kept = (asked, when, answer)


class Playlist:
    """The videos of a link to a playlist, and which of them plays.

    `current()` is the one to play now; `step()` goes on to the next, or back to the one before: after
    the last comes the first again, and before the first the last. `number()` says where that is.

    The list is asked of the site (`listing`) by a thread of its own, while the video that the link
    names plays already: until the list has come there is that one video, and no other to step to. A
    link that names none, the playlist alone, has nothing to play until then: `current()` asks for the
    list itself, and raises what went wrong with that. A list that would not come is asked for again
    after LIST_RETRY, whenever the video is asked for.

    `at`: the video to be at (where the app was closed) in place of the one the link names. One that the
    list has not got, the link's own or that one, plays all the same, and the list's first is next.

    A list is not what it was a day later: videos are added to a playlist, and one of YouTube's mixes
    is another every time. So it is asked for anew, by the thread again, when its last video has played
    and it is older than LIST_GOOD; the old one goes on until the new one has come."""

    def __init__(self, source: str, at: str = "", ask=None, clock=time.monotonic):
        self.source, self.title = source, ""
        self._ask, self._clock = ask or (lambda link: listing(link)), clock
        self._want = at or named(source)[1]      # the video to be at where the list has not got it ("": its first)
        self._entries: list[Entry] = []
        self._index = -1                         # which of them plays. -1: `_want`, none of them
        self._known = False                      # the list has come (and may have no videos: no playlist, then)
        self._asked = float("-inf")              # when it was last asked for
        self._asking: threading.Thread | None = None
        self._lock = threading.Lock()

    def _now(self) -> Entry | None:
        if self._index >= 0:
            return self._entries[self._index]
        return Entry(self._want, WATCH + self._want) if self._want else None

    def _fetch(self) -> None:
        """Ask for the list and take it: we are at the video that played, where the new list has it."""
        title, entries = self._ask(self.source)
        with self._lock:
            playing = self._now()
            self.title, self._entries, self._known = title, entries, True
            if playing is None:
                self._index = 0 if entries else -1
            else:
                self._want = playing.id
                self._index = next((i for i, entry in enumerate(entries) if entry.id == playing.id), -1)

    def _quietly(self) -> None:
        try:
            self._fetch()
        except Exception:                        # noqa: BLE001  (whatever a site can do wrong: asked again later)
            pass

    def _in_time(self, after: float) -> None:
        """Have the list asked for by a thread of its own, unless it was within the last `after` seconds."""
        with self._lock:
            if (self._asking is not None and self._asking.is_alive()) or self._clock() - self._asked < after:
                return
            self._asked = self._clock()
            self._asking = threading.Thread(target=self._quietly, name="video playlist", daemon=True)
            self._asking.start()

    def current(self) -> Entry:
        """The video to play now. Raises LinkError when there is none: the list would not come, or is empty."""
        with self._lock:
            entry, known = self._now(), self._known
        if entry is not None:
            if not known:
                self._in_time(LIST_RETRY)
            return entry
        if not known:                            # nothing to play before the list is there: asked here, and waited for
            self._asked = self._clock()
            try:
                self._fetch()
            except Exception as error:           # noqa: BLE001
                raise LinkError(brief(error)) from error
            with self._lock:
                entry = self._now()
        if entry is None:
            raise LinkError(EMPTY)
        return entry

    def step(self, by: int) -> bool:
        """To the next video (+1) or the one before (-1). False: there is no list (yet) to step in."""
        with self._lock:
            count, was = len(self._entries), self._index
            if not count:
                return False
            self._index = (0 if by > 0 else count - 1) if was < 0 else (was + by) % count
            round_again = by > 0 and was == count - 1
        if round_again:
            self._in_time(LIST_GOOD)
        return True

    def number(self) -> tuple[int, int] | None:
        """Which of the list's videos plays, counted from 1, and how many it has. None: not one of them."""
        with self._lock:
            return (self._index + 1, len(self._entries)) if self._index >= 0 else None

    def following(self, playing: str) -> Entry | None:
        """The video that comes after the one that plays (its id). None: no list (yet); or it is the same
        one; or the list is at another video already, which the player has yet to be sent to."""
        with self._lock:
            count, now = len(self._entries), self._now()
            if not count or now is None or now.id != playing or (count == 1 and self._index == 0):
                return None
            return self._entries[(self._index + 1) % count if self._index >= 0 else 0]


class Places:
    """Where videos were when they were last played, kept in a file, so that one goes on there after the
    app was closed (issue #55): what was played (the link or the file's name, as it was given) -> seconds
    into it, its length, when that was. The last `PLACES` videos.

    No place is kept for a video with no length (a live stream has nowhere to go back to), for a short
    one, or for a place at its very beginning or end: such a video starts from its beginning, and what
    was kept for it is forgotten.

    For a playlist there is a fourth thing: `which` of its videos played (its id), and the place is in
    that one. That is kept whatever the place: a list of short videos goes on with the one it was at,
    from that one's beginning."""

    def __init__(self, path: Path, clock=time.time):
        self.path, self._clock = path, clock

    def _known(self) -> dict:
        try:
            known = json.loads(self.path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            return {}
        return {source: kept for source, kept in known.items() if isinstance(kept, list) and len(kept) in (3, 4)
                and all(isinstance(n, (int, float)) for n in kept[:3]) and all(isinstance(which, str) for which in kept[3:])
                } if isinstance(known, dict) else {}

    def at(self, source: str) -> float:
        """Seconds into the video to go on from; 0: from its beginning."""
        return float(self._known().get(source, (0.0,))[0])

    def which(self, source: str) -> str:
        """The video of a playlist to go on with; "": the one its link names."""
        return "".join(self._known().get(source, ())[3:])

    def keep(self, source: str, at: float, duration: float, which: str = "") -> None:
        known = self._known()
        worth = duration >= PLACE_LEAST and PLACE_EDGE <= at <= duration - PLACE_EDGE
        if worth or which:
            known[source] = [round(at, 1) if worth else 0.0, round(duration, 1), round(self._clock()), *([which] if which else [])]
        elif known.pop(source, None) is None:
            return                                           # nothing was kept, and nothing is
        known = dict(sorted(known.items(), key=lambda kept: kept[1][2])[-PLACES:])
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_suffix(".tmp")
            fresh.write_text(json.dumps(known, indent=1), encoding="utf8")
            fresh.replace(self.path)
        except OSError:                                      # a disk that is full: the video plays all the same
            pass


_graphs: dict[tuple, tuple] = {}             # (width, height, pixel format, fit) -> ffmpeg's filters for such frames
_graphs_lock = threading.Lock()


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def picture(frame, fit: str = "fill", size: tuple[int, int] = (W, H), box: tuple[int, int, int, int] | None = None) -> Image.Image:
    """A decoded frame as the screen's picture: filling it (the middle of a wider picture) or whole, with bars.
    `size`: another size than the screen's, for a picture that is part of one. `box`: the part of the frame
    that is the video's picture, (left, top, width, height), where the rest of it is black bars (`Bars`):
    that part alone is what fills the screen, or is shown whole.

    Cut and scaled by ffmpeg's filters while it is still YUV, and only the 480 x 640 that are left are
    turned into RGB: 1.3 ms of CPU for a frame of 854 x 480. (Scaling the whole frame up first and
    cutting the picture out of that took 6 to 9.)"""
    import av

    W, H = size                                  # noqa: N806  (the size asked for, under the names used below)
    key = (frame.width, frame.height, frame.format.name, fit, size, box)
    with _graphs_lock:
        if key not in _graphs:
            if len(_graphs) > 8:
                _graphs.clear()
                filters.dropped()                # or they stay, 0.7 MB each, until Python's collector comes by
            graph = av.filter.Graph()
            graph.threads = 1                    # ffmpeg would give each of these a thread for every core and keep
                                                 # them: 210 idle threads after seven sizes of video on a PC with 32
            source = graph.add_buffer(width=frame.width, height=frame.height, format=frame.format,
                                      time_base=frame.time_base or Fraction(1, 1000))
            left, top, wide, tall = box or (0, 0, frame.width, frame.height)
            if fit == "fill":
                scale = max(W / wide, H / tall)
                w, h = min(wide, _even(W / scale)), min(tall, _even(H / scale))
                steps = [("crop", f"{w}:{h}:{left + (wide - w) // 2}:{top + (tall - h) // 2}"),
                         ("scale", f"{W}:{H}:flags=bilinear")]
            else:
                scale = min(W / wide, H / tall)
                steps = [("crop", f"{wide}:{tall}:{left}:{top}")] if box else []
                steps += [("scale", f"{min(W, _even(wide * scale))}:{min(H, _even(tall * scale))}:flags=bilinear"),
                          ("pad", f"{W}:{H}:(ow-iw)/2:(oh-ih)/2:black")]
            last = source
            for name, arguments in steps + [("buffersink", None)]:
                step = graph.add(name, arguments)
                last.link_to(step)
                last = step
            graph.configure()
            _graphs[key] = (graph,)
        graph = _graphs[key][0]
        graph.push(frame)
        return _image(graph.pull())


def _image(frame) -> Image.Image:
    """A frame as a picture in RGB, made by the thread that asks and by no other. Left to itself PyAV (19.0.2)
    has ffmpeg do it with threads of its own, 15 of them on a PC with 32 cores, and keeps a set of those for
    every Python thread that ever asked, for as long as that thread lives. Pictures are asked for from
    asyncio's pool of 32 threads: that came to 480 threads, 450 of them made in the three seconds after a
    video began and all of them there until the app was closed, for a picture that is the same to the last
    bit and made no sooner (#84)."""
    try:
        return frame.to_image(threads=1)
    except TypeError:                            # a PyAV that cannot be told
        return frame.to_image()


# The black bars that are part of a video's own picture (Bars)
BLACK = 24                  # brightness (of 255) up to which a pixel is black: a bar is 16 in most videos and 0 in some,
                            # with a little noise from the compression. (What ffmpeg's cropdetect takes too. A plain
                            # blue is no brighter than 32 until it is two thirds of the way up: not 32, then.)
LIT = 2                     # a row or a column with this much light in it (of 255: 0.6 % of its pixels) is not bar
WIDE = 0.5                  # ... and with light over this much of the picture's width or height it is picture for sure
BARS_EVERY = 0.25           # seconds between two looks at a video's frames
BARS_FIRST = 0.5            # seconds for which the looks must agree before bars are cut off
BARS_QUIET = 6.0            # seconds for which bars must have been black before they are cut off: a video that begins
                            # with a picture over the whole frame and goes on in a wide format
BARS_QUIET_AFTER = 30.0     # ... and once something has shown in bars that were cut off (a film's subtitles)
BARS_MOST = 0.375           # of the frame's width or height: the most a bar is taken to be. (An upright video in a
                            # wide frame has 34 % at each side; a line of words on black is not a picture with bars.)
BARS_SLACK = 2              # light this many pixels into a bar is the bar's edge, not something in it
_LIT = [0] * (BLACK + 1) + [255] * (255 - BLACK)


def _brightness(frame) -> Image.Image:
    """How bright the frame is, pixel by pixel ("L"). For the usual kinds of frame that is their first
    plane as it is, and nothing is copied."""
    form = frame.format
    first = form.components[0]
    if form.is_rgb or first.bits != 8 or first.plane != 0 or not (form.is_planar or len(form.components) == 1):
        try:
            frame = frame.reformat(format="gray", threads=1)         # (one thread: see `_image`)
        except TypeError:
            frame = frame.reformat(format="gray")
    plane = frame.planes[0]
    return Image.frombuffer("L", (frame.width, frame.height), plane, "raw", "L", plane.line_size, 1)


def lit(frame) -> tuple | None:
    """Where a frame has light: the rows and columns at its four edges that have none (left, top, right,
    bottom), and after those how far in from each edge the first row or column is that has light over
    half of the lit part's width or height: at a picture's edge that is the same row, and in a dark
    scene, or with words on black, it is not. None: a frame with no light in it."""
    width, height = frame.width, frame.height
    mask = _brightness(frame).point(_LIT)
    rows, columns = mask.reduce((width, 1)).tobytes(), mask.reduce((1, height)).tobytes()

    def dark(line) -> int | None:                # how many at the beginning have no light
        return next((i for i, light in enumerate(line) if light >= LIT), None)

    left, top = dark(columns), dark(rows)
    if left is None or top is None:
        return None
    right, bottom = dark(reversed(columns)), dark(reversed(rows))

    def wide(line, begin: int, end: int, across: int, whole: int) -> int:
        least = 255 * WIDE * across / whole
        return next((i for i in range(begin, len(line) - end) if line[i] >= least), len(line))

    wide_rows, wide_columns = width - left - right, height - top - bottom
    return (left, top, right, bottom,
            wide(columns, left, right, wide_columns, height), wide(rows, top, bottom, wide_rows, width),
            wide(columns[::-1], right, left, wide_columns, height), wide(rows[::-1], bottom, top, wide_rows, width))


class Bars:
    """The black bars that are part of a video's own picture, found while it plays: a film in a wide
    format has them above and below, an upright or an old video at its sides. `box(frame)` is the part of
    the frame that is picture, for `picture()`; None while it is all of it.

    It looks at a frame four times a second (`lit`). Bars are what has been black at two opposite edges,
    as much at one as at the other, in every look of the last six seconds, with a picture that begins as
    a straight line at both: its first row has light over half its width in one of the looks. So a dark
    scene makes no bars and takes none away, and neither does a night sky over a lit street. They are
    cut off half a second after the first look when the video begins with them, and six seconds after a
    picture that filled the frame (a studio's sign before a film).

    Something that shows in bars which were cut off (subtitles, a scene in another format, a picture
    that fills the frame after all) gives the frame back at the next look, as far as it has light: what
    is left of the bars is what that look leaves black. After that the bars must be black for half a
    minute before more is cut off again, so a film with subtitles in its bars keeps them.

    Where a bar ends is not the same row in every scene (a dark one has its first lit row further in),
    and a picture that moved by two rows every time would twitch: light a row or two into a bar is taken
    for its edge, and the bars only become larger by more than a hundredth of the frame."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._size: tuple[int, int] | None = None
        self._start()

    def _start(self) -> None:
        self._looks: deque = deque()             # (when, what `lit` said)
        self._cut = [0, 0]                       # pixels that are bar at each side: left and right, top and bottom
        self._quiet = BARS_QUIET
        self._looked = self._moved = float("-inf")

    def box(self, frame) -> tuple[int, int, int, int] | None:
        """The frame's picture without its bars: (left, top, width, height). The frame is looked at when
        it is time for that."""
        size, now = (frame.width, frame.height), self._clock()
        if size != self._size:                   # another video, or the same in another size
            self._size = size
            self._start()
        if now - self._looked >= BARS_EVERY:
            self._looked = now
            look = lit(frame)
            if look is not None:
                self._note(now, look)
        across, down = self._cut
        return (across, down, size[0] - 2 * across, size[1] - 2 * down) if across or down else None

    def _edge(self, axis: int) -> int:
        """Pixels within which a picture begins where its bar ends; and what counts as more or less of a bar."""
        return max(3, self._size[axis] // 100)

    def _sure(self, look) -> list[int]:
        """The bars one look (or the least of several) shows: their size in pixels at the left and right,
        and at the top and bottom, in even numbers; 0 where there are none."""
        cut = []
        for axis in (0, 1):
            bar = min(look[axis], look[axis + 2])
            if bar > BARS_MOST * self._size[axis]:           # what is lit is too small to be a video's picture: words
                return [0, 0]                                # on black, a sign. Nothing about it is believed
            cut.append(bar + bar % 2 if max(look[axis + 4], look[axis + 6]) <= bar + self._edge(axis) else 0)
        return cut

    def _note(self, now: float, look: tuple) -> None:
        for axis in (0, 1):
            cut, edge, seen = self._cut[axis], self._edge(axis), min(look[axis], look[axis + 2])
            if seen < cut - BARS_SLACK:          # light where bars were cut off: they end where it begins
                self._cut[axis] = seen + seen % 2 if seen > edge else 0
                if seen < cut - edge:            # (and it is not their edge in another scene)
                    self._quiet = BARS_QUIET_AFTER
        looks = self._looks
        while looks and now - looks[0][0] > self._quiet:
            looks.popleft()
        least = [min(values) for values in zip(*(seen for _, seen in looks))] if looks else None
        if least is None or any(look[side] < least[side] - BARS_SLACK for side in range(4)):
            self._moved = now                    # this look has less bar than those before it: not settled yet
        looks.append((now, look))
        if now - self._moved < BARS_FIRST:
            return
        sure = self._sure([min(values) for values in zip(*(seen for _, seen in looks))])
        for axis in (0, 1):
            if sure[axis] > self._cut[axis] + self._edge(axis):
                self._cut[axis] = sure[axis]


def brief(error: Exception) -> str:
    """An error as one short line for the window."""
    text = str(error).strip() or type(error).__name__
    if "not a bot" in text:                      # "Sign in to confirm you're not a bot. This helps protect ..."
        return BOT
    if "403 Forbidden" in text and "googlevideo.com" in text:        # (what opening a stream of YouTube's says then,
        return REFUSED                                               # with the stream's address after it)
    for start in ("ERROR: ", "[youtube] "):
        text = text.removeprefix(start)
    return text.splitlines()[0][:140]


class Player:
    """Reads a video in a thread of its own and keeps the frame that belongs on screen now.

    `ask()` whenever a frame is wanted (it starts the reading, and keeps it going); `latest()` is the
    newest frame and its number. `state`: "idle", "opening", "playing" or "failed" (then `error` says why,
    and `failures` how many times in a row: it is tried again after RETRY, twice as long after each one).

    By itself it plays one video over and over. For a list of them: `resolve` is asked where the video
    is every time one is opened, so it can name another; `on_end` is called at a video's end and
    `on_error` when one would not play, before the next is opened; `skip()` opens the next at once.
    (`on_error` is for short videos: with it a stream that breaks off is the end of that video, and
    without it the video goes on where it was.)

    Sound: `set_sound(True)` and the video's sound is played (`speaker` makes what plays it, see
    sound.py), as loud as `volume` says. The picture then goes by what is being heard. `silent` says
    why there is none when there should be.

    `follow`: something outside that says which moment of the video belongs on screen now (music that
    plays elsewhere, and the video is its picture). The picture goes by it as it goes by its own sound:
    frames that are behind are left out, frames that are ahead wait. `seek()` for a jump too large for
    that.

    `pause(True)`: picture and sound stand where they are, until `pause(False)`. A video opened while
    paused (after a `seek`) shows the frame it starts with and stands there."""

    def __init__(self, source: str, resolve=resolve, clock=time.monotonic, on_end=None, on_error=None, speaker=Speaker,
                 follow=None):
        self.source, self._resolve, self._clock = source, resolve, clock
        self._follow, self._seek = follow, None
        self._on_end, self._on_error, self._skipped = on_end, on_error, False
        self.title, self.duration, self.position = "", 0.0, 0.0
        self.rate = 0.0                          # pictures a second the video has; 0 while that is not known
        self.state, self.error = "idle", ""
        self.link_failed = False                 # the error is the site's, not the stream's: see LinkError
        self.failures = 0                        # openings in a row that failed, since the last frame shown
        self.opened = 0                         # times the video was opened: 1, and one more for every new start
        self._frame, self._seq = None, 0
        self._asked = float("-inf")
        self._resume = 0.0                       # seconds into the video to go on from
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.sound, self.silent = False, ""
        self._make_speaker, self._speaker, self._volume = speaker, None, 1.0
        self._again = False                      # open the video anew where it is (its sound was switched on or off)
        self.paused = False

    def ask(self) -> None:
        with self._lock:
            self._asked = self._clock()
            if self._speaker is not None and self._speaker.paused and not self.paused:
                self._speaker.resume()
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="video", daemon=True)
                self._thread.start()

    def stop(self) -> None:
        self._asked = float("-inf")
        self._hush()

    def skip(self) -> None:
        """Leave the video that is playing and open what `resolve` names now, from its beginning."""
        self._skipped = True
        self._hush()

    def restart(self) -> None:
        """For `resolve` to call while it is asked: what it names now is another video than the one that
        was to go on, and plays from its beginning."""
        self._resume = 0.0

    def seek(self, at: float) -> None:
        """Go on from another place in the video. It is opened anew there: a second or two."""
        self._seek, self._again = max(0.0, at), True

    def pause(self, on: bool) -> None:
        """Hold the video where it is, picture and sound, or let it go on."""
        self.paused = on
        speaker = self._speaker
        if on and speaker is not None:
            speaker.pause()

    def set_sound(self, on: bool) -> None:
        """With sound or without. A video that is playing is opened anew for it, where it is."""
        if on != self.sound:
            self.sound, self._again = on, True

    @property
    def volume(self) -> float:
        return self._volume

    @volume.setter
    def volume(self, volume: float) -> None:
        self._volume = volume
        speaker = self._speaker
        if speaker is not None:
            speaker.volume = volume

    def latest(self):
        return self._seq, self._frame

    def _wanted(self) -> bool:
        return self._clock() - self._asked < IDLE

    def _over(self) -> bool:
        """The video that is being read is not to be played any further."""
        return not self._wanted() or self._skipped or self._again

    def _hush(self) -> None:
        speaker = self._speaker
        if speaker is not None:
            speaker.reset()

    def _run(self) -> None:
        import av

        try:
            while self._wanted():
                wait = RETRY
                try:
                    self.state = "opening"
                    if self._skipped:
                        self._skipped, self._resume = False, 0.0
                    self._again = False
                    if self._seek is not None:
                        self._resume, self._seek = self._seek, None
                    address, options, title, *more = self._resolve(self.source)
                    self.title = title or self.title
                    try:
                        with av.open(address, options=options, timeout=OPEN_TIMEOUT) as container:
                            self.opened += 1
                            if self._play(container, address, options, more[0] if more else None):
                                self._resume = 0.0           # its end: from the beginning again, or the next one
                                if self._on_end:
                                    self._on_end()
                    except Exception:                        # noqa: BLE001
                        if self._on_error:                   # this one will not play: on to the next
                            self._on_error()
                            self._resume, wait = 0.0, RETRY_NEXT
                        raise
                except Exception as e:                       # noqa: BLE001  (whatever a site or a file can do wrong)
                    forget = getattr(self._resolve, "forget", None)
                    if forget is not None:                   # an address that was kept may be what is wrong (Kept)
                        forget()
                    self.state, self.error, self.link_failed = "failed", brief(e), isinstance(e, LinkError)
                    self.failures += 1
                    until = self._clock() + min(RETRY_MOST, wait * 2 ** (self.failures - 1))
                    while self._wanted() and not self._skipped and self._clock() < until:
                        time.sleep(0.05)
        finally:
            speaker, self._speaker = self._speaker, None
            if speaker is not None:
                speaker.close()
            self.state = "idle"

    def _speaker_now(self):
        """What plays the sound, opened when it is first wanted. None: this video plays without."""
        if not self.sound or self._make_speaker is None:
            speaker, self._speaker = self._speaker, None
            if speaker is not None:                          # no longer wanted: Windows gets it back
                speaker.close()
            return None
        if self._speaker is None or self._speaker.broken:
            if self._speaker is not None:                    # its device failed (headphones pulled out): a new one
                self._speaker.close()
            try:
                self._speaker = self._make_speaker()
            except OSError as e:                             # a PC with nothing to play sound on
                self._speaker, self.silent = None, brief(e)
                return None
        self._speaker.reset()
        self._speaker.volume = self._volume
        return self._speaker

    def _feed(self, address: str, options: dict, start: float, speaker, epoch: int, feeding: list) -> None:
        """Thread: read the sound from an address of its own and hand it to the speaker, a little ahead of
        what is heard. Ends with the video (the speaker is reset then, which ends this `epoch`)."""
        import av

        try:
            with av.open(address, options=options, timeout=OPEN_TIMEOUT) as container:
                if not container.streams.audio:
                    self.silent = "this video has no sound"
                    return
                if start > 1.0:
                    container.seek(int(start * 1_000_000))
                voice = _Voice(speaker, epoch, start)
                for frame in container.decode(container.streams.audio[0]):
                    if not voice.say(frame):
                        return
                    while speaker.ahead() > SOUND_AHEAD and speaker.epoch == epoch:
                        time.sleep(0.02)
                voice.say(None)
        except Exception as e:                               # noqa: BLE001
            self.silent = brief(e)
        finally:
            feeding.clear()

    def _play(self, container, address: str, options: dict, sound_address: str | None) -> bool:
        """Play from where we were. True at the video's end, False when nobody wants frames any more or
        another video was asked for."""
        import av

        video = container.streams.video[0]
        video.thread_type = "AUTO"
        video.thread_count = DECODERS
        self.duration = float(container.duration or 0) / 1_000_000
        self.rate = float(video.average_rate or 0)
        start = self._resume
        speaker, voice, feeding = self._speaker_now(), None, []
        streams = [video]
        if speaker is not None:
            self.silent = ""
            if sound_address is None and not container.streams.audio:
                self.silent, speaker = "this video has no sound", None
            elif sound_address is None and not read_twice(address):
                # the sound is in the same stream as the picture and is read with it: to have enough of it
                # ready, the reading runs ahead of the picture, and the frames wait in `pending`
                voice = _Voice(speaker, speaker.epoch, start)
                streams.append(container.streams.audio[0])
            else:                                            # an address of its own, or the same file once more
                feeding.append(threading.Thread(target=self._feed, name="video sound", daemon=True, args=(
                    sound_address or address, options if sound_address else {}, start, speaker, speaker.epoch, feeding)))
                feeding[0].start()
        if start > 1.0:
            container.seek(int(start * 1_000_000))           # lands on the key frame before; the frames up to
        pending: deque = deque()                             # `start` are decoded and not shown
        room = max(4, min(PENDING, PENDING_BYTES // max(1, video.width * video.height * 3 // 2)))
        base, began, shown = None, self._clock(), False

        def show(frame) -> None:
            nonlocal shown
            self._frame, self._seq, shown = frame, self._seq + 1, True
            self.position = self._resume = frame.time
            self.state, self.error, self.failures = "playing", "", 0

        def present(final: bool) -> bool:
            """Show the frames that are due. True: read on; False: this video is over for us."""
            nonlocal base
            while pending:
                if self._over():
                    return False
                if self.paused:
                    if speaker is not None and not speaker.paused:
                        speaker.pause()
                    if not shown:                            # opened while paused: the place it is at, and no further
                        show(pending[0])
                    base = None                              # (the picture's clock is set anew when it goes on)
                    time.sleep(0.02)
                    continue
                now, at = self._clock(), pending[0].time
                if speaker is not None and now - self._asked > HUSH:
                    speaker.pause()                          # nobody is looking: the sound waits, and with it the picture
                heard = speaker.position() if speaker is not None else None
                if heard is None and self._follow is not None:
                    heard = self._follow()                   # what is heard elsewhere
                if heard is not None:
                    base = (now, heard + LEAD)
                elif base is None:
                    if (voice is not None or feeding) and now - began < SOUND_WAIT:
                        # the sound has not begun yet: the picture waits for it, so that they start together
                        if not shown:
                            show(pending[0])
                        if voice is not None and not final and len(pending) < room:
                            return True
                        time.sleep(0.01)
                        continue
                    base = (now, at)
                wait = at - (base[1] + now - base[0])        # seconds until the frame is due
                if wait > 0:
                    if voice is not None and not final and len(pending) < room and speaker.ahead() < SOUND_AHEAD:
                        return True                          # time to read more of the sound
                    time.sleep(min(wait, 0.05))
                    continue
                if wait < -BEHIND:
                    if heard is None:
                        base = (now, at)                     # the reading could not keep up: the clock is set anew
                    else:                                    # behind the sound: leave out what is no longer due
                        while len(pending) > 1 and pending[1].time <= base[1]:
                            pending.popleft()
                show(pending.popleft())
            return True

        try:
            for frame in container.decode(*streams):
                if self._over():
                    return False
                if isinstance(frame, av.AudioFrame):
                    voice.say(frame)
                    continue
                at = frame.time
                if at is None or at < start - 0.05:
                    continue
                pending.append(frame)
                if not present(final=False):
                    return False
            if voice is not None:
                voice.say(None)
            if not present(final=True):
                return False
            until = self._clock() + 2.0                      # the last of the sound
            while speaker is not None and speaker.ahead() > 0.02 and not self._over() and self._clock() < until:
                time.sleep(0.02)
            return True
        finally:
            if speaker is not None:
                speaker.reset()


class _Voice:
    """Decoded sound on its way to the speaker: brought to the speaker's form, each piece with its time."""

    def __init__(self, speaker, epoch: int, start: float):
        import av

        self._speaker, self._epoch, self._start = speaker, epoch, start
        self._form = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
        self._at: float | None = None            # the time the next piece belongs to

    def say(self, frame) -> bool:
        """Hand a frame of sound over (None: what the resampler still holds). False: nobody listens any more."""
        if frame is not None:
            if frame.time is None or frame.time < self._start - 0.05:
                return self._speaker.epoch == self._epoch
            if self._at is None or abs(frame.time - self._at) > 0.1:
                self._at = frame.time            # the beginning, or a gap in the sound
        if self._at is None:
            return self._speaker.epoch == self._epoch
        for piece in self._form.resample(frame):
            data = bytes(piece.planes[0])[:piece.samples * FRAME]
            if not self._speaker.write(data, self._at, self._epoch):
                return False
            self._at += piece.samples / RATE
        return True


SOUND = Setting("sound", "Sound", "choice", "0", SOUND_LEVELS, live=True,
                hint="From the PC's speakers, in time with the picture, while the mode is on the cooler. How loud is "
                     "deephack's own volume in Windows: the rest of the PC stays as loud as it is.")
MUTE_KEY = Setting("mute_key", "Key to mute", "shortcut", "", action="mute",
                   hint="Sound off and on again, whatever window is in front. The Mute button does the same.")
PAUSE_KEY = Setting("pause_key", "Key to pause", "shortcut", "", action="pause",
                    hint="Holds the video and lets it go on, whatever window is in front. Empty: no key.")
BACK_KEY = Setting("back_key", "Key for ten seconds back", "shortcut", "", action="back")
FORWARD_KEY = Setting("forward_key", "Key for ten seconds forward", "shortcut", "", action="forward")


class Video(Mode):
    id = "video"
    title = "Video"
    description = "Plays YouTube or a video file"
    glyph = ""
    quality = QUALITY
    needs_direct = True
    actions = (("back", "−10 s"), ("forward", "+10 s"), ("pause", "Pause"), ("mute", "Mute"),
               ("previous", "Previous"), ("next", "Next"))
    settings = (
        Setting("source", "Video", "file", "", placeholder="https://www.youtube.com/watch?v=…",
                hint="A YouTube link, to a video or to a playlist (most other video sites work too), or a video file on "
                     "this PC. It is read as it plays, not downloaded, and starts again at its end."),
        Setting("list", "A link to a playlist", "choice", "all",
                (("all", "Plays all its videos"), ("one", "Plays the one video, over and over")),
                hint="All of them: one after the other from the video the link is to, and the first again after the "
                     "last. Previous and Next go through them. A link YouTube made while you watched something in a "
                     "playlist, or in one of its mixes, is such a link too."),
        Setting("fit", "Picture", "choice", "fill", (("fill", "Fill the screen"), ("fit", "The whole picture, with bars")),
                hint="A wide picture fills the screen with its middle."),
        Setting("bars", "Black bars in the video", "choice", "cut", (("cut", "Cut them off"), ("keep", "Leave them")), live=True,
                hint="Some videos have black bars as part of their picture: above and below a film in a wide format, at "
                     "the sides of an upright one. They are found as the video plays, and what is between them fills the "
                     "screen (or is shown whole). When something shows in them, subtitles for one, they are back."),
        SOUND, PAUSE_KEY, BACK_KEY, FORWARD_KEY, MUTE_KEY,
        Setting("next_key", "Key for the next video", "shortcut", "", action="next",
                hint="Of a playlist, whatever window is in front. Empty: no key."),
        Setting("previous_key", "Key for the one before", "shortcut", "", action="previous",
                hint="Where there is no playlist: for the video's beginning."),
    )
    keeps_place = True                          # a video goes on where it was when it was last played (Places)

    def __init__(self, values: dict | None = None, player=Player):
        super().__init__(values)
        self._make_player = player
        self._player: Player | None = None
        self._places = Places(config_dir() / PLACES_NAME) if self.keeps_place else None
        self._list: Playlist | None = None       # the playlist the link is to, when its videos are all to play
        self._sent: tuple[Entry, int] | None = None      # the video of it the player was last sent to, and the number
                                                         # of the frame that was up then: what came since is that video's
        self._passed = 0                         # the failures in a row at which the list was last stepped on (STUCK)
        self._look_ahead = None                  # asks where the list's next video is, before this one ends (AHEAD)
        self._ahead: tuple | None = None         # ... what was asked so (the link and how), when, the answer (None: not
                                                 # there yet, or it would not say), and the thread that is asking
        self._bars = Bars()                      # the black bars the video has in its picture, as far as they are known
        self._noted = (0.0, 0.0)                 # when the video's place was last written down, and what it was
        self._noted_of = ""                      # ... and of which video of a playlist
        self._shown = 0                          # number of the frame handed over last
        self._still = False                      # the one picture for a cooler that cannot be drawn on has been made
        self._said: tuple[str, str] | None = None    # why it would not play, as the cooler was last shown it
        self._muted = False                      # by the Mute button or key: until it is pressed again
        self._paused = False                     # by the Pause button or key: until it is pressed again
        self._peek: tuple[int, float] | None = None      # sent to another place while paused: the frame that was up
                                                         # then, and until when the player is asked for the new one

    def _source(self) -> str:
        """What to play; nothing: the mode says what it wants instead."""
        source = self.values["source"].strip().strip('"')
        if not source:
            self.status, self.placeholder = "No video chosen", ("Video", "Paste a YouTube link or choose a file")
        return source

    def _new_player(self, source: str) -> Player:
        lines = LINES.get(self.values["fit"], 720)

        def how() -> tuple:
            return lines, bool(self._player and self._player.sound)

        kept = Kept(lambda *asked: resolve(*asked), how)
        if self.values.get("list") == "one" or not named(source)[0]:
            return self._make_player(source, kept)
        playlist = self._list = Playlist(source, self._places.which(source) if self._places is not None else "")

        def ahead() -> None:
            """Ask where the list's next video is, by a thread of its own, so that it is known when this
            one ends. Once for a video: one that would not say is asked again when its turn comes, and
            what is wrong with it is said then."""
            sent, now = self._sent, time.monotonic()
            entry = playlist.following(sent[0].id) if sent is not None else None
            asked = (entry.link, *how()) if entry is not None else None
            last = self._ahead
            if asked is None or (last is not None and last[0] == asked and now - last[1] < ADDRESS_GOOD / 2):
                return

            def ask() -> None:
                try:
                    answer = resolve(*asked)
                except LinkError as error:       # (kept too: that a video is not there need not be asked twice)
                    answer = error
                except Exception:                # noqa: BLE001  (whatever else can go wrong)
                    return
                if self._ahead is not None and self._ahead[0] == asked:
                    self._ahead = (asked, time.monotonic(), answer, None)

            thread = threading.Thread(target=ask, name="video ahead", daemon=True)
            self._ahead = (asked, now, None, thread)
            thread.start()

        def asked_ahead(link: str) -> None:
            """Hand `kept` what was asked ahead for this video, if it was, after waiting for an asking that
            is on its way. Raises what that asking was told of a video that is not there."""
            last, asked = self._ahead, (link, *how())
            if last is None or last[0] != asked:
                return
            if last[3] is not None:
                last[3].join(AHEAD_WAIT)
                last = self._ahead
            if last is None or last[0] != asked or last[2] is None:
                return
            self._ahead = None                   # (used once: what goes wrong with it after this is asked about anew)
            if not isinstance(last[2], LinkError):
                kept.give(asked, last[1], last[2])
            elif GONE.search(str(last[2])) and time.monotonic() - last[1] < AHEAD + AHEAD_WAIT:
                raise last[2]

        def where(_source: str) -> tuple:
            """Where the video is that the playlist is at. One that is not there is passed over."""
            for _ in range(GONE_MOST):
                entry, player = playlist.current(), self._player
                if self._sent is None or self._sent[0].id != entry.id:
                    self._sent = (entry, player.latest()[0] if player is not None else 0)
                try:
                    asked_ahead(entry.link)
                    return kept(entry.link)
                except LinkError as error:
                    if not GONE.search(str(error)) or not playlist.step(+1):
                        raise
                    gone = error
                    if player is not None:
                        player.restart()         # (a place that was kept was in the one that is gone)
            raise gone

        where.forget = kept.forget
        self._look_ahead = ahead
        return self._make_player(source, where, on_end=lambda: playlist.step(+1))

    def _level(self) -> float:
        """How loud, 0 to 1, as the setting says. 0: no sound is wanted."""
        try:
            return min(100, max(0, int(self.values.get("sound") or 0))) / 100
        except ValueError:
            return 0.0

    def _sound_note(self) -> str:
        """What the status line says about the sound, when there is something to say."""
        player, level = self._player, self._level()
        if player is None or not level or not player.sound:
            return ""
        if player.silent:
            return f" · no sound ({player.silent})"
        return " · muted" if self._muted else ""

    def _pause(self, on: bool) -> None:
        self._paused, self._peek = on, None
        if self._player is not None:
            self._player.pause(on)

    def act(self, action: str) -> None:
        player = self._player
        if action == "mute":
            self._muted = not self._muted
            if player is not None:
                player.volume = 0.0 if self._muted else self._level()
        elif action == "pause":
            self._pause(not self._paused)
        elif action in ("next", "previous") and self._list is not None and self._list.step(+1 if action == "next" else -1):
            self._pause(False)                   # another video plays, also when the last one was paused
            if player is not None:
                player.skip()
        elif action in ("back", "forward", "previous") and player is not None and player.latest()[1] is not None:
            # (Previous with no playlist, or none yet: the video's beginning. Next is nothing then.)
            at = 0.0 if action == "previous" else player.position + (JUMP if action == "forward" else -JUMP)
            if player.duration:
                at = min(at, max(0.0, player.duration - 1.0))
            player.seek(at)
            if self._paused:                     # it stays paused, at the other place: the player is asked for that
                self._peek = (player.latest()[0], time.monotonic() + PEEK)       # one frame, and then left alone again

    def _name(self, source: str) -> str:
        return self._player.title or ("Video" if "://" in source else Path(source).stem)

    def _note_place(self) -> None:
        """Write down where the video is, for the next time it is played. Not before it has shown a
        picture: until then it is nowhere, and what was kept for it stands."""
        player = self._player
        if self._places is None or player is None or player.latest()[1] is None:
            return
        at, which = player.position, ""
        if self._list is not None and self._sent is not None:
            entry, since = self._sent
            which = entry.id
            if player.latest()[0] <= since:      # it has not shown a picture of that one yet: the place is the last one's
                at = 0.0
        if at != self._noted[1] or which != self._noted_of:      # (a paused video is written down once)
            self._places.keep(player.source, at, player.duration, *((which,) if which else ()))
        self._noted, self._noted_of = (time.monotonic(), at), which

    def _picture(self, frame) -> Image.Image:
        """A frame as the screen's picture, without the black bars that are part of it where that is wanted."""
        box = self._bars.box(frame) if self.values.get("bars") == "cut" else None
        return picture(frame, self.values["fit"], box=box)

    async def frame(self) -> Image.Image | None:
        source = self._source()
        self.tick = TICK if self.direct else None
        if not source:
            return None
        if self._player is None:
            self._player = self._new_player(source)
            at = self._places.at(source) if self._places is not None else 0.0
            if at:                               # where it was when the app was closed, or another video chosen
                self._player.seek(at)
            self._noted = (time.monotonic(), at)
        player = self._player
        if time.monotonic() - self._noted[0] >= PLACE_EVERY:
            await asyncio.to_thread(self._note_place)
        if not self.direct and self._still:
            return None
        level = self._level()
        player.set_sound(bool(level) and self.direct and self.audible)
        player.volume = 0.0 if self._muted else level
        player.pause(self._paused)
        seq, frame = player.latest()
        if self._peek is not None and (seq != self._peek[0] or time.monotonic() > self._peek[1]):
            self._peek = None
        if (self._look_ahead is not None and player.state == "playing" and frame is not None
                and 0 < player.duration - player.position < AHEAD):
            self._look_ahead()                   # its end is near: where the next one is gets asked now
        if player.failures < STUCK:
            self._passed = 0
        elif self._list is not None and player.state == "failed" and not player.link_failed and player.failures != self._passed:
            self._passed = player.failures       # the site hands this video out and it will not play: the next one
            if self._list.step(+1):              # (once for every failure from here on)
                player.skip()
        if not self._paused or self._peek is not None or frame is None or not self.direct:
            player.ask()                         # (paused: it is not asked, and closes its stream after a while)
        name = self._name(source)
        if player.state == "failed" and (frame is None or seq == self._shown):
            if player.error == BOT:
                hint = ". Is your browser signed in to YouTube?" if ytdlp.login() else ". Settings can sign in with your browser"
            elif player.error == REFUSED:        # (with the login on it was asked for with it, and refused all the same)
                hint = ". Is your browser signed in to YouTube?" if ytdlp.login() else ". Signing in with your browser may help: Settings"
            elif player.link_failed and player.error != ytdlp.NEEDS_RUNTIME:
                hint = ". If links have stopped working: Settings, YouTube links, Update now"
            else:
                hint = ""
            self.status, self.placeholder = f"Cannot play it: {player.error}", (name, f"Cannot play it: {player.error}{hint}")
            if self.direct and player.failures >= SAID_AFTER and self._said != self.placeholder:
                self._said = self.placeholder    # the cooler says it too, once, in place of a picture that stood still
                return message(*self.placeholder)
            return None
        if frame is None:
            self.status, self.placeholder = f"Opening {name}…", (name, "Opening…")
            return None
        if not self.direct:                      # one picture, stored once: that firmware cannot be drawn on
            self._still = True
            player.stop()
            self.status = "One picture: playing it needs direct drawing"
            return await asyncio.to_thread(self._picture, frame)
        self._still = False
        length = f" of {clock_text(player.duration)}" if player.duration else ""
        number = self._list.number() if self._list is not None else None
        listed = " · video {} of {}".format(*number) if number else ""
        self.status = (f"{name} · {clock_text(player.position)}{length}{listed}{' · paused' if self._paused else ''}"
                       f"{self._sound_note()}")
        if seq == self._shown:
            return None
        self._shown, self._said = seq, None
        self.quality = quality_for(self.quality, self.sent_bytes, player.rate, self.fast, self.turn)
        return await asyncio.to_thread(self._picture, frame)

    async def close(self) -> None:
        if self._player is not None:
            self._note_place()                   # (the engine closes the modes when the app is closed)
            self._player.stop()
