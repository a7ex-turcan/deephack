"""A newer yt-dlp, fetched and used instead of deephack's own. PyPI is stood in for, and the yt-dlp that is
"fetched" is a made-up one of a few lines."""
import hashlib
import io
import json
import sys
import time
import urllib.error
import zipfile

import pytest

import deephack
from deephack import ytdlp
from deephack.config import DEFAULTS
from deephack.modes import video

BUILT_IN = "2026.10.26"


def wheel(version: str, body: str = "class YoutubeDL:\n    made_up = True\n", extra: dict | None = None) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("yt_dlp/__init__.py", "from . import version\n" + body)
        archive.writestr("yt_dlp/version.py", f"__version__ = {version!r}\n")
        archive.writestr(f"yt_dlp-{version}.dist-info/METADATA", "Name: yt-dlp\n")
        for name, text in (extra or {}).items():
            archive.writestr(name, text)
    return data.getvalue()


class PyPI:
    """Stands in for the net: the list of what there is, and the file."""

    def __init__(self, version: str, data: bytes | None = None, python: str = ">=3.10"):
        self.version, self.data, self.python = version, data if data is not None else wheel(version), python
        self.sha256 = hashlib.sha256(self.data).hexdigest()
        self.asked: list[str] = []
        self.down = False

    def fetch(self, url: str) -> bytes:
        self.asked.append(url)
        if self.down:
            raise OSError("no net")
        if url == ytdlp.INDEX:
            name = f"yt_dlp-{self.version}-py3-none-any.whl"
            return json.dumps({"info": {"version": self.version, "requires_python": self.python}, "urls": [
                {"packagetype": "sdist", "filename": f"yt_dlp-{self.version}.tar.gz", "url": "https://files/sdist",
                 "size": 1, "digests": {"sha256": "0"}},
                {"packagetype": "bdist_wheel", "filename": name, "url": "https://files/" + name, "size": len(self.data),
                 "digests": {"sha256": self.sha256}}]}).encode()
        return self.data


@pytest.fixture
def own(tmp_path, monkeypatch):
    """deephack's own yt-dlp stood in for by a made-up one, the settings folder an empty one, and
    whatever the test loads forgotten afterwards."""
    before = {name: module for name, module in sys.modules.items() if name == "yt_dlp" or name.startswith("yt_dlp.")}
    ytdlp._forget()
    built_in = tmp_path / "built-in"
    with zipfile.ZipFile(io.BytesIO(wheel(BUILT_IN, "class YoutubeDL:\n    made_up = False\n"))) as archive:
        archive.extractall(built_in)
    monkeypatch.syspath_prepend(str(built_in))
    monkeypatch.setattr(ytdlp, "config_dir", lambda: tmp_path / "settings")
    monkeypatch.setattr(ytdlp, "_loaded_from", None)
    monkeypatch.setattr(ytdlp, "wanted", lambda: False)
    monkeypatch.setattr(ytdlp, "login", lambda: False)
    yield tmp_path
    ytdlp._forget()
    sys.modules.update(before)


def use(monkeypatch, pypi: PyPI) -> PyPI:
    monkeypatch.setattr(ytdlp, "fetch", pypi.fetch)
    return pypi


def test_deephacks_own_is_used_when_nothing_was_fetched(own):
    module = ytdlp.module()
    assert module.version.__version__ == BUILT_IN and module.YoutubeDL.made_up is False
    assert ytdlp.module() is module and ytdlp.version() == (BUILT_IN, False)
    assert ytdlp.fetched() is None and not (own / "settings" / "yt-dlp").exists()        # nothing was written


def test_a_newer_one_is_fetched_checked_and_used(own, monkeypatch):
    ytdlp.module()
    pypi = use(monkeypatch, PyPI("2027.1.15"))
    assert ytdlp.update() == ("updated", "2027.1.15")
    assert pypi.asked == [ytdlp.INDEX, "https://files/yt_dlp-2027.1.15-py3-none-any.whl"]
    module = ytdlp.module()
    assert module.version.__version__ == "2027.1.15" and module.YoutubeDL.made_up is True
    home = own / "settings" / "yt-dlp"
    assert (home / "2027.1.15" / "yt_dlp" / "__init__.py").is_file()
    assert not (home / "2027.1.15" / "yt_dlp-2027.1.15.dist-info").exists()             # only the program itself
    assert ytdlp.version() == ("2027.1.15", True)
    assert str(home / "2027.1.15") not in sys.path                                       # nothing left in the way of others

    pypi.asked.clear()
    assert ytdlp.update() == ("current", "2027.1.15") and pypi.asked == [ytdlp.INDEX]    # nothing newer: nothing fetched

    newer = use(monkeypatch, PyPI("2027.2.1"))                                           # and the one after that
    assert ytdlp.update() == ("updated", "2027.2.1") and len(newer.asked) == 2
    assert ytdlp.module().version.__version__ == "2027.2.1"
    assert sorted(p.name for p in home.iterdir()) == ["2027.2.1", "state.json"]          # the one before is gone


def test_after_a_restart_the_fetched_one_is_used_again(own, monkeypatch):
    use(monkeypatch, PyPI("2027.1.15"))
    assert ytdlp.update()[0] == "updated"
    ytdlp._forget()
    monkeypatch.setattr(ytdlp, "_loaded_from", None)                                     # as a new start of the app
    assert ytdlp.module().version.__version__ == "2027.1.15"


