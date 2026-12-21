"""The Video mode, with a small video made here. Nothing is fetched from the net: the one test about a
link gives yt-dlp's place to a stand-in."""
import asyncio
import json
from pathlib import Path
import shutil
import sys
import threading
import time
import types

import pytest
from PIL import Image, ImageDraw

from deephack import device, engine
from deephack.config import Config
from deephack.modes import BY_ID, video
from deephack.modes.video import Player, Video
from deephack.render import message

av = pytest.importorskip("av")
FPS, SECONDS, SIZE = 20, 2, (320, 180)


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """Two seconds of video, wider than tall: red on the left, blue on the right, and brighter as it goes on."""
    path = tmp_path_factory.mktemp("video") / "A clip.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=FPS)
        stream.width, stream.height, stream.pix_fmt = *SIZE, "yuv420p"
        for i in range(FPS * SECONDS):
            level = 60 + 4 * i
            img = Image.new("RGB", SIZE, (level, 0, 0))
            img.paste((0, 0, level), (SIZE[0] // 2, 0, *SIZE))
            for packet in stream.encode(av.VideoFrame.from_image(img)):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


def run(coroutine):
    return asyncio.run(coroutine)


def play(player, seconds):
    """Ask for frames for a while, as the mode does; the numbers of the frames seen and where the video was."""
    seen, until = [], time.monotonic() + seconds
    while time.monotonic() < until:
        player.ask()
        seq, frame = player.latest()
        if frame is not None and (not seen or seen[-1][0] != seq):
            seen.append((seq, player.position))
        time.sleep(0.01)
    return seen


def test_times_are_written_as_a_player_writes_them():
    assert video.clock_text(0) == "0:00" and video.clock_text(754.9) == "12:34" and video.clock_text(3725) == "1:02:05"


def test_a_frame_fills_the_screen_or_is_shown_whole(clip):
    with av.open(str(clip)) as container:
        frame = next(container.decode(video=0))
    fill, fit = video.picture(frame, "fill"), video.picture(frame, "fit")
    assert fill.size == fit.size == (480, 640)
    r, g, b = fill.getpixel((100, 320))
    assert r > 40 and b < 30                                   # the middle of the picture: red left of it ...
    assert fill.getpixel((380, 320))[2] > 40 and fill.getpixel((240, 5))[0] + fill.getpixel((240, 5))[2] > 40   # ... to the edge
    assert fit.getpixel((240, 20)) == (0, 0, 0) and fit.getpixel((240, 620)) == (0, 0, 0)      # bars above and below
    assert fit.getpixel((20, 320))[0] > 40 and fit.getpixel((460, 320))[2] > 40                 # and all of its width


def boxed(across=0, down=0, size=SIZE, light=200, more=None):
    """A frame with a bright picture inside black bars: `across` pixels of bar at the left and at the right,
    `down` at the top and at the bottom. `more(draw)` paints over it."""
    img = Image.new("RGB", size, (0, 0, 0))
    img.paste((light, light // 2, light), (across, down, size[0] - across, size[1] - down))
    if more is not None:
        more(ImageDraw.Draw(img))
    return av.VideoFrame.from_image(img).reformat(format="yuv420p")


def test_the_part_of_a_frame_that_is_picture_fills_the_screen_or_is_shown_whole():
    wide = boxed(down=24)                                      # a film in a wide format: 320 x 132 between two bars
    with_bars, without = video.picture(wide, "fill"), video.picture(wide, "fill", box=(0, 24, 320, 132))
    assert with_bars.getpixel((240, 40)) == (0, 0, 0) and with_bars.getpixel((240, 600)) == (0, 0, 0)
    assert without.size == (480, 640) and min(without.getpixel((240, 2))) > 60 and min(without.getpixel((240, 637))) > 60
    old = boxed(across=40)                                     # 4:3 in a wide frame: 240 x 180
    with_bars, without = video.picture(old, "fit"), video.picture(old, "fit", box=(40, 0, 240, 180))
    assert with_bars.getpixel((30, 320)) == (0, 0, 0) and with_bars.getpixel((240, 150)) == (0, 0, 0)       # 480 x 270, bars in it
    assert min(without.getpixel((3, 320))) > 60 and min(without.getpixel((240, 150))) > 60                  # 480 x 360, all picture
    assert without.getpixel((240, 130)) == (0, 0, 0)           # (the screen's own bars, above and below it)
    upright = boxed(across=110)                                # an upright video in a wide frame: its width fills the screen's
    cut = video.picture(upright, "fill", box=(110, 0, 100, 180))
    assert min(cut.getpixel((3, 320))) > 60 and min(cut.getpixel((476, 5))) > 60
    assert video.picture(upright, "fill").getpixel((20, 320)) == (0, 0, 0)


def test_a_look_at_a_frame_says_where_it_has_light():
    assert video.lit(boxed(down=24)) == (0, 24, 0, 24, 0, 24, 0, 24)       # the bars, and the picture begins right after them
    assert video.lit(boxed(across=40, down=10)) == (40, 10, 40, 10, 40, 10, 40, 10)
    assert video.lit(boxed(light=0)) is None                               # a black frame
    assert video.lit(boxed(size=(322, 182), down=24))[:4] == (0, 24, 0, 24)        # a size whose rows are padded in memory
    disc = video.lit(boxed(light=0, more=lambda d: d.ellipse([0, 20, 319, 159], fill=(220, 220, 220))))
    assert disc[1] in (20, 21) and disc[3] in (20, 21)                     # light from here on, top and bottom,
    assert disc[5] >= 28 and disc[7] >= 28                                 # ... but over half the width only further in
    ten_bits = boxed(down=24).reformat(format="yuv420p10le")               # a kind of frame whose first plane is not bytes
    assert video.lit(ten_bits) == (0, 24, 0, 24, 0, 24, 0, 24)
    assert video.lit(boxed(down=24).reformat(format="rgb24"))[:4] == (0, 24, 0, 24)


def watched(bars, now, frame, seconds):
    """Hand it the frame for so long, four times a second as a video would; the picture's part at the end."""
    box, until = bars.box(frame), now[0] + seconds
    while now[0] < until:
        now[0] += 0.25
        box = bars.box(frame)
    return box


def test_the_bars_in_a_videos_picture_are_found_as_it_plays():
    now = [100.0]
    bars = video.Bars(clock=lambda: now[0])
    wide, black = boxed(down=24), boxed(light=0)
    assert bars.box(wide) is None                              # one look is not enough
    now[0] += 0.1
    assert bars.box(wide) is None and len(bars._looks) == 1    # (nor is every frame looked at)
    assert watched(bars, now, wide, 0.5) == (0, 24, 320, 132)  # half a second of it is
    assert watched(bars, now, black, 20) == (0, 24, 320, 132)  # a dark scene takes no bars away,
    words = boxed(light=0, more=lambda d: d.rectangle([120, 84, 199, 95], fill=(255, 255, 255)))
    assert watched(bars, now, words, 20) == (0, 24, 320, 132)  # nor do words on black make more of them
    assert watched(video.Bars(clock=lambda: now[0]), now, words, 20) is None       # (or any, in a video that begins so)
    assert watched(bars, now, boxed(down=22), 1) == (0, 24, 320, 132)      # a row or two more of picture in another scene: as it was,
    assert watched(bars, now, boxed(down=26), 20) == (0, 24, 320, 132)     # and so with a row or two less
    assert watched(bars, now, boxed(down=21), 0.25) == (0, 22, 320, 136)   # three are given back
    both = video.Bars(clock=lambda: now[0])
    assert watched(both, now, boxed(across=40, down=11), 1) == (40, 12, 240, 156)  # all four sides, in even numbers
    assert watched(both, now, boxed(across=20, down=11, size=(640, 360)), 0.25) is None        # another size: from the beginning
    assert watched(both, now, boxed(across=20, down=11, size=(640, 360)), 0.5) == (20, 12, 600, 336)


def test_a_dark_edge_is_not_a_bar():
    now = [100.0]

    def after(frame, seconds=20):
        return watched(video.Bars(clock=lambda: now[0]), now, frame, seconds)

    assert after(boxed()) is None                                                  # a picture over the whole frame
    assert after(boxed(more=lambda d: d.rectangle([0, 0, 319, 39], fill=(0, 0, 0)))) is None       # a night sky over it
    assert after(boxed(light=0, more=lambda d: d.ellipse([0, 20, 319, 159], fill=(220, 220, 220)))) is None     # a lit circle
    assert after(boxed(down=80)) is None                                           # a strip too thin to be a picture
    assert after(boxed(down=66)) == (0, 66, 320, 48)                               # (this much is one)
    assert after(boxed(down=1)) is None                                            # and one dark row is no bar


def test_bars_come_after_a_picture_that_filled_the_frame_and_go_when_something_shows_in_them():
    now = [100.0]
    bars = video.Bars(clock=lambda: now[0])
    full, wide = boxed(), boxed(down=24)
    assert watched(bars, now, full, 3) is None                 # a studio's sign, over the whole frame
    assert watched(bars, now, wide, video.BARS_QUIET - 0.5) is None        # then the film: its bars must be black a while
    assert watched(bars, now, wide, 1) == (0, 24, 320, 132)
    subtitle = boxed(down=24, more=lambda d: d.rectangle([100, 162, 219, 170], fill=(255, 255, 255)))
    assert bars.box(wide) == (0, 24, 320, 132)
    words = (0, 10, 320, 160)                                  # words in the lower bar, down to nine rows from the edge:
    assert watched(bars, now, subtitle, 0.25) == words         # at the next look the bars end where the words do,
    assert watched(bars, now, wide, 25) == words               # and are not cut off again six seconds later,
    assert watched(bars, now, subtitle, 1) == words
    assert watched(bars, now, wide, video.BARS_QUIET_AFTER - 1) == words   # ... but when they have been black for half a minute
    assert watched(bars, now, wide, 1.5) == (0, 24, 320, 132)
    assert watched(bars, now, boxed(down=10), 0.25) == (0, 10, 320, 160)   # a scene with thinner bars: those, at once
    assert watched(bars, now, full, 0.25) is None              # and one with none: none
    assert watched(bars, now, boxed(down=3), 20) is None       # (three rows of 180 are not worth a cut, four are)
    assert watched(bars, now, boxed(down=4), 40) == (0, 4, 320, 172)


def test_the_player_keeps_time_and_starts_again_at_the_end(clip):
    player = Player(str(clip))
    started = time.monotonic()
    seen = play(player, 1.2)
    assert player.state == "playing" and player.title == "A clip" and 1.8 < player.duration < 2.2
    assert len(seen) >= 12                                     # 20 a second: every one of them was there to be had
    first_at = seen[0][1]
    assert abs((seen[-1][1] - first_at) - (time.monotonic() - started)) < 0.45     # the video moves as the clock does
    seen += play(player, 1.6)
    assert player.opened == 2 and seen[-1][1] < 1.0            # past its end: opened again, from the beginning
    player.stop()


def test_the_player_stops_when_nobody_asks_and_goes_on_where_it_was(clip, monkeypatch):
    monkeypatch.setattr(video, "IDLE", 0.25)
    player = Player(str(clip))
    play(player, 0.8)
    left_at = player.position
    assert 0.4 < left_at < 1.1
    time.sleep(0.7)                                            # another mode has the screen
    assert player.state == "idle" and not player._thread.is_alive()
    seen = play(player, 0.4)
    assert player.opened == 2 and left_at - 0.1 <= seen[0][1] <= left_at + 0.3       # not from the beginning
    player.stop()


def test_a_video_that_will_not_open_is_tried_again(clip, monkeypatch):
    monkeypatch.setattr(video, "RETRY", 0.2)
    answers = [RuntimeError("ERROR: [youtube] abc: Video unavailable\nmore"), (str(clip), {}, "From the net")]

    def resolve(source):
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    player = Player("https://example.invalid/watch", resolve)
    play(player, 0.15)
    assert player.state == "failed" and player.error == "abc: Video unavailable"
    play(player, 0.8)
    assert player.state == "playing" and player.title == "From the net" and not player.error
    player.stop()


def test_a_video_youtube_stops_giving_is_asked_for_less_often_and_the_cooler_says_why(clip, monkeypatch):
    """As on 14 Dec 2026: a video played for days, YouTube's check for bots then refused this PC every
    video, and the cooler kept the last picture for two hours while YouTube was asked every seven seconds."""
    monkeypatch.setattr(video, "ADDRESS_GOOD", 0.0)           # every opening asks the site
    monkeypatch.setattr(video, "RETRY", 0.1)
    monkeypatch.setattr(video, "RETRY_MOST", 0.4)
    refusing, asked = [False], []

    def resolve(source, lines=720, sound=False):
        asked.append(time.monotonic())
        if refusing[0]:                                        # as the real one has yt-dlp's error
            raise video.LinkError(video.brief(RuntimeError(
                "ERROR: [youtube] abc: Sign in to confirm you’re not a bot. This helps protect our community. "
                "Use --cookies-from-browser or --cookies for the authentication. See  https://")))
        return str(clip), {}, "From the net", None

    monkeypatch.setattr(video, "resolve", resolve)
    monkeypatch.setattr(video.ytdlp, "login", lambda: False)  # "Sign in with your browser" is off
    words = ("From the net", f"Cannot play it: {video.BOT}. Settings can sign in with your browser")
    said = message(*words).tobytes()

    async def watch():
        mode = drawn("https://www.youtube.com/watch?v=abc")
        seen, start, refused, placeholders = [], time.monotonic(), None, []
        while time.monotonic() - start < 3.0:
            now = time.monotonic()
            if refused is None and now - start > 0.5:          # it has played for half a second: YouTube refuses now,
                refusing[0], refused = True, now
                mode._player.seek(0.2)                         # and the next opening asks it
            elif refused is not None and refusing[0] and now - refused > 1.6:
                refusing[0] = False                            # ... and lets this PC go again
            img = await mode.frame()
            if img is not None:
                seen.append(("said" if img.tobytes() == said else "video", mode._player.failures))
                placeholders.append(mode.placeholder)
            await asyncio.sleep(mode.tick)
        await mode.close()
        return seen, refused, placeholders

    seen, refused, placeholders = run(watch())
    kinds = [kind for kind, _ in seen]
    assert kinds.count("said") == 1                            # once, not at every try
    at = kinds.index("said")
    assert kinds[:at] and set(kinds[:at]) == {"video"} and kinds[at + 1:] and set(kinds[at + 1:]) == {"video"}
    assert seen[at][1] >= video.SAID_AFTER                      # not for one failure alone
    assert placeholders[at] == words                           # what helps (and no "Update now": that does not)
    tries = [t for t in asked if t >= refused]
    gaps = [b - a for a, b in zip(tries, tries[1:])]
    assert len(gaps) >= 3 and gaps[0] < 0.25 and 0.15 < gaps[1] < 0.4
    assert all(0.35 < gap < 0.7 for gap in gaps[2:])           # twice as long each time, up to RETRY_MOST
    assert video.brief(RuntimeError("ERROR: [youtube] abc: Video unavailable")) == "abc: Video unavailable"


def test_a_stream_youtube_will_not_let_this_pc_read_is_said_in_plain_words(monkeypatch):
    """As on 21 Dec 2026: YouTube handed out streams that answered 403, and the window said "[Errno
    858797304] Server returned 403 Forbidden (access denied): 'https://rr2---sn-…" of every video."""
    monkeypatch.setattr(video, "RETRY", 0.05)
    forbidden = ("[Errno 858797304] Server returned 403 Forbidden (access denied): "
                 "'https://rr2---sn-abc.googlevideo.com/videoplayback?expire=1797&ei=x&ip=192.0.2.1'")
    assert video.brief(OSError(forbidden)) == video.REFUSED
    elsewhere = "[Errno 858797304] Server returned 403 Forbidden (access denied): 'https://example.com/film.mp4'"
    assert video.brief(OSError(elsewhere)) == elsewhere            # another site's 403 is its own, as it was

    def resolve(source, lines=720, sound=False):                   # (an address nobody is at: what opening it says)
        raise OSError(forbidden)

    monkeypatch.setattr(video, "resolve", resolve)

    async def watch(login: bool):
        monkeypatch.setattr(video.ytdlp, "login", lambda: login)
        mode = drawn("https://www.youtube.com/watch?v=abc")
        start = time.monotonic()
        while time.monotonic() - start < 2.0 and not (mode._player and mode._player.failures >= video.SAID_AFTER):
            await mode.frame()
            await asyncio.sleep(mode.tick)
        await mode.frame()
        said = mode.status, mode.placeholder[1], mode._player.link_failed
        await mode.close()
        return said

    refused = f"Cannot play it: {video.REFUSED}"
    assert run(watch(False)) == (refused, refused + ". Signing in with your browser may help: Settings", False)
    assert run(watch(True)) == (refused, refused + ". Is your browser signed in to YouTube?", False)


def test_a_links_address_is_not_asked_for_at_every_opening(clip, monkeypatch):
    asked, now, how = [], [100.0], [(480, False)]

    def resolve(source, lines, sound):
        asked.append((source, lines, sound))
        return str(clip), {}, f"Answer {len(asked)}", None

    kept = video.Kept(resolve, lambda: how[0], clock=lambda: now[0])
    assert kept("https://a")[2] == "Answer 1" and kept("https://a")[2] == "Answer 1" and len(asked) == 1
    now[0] += video.ADDRESS_GOOD - 1
    assert kept("https://a")[2] == "Answer 1"                # still young
    now[0] += 2
    assert kept("https://a")[2] == "Answer 2"                # addresses expire: asked for anew, and that one kept
    how[0] = (480, True)
    assert kept("https://a")[2] == "Answer 3" and asked[-1] == ("https://a", 480, True)      # with its sound: another answer
    assert kept("https://b")[2] == "Answer 4" and kept("https://b")[2] == "Answer 4"         # another link
    kept.forget()
    assert kept("https://b")[2] == "Answer 5"

    # A player: one question for a video that is opened three times (a jump, and its end) ...
    monkeypatch.setattr(video, "RETRY", 0.2)
    del asked[:]
    player = Player("https://example.invalid/watch", video.Kept(resolve, lambda: (480, False)))
    play(player, 0.4)
    player.seek(1.5)
    play(player, 1.0)
    assert player.opened == 3 and len(asked) == 1 and player.state == "playing"
    player.stop()
    time.sleep(0.1)

    # ... and a new one after a video that would not open: what was kept may be what is wrong
    answers = [("no such file.mp4", {}, "Gone", None), (str(clip), {}, "There", None)]
    del asked[:]

    def changing(source, lines, sound):
        asked.append(source)
        return answers[min(len(asked), 2) - 1]

    player = Player("https://example.invalid/watch", video.Kept(changing, lambda: (480, False)))
    play(player, 0.15)
    assert player.state == "failed" and len(asked) == 1
    play(player, 0.8)
    assert player.state == "playing" and player.title == "There" and len(asked) == 2
    player.stop()


# ---------------------------------------------------------------- where a video was (issue #55)
def kept_places() -> dict:
    path = video.config_dir() / video.PLACES_NAME
    return json.loads(path.read_text(encoding="utf8")) if path.is_file() else {}


async def pictures_of(mode, seconds):
    pictures, until = [], time.monotonic() + seconds
    while time.monotonic() < until:
        img = await mode.frame()
        if img is not None:
            pictures.append(img)
        await asyncio.sleep(mode.tick or 0.02)
    return pictures


def drawn(source, **values) -> Video:
    mode = Video({"source": str(source), **values})
    mode.direct = True
    return mode


def test_a_videos_place_is_kept_unless_it_is_at_an_end_or_the_video_short_or_endless(tmp_path):
    now = [1000.0]
    places = video.Places(tmp_path / "settings" / "video-places.json", clock=lambda: now[0])
    assert places.at("https://a") == 0.0 and not places.path.exists()            # nothing kept: from its beginning
    places.keep("https://a", 754.26, 3600.04)
    assert places.at("https://a") == 754.3
    assert json.loads(places.path.read_text(encoding="utf8")) == {"https://a": [754.3, 3600.0, 1000]}
    assert video.Places(places.path).at("https://a") == 754.3                    # the app's next start reads it
    places.keep("https://a", 3600.0 - video.PLACE_EDGE + 1, 3600.0)              # in its last seconds: from the beginning
    assert places.at("https://a") == 0.0 and json.loads(places.path.read_text(encoding="utf8")) == {}
    places.keep("https://a", 754.0, 3600.0)
    places.keep("https://a", video.PLACE_EDGE - 1, 3600.0)                       # ... and in its first: it has started again
    assert places.at("https://a") == 0.0
    places.keep("https://live", 5000.0, 0.0)                                     # a live stream: no length, nowhere to go back to
    places.keep("C:/Videos/A short one.mp4", 40.0, video.PLACE_LEAST - 1)
    assert places.at("https://live") == places.at("C:/Videos/A short one.mp4") == 0.0
    assert json.loads(places.path.read_text(encoding="utf8")) == {}
    for n in range(video.PLACES + 3):                                            # those played last, and no more
        now[0] += 60
        places.keep(f"https://v/{n}", 100.0 + n, 900.0)
    now[0] += 60
    places.keep("https://v/4", 500.0, 900.0)                                     # played again: it is the last one now
    assert list(json.loads(places.path.read_text(encoding="utf8"))) == [
        *(f"https://v/{n}" for n in range(3, video.PLACES + 3) if n != 4), "https://v/4"]
    assert places.at("https://v/4") == 500.0 and places.at("https://v/2") == 0.0
    places.path.write_text("not what was written", encoding="utf8")              # a file that cannot be read
    assert places.at("https://v/5") == 0.0
    places.keep("https://v/5", 300.0, 900.0)
    assert places.at("https://v/5") == 300.0
    places.path.write_text('{"https://x": "soon", "https://y": [1, 2], "https://z": [200, 900, 5]}', encoding="utf8")
    assert places.at("https://x") == places.at("https://y") == 0.0 and places.at("https://z") == 200.0


def test_a_video_goes_on_where_it_was_when_the_app_was_closed(clip, tmp_path, monkeypatch):
    monkeypatch.setattr(video, "PLACE_LEAST", 1.0)           # (the clip is two seconds long)
    monkeypatch.setattr(video, "PLACE_EDGE", 0.3)
    other = tmp_path / "Another one.mp4"
    shutil.copy(clip, other)

    async def watch():
        first = drawn(clip)
        await pictures_of(first, 1.0)
        left = first._player.position
        assert 0.6 < left < 1.3 and kept_places() == {}      # (written every twenty seconds, and when it is closed)
        await first.close()                                  # the engine does that when the app is closed
        at, length, _ = kept_places()[str(clip)]             # (a frame may have come between the look and the closing)
        assert left - 0.06 <= at <= left + 0.16 and 1.9 < length < 2.2

        second = drawn(other)                                # another video: from its beginning
        assert await pictures_of(second, 0.25) and second._player.position < 0.4
        await second.close()

        again = drawn(clip)                                  # the first one: where it was
        seen = await pictures_of(again, 0.3)
        assert seen and left - 0.1 <= again._player.position <= left + 0.45 and again._player.opened == 1
        assert seen[0].getpixel((20, 320))[0] > 60 + 4 * 20 * (left - 0.15)      # (the clip is brighter as it goes on)
        again._player.seek(1.85)                             # to its last moments, and closed there or just after
        await pictures_of(again, 0.35)
        await again.close()
        assert str(clip) not in kept_places()

        anew = drawn(clip)                                   # ... so it starts from its beginning
        assert await pictures_of(anew, 0.25) and anew._player.position < 0.4
        await anew.close()

    run(watch())


def test_a_videos_place_is_written_down_while_it_plays_and_once_while_it_stands(clip, monkeypatch):
    monkeypatch.setattr(video, "PLACE_LEAST", 1.0)
    monkeypatch.setattr(video, "PLACE_EDGE", 0.3)
    monkeypatch.setattr(video, "PLACE_EVERY", 0.15)
    notes, keep = [], video.Places.keep
    monkeypatch.setattr(video.Places, "keep", lambda self, source, at, duration: notes.append(at) or keep(self, source, at, duration))

    async def watch():
        mode = drawn(clip)
        await pictures_of(mode, 0.9)
        assert len(notes) >= 3 and notes == sorted(notes)
        there = kept_places()[str(clip)][0]
        assert 0.3 <= there <= mode._player.position         # the app could crash now: a moment is lost, not the video
        mode.act("pause")
        await pictures_of(mode, 0.3)
        del notes[:]
        await pictures_of(mode, 0.6)                         # it stands: nothing new to write
        assert notes == [] and kept_places()[str(clip)][0] == round(mode._player.position, 1)
        crashed = drawn(clip)                                # nobody closed the first one
        await pictures_of(crashed, 0.3)
        assert crashed._player.position >= there - 0.1
        mode._player.duration = 0.0                          # a live stream has no length: no place for it
        mode._noted = (0.0, -1.0)
        await mode.close()
        assert str(clip) not in kept_places()
        await crashed.close()

    run(watch())


def test_a_video_that_has_not_shown_a_picture_keeps_the_place_it_had(clip, monkeypatch):
    monkeypatch.setattr(video, "PLACE_LEAST", 1.0)
    monkeypatch.setattr(video, "PLACE_EDGE", 0.3)
    video.Places(video.config_dir() / video.PLACES_NAME).keep("https://example.invalid/watch", 1.2, 2.0)

    def unavailable(source, *how):
        raise RuntimeError("ERROR: [youtube] abc: Video unavailable")

    async def watch():
        mode = Video({"source": "https://example.invalid/watch"}, player=lambda source, resolve: Player(source, unavailable))
        mode.direct = True
        assert await pictures_of(mode, 0.3) == [] and "Video unavailable" in mode.status
        await mode.close()                                   # closed before it could play: it is nowhere
        assert kept_places()["https://example.invalid/watch"][0] == 1.2

    run(watch())


def test_the_app_closed_and_started_and_a_setting_changed_leave_the_video_where_it_was(clip, tmp_path, monkeypatch):
    """Through the engine, which closes its modes when the app is closed and when it makes them anew."""
    monkeypatch.setattr(video, "PLACE_LEAST", 1.0)
    monkeypatch.setattr(video, "PLACE_EDGE", 0.3)
    config = Config(tmp_path / "config.json")
    config.set("enabled", True)
    config.set("mode", "video")
    config.set_mode_setting("video", "source", str(clip))

    def started() -> engine.Engine:
        eng = engine.Engine(Config(tmp_path / "config.json"), use_device=False)
        eng._drawing = True                                  # as with a cooler that is drawn on: the video plays
        return eng

    async def first_run():
        eng = started()
        task = asyncio.ensure_future(eng._main())
        await asyncio.sleep(0.9)
        mode, left = eng._mode, eng._mode._player.position
        assert 0.4 < left < 1.2
        eng.config.set_mode_setting("video", "fit", "fit")   # a setting of the mode is changed: it is made anew
        eng.reload_mode()
        await asyncio.sleep(0.45)
        assert eng._mode is not mode and left - 0.1 <= eng._mode._player.position <= left + 0.6        # and goes on
        left = eng._mode._player.position
        eng.stop()                                           # the app is closed
        await task
        return left

    async def second_run(left):
        eng = started()
        task = asyncio.ensure_future(eng._main())
        await asyncio.sleep(0.45)
        at = eng._mode._player.position
        eng.stop()
        await task
        return at

    left = run(first_run())
    assert 0.6 < left < 1.65 and left - 0.1 <= kept_places()[str(clip)][0] <= left + 0.2
    assert left - 0.1 <= run(second_run(left)) <= left + 0.6


def test_a_link_is_asked_of_yt_dlp_for_a_stream_of_the_right_size(monkeypatch):
    asked = {}

    class Stand:
        def __init__(self, options):
            asked.update(options)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, link, download):
            asked["link"], asked["download"] = link, download
            return {"url": "https://stream.invalid/video", "title": "A title", "http_headers": {"User-Agent": "x", "Accept": "*/*"}}

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=Stand))
    address, options, title, sound = video.resolve("https://www.youtube.com/watch?v=abc", video.LINES["fit"])
    assert sound is None and "bestaudio" not in asked["format"]            # no sound unless asked for (test_sound.py)
    assert (address, title) == ("https://stream.invalid/video", "A title")
    assert options["headers"] == "User-Agent: x\r\nAccept: */*\r\n" and options["reconnect"] == "1"
    assert asked["download"] is False and asked["noplaylist"] and "height<=480" in asked["format"] and "720" not in asked["format"]


def test_a_file_is_its_own_address(clip):
    assert video.resolve(str(clip)) == (str(clip), {}, "A clip", None)
    assert not video.is_file("https://www.youtube.com/watch?v=abc") and not video.is_file(str(clip) + ".nothing")


# ---- the mode
def test_without_a_video_the_mode_says_what_it_wants():
    mode = Video({})
    assert run(mode.frame()) is None and mode.placeholder == ("Video", "Paste a YouTube link or choose a file")
    assert BY_ID["video"] is Video and Video.quality == video.QUALITY


def test_the_mode_plays_when_pictures_are_drawn(clip):
    async def watch():
        mode = Video({"source": f'"{clip}"', "fit": "fit"})        # as "Copy as path" gives it
        mode.direct = True
        pictures, until = [], time.monotonic() + 1.0
        while time.monotonic() < until:
            img = await mode.frame()
            if img is not None:
                pictures.append(img)
            await asyncio.sleep(mode.tick)
        await mode.close()
        return mode, pictures

    mode, pictures = run(watch())
    assert mode.tick == video.TICK and 14 <= len(pictures) <= 21     # every one of the clip's twenty a second
    assert all(p.size == (480, 640) for p in pictures)
    assert pictures[-1].getpixel((20, 320))[0] > pictures[0].getpixel((20, 320))[0] + 20      # it moved on
    assert mode.status.startswith("A clip · 0:0") and mode.status.endswith(" of 0:02")


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """Two seconds of a video with its picture between two black bars, as a film in a wide format has them."""
    path = tmp_path_factory.mktemp("video") / "A film.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=FPS)
        stream.width, stream.height, stream.pix_fmt = *SIZE, "yuv420p"
        for i in range(FPS * SECONDS):
            img = Image.new("RGB", SIZE, (0, 0, 0))
            img.paste((200, 120 + i, 60), (0, 24, SIZE[0], SIZE[1] - 24))
            for packet in stream.encode(av.VideoFrame.from_image(img)):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


def test_the_mode_cuts_the_bars_off_a_videos_picture_unless_it_is_to_leave_them(film):
    def top(picture):                                          # how bright the picture is near its upper edge
        return max(picture.getpixel((240, 30)))

    async def watch(**values):
        mode = Video({"source": str(film), **values})
        mode.direct = True

        async def pictures(count, until=None):
            """So many of the mode's pictures, or those up to the first that `until` holds for."""
            seen, late = [], time.monotonic() + 20
            while time.monotonic() < late and len(seen) < count:
                img = await mode.frame()
                if img is not None:
                    seen.append(img)
                    if until is not None and until(img):
                        break
                await asyncio.sleep(mode.tick)
            return seen

        first = await pictures(60, until=(lambda img: top(img) > 150) if mode.values["bars"] == "cut" else None)
        mode.values["bars"] = "keep"                           # (the setting reaches a mode that runs: the video goes on)
        kept = await pictures(5)
        mode.values["bars"] = "cut"
        again = await pictures(5) if first and top(first[-1]) > 150 else []
        await mode.close()
        return first, kept, again

    first, kept, again = run(watch())
    assert top(first[0]) < 40                                  # as the video is, until its bars are known,
    assert 2 <= len(first) <= 30 and top(first[-1]) > 150      # and half a second on the picture alone, from edge to edge
    assert len(kept) == 5 and all(top(picture) < 40 for picture in kept)
    assert len(again) == 5 and all(top(picture) > 150 for picture in again)        # (what was found is not forgotten meanwhile)
    setting = {s.key: s for s in Video.settings}["bars"]
    assert setting.default == "cut" and setting.live and [value for value, _ in setting.choices] == ["cut", "keep"]
    assert "bars" not in {s.key for s in BY_ID["tiktok"].settings}
    first, kept, again = run(watch(bars="keep"))
    assert len(first) == 60 and all(top(picture) < 40 for picture in first + kept)


def test_a_cooler_that_stores_gets_one_picture_and_the_reason(clip):
    async def watch():
        mode = Video({"source": str(clip)})
        pictures = []
        for _ in range(40):
            img = await mode.frame()
            if img is not None:
                pictures.append(img)
            await asyncio.sleep(0.02)
        return mode, pictures

    mode, pictures = run(watch())
    assert len(pictures) == 1 and pictures[0].size == (480, 640) and mode.tick is None
    assert "direct drawing" in mode.status
    assert not mode._player._wanted()                          # and the reading has been stopped


def test_a_video_that_cannot_be_played_says_why(tmp_path):
    async def watch():
        broken = tmp_path / "broken.mp4"
        broken.write_bytes(b"this is no video at all" * 100)
        mode = Video({"source": str(broken)})
        mode.direct = True
        for _ in range(30):
            assert await mode.frame() is None
            await asyncio.sleep(0.02)
        await mode.close()
        return mode

    mode = run(watch())
    assert mode.status.startswith("Cannot play it: ") and mode.placeholder[0] == "broken"


def test_the_engine_draws_a_modes_pictures_at_the_quality_it_asks_for(tmp_path, monkeypatch, cooler):
    cooler.direct = 2
    monkeypatch.setattr(engine, "_stored_count", lambda kind: 1)
    monkeypatch.setattr(engine, "DRAW_SETTLE", 0.0)
    qualities, real = [], device.encode_jpeg
    monkeypatch.setattr(device, "encode_jpeg", lambda img, quality=92, **how: (qualities.append(quality), real(img, quality, **how))[1])
    eng = engine.Engine(Config(tmp_path / "config.json"))
    eng.config.set("mode", "video")
    eng._make_mode()
    picture = Image.effect_noise((480, 640), 40).convert("RGB")
    for _ in range(3):
        eng._set_frame(picture)
        eng._device_step(True)
    assert cooler.draws >= 1 and qualities[-1] == video.QUALITY       # (the black ground before it is stored at 92)


# ------------------------------------------------------------------ threads (issue #53)
def native_threads() -> int:
    """Threads of this process, Python's and everybody else's. Windows only."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("thread", wintypes.DWORD), ("process", wintypes.DWORD),
                    ("base", wintypes.LONG), ("delta", wintypes.LONG), ("flags", wintypes.DWORD)]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snapshot = ctypes.c_void_p(kernel32.CreateToolhelp32Snapshot(0x4, 0))
    entry, me, count = Entry(ctypes.sizeof(Entry)), kernel32.GetCurrentProcessId(), 0
    more = kernel32.Thread32First(snapshot, ctypes.byref(entry))
    while more:
        count += entry.process == me
        more = kernel32.Thread32Next(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    return count


@pytest.mark.skipif(sys.platform != "win32", reason="counts threads the way Windows does")
def test_videos_of_many_sizes_leave_no_threads_behind():
    """ffmpeg gives a chain of filters a thread for every core unless told not to, and deephack keeps a
    chain for each size of video it has seen: on a PC with 32 cores that was 210 idle threads after seven
    sizes, and TikTok's videos come in many."""
    import av

    with video._graphs_lock:
        video._graphs.clear()
    before = native_threads()
    for width, height in ((320, 568), (360, 640), (540, 960), (576, 1024), (720, 1280), (640, 360), (854, 480)):
        frame = av.VideoFrame(width, height, "yuv420p")
        for plane in frame.planes:
            plane.update(bytes(plane.buffer_size))
        assert video.picture(frame, "fill").size == (480, 640) and video.picture(frame, "fit").size == (480, 640)
    assert len(video._graphs) >= 5 and all(graph.threads == 1 for (graph,) in video._graphs.values())
    assert native_threads() - before <= 4                    # (a thread or two of Python's own may come and go)


@pytest.mark.skipif(sys.platform != "win32", reason="counts threads the way Windows does")
def test_a_thread_that_makes_pictures_gets_no_threads_of_its_own():
    """PyAV keeps what turns a frame into RGB once for every Python thread that asks, and ffmpeg gives each
    of those threads of its own unless told not to: 15 on a PC with 32 cores. Pictures are made on asyncio's
    pool of threads, which has 32 there: 480 idle threads from the first seconds of a video on (#84)."""
    import threading

    frame = av.VideoFrame(854, 480, "yuv420p")
    for plane in frame.planes:
        plane.update(bytes(plane.buffer_size))
    one = video.picture(frame, "fill")                       # (the filters for this size are made: not counted)
    deep = av.VideoFrame(854, 480, "yuv420p10le")            # ten bits a pixel: turned into eight to be looked at for bars
    for plane in deep.planes:
        plane.update(bytes(plane.buffer_size))
    before, during = native_threads(), []

    def work() -> None:
        assert video.picture(frame, "fill").tobytes() == one.tobytes()
        assert video.lit(deep) is None and video.lit(frame) is None
        during.append(native_threads())

    worker = threading.Thread(target=work)
    worker.start()
    worker.join(20)
    assert during and during[0] - before <= 2, (before, during)           # the thread itself, and none for it


def test_filters_that_are_dropped_are_freed_soon_not_whenever_python_gets_to_it(monkeypatch, collector):
    """A graph of filters and its filters hold each other, so one that is dropped waits for Python's
    collector, and one that has lived for a while waits long: 66 MB of them after three hours of TikTok,
    0.7 MB a graph (#58). The collector is sent for."""
    import gc

    import av

    from deephack import filters

    def graphs() -> int:
        return sum(type(thing) is av.filter.Graph for thing in gc.get_objects())

    def see(sizes) -> None:
        for width, height in sizes:
            frame = av.VideoFrame(width, height, "yuv420p")
            for plane in frame.planes:
                plane.update(bytes(plane.buffer_size))
            video.picture(frame, "fill")

    monkeypatch.setattr(filters, "AFTER", 0.05)
    with video._graphs_lock:
        video._graphs.clear()
    collector.now()
    others = graphs()                            # (of other tests, should they still be about)
    gc.disable()                                 # nothing but the run that is sent for: by itself the collector may
    try:                                         # happen to come by in a test, which it did not in a night of TikTok
        see((320 + 16 * n, 640) for n in range(9))
        assert graphs() - others == 9
        see([(640, 320)])                        # one more than are kept: the nine are dropped
        assert len(video._graphs) == 1
        assert graphs() - others == 10           # they wait for the collector, which was sent for ...
        assert collector.run()                   # ... (and held until here: counting them is in its way)
        assert graphs() - others == 1
    finally:
        gc.enable()


def test_a_video_is_decoded_by_a_few_threads_not_one_for_every_core(clip, monkeypatch):
    import av

    counts, real = [], av.open

    def opening(*args, **kwargs):
        container = real(*args, **kwargs)
        decode = container.decode

        def decoding(*streams, **more):                      # as the player begins to decode: what did it set?
            counts.extend(stream.thread_count for stream in streams if stream.type == "video")
            return decode(*streams, **more)

        try:
            container.decode = decoding
        except AttributeError:                               # a container that takes no such thing: ask it now
            counts.extend(stream.thread_count for stream in container.streams.video)
        return container

    monkeypatch.setattr(av, "open", opening)
    player = Player(str(clip))
    play(player, 0.4)
    player.stop()
    assert player.latest()[1] is not None                    # it plays
    assert video.DECODERS <= 4
    with real(str(clip)) as container:                       # and the name deephack sets is one PyAV has
        stream = container.streams.video[0]
        stream.thread_count = video.DECODERS
        assert stream.thread_count == video.DECODERS
    assert "video.thread_count = DECODERS" in Path(video.__file__).read_text(encoding="utf8")


# ------------------------------------------------------------------ as many pictures as the video has (issue #47)
def test_a_picture_may_be_as_large_as_the_cooler_takes_in_a_frames_time():
    assert video.TICK < 1 / video.MOST_A_SECOND                       # asked more often than any video has a picture
    assert 20_000 < video.room_for(30) < 24_000 < video.room_for(25) < 30_000
    assert video.room_for(60) == video.room_for(30) == video.room_for(0)      # 60 a second is not tried; unknown: as 30


def test_the_quality_gives_way_before_the_number_of_pictures_does():
    room = video.room_for(30)
    assert video.quality_for(65, room * 2, 30) == 62                  # too large: a little less sharp
    assert video.quality_for(65, room, 30) == 65 == video.quality_for(65, 0, 30)      # it fits (or nothing was sent yet)
    assert video.quality_for(50, room // 2, 30) == 51                 # room again: a little sharper
    assert video.quality_for(video.QUALITY, 1000, 30) == video.QUALITY                # never more than the best
    quality = video.QUALITY
    for _ in range(40):
        quality = video.quality_for(quality, room * 3, 30)
    assert quality == video.LEAST_QUALITY                             # ... nor less than the least
    assert video.quality_for(65, room * 1.2, 25) == 65                # a video of 25 a second has more room
    # the patch from version 9 takes the bytes faster, and then the panel's turn of 36 ms is what counts
    assert video.room_for(30, fast=True) == video.room_for(25, fast=True) == video.FAST_ROOM > room * 1.4
    assert video.quality_for(60, room * 1.1, 30, fast=True) == 61 and video.quality_for(60, room * 1.1, 30) == 57
    assert video.quality_for(60, video.FAST_ROOM * 1.1, 30, fast=True) == 57
    assert video.quality_for(video.QUALITY, 1000, 30, fast=True) == video.QUALITY + 1            # and sharper than before,
    assert video.quality_for(video.FAST_QUALITY, 1000, 30, fast=True) == video.FAST_QUALITY      # up to a point
    assert video.quality_for(video.FAST_QUALITY, 1000, 30) == video.FAST_QUALITY                 # (never pulled down for room)
    # from version 12 a picture is on the glass every turn of the panel: a frame has all the time its video gives it
    every = device.TURN
    assert 27_000 < video.room_for(30, True, every) < 29_000 and 33_000 < video.room_for(25, True, every) < 35_000
    assert video.room_for(60, True, every) == video.room_for(30, True, every)                    # 60 a second is still not tried
    assert 14_000 < video.room_for(55.4, True, every, most=55.4) < 16_000                         # ... unless it is asked for
    assert video.room_for(25, True, device.SLOW_TURN) == video.FAST_ROOM and video.room_for(25, False, every) == video.room_for(25)


def test_the_engine_tells_a_mode_how_large_its_picture_was(tmp_path, monkeypatch, cooler):
    cooler.direct = 2
    monkeypatch.setattr(engine, "_stored_count", lambda kind: 1)
    monkeypatch.setattr(engine, "DRAW_SETTLE", 0.0)
    eng = engine.Engine(Config(tmp_path / "config.json"))
    eng.config.set("mode", "video")
    eng._make_mode()
    assert eng._mode.sent_bytes == 0
    picture = Image.effect_noise((480, 640), 40).convert("RGB")
    for _ in range(3):
        eng._set_frame(picture)
        eng._device_step(True)
    assert cooler.draws >= 1
    assert eng._mode.sent_bytes == len(device.encode_jpeg(picture, quality=video.QUALITY, tuned=True))     # the JPEG as it went out


def test_the_mode_makes_its_pictures_smaller_when_they_are_too_large(clip):
    async def watch():
        mode = Video({"source": str(clip)})
        mode.direct = True
        seen = []
        until = time.monotonic() + 0.8
        while time.monotonic() < until:
            if await mode.frame() is not None:
                mode.sent_bytes = 90_000                              # as the engine would say of a busy picture
                seen.append(mode.quality)
            await asyncio.sleep(mode.tick)
        await mode.close()
        return mode, seen

    mode, seen = run(watch())
    assert len(seen) > 5 and seen[-1] < seen[0] <= video.QUALITY and seen[-1] >= video.LEAST_QUALITY
    assert Video.quality == video.QUALITY                             # the next video starts at its best again
    assert mode._player.rate == pytest.approx(FPS)


# ---- Pause, and ten seconds back or forward
def test_a_paused_player_holds_its_picture_and_goes_on_from_there(clip):
    player = Player(str(clip))
    play(player, 0.5)
    player.pause(True)
    time.sleep(0.1)
    held = player.position
    assert 0.2 < held < 0.9
    assert play(player, 0.4)[-1][1] == held                  # asked for all the while: it stands
    player.pause(False)
    after = play(player, 0.4)
    assert held + 0.2 < after[-1][1] < held + 0.7            # on from where it stood, not from where it would be
    player.stop()


def test_the_mode_pauses_and_jumps(clip):
    async def frames(mode, seconds):
        pictures, until = [], time.monotonic() + seconds
        while time.monotonic() < until:
            img = await mode.frame()
            if img is not None:
                pictures.append(img)
            await asyncio.sleep(mode.tick)
        return pictures

    async def watch():
        mode = Video({"source": str(clip)})
        mode.direct = True
        assert dict(Video.actions)["pause"] == "Pause" and {"back", "forward"} <= set(dict(Video.actions))
        assert {s.action: s.default for s in Video.settings if s.kind == "shortcut"} == {
            "pause": "", "back": "", "forward": "", "mute": "", "next": "", "previous": ""}      # keys for them where they are set
        mode.act("forward")                                  # nothing plays yet: nothing to jump in
        assert len(await frames(mode, 0.5)) >= 5
        mode.act("pause")
        await frames(mode, 0.15)
        held = mode._player.position
        assert await frames(mode, 0.4) == [] and mode._player.position == held and mode.status.endswith(" · paused")
        mode.act("forward")                                  # a clip of two seconds: to a second before its end
        there = await frames(mode, 1.0)
        assert len(there) == 1 and 0.95 <= mode._player.position <= 1.1 and "paused" in mode.status      # and it stays paused
        assert there[0].getpixel((20, 320))[0] > 130         # (the clip is brighter as it goes on: 60 at first, 140 there)
        mode.act("pause")
        assert len(await frames(mode, 0.4)) >= 4 and mode._player.position > 1.2 and "paused" not in mode.status
        mode.act("back")
        await frames(mode, 0.4)
        assert mode._player.position < 0.6                   # ten seconds back from there: its beginning
        await mode.close()

    run(watch())


# ---------------------------------------------------------------- a playlist
LIST = "https://www.youtube.com/watch?v=green&list=PLcolours"
ALONE = "https://www.youtube.com/playlist?list=PLcolours"
COLOURS = {"red": (200, 0, 0), "green": (0, 200, 0), "blue": (0, 0, 200)}


@pytest.fixture(scope="module")
def colours(tmp_path_factory):
    """Three videos of one second each: red, green, blue. Where each is, by its name."""
    folder, made = tmp_path_factory.mktemp("playlist"), {}
    for name, colour in COLOURS.items():
        made[name] = folder / f"{name}.mp4"
        with av.open(str(made[name]), "w") as out:
            stream = out.add_stream("mpeg4", rate=FPS)
            stream.width, stream.height, stream.pix_fmt = *SIZE, "yuv420p"
            for _ in range(FPS):
                for packet in stream.encode(av.VideoFrame.from_image(Image.new("RGB", SIZE, colour))):
                    out.mux(packet)
            for packet in stream.encode():
                out.mux(packet)
    return made


def colour_of(picture) -> str:
    """Which of the three videos a picture is of; "none": a picture that is no video's (words on black)."""
    r, g, b = picture.getpixel((240, 320))
    return "none" if max(r, g, b) - min(r, g, b) < 60 else max((("red", r), ("green", g), ("blue", b)), key=lambda c: c[1])[0]


class YouTube:
    """YouTube, stood in for: a playlist of the three videos, and where each of them is. `down`: its list
    does not come. `not_there`: what it says of a video in place of handing it out. `slow`: the seconds
    it takes to say where a video is. `ahead`: how long before a video's end the next one is asked for
    (video.AHEAD); not at all unless a test is about that, so that each video is asked for at its turn."""

    def __init__(self, monkeypatch, colours, not_there=None, slow=0.0, ahead=0.0):
        self.colours, self.not_there, self.slow, self.down = colours, dict(not_there or {}), slow, False
        self.lists, self.videos = [], []
        monkeypatch.setattr(video, "listing", self.listing)
        monkeypatch.setattr(video, "resolve", self.resolve)
        monkeypatch.setattr(video, "AHEAD", ahead)

    def listing(self, link, most=None):
        self.lists.append(link)
        if self.down:
            raise OSError("no connection")
        return "Colours", [video.Entry(name, video.WATCH + name, f"The {name} one", 1.0) for name in COLOURS]

    def resolve(self, link, lines=720, sound=False):
        name = video.named(link)[1]
        self.videos.append(name)
        time.sleep(self.slow)
        if name in self.not_there:
            raise video.LinkError(self.not_there[name])
        return str(self.colours[name]), {}, f"The {name} one", None


async def shown(mode, seconds, presses=(), until=None, to=None):
    """Run the mode as the engine would, for so long, or until something is so, or until the video of the
    colour `to` is on screen; what was on screen, as (seconds, colour) whenever it changed."""
    seen, started, presses = [], time.monotonic(), list(presses)
    while (now := time.monotonic() - started) < seconds:
        while presses and now >= presses[0][0]:
            mode.act(presses.pop(0)[1])
        picture = await mode.frame()
        if picture is not None and (not seen or seen[-1][1] != colour_of(picture)):
            seen.append((round(now, 2), colour_of(picture)))
        if (until is not None and until()) or (seen and seen[-1][1] == to):
            break
        await asyncio.sleep(mode.tick or 0.05)
    return seen


def test_a_link_names_a_playlist_a_video_or_both():
    assert video.named("https://www.youtube.com/watch?v=FGBhQbmPwH8&list=PLTT7zbo") == ("PLTT7zbo", "FGBhQbmPwH8")
    assert video.named(ALONE) == ("PLcolours", "") and video.named(LIST) == ("PLcolours", "green")
    assert video.named(" https://youtu.be/L93-7vRfxNs?list=PLTT7zbo&index=2 ") == ("PLTT7zbo", "L93-7vRfxNs")
    assert video.named("music.youtube.com/watch?list=RDabc&v=abc&start_radio=1") == ("RDabc", "abc")      # one of its mixes
    assert video.named("https://www.youtube.com/watch?v=abc") == ("", "abc")
    assert video.named("https://www.youtube.com/shorts/abc?feature=share") == ("", "abc")
    assert video.named("https://www.youtube.com/embed/videoseries?list=PLx") == ("PLx", "")
    assert video.named("https://vimeo.com/showcase/1?list=PLx&v=abc") == ("", "")         # another site: not known here
    assert video.named(r"C:\Videos\youtube.com watch v=abc&list=PLx.mp4") == ("", "")


def test_a_playlists_videos_are_asked_for_as_a_list_and_not_each_for_itself(monkeypatch):
    asked = []

    class Stand:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, link, download):
            asked.append((link, download, self.options))
            if not self.options.get("extract_flat"):
                return {"url": "https://stream.invalid/" + link.rpartition("=")[2], "title": "A title"}
            return {"_type": "playlist", "title": "Colours", "entries": [
                {"id": "red", "url": video.WATCH + "red", "title": "The red one", "duration": 61},
                {"id": "gone", "url": video.WATCH + "gone", "title": "[Deleted video]", "duration": None},
                {"id": "shut", "url": video.WATCH + "shut", "title": "[Private video]"},
                None,
                {"id": "blue", "url": video.WATCH + "blue", "title": "The blue one", "duration": None}]}

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=Stand))
    title, entries = video.listing(LIST)
    assert title == "Colours" and entries == [video.Entry("red", video.WATCH + "red", "The red one", 61.0),
                                              video.Entry("blue", video.WATCH + "blue", "The blue one", 0.0)]
    link, download, options = asked[0]
    assert link == LIST and download is False and options["extract_flat"] == "in_playlist"
    assert options["noplaylist"] is False and options["playlistend"] == video.LIST_MOST
    video.listing("https://www.youtube.com/watch?v=red&list=RDred&start_radio=1")       # one of YouTube's mixes has no end
    assert asked[1][2]["playlistend"] == video.MIX_MOST

    # where one video is wanted of a link to the playlist alone: its first, and the list is not gone through for that
    del asked[:]
    assert video.resolve(ALONE)[0] == "https://stream.invalid/red"
    assert [(link, options.get("playlistend"), options["noplaylist"]) for link, _, options in asked] == [
        (ALONE, 1, False), (video.WATCH + "red", None, True)]
    del asked[:]
    assert video.resolve(LIST)[0] == "https://stream.invalid/PLcolours"                  # ... and of one to a video in it,
    assert [(link, options["noplaylist"]) for link, _, options in asked] == [(LIST, True)]        # as it always was: that video


