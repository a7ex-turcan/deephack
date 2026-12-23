"""yt-dlp, the program that finds the stream behind a YouTube link, and a newer one when there is one.

YouTube changes how its videos are handed out several times a year. yt-dlp follows within days, but a
deephack that was installed once carries the yt-dlp of that day: its links stop playing at some point.
So deephack can fetch the newest yt-dlp itself (it is plain Python, one file of 3 MB from PyPI), keep
it in its settings folder and use it instead of its own.

- **Only when asked.** "Update now" in the app's Settings, or the switch there ("Keep it current"):
  with that on it is looked for at most once a day, and once more when a link will not open. The switch
  is off unless somebody turns it on: this is code from the net that deephack then runs.
- **Checked.** What was downloaded must have the size and the SHA-256 that PyPI names for it. That
  guards against a broken download, not against a bad release of yt-dlp: it is trusted as much as the
  one deephack came with, which is from the same place.
- **Thrown away when it does not work.** A copy that will not load, or that is not the version it says
  it is, is deleted and deephack's own is used. So is a copy fetched by another deephack than this
  one: a new deephack brings a new yt-dlp.

A fetched copy can still fail in the packaged app where it works from source: that app carries only the
parts of Python's own library that something in it uses, and a later yt-dlp may want one more. It is
thrown away then like any copy that does not load, and `state.json` in its folder says why ("dropped").

**YouTube's own JavaScript** (issue #52). YouTube hands its videos out through several player programs.
yt-dlp reaches one of them without running any JavaScript, and that is how every link played until now;
yt-dlp calls it deprecated ("YouTube extraction without a JS runtime"). The others give their streams
only to somebody who has worked out a puzzle that is set in the player's JavaScript, for which yt-dlp
needs a program to run JavaScript in (deno by choice, Node 22 or later as well) and its own solver
scripts. Tried on 4 Dec 2026: with deno or Node, yt-dlp 2026.11.23 had a video from two player programs,
61 formats where there were 53, in 2.3 to 3.0 s where it took 1.1 to 1.3; with yt-dlp 2026.10.26 the
puzzle was not solved (YouTube's player had changed since) and the video came the old way, with nothing
said. So a runtime is a second way in, as good as the yt-dlp next to it is new.

The second way has a price besides its second. Its streams are not to be read at once where a video has
an advertisement in front: for as long as that would play, their addresses answer 403 (yt-dlp's
`available_at`; five seconds and more). The first version of this asked with the runtime whenever there
was one, yt-dlp then picked those streams, and such a video never opened: asked, opened, 403, asked
again. Found the same evening, with a video of two hours.

- `extract()` is how a link is asked for. The way without JavaScript first, as it always was; when that
  fails for a YouTube link and there is a runtime, once more with it. A link that needed the runtime is
  asked for with it first for an hour, and every link is once three in a row needed it.
- `wait_until_ready()` before a stream is opened: until it may be read.
- `asking()` is what a question to yt-dlp starts from. With the runtime it names those yt-dlp may use
  (deephack's own deno if it has fetched one, a deno this PC has, a Node this PC has: yt-dlp looks for
  them and takes what is new enough) and lets yt-dlp fetch its solver script from its own project on
  GitHub (checked there against the hash that yt-dlp carries for it). Without, it names none, so that
  a deno on the PC is not used either. Both ways it gives yt-dlp a folder in deephack's settings to
  keep that script and what it has worked out of a player in.
- **deno, when asked.** `get_deno()` behind the button in Settings: from PyPI, where deno's makers put it
  as a package of Python's and yt-dlp names it as the one to install (42 MB for Windows; MIT). Checked as
  yt-dlp is, by the size and SHA-256 that PyPI names, unpacked to the one program, and run once for its
  version before it is kept. deephack fetches none by itself: links play without it today.
- With no runtime on the PC everything is as it was, and with one as well for as long as the first way answers.

**YouTube's check for bots** (14 Dec 2026). YouTube may take a PC's address for a bot's, one that many
share behind their provider for one, and then refuses it every video ("Sign in to confirm you're not a
bot") for hours; its search still answers. A request with a YouTube login gets through. "Sign in with
your browser" in Settings (`login`, off unless turned on) has `extract()` ask once more with the cookies
of the PC's default browser when YouTube says that, and for an hour after: tried on that day with
Firefox's, the video that was refused came, with yt-dlp 2026.12.12 and Node 22 to run YouTube's
JavaScript (without a runtime: pictures of the video, no stream). yt-dlp reads the cookies itself, and
they go to YouTube alone. Chrome keeps its cookies from other programs on Windows; Firefox does not.

**The check for bots that says nothing** (21 Dec 2026). A week later, from the same PC (an office's
address on the net), YouTube answered a question without a login as if nothing were wrong, without a
runtime (1.2 s) and with one (3.0 s), and the stream it handed out answered 403: at once, after the
wait yt-dlp names, and 10 and 30 s after that. Asked with Firefox's login the same video's stream was
there after that wait (5.8 s). Nothing in the answer tells the two apart, so a playlist went from video
to video, each failing three times. With "Sign in with your browser" on, `extract()` now asks a stream
that came without the login for its first byte (`refused_to_read`, 0.2 s that day), and at 403 does what
it does when YouTube says "not a bot": once more with the login, and that way first for an hour. yt-dlp
2026.12.12 it was, the newest there is. With the switch off nothing is asked and the video will not
open, which the Video mode says in words of its own (video.REFUSED).

Two days later (23 Dec 2026) the same check let such streams through: asked for its first byte alone
("bytes=0-0") a stream answered 206 and that byte, and asked for as FFmpeg asks ("bytes=0-", from the
first byte on) the same address answered 403, to a plain request as to PyAV, before and after. One video
of two did so, and the other could be read whole. So the stream is asked for as the decoder asks
(`ASK_AS`), and the answer is not read.

Whose certificates yt-dlp trusts: the Windows stores', as before certifi came with deephack (deephack/net.py).
With certifi installed yt-dlp would trust its list alone, and stop working behind an antivirus or a proxy
that reads HTTPS with a root of its own. `QUIET` says no to that, and is said with every question to yt-dlp.
"""
from __future__ import annotations

