"""The engine on a cooler with the direct drawing firmware: a mode's pictures are drawn from USB, not stored."""
import random
import re

import pytest
from PIL import Image

from deephack import device, engine, firmware
from deephack.config import GIF_SLOT_ID, SLOT_ID, Config, gif_id
from deephack.modes.base import Animation, Part

RED, BLUE = Image.new("RGB", (480, 640), "#a02020"), Image.new("RGB", (480, 640), "#2040b0")


def _drawn(picture):
    return ("drawn", engine.frame_jpeg(picture))


def _engine(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "_stored_count", lambda kind: 1)          # the official app's one still, one animation
    monkeypatch.setattr(engine, "DRAW_SETTLE", 0.0)
    eng = engine.Engine(Config(tmp_path / "config.json"))
    eng._make_mode()
    return eng


def _show(eng, frame, steps=2, enabled=True):
    eng._set_frame(frame)
    for _ in range(steps):
        eng._device_step(enabled)


def _is_black(picture):
    return sum(picture.resize((1, 1)).getpixel((0, 0))) < 12


def test_pictures_are_drawn_and_only_the_ground_is_stored(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    eng = _engine(tmp_path, monkeypatch)
    states = []
    eng.stateChanged.connect(states.append)
    _show(eng, RED)
    assert cooler.screen == _drawn(RED) and cooler.shown == ("jpg", 1)
    assert cooler.flash_writes == 1 and _is_black(cooler.still(1))        # what the frames are drawn over
    assert eng.config.get("ground") and eng.config.get("slot_index") == 1
    _show(eng, BLUE, steps=1)                                             # at once: no wait between two pictures
    assert cooler.screen == _drawn(BLUE) and cooler.flash_writes == 1 and cooler.draws == 2
    eng._emit_state(True)
    assert states[-1]["drawn"] and not states[-1]["pending"] and states[-1]["last_upload"]

    again = _engine(tmp_path, monkeypatch)                                # after a restart nothing is stored at all
    _show(again, RED)
    assert cooler.screen == _drawn(RED) and cooler.flash_writes == 1


def test_a_picture_left_in_our_slot_is_replaced_by_the_ground(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    cooler.stills.append([SLOT_ID, device.encode_jpeg(RED)])              # stored by an earlier deephack
    eng = _engine(tmp_path, monkeypatch)
    eng.config.set("slot_index", 1)
    _show(eng, BLUE)
    assert len(cooler.stills) == 2 and _is_black(cooler.still(1)) and cooler.flash_writes == 1
    assert cooler.screen == _drawn(BLUE)


def test_an_unchanged_picture_is_sent_again_now_and_then(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, RED, steps=4)
    assert cooler.draws == 1
    monkeypatch.setattr(engine, "REDRAW_STILL", 0.0)
    eng._device_step(True)
    assert cooler.draws == 2 and cooler.screen == _drawn(RED)


def test_a_picture_too_large_for_the_firmware_is_drawn_at_a_lower_quality(tmp_path, monkeypatch, cooler):
    noise = Image.frombytes("RGB", (480, 640), random.Random(1).randbytes(480 * 640 * 3))
    assert len(device.encode_jpeg(noise, quality=92)) > device.DIRECT_MAX
    assert len(engine.frame_jpeg(noise)) <= device.DIRECT_MAX
    assert engine.frame_jpeg(RED) == device.encode_jpeg(RED, quality=92, tuned=True)   # as good as a stored one when it fits
    cooler.direct = True
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, noise)
    assert cooler.screen == _drawn(noise)


def _played(picture):
    return ("drawn", engine.frame_jpeg(picture, engine.PLAY_QUALITY))


def test_an_animation_is_played_from_here_frame_by_frame(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    clock = [5000.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: clock[0])
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, Animation([RED, BLUE, BLUE, RED], 400))                    # a tenth of a second per frame
    assert cooler.screen == _played(RED) and cooler.flash_writes == 1 and not cooler.gifs
    assert eng._again == pytest.approx(0.1)                               # when the next frame is due

    def later(seconds):
        clock[0] += seconds
        eng._device_step(True)
        return cooler.screen, cooler.draws

    assert later(0.1) == (_played(BLUE), 2)
    assert later(0.1) == (_played(BLUE), 2)                               # the same picture again: not sent
    assert later(0.04) == (_played(BLUE), 2) and eng._again == pytest.approx(0.06)
    assert later(0.06) == (_played(RED), 3)
    assert later(0.1) == (_played(RED), 3)                                # round to the first frame, the same picture
    assert later(0.1) == (_played(BLUE), 4)
    eng._emit_state(True)
    assert eng._last_state["drawn"] and not eng._last_state["pending"]
    assert cooler.flash_writes == 1 and cooler.shown == ("jpg", 1)        # over the ground still, never an animation

    _show(eng, RED, steps=1)                                              # a picture after it: no detour needed
    assert cooler.screen == _drawn(RED)


def test_deepcools_own_firmware_gets_its_animations_stored(tmp_path, monkeypatch, cooler):
    cooler.gifs.append(["app-gif-0", [], 1000])
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, Animation([RED, BLUE], 400))
    assert cooler.screen == ("gif", 1) and cooler.flash_writes == 2 and cooler.draws == 0 and eng._again is None