def test_a_playlist_goes_from_video_to_video_and_round():
    names, asked, now, come = ["red", "green", "blue"], [], [1000.0], threading.Event()

    def ask(link):
        asked.append(link)
        assert come.wait(5)
        if names == ["down"]:
            raise OSError("no connection")
        return "Colours", [video.Entry(name, video.WATCH + name, f"The {name} one") for name in names]

    def listed(link=LIST, **more):
        return video.Playlist(link, ask=ask, clock=lambda: now[0], **more)

    def there(playlist):                                     # the thread that asks for the list has it
        playlist._asking.join(5)
        return playlist

    # the video the link is to plays before the list has come, and until then there is no other
    colours = listed()
    assert colours.current() == video.Entry("green", video.WATCH + "green") and colours.number() is None
    assert not colours.step(+1) and colours.current().id == "green" and colours.following("green") is None
    come.set()
    assert there(colours).current().title == "The green one" and colours.number() == (2, 3) and colours.title == "Colours"
    assert colours.following("green").id == "blue" and colours.step(+1) and colours.current().id == "blue"
    assert colours.following("blue").id == "red" and colours.following("green") is None      # (it is at another one already)
    assert colours.step(+1) and colours.current().id == "red" and colours.number() == (1, 3)       # after the last, the first
    assert colours.step(-1) and colours.current().id == "blue"                                       # ... and the other way
    assert asked == [LIST]
    # ... and after the last the list is asked for anew when it is old: there is one more video in it
    now[0] += video.LIST_GOOD + 1
    names.append("white")
    assert colours.step(+1) and colours.current().id == "red"
    assert there(colours).number() == (1, 4) and asked == [LIST, LIST]
    names.remove("red")                                      # the one that plays is no longer in it: it plays all the same
    now[0] += video.LIST_GOOD + 1
    colours.step(-1), colours.step(+1)
    assert there(colours).current() == video.Entry("red", video.WATCH + "red") and colours.number() is None
    assert colours.step(+1) and colours.current().id == "green" and colours.number() == (1, 3)

    # where it was when the app was closed, in place of the video the link is to
    again = listed(at="blue")
    assert again.current().id == "blue" and there(again).current().title == "The blue one" and again.number() == (2, 3)
    # a video the list has not got plays, and the list's first is next (before it, its last)
    other = listed("https://www.youtube.com/watch?v=black&list=PLcolours")
    assert other.current().id == "black" and there(other).current().id == "black" and other.number() is None
    assert other.following("black").id == "green"
    assert other.step(-1) and other.current().id == "white" and other.step(+1) and other.current().id == "green"

    # a link to the playlist alone has nothing to play until the list is there: it is waited for
    assert listed(ALONE).current().id == "green"
    names[:] = ["down"]
    alone, before = listed(ALONE), len(asked)
    for _ in range(2):                                       # (asked for again every time the video is)
        with pytest.raises(video.LinkError, match="no connection"):
            alone.current()
    assert len(asked) == before + 2 and not alone.step(+1)
    names[:] = []                                            # no videos in it
    with pytest.raises(video.LinkError, match="no videos that can be played"):
        listed(ALONE).current()
    empty, before = listed(), len(asked)                     # ... and with a video named: that one, and the list is not
    empty.current()                                          # asked for over and over
    now[0] += video.LIST_RETRY + 1
    assert there(empty).current().id == "green" and empty.number() is None and not empty.step(+1) and len(asked) == before + 1

    # a list that would not come is asked for again, a minute later
    names[:] = ["down"]
    late, before = listed(), len(asked)
    assert late.current().id == "green" and there(late).current().id == "green" and len(asked) == before + 1
    now[0] += video.LIST_RETRY + 1
    names[:] = ["green", "blue"]
    assert late.current().id == "green" and there(late).number() == (1, 2) and len(asked) == before + 2