import hashlib
import importlib
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import __version__, net
from .config import config_dir

INDEX = "https://pypi.org/pypi/yt-dlp/json"
DAY, HOUR = 86400.0, 3600.0
LARGEST = 40 << 20                               # bytes: ten times what it is today
TIMEOUT = 20.0
QUIET = {"quiet": True, "no_warnings": True, "compat_opts": ["no-certifi"]}    # said with every question to yt-dlp (asking())
ASKS = 3                                         # times a search is asked when its answer has no channels (search())
DENO_INDEX = "https://pypi.org/pypi/deno/json"
DENO_LARGEST = 160 << 20                         # bytes: its package for Windows is 42 MB today
DENO_FOR = "-win_amd64.whl"                      # the package that has deno.exe for this kind of PC
# The runtimes yt-dlp is told it may use, as Settings names them: (yt-dlp's name, the name, the program, how its
# `--version` begins, the oldest yt-dlp takes). deno before Node, as yt-dlp has it.
RUNTIMES = (("deno", "deno", "deno", r"deno (\d+)\.(\d+)\.(\d+)", (2, 3, 0)),
            ("node", "Node", "node", r"v(\d+)\.(\d+)\.(\d+)", (22, 0, 0)))
SAYS_WITHIN = 10.0                               # seconds a runtime may take to say its version
RUNTIME_FIRST = HOUR                             # seconds a link that needed the runtime is asked for with it first (extract())
IN_A_ROW = 3                                     # links that needed it one after the other: every link is, for as long
MOST_WAIT = 60.0                                 # seconds waited for a stream that is not to be read yet (wait_until_ready())
LOGIN_FIRST = HOUR                               # seconds YouTube is asked with the browser's login first, once it has
                                                 # taken this PC for a bot (extract())