def test_an_animation_of_another_pace_is_stored_beside_the_first_not_over_it(tmp_path, monkeypatch, cooler):
    """The firmware settles an animation's pace when it makes its folder: what is stored under that id
    later plays at the first one's (#66; the model says so when it is done). So each pace has an id."""
    monkeypatch.setattr(engine, "MIN_UPLOAD_INTERVAL", 0.0)
    cooler.gifs.append(["app-gif-0", [], 1000])
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, Animation([RED, BLUE], 400))                               # 200 ms a frame
    _show(eng, Animation([RED, BLUE, BLUE], 900))                         # 300
    assert cooler.screen == ("gif", 2)
    assert [(slot[0], len(slot[1]), slot[2]) for slot in cooler.gifs[1:]] == [(gif_id(200), 2, 400), (gif_id(300), 3, 900)]
    _show(eng, Animation([BLUE, RED, RED, BLUE], 800))                    # 200 again, and other frames: over the first
    assert cooler.screen == ("gif", 1) and len(cooler.gifs) == 3 and cooler.flash_writes == 9
    assert (cooler.gifs[1][0], len(cooler.gifs[1][1]), cooler.gifs[1][2]) == (gif_id(200), 4, 800)
    assert eng.config.get("gif_slots") == {"200": {"index": 1, "attempt": 0, "stored": True},
                                           "300": {"index": 2, "attempt": 0, "stored": True}}
    again = engine.Engine(Config(tmp_path / "config.json"))               # the app, started again: it knows where they are
    again._make_mode()
    _show(again, Animation([RED, RED, BLUE], 900))
    assert cooler.screen == ("gif", 2) and len(cooler.gifs) == 3


def test_the_animation_of_an_older_deephack_stays_and_the_next_goes_after_it(tmp_path, monkeypatch, cooler):
    """Until 0.19.2 there was one, under one id, and what pace its folder has is not known."""
    cooler.gifs += [["app-gif-0", [], 1000], [GIF_SLOT_ID, [b"an older one"], 2400]]
    config = Config(tmp_path / "config.json")
    config.set("gif_slot_index", 1)
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, Animation([RED, BLUE], 400))
    assert cooler.screen == ("gif", 2) and cooler.gifs[1] == [GIF_SLOT_ID, [b"an older one"], 2400]
    assert cooler.gifs[2][0] == gif_id(200) and eng.config.get("gif_slot_index") == 1


def test_a_first_upload_that_breaks_off_is_not_tried_under_its_id_again(tmp_path, monkeypatch, cooler):
    """It leaves a folder the firmware does not list, and what is sent into that later is not listed
    either, until the cooler was off and on (#67; the model says so when it is done)."""
    monkeypatch.setattr(engine, "MIN_UPLOAD_INTERVAL", 0.0)
    monkeypatch.setattr(engine, "REOPEN_INTERVAL", 0.0)
    cooler.gifs.append(["app-gif-0", [], 1000])
    eng = _engine(tmp_path, monkeypatch)
    whole, packets = cooler.write, [0]

    def breaks(ep, data, timeout=None):
        current = (cooler._upload or {}).get("current", {})
        if current.get("index") == 1 and not bytes(data).startswith(b"dcldfinish"):
            packets[0] += 1
            if packets[0] == 3:                                           # the second frame's third packet
                raise RuntimeError("the cable")
        return whole(ep, data, timeout)

    monkeypatch.setattr(cooler, "write", breaks)
    _show(eng, Animation([RED, BLUE], 400), steps=1)
    assert eng._dev is None and cooler.left_behind == {gif_id(200): 1} and len(cooler.gifs) == 1
    assert eng.config.get("gif_slots") == {"200": {"index": 1, "attempt": 1, "stored": False}}

    monkeypatch.setattr(cooler, "write", whole)
    for _ in range(3):
        eng._device_step(True)
    assert cooler.screen == ("gif", 1) and cooler.gifs[1][0] == gif_id(200, 1) != gif_id(200)
    assert eng.config.get("gif_slots") == {"200": {"index": 1, "attempt": 1, "stored": True}}

    monkeypatch.setattr(cooler, "write", breaks)                          # one that is there: the same id heals it
    packets[0] = 0
    _show(eng, Animation([BLUE, RED], 400), steps=1)
    assert eng._dev is None and eng.config.get("gif_slots") == {"200": {"index": 1, "attempt": 1, "stored": True}}
    monkeypatch.setattr(cooler, "write", whole)
    for _ in range(3):
        eng._device_step(True)
    assert cooler.screen == ("gif", 1) and cooler.gifs[1][0] == gif_id(200, 1) and len(cooler.gifs) == 2


