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
