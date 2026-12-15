"""Lyrics: LRC read into lines, which line is sung when, what LRCLIB is asked and what of its answer is
taken, what is kept; and Now Playing showing them where the title and the artist are."""
import asyncio
from types import SimpleNamespace

import pytest
from PIL import ImageChops

from deephack import lyrics
from deephack.modes import now_playing
from deephack.modes.now_playing import Track

LRC = """[ar:The Night Orchard]
[ti:Paper Lanterns]
[00:12.50] We left the porch light on
[00:16.00]And the river kept our names
[00:20.25]
[00:31.00][01:05.00] Every lantern rising
[00:35.40]Like a <00:36.00>question <00:36.50>in the dark
"""


# ------------------------------------------------------------------ reading LRC
def test_lrc_is_read_into_its_lines_in_the_order_they_are_sung():
    assert lyrics.parse(LRC) == [(12.5, "We left the porch light on"), (16.0, "And the river kept our names"), (20.25, ""),
                                 (31.0, "Every lantern rising"), (35.4, "Like a question in the dark"),
                                 (65.0, "Every lantern rising")]
    assert lyrics.parse("[offset:+500]\n[00:10.00]Sooner\n[00:00.20]At once") == [(0.0, "At once"), (9.5, "Sooner")]
    assert lyrics.parse("[01:02]Without hundredths\n[00:03:50]With a colon") == [(3.5, "With a colon"), (62.0, "Without hundredths")]
    assert lyrics.parse("") == lyrics.parse(None) == lyrics.parse("Words without times\nand more") == []


def test_the_line_sung_is_the_last_begun_and_none_in_a_pause():
    lines = lyrics.parse(LRC)
    lead = lyrics.LEAD
    assert lyrics.sung(lines, 5.0) == (None, pytest.approx(12.5 - 5.0 - lead))           # before the first
    assert lyrics.sung(lines, 12.5 - lead) == (0, pytest.approx(3.5))                    # on a moment before its time
    assert lyrics.sung(lines, 18.0) == (1, pytest.approx(16.0 + 0 + 4.25 - 18.0 - lead))
    assert lyrics.sung(lines, 25.0) == (None, pytest.approx(31.0 - 25.0 - lead))         # an empty line: a pause
    index, until = lyrics.sung(lines, 40.0)
    assert index == 4 and until == pytest.approx(35.4 + lyrics.HOLD - 40.0 - lead)        # nothing follows soon: HOLD
    assert lyrics.sung(lines, 50.0) == (None, pytest.approx(65.0 - 50.0 - lead))
    assert lyrics.sung(lines, 70.0)[0] == 5 and lyrics.sung(lines, 80.0) == (None, None)  # the last, and after it
    assert lyrics.sung([], 10.0) == (None, None)


def test_the_first_of_a_tracks_artists():
    assert [lyrics.first_artist(a) for a in ("Daft Punk", "A, B", "A & B", "A feat. B", "A ft B", "A featuring B", "A; B",
                                             "AC/DC", " ")] == ["Daft Punk", "A", "A", "A", "A", "A", "A", "AC/DC", ""]


# ------------------------------------------------------------------ asking LRCLIB
def asker(**answers):
    """Stands in for LRCLIB: answers by the endpoint asked; the questions are kept."""
    asked = []

    def ask(path, **params):
        asked.append((path, params))
        answer = answers.get(path)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return ask, asked


def found(title, artist, seconds, synced="[00:01.00]Words", instrumental=False):
    return {"trackName": title, "artistName": artist, "duration": seconds, "syncedLyrics": synced,
            "plainLyrics": "Words", "instrumental": instrumental}


def test_a_track_is_asked_for_by_its_names_and_length():
    ask, asked = asker(get=found("Paper Lanterns", "The Night Orchard", 213.0))
    assert lyrics.find("The Night Orchard", "Paper Lanterns", "Lanterns", 212.6, ask) == "[00:01.00]Words"
    assert asked == [("get", {"artist_name": "The Night Orchard", "track_name": "Paper Lanterns", "duration": 213,
                              "album_name": "Lanterns"})]
    ask, asked = asker(get=found("Paper Lanterns", "The Night Orchard", 213.0))
    lyrics.find("The Night Orchard", "Paper Lanterns", "", 213.0, ask)
    assert "album_name" not in asked[0][1]                                    # no album: not said (a wrong one finds nothing)