def test_a_picture_that_cannot_be_drawn_yet_is_tried_again_soon(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    eng = _engine(tmp_path, monkeypatch)
    monkeypatch.setattr(engine, "DRAW_SETTLE", 60.0)
    _show(eng, RED)
    assert cooler.draws == 0 and eng._again == engine.DRAW_RETRY          # not left until the mode's next turn
    monkeypatch.setattr(engine, "DRAW_SETTLE", 0.0)
    eng._draw_from = 0.0
    eng._device_step(True)
    assert cooler.screen == _drawn(RED) and eng._again is None


def test_during_a_slide_show_pictures_are_stored_as_before(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    eng = _engine(tmp_path, monkeypatch)
    eng.config.set("slideshow", True)
    _show(eng, RED)
    assert cooler.screen == ("jpg", 1) and cooler.draws == 0 and cooler.flash_writes == 1
    assert not eng.config.get("ground") and not _is_black(cooler.still(1))
    eng.config.set("slideshow", False)    # switched off: drawn from here on, over the ground
    for _ in range(3):
        eng._device_step(True)
    assert cooler.screen == _drawn(RED) and cooler.flash_writes == 2 and _is_black(cooler.still(1))


def test_paused_shows_the_users_picture_and_resumed_draws_again(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, RED)
    eng._device_step(False)
    assert cooler.screen == ("jpg", 0)    # not the drawn frame: the engine left the image screen and came back
    for _ in range(2):
        eng._device_step(True)
    assert cooler.screen == _drawn(RED) and cooler.flash_writes == 1


def test_deepcools_own_firmware_gets_its_pictures_stored(tmp_path, monkeypatch, cooler):
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, RED)
    assert cooler.screen == ("jpg", 1) and cooler.flash_writes == 1 and cooler.draws == 0
    assert not eng.config.get("ground") and not _is_black(cooler.still(1))
    eng._emit_state(True)
    assert not eng._last_state["drawn"]


@pytest.mark.parametrize("quality", engine.STILL_QUALITIES)
def test_every_quality_gives_a_frame_the_driver_takes(quality):
    assert device.jpeg_size(device.encode_jpeg(RED, quality=quality)) == (device.WIDTH, device.HEIGHT)


def test_pictures_that_come_many_a_second_are_sent_smaller(tmp_path, monkeypatch, cooler):
    cooler.direct = True
    eng = _engine(tmp_path, monkeypatch)
    noisy = Image.radial_gradient("L").resize((480, 640)).convert("RGB")
    eng._mode.tick = 0.05                                                 # a mode that draws twenty times a second
    _show(eng, noisy)
    fast = cooler.screen[1]
    assert fast == engine.frame_jpeg(noisy, engine.DRAW_QUALITY)
    eng._mode.tick = None
    _show(eng, noisy, steps=1)
    assert cooler.screen[1] == engine.frame_jpeg(noisy) and len(fast) < len(cooler.screen[1])


def test_the_version_of_the_patch_is_read_from_the_cooler(cooler):
    with device.Mystique() as m:
        assert m.draw_version() == 0 and not m.can_draw()     # DeepCool's firmware
        cooler.direct = True
        assert m.draw_version() == 1 and m.can_draw()         # the first patch says nothing about itself
        cooler.direct = 2
        assert m.draw_version() == 2 and m.can_draw()


def test_only_the_first_patch_stops_taking_frames_after_an_animation(cooler):
    cooler.gifs.append(["loop", [device.encode_jpeg(RED)], 300])
    jpeg = device.encode_jpeg(BLUE)
    for version, taken in ((1, 1), (2, 3)):
        cooler.direct, cooler.draws = version, 0
        with device.Mystique() as m:
            m.set_mode(device.MODE_SITUATIONAL)
            m.set_mode(device.MODE_MOTION)
            m.show_slot(0, device.TYPE_GIF)
            m.show_slot(0)
            for _ in range(3):
                try:
                    m.draw_jpeg(jpeg, patience=0.01)
                except TimeoutError:
                    pass
        assert cooler.draws == taken


# ---------------------------------------------------------------- a part of the picture (patch 3)
def _part(page, colour, at=(0, 176), size=(480, 288)):
    return Part(page, Image.new("RGB", size, colour), at)


def _part_jpeg(part, quality=engine.DRAW_QUALITY):
    return device.encode_jpeg(part.picture, quality=quality, part=True, tuned=True)


def test_a_picture_of_which_a_part_changes_is_sent_once_and_then_only_the_part(tmp_path, monkeypatch, cooler):
    cooler.direct = 3
    eng = _engine(tmp_path, monkeypatch)
    shown = []
    eng.frameChanged.connect(lambda frames, ms, placeholder: shown.append(frames[0]))
    first = _part(RED, "#ffffff")
    _show(eng, first, steps=3)                                            # the ground, the page, the part
    assert cooler.screen == _drawn(RED) and cooler.draws == 1
    assert cooler.part == (0, 176, _part_jpeg(first)) and cooler.parts == 1
    assert shown[-1].pixelColor(240, 300).red() == 255 and shown[-1].pixelColor(240, 100).red() == 160      # the window: all of it
    for colour in ("#00ff00", "#0000ff", "#ffff00"):
        part = _part(RED, colour)
        _show(eng, part, steps=1)                                         # at once, and the page is not sent again
        assert cooler.part == (0, 176, _part_jpeg(part))
    assert cooler.draws == 1 and cooler.parts == 4 and cooler.flash_writes == 1 and not cooler.violations
    sizes = [len(_part_jpeg(first)), len(engine.frame_jpeg(first.whole, engine.DRAW_QUALITY))]
    assert sizes[0] < sizes[1] * 0.6                                      # which is what it is for
    assert eng._mode.sent_bytes == len(_part_jpeg(part))                  # a mode fits its quality to what is sent

    other = _part(BLUE, "#ffffff")                                        # another page: that first, whole
    _show(eng, other, steps=2)
    assert cooler.screen == _drawn(BLUE) and cooler.draws == 2 and cooler.part == (0, 176, _part_jpeg(other))
    _show(eng, RED, steps=1)                                              # a whole picture: the part is gone
    assert cooler.screen == _drawn(RED) and cooler.part is None and not cooler.violations


def test_a_part_is_sent_whole_to_a_cooler_that_cannot_place_it_and_when_it_does_not_fit(tmp_path, monkeypatch, cooler):
    cooler.direct = 2                                                     # the patch before parts
    eng = _engine(tmp_path, monkeypatch)
    part = _part(RED, "#ffffff")
    _show(eng, part)
    assert cooler.screen == _drawn(part.whole) and cooler.parts == 0 and not cooler.violations

    cooler.direct = 3
    eng = _engine(tmp_path, monkeypatch)
    odd = _part(RED, "#ffffff", size=(480, 270))                          # not whole blocks of a JPEG
    outside = _part(RED, "#ffffff", at=(0, 400))
    assert not odd.fits and not outside.fits and part.fits
    for picture in (odd, outside):
        _show(eng, picture)
        assert cooler.screen == _drawn(picture.whole) and cooler.parts == 0 and not cooler.violations

    cooler.direct = False                                                 # DeepCool's firmware: stored, whole
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, part)
    assert cooler.shown == ("jpg", 1) and cooler.still(1).size == (480, 640) and not cooler.violations