def test_a_playlists_place_is_the_video_it_was_at_whatever_the_place_in_it(tmp_path):
    path = tmp_path / "settings" / "video-places.json"
    places = video.Places(path, clock=lambda: 1000.0)
    places.keep(LIST, 300.0, 600.0, "blue")
    assert (places.at(LIST), places.which(LIST)) == (300.0, "blue")
    places.keep(LIST, 5.0, 60.0, "red")                      # a short video, at its beginning: that video, from there
    assert (places.at(LIST), places.which(LIST)) == (0.0, "red")
    places.keep("a video", 300.0, 600.0)                     # one video's place is what it was
    assert json.loads(path.read_text(encoding="utf8")) == {LIST: [0.0, 60.0, 1000, "red"], "a video": [300.0, 600.0, 1000]}
    assert places.which("a video") == "" and places.which("nothing") == ""
    path.write_text(json.dumps({LIST: [10.0, 60.0, 1000, 7], "a video": [300.0, 600.0, 1000]}), encoding="utf8")
    assert (places.at(LIST), places.which(LIST)) == (0.0, "") and places.at("a video") == 300.0       # not believed


def test_the_mode_plays_a_playlists_videos_one_after_the_other(colours, monkeypatch):
    youtube = YouTube(monkeypatch, colours)
    mode = drawn(LIST)
    seen = run(shown(mode, 8.0, to="red"))                   # (until it shows, however long this machine takes to open one)
    assert [colour for _, colour in seen] == ["green", "blue", "red"]           # from the one the link is to, and round
    assert 0.7 < seen[1][0] - seen[0][0] < 2.5 and 0.7 < seen[2][0] - seen[1][0] < 2.5       # each for its second
    assert mode.status.startswith("The red one · 0:0") and mode.status.endswith(" of 0:01 · video 1 of 3")
    assert youtube.lists == [LIST] and youtube.videos == ["green", "blue", "red"]
    run(mode.close())
    assert dict(Video.actions)["next"] == "Next" and dict(Video.actions)["previous"] == "Previous"

    alone = drawn(ALONE)                                     # a link to the playlist alone: from its first
    seen = run(shown(alone, 8.0, to="green"))
    assert [colour for _, colour in seen] == ["red", "green"] and alone.status.endswith(" · video 2 of 3")
    run(alone.close())