def test_an_instrumental_has_none_and_lyrics_without_times_are_looked_for_elsewhere():
    ask, asked = asker(get=found("Drift", "Orchard", 200.0, synced=None, instrumental=True))
    assert lyrics.find("Orchard", "Drift", "", 200.0, ask) == "" and len(asked) == 1
    ask, asked = asker(get=found("Drift", "Orchard", 200.0, synced=None),
                       search=[found("Drift", "Orchard", 201.0, synced="[00:02.00]Timed")])
    assert lyrics.find("Orchard", "Drift", "", 200.0, ask) == "[00:02.00]Timed"


def test_where_it_has_nothing_its_search_is_asked_and_only_this_track_taken():
    near, nearer = found("Paper Lanterns", "The Night Orchard", 215.5, "near"), found("Paper Lanterns", "The Night Orchard", 213.5, "nearer")
    others = [found("Paper Lanterns", "The Night Orchard", 230.0, "longer"),            # another version
              found("Paper Lanterns (Live)", "The Night Orchard", 213.0, "live"),       # (its words are the title's: taken)
              found("Paper Boats", "The Night Orchard", 213.0, "another song"),
              found("Paper Lanterns", "Somebody Else", 213.0, "a cover"),
              found("Paper Lanterns", "The Night Orchard", 213.0, synced=None),         # no times
              "not a track", {"trackName": "Paper Lanterns", "duration": "?", "syncedLyrics": "x"}]
    ask, asked = asker(get=None, search=others[:1] + [near, nearer] + others[2:])
    assert lyrics.find("The Night Orchard, Guest", "Paper Lanterns - Remastered 2011", "Album", 213.0, ask) == "nearer"
    assert asked[1] == ("search", {"track_name": "paper lanterns", "artist_name": "The Night Orchard"})
    ask, _ = asker(get=None, search=[others[2], others[3], others[4]])
    assert lyrics.find("The Night Orchard", "Paper Lanterns", "", 213.0, ask) == ""


def test_where_none_is_of_its_length_a_longer_version_is_taken_and_never_a_shorter_one():
    """Spotify says a track ends where it goes into the next: 3:10.8 for a track of 3:35."""
    versions = [found("Paper Lanterns", "The Night Orchard", 215.0 + 24.2, "longer still"),
                found("Paper Lanterns", "The Night Orchard", 190.8 + 24.2, "the album's"),
                found("Paper Lanterns", "The Night Orchard", 190.8 - 9.0, "a radio edit"),
                found("Paper Lanterns", "The Night Orchard", 190.8 + lyrics.LONGER + 1, "an extended mix")]
    assert lyrics.pick(versions, "The Night Orchard", "Paper Lanterns", 190.8) == "the album's"
    assert lyrics.pick(versions[2:], "The Night Orchard", "Paper Lanterns", 190.8) == ""
    same = found("Paper Lanterns", "The Night Orchard", 190.8 + 2.5, "of its length")
    assert lyrics.pick(versions + [same], "The Night Orchard", "Paper Lanterns", 190.8) == "of its length"   # first
    ask, _ = asker(get=None, search={"error": "a search that went wrong"})
    assert lyrics.find("The Night Orchard", "Paper Lanterns", "", 213.0, ask) == ""
    ask, _ = asker(get=OSError("no net"))
    with pytest.raises(OSError):
        lyrics.find("The Night Orchard", "Paper Lanterns", "", 213.0, ask)


def test_what_was_found_is_kept_and_none_found_believed_for_a_week(tmp_path):
    path = tmp_path / "lyrics.json"
    kept = lyrics.Kept(path)
    assert kept.get("Orchard", "Lanterns", 213.0) is None
    kept.put("Orchard", "Lanterns", 213.0, LRC, now=1000.0)
    kept.put("Orchard", "Drift", 200.0, "", now=1000.0)
    again = lyrics.Kept(path)                                                 # (read from the file)
    assert again.get("orchard", "Lanterns", 213.2) == LRC                     # the same track by Found.key
    assert again.get("Orchard", "Drift", 200.0, now=1000.0 + lyrics.FORGET_NONE - 1) == ""
    assert again.get("Orchard", "Drift", 200.0, now=1000.0 + lyrics.FORGET_NONE + 1) is None
    assert again.get("Orchard", "Lanterns", 213.0, now=1000.0 + 10 * lyrics.FORGET_NONE) == LRC
    path.write_text("not json", encoding="utf8")
    assert lyrics.Kept(path).get("Orchard", "Lanterns", 213.0) is None


