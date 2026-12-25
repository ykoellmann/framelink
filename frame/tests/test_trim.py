import pytest
from PIL import Image, ImageDraw

from framelink_frame.sync import trim


def _photo(path, size=(800, 600), bars=(0, 0, 0, 0), base=130):
    """A mid-gray photo with a bright square, black bars of (left, top, right, bottom) pixels."""
    im = Image.new("RGB", size, (0, 0, 0))
    d = ImageDraw.Draw(im)
    box = (bars[0], bars[1], size[0] - 1 - bars[2], size[1] - 1 - bars[3])
    d.rectangle(box, fill=(base, base, base))
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    d.rectangle((cx - 40, cy - 40, cx + 40, cy + 40), fill=(250, 250, 250))   # keeps the content inside its box
    im.save(path, "JPEG", quality=95)
    return path


def _size(path):
    with Image.open(path) as im:
        return im.size


@pytest.mark.parametrize("bars, kept", [
    ((0, 80, 0, 80), (800, 440)),      # letterbox
    ((120, 0, 120, 0), (560, 600)),    # pillarbox
    ((60, 40, 20, 100), (720, 460)),   # uneven
])
def test_black_bars_are_cut(tmp_path, bars, kept):
    p = _photo(tmp_path / "a.jpg", bars=bars)
    assert trim.trim_black_bars(p) is True
    w, h = _size(p)
    assert abs(w - kept[0]) <= 12 and abs(h - kept[1]) <= 12   # the edge of a bar is cut in a little
    assert not (tmp_path / "a.tmp").exists()


def test_the_picture_inside_the_bars_stays(tmp_path):
    p = _photo(tmp_path / "a.jpg", bars=(0, 100, 0, 100))
    trim.trim_black_bars(p)
    with Image.open(p) as im:
        assert min(im.convert("L").getdata()) > 60   # no black left, not even at the edge


@pytest.mark.parametrize("make", [
    lambda p: _photo(p),                                  # no bars
    lambda p: _photo(p, bars=(0, 3, 0, 3)),               # bars too thin to bother
    lambda p: _photo(p, base=6),                          # a dark photo is not a bar
    lambda p: _photo(p, bars=(0, 440, 0, 0)),             # would cut away most of it
])
def test_everything_else_is_left_alone(tmp_path, make):
    p = make(tmp_path / "a.jpg")
    before = p.read_bytes()
    assert trim.trim_black_bars(p) is False
    assert p.read_bytes() == before


def test_a_png_is_left_alone(tmp_path):
    p = tmp_path / "a.png"
    Image.new("RGB", (400, 300)).save(p, "PNG")
    assert trim.trim_black_bars(p) is False


def test_a_home_indicator_in_the_bar_does_not_keep_the_bar(tmp_path):
    """A screenshot: black bar at the bottom with the thin white home indicator at its very edge."""
    p = _photo(tmp_path / "a.jpg", size=(400, 800), bars=(0, 0, 0, 60))
    with Image.open(p) as im:
        ImageDraw.Draw(im).rectangle((140, 792, 260, 796), fill=(255, 255, 255))
        im.save(p, "JPEG", quality=95)
    assert trim.trim_black_bars(p) is True
    assert abs(_size(p)[1] - 740) <= 12


def test_a_big_screenshot_bar_is_cut_when_the_photo_keeps_a_third(tmp_path):
    p = _photo(tmp_path / "a.jpg", size=(400, 800), bars=(0, 270, 0, 270))
    assert trim.trim_black_bars(p) is True
    assert abs(_size(p)[1] - 260) <= 12


@pytest.mark.parametrize("bars", [(0, 0, 0, 0), (0, 80, 0, 80)])
def test_a_photo_with_exif_rotation_is_saved_upright(tmp_path, bars):
    p = _photo(tmp_path / "a.jpg", bars=bars)   # stored 800x600, to be shown turned by 90 degrees
    with Image.open(p) as im:
        exif = Image.Exif()
        exif[0x0112] = 6
        im.save(p, "JPEG", quality=95, exif=exif)
    assert trim.trim_black_bars(p) is True
    w, h = _size(p)
    assert h > w
    with Image.open(p) as im:
        assert im.getexif().get(0x0112, 1) == 1