def test_or_the_one_video_over_and_over(colours, monkeypatch):
    youtube = YouTube(monkeypatch, colours)
    mode = drawn(LIST, list="one")
    seen = run(shown(mode, 2.4, presses=[(0.3, "next")]))
    assert [colour for _, colour in seen] == ["green"] and mode._player.opened >= 2 and youtube.lists == []
    assert mode.status.startswith("The green one · 0:0") and mode.status.endswith(" of 0:01")
    run(mode.close())


def test_next_and_previous_go_through_a_playlist(colours, monkeypatch):
    YouTube(monkeypatch, colours)
    mode = drawn(LIST)
    pressed = [(0.5, "next"), (1.0, "next"), (1.5, "pause"), (1.7, "previous"), (2.2, "previous"), (2.7, "nothing")]
    seen = run(shown(mode, 3.0, presses=pressed))
    assert [colour for _, colour in seen] == ["green", "blue", "red", "blue", "green"]
    for (at, _), press in zip(seen[1:], (0.5, 1.0, 1.7, 2.2)):         # the next one is on within a moment of the press,
        assert 0 <= at - press < 0.4                                    # also when the last one was paused
    assert "paused" not in mode.status and mode.status.endswith(" · video 2 of 3")
    run(mode.close())


def test_without_a_playlist_previous_is_the_videos_beginning_and_next_is_nothing(clip):
    async def watch():
        mode = drawn(clip)
        await pictures_of(mode, 0.9)
        mode.act("next")
        await pictures_of(mode, 0.2)
        assert mode._player.position > 0.8 and mode._player.opened == 1
        mode.act("previous")
        await pictures_of(mode, 0.3)
        assert mode._player.position < 0.5 and mode._player.opened == 2
        await mode.close()

    run(watch())