def test_what_is_not_newer_is_left_alone(own, monkeypatch):
    for version in (BUILT_IN, "2025.12.31"):
        pypi = use(monkeypatch, PyPI(version))
        assert ytdlp.update() == ("current", BUILT_IN) and pypi.asked == [ytdlp.INDEX]
    assert ytdlp.number("2026.10.26") < ytdlp.number("2026.11.2") < ytdlp.number("2026.11.2.232901")


def test_a_download_that_is_not_what_pypi_names_is_refused(own, monkeypatch):
    pypi = use(monkeypatch, PyPI("2027.1.15"))
    pypi.sha256 = "0" * 64                                   # the file is another than the list says
    assert ytdlp.update() == ("failed", "the download is not what PyPI says it should be")
    assert ytdlp.fetched() is None and ytdlp.module().version.__version__ == BUILT_IN
    cut = use(monkeypatch, PyPI("2027.1.15"))
    cut.data = cut.data[:-20]                                # ... or it broke off
    assert ytdlp.update()[0] == "failed" and ytdlp.fetched() is None


def test_one_that_does_not_work_is_thrown_away(own, monkeypatch):
    use(monkeypatch, PyPI("2027.1.15", wheel("2027.1.15", "this is not Python\n")))
    how, why = ytdlp.update()
    assert how == "failed" and "does not work here" in why
    home = own / "settings" / "yt-dlp"
    assert not (home / "2027.1.15").exists() and ytdlp.fetched() is None
    assert ytdlp.module().YoutubeDL.made_up is False         # deephack's own is back
    use(monkeypatch, PyPI("2027.1.16", wheel("2027.1.15")))  # says it is one version and is another
    assert ytdlp.update()[0] == "failed" and ytdlp.module().version.__version__ == BUILT_IN
    use(monkeypatch, PyPI("2027.1.17", wheel("2027.1.17", "x = 1\n")))      # loads, but is not yt-dlp
    assert ytdlp.update()[0] == "failed" and ytdlp.module().version.__version__ == BUILT_IN


def test_only_the_program_is_unpacked_and_nothing_outside_its_folder(own, monkeypatch):
    bad = wheel("2027.1.15", extra={"../outside.py": "x = 1\n", "yt_dlp/../../also.py": "x = 1\n", "other/thing.py": "x = 1\n"})
    use(monkeypatch, PyPI("2027.1.15", bad))
    assert ytdlp.update() == ("updated", "2027.1.15")
    home = own / "settings" / "yt-dlp"
    assert not list(own.rglob("outside.py")) and not list(own.rglob("also.py")) and not (home / "2027.1.15" / "other").exists()


def test_one_that_needs_a_newer_python_is_not_fetched(own, monkeypatch):
    pypi = use(monkeypatch, PyPI("2027.1.15", python=">=3.99"))
    how, why = ytdlp.update()
    assert how == "failed" and "newer Python" in why and pypi.asked == [ytdlp.INDEX]
    assert ytdlp._python_will_do(None) and ytdlp._python_will_do(">=3.8") and ytdlp._python_will_do("something else")


def test_no_net_is_an_answer_not_a_crash(own, monkeypatch):
    pypi = use(monkeypatch, PyPI("2027.1.15"))
    pypi.down = True
    assert ytdlp.update() == ("failed", "no net")
    assert ytdlp.module().version.__version__ == BUILT_IN


def test_a_copy_fetched_by_another_deephack_is_not_used(own, monkeypatch):
    use(monkeypatch, PyPI("2027.1.15"))
    assert ytdlp.update()[0] == "updated" and ytdlp.module().YoutubeDL.made_up is True
    monkeypatch.setattr(ytdlp, "__version__", deephack.__version__ + ".1")              # deephack itself was updated
    assert ytdlp.fetched() is None
    assert ytdlp.module().version.__version__ == BUILT_IN and ytdlp.version() == (BUILT_IN, False)


def test_it_is_looked_for_by_itself_only_when_that_is_switched_on(own, monkeypatch):
    pypi = use(monkeypatch, PyPI("2027.1.15"))
    assert not ytdlp.due() and ytdlp.keep_current() is False and pypi.asked == []       # off: never
    monkeypatch.setattr(ytdlp, "wanted", lambda: True)
    assert ytdlp.due() and ytdlp.keep_current() is True                                  # on: now
    assert ytdlp.module().version.__version__ == "2027.1.15"
    pypi.asked.clear()
    assert not ytdlp.due() and ytdlp.keep_current() is False and pypi.asked == []       # and not again today
    now = time.time()
    monkeypatch.setattr(ytdlp.time, "time", lambda: now + ytdlp.HOUR + 1)
    assert not ytdlp.due() and ytdlp.due(ytdlp.HOUR)                                     # a link that will not open: after an hour
    monkeypatch.setattr(ytdlp.time, "time", lambda: now + ytdlp.DAY + 1)
    assert ytdlp.due() and ytdlp.keep_current() is False and pypi.asked == [ytdlp.INDEX]     # tomorrow: asked, nothing newer


