from datetime import datetime

from framelink_frame.display import overlay
from framelink_frame.sync.icloud import PhotoMeta


def _photo(**kw):
    base = dict(guid="g", token="t", album_name="2022 Rom", owner_first="Yannik", owner_last="Köllmann",
                width=3, height=2, captured_at=datetime(2022, 7, 25))
    return PhotoMeta(**{**base, **kw})


def test_owner_is_shown_by_first_name_only():
    assert overlay._build_text(_photo()) == "2022 Rom  ·  Yannik  ·  25. Juli 2022"


def test_last_name_is_the_fallback_when_there_is_no_first_name():
    assert "Köllmann" in overlay._build_text(_photo(owner_first=None))