def test_a_video_of_the_list_that_is_not_there_is_passed_over(colours, monkeypatch):
    youtube = YouTube(monkeypatch, colours, not_there={"blue": "blue: Video unavailable. This video is not available"})
    mode = drawn(LIST)
    seen = run(shown(mode, 1.7))
    assert [colour for _, colour in seen] == ["green", "red"] and youtube.videos == ["green", "blue", "red"]
    assert 0.7 < seen[1][0] - seen[0][0] < 1.6 and mode.status.endswith(" · video 1 of 3")
    run(mode.close())
    for said in ("abc: Private video. Sign in if you've been granted access to this video",
                 "abc: This video has been removed by the uploader", "abc: This video is no longer available",
                 "abc: Sign in to confirm your age. This video may be inappropriate for some users.",
                 "abc: Join this channel to get access to members-only content like this video",
                 "abc: Premieres in 3 hours", "abc: This live event will begin in 2 days.",
                 "abc: Video unavailable. The uploader has not made this video available in your country"):
        assert video.GONE.search(said), said
    for said in (video.BOT, video.ytdlp.NEEDS_RUNTIME, "abc: Requested format is not available. Use --list-formats",
                 "Unable to download API page: <urlopen error [Errno 11001] getaddrinfo failed>", "timed out"):
        assert not video.GONE.search(said), said             # YouTube not answering, or not us: the video may be there