def test_a_link_that_will_not_open_gets_the_newer_one_and_another_try(own, monkeypatch):
    old = "class YoutubeDL:\n    def __init__(self, options): pass\n    def __enter__(self): return self\n" \
          "    def __exit__(self, *a): pass\n    def extract_info(self, source, download):\n" \
          "        raise RuntimeError('ERROR: [youtube] abc: YouTube said no')\n"
    new = old.replace("raise RuntimeError('ERROR: [youtube] abc: YouTube said no')",
                      "return {'url': 'https://stream/' + source[-3:], 'title': 'A film', 'vcodec': 'avc1'}")
    ytdlp._forget()
    (own / "built-in" / "yt_dlp" / "__init__.py").write_text("from . import version\n" + old, encoding="utf8")
    pypi = use(monkeypatch, PyPI("2027.1.15", wheel("2027.1.15", new)))

    with pytest.raises(video.LinkError, match="abc: YouTube said no"):                   # switched off: it is said, no more
        video.resolve("https://www.youtube.com/watch?v=abc")
    assert pypi.asked == []

    monkeypatch.setattr(ytdlp, "wanted", lambda: True)
    ytdlp._save(checked=time.time() - 2 * ytdlp.HOUR)                                    # looked two hours ago: not due for the day
    address, options, title, sound = video.resolve("https://www.youtube.com/watch?v=abc")
    assert (address, title, sound) == ("https://stream/abc", "A film", None) and len(pypi.asked) == 2

    player = video.Player("https://www.youtube.com/watch?v=abc", resolve=lambda source: (_ for _ in ()).throw(video.LinkError("no")))
    assert player.link_failed is False


class Searching:
    """Stands in for yt-dlp where YouTube is searched: each new YoutubeDL has the next of `answers` (the
    last one over and over). What was asked is kept."""

    def __init__(self, *answers):
        self.answers, self.asked, self.made = answers, [], 0
        yt = self

        class YoutubeDL:
            def __init__(self, options):
                assert options["extract_flat"] and options["skip_download"] and options["compat_opts"] == ["no-certifi"]
                yt.made += 1
                self.answer = yt.answers[min(yt.made, len(yt.answers)) - 1]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def extract_info(self, query, download):
                yt.asked.append((query, download))
                return self.answer

        self.YoutubeDL = YoutubeDL


def videos(count: int, with_channel: int) -> dict:
    channel = {"channel": "NHL", "channel_is_verified": True, "view_count": 300}
    return {"entries": [{"id": f"v{n}", "title": f"Video {n}", "duration": 600.0, **(channel if n < with_channel else {})}
                        for n in range(count)]}


def test_a_search_answered_without_the_channels_is_asked_again(monkeypatch):
    """One answer in ten of YouTube's search has the videos without their channels (2 Dec 2026): the Sports
    mode found no highlights then and looked again ten minutes later, with the video there all along."""
    whole, bare, one = videos(10, 10), videos(10, 0), videos(10, 1)
    for answers, asked, got in (((whole,), 1, whole),                       # as it mostly is: asked once
                                ((bare, whole), 2, whole),                  # no channel at all: again, as somebody new
                                ((one, bare, whole), 3, whole),             # one video in ten has its channel: again
                                ((bare, one, bare, whole), 3, bare),        # three times and no more: the last answer, as it is
                                ((videos(0, 0),), 1, videos(0, 0)),         # nothing found is an answer
                                ((None,), 1, videos(0, 0)),
                                ((videos(4, 2),), 1, videos(4, 2))):        # half of them will do
        yt = Searching(*answers)
        monkeypatch.setattr(ytdlp, "module", lambda yt=yt: yt)
        assert ytdlp.search("sharks devils highlights", 10) == got["entries"]
        assert yt.made == asked and yt.asked == [("ytsearch10:sharks devils highlights", False)] * asked

    named = {"id": "a", "uploader": "Somebody"}                             # a channel by its other name; what is no video is left out
    monkeypatch.setattr(ytdlp, "module", lambda: Searching({"entries": [None, {"title": "no id"}, named]}))
    assert ytdlp.search("anything", 3) == [named]


# ---------------------------------------------------------------- a JavaScript runtime for YouTube (issue #52)
REAL_SAYS, REAL_HAS = ytdlp._says, ytdlp.has_runtime        # (conftest puts some in their places that run and find nothing)
REAL_REFUSED = ytdlp.refused_to_read                         # (... and one that asks no stream)
DENO_SAYS = "deno {} (stable, release, x86_64-pc-windows-msvc)\nv8 15.0.245.2-rusty\ntypescript 6.0.3\n"


def deno_wheel(version: str, program: bytes = b"MZ a program", extra: dict | None = None) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("deno/__init__.py", "")
        archive.writestr(f"deno-{version}.data/scripts/deno.exe", program)
        archive.writestr(f"deno-{version}.dist-info/licenses/LICENSE", "MIT License\n")
        archive.writestr(f"deno-{version}.dist-info/METADATA", "Name: deno\n")
        for name, text in (extra or {}).items():
            archive.writestr(name, text)
    return data.getvalue()


class DenoOnPyPI:
    """Stands in for the net where deno is fetched: PyPI's list of its files, and the one for Windows."""

    def __init__(self, version: str, data: bytes | None = None, names=("-py3-none-manylinux_2_27_x86_64.whl", "-py3-none-win_amd64.whl")):
        self.version, self.data, self.names = version, data if data is not None else deno_wheel(version), names
        self.sha256, self.asked, self.down = hashlib.sha256(self.data).hexdigest(), [], False

    def fetch(self, url: str, largest: int = ytdlp.LARGEST) -> bytes:
        self.asked.append((url, largest))
        if self.down:
            raise OSError("no net")
        if url == ytdlp.DENO_INDEX:
            return json.dumps({"info": {"version": self.version}, "urls": [
                {"packagetype": "bdist_wheel", "filename": f"deno-{self.version}{name}", "url": f"https://files/deno-{self.version}{name}",
                 "size": len(self.data), "digests": {"sha256": self.sha256}} for name in self.names]}).encode()
        assert url.endswith("win_amd64.whl"), url
        return self.data


