import json
from datetime import date

import pytest
from PIL import Image, ImageChops

from framelink_frame.config import CalendarConfig
from framelink_frame.display import compose
from framelink_frame.tools import bench

FIXTURE = json.loads(bench.FIXTURE.read_text(encoding="utf-8"))
TODAY = date.fromisoformat(FIXTURE["today"])
PANE = (1440, 1080)

ASPECTS = {"4:3": [4 / 3], "3:2": [3 / 2], "16:9": [16 / 9], "pair": [3 / 4, 3 / 4], "portrait": [3 / 4], "square": [1.0]}


@pytest.mark.parametrize("name", ASPECTS)
def test_plan_layout_stays_inside_pane_and_keeps_aspect(name):
    aspects = ASPECTS[name]
    rects = compose.plan_layout(aspects, *PANE)
    assert len(rects) == len(aspects)
    for (x, y, w, h), a in zip(rects, aspects):
        assert x >= 0 and y >= 0 and x + w <= PANE[0] and y + h <= PANE[1]
        assert abs(w / h - a) < 0.01                       # aspect preserved (rounding only)
    assert len({r[3] for r in rects}) == 1                  # photos of a pair are equally tall
    gx, gy, gw, gh = compose.group_box(rects)
    assert abs((gx + gw / 2) - PANE[0] / 2) <= 1 and abs((gy + gh / 2) - PANE[1] / 2) <= 1   # centred


def test_pair_has_a_small_gap_and_free_axes():
    (x1, _, w1, _), (x2, _, w2, _) = compose.plan_layout([3 / 4, 3 / 4], *PANE)
    gap = x2 - (x1 + w1)
    assert 0 < gap < 0.02 * (w1 + w2)
    # pane is 4:3, so a 4:3 photo fills it and a 16:9 photo leaves free space top and bottom
    assert compose.free_axes(compose.group_box(compose.plan_layout([4 / 3], *PANE)), *PANE) == (False, False)
    assert compose.free_axes(compose.group_box(compose.plan_layout([16 / 9], *PANE)), *PANE) == (False, True)
    assert compose.free_axes(compose.group_box(compose.plan_layout([3 / 4], *PANE)), *PANE) == (True, False)


def test_feather_mask_ramps_from_zero_to_full_and_is_monotonic():
    m = compose.feather_mask(400, 200, 60, 0)
    row = [m.getpixel((x, 100)) for x in range(400)]
    assert row[0] < 8 and row[-1] < 8 and row[200] == 255
    assert row[:60] == sorted(row[:60]) and row[-60:] == sorted(row[-60:], reverse=True)
    assert all(m.getpixel((200, y)) == 255 for y in (0, 100, 199))       # ry = 0: no vertical fade
    hard = compose.feather_mask(400, 200, 0, 0)
    assert hard.getextrema() == (255, 255)


@pytest.mark.parametrize("side", "lrtb")
def test_fade_is_opaque_at_the_photo_and_transparent_far_away(side):
    f = compose._fade((100, 100), side)
    near = {"l": (99, 50), "r": (0, 50), "t": (50, 99), "b": (50, 0)}[side]
    far = {"l": (0, 50), "r": (99, 50), "t": (50, 0), "b": (50, 99)}[side]
    assert f.getpixel(near) > 240 and f.getpixel(far) < 15


def _jpeg(path, w, h, color):
    Image.new("RGB", (w, h), color).save(path, "JPEG")
    return path


@pytest.fixture
def photos(tmp_path):
    return {
        "4:3": [_jpeg(tmp_path / "a.jpg", 1600, 1200, (200, 90, 60))],
        "16:9": [_jpeg(tmp_path / "b.jpg", 1600, 900, (60, 140, 200))],
        "portrait": [_jpeg(tmp_path / "c.jpg", 900, 1200, (80, 180, 90))],
        "pair": [_jpeg(tmp_path / "d.jpg", 900, 1200, (200, 180, 60)), _jpeg(tmp_path / "e.jpg", 900, 1200, (120, 60, 180))],
    }


@pytest.mark.parametrize("style", ["dark", "glass", "light"])
@pytest.mark.parametrize("edge", ["hard", "soft", "softer", "mirror"])
@pytest.mark.parametrize("fmt", ["4:3", "16:9", "portrait", "pair"])
def test_compose_slot_fills_the_screen(photos, style, edge, fmt):
    size = (640, 360)
    cal = CalendarConfig(enabled=True, style=style, edge=edge)
    img = compose.compose_slot(photos[fmt], size, cal, FIXTURE["entries"], TODAY)
    assert img.size == size and img.mode == "RGB"
    pane_w = round(size[0] * compose.PANE_FRACTION)
    # the sidebar is not blank: its region differs from the photo area's average colour
    side = img.crop((pane_w, 0, size[0], size[1]))
    assert side.getextrema() != ((0, 0), (0, 0), (0, 0))