def test_youtube_refusing_this_pc_does_not_use_a_playlist_up(colours, monkeypatch):
    youtube = YouTube(monkeypatch, colours, not_there={"blue": video.BOT})
    mode = drawn(LIST)
    seen = run(shown(mode, 2.0))
    assert [colour for _, colour in seen] == ["green"] and youtube.videos == ["green", "blue"]
    assert mode._list.number() == (3, 3) and mode.status == f"Cannot play it: {video.BOT}"       # the same one is next
    run(mode.close())


def test_a_video_of_the_list_whose_stream_will_not_open_is_passed_over_at_the_third_try(colours, tmp_path, monkeypatch):
    monkeypatch.setattr(video, "RETRY", 0.05)
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"no video" * 200)
    youtube = YouTube(monkeypatch, {**colours, "blue": broken})
    mode = drawn(LIST)
    seen = run(shown(mode, 8.0, to="red"))
    assert [colour for _, colour in seen if colour != "none"] == ["green", "red"]
    assert youtube.videos == ["green", "blue", "blue", "blue", "red"] and mode.status.endswith(" · video 1 of 3")
    run(mode.close())


def test_a_playlist_goes_on_with_the_video_it_was_at_and_where_in_it(colours, monkeypatch):
    monkeypatch.setattr(video, "PLACE_LEAST", 0.5)           # (its videos are a second long)
    monkeypatch.setattr(video, "PLACE_EDGE", 0.2)
    YouTube(monkeypatch, colours)

    async def watch():
        first = drawn(LIST)
        seen = await shown(first, 5.0, until=lambda: first._list.number() == (3, 3) and 0.3 < first._player.position < 0.7)
        assert [colour for _, colour in seen] == ["green", "blue"]
        left = first._player.position
        await first.close()                                  # in the second video it played, a part of it seen
        at, length, _, which = kept_places()[LIST]
        assert which == "blue" and left - 0.06 <= at <= left + 0.16 and 0.9 < length < 1.2

        again = drawn(LIST)                                  # that video, there
        seen = await shown(again, 0.3)
        assert [colour for _, colour in seen] == ["blue"] and left - 0.1 <= again._player.position <= left + 0.45
        assert again._list.number() == (3, 3) and again._player.opened == 1
        seen = await shown(again, 5.0, until=lambda: again._list.number() == (1, 3) and again._player.position < 0.2
                           and again._sent[0].id == "red" and again._player.latest()[0] > again._sent[1])
        await again.close()                                  # at the beginning of the one after it: that one, from there
        assert kept_places()[LIST][0] == 0.0 and kept_places()[LIST][3] == "red"

        last = drawn(LIST)                                   # sent to a video and closed before it showed a picture: that
        await shown(last, 5.0, until=lambda: last._player.position > 0.3)       # one, and not at the last one's place
        last._sent = (video.Entry("green", video.WATCH + "green"), last._player.latest()[0])
        await last.close()
        assert kept_places()[LIST][0] == 0.0 and kept_places()[LIST][3] == "green"

    run(watch())