def test_the_page_is_sent_again_when_the_cooler_has_lost_it(tmp_path, monkeypatch, cooler):
    cooler.direct = 3
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, _part(RED, "#ffffff"), steps=3)
    assert cooler.parts == 1
    cooler.drawn = cooler.part = None                                     # its own firmware showed a stored picture
    part = _part(RED, "#00ff00")
    _show(eng, part, steps=3)                                             # "no page": the page, then the part
    assert cooler.screen == _drawn(RED) and cooler.draws == 2 and cooler.part == (0, 176, _part_jpeg(part))
    assert not cooler.violations

    eng._on_screen = None                                                 # and when the engine starts over
    _show(eng, _part(RED, "#0000ff"), steps=3)
    assert cooler.draws == 3 and cooler.parts == 3 and not cooler.violations


def test_the_driver_sends_a_part_only_as_the_cooler_can_take_it(cooler):
    cooler.direct = 3
    cooler.mode, cooler.shown = device.MODE_MOTION, ("jpg", 0)
    dev = device.Mystique()
    page = device.encode_jpeg(RED)
    part = device.encode_jpeg(Image.new("RGB", (160, 96), "#ffffff"), part=True)
    with pytest.raises(device.NoPage):
        dev.draw_jpeg(part, at=(16, 32))                                  # nothing was drawn yet
    dev.draw_jpeg(page)
    dev.draw_jpeg(part, at=(16, 32))
    assert cooler.part == (16, 32, part) and device.part_box(part, (320, 544)) == (320, 544, 160, 96)
    for bad, at in ((part, (321, 0)), (part, (0, 545)), (part, (-16, 0)),                  # not inside the screen
                    (device.encode_jpeg(Image.new("RGB", (100, 96)), part=True), (0, 0)),   # not whole blocks
                    (b"not a JPEG", (0, 0))):
        with pytest.raises(ValueError):
            dev.draw_jpeg(bad, at=at)
    assert cooler.parts == 1 and not cooler.violations
    assert device.encode_jpeg(Image.new("RGB", (160, 96))) != part and device.jpeg_size(device.encode_jpeg(Image.new("RGB", (160, 96)))) == (480, 640)


def test_drawn_pictures_have_huffman_tables_of_their_own_and_stored_ones_do_not(tmp_path, monkeypatch, cooler):
    """The cooler decodes either to the same pixels (seen on the cooler), and the tuned ones are smaller."""
    import io

    picture = Image.new("RGB", (480, 640), "#203040")
    plain, tuned = device.encode_jpeg(picture, quality=85), device.encode_jpeg(picture, quality=85, tuned=True)
    assert len(tuned) < len(plain) * 0.5 and device.jpeg_size(tuned) == (480, 640)       # an empty screen: 2 KB, not 5.4
    assert Image.open(io.BytesIO(tuned)).tobytes() == Image.open(io.BytesIO(plain)).tobytes()      # the same picture
    assert engine.frame_jpeg(picture, 85) == tuned

    cooler.direct = 3
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, picture)
    assert cooler.screen == ("drawn", device.encode_jpeg(picture, quality=engine.STILL_QUALITIES[0], tuned=True))
    _show(eng, _part(picture, "#ffffff"), steps=3)
    assert cooler.part[2] == device.encode_jpeg(Image.new("RGB", (480, 288), "#ffffff"), quality=engine.DRAW_QUALITY, part=True, tuned=True)

    cooler.direct = False                                                 # stored: as DeepCool's app writes it
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, picture)
    assert cooler.stills[1][1] == device.encode_jpeg(picture) and not cooler.violations


def test_a_mode_is_told_when_the_cooler_takes_bytes_at_full_speed(tmp_path, monkeypatch, cooler):
    """Patch 9 makes the USB endpoint ready before it copies a packet: 997 KB a second where it was 540 to
    823. A mode that fits its pictures to the cooler (Video) may make them larger then."""
    for patch, fast, turn in ((2, False, device.SLOW_TURN), (8, False, device.SLOW_TURN), (9, True, device.SLOW_TURN),
                              (11, True, device.SLOW_TURN), (12, True, device.TURN)):
        cooler.direct = patch
        eng = _engine(tmp_path, monkeypatch)
        _show(eng, RED)
        assert eng._fast is fast and eng._drawing, patch                  # (the main loop hands these to the mode)
        assert eng._turn == turn, patch                                   # from patch 12: a picture every turn of the panel
    assert 54 < 1 / device.TURN < 56 and device.SLOW_TURN == 2 * device.TURN