def test_photo_area_does_not_depend_on_the_sidebar(photos):
    size = (640, 360)
    pane = (0, 0, round(size[0] * compose.PANE_FRACTION), size[1])
    cal = CalendarConfig(enabled=True, style="dark", edge="softer")
    with_entries = compose.compose_slot(photos["16:9"], size, cal, FIXTURE["entries"], TODAY).crop(pane)
    without = compose.compose_slot(photos["16:9"], size, cal, [], TODAY).crop(pane)
    assert ImageChops.difference(with_entries, without).getbbox() is None


def test_softer_edge_changes_pixels_only_where_there_is_free_space(photos):
    size = (640, 360)
    pane_w = round(size[0] * compose.PANE_FRACTION)

    def render(edge, fmt):
        return compose.compose_slot(photos[fmt], size, CalendarConfig(enabled=True, edge=edge), [], TODAY).crop((0, 0, pane_w, size[1]))

    # a 4:3 photo fills the pane exactly: no free axis, so no feathering at all
    assert ImageChops.difference(render("hard", "4:3"), render("softer", "4:3")).getbbox() is None
    # a 16:9 photo leaves free space above and below: the feathered edge differs from the hard one
    assert ImageChops.difference(render("hard", "16:9"), render("softer", "16:9")).getbbox() is not None