@pytest.fixture
def runs(monkeypatch):
    """The programs that "run" in a test, by their names: what each says of its version."""
    says: dict[str, str] = {}
    monkeypatch.setattr(ytdlp, "_says", lambda program: next((text for name, text in says.items() if str(program).endswith(name)), ""))
    return says


def test_yt_dlp_is_told_no_runtime_or_which_it_may_use_and_where_to_keep_its_scripts(own):
    plain = ytdlp.asking(noplaylist=True, format="best")
    assert plain == {"quiet": True, "no_warnings": True, "compat_opts": ["no-certifi"], "noplaylist": True, "format": "best",
                     "js_runtimes": {},                                              # none: not a deno it would find, either
                     "cachedir": str(own / "settings" / "yt-dlp" / "cache")}
    assert ytdlp.asking(True, noplaylist=True, format="best") == {
        **plain, "js_runtimes": {"deno": {}, "node": {}},                            # yt-dlp looks for them by their names
        "remote_components": ["ejs:github"]}                                         # its solver script, from its own project
    assert ytdlp.asking(quiet=False)["quiet"] is False                               # what a question says of its own counts
    assert ytdlp.deno() is None and not (own / "settings" / "yt-dlp").exists()       # asking writes nothing


def test_deno_is_fetched_checked_and_named_to_yt_dlp(own, monkeypatch, runs):
    pypi = DenoOnPyPI("2.9.8")
    monkeypatch.setattr(ytdlp, "fetch", pypi.fetch)
    runs["deno.exe"] = DENO_SAYS.format("2.9.8")
    assert ytdlp.get_deno() == ("fetched", "2.9.8")
    assert pypi.asked == [(ytdlp.DENO_INDEX, ytdlp.LARGEST), ("https://files/deno-2.9.8-py3-none-win_amd64.whl", ytdlp.DENO_LARGEST)]
    folder = own / "settings" / "yt-dlp" / "deno" / "2.9.8"
    assert sorted(p.name for p in folder.iterdir()) == ["LICENSE", "deno.exe"]       # the one program and its licence
    assert (folder / "deno.exe").read_bytes() == b"MZ a program"
    assert ytdlp.deno() == ("2.9.8", folder / "deno.exe") and ytdlp.runtime() == ("deno", "2.9.8", "deephack")
    assert ytdlp.asking(True)["js_runtimes"] == {"deno": {"path": str(folder / "deno.exe")}, "node": {}}
    assert ytdlp.asking()["js_runtimes"] == {} and REAL_HAS()

    pypi.asked.clear()
    assert ytdlp.get_deno() == ("current", "2.9.8") and len(pypi.asked) == 1         # nothing newer: nothing fetched

    newer = DenoOnPyPI("2.10.0")
    monkeypatch.setattr(ytdlp, "fetch", newer.fetch)
    runs["deno.exe"] = DENO_SAYS.format("2.10.0")
    assert ytdlp.get_deno() == ("fetched", "2.10.0")
    assert [p.name for p in (own / "settings" / "yt-dlp" / "deno").iterdir()] == ["2.10.0"]      # the one before is gone

    ytdlp.module()                                           # a newer yt-dlp leaves deno alone, and what yt-dlp keeps
    (own / "settings" / "yt-dlp" / "cache" / "challenge-solver").mkdir(parents=True)
    use(monkeypatch, PyPI("2027.1.15"))
    assert ytdlp.update() == ("updated", "2027.1.15")
    use(monkeypatch, PyPI("2027.2.1"))
    assert ytdlp.update() == ("updated", "2027.2.1")
    assert sorted(p.name for p in (own / "settings" / "yt-dlp").iterdir()) == ["2027.2.1", "cache", "deno", "state.json"]
    assert ytdlp.deno() is not None and (own / "settings" / "yt-dlp" / "cache" / "challenge-solver").is_dir()


