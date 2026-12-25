import httpx
import pytest
import respx

from framelink_frame.config import PresenceConfig, load_config
from framelink_frame.display import main as display
from framelink_frame.presence import Presence, anyone_home
from framelink_frame.webui import main as webui

CFG = PresenceConfig(enabled=True, user="u", password="p", macs=["aa-bb-cc-dd-ee-01", "AA:BB:CC:DD:EE:02"])
URL = "http://fritz.box:49000/upnp/control/hosts"
HOME, GONE, UNKNOWN = (httpx.Response(200, text="<NewActive>1</NewActive>"),
                       httpx.Response(200, text="<NewActive>0</NewActive>"), httpx.Response(500, text="NoSuchEntry"))


@pytest.mark.parametrize("answers, expected", [
    ([HOME], True), ([GONE, HOME], True), ([UNKNOWN, HOME], True),
    ([GONE, GONE], False), ([GONE, UNKNOWN], None),
    ([httpx.ConnectError("x")], None),
])
def test_router_answers(answers, expected):
    with respx.mock:
        respx.post(URL).mock(side_effect=answers)
        assert anyone_home(CFG) is expected


def test_away_only_after_15_minutes_and_never_without_an_answer(monkeypatch):
    answer = {"v": False}
    monkeypatch.setattr("framelink_frame.presence.anyone_home", lambda cfg: answer["v"])
    p = Presence()
    p.last_seen = 0
    p.update(CFG, 899)
    assert not p.away
    p.update(CFG, 900)
    assert p.away
    answer["v"] = None          # router gone: back to the schedule, and the 15 minutes start again
    p.update(CFG, 901)
    assert not p.away
    answer["v"] = False
    p.update(CFG, 1000)
    assert not p.away


def test_tv_is_only_ours_while_on_and_not_switched_elsewhere(monkeypatch):
    monkeypatch.setattr(display, "_tv_power", lambda: "on")
    monkeypatch.setattr(display, "_our_input", "3.0.0.0")
    monkeypatch.setattr(display, "_tv_input", None)
    assert display._frame_on_tv()
    display._note_input("\tphys-addr: 1.0.0.0\n")
    assert not display._frame_on_tv()
    display._note_input("\torig-phys-addr: 1.0.0.0\n")
    display._note_input("\tnew-phys-addr: 3.0.0.0\n")
    assert display._frame_on_tv()
    monkeypatch.setattr(display, "_tv_power", lambda: "standby")
    assert not display._frame_on_tv()


def test_password_is_never_returned_and_not_sent_to_another_router(monkeypatch, tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("{}")
    monkeypatch.setattr(webui, "_CONFIG_PATH", path)
    monkeypatch.setattr(webui, "_write_cmd", lambda cmd: None)
    client = webui.app.test_client()
    client.post("/api/config/presence", json={"user": "u", "password": "secret", "macs": ["aa:bb:cc:dd:ee:01"]})
    shown = client.get("/api/config/presence").get_json()
    assert shown["password_set"] and "password" not in shown
    client.post("/api/config/presence", json={"user": "u", "password": ""})
    assert load_config(path).presence.password == "secret"
    client.post("/api/config/presence", json={"router": "evil.example"})
    assert load_config(path).presence.password == ""
    assert client.post("/api/config/presence", json={"macs": ["quatsch"]}).status_code == 400
