"""Microsoft Flight Simulator (Windows): live aircraft data and commands over SimConnect.

A small client for SimConnect.dll, which comes with the simulator's free SDK. Everything
here runs on one thread (sim_loop); send() only queues, because a SimConnect handle isn't
meant to be shared. LIVE["sim"] is a dict of VARS values while connected, else None.
"""
import ctypes
import glob
import os
import queue
import struct
import time
from ctypes import POINTER, c_char_p, c_double, c_float, c_uint32, c_void_p

from .common import DATA_DIR, IS_WIN, debug
from .live import LIVE, LIVE_LOCK

# name -> (SimConnect variable, unit, decimals that matter on the deck)
VARS = {
    "airspeed": ("AIRSPEED INDICATED", "knots", 0),
    "altitude": ("INDICATED ALTITUDE", "feet", -1),
    "heading": ("PLANE HEADING DEGREES MAGNETIC", "degrees", 0),
    "vspeed": ("VERTICAL SPEED", "feet per minute", -1),
    "stall": ("STALL WARNING", "bool", 0),
    "on_ground": ("SIM ON GROUND", "bool", 0),
    "flaps": ("FLAPS HANDLE INDEX", "number", 0),
    "flaps_max": ("FLAPS NUM HANDLE POSITIONS", "number", 0),
    "trim": ("ELEVATOR TRIM PCT", "percent", 0),
    "fuel": ("FUEL TOTAL QUANTITY", "gallons", 1),
    "fuel_max": ("FUEL TOTAL CAPACITY", "gallons", 1),
    "parking_brake": ("BRAKE PARKING POSITION", "bool", 0),
    "landing_light": ("LIGHT LANDING", "bool", 0),
    "taxi_light": ("LIGHT TAXI", "bool", 0),
    "nav_light": ("LIGHT NAV", "bool", 0),
    "strobe_light": ("LIGHT STROBE", "bool", 0),
    "beacon_light": ("LIGHT BEACON", "bool", 0),
    "fuel_pump": ("GENERAL ENG FUEL PUMP SWITCH:1", "bool", 0),
    "pitot_heat": ("PITOT HEAT", "bool", 0),
}
# action "do" -> (SimConnect event, times to send it per press, name in the editor)
EVENTS = {
    "flaps_up": ("FLAPS_DECR", 1, "Flaps up one notch"),
    "flaps_down": ("FLAPS_INCR", 1, "Flaps down one notch"),
    "trim_down": ("ELEV_TRIM_DN", 4, "Trim nose down"),
    "trim_up": ("ELEV_TRIM_UP", 4, "Trim nose up"),
    "parking_brake": ("PARKING_BRAKES", 1, "Parking brake"),
    "landing_light": ("LANDING_LIGHTS_TOGGLE", 1, "Landing light"),
    "taxi_light": ("TOGGLE_TAXI_LIGHTS", 1, "Taxi light"),
    "nav_light": ("TOGGLE_NAV_LIGHTS", 1, "Nav lights"),
    "strobe_light": ("STROBES_TOGGLE", 1, "Strobe lights"),
    "beacon_light": ("TOGGLE_BEACON_LIGHTS", 1, "Beacon"),
    "fuel_pump": ("TOGGLE_ELECT_FUEL_PUMP1", 1, "Fuel pump"),
    "pitot_heat": ("PITOT_HEAT_TOGGLE", 1, "Pitot heat"),
    "pause": ("PAUSE_TOGGLE", 1, "Pause"),
}
# On/off things a live key can show: name -> (icon, label)
SWITCHES = {
    "parking_brake": ("car-brake-parking", "P. brake"),
    "landing_light": ("airplane-landing", "Landing"),
    "taxi_light": ("car-light-high", "Taxi"),
    "nav_light": ("lightbulb-on", "Nav"),
    "strobe_light": ("flash", "Strobe"),
    "beacon_light": ("alarm-light", "Beacon"),
    "fuel_pump": ("water-pump", "Fuel pump"),
    "pitot_heat": ("heat-wave", "Pitot heat"),
}
NUMBERS = {"flaps": "Flaps", "trim": "Trim", "fuel": "Fuel", "airspeed": "Airspeed", "altitude": "Altitude",
           "heading": "Heading", "vspeed": "Vertical speed"}

RECV_EXCEPTION, RECV_QUIT, RECV_DATA = 1, 3, 8     # SIMCONNECT_RECV_ID
FLOAT64, EVERY_SIM_FRAME = 4, 3
UNUSED, USER_AIRCRAFT = 0xFFFFFFFF, 0
DATA_OFFSET = 40                                   # values follow ten DWORDs
RETRY_EVERY, REDRAW_EVERY = 5, 0.4

_todo = queue.Queue()


def is_sim(app):
    """app is front_app()'s name: on Windows the process, e.g. FlightSimulator2024."""
    return (app or "").lower().replace(" ", "").startswith(("flightsimulator", "microsoftflightsimulator"))


def find_dll():
    """SimConnect.dll: $AJAZZ_SIMCONNECT, our settings folder, or an installed SDK."""
    paths = [os.environ.get("AJAZZ_SIMCONNECT", ""), os.path.join(DATA_DIR, "SimConnect.dll")]
    for root in (os.environ.get("MSFS2024_SDK"), os.environ.get("MSFS_SDK"), r"C:\MSFS 2024 SDK", r"C:\MSFS SDK"):
        if root:
            paths += glob.glob(os.path.join(glob.escape(root), "SimConnect SDK", "lib", "SimConnect.dll"))
    return next((p for p in paths if p and os.path.isfile(p)), None)