def test_a_deno_that_is_not_what_pypi_names_or_does_not_run_is_not_kept(own, monkeypatch, runs):
    home = own / "settings" / "yt-dlp"
    pypi = DenoOnPyPI("2.9.8")
    monkeypatch.setattr(ytdlp, "fetch", pypi.fetch)
    pypi.sha256 = "0" * 64                                   # the file is another than the list says
    assert ytdlp.get_deno() == ("failed", "the download is not what PyPI says it should be")
    assert ytdlp.deno() is None and not (home / "deno").exists()

    pypi = DenoOnPyPI("2.9.8")                               # whole, and it does not start
    monkeypatch.setattr(ytdlp, "fetch", pypi.fetch)
    assert ytdlp.get_deno() == ("failed", "deno 2.9.8 was fetched but does not run here")
    assert ytdlp.deno() is None and not (home / "deno" / "2.9.8").exists()
    runs["deno.exe"] = DENO_SAYS.format("2.9.7")             # ... or is another version than it was fetched as
    assert ytdlp.get_deno()[0] == "failed" and ytdlp.deno() is None

    runs["deno.exe"] = DENO_SAYS.format("2.9.8")
    none = DenoOnPyPI("2.9.8", names=("-py3-none-manylinux_2_27_x86_64.whl", "-py3-none-macosx_11_0_arm64.whl"))
    monkeypatch.setattr(ytdlp, "fetch", none.fetch)          # none for Windows
    assert ytdlp.get_deno() == ("failed", "deno 2.9.8 is not there in a form deephack can use") and len(none.asked) == 1
    odd = DenoOnPyPI("../2.9.8")                             # a version that is no version names no folder
    monkeypatch.setattr(ytdlp, "fetch", odd.fetch)
    assert ytdlp.get_deno()[0] == "failed" and len(odd.asked) == 1 and not (home / "2.9.8").exists()
    other = DenoOnPyPI("2.9.8", deno_wheel("2.9.8").replace(b"scripts/deno.exe", b"scripts/demo.exe"))
    monkeypatch.setattr(ytdlp, "fetch", other.fetch)         # packed in another way than today
    assert ytdlp.get_deno() == ("failed", "deno 2.9.8 is not packed as deephack expects") and ytdlp.deno() is None

    outside = DenoOnPyPI("2.9.8", deno_wheel("2.9.8", extra={"../outside.exe": "x", "deno-2.9.8.data/scripts/other.exe": "x"}))
    monkeypatch.setattr(ytdlp, "fetch", outside.fetch)       # what else is in it stays in it
    assert ytdlp.get_deno() == ("fetched", "2.9.8")
    assert not list(own.rglob("outside.exe")) and not list(own.rglob("other.exe"))

    down = DenoOnPyPI("2.11.0")
    down.down = True
    monkeypatch.setattr(ytdlp, "fetch", down.fetch)
    assert ytdlp.get_deno() == ("failed", "no net") and ytdlp.deno()[0] == "2.9.8"   # the one it has stays


def test_the_runtime_this_pc_has_is_named_and_one_too_old_is_said_to_be(own, monkeypatch, runs):
    on_path: dict[str, str] = {}
    monkeypatch.setattr(ytdlp.shutil, "which", lambda program: on_path.get(program))
    assert ytdlp.runtime() == ("", "", "")                                           # none at all
    assert not REAL_HAS()
    on_path["node"], runs["node.exe"] = "C:/Program Files/nodejs/node.exe", "v20.11.1\n"
    assert ytdlp.runtime() == ("Node", "20.11.1", "old")                             # yt-dlp takes 22 and later
    assert REAL_HAS()                                        # (there is one to try: whether it will do is yt-dlp's to find)
    runs["node.exe"] = "v22.12.0\n"
    assert ytdlp.runtime() == ("Node", "22.12.0", "pc")
    on_path["deno"], runs["deno.exe"] = "C:/Tools/deno.exe", DENO_SAYS.format("2.1.4")
    assert ytdlp.runtime() == ("Node", "22.12.0", "pc")                              # a deno that is too old, and a Node that is not
    runs["deno.exe"] = DENO_SAYS.format("2.9.8")
    assert ytdlp.runtime() == ("deno", "2.9.8", "pc")                                # deno first, as yt-dlp has it
    runs["deno.exe"] = "something else\n"                                            # found, and not what it is called
    assert ytdlp.runtime() == ("Node", "22.12.0", "pc")

    assert REAL_SAYS(sys.executable).startswith("Python 3.")                          # a program really asked
    assert REAL_SAYS(own / "no-such-program.exe") == ""


class YouTube:
    """Stands in for yt-dlp where a link is asked for: `closed` says for which links the way without a
    JavaScript runtime gives nothing, `gone` which links are not there at all. `bot`: YouTube takes this
    PC for a bot, and gives a video only to a question with a login, and that only with a runtime."""

    def __init__(self, closed=(), gone=(), answer=None, bot=False):
        self.closed, self.gone, self.asked, self.bot = closed, gone, [], bot
        self.answer = answer or {"url": "https://stream/picture", "title": "A film", "vcodec": "avc1"}
        outer = self

        class YoutubeDL:
            def __init__(self, options):
                self.options = options

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def extract_info(self, link, download, **how):
                runtime = bool(self.options["js_runtimes"])
                outer.asked.append((link, runtime, self.options, how))
                signed = "cookiesfrombrowser" in self.options
                if outer.bot and not signed and ytdlp.of_youtube(link):
                    raise RuntimeError(f"ERROR: [youtube] {link[-3:]}: Sign in to confirm you’re not a bot. This helps "
                                       "protect our community. Use --cookies-from-browser or --cookies for the authentication.")
                if signed and not runtime:
                    raise RuntimeError(f"ERROR: [youtube] {link[-3:]}: Requested format is not available")
                if link in outer.gone or (not runtime and (outer.closed is True or link in outer.closed)):
                    raise RuntimeError(f"ERROR: [youtube] {link[-3:]}: Requested format is not available")
                return dict(outer.answer)

        self.YoutubeDL = YoutubeDL

    def ways(self) -> list[tuple[str, bool]]:
        """(the last letters of the link, with the runtime) of every question so far; they are forgotten."""
        ways = [(link[-3:], runtime) for link, runtime, _, _ in self.asked]
        del self.asked[:]
        return ways


A, B, C, D, E = (f"https://www.youtube.com/watch?v={n}" for n in ("aaa", "bbb", "ccc", "ddd", "eee"))