def test_the_oldest_go_first(tmp_path, monkeypatch):
    monkeypatch.setattr(lyrics, "KEEP", 3)
    kept = lyrics.Kept(tmp_path / "lyrics.json")
    for title in "ABCD":
        kept.put("Orchard", title, 100.0, title)
    kept.put("Orchard", "B", 100.0, "B again")                                # asked again: the newest
    kept.put("Orchard", "E", 100.0, "E")
    assert [kept.get("Orchard", t, 100.0) for t in "ABCDE"] == [None, "B again", None, "D", "E"]


# ------------------------------------------------------------------ Now Playing
def make(monkeypatch, values=None, lrc=LRC, direct=True):
    """The mode with lyrics on, a track playing from 10 s in, and LRCLIB standing in with `lrc` (an
    exception: it raises that)."""
    world = SimpleNamespace(clock=100.0, at=10.0, since=100.0, playing=True, title="Paper Lanterns", polled=0, asked=[])
    monkeypatch.setattr(now_playing, "time", SimpleNamespace(monotonic=lambda: world.clock))

    async def track():
        world.polled += 1
        position = world.at + (world.clock - world.since if world.playing else 0.0)
        return Track(world.title, "The Night Orchard", "Lanterns", None, position, 213.0, world.playing)

    def find(artist, title, album, seconds):
        world.asked.append((artist, title, album, seconds))
        if isinstance(lrc, Exception):
            raise lrc
        return lrc

    mode = now_playing.NowPlaying({"lyrics": "on", **(values or {})})
    mode.direct = direct
    mode._track, mode._find_lyrics = track, find
    return mode, world


async def run(mode, world, seconds, each=0.05):
    """frame() as the engine calls it, for that long by the mode's clock: the pictures it gave, with when."""
    pictures, end = [], world.clock + seconds
    while world.clock < end:
        picture = await mode.frame()
        if picture is not None:
            pictures.append((world.clock, picture))
        world.clock += each
        await asyncio.sleep(0.005)                                            # the question runs in a thread
    return pictures


def _same(a, b):
    return ImageChops.difference(a, b).getbbox() is None


def picture_of(line, after, at, playing=True):
    track = Track("Paper Lanterns", "The Night Orchard", "Lanterns", None, at, 213.0)
    picture = now_playing.render_base(track, "full", True, words=False)
    now_playing.draw_lyrics(picture, line, after)
    now_playing.draw_progress(picture, int(at), 213, playing)
    return picture


def position(world):
    return world.at + world.clock - world.since


def title_picture(at, playing=True):
    return now_playing.render_track(Track("Paper Lanterns", "The Night Orchard", "Lanterns", None),
                                    progress=(int(at), 213, playing))


def test_lyrics_are_off_unless_switched_on(monkeypatch):
    setting = {s.key: s for s in now_playing.NowPlaying.settings}["lyrics"]
    assert setting.default == "off" and [value for value, _ in setting.choices] == ["off", "on"]
    assert now_playing.NowPlaying().values["lyrics"] == "off"
    for values, direct in (({"lyrics": "off"}, True),                         # off
                           ({}, False),                                       # on, but the pictures are stored
                           ({"layout": "art"}, True)):                        # on, but the cover is alone
        mode, world = make(monkeypatch, values, direct=direct)
        asyncio.run(run(mode, world, 1.0))
        assert world.asked == [] and "lyrics" not in mode.status and mode._sung is None


def test_the_line_sung_stands_where_the_title_is(monkeypatch):
    async def main():
        mode, world = make(monkeypatch)
        first = await mode.frame()                                            # 10 s in: before the first line
        assert _same(first, title_picture(10.0))
        await run(mode, world, 0.3)
        assert world.asked == [("The Night Orchard", "Paper Lanterns", "Lanterns", 213.0)]
        assert mode.status == "The Night Orchard — Paper Lanterns · lyrics" and mode._sung is None
        world.clock += 12.5 - lyrics.LEAD - 0.3 - position(world)             # 0.3 s before the first line is due
        await mode.frame()
        assert mode.tick == pytest.approx(0.3 + now_playing.LINE_LATE)        # called again when it is
        world.clock += mode.tick
        await mode.frame()
        assert mode.tick == now_playing.FADE_TICK and mode._sung[1] == "We left the porch light on"
        pictures = await run(mode, world, 0.5)
        assert _same(pictures[-1][1], picture_of("We left the porch light on", "And the river kept our names",
                                                 position(world) - 0.05))
        assert len(world.asked) == 1                                          # asked once

    asyncio.run(main())