# ---------------------------------------------------------------- a host that is held up (issue #83)
def _held_up(monkeypatch, cooler, seconds):
    """The PC is held up for so long between the cooler's "go ahead" and the driver's going on, once."""
    direct, left = device.Mystique._direct, [seconds]

    def late(self, *args):
        status = direct(self, *args)
        if status == device.DIRECT_GO and left:
            cooler.now += left.pop()
        return status

    monkeypatch.setattr(device.Mystique, "_direct", late)


def _slow_usb(monkeypatch, cooler, jpeg, seconds):
    """... or after the picture was handed to USB, which the driver cannot see coming: once."""
    write, left = cooler.write, [seconds]

    def slow(ep, data, timeout=None):
        if bytes(data) == jpeg and left:
            cooler.now += left.pop()
        return write(ep, data, timeout)

    monkeypatch.setattr(cooler, "write", slow)


@pytest.mark.parametrize("version", [1, 16, 17])
def test_a_host_that_was_held_up_does_not_send_its_frame(cooler, monkeypatch, version):
    """The patch gives a frame up two seconds after its "go ahead". The rest of one that comes later shut a
    cooler with a patch before 17 to everything, until Windows started it anew: seen on a cooler that had
    played a video since the day before. The driver looks at the time, and sends nothing to a cooler that
    may have stopped waiting."""
    cooler.direct = version
    first, second = device.encode_jpeg(RED), device.encode_jpeg(BLUE)
    with device.Mystique() as m:
        m.set_mode(device.MODE_MOTION)
        m.show_slot(0)
        m.draw_jpeg(first)
        _held_up(monkeypatch, cooler, device.DIRECT_LATE + 0.5)
        began = cooler.now
        with pytest.raises(TimeoutError, match="not sent"):
            m.draw_jpeg(second)
        assert cooler.screen == ("drawn", first) and cooler.draws == 1 and not cooler.shut and not cooler.late
        # ... and the cooler was left alone until it had given the frame up for certain: the next command is one
        assert cooler.now - began > device.DIRECT_LATE + 0.5 + device.DIRECT_WAIT
        m.draw_jpeg(second)
        assert cooler.screen == ("drawn", second) and cooler.draws == 2 and not cooler.violations
        _held_up(monkeypatch, cooler, device.DIRECT_LATE - 0.5)            # a short hold-up is none
        m.draw_jpeg(first)
        assert cooler.screen == ("drawn", first) and cooler.draws == 3


def test_a_frame_that_went_out_late_is_not_taken_for_drawn(cooler, monkeypatch):
    """Held up after the picture was handed to USB. Patch 17 throws the late picture away and goes on: the
    driver says that it may not have been shown, and it is drawn again. An older patch takes one packet of
    it and nothing after: that is not a frame that was drawn either, and the engine is told."""
    first, second = device.encode_jpeg(RED), device.encode_jpeg(BLUE)
    cooler.direct = 17
    with device.Mystique() as m:
        m.set_mode(device.MODE_MOTION)
        m.show_slot(0)
        m.draw_jpeg(first)
        _slow_usb(monkeypatch, cooler, second, device.DIRECT_WAIT + 0.5)
        with pytest.raises(TimeoutError, match="may not have shown"):
            m.draw_jpeg(second)
        assert cooler.late == len(second) and cooler.screen == ("drawn", first) and not cooler.shut
        m.draw_jpeg(second)
        assert cooler.screen == ("drawn", second) and cooler.draws == 2

    cooler.direct = 16
    with device.Mystique() as m:
        _slow_usb(monkeypatch, cooler, first, device.DIRECT_WAIT + 0.5)
        with pytest.raises(device.usb.core.USBTimeoutError, match="64 of the frame"):
            m.draw_jpeg(first)
        assert cooler.shut and cooler.screen == ("drawn", second)
        with pytest.raises(device.usb.core.USBTimeoutError):
            m.set_mode(device.MODE_MOTION)


def test_a_cooler_that_answers_nothing_is_called_silent_and_not_missing(tmp_path, monkeypatch, cooler):
    """It is on USB and lets itself be opened, and its first endpoint takes nothing: "check the cable" is not
    what is to be said, and the window says what helps (engine state "silent")."""
    cooler.direct = 16
    eng = _engine(tmp_path, monkeypatch)
    states = []
    eng.stateChanged.connect(states.append)

    def seen():
        eng._emit_state(True)
        return states[-1]["device"]

    _show(eng, RED)
    assert seen() == "connected" and cooler.screen == _drawn(RED)
    cooler.shut = True
    _show(eng, BLUE, steps=1)
    assert seen() == "missing" and cooler.screen == _drawn(RED)           # the frame stands, as it did on the desk
    for attempt in range(engine.SILENT_AFTER):
        assert seen() == "missing", attempt                               # once is not yet "silent"
        eng._next_open = 0.0
        eng._device_step(True)
    assert seen() == "silent" and states[-1]["firmware"] is None
    eng._next_open = 0.0
    eng._device_step(True)
    assert seen() == "silent"                                             # and stays so while it is tried again
    cooler.shut = False                                                   # Windows started it anew
    eng._next_open = 0.0
    _show(eng, BLUE)
    assert seen() == "connected" and cooler.screen == _drawn(BLUE) and eng._silent == 0

    monkeypatch.setattr(device.libusb_package, "find", lambda **kwargs: None)       # unplugged: that is "missing"
    eng._drop_device()
    for _ in range(engine.SILENT_AFTER + 1):
        eng._next_open = 0.0
        eng._device_step(True)
    assert seen() == "missing"


