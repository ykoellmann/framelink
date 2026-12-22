import subprocess

import pytest

from framelink_frame.display import main


@pytest.fixture
def cec(monkeypatch, tmp_path):
    """Fake adapter and cec-ctl; returns the recorded argument lists."""
    dev = tmp_path / "cec0"
    dev.touch()
    monkeypatch.setattr(main, "_CEC_DEV", str(dev))
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    calls = []
    address = {"value": "3.0.0.0"}

    def run(args, **kw):
        calls.append(args[3:])
        return subprocess.CompletedProcess(args, 0, stdout=f"\tPhysical Address           : {address['value']}\n")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(main, "_claim_once_awake", lambda source: None)   # tested on its own
    calls_obj = type("Calls", (), {"list": calls, "address": address})
    return calls_obj


def _verbs(calls):
    return [next(a for a in c if a in ("--playback", "--active-source", "--standby", "--image-view-on")) for c in calls]


def test_off_announces_the_active_source_before_standby(cec):
    assert main._cec_power(False)
    assert _verbs(cec.list) == ["--playback", "--active-source", "--standby"]
    assert "phys-addr=3.0.0.0" in cec.list[1]


def test_on_wakes_the_tv_and_selects_our_input(cec):
    assert main._cec_power(True)
    assert _verbs(cec.list) == ["--playback", "--image-view-on", "--active-source"]


def test_no_tv_on_the_bus_falls_back(cec):
    cec.address["value"] = "f.f.f.f"
    assert not main._cec_power(False)
    assert _verbs(cec.list) == ["--playback"]


def test_no_adapter_falls_back(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "_CEC_DEV", str(tmp_path / "missing"))
    assert not main._cec_power(True)


def test_the_frame_announces_itself_as_frame(cec):
    main._cec_power(True)
    assert cec.list[0][-2:] == ["--osd-name", "Frame"]


@pytest.mark.parametrize("active, windowed, switches", [(True, False, True), (False, False, False), (True, True, False)])
def test_show_takes_the_input_back_only_while_the_frame_should_be_on(active, windowed, switches):
    from types import SimpleNamespace
    calls = []
    fake = SimpleNamespace(_windowed=windowed, is_active_now=lambda: active, screen_on=lambda: calls.append("on"))
    assert main.DisplayService.handle_cmd(fake, "show") is False
    assert bool(calls) == switches


def _feed(button, *states):
    return [button.wake(state, at) for at, state in states]


def test_off_button_brings_the_frame_back_once():
    button = main.OffButton()
    assert _feed(button, (0, "on"), (3, "standby"), (6, "standby"), (9, None)) == [False, True, False, False]


def test_off_pressed_again_right_after_stays_off_but_works_later():
    button = main.OffButton()
    assert _feed(button, (0, "on"), (3, "standby"), (9, "on"), (20, "standby")) == [False, True, False, False]
    assert _feed(button, (200, "on"), (203, "standby")) == [False, True]


def test_a_tv_that_is_off_from_the_start_is_left_alone():
    assert _feed(main.OffButton(), (0, "standby"), (3, "standby")) == [False, False]


@pytest.mark.parametrize("answer, state", [("on (0x00)", "on"), ("standby (0x01)", "standby"),
                                           ("to-standby (0x03)", "standby"), ("to-on (0x02)", None)])
def test_tv_power_is_read_from_the_cec_answer(monkeypatch, answer, state):
    monkeypatch.setattr(main, "_cec_ctl", lambda *a: f"    REPORT_POWER_STATUS (0x90):\n\tpwr-state: {answer}\n")
    assert main._tv_power() == state


@pytest.mark.parametrize("states, claims", [([None, "standby", "on"], 2), (["standby"] * 15, 0)])
def test_input_is_asked_for_again_once_the_tv_is_awake(monkeypatch, states, claims):
    answers, sent = iter(states), []
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    monkeypatch.setattr(main, "_tv_power", lambda: next(answers))
    monkeypatch.setattr(main, "_cec_ctl", lambda *a: sent.append(a))
    main._claim_once_awake(("--active-source",))
    assert sent == [("--active-source",)] * claims


def test_a_standby_broadcast_wakes_a_tv_that_keeps_saying_on():
    button = main.OffButton()
    assert button.wake("on", 0) is False and button.standby(5) is True


def test_one_press_seen_as_broadcast_and_power_state_wakes_once():
    button = main.OffButton()
    button.wake("on", 0)
    assert [button.standby(5), button.wake("standby", 7)] == [True, False]


def test_a_second_broadcast_right_after_the_frame_is_back_stays_off():
    button = main.OffButton()
    assert [button.standby(5), button.standby(25), button.standby(100)] == [True, False, True]