def test_a_new_line_fades_in_and_a_pause_brings_the_title_back(monkeypatch):
    async def main():
        mode, world = make(monkeypatch)
        world.at = 15.0                                                       # a second before the second line
        await run(mode, world, 0.6)
        before = mode._last
        assert mode._sung[1] == "We left the porch light on" and mode._fade is None
        world.clock += 16.0 - lyrics.LEAD - position(world) + 0.01
        start = await mode.frame()
        assert _same(start, before) and mode.tick == now_playing.FADE_TICK    # the fade begins at the old line
        world.clock += now_playing.LINE_FADE / 2
        middle = await mode.frame()
        assert not _same(middle, before)
        world.clock += now_playing.LINE_FADE
        done = await mode.frame()
        assert _same(done, picture_of("And the river kept our names", "", position(world)))   # a pause next: none under it
        world.clock += 20.5 - position(world)                                 # the empty line at 20.25: a pause
        pictures = await run(mode, world, 0.5)
        assert mode._sung is None and _same(pictures[-1][1], title_picture(position(world) - 0.05))

    asyncio.run(main())


def test_windows_is_asked_less_often_while_lyrics_run_on_their_clock(monkeypatch):
    async def main():
        mode, world = make(monkeypatch)
        await run(mode, world, 0.5)
        world.polled = 0
        await run(mode, world, 2.0, each=0.1)                                 # twenty calls
        assert world.polled <= 2.0 / now_playing.POLL + 1

    asyncio.run(main())


def test_paused_the_line_stays_and_nothing_more_is_drawn(monkeypatch):
    async def main():
        mode, world = make(monkeypatch)
        world.at = 13.0
        await run(mode, world, 0.5)
        world.at, world.since, world.playing = 13.6, world.clock, False
        pictures = await run(mode, world, 1.0)
        assert _same(pictures[-1][1], picture_of("We left the porch light on", "And the river kept our names", 13.6,
                                                 playing=False))              # with the pause mark
        assert mode.tick is None
        assert await run(mode, world, 2.0) == []                              # and nothing more

    asyncio.run(main())


def test_no_lyrics_or_no_net_and_the_title_stays(monkeypatch):
    kept = lambda: now_playing.lyrics.Kept(now_playing.config_dir() / "lyrics.json")   # noqa: E731
    for lrc in (OSError("no net"), ""):
        mode, world = make(monkeypatch, lrc=lrc)
        world.at = 13.0
        pictures = asyncio.run(run(mode, world, 0.5))
        assert len(world.asked) == 1 and _same(pictures[0][1], title_picture(13.0)) and len(pictures) == 1
        assert mode.status.endswith(" · no lyrics for it") and mode.tick is None and mode._sung is None
        assert kept().get("The Night Orchard", "Paper Lanterns", 213.0) == (None if lrc else "")   # no net: not kept
    again, world = make(monkeypatch)
    asyncio.run(run(again, world, 0.3))
    assert world.asked == []                                                  # none found was kept: not asked again


def test_a_track_that_was_asked_for_is_not_asked_again(monkeypatch):
    mode, world = make(monkeypatch)
    asyncio.run(run(mode, world, 0.3))
    again, world = make(monkeypatch)
    world.at = 13.0
    pictures = asyncio.run(run(again, world, 0.3))
    assert world.asked == [] and "porch" in str(again._sung) and pictures


def test_without_its_words_the_picture_lacks_the_title_and_artist_alone():
    track = Track("Paper Lanterns", "The Night Orchard", "", None, 13.0, 213.0)
    bare = now_playing.render_base(track, "full", True, words=False)
    whole = now_playing.render_base(track, "full", True)
    assert not _same(bare, whole)                                             # without the title and the artist
    _, top, size = now_playing.cover_box("full", True)
    assert ImageChops.difference(bare, whole).getbbox()[1] >= top + size     # ... and nothing else changed
