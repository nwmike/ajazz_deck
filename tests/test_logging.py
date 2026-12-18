"""Log volume: front-app lines only with --verbose; "Waiting for deck" once per reason."""
import pytest
from ajazz_deck import common, config, runner, state as state_mod


@pytest.mark.parametrize("verbose", [False, True])
def test_front_app_lines_need_verbose(monkeypatch, capsys, verbose):
    monkeypatch.setattr(common, "VERBOSE", verbose)
    cfg = config.migrate({"v": 5, "pages": [{"name": "Home"}, {"name": "Web", "apps": ["Safari"]}]})
    st = state_mod.State(cfg)
    st.on_front_app("Safari|com.apple.Safari")
    out = capsys.readouterr().out
    assert st.page == 1
    assert ("Front app: Safari" in out) == verbose
    assert ("-> page Web" in out) == verbose


def test_waiting_for_deck_logged_once_per_reason(monkeypatch, capsys):
    reasons = ["not found", "not found", "not found", "busy", "busy", "not found"]

    def fake_deck():
        if not reasons:
            raise KeyboardInterrupt  # stop the retry loop
        raise OSError(reasons.pop(0))

    monkeypatch.setattr(runner, "Deck", fake_deck)
    monkeypatch.setattr(runner, "RECONNECT_EVERY", 0)
    with pytest.raises(KeyboardInterrupt):
        runner.device_loop(state_mod.State(config.migrate({"v": 5, "pages": [{"name": "Home"}]})))
    lines = [l for l in capsys.readouterr().out.splitlines() if l.startswith("Waiting for deck")]
    assert lines == ["Waiting for deck... (not found)", "Waiting for deck... (busy)",
                     "Waiting for deck... (not found)"]