@pytest.mark.parametrize("style,panel", [("dark", (17, 19, 23)), ("light", (246, 247, 249))])
@pytest.mark.parametrize("fmt", ["4:3", "16:9", "portrait", "pair"])
def test_info_line_is_one_panel_with_the_sidebar(photos, style, panel, fmt):
    size = (1280, 720)
    pane_w = round(size[0] * .75)
    cal = CalendarConfig(enabled=True, style=style, edge="hard")
    img = compose.compose_slot(photos[fmt], size, cal, [], TODAY, info=(["Sommer in Italien", "Lena"], ["14. Juli 2024", "Rom"]))
    assert img.getpixel((pane_w // 2, size[1] - 3)) == panel                  # Streifen in der Farbe der Leiste
    assert img.getpixel((pane_w // 2 + 8, size[1] // 2)) != panel                 # in der Mitte das Foto
    assert img.getpixel((pane_w - 3, size[1] - 3)) == img.getpixel((pane_w + 3, size[1] - 3))   # keine Naht
    fh = compose.foot_height([compose._aspect(p) for p in photos[fmt]], pane_w, size[1], size[0] / 100)
    left = img.crop((0, size[1] - fh, pane_w // 2, size[1])).getcolors(10000)
    assert len(left) > 2                                                      # die Schrift steht im Streifen


def test_glass_is_one_surface_without_edge_lines(photos):
    size = (1280, 720)
    pane_w = round(size[0] * .75)
    cal = CalendarConfig(enabled=True, style="glass", edge="hard")
    img = compose.compose_slot(photos["portrait"], size, cal, [], TODAY, info=(["A"], ["B"]))
    near = lambda a, b: max(abs(x - y) for x, y in zip(a, b)) <= 3            # noqa: E731
    for y in (100, size[1] - 20):                                             # an der Kante der Leiste, oben und unten
        assert near(img.getpixel((pane_w - 1, y)), img.getpixel((pane_w + 1, y)))
    # die freie Fläche neben dem Foto hat dieselbe Tönung wie die Infozeile
    assert near(img.getpixel((10, 300)), img.getpixel((10, size[1] - 5)))


def test_free_band_is_thin_first_then_grows_up_to_the_info_band_then_both_grow():
    u = 12.8
    m, f = round(compose.FREE_MIN_U * u), round(compose.FOOT_H_U * u)
    gh, free, info = compose.bands([.75], 960, 720, u)                          # Hochformat füllt die Höhe
    assert (free, info) == (m, f) and gh == 720 - m - f
    gh, free, info = compose.bands([.75, .75], 960, 720, u)                     # wenig Rest: nur oben mehr
    assert info == f and m < free <= f and gh + free + info == 720
    gh, free, info = compose.bands([1.5], 960, 720, u)                          # mehr Rest: erst oben bis gleich
    assert info == f or free == info
    gh, free, info = compose.bands([1.78], 960, 720, u)                         # viel Rest: beide gleich groß
    assert abs(free - info) <= 1 and info > f and gh + free + info == 720


def test_no_info_means_the_photos_use_the_full_height(photos):
    size = (640, 360)
    cal = CalendarConfig(enabled=True, style="dark", edge="hard")
    img = compose.compose_slot(photos["4:3"], size, cal, [], TODAY)           # 4:3 füllt die Fläche über die ganze Höhe
    assert img.getpixel((200, size[1] - 3)) != (17, 19, 23)


def test_pair_gap_is_narrow():
    rects = compose.plan_layout([.75, .75], 1440, 1080 - 125)
    gap = rects[1][0] - (rects[0][0] + rects[0][2])
    assert 0 < gap <= 0.006 * 1440


def test_slot_info_follows_the_overlay_fields(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace
    from framelink_frame.display import overlay
    photo = SimpleNamespace(album_name="Italien", owner_first="Lena", owner_last="K", captured_at=datetime(2024, 7, 14), lat=None, lon=None)
    cfg = SimpleNamespace(overlay=SimpleNamespace(enabled=True, fields=SimpleNamespace(album_name=True, owner=True, date=True, location=True)))
    monkeypatch.setattr(overlay._cfg_mod, "config", cfg)
    assert overlay.slot_info("g", {"g": photo}) == (["14. Juli 2024"], ["Lena", "Italien"])   # no place known: only the date on the left
    assert overlay.slot_info("zzz", {"g": photo}) == ([], [])
    cfg.overlay.enabled = False
    assert overlay.slot_info("g", {"g": photo}) is None


def test_feather_mask_can_keep_the_bottom_edge_hard():
    m = compose.feather_mask(300, 200, 0, 40, fade_bottom=False)
    assert m.getpixel((150, 0)) < 15 and m.getpixel((150, 199)) == 255


def test_a_long_right_side_may_use_the_room_a_short_left_side_leaves():
    from framelink_frame.display import footer
    f = footer.render_footer(1440, 77, 19.2, "dark", ["Anna"], ["27. August 2026", "Provinz Västra Götaland, Schweden"])
    g = footer.render_footer(1440, 77, 19.2, "dark", ["Anna"], ["27. August 2026", "Provinz Västra Götaland, Schweden"])
    assert f.tobytes() == g.tobytes()
    right = [x for x in range(720, 1440) if any(f.getpixel((x, y))[3] > 0 for y in range(77))]
    assert right and max(right) < 1440 - 2 * 19.2 + 2         # bleibt im Rand
    assert footer._fit(["27. August 2026", "Provinz Västra Götaland, Schweden"], 1.6 * 19.2, 1e9)[1].endswith("Schweden")


@pytest.mark.parametrize("style,panel", [("dark", (17, 19, 23)), ("light", (246, 247, 249))])
@pytest.mark.parametrize("fmt", ["16:9", "portrait", "pair"])
def test_info_line_on_top_mirrors_the_bottom_layout(photos, style, panel, fmt):
    size = (1280, 720)
    pane_w = round(size[0] * .75)
    cal = CalendarConfig(enabled=True, style=style, edge="hard")
    img = compose.compose_slot(photos[fmt], size, cal, [], TODAY, info=(["A"], ["B"]), info_top=True)
    assert img.getpixel((pane_w // 2, 3)) == panel                              # Streifen oben
    assert img.getpixel((pane_w // 2 + 8, size[1] // 2)) != panel                   # in der Mitte das Foto
    assert img.getpixel((pane_w - 3, 3)) == img.getpixel((pane_w + 3, 3))       # keine Naht zur Leiste
    foot = compose.foot_height([compose._aspect(p) for p in photos[fmt]], pane_w, size[1], size[0] / 100)
    assert img.getpixel((pane_w // 2 + 8, foot + 2)) != panel                       # direkt darunter beginnt das Foto


def test_photo_starts_right_below_the_thin_free_band_and_on_top_it_mirrors(photos):
    size = (1280, 720)
    cal = CalendarConfig(enabled=True, style="dark", edge="hard")
    m, f = round(compose.FREE_MIN_U * size[0] / 100), round(compose.FOOT_H_U * size[0] / 100)
    for top in (False, True):
        img = compose.compose_slot(photos["portrait"], size, cal, [], TODAY, info=(["A"], ["B"]), info_top=top)
        ys = [y for y in range(size[1]) if sum(abs(a - b) for a, b in zip(img.getpixel((size[0] * 3 // 8, y)), (80, 180, 90))) < 24]
        # Hochformat füllt die Höhe: das Foto beginnt nach dem dünnen Rand, die Infozeile liegt auf der anderen Seite
        assert abs(ys[0] - (f if top else m)) <= 1 and abs((size[1] - 1 - ys[-1]) - (m if top else f)) <= 1


def test_card_edge_sidebar_takes_leftover_width_up_to_the_cap():
    size = (1920, 1080)
    card = CalendarConfig(enabled=True, edge="card")
    plain = round(size[0] * compose.PANE_FRACTION)
    u = size[0] / 100
    # 4:3 single photo: the info band makes it narrower than the pane, the sidebar grows into that width, capped
    w = compose.pane_width([4 / 3], size, card, True)
    assert plain - round(compose.SIDE_GROW_U * u) <= w < plain
    # a portrait pair already fills the width: nothing to give away
    assert compose.pane_width([3 / 4, 3 / 4], size, card, True) >= plain - 2
    # other edges keep the fixed 75 %
    assert compose.pane_width([4 / 3], size, CalendarConfig(enabled=True, edge="hard"), True) == plain


def test_language_changes_names_dates_and_weather_words():
    from datetime import date
    from framelink_frame import i18n
    try:
        i18n.set_language("de")
        assert (i18n.dow(0), i18n.dow_long(5), i18n.month_long(12), i18n.word("rain"), i18n.word("week")) == ("Mo", "Samstag", "Dezember", "Regen", "KW")
        assert i18n.date_long(date(2024, 7, 14)) == "14. Juli 2024" and i18n.word("Sonnig") == "Sonnig"   # old stored text stays
        i18n.set_language("en")
        assert (i18n.dow(1), i18n.dow_long(5), i18n.month_long(12), i18n.word("rain")) == ("Tu", "Saturday", "December", "Rain")
        assert i18n.date_long(date(2024, 7, 14)) == "July 14, 2024" and i18n.word("in_days", n=3) == "in 3 d"
        i18n.set_language("xx")   # no table: English words
        assert i18n.word("rain") == "Rain"
    finally:
        i18n.set_language("de")


def test_sidebar_cache_follows_the_language():
    from framelink_frame import i18n
    from framelink_frame.sidebar.render import render_sidebar
    try:
        i18n.set_language("de")
        de = render_sidebar(FIXTURE["entries"], TODAY, (480, 1080))
        i18n.set_language("en")
        assert de.tobytes() != render_sidebar(FIXTURE["entries"], TODAY, (480, 1080)).tobytes()
    finally:
        i18n.set_language("de")


def test_card_layout_uses_one_spacing_everywhere():
    from framelink_frame.display import footer
    from framelink_frame.sidebar import render as sb
    from framelink_frame.sidebar.layout import PAD_U
    size, u = (1920, 1080), 19.2
    cal = CalendarConfig(enabled=True, edge="card")
    pad = compose.sidebar_pad(size, cal)
    assert pad == round(PAD_U * u)
    pw = compose.pane_width([4 / 3], size, cal, True)
    layout = sb._get(FIXTURE["entries"], TODAY, (size[0] - pw, size[1]), "dark", 4, True, "zebra", None, False, False, pad)[1]
    assert layout.pad_x == layout.pad_y == pad                                      # sidebar: left, right, top, bottom
    gh, free, foot = compose.bands([4 / 3], pw - pad, size[1], u, PAD_U, footer.CARD_FOOT_U)
    assert free == pad and foot == round(footer.CARD_FOOT_U * u)                    # photo: top; info line: PAD above and below the text
    assert compose.sidebar_pad(size, CalendarConfig(enabled=True, edge="hard")) is None


def test_wider_sidebar_keeps_type_size_and_weeks():
    from framelink_frame.sidebar import render as sb
    entries = FIXTURE["entries"]
    normal = sb._get(entries, TODAY, (480, 1080), "dark", 4, True, "zebra", None, False, False, 13, 480)[1]
    wide = sb._get(entries, TODAY, (567, 1080), "dark", 4, True, "zebra", None, False, False, 13, 480)[1]
    assert wide.u == normal.u and wide.weeks == normal.weeks and wide.sc == normal.sc   # same type, same rows
    assert wide.inner_w > normal.inner_w                                              # only more room for the text
    scaled = sb._get(entries, TODAY, (567, 1080), "dark", 4, True, "zebra", None, False, False, 13, None)[1]
    assert scaled.u > normal.u                                                        # without `base` the type would grow