def test_a_cooler_that_answers_nothing_is_asked_what_woke_one_before(cooler):
    """On 23 Dec 2026 a cooler with patch 17 stood on one frame and answered nothing, and answered again
    after its status was asked for, its two answering endpoints were listened to and its clock was set:
    nothing that needs an administrator. The driver sends the same, and says what each of it said."""
    cooler.direct = 17
    with device.Mystique() as m:
        m.set_mode(device.MODE_MOTION)
        cooler.deaf = True
        with pytest.raises(device.usb.core.USBTimeoutError):
            m.set_mode(device.MODE_MOTION)
        woken, said = m.rouse()
        assert woken and not cooler.deaf and cooler.clock is not None and cooler.resets == []
        assert [line.split(":")[0] for line in said] == [
            "status", "status of endpoint 0x01", "status of endpoint 0x81", "status of endpoint 0x02",
            "status of endpoint 0x82", "listening on 0x81", "listening on 0x82", "the time, endpoint 2",
            "the patch's version, endpoint 1"]
        assert all("Pipe error" in line for line in said[:6]) and "nothing" in said[6]       # as it was that morning
        assert "answered 0a" in said[7] and "answered 201211" in said[8]      # (command 20: refused, as a question for
        m.set_mode(device.MODE_MOTION)                                        # the version is, and the version: 17)
        assert m.draw_version() == 17
        # a cooler that is as it should be is asked the same and answers all of it
        woken, said = m.rouse()
        assert woken and said[0].startswith("status: 0000") and "nothing" in said[5] and "nothing" in said[6]

    # the other kind (issue #83, a patch before 17): nothing of this arms its endpoint. Its pipes are reset
    # as the last thing, the question is asked once more, and the answer is no
    cooler.direct, cooler.shut = 16, True
    with device.Mystique() as m:
        woken, said = m.rouse()
        assert not woken and cooler.resets == [0x01, 0x81] and cooler.shut
        assert [line.split(":")[0] for line in said[-4:]] == [
            "the patch's version, endpoint 1", "pipe 0x01 reset", "pipe 0x81 reset", "the patch's version once more"]
        assert "nothing" in said[-4] and "nothing" in said[-1] and "answered" in said[-5]    # endpoint 2 takes its command


def test_the_engine_wakes_a_cooler_that_answers_nothing_and_writes_down_how(tmp_path, monkeypatch, cooler):
    """... and the engine does that by itself where it used to call the cooler silent and wait for Windows
    to be asked. What happened is in device.log next to the settings: there was nothing to go by the
    morning after, three times."""
    cooler.direct = 17
    eng = _engine(tmp_path, monkeypatch)
    states = []
    eng.stateChanged.connect(states.append)

    def seen():
        eng._emit_state(True)
        return states[-1]["device"]

    def log():
        return (tmp_path / "device.log").read_text(encoding="utf-8").splitlines()

    _show(eng, RED)
    assert seen() == "connected" and log()[-1].endswith("the cooler was opened: firmware 2.70, patch 17")
    cooler.now += 900.0                                                   # a quarter of an hour on, the next picture:
    cooler.deaf = True
    _show(eng, BLUE, steps=1)
    assert seen() == "missing" and cooler.screen == _drawn(RED)
    let_go = log()[-2]                                                    # (the last line is the state's)
    assert "the cooler is let go of, showing a picture: USBTimeoutError" in let_go
    assert let_go.count(" > ") >= 3 and "draw_jpeg > _direct > _ask_direct > write)" in let_go    # a write it was
    assert "| 1 pictures drawn since it was opened, the last at " in let_go and let_go[:2] == "20"
    eng._next_open = 0.0                                                  # (it was opened less than REOPEN_INTERVAL ago)
    eng._device_step(True)                                                # opened, unanswered, woken
    assert not cooler.deaf and eng._dev is None and eng._silent == 0 and seen() == "missing"
    assert eng._next_open == 0.0 and eng._again == engine.DRAW_RETRY      # ... and to be opened at once
    first, woke, knew = log()[-3:]
    assert "the cooler was opened and its first command failed: USBTimeoutError" in first and "set_mode > command > write)" in first
    assert "the cooler answers again, after: status: USBError: [Errno 32] Pipe error" in woke and "the patch's version, endpoint 1: answered" in woke
    # ... and what the cooler still knew, before anything is drawn over it: when its last frame began, and that it came whole
    size = len(cooler.screen[1])
    assert re.search(rf"its last frame began 900\.0 s before, at 20\d\d-\d\d-\d\d \d\d:\d\d:\d\d: {size} of {size} bytes had come, "
                     r"the patch is idle, 1 frames shown in the 1\.[23] h the cooler has been running$", knew), knew
    _show(eng, BLUE)                                                      # ... and opened at the next step, with no wait
    assert seen() == "connected" and cooler.screen == _drawn(BLUE)
    assert "silent" not in {state["device"] for state in states}
    assert "serial" not in " ".join(log()).lower() and cooler.uuid not in " ".join(log())