def test_a_link_is_asked_for_without_a_runtime_first_and_with_one_when_that_fails(own, monkeypatch):
    now = [5000.0]
    monkeypatch.setattr(ytdlp.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: True)
    yt = YouTube(closed=[B], gone=[C])
    monkeypatch.setattr(ytdlp, "module", lambda: yt)
    assert ytdlp.extract(A, noplaylist=True)["title"] == "A film" and yt.ways() == [("aaa", False)]       # as it always was
    assert ytdlp.extract(B)["title"] == "A film" and yt.ways() == [("bbb", False), ("bbb", True)]
    assert ytdlp.extract(B) and yt.ways() == [("bbb", True)]             # what needed it is asked for with it first ...
    assert ytdlp.extract(A) and yt.ways() == [("aaa", False)]            # ... and no other link is
    now[0] += ytdlp.RUNTIME_FIRST + 1
    assert ytdlp.extract(B) and yt.ways() == [("bbb", False), ("bbb", True)]         # for an hour
    with pytest.raises(RuntimeError, match="ccc"):                       # a video that is not there: both ways say so
        ytdlp.extract(C)
    assert yt.ways() == [("ccc", False), ("ccc", True)]

    monkeypatch.setattr(ytdlp, "has_runtime", lambda: False)             # no deno and no Node: nothing to ask again with
    now[0] += ytdlp.RUNTIME_FIRST + 1
    with pytest.raises(RuntimeError, match="bbb"):
        ytdlp.extract(B)
    assert yt.ways() == [("bbb", False)]
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: True)
    elsewhere = YouTube(closed=True)                                     # another site has no use for it
    monkeypatch.setattr(ytdlp, "module", lambda: elsewhere)
    with pytest.raises(RuntimeError):
        ytdlp.extract("https://vimeo.com/123")
    assert [runtime for _, runtime, _, _ in elsewhere.asked] == [False]
    assert all(ytdlp.of_youtube(link) for link in (A, "youtu.be/abc", "https://music.youtube.com/watch?v=abc", "HTTPS://M.YOUTUBE.COM/x"))
    assert not any(ytdlp.of_youtube(link) for link in ("https://vimeo.com/youtube.com/1", "https://notyoutube.com/x", "C:/Videos/youtube.com.mp4"))

    asked = YouTube()                                                    # what the question says is passed on, both ways
    monkeypatch.setattr(ytdlp, "module", lambda: asked)
    ytdlp.extract(A, process=False, skip_download=True)
    ytdlp.extract(A, format="best")
    (_, _, first, how), (_, _, second, how_second) = asked.asked
    assert how == {"process": False} and first["skip_download"] and first["compat_opts"] == ["no-certifi"] and first["js_runtimes"] == {}
    assert how_second == {} and second["format"] == "best"


def test_once_the_way_without_a_runtime_has_closed_every_link_is_asked_for_with_it(own, monkeypatch):
    now = [5000.0]
    monkeypatch.setattr(ytdlp.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: True)
    yt = YouTube(closed=[A, B, D, E])
    monkeypatch.setattr(ytdlp, "module", lambda: yt)
    for link in (A, B):
        ytdlp.extract(link)
    ytdlp.extract(C)                                                     # one that the old way still answers: not closed
    for link in (D, E):
        ytdlp.extract(link)
    assert yt.ways() == [("aaa", False), ("aaa", True), ("bbb", False), ("bbb", True), ("ccc", False),
                         ("ddd", False), ("ddd", True), ("eee", False), ("eee", True)]
    yt.closed = True                                                     # the day yt-dlp speaks of
    for link in (A, B, C):
        ytdlp.extract(link)
    assert yt.ways() == [("aaa", True), ("bbb", True), ("ccc", False), ("ccc", True)]        # C is the third in a row
    for link in ("https://www.youtube.com/watch?v=fff", "https://www.youtube.com/watch?v=ggg"):
        ytdlp.extract(link)
    assert yt.ways() == [("fff", True), ("ggg", True)]                   # no question wasted on the old way any more
    now[0] += ytdlp.RUNTIME_FIRST + 1
    ytdlp.extract("https://www.youtube.com/watch?v=hhh")                 # ... for an hour: then it is tried again
    assert yt.ways() == [("hhh", False), ("hhh", True)]