def test_a_list_that_will_not_come_leaves_the_one_video_playing(colours, monkeypatch):
    youtube = YouTube(monkeypatch, colours)
    youtube.down = True

    async def watch():
        mode = drawn(LIST)
        seen = await shown(mode, 8.0, presses=[(0.4, "next")], until=lambda: mode._player.opened >= 2 and mode._player.position > 0.3)
        assert [colour for _, colour in seen] == ["green"] and youtube.lists == [LIST]      # again at its end, and Next is nothing
        assert mode.status.startswith("The green one · 0:0") and mode.status.endswith(" of 0:01")
        monkeypatch.setattr(video, "LIST_RETRY", 0.0)        # ... until it does come: asked for again when the video is
        youtube.down = False
        seen = await shown(mode, 8.0, to="blue")             # (its picture, not the list's word alone: that says the
        assert seen[-1][1] == "blue" and mode._list.number() == (3, 3) and len(youtube.lists) >= 2       # third before it shows)
        await mode.close()

        youtube.down = True                                  # the playlist alone, and no list: nothing to play
        alone = drawn(ALONE)
        assert await shown(alone, 8.0, until=lambda: alone.status.startswith("Cannot")) == []
        assert alone.status == "Cannot play it: no connection"
        await alone.close()

    run(watch())