def test_a_cooler_that_stays_silent_is_not_asked_all_the_time(tmp_path, monkeypatch, cooler):
    """The kind that only Windows brings back (issue #83): the questions are asked at the first tries and
    once a minute after, since they take a second or two of the engine's time each; the state is "silent"
    as before, and the log says each thing once and how often it was the same."""
    cooler.direct = 16
    eng = _engine(tmp_path, monkeypatch)
    _show(eng, RED)
    cooler.shut = True
    _show(eng, BLUE, steps=1)
    for attempt in range(engine.ROUSE_FIRST + 4):
        eng._next_open = 0.0
        eng._device_step(True)
    eng._emit_state(True)
    assert eng._dev_state == "silent" and len(cooler.resets) == 2 * engine.ROUSE_FIRST      # two pipes each time
    eng._rouse_next = 0.0                                                 # a minute later
    eng._next_open = 0.0
    eng._device_step(True)
    assert len(cooler.resets) == 2 * engine.ROUSE_FIRST + 2
    lines = (tmp_path / "device.log").read_text(encoding="utf-8").splitlines()
    assert sum("its first command failed" in line for line in lines) == 1
    assert sum("was tried to be woken and answers nothing still" in line for line in lines) == 1
    assert sum("the cooler is on USB and answers nothing" in line for line in lines) == 1
    cooler.shut = False                                                   # Windows started it anew
    eng._next_open = 0.0
    _show(eng, BLUE)
    lines = (tmp_path / "device.log").read_text(encoding="utf-8").splitlines()
    assert lines[-1].endswith("the cooler was opened: firmware 2.70, patch 16")
    assert f"(opening: the same {engine.ROUSE_FIRST + 4} more times)" in "\n".join(lines[-3:])
    assert f"(waking: the same {engine.ROUSE_FIRST} more times)" in "\n".join(lines[-3:])


def test_windows_starts_a_silent_cooler_anew_when_asked(tmp_path, monkeypatch, cooler):
    """What brought the cooler on the desk back was Windows starting its USB device again (#83), and the
    window has a button for it. The cooler is left alone while Windows asks its question and does it, and
    opened again when Windows is done; a second press in that time asks nobody anything."""
    import threading

    cooler.direct = 16
    eng = _engine(tmp_path, monkeypatch)
    states = []
    eng.stateChanged.connect(states.append)

    def seen(key="device"):
        eng._emit_state(True)
        return states[-1][key]

    def commands():
        while not eng._commands.empty():
            eng._commands.get_nowait()()

    _show(eng, RED)
    cooler.shut = True
    _show(eng, BLUE, steps=1)
    for _ in range(engine.SILENT_AFTER):
        eng._next_open = 0.0
        eng._device_step(True)
    assert seen() == "silent" and seen("restarting") is False

    asked, answered, looked = [], threading.Event(), []

    def restart_in_windows():
        asked.append(1)
        answered.wait(10)                                    # Windows' question is on the screen
        cooler.shut = False
        return True

    monkeypatch.setattr(device, "restart_in_windows", restart_in_windows)
    monkeypatch.setattr(device.libusb_package, "find", lambda **kwargs: looked.append(1) or cooler)
    eng.restart_device()
    eng.restart_device()
    commands()
    assert seen("restarting") is True and seen() == "silent"
    for _ in range(3):
        eng._device_step(True)
    assert looked == []                                      # nobody opens the cooler meanwhile
    answered.set()
    for _ in range(500):
        if not eng._commands.empty():
            break
        threading.Event().wait(0.01)
    commands()
    assert asked == [1] and seen("restarting") is False
    _show(eng, BLUE)
    assert looked and seen() == "connected" and cooler.screen == _drawn(BLUE)


def _watched(tmp_path, monkeypatch, cooler):
    """An engine on a cooler with patch 17 that looks into refused frames at once, what the window is told
    of the cooler, and the log's lines."""
    cooler.direct = 17
    monkeypatch.setattr(engine, "FROZEN_AFTER", -1.0)
    eng = _engine(tmp_path, monkeypatch)
    states = []
    eng.stateChanged.connect(states.append)

    def seen():
        eng._emit_state(True)
        return states[-1]["device"]

    seen.all = states
    return eng, seen, lambda: (tmp_path / "device.log").read_text(encoding="utf-8").splitlines()


