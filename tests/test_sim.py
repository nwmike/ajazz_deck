"""Flight Simulator: the SimConnect client (against a fake DLL), drawing, key presses."""
import ctypes
import struct
import types

import pytest
from ajazz_deck import actions, config, device, live, render, sim, state as state_mod


def packet(kind, *dwords, value=None):
    body = struct.pack(f"<{3 + len(dwords)}I", 0, 0, kind, *dwords)
    return body + (struct.pack("<d", value) if value is not None else b"")


def data(name, value):
    i = list(sim.VARS).index(name)
    return packet(sim.RECV_DATA, i, 0, i, 0, 1, 1, 1, value=value)


def fake_dll(inbox=(), open_result=0):
    """Plain functions standing in for SimConnect.dll; dll.log records the calls."""
    dll = types.SimpleNamespace(log=[], inbox=list(inbox), keep=[])

    def fn(name, result=0):
        def f(*a):
            dll.log.append((name,) + a)
            return result
        return f

    def dispatch(h, pp, size):
        if not dll.inbox:
            return -2147467259        # E_FAIL: nothing waiting
        buf = ctypes.create_string_buffer(dll.inbox.pop(0))
        dll.keep.append(buf)
        pp.contents.value = ctypes.addressof(buf)
        size.contents.value = len(buf.raw) - 1
        return 0
    for n in ("Close", "AddToDataDefinition", "RequestDataOnSimObject", "MapClientEventToSimEvent",
              "TransmitClientEvent"):
        setattr(dll, "SimConnect_" + n, fn(n))
    dll.SimConnect_Open = fn("Open", open_result)
    dll.SimConnect_GetNextDispatch = dispatch
    return dll


def test_link_asks_for_every_value_and_event():
    dll = fake_dll()
    sim.SimLink(dll)
    names = [c[3] for c in dll.log if c[0] == "AddToDataDefinition"]
    assert names == [v[0].encode() for v in sim.VARS.values()]
    ids = [c[2] for c in dll.log if c[0] == "AddToDataDefinition"]
    assert len(set(ids)) == len(ids), "one definition each, so an unknown name can't shift the others"
    assert [c[3] for c in dll.log if c[0] == "MapClientEventToSimEvent"] == [e[0].encode() for e in sim.EVENTS.values()]


def test_poll_reads_values_and_survives_exceptions():
    link = sim.SimLink(fake_dll([data("airspeed", 103.7), packet(sim.RECV_EXCEPTION, 7, 1, 2), data("flaps", 2.0)]))
    link.poll()
    assert link.values == {"airspeed": pytest.approx(103.7), "flaps": 2.0}
    assert sim.shown({"airspeed": 103.7, "altitude": 3484.0}) == {"airspeed": 104, "altitude": 3480}


def test_not_running_and_quit_raise():
    with pytest.raises(OSError, match="Open failed"):
        sim.SimLink(fake_dll(open_result=-2147467259))
    with pytest.raises(OSError, match="closed"):
        sim.SimLink(fake_dll([packet(sim.RECV_QUIT)])).poll()


def test_key_press_reaches_the_simulator():
    st = state_mod.State(config.migrate({"pages": [{"name": "Home"}]}))
    dll = fake_dll([data("landing_light", 1.0)])
    link = sim.SimLink(dll)
    actions.run_action({"type": "sim", "do": "landing_light"})      # not connected yet: dropped
    live.LIVE["sim"] = {}
    actions.run_action({"type": "sim", "do": "trim_up"})
    actions.run_action({"type": "sim", "do": "nonsense"})
    dll.SimConnect_TransmitClientEvent = lambda *a: dll.log.append(("sent", a[2])) or setattr(st, "stopped", True) or 0
    sim.run_link(link, st)
    sent = [c[1] for c in dll.log if c[0] == "sent"]
    assert sent == [list(sim.EVENTS).index("trim_up")] * sim.EVENTS["trim_up"][1]
    assert live.live_get("sim") == {"landing_light": 1} and st.live_dirty


@pytest.mark.parametrize("app, yes", [("FlightSimulator2024", True), ("FlightSimulator", True),
                                      ("Microsoft Flight Simulator 2024", True), ("Safari", False), ("", False)])
def test_is_sim(app, yes):
    assert sim.is_sim(app) == yes


def test_flight_page_uses_known_names():
    keys = config.FLIGHT_PAGE["keys"].values()
    assert {k["action"]["do"] for k in keys if k.get("action", {}).get("type") == "sim"} <= set(sim.EVENTS)
    assert {k["live"]["show"] for k in keys if k.get("live")} <= set(sim.SWITCHES) | set(sim.NUMBERS)
    glyphs = [k["glyph"] for k in keys if k.get("glyph")] + [g for g, _ in sim.SWITCHES.values()]
    assert [g for g in glyphs if g not in render.mdi_names()] == []


CASES = [None, {}, {k: 0 for k in sim.VARS}, dict({k: 1 for k in sim.VARS}, stall=1, on_ground=0, altitude=12500),
         {k: -5 for k in sim.VARS}]


@pytest.mark.parametrize("theme", ["future", "classic"])
@pytest.mark.parametrize("case", CASES)
def test_everything_renders(theme, case):
    render._render_errors.clear()   # other tests cause some on purpose
    live.LIVE.update(sim=case, front="FlightSimulator2024")
    for show in [*sim.SWITCHES, *sim.NUMBERS, None, "nonsense"]:
        render.render_key({"live": {"type": "sim", "show": show}, "color": "#38bdf8"}, theme, 1)
    assert render.render_side({"type": "auto", "height": 360}, theme, "Flight").size == (device.SIDE_W, 360)
    assert not render._render_errors
