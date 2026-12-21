import pytest

from framelink_frame.config import load_config
from framelink_frame.webui import main as webui


@pytest.fixture
def cfg_file(monkeypatch, tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("schedule:\n  active_periods:\n    - {start: '08:00', end: '22:00'}\n")
    monkeypatch.setattr(webui, "_CONFIG_PATH", path)
    monkeypatch.setenv("FRAMELINK_IPC_DIR", str(tmp_path))
    monkeypatch.setattr(webui, "_write_cmd", lambda cmd: None)
    return path


def test_days_are_saved_and_read_back(cfg_file):
    period = {"start": "07:00", "end": "09:30", "days": ["mon", "fri"]}
    r = webui.app.test_client().post("/api/config/schedule", json={"active_periods": [period]})
    assert r.get_json() == {"ok": True}
    saved = load_config(cfg_file).schedule.active_periods[0]
    assert (saved.start, saved.end, saved.days) == ("07:00", "09:30", ["mon", "fri"])


@pytest.mark.parametrize("period", [{"start": "", "end": "22:00"}, {"start": "08:00", "end": "22:00", "days": ["xyz"]}])
def test_invalid_schedule_is_refused_and_not_written(cfg_file, period):
    before = cfg_file.read_text()
    r = webui.app.test_client().post("/api/config/schedule", json={"active_periods": [period]})
    assert r.status_code == 400
    assert cfg_file.read_text() == before


def test_every_settings_page_exists_and_is_linked(tmp_path, monkeypatch):
    """Die Übersicht verlinkt jede Unterseite, und jede Seite, die der Router lädt, steht im HTML."""
    import re
    html = webui.app.test_client().get("/").get_data(as_text=True)
    pages = set(re.findall(r'<section class="page" data-page="([^"]+)"', html))
    links = set(re.findall(r'data-go="([^"]+)"', html))
    assert links <= pages and {"remote", "settings"} <= pages
    assert {p for p in pages if p.startswith("settings/")} == links
    assert set(re.findall(r'^\s+"(settings[^"]*)":\s+\(\)', html, re.M)) == pages - {"remote"}


def test_every_page_title_has_an_english_translation():
    import json, re
    from framelink_frame.webui import main as webui
    html = (webui.Path(webui.__file__).parent / "templates" / "index.html").read_text(encoding="utf-8")
    en = json.loads(re.search(r"const EN = (\{.*?\n\});", html, re.S).group(1))
    titles = re.findall(r'data-title="([^"]+)"', html) + re.findall(r'class="menu-title">([^<]+)<', html)
    assert titles and [t for t in titles if t not in en] == []


def test_effect_rules_are_saved_read_back_and_bad_ones_refused(cfg_file):
    client = webui.app.test_client()
    rule = {"effect": "confetti", "repeat": "weekly", "days": ["fri"], "time_start": "18:00", "time_end": "23:00"}
    assert client.post("/api/config/display", json={"effects": {"mode": "auto", "rules": [rule]}}).get_json() == {"ok": True}
    saved = load_config(cfg_file).effects
    assert saved.mode == "auto" and [(r.effect, r.days, r.time_start) for r in saved.rules] == [("confetti", ["fri"], "18:00")]
    assert "effect_now" in client.get("/api/config/display").get_json()
    before = cfg_file.read_text()
    bad = client.post("/api/config/display", json={"effects": {"rules": [{"repeat": "once", "start": "2026-02-30"}]}})
    assert bad.status_code == 400 and cfg_file.read_text() == before


def test_off_button_setting_is_saved_without_losing_the_periods(cfg_file):
    assert not load_config(cfg_file).schedule.return_after_tv_off   # nobody's TV turns itself on unasked
    client = webui.app.test_client()
    assert client.post("/api/config/schedule", json={"return_after_tv_off": True}).get_json() == {"ok": True}
    saved = load_config(cfg_file).schedule
    assert saved.return_after_tv_off and saved.active_periods[0].end == "22:00"
    assert client.get("/api/config/schedule").get_json()["return_after_tv_off"] is True