def test_a_cooler_whose_own_program_waits_for_its_card_is_restarted(tmp_path, monkeypatch, cooler):
    """Seen on 28 Dec 2026: the cooler answered every command and its screen stood still, the stock firmware
    waiting for a block from its SD card that did not come. deephack drew to it for 23 minutes: one frame
    was taken, each one after it refused, and nothing was said or written down. The engine now looks why no
    frame is taken, writes down what it finds, and sends a cooler in that wait into its own restart."""
    eng, seen, log = _watched(tmp_path, monkeypatch, cooler)
    _show(eng, RED)
    assert seen() == "connected" and cooler.screen == _drawn(RED)
    cooler.halt("card")
    _show(eng, BLUE, steps=1)                                             # taken, and shown by nobody
    assert cooler.screen == _drawn(RED) and eng._unshown is None
    _show(eng, RED, steps=1)                                              # "later"
    assert eng._unshown is not None and eng._dev is not None and cooler.restarts == 0 and seen() == "connected"
    eng._device_step(True)                                                # ... and still: looked into
    assert cooler.restarts == 1 and eng._dev is None and seen() == "missing"
    found, sent = log()[-3:-1]                                            # (the last line is the state's)
    size = len(engine.frame_jpeg(BLUE))
    assert re.search(rf"the cooler answers and takes no frame since the one that began at 20\d\d-\d\d-\d\d \d\d:\d\d:\d\d "
                     rf"\({size} of {size} bytes had come, the patch is ready to show, 1 frames shown in the 1\.0 h the cooler has "
                     r"been running\): the card's controller says an error, no data in time \(0x00108000\), and the main code "
                     r"waits for a block from the card, which will not come$", found), found
    assert sent.endswith("the cooler was sent into its own restart, out of its wait for the card")
    assert [entry for entry in cooler.log if entry[0] == "cmd" and entry[1] == device.CMD_POKE] != [] and cooler.log[-1] == ("restarted",)
    eng._device_step(True)                                                # not opened before the restart is over
    assert eng._dev is None
    eng._next_open = 0.0                                                  # RESTART_TAKES later
    _show(eng, RED)
    assert seen() == "connected" and cooler.screen == _drawn(RED) and "frozen" not in {state["device"] for state in seen.all}
    assert "serial" not in " ".join(log()).lower() and cooler.uuid not in " ".join(log())


def test_a_standstill_that_is_not_the_wait_for_the_card_is_told_and_nothing_is_written(tmp_path, monkeypatch, cooler):
    """... and any other standstill looks the same from USB. Nothing is written into such a cooler: the
    window says that its screen stands still and what helps (the engine's "frozen"), the log what was
    found, once for as long as it stays the same, and it is over when a frame is taken."""
    eng, seen, log = _watched(tmp_path, monkeypatch, cooler)
    _show(eng, RED)
    cooler.halt("other")
    _show(eng, BLUE, steps=1)
    _show(eng, RED, steps=2)
    assert seen() == "frozen" and cooler.restarts == 0 and eng._dev is not None and cooler.screen == _drawn(RED)
    assert not [entry for entry in cooler.log if entry[0] == "cmd" and entry[1] == device.CMD_POKE]
    lines = log()
    assert "the cooler answers and takes no frame since the one that began at 20" in lines[-1]
    assert lines[-1].endswith("the card's controller says no error (0x00000000), and the main code is not found in its wait "
                              "for the card (0x3f613)")
    eng._device_step(True)                                                # not looked into at every step ...
    eng._frozen_next = 0.0
    eng._device_step(True)                                                # ... and a minute later the same: not written twice
    assert log() == lines and seen() == "frozen"
    cooler.goes_on()
    _show(eng, BLUE)
    assert seen() == "connected" and cooler.screen == _drawn(BLUE)
    assert log()[-1].endswith("the cooler takes frames again") and eng._unshown is None
    # Frames refused before the PC slept and after it woke are not one spell of it: counted from the later one
    cooler.halt("other")
    _show(eng, RED, steps=1)
    _show(eng, BLUE, steps=1)
    eng._unshown = eng._refused_last = eng._refused_last - 8 * 3600.0
    eng._frozen_next = 0.0
    eng._device_step(True)
    assert seen() == "connected" and eng._refused_last - eng._unshown == 0.0
    cooler.goes_on()


def test_a_cooler_that_waits_for_its_card_time_after_time_is_not_restarted_for_ever(tmp_path, monkeypatch, cooler):
    """A card that fails each time: the cooler is restarted RESTARTS times an hour, and then it is "frozen"."""
    eng, seen, log = _watched(tmp_path, monkeypatch, cooler)
    for n in range(engine.RESTARTS + 1):
        eng._next_open = eng._frozen_next = 0.0
        _show(eng, RED)
        assert seen() == "connected" and cooler.screen == _drawn(RED), n
        cooler.halt("card")
        _show(eng, BLUE, steps=1)
        _show(eng, RED, steps=2)
        assert cooler.restarts == min(n + 1, engine.RESTARTS), n
    assert seen() == "frozen" and eng._dev is not None
    assert sum("was sent into its own restart" in line for line in log()) == engine.RESTARTS


def test_only_a_cooler_in_its_wait_for_the_card_is_sent_into_its_restart(cooler):
    """What the engine goes by (firmware.standstill) and what it does (firmware.restart), on the driver: the
    one word is written only while the main code is found in the wait, looked for once more before."""
    cooler.direct = 17
    with device.Mystique() as m:
        for how in (None, "other"):
            if how:
                cooler.halt(how)
            waits, said = firmware.standstill(m, 17)
            assert not waits and "says no error (0x00000000)" in said and "is not found in its wait for the card" in said
            assert firmware.restart(m) is False
        cooler.halt("card")
        assert firmware.standstill(m, 9) is None                          # a patch that cannot be told to write
        waits, said = firmware.standstill(m, 17)
        assert waits and "an error, no data in time (0x00108000)" in said and "waits for a block from the card" in said
        assert cooler.restarts == 0 and not [entry for entry in cooler.log if entry[1:2] == (device.CMD_POKE,)]
        assert firmware.restart(m) is True and cooler.restarts == 1 and cooler.halted is None
        assert firmware.restart(m) is False and cooler.restarts == 1      # ... and it is no longer there
    with pytest.raises(ValueError):
        with device.Mystique() as m:
            m.peek(firmware.CARD_FLAGS - 0x10, 4)                         # the card's data register, 16 bytes before: never