def test_when_youtube_takes_this_pc_for_a_bot_it_is_asked_with_the_browsers_login_if_that_is_wanted(own, monkeypatch):
    now = [5000.0]
    monkeypatch.setattr(ytdlp.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(ytdlp, "_login_until", 0.0)
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: True)
    monkeypatch.setattr(ytdlp, "default_browser", lambda: ("firefox", "Firefox"))
    yt = YouTube(bot=True)
    monkeypatch.setattr(ytdlp, "module", lambda: yt)

    def questions() -> list[tuple]:
        """(the last letters of the link, with the runtime, the browser whose login was used) of every question so far."""
        said = [(link[-3:], runtime, options.get("cookiesfrombrowser")) for link, runtime, options, _ in yt.asked]
        del yt.asked[:]
        return said

    # switched off, as it is unless somebody turns it on: refused, and no browser's cookies are read
    assert DEFAULTS["youtube_login"] is False and ytdlp.login() is False
    assert "cookiesfrombrowser" not in ytdlp.asking(True)               # (a question with a login is one of asking()'s,
    signed = ytdlp.asking(True, "firefox")                               # with what every question says)
    assert signed["cookiesfrombrowser"] == ("firefox",) and signed["compat_opts"] == ["no-certifi"]
    with pytest.raises(RuntimeError) as refused:
        ytdlp.extract(A)
    assert ytdlp.refused_as_bot(refused.value) and video.brief(refused.value) == video.BOT
    assert questions() == [("aaa", False, None), ("aaa", True, None)]
    # on: once more with the login of the PC's default browser, and that way first for an hour
    monkeypatch.setattr(ytdlp, "login", lambda: True)
    assert ytdlp.extract(A)["title"] == "A film"
    assert questions() == [("aaa", False, None), ("aaa", True, None), ("aaa", True, ("firefox",))]
    assert ytdlp.extract(B) and questions() == [("bbb", True, ("firefox",))]
    assert ytdlp.extract("https://vimeo.com/123")                        # another site never gets a login
    assert questions() == [("123", False, None)]
    now[0] += ytdlp.LOGIN_FIRST + 1
    yt.bot = False                                                        # YouTube has let this PC go:
    assert ytdlp.extract(B) and questions() == [("bbb", False, None)]     # after the hour, without a login again
    yt.bot = True
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: False)             # signed in, YouTube's videos need the runtime
    with pytest.raises(RuntimeError, match="needs deno or Node"):
        ytdlp.extract(C)
    assert questions() == [("ccc", False, None)]
    with pytest.raises(RuntimeError, match="needs deno or Node"):
        ytdlp.extract(D)                                                  # (and YouTube is not asked in vain meanwhile)
    assert questions() == []
    monkeypatch.setattr(ytdlp, "default_browser", lambda: None)          # no default browser yt-dlp can read
    now[0] += ytdlp.LOGIN_FIRST + 1
    with pytest.raises(RuntimeError, match="not a bot"):
        ytdlp.extract(E)


def test_a_stream_youtube_hands_out_and_will_not_let_be_read_is_asked_for_with_the_login_too(own, monkeypatch):
    """As on 21 Dec 2026: YouTube answered this PC's questions without a login and every stream it handed
    out answered 403; with the browser's login the same video played. A playlist went from video to video."""
    now = [5000.0]
    monkeypatch.setattr(ytdlp.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(ytdlp, "_login_until", 0.0)
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: True)
    monkeypatch.setattr(ytdlp, "default_browser", lambda: ("firefox", "Firefox"))
    yt = YouTube()
    monkeypatch.setattr(ytdlp, "module", lambda: yt)
    refuses, checked = [True], []
    monkeypatch.setattr(ytdlp, "refused_to_read", lambda info: checked.append(info["url"]) or refuses[0])

    def questions() -> list[tuple]:
        said = [(link[-3:], runtime, options.get("cookiesfrombrowser")) for link, runtime, options, _ in yt.asked]
        del yt.asked[:]
        return said

    # switched off: the stream is handed on as it came, and not asked (what opens it says what is wrong)
    assert ytdlp.extract(A, format="best")["title"] == "A film"
    assert questions() == [("aaa", False, None)] and not checked
    # on: a stream that came without the login is asked, and one that may not be read is asked for with it
    monkeypatch.setattr(ytdlp, "login", lambda: True)
    assert ytdlp.extract(A, format="best")["title"] == "A film"
    assert questions() == [("aaa", False, None), ("aaa", True, ("firefox",))] and checked == ["https://stream/picture"]
    assert ytdlp.extract(B) and questions() == [("bbb", True, ("firefox",))]      # ... and that way first for an hour:
    assert len(checked) == 1                                              # (what came with the login is not asked)
    assert ytdlp.extract("https://vimeo.com/123") and questions() == [("123", False, None)]     # another site's is its own
    assert len(checked) == 1
    now[0] += ytdlp.LOGIN_FIRST + 1
    refuses[0] = False                                                    # YouTube has let this PC go
    assert ytdlp.extract(B) and questions() == [("bbb", False, None)] and len(checked) == 2
    assert ytdlp.extract(C) and questions() == [("ccc", False, None)] and len(checked) == 3
    refuses[0] = True
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: False)             # signed in, YouTube's videos need the runtime
    with pytest.raises(RuntimeError, match="needs deno or Node"):
        ytdlp.extract(D)