READ_WITHIN = 10.0                               # seconds a stream may take to say whether it may be read (refused_to_read())
ASK_AS = "bytes=0-"                              # ... asked for as FFmpeg asks: a stream may answer one byte and refuse this
# Browsers whose cookies yt-dlp reads: (yt-dlp's name, the name, how Windows' ProgId for a link begins when it is the default)
BROWSERS = (("firefox", "Firefox", "FirefoxURL"), ("edge", "Edge", "MSEdgeHTM"), ("chrome", "Chrome", "ChromeHTML"),
            ("brave", "Brave", "BraveHTML"), ("opera", "Opera", "Opera"), ("vivaldi", "Vivaldi", "VivaldiHTM"))
DEFAULT_BROWSER = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
NEEDS_RUNTIME = "signing in to YouTube needs deno or Node: Settings, YouTube links, Get deno"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_needed: dict[str, float] = {}                   # links the way without a runtime failed for and the other did not: when
_in_a_row, _runtime_until = 0, 0.0               # how many of them one after the other; until when every link goes that way
_login_until = 0.0                               # until when YouTube is asked with the browser's login first

wanted = lambda: False                           # noqa: E731  "Keep it current" is on (the app sets this)
login = lambda: False                            # noqa: E731  "Sign in with your browser" is on (the app sets this)
_lock = threading.RLock()
_deno_lock = threading.Lock()                    # one fetch of deno at a time
_loaded_from: str | None = None                  # "" for deephack's own, a folder for a fetched one; None: not loaded yet


def home() -> Path:
    return config_dir() / "yt-dlp"