def test_a_playlists_next_video_is_asked_for_before_this_one_ends(colours, monkeypatch):
    """Or the last picture stands for as long as YouTube takes to say where the next video is."""
    youtube = YouTube(monkeypatch, colours, slow=1.0, ahead=video.AHEAD)
    mode = drawn(LIST)
    seen = run(shown(mode, 10.0, to="red"))
    assert [colour for _, colour in seen] == ["green", "blue", "red"]
    assert seen[1][0] - seen[0][0] < 1.6 and seen[2][0] - seen[1][0] < 1.6       # a second each, and not YouTube's second more
    assert youtube.videos[:3] == ["green", "blue", "red"] and youtube.videos.count("blue") == youtube.videos.count("red") == 1
    run(mode.close())

    # Next while that asking is on its way: it is waited for, and the video is not asked for a second time
    youtube = YouTube(monkeypatch, colours, slow=1.0, ahead=video.AHEAD)
    mode = drawn(LIST + "&index=2")
    seen = run(shown(mode, 10.0, presses=[(1.5, "next")], to="blue"))
    assert [colour for _, colour in seen] == ["green", "blue"] and youtube.videos.count("blue") == 1
    run(mode.close())

    # one that is not there is not asked for again at its turn, and the one after it plays
    youtube = YouTube(monkeypatch, colours, ahead=video.AHEAD,
                      not_there={"blue": "blue: Video unavailable. This video is not available"})
    mode = drawn(LIST + "&index=3")
    seen = run(shown(mode, 10.0, to="red"))
    assert [colour for _, colour in seen] == ["green", "red"] and youtube.videos.count("blue") == 1
    run(mode.close())

    # one YouTube would not say anything of is asked for again
    youtube = YouTube(monkeypatch, colours, ahead=video.AHEAD, not_there={"blue": video.BOT})
    mode = drawn(LIST + "&index=4")
    seen = run(shown(mode, 10.0, until=lambda: mode.status.startswith("Cannot")))
    assert [colour for _, colour in seen] == ["green"] and youtube.videos == ["green", "blue", "blue"]
    assert mode.status == f"Cannot play it: {video.BOT}"
    run(mode.close())