def test_a_stream_may_not_be_read_when_its_address_answers_403(own, monkeypatch):
    asked, answers, waited = [], [], []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def urlopen(request, timeout):
        asked.append((request.full_url, dict(request.header_items()), timeout))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Answer()

    def refused(code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError("https://stream", code, "said so", {}, None)

    monkeypatch.setattr(ytdlp.net, "urlopen", urlopen)
    monkeypatch.setattr(ytdlp, "wait_until_ready", lambda info: waited.append(len(asked)) or 0.0)
    one = {"url": "https://stream/picture", "http_headers": {"User-Agent": "a browser"}}
    answers[:] = [refused(403), Answer(), refused(404), OSError("no net")]
    assert [REAL_REFUSED(one) for _ in range(4)] == [True, False, False, False]       # 403 alone is YouTube refusing
    assert asked[0] == ("https://stream/picture", {"User-agent": "a browser", "Range": "bytes=0-"}, ytdlp.READ_WITHIN)   # as FFmpeg asks: one byte may be had of a stream that is refused
    assert waited == [0, 1, 2, 3]                                         # (asked once it is due, not before)
    # picture and sound apart: the first of them that is on the net, asked as that one is to be
    del asked[:]
    answers[:] = [refused(403)]
    apart = {"http_headers": {"User-Agent": "the video's"}, "requested_formats": [
        {"url": "https://stream/picture", "http_headers": {"User-Agent": "the picture's"}}, {"url": "https://stream/sound"}]}
    assert REAL_REFUSED(apart) and [(url, headers["User-agent"]) for url, headers, _ in asked] == [("https://stream/picture", "the picture's")]
    # nothing to ask: a list, a question that picked no stream, a file
    del asked[:]
    for nothing in ({"entries": [{"url": "https://www.youtube.com/watch?v=aaa"}], "title": "A list"}, {"formats": [one]}, {},
                    {"url": "C:/Videos/film.mp4"}):
        assert REAL_REFUSED(nothing) is False
    assert not asked


def test_the_default_browser_is_the_one_windows_opens_links_with(monkeypatch):
    progid = ["FirefoxURL-308046B0AF4A39CB"]

    class Key:
        def __enter__(self):
            if progid[0] is None:
                raise OSError("no such key")
            return self

        def __exit__(self, *a):
            pass

    fake = type(sys)("winreg")
    fake.HKEY_CURRENT_USER = "HKCU"
    fake.OpenKey = lambda root, path: Key() if root == "HKCU" and path == ytdlp.DEFAULT_BROWSER else None
    fake.QueryValueEx = lambda key, name: (progid[0], 1) if name == "ProgId" else None
    monkeypatch.setitem(sys.modules, "winreg", fake)
    found = {}
    for progid[0] in ("FirefoxURL-308046B0AF4A39CB", "MSEdgeHTM", "ChromeHTML", "BraveHTML", "Opera GXStable", "IE.HTTPS", None):
        found[progid[0]] = ytdlp.default_browser()
    assert found == {"FirefoxURL-308046B0AF4A39CB": ("firefox", "Firefox"), "MSEdgeHTM": ("edge", "Edge"),
                     "ChromeHTML": ("chrome", "Chrome"), "BraveHTML": ("brave", "Brave"), "Opera GXStable": ("opera", "Opera"),
                     "IE.HTTPS": None, None: None}


def test_a_stream_is_not_opened_before_youtube_lets_it_be_read(own, monkeypatch):
    now, slept = [1_796_000_000.25], []
    monkeypatch.setattr(ytdlp.time, "time", lambda: now[0])
    sleep = lambda seconds: slept.append(seconds)                        # noqa: E731
    assert ytdlp.wait_until_ready({"url": "https://stream"}, sleep) == 0.0 and not slept           # nearly always
    assert ytdlp.wait_until_ready({"url": "https://stream", "available_at": 1_795_999_990}, sleep) == 0.0 and not slept
    # a video with an advertisement in front: its streams answer 403 until that would be over
    picked = {"requested_formats": [{"url": "https://picture", "available_at": 1_796_000_005}, {"url": "https://sound"}]}
    assert ytdlp.wait_until_ready(picked, sleep) == 5.75 and slept == [5.75]                       # (and a second: it is whole seconds)
    assert ytdlp.wait_until_ready({"available_at": 1_796_009_999}, sleep) == ytdlp.MOST_WAIT        # not for ever

    yt = YouTube(closed=True, answer={"url": "https://stream/picture", "title": "A film", "vcodec": "avc1", "available_at": 1_796_000_003})
    monkeypatch.setattr(ytdlp, "module", lambda: yt)
    monkeypatch.setattr(ytdlp, "has_runtime", lambda: True)
    monkeypatch.setattr(ytdlp.time, "sleep", lambda seconds: slept.append(("resolve", seconds)))
    assert video.resolve(A, 720)[0] == "https://stream/picture" and slept[-1] == ("resolve", 3.75)


def test_a_link_is_asked_for_with_its_sound_in_two_channels(own, monkeypatch):
    yt = YouTube()
    monkeypatch.setattr(ytdlp, "module", lambda: yt)
    video.resolve("https://www.youtube.com/watch?v=abc", 720, sound=True)
    video.resolve("https://www.youtube.com/watch?v=abc", 480)
    assert all(options["js_runtimes"] == {} and options["quiet"] and options["noplaylist"] for _, _, options, _ in yt.asked)
    with_sound, without = (options["format"] for _, _, options, _ in yt.asked)
    # two channels first: with a runtime YouTube's best sound is in six
    assert with_sound.startswith("bestvideo[height<=720][vcodec^=avc1]+bestaudio[audio_channels<=?2]/")
    assert "bestvideo[height<=720]+bestaudio/" in with_sound and with_sound.endswith("/best[height<=720]/best")
    assert without == "bestvideo[height<=480][vcodec^=avc1]/bestvideo[height<=480]/best[height<=480]/best"


def test_the_packaged_app_can_see_that_yt_dlp_is_needed():
    """PyInstaller packs what it sees imported. When yt-dlp was only asked for by its name as a text,
    deephack.exe was built without it, started fine, and could not play one link."""
    from pathlib import Path

    root = Path(deephack.__file__).parent
    assert "\n    import yt_dlp\n" in (root / "ytdlp.py").read_text(encoding="utf8")
    spec = root.parent / "packaging" / "deephack.spec"
    if spec.is_file():                                       # not in an installed copy
        assert 'hidden += ["yt_dlp"]' in spec.read_text(encoding="utf8")
        assert 'collect_data_files("yt_dlp")' in spec.read_text(encoding="utf8")     # its solver script is a file, not a module