def _state() -> dict:
    try:
        return json.loads((home() / "state.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def _save(**changes) -> None:
    state = {**_state(), **changes}
    home().mkdir(parents=True, exist_ok=True)
    (home() / "state.json").write_text(json.dumps(state), encoding="utf8")


def number(version: str) -> tuple[int, ...]:
    """"2026.10.26" as something to compare."""
    return tuple(int(part) for part in re.findall(r"\d+", version or ""))


def fetch(url: str, largest: int = LARGEST) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": f"deephack/{__version__}"})
    with net.urlopen(request, timeout=TIMEOUT) as answer:
        data = answer.read(largest + 1)
    if len(data) > largest:
        raise OSError("more than was expected")
    return data


# ---------------------------------------------------------------- what yt-dlp is told, and asked
def asking(runtime: bool = False, browser: str | None = None, **more) -> dict:
    """What every question to yt-dlp starts from, with `more` for this one.

    Besides QUIET: where it keeps what it fetches and works out, a folder of deephack's settings (it would
    make a `.cache/yt-dlp` in the user's own folder), and no JavaScript runtime, not a deno it finds
    either. With `runtime`: the runtimes it may use if it finds them (deephack's own deno by its place,
    one on the PC by its name; Node has to be named to yt-dlp, which looks for deno alone otherwise), and
    that it may fetch its solver script from its own project on GitHub. See the head of this file. With
    `browser`: the cookies of that browser (yt-dlp's name for it) go with the question, its YouTube login."""
    told = {**QUIET, "js_runtimes": {}, "cachedir": str(home() / "cache")}
    if runtime:
        own = deno()
        told.update(js_runtimes={"deno": {"path": str(own[1])} if own else {}, "node": {}}, remote_components=["ejs:github"])
    if browser is not None:
        told["cookiesfrombrowser"] = (browser,)
    return {**told, **more}


def of_youtube(link: str) -> bool:
    return bool(re.match(r"(https?://)?([\w-]+\.)*(youtube\.com|youtu\.be|youtube-nocookie\.com)(/|$)", link.strip(), re.I))


def has_runtime() -> bool:
    """There is a program yt-dlp may run YouTube's JavaScript in (which one, and whether it is new enough
    for yt-dlp, is `runtime()`'s to say: that runs it)."""
    return deno() is not None or any(shutil.which(program) for _, _, program, _, _ in RUNTIMES)


def default_browser() -> tuple[str, str] | None:
    """The PC's default browser, if yt-dlp can read its cookies: (yt-dlp's name for it, its name)."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DEFAULT_BROWSER) as key:
            program = str(winreg.QueryValueEx(key, "ProgId")[0])
    except (ImportError, OSError):
        return None
    return next(((name, said) for name, said, begins in BROWSERS if program.startswith(begins)), None)


def refused_as_bot(error: BaseException) -> bool:
    """YouTube's "Sign in to confirm you're not a bot": it refuses this PC every video, for hours."""
    return "not a bot" in str(error)


def extract(link: str, process: bool = True, **more) -> dict:
    """What yt-dlp finds out about a link (its `extract_info`; nothing is downloaded), asked with `more`.

    The way that runs none of YouTube's JavaScript comes first. It is the quicker by a second, and its
    streams may be read at once: the other way's are refused for some seconds where a video has an
    advertisement in front (`wait_until_ready`). When that way fails for a YouTube link and there is a
    runtime, the link is asked for once more with it. A link that was answered so is asked for with the
    runtime first for the next hour, and every link is once `IN_A_ROW` of them needed it one after the
    other: the way without has closed then, which is the day yt-dlp speaks of.

    When YouTube takes this PC for a bot and "Sign in with your browser" is on (`login`), the link is
    asked for once more with the YouTube login of the PC's default browser (yt-dlp reads its cookies),
    and every YouTube link is asked so first for the next hour (`LOGIN_FIRST`): YouTube refuses all of
    them without for hours. It refuses in two ways: it says so, or it answers and hands out a stream
    that may not be read (`refused_to_read`: with the login on, a stream that came without it is asked
    for its first byte). After that hour the way without a login is tried again. Signed in, YouTube hands
    out its videos only through the player programs that need its JavaScript run: no runtime, no video."""
    global _login_until
    yt_dlp, now = module(), time.monotonic()
    how = {} if process else {"process": False}

    def ask(runtime: bool, browser: str | None = None) -> dict:
        with yt_dlp.YoutubeDL(asking(runtime, browser, **more)) as ydl:
            return ydl.extract_info(link, download=False, **how) or {}

    def signed_in(browser: str) -> dict:
        if not has_runtime():
            raise RuntimeError(NEEDS_RUNTIME)
        return ask(True, browser)

    def unsigned() -> dict:
        global _in_a_row, _runtime_until
        if now < _runtime_until or now - _needed.get(link, float("-inf")) < RUNTIME_FIRST:
            return ask(True)
        try:
            info = ask(False)
        except Exception:                                    # noqa: BLE001  (whatever a site can do wrong)
            if not of_youtube(link) or not has_runtime():
                raise
        else:
            _in_a_row = 0
            return info
        info = ask(True)                                     # (a video that is not there fails here as well)
        for other in [o for o, when in _needed.items() if now - when >= RUNTIME_FIRST]:
            _needed.pop(other, None)
        _needed[link], _in_a_row = now, _in_a_row + 1
        if _in_a_row >= IN_A_ROW:
            _runtime_until = now + RUNTIME_FIRST
        return info

    browser = default_browser() if login() and of_youtube(link) else None
    if browser is not None and now < _login_until:
        return signed_in(browser[0])
    try:
        info = unsigned()
    except Exception as error:                               # noqa: BLE001
        if browser is None or not refused_as_bot(error):
            raise
    else:
        if browser is None or not refused_to_read(info):
            return info
    _login_until = now + LOGIN_FIRST
    return signed_in(browser[0])


def refused_to_read(info: dict) -> bool:
    """YouTube handed this stream out and will not let it be read: asked for as the decoder asks, from
    its first byte on (`ASK_AS`), once it is due (`wait_until_ready`), its address answers 403. Nothing of
    it is read: the answer's first line says it. False for an answer with no stream in it (a list, a
    question that was not to pick one), and when the asking itself goes wrong: whoever opens the stream
    finds that out."""
    part = next((part for part in info.get("requested_formats") or [info]
                 if str(part.get("url") or "").startswith(("http://", "https://"))), None)
    if part is None:
        return False
    wait_until_ready(info)
    headers = {**(part.get("http_headers") or info.get("http_headers") or {}), "Range": ASK_AS}
    try:
        with net.urlopen(urllib.request.Request(part["url"], headers=headers), timeout=READ_WITHIN):
            return False
    except urllib.error.HTTPError as error:
        return error.code == 403
    except (OSError, ValueError):
        return False


def wait_until_ready(info: dict, sleep=None) -> float:
    """Wait until the streams yt-dlp picked may be read; the seconds waited (0 nearly always).

    YouTube hands out the streams of a video that has an advertisement in front before they can be read:
    until the advertisement would be over, their addresses answer 403. yt-dlp says when that is
    (`available_at`), and its own downloader waits for it. It is so for the player programs that the
    JavaScript runtime gives yt-dlp, and not for the one deephack asks first. Seen on 4 Dec 2026: 403 at
    0, 1 and 2 seconds after the answer, the stream there at 3.8."""
    parts = info.get("requested_formats") or [info]
    until = max((float(part.get("available_at") or 0) for part in parts), default=0.0)
    wait = min(MOST_WAIT, until + 1.0 - time.time()) if until else 0.0       # (a whole second it is given as: one more)
    if wait > 0:
        (sleep or time.sleep)(wait)
    return max(0.0, wait)


def deno() -> tuple[str, Path] | None:
    """deephack's own deno, if it has fetched one: (version, the program)."""
    version = str(_state().get("deno") or "")
    program = home() / "deno" / version / "deno.exe"
    return (version, program) if version and program.is_file() else None


def _says(program) -> str:
    """What a program prints when asked for its version; "" when it cannot be run."""
    try:
        return subprocess.run([str(program), "--version"], capture_output=True, text=True, timeout=SAYS_WITHIN,
                              stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""


def runtime() -> tuple[str, str, str]:
    """The JavaScript runtime yt-dlp has for YouTube, for Settings to name: (name, version, whose), where
    whose is "deephack" for the deno it has fetched and "pc" for one that is installed on this PC. A
    program on the PC that is too old for yt-dlp is ("Node", "20.11.0", "old"), when there is nothing
    better; ("", "", "") when there is none at all. Runs what it finds for its version: a moment."""
    own, old = deno(), None
    if own is not None:
        return "deno", own[0], "deephack"
    for _, name, program, begins, least in RUNTIMES:
        found = re.match(begins, _says(where) if (where := shutil.which(program)) else "")
        if found and tuple(map(int, found.groups())) >= least:
            return name, ".".join(found.groups()), "pc"
        old = old or (found and (name, ".".join(found.groups()), "old"))
    return old or ("", "", "")


def get_deno() -> tuple[str, str]:
    """Fetch deno and keep it for yt-dlp: ("fetched", version), ("current", version) when deephack has the
    newest already, or ("failed", why). Asks PyPI and downloads 42 MB: as long as that takes, and yt-dlp
    can be asked meanwhile."""
    with _deno_lock:
        try:
            index = json.loads(fetch(DENO_INDEX))
            newest, have = index["info"]["version"], deno()
            if have is not None and number(have[0]) >= number(newest):
                return "current", have[0]
            wheel = next((file for file in index["urls"] if file.get("packagetype") == "bdist_wheel"
                          and file["filename"].endswith(DENO_FOR) and not file.get("yanked")), None)
            if wheel is None or sys.platform != "win32" or not re.fullmatch(r"\d+(\.\d+)+", newest):
                return "failed", f"deno {newest} is not there in a form deephack can use"
            data = fetch(wheel["url"], DENO_LARGEST)
            if len(data) != wheel["size"] or hashlib.sha256(data).hexdigest() != wheel["digests"]["sha256"]:
                return "failed", "the download is not what PyPI says it should be"
            folder = home() / "deno" / newest
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(data)) as archive:           # the one program, and the licence it comes under
                inside = {"deno.exe": [n for n in archive.namelist() if n.endswith(".data/scripts/deno.exe")],
                          "LICENSE": [n for n in archive.namelist() if n.endswith(".dist-info/licenses/LICENSE")]}
                if len(inside["deno.exe"]) != 1:
                    shutil.rmtree(folder, ignore_errors=True)
                    return "failed", f"deno {newest} is not packed as deephack expects"
                for name, packed in inside.items():
                    if len(packed) == 1:                     # (94 MB unpacked: straight to the disk)
                        with archive.open(packed[0]) as source, open(folder / name, "wb") as file:
                            shutil.copyfileobj(source, file, 1 << 20)
            del data
            if not re.match(rf"deno {re.escape(newest)}\b", _says(folder / "deno.exe")):
                shutil.rmtree(folder, ignore_errors=True)
                return "failed", f"deno {newest} was fetched but does not run here"
            with _lock:
                _save(deno=newest, deno_sha256=wheel["digests"]["sha256"], deno_fetched=time.time())
            for other in (home() / "deno").iterdir():
                if other != folder:
                    shutil.rmtree(other, ignore_errors=True)
            return "fetched", newest
        except Exception as error:                           # noqa: BLE001  (the net, PyPI, the disk)
            return "failed", (str(error).strip() or type(error).__name__).splitlines()[0][:140]


# ---------------------------------------------------------------- which one is used
def _forget() -> None:
    for name in [name for name in sys.modules if name == "yt_dlp" or name.startswith("yt_dlp.")]:
        del sys.modules[name]


def fetched() -> tuple[str, Path] | None:
    """The fetched copy that is to be used: (version, folder). None when there is none, or it belongs
    to another deephack than this one."""
    state = _state()
    version = state.get("version")
    if not version or state.get("app") != __version__:
        return None
    folder = home() / version
    return (version, folder) if (folder / "yt_dlp" / "__init__.py").is_file() else None


def _drop(folder: Path, why: str = "") -> None:
    """Throw a fetched copy away, and write down why: nobody sees it happen."""
    shutil.rmtree(folder, ignore_errors=True)
    _save(version=None, dropped=f"{folder.name}: {why}"[:300])


def _load():
    """Import yt-dlp: the fetched copy if there is one and it works, deephack's own otherwise."""
    global _loaded_from
    copy = fetched()
    if copy is not None:
        version, folder = copy
        _forget()
        sys.path.insert(0, str(folder))
        try:
            module = importlib.import_module("yt_dlp")
            where = Path(getattr(module, "__file__", "") or "").resolve()
            if folder.resolve() not in where.parents or module.version.__version__ != version:
                raise ImportError("not the copy that was fetched")
            module.YoutubeDL                                 # it has to be yt-dlp, not just something that imports
            _loaded_from = str(folder)
            _save(loaded=time.time())                        # for whoever wonders which one a running app has
            return module
        except Exception as error:                           # noqa: BLE001  (whatever a broken copy does)
            _forget()
            _drop(folder, f"{type(error).__name__}: {error}")
        finally:
            if str(folder) in sys.path:
                sys.path.remove(str(folder))
    if _loaded_from:                                         # a fetched one was in use, and is no more
        _forget()
    # Written out as an import, not asked for by name: the packaged app carries what it can see being
    # imported, and a deephack.exe built without this line had no yt-dlp in it at all.
    import yt_dlp

    _loaded_from = ""
    return yt_dlp


def module():
    """yt-dlp, loaded. (A second for the first call.)"""
    with _lock:
        copy = fetched()
        want = str(copy[1]) if copy else ""
        if "yt_dlp" in sys.modules and (_loaded_from or "") == want:
            return sys.modules["yt_dlp"]
        return _load()


def search(words: str, most: int) -> list[dict]:
    """YouTube's search: at most `most` videos as yt-dlp lists them (id, title, channel, duration,
    view_count, channel_is_verified). Asks the net; a second.

    One answer in ten has the videos without their channels: no name, no verified mark, no views (4 of 40
    on 2 Dec 2026, with yt-dlp 2026.10.26; all ten videos of the answer, or all but one or two). Whoever
    goes by the channel finds nothing in such an answer, so it is asked for again, each time as somebody
    new to YouTube, `ASKS` times at most. The last answer is the one returned, such as it is."""
    yt_dlp, entries = module(), []
    for _ in range(ASKS):
        with yt_dlp.YoutubeDL(asking(extract_flat=True, skip_download=True)) as ydl:
            found = ydl.extract_info(f"ytsearch{most}:{words}", download=False) or {}
        entries = [e for e in found.get("entries") or [] if e and e.get("id")]
        if 2 * sum(bool(e.get("channel") or e.get("uploader")) for e in entries) >= len(entries):
            break
    return entries


def version() -> tuple[str, bool]:
    """(the version in use, whether it is a fetched one). Does not load it: the version of deephack's
    own is read from its installation, and is "" where that cannot be done."""
    copy = fetched()
    if copy is not None:
        return copy[0], True
    if "yt_dlp" in sys.modules and hasattr(sys.modules["yt_dlp"], "version"):
        return sys.modules["yt_dlp"].version.__version__, False
    try:
        from importlib import metadata

        return metadata.version("yt-dlp"), False
    except Exception:                                        # noqa: BLE001
        return "", False


# ---------------------------------------------------------------- a newer one
def _python_will_do(requires: str | None) -> bool:
    """">=3.11" and this Python. Anything else that is asked for is taken as fine."""
    found = re.fullmatch(r"\s*>=\s*(\d+)\.(\d+)[\d.]*\s*", requires or "")
    return found is None or sys.version_info[:2] >= (int(found[1]), int(found[2]))


def update() -> tuple[str, str]:
    """Look for a newer yt-dlp and take it into use: ("updated", version), ("current", version) when
    there is none newer, or ("failed", why). Asks PyPI; takes some seconds."""
    with _lock:
        _save(checked=time.time())
        try:
            using = module().version.__version__
            index = json.loads(fetch(INDEX))
            newest = index["info"]["version"]
            if number(newest) <= number(using):
                return "current", using
            if not _python_will_do(index["info"].get("requires_python")):
                return "failed", f"yt-dlp {newest} needs a newer Python than this deephack has: update deephack"
            wheel = next((file for file in index["urls"] if file.get("packagetype") == "bdist_wheel"
                          and file["filename"].endswith("-py3-none-any.whl") and not file.get("yanked")), None)
            if wheel is None:
                return "failed", f"yt-dlp {newest} is not there in a form deephack can use"
            data = fetch(wheel["url"])
            if len(data) != wheel["size"] or hashlib.sha256(data).hexdigest() != wheel["digests"]["sha256"]:
                return "failed", "the download is not what PyPI says it should be"
            folder = home() / newest
            shutil.rmtree(folder, ignore_errors=True)
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = [name for name in archive.namelist() if name.startswith("yt_dlp/") and ".." not in name.split("/")]
                archive.extractall(folder, names)
            _save(version=newest, app=__version__, sha256=wheel["digests"]["sha256"], fetched=time.time())
            if _load().version.__version__ != newest:        # it would not load: it is gone again, and ours is back
                return "failed", f"yt-dlp {newest} was fetched but does not work here"
            for other in home().iterdir():                   # the copies of before; not deno, nor what yt-dlp keeps
                if other.is_dir() and other != folder and number(other.name):
                    shutil.rmtree(other, ignore_errors=True)
            return "updated", newest
        except Exception as error:                           # noqa: BLE001  (the net, PyPI, the disk)
            return "failed", (str(error).strip() or type(error).__name__).splitlines()[0][:140]


def due(after: float = DAY) -> bool:
    """With "Keep it current" on: has it been `after` seconds since it was last looked for?"""
    try:
        return bool(wanted()) and time.time() - float(_state().get("checked") or 0) >= after
    except (TypeError, ValueError):
        return bool(wanted())


def keep_current(after: float = DAY) -> bool:
    """Look for a newer one if that is wanted and due. True when one was taken into use."""
    return due(after) and update()[0] == "updated"