class SimLink:
    """One connection to the simulator. Raises OSError when it can't connect or is lost."""

    def __init__(self, dll):
        self.dll = dll
        self._declare()
        self.h = c_void_p()
        self._call("Open", ctypes.pointer(self.h), b"Ajazz Deck", None, 0, None, 0)
        self.values = {}
        for i, (var, unit, _) in enumerate(VARS.values()):
            # One definition each: a name this simulator doesn't know then only loses itself.
            self._call("AddToDataDefinition", self.h, i, var.encode(), unit.encode(), FLOAT64, 0.0, UNUSED)
            self._call("RequestDataOnSimObject", self.h, i, i, USER_AIRCRAFT, EVERY_SIM_FRAME, 1, 0, 5, 0)
        for i, (event, _, _) in enumerate(EVENTS.values()):
            self._call("MapClientEventToSimEvent", self.h, i, event.encode())

    def _declare(self):
        d, H = c_uint32, c_void_p
        for name, args in {
            "Open": [POINTER(H), c_char_p, H, d, H, d],
            "Close": [H],
            "AddToDataDefinition": [H, d, c_char_p, c_char_p, d, c_float, d],
            "RequestDataOnSimObject": [H, d, d, d, d, d, d, d, d],
            "MapClientEventToSimEvent": [H, d, c_char_p],
            "TransmitClientEvent": [H, d, d, d, d, d],
            "GetNextDispatch": [H, POINTER(c_void_p), POINTER(d)],
        }.items():
            f = getattr(self.dll, "SimConnect_" + name)
            f.argtypes, f.restype = args, ctypes.c_int32   # HRESULT: negative = failed

    def _call(self, name, *args):
        r = getattr(self.dll, "SimConnect_" + name)(*args)
        if r < 0:
            raise OSError(f"SimConnect_{name} failed (0x{r & 0xFFFFFFFF:08x})")

    def poll(self):
        """Take in everything the simulator sent since last time."""
        for _ in range(1000):
            p, size = c_void_p(), c_uint32()
            if self.dll.SimConnect_GetNextDispatch(self.h, ctypes.pointer(p), ctypes.pointer(size)) < 0 or not p.value:
                return                              # nothing waiting
            raw = ctypes.string_at(p.value, size.value)
            kind = struct.unpack_from("<I", raw, 8)[0]
            if kind == RECV_QUIT:
                raise OSError("the simulator was closed")
            if kind == RECV_EXCEPTION:
                debug("SimConnect exception %d (packet %d, item %d)" % struct.unpack_from("<3I", raw, 12))
            elif kind == RECV_DATA and len(raw) >= DATA_OFFSET + 8:
                i = struct.unpack_from("<I", raw, 12)[0]
                if i < len(VARS):
                    self.values[list(VARS)[i]] = c_double.from_buffer_copy(raw, DATA_OFFSET).value

    def send(self, do):
        _, times, _ = EVENTS[do]
        for _ in range(times):       # group 1 = highest priority, 0x10 = "group is a priority"
            self._call("TransmitClientEvent", self.h, USER_AIRCRAFT, list(EVENTS).index(do), 0, 1, 0x10)

    def close(self):
        self.dll.SimConnect_Close(self.h)


def send(do):
    """Queue a command from a key press; dropped when no simulator is connected."""
    if do in EVENTS and LIVE.get("sim") is not None:
        _todo.put(do)


def shown(values):
    """Values rounded to what the deck shows, so it only redraws on visible changes."""
    return {k: round(v, VARS[k][2]) for k, v in values.items()}


def _publish(state, data):
    with LIVE_LOCK:
        if LIVE["sim"] == data:
            return
        LIVE["sim"] = data
    with state.lock:
        state.live_dirty = True
        state.live_version += 1


def run_link(link, state):
    """Pump one connection until it is lost (OSError)."""
    drawn = 0
    _publish(state, {})
    while not state.stopped:
        link.poll()
        while not _todo.empty():
            link.send(_todo.get_nowait())
        now = time.monotonic()
        if now - drawn >= REDRAW_EVERY:
            drawn = now
            _publish(state, shown(link.values))
        time.sleep(0.05)


def sim_loop(state):
    """Connect whenever the simulator is in front, and stay connected until it closes."""
    if not IS_WIN:
        return
    last_error = None
    while not state.stopped:
        if is_sim(state.front.split("|")[0]):
            link = None
            try:
                path = find_dll()
                if not path:
                    raise OSError("SimConnect.dll not found; install the MSFS SDK or copy it to " + DATA_DIR)
                link = SimLink(ctypes.WinDLL(path))
                print("Connected to Flight Simulator.")
                last_error = None
                run_link(link, state)
            except OSError as e:
                if str(e) != last_error:           # log only when the reason changes
                    last_error = str(e)
                    print(f"Flight Simulator: {e}")
            finally:
                _publish(state, None)
                while not _todo.empty():
                    _todo.get_nowait()
                if link:
                    link.close()
        time.sleep(RETRY_EVERY)
