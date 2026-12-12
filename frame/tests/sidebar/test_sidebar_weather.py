from datetime import date, timedelta

import pytest
from PIL import ImageChops

from framelink_frame.sidebar.data import build_data
from framelink_frame.sidebar.icons import NAMES, icon_mask
from framelink_frame.sidebar.layout import build_layout
from framelink_frame.sidebar.render import render_sidebar, time_tile
from framelink_frame.sync.weather import describe

from sidebar_helpers import density

DAY = date(2026, 11, 21)
SIZE = (480, 1080)


def forecast(n=7, today=DAY):
    return {"days": [{"date": (today + timedelta(days=i)).isoformat(), "icon": "rain", "text": "Regen", "hi": 7 + i,
                      "lo": 2, "rain": 80, "wind": 18} for i in range(n)]}


def layout(dens="typical", weather=forecast(), show_time=True, size=SIZE):
    return build_layout(build_data(density(dens, DAY), DAY, weather["days"] if weather else None), size, 4, True, "zebra", show_time)


def test_wmo_codes_map_to_icon_and_text():
    assert describe(0) == ("sun", "Sonnig") and describe(63) == ("rain", "Regen") and describe(95) == ("storm", "Gewitter")
    assert describe(71)[0] == "snow" and describe(45)[0] == "fog"


@pytest.mark.parametrize("name", NAMES)
def test_every_icon_draws_something(name):
    assert icon_mask(name, 32).getbbox() is not None


@pytest.mark.parametrize("size", [(480, 1080), (341, 768), (320, 1024)])
@pytest.mark.parametrize("dens", ["empty", "typical", "full", "today6", "long"])
def test_weather_layout_fits(size, dens):
    L = layout(dens, size=size)
    assert L.height <= L.budget + 1e-6
    s = L.status
    assert s is not None and s.time_icon_x is not None
    right = L.pad_x + L.inner_w
    assert s.time_x + s.time_w <= right + .5
    assert all(a.text_x + 1 < b.icon_x for a, b in zip(s.items, s.items[1:]))
    for b in L.blocks:
        for r in b.rows:
            if r.wx_px:
                assert r.wx_text_x + 1 >= r.text_x    # Wetter überlappt den Termintext nicht (Text wurde gekürzt)
                assert r.wx_text_x <= L.size[0] - L.pad_x + 1


def test_padding_and_height_fill():
    L = layout("empty")
    assert L.pad_x == pytest.approx(.9 * L.u) and L.pad_y == pytest.approx(.55 * L.u)
    last = L.blocks[-1]
    assert last.y + last.h == pytest.approx(L.size[1] - L.pad_y, abs=1)


def test_without_weather_there_is_no_status_line_and_no_weather_cells():
    L = layout(weather=None)
    assert L.status is None and not any(r.wx_px for b in L.blocks for r in b.rows)


def test_days_beyond_the_forecast_show_a_countdown_only_with_events():
    L = layout("typical")
    rows = {r.day: r for b in L.blocks for r in b.rows}
    assert rows[DAY].wx_text == "7°/2°" and rows[DAY + timedelta(days=3)].wx_icon == "rain"
    assert rows[DAY - timedelta(days=2)].wx_text == ""                      # Vergangenheit ohne Wetter
    assert not [r for r in rows.values() if r.day > DAY + timedelta(days=6) and r.wx_text]   # standardmäßig aus
    data = build_data(density("typical", DAY), DAY, forecast()["days"])
    on = build_layout(data, SIZE, 4, True, "zebra", True, countdown=True)
    far = [r for b in on.blocks for r in b.rows if r.day > DAY + timedelta(days=6) and r.wx_text]
    assert far and all(r.wx_text.startswith("in ") and not r.wx_icon for r in far)


def test_time_tile_only_when_there_is_room_and_it_changes_the_minute():
    kw = dict(entries=density("typical", DAY), today=DAY, size=SIZE, weather=forecast())
    a, b = time_tile("09:41", **kw), time_tile("12:08", **kw)
    assert a is not None and a[1] == b[1] and a[0].size == b[0].size
    assert ImageChops.difference(a[0], b[0]).getbbox() is not None
    assert time_tile("09:41", **{**kw, "weather": None}) is None


def test_sidebar_reserves_the_time_slot_only_with_show_time():
    kw = dict(entries=density("typical", DAY), today=DAY, size=SIZE, weather=forecast())
    assert render_sidebar(show_time=True, **kw).size == render_sidebar(show_time=False, **kw).size
    assert layout(show_time=False).status.time_icon_x is None


def test_vacation_lanes_only_narrow_the_weeks_they_touch():
    from sidebar_helpers import entry
    mon = DAY - timedelta(days=DAY.weekday())
    e = [entry("vacation", f"Urlaub {i}", mon + timedelta(days=i), mon + timedelta(days=4 + i)) for i in range(4)]
    L = build_layout(build_data(e, DAY), SIZE, 4, True, "zebra")
    x = [b.rows[0].text_x for b in L.blocks]
    assert x[0] > x[-1]                    # Woche mit vier Spuren: Text beginnt weiter rechts
    assert x[-1] == x[-2] and x[-1] < x[0]  # freie Wochen behalten die volle Breite


def test_multi_line_survives_the_today_line():
    """Mit Heute-Zeile fehlt Höhe: erst kleinere Schrift, nicht gleich einzeilig."""
    from sidebar_helpers import entry
    e = [entry("appointment", f"Termin {k} {d}", DAY + timedelta(days=d)) for d in range(0, 7) for k in "ab"]
    L = build_layout(build_data(e, DAY, forecast()["days"]), SIZE, 3, True, "zebra", True)
    assert L.weeks == 3 and not L.one_line and L.height <= L.budget + 1e-6
