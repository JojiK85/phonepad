"""Zero-driver Windows SendInput keyboard & mouse backend for PhonePad.

Pre-mapped to match the exact in-game Uncharted: Legacy of Thieves Collection controls:
  - Left Stick: WASD (Move / Vehicle Steer & Accelerate-Reverse)
  - Right Stick / Touchpad / Gyro: Relative Mouse Look (MOUSEEVENTF_MOVE)
  - L2 / R2: Right Click (Aim) / Left Click (Fire)
  - L1 / R1: Q (Rope/Grapple) / R (Reload)
  - GRENADE: G (Throw Grenade)
  - A / B / X / Y: Space (Jump/Shoulder Swap) / C (Roll/Evade/Take Cover) / F (Melee) / E (Interact)
  - L3 / R3: Left Shift (Mark Enemy / Handbrake) / Middle Mouse (Zoom Scope)
  - D-Pad: T (Hint), 1 (Weapon 1), 2 (Weapon 2), Tab (Target Last Attacker)
  - Back (Journal) / Start (Pause): J / Esc
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import math
import subprocess
import sys
import threading

IS_WINDOWS = sys.platform == "win32"

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

WHEEL_DELTA = 120

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_input",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_input", _INPUT_UNION),
    ]


# Virtual key codes -> (vk_code, is_extended)
_VK_TABLE: dict[str, tuple[int, bool]] = {
    # Letters A-Z
    "A": (0x41, False),
    "B": (0x42, False),
    "C": (0x43, False),
    "D": (0x44, False),
    "E": (0x45, False),
    "F": (0x46, False),
    "G": (0x47, False),
    "H": (0x48, False),
    "I": (0x49, False),
    "J": (0x4A, False),
    "K": (0x4B, False),
    "L": (0x4C, False),
    "M": (0x4D, False),
    "N": (0x4E, False),
    "O": (0x4F, False),
    "P": (0x50, False),
    "Q": (0x51, False),
    "R": (0x52, False),
    "S": (0x53, False),
    "T": (0x54, False),
    "U": (0x55, False),
    "V": (0x56, False),
    "W": (0x57, False),
    "X": (0x58, False),
    "Y": (0x59, False),
    "Z": (0x5A, False),
    # Digits 0-9
    "0": (0x30, False),
    "1": (0x31, False),
    "2": (0x32, False),
    "3": (0x33, False),
    "4": (0x34, False),
    "5": (0x35, False),
    "6": (0x36, False),
    "7": (0x37, False),
    "8": (0x38, False),
    "9": (0x39, False),
    # Function keys F1-F12
    "F1": (0x70, False),
    "F2": (0x71, False),
    "F3": (0x72, False),
    "F4": (0x73, False),
    "F5": (0x74, False),
    "F6": (0x75, False),
    "F7": (0x76, False),
    "F8": (0x77, False),
    "F9": (0x78, False),
    "F10": (0x79, False),
    "F11": (0x7A, False),
    "F12": (0x7B, False),
    # OEM Punctuation
    "GRAVE": (0xC0, False),
    "MINUS": (0xBD, False),
    "EQUALS": (0xBB, False),
    "LBRACKET": (0xDB, False),
    "RBRACKET": (0xDD, False),
    "BACKSLASH": (0xDC, False),
    "SEMICOLON": (0xBA, False),
    "QUOTE": (0xDE, False),
    "COMMA": (0xBC, False),
    "PERIOD": (0xBE, False),
    "SLASH": (0xBF, False),
    # Control, Modifiers & Navigation
    "SPACE": (0x20, False),
    "TAB": (0x09, False),
    "CAPS": (0x14, False),
    "ESC": (0x1B, False),
    "LSHIFT": (0xA0, False),
    "RSHIFT": (0xA1, False),
    "LCTRL": (0xA2, False),
    "RCTRL": (0xA3, True),
    "LALT": (0xA4, False),
    "RALT": (0xA5, True),
    "LWIN": (0x5B, True),
    "APPS": (0x5D, True),
    "ENTER": (0x0D, False),
    "BACKSPACE": (0x08, False),
    "PRTSC": (0x2C, True),
    "INSERT": (0x2D, True),
    "DELETE": (0x2E, True),
    "HOME": (0x24, True),
    "END": (0x23, True),
    "PGUP": (0x21, True),
    "PGDN": (0x22, True),
    "UP": (0x26, True),
    "DOWN": (0x28, True),
    "LEFT": (0x25, True),
    "RIGHT": (0x27, True),
    # Media & Volume keys
    "VOLUME_MUTE": (0xAD, True),
    "VOLUME_DOWN": (0xAE, True),
    "VOLUME_UP": (0xAF, True),
    "MEDIA_NEXT": (0xB0, True),
    "MEDIA_PREV": (0xB1, True),
    "MEDIA_PLAY": (0xB3, True),
}

# Fallback PS/2 hardware scan codes in case MapVirtualKeyW is unavailable
_FALLBACK_SCANCODES: dict[str, int] = {
    "ESC": 0x01,
    "1": 0x02,
    "2": 0x03,
    "3": 0x04,
    "4": 0x05,
    "5": 0x06,
    "6": 0x07,
    "7": 0x08,
    "8": 0x09,
    "9": 0x0A,
    "0": 0x0B,
    "MINUS": 0x0C,
    "EQUALS": 0x0D,
    "BACKSPACE": 0x0E,
    "TAB": 0x0F,
    "Q": 0x10,
    "W": 0x11,
    "E": 0x12,
    "R": 0x13,
    "T": 0x14,
    "Y": 0x15,
    "U": 0x16,
    "I": 0x17,
    "O": 0x18,
    "P": 0x19,
    "LBRACKET": 0x1A,
    "RBRACKET": 0x1B,
    "ENTER": 0x1C,
    "LCTRL": 0x1D,
    "RCTRL": 0x1D,
    "A": 0x1E,
    "S": 0x1F,
    "D": 0x20,
    "F": 0x21,
    "G": 0x22,
    "H": 0x23,
    "J": 0x24,
    "K": 0x25,
    "L": 0x26,
    "SEMICOLON": 0x27,
    "QUOTE": 0x28,
    "GRAVE": 0x29,
    "LSHIFT": 0x2A,
    "BACKSLASH": 0x2B,
    "Z": 0x2C,
    "X": 0x2D,
    "C": 0x2E,
    "V": 0x2F,
    "B": 0x30,
    "N": 0x31,
    "M": 0x32,
    "COMMA": 0x33,
    "PERIOD": 0x34,
    "SLASH": 0x35,
    "RSHIFT": 0x36,
    "LALT": 0x38,
    "RALT": 0x38,
    "SPACE": 0x39,
    "CAPS": 0x3A,
    "F1": 0x3B,
    "F2": 0x3C,
    "F3": 0x3D,
    "F4": 0x3E,
    "F5": 0x3F,
    "F6": 0x40,
    "F7": 0x41,
    "F8": 0x42,
    "F9": 0x43,
    "F10": 0x44,
    "HOME": 0x47,
    "UP": 0x48,
    "PGUP": 0x49,
    "LEFT": 0x4B,
    "RIGHT": 0x4D,
    "END": 0x4F,
    "DOWN": 0x50,
    "PGDN": 0x51,
    "INSERT": 0x52,
    "DELETE": 0x53,
    "F11": 0x57,
    "F12": 0x58,
    "LWIN": 0x5B,
    "APPS": 0x5D,
    "PRTSC": 0x37,
}

# Quick Windows shortcut combos -> list of key names
_QUICK_COMBOS: dict[str, list[str]] = {
    "ALTTAB": ["LALT", "TAB"],
    "ALTF4": ["LALT", "F4"],
    "WINR": ["LWIN", "R"],
    "WIND": ["LWIN", "D"],
    "CTRLA": ["LCTRL", "A"],
    "CTRLC": ["LCTRL", "C"],
    "CTRLV": ["LCTRL", "V"],
    "CTRLZ": ["LCTRL", "Z"],
}

# Gamepad button -> Uncharted: Legacy of Thieves Collection PC exact bindings
BUTTON_KEY_MAP: dict[str, str] = {
    "A": "SPACE",
    "B": "C",
    "X": "F",
    "Y": "E",
    "L1": "Q",
    "LB": "Q",
    "R1": "R",
    "RB": "R",
    "GRENADE": "G",
    "L3": "LSHIFT",
    "BACK": "J",
    "START": "ESC",
    "DPAD_UP": "T",
    "DPAD_RIGHT": "2",
    "DPAD_DOWN": "TAB",
    "DPAD_LEFT": "1",
    "CAR_GAS": "W",
    "CAR_BRAKE": "S",
    "CAR_HANDBRAKE": "SPACE",
    "CAR_NITRO": "LSHIFT",
    "CAR_EXIT": "E",
}

BUTTON_MOUSE_MAP: dict[str, str] = {
    "L2": "right",
    "LT": "right",
    "R2": "left",
    "RT": "left",
    "R3": "middle",
    "CAR_HORN": "left",
}


class KBMBackend:
    """Windows SendInput hardware-scancode keyboard & relative mouse backend."""

    def __init__(self, dry_run: bool = False) -> None:
        self._dry_run = dry_run or not IS_WINDOWS
        self._lock = threading.Lock()
        self._user32 = ctypes.WinDLL("user32", use_last_error=True) if not self._dry_run else None
        if self._user32 is not None:
            self._user32.SendInput.argtypes = (
                wintypes.UINT,
                ctypes.POINTER(INPUT),
                ctypes.c_int,
            )
            self._user32.SendInput.restype = wintypes.UINT
            self._user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
            self._user32.MapVirtualKeyW.restype = wintypes.UINT

        self._held_keys: set[str] = set()
        self._held_vk_keys: set[str] = set()
        self._held_mouse: set[str] = set()

        # Left stick / sprint / gyro steering / car pedal state
        self._ls_x = 0.0
        self._ls_y = 0.0
        self._stick_w = False
        self._stick_s = False
        self._car_gas_held = False
        self._car_brake_held = False
        self._steer_x = 0.0
        self._steer_phase = 0.0
        self._l3_held = False
        self._auto_sprint_held = False

        # Right stick continuous look state
        self._rs_x = 0.0
        self._rs_y = 0.0

        # Sub-pixel mouse accumulation
        self._rem_x = 0.0
        self._rem_y = 0.0

        # Config (auto_sprint off by default for Uncharted because LShift is Roll/Cover)
        self.auto_sprint = False
        self.sensitivity = 1.3
        self.invert_y = False

        # Trackpad held buttons separate from gamepad triggers so they don't clobber
        self._trigger_l2_held = False
        self._trigger_r2_held = False
        self._send_denied_logged = False

    def _send_inputs(self, *items: INPUT) -> None:
        if self._dry_run or not items or self._user32 is None:
            return
        arr = (INPUT * len(items))(*items)
        sent = self._user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))
        if sent == 0 and not self._send_denied_logged:
            err = ctypes.get_last_error()
            if err == 5:
                self._send_denied_logged = True
                print(
                    "[PhonePad] WARNING: Windows SendInput returned ERROR_ACCESS_DENIED (5). "
                    "Start PhonePad directly from your Desktop (start.bat), or Run as Administrator for elevated games."
                )

    def _resolve_scancode(self, key_name: str) -> tuple[int, bool]:
        vk, extended = _VK_TABLE[key_name]
        if self._user32 is not None:
            sc = self._user32.MapVirtualKeyW(vk, 0)
            if sc:
                return int(sc), extended
        return _FALLBACK_SCANCODES[key_name], extended

    def _make_key_input(self, key_name: str, down: bool) -> INPUT:
        sc, extended = self._resolve_scancode(key_name)
        flags = KEYEVENTF_SCANCODE
        if extended:
            flags |= KEYEVENTF_EXTENDEDKEY
        if not down:
            flags |= KEYEVENTF_KEYUP
        return INPUT(
            type=INPUT_KEYBOARD,
            _input=_INPUT_UNION(
                ki=KEYBDINPUT(
                    wVk=0,
                    wScan=sc,
                    dwFlags=flags,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )

    def _set_key(self, key_name: str, down: bool) -> None:
        key_name = key_name.upper()
        if key_name not in _VK_TABLE:
            return
        with self._lock:
            is_held = key_name in self._held_keys
            if down == is_held:
                return
            if down:
                self._held_keys.add(key_name)
            else:
                self._held_keys.discard(key_name)
            inp = self._make_key_input(key_name, down)
        self._send_inputs(inp)

    def _set_mouse_button(self, button: str, down: bool) -> None:
        button = button.lower()
        flag_map = {
            "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
            "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
            "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
        }
        if button not in flag_map:
            return
        with self._lock:
            is_held = button in self._held_mouse
            if down == is_held:
                return
            if down:
                self._held_mouse.add(button)
            else:
                self._held_mouse.discard(button)
            flag = flag_map[button][0] if down else flag_map[button][1]
            inp = INPUT(
                type=INPUT_MOUSE,
                _input=_INPUT_UNION(
                    mi=MOUSEINPUT(
                        dx=0,
                        dy=0,
                        mouseData=0,
                        dwFlags=flag,
                        time=0,
                        dwExtraInfo=0,
                    )
                ),
            )
        self._send_inputs(inp)

    def _sync_sprint_key(self) -> None:
        should_sprint = self._l3_held or (self.auto_sprint and self._auto_sprint_held)
        self._set_key("LSHIFT", should_sprint)

    def set_config(
        self,
        *,
        auto_sprint: bool | None = None,
        sensitivity: float | None = None,
        invert_y: bool | None = None,
    ) -> None:
        if auto_sprint is not None:
            self.auto_sprint = bool(auto_sprint)
            self._sync_sprint_key()
        if sensitivity is not None:
            self.sensitivity = max(0.1, min(6.0, float(sensitivity)))
        if invert_y is not None:
            self.invert_y = bool(invert_y)

    def _sync_ws_keys(self) -> None:
        self._set_key("W", self._stick_w or self._car_gas_held)
        self._set_key("S", self._stick_s or self._car_brake_held)

    def set_button(self, button_id: str, down: bool) -> None:
        bid = button_id.upper()
        if bid == "CAR_GAS":
            self._car_gas_held = bool(down)
            self._sync_ws_keys()
            return
        if bid == "CAR_BRAKE":
            self._car_brake_held = bool(down)
            self._sync_ws_keys()
            return
        if bid in BUTTON_MOUSE_MAP:
            self._set_mouse_button(BUTTON_MOUSE_MAP[bid], down)
            return
        if bid == "L3" and self.auto_sprint:
            # When auto-sprint is enabled for other games, share LShift cleanly
            self._l3_held = down
            self._sync_sprint_key()
            return
        key = BUTTON_KEY_MAP.get(bid)
        if key:
            self._set_key(key, down)

    def set_trigger(self, trigger_id: str, value: float) -> None:
        tid = trigger_id.upper()
        pressed = value >= 0.25
        if tid in ("L2", "LT"):
            if pressed != self._trigger_l2_held:
                self._trigger_l2_held = pressed
                self._set_mouse_button("right", pressed)
        elif tid in ("R2", "RT"):
            if pressed != self._trigger_r2_held:
                self._trigger_r2_held = pressed
                self._set_mouse_button("left", pressed)

    def set_left_stick(self, x: float, y: float) -> None:
        x = max(-1.0, min(1.0, float(x)))
        y = max(-1.0, min(1.0, float(y)))
        self._ls_x = x
        self._ls_y = y

        deadzone = 0.22
        self._stick_w = y > deadzone
        self._stick_s = y < -deadzone
        self._sync_ws_keys()
        self._sync_horizontal_move()

        mag = math.hypot(x, y)
        self._auto_sprint_held = (y > 0.80) or (mag > 0.88 and y > 0.35)
        self._sync_sprint_key()

    def set_steer(self, x: float) -> None:
        """Set gyro steering (-1.0 left .. +1.0 right) for car/driving games."""
        self._steer_x = max(-1.0, min(1.0, float(x)))
        self._sync_horizontal_move()

    def _sync_horizontal_move(self, dt: float = 0.0) -> None:
        deadzone = 0.22
        if abs(self._ls_x) > deadzone:
            self._set_key("D", self._ls_x > deadzone)
            self._set_key("A", self._ls_x < -deadzone)
            return

        steer = self._steer_x
        steer_dz = 0.14
        if abs(steer) <= steer_dz:
            self._steer_phase = 0.0
            self._set_key("A", False)
            self._set_key("D", False)
            return

        target_key = "D" if steer > 0 else "A"
        other_key = "A" if steer > 0 else "D"
        self._set_key(other_key, False)

        mag = abs(steer)
        if mag >= 0.85:
            self._set_key(target_key, True)
            return

        if dt > 0.0:
            # Smooth 85ms duty-cycle pulse for proportional WASD steering
            period = 0.085
            self._steer_phase = (self._steer_phase + dt / period) % 1.0
            duty = 0.18 + ((mag - steer_dz) / (0.85 - steer_dz)) * 0.82
            self._set_key(target_key, self._steer_phase < duty)
        else:
            self._set_key(target_key, True)

    def set_right_stick(self, x: float, y: float) -> None:
        self._rs_x = max(-1.0, min(1.0, float(x)))
        self._rs_y = max(-1.0, min(1.0, float(y)))

    def move_mouse(self, dx: float, dy: float, apply_invert: bool = True) -> None:
        """Send relative mouse movement with sub-pixel remainder accumulation."""
        if apply_invert and self.invert_y:
            dy = -dy
        with self._lock:
            self._rem_x += dx
            self._rem_y += dy
            ix = int(math.trunc(self._rem_x))
            iy = int(math.trunc(self._rem_y))
            self._rem_x -= ix
            self._rem_y -= iy

        if ix == 0 and iy == 0:
            return

        inp = INPUT(
            type=INPUT_MOUSE,
            _input=_INPUT_UNION(
                mi=MOUSEINPUT(
                    dx=ix,
                    dy=iy,
                    mouseData=0,
                    dwFlags=MOUSEEVENTF_MOVE,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )
        self._send_inputs(inp)

    def tick(self, dt: float) -> None:
        """Integrate virtual right stick mouse look and proportional gyro WASD steering."""
        self._sync_horizontal_move(dt)
        mag = math.hypot(self._rs_x, self._rs_y)
        deadzone = 0.12
        if mag <= deadzone:
            return
        scaled = ((mag - deadzone) / (1.0 - deadzone)) ** 1.65
        nx = self._rs_x / mag
        ny = self._rs_y / mag
        # Base speed ~950 px/sec at full deflection and 1.0x sensitivity
        speed = 950.0 * self.sensitivity * scaled * dt
        dx = nx * speed
        # Gamepad +Y is UP, whereas Windows mouse +Y is DOWN
        dy = -ny * speed
        self.move_mouse(dx, dy, apply_invert=True)

    def mouse_action(self, action: str, down: bool | None = None, dy: float = 0.0) -> None:
        """Handle Trackpad mouse clicks and scroll wheel."""
        act = action.lower()
        if act in ("left", "right", "middle"):
            if down is None:
                self._set_mouse_button(act, True)
                self._set_mouse_button(act, False)
            else:
                self._set_mouse_button(act, bool(down))
        elif act in ("scroll", "hscroll", "zoom"):
            delta = int(round(dy * WHEEL_DELTA))
            if delta == 0:
                return
            flag = MOUSEEVENTF_HWHEEL if act == "hscroll" else MOUSEEVENTF_WHEEL
            wheel_inp = INPUT(
                type=INPUT_MOUSE,
                _input=_INPUT_UNION(
                    mi=MOUSEINPUT(
                        dx=0,
                        dy=0,
                        mouseData=ctypes.c_ulong(delta & 0xFFFFFFFF).value,
                        dwFlags=flag,
                        time=0,
                        dwExtraInfo=0,
                    )
                ),
            )
            if act == "zoom":
                self._send_inputs(
                    self._make_vk_input("LCTRL", True),
                    wheel_inp,
                    self._make_vk_input("LCTRL", False),
                )
            else:
                self._send_inputs(wheel_inp)

    def _make_vk_input(self, key_name: str, down: bool) -> INPUT:
        """Build a virtual-key INPUT event for Windows shell/UI hotkeys and Full Keyboard."""
        vk, extended = _VK_TABLE[key_name]
        sc = 0
        if key_name != "LWIN":
            sc, _ = self._resolve_scancode(key_name)
        flags = 0
        if extended and key_name != "LWIN":
            flags |= KEYEVENTF_EXTENDEDKEY
        if not down:
            flags |= KEYEVENTF_KEYUP
        return INPUT(
            type=INPUT_KEYBOARD,
            _input=_INPUT_UNION(
                ki=KEYBDINPUT(
                    wVk=vk,
                    wScan=sc,
                    dwFlags=flags,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )

    def adjust_brightness(self, delta: int) -> None:
        """Adjust internal laptop display brightness via Windows WMI without showing a console."""
        if self._dry_run or not IS_WINDOWS:
            return

        def _worker() -> None:
            ps_cmd = (
                "$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction SilentlyContinue; "
                "if ($m) { "
                f"$n = [Math]::Max(0, [Math]::Min(100, [int]$m.CurrentBrightness + ({int(delta)}))); "
                "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction SilentlyContinue | "
                "Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{ Timeout = 1; Brightness = $n } | Out-Null "
                "}"
            )
            run_kwargs: dict[str, object] = {
                "capture_output": True,
                "timeout": 4,
                "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            }
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            run_kwargs["startupinfo"] = si
            try:
                subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], **run_kwargs)
            except (OSError, subprocess.SubprocessError):
                pass

        threading.Thread(target=_worker, name="phonepad-brightness", daemon=True).start()

    def quick_key(self, code: str, down: bool | None = None) -> None:
        """Send a named shortcut or quick key from the Trackpad keyboard panel."""
        name = code.upper()
        if name == "BRIGHTNESS_UP":
            if down is None or down:
                self.adjust_brightness(10)
            return
        if name == "BRIGHTNESS_DOWN":
            if down is None or down:
                self.adjust_brightness(-10)
            return
        if name in _QUICK_COMBOS:
            self._send_combo(_QUICK_COMBOS[name])
            return
        if name not in _VK_TABLE:
            return
        if down is None:
            self._send_inputs(
                self._make_vk_input(name, True),
                self._make_vk_input(name, False),
            )
        else:
            with self._lock:
                is_held = name in self._held_vk_keys
                if bool(down) == is_held:
                    return
                if down:
                    self._held_vk_keys.add(name)
                else:
                    self._held_vk_keys.discard(name)
                inp = self._make_vk_input(name, bool(down))
            self._send_inputs(inp)

    def _send_combo(self, keys: list[str]) -> None:
        inputs = [self._make_vk_input(k, True) for k in keys]
        inputs.extend(self._make_vk_input(k, False) for k in reversed(keys))
        self._send_inputs(*inputs)

    def type_text(self, text: str) -> None:
        """Type Unicode text using SendInput KEYEVENTF_UNICODE."""
        if not text:
            return
        batch: list[INPUT] = []
        for ch in text:
            if ch == "\n":
                batch.append(self._make_key_input("ENTER", True))
                batch.append(self._make_key_input("ENTER", False))
                continue
            if ch == "\t":
                batch.append(self._make_key_input("TAB", True))
                batch.append(self._make_key_input("TAB", False))
                continue
            code = ord(ch)
            batch.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    _input=_INPUT_UNION(
                        ki=KEYBDINPUT(
                            wVk=0,
                            wScan=code,
                            dwFlags=KEYEVENTF_UNICODE,
                            time=0,
                            dwExtraInfo=0,
                        )
                    ),
                )
            )
            batch.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    _input=_INPUT_UNION(
                        ki=KEYBDINPUT(
                            wVk=0,
                            wScan=code,
                            dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                            time=0,
                            dwExtraInfo=0,
                        )
                    ),
                )
            )
        self._send_inputs(*batch)

    def release_all(self) -> None:
        """Immediately release every held key, mouse button, and stick state."""
        with self._lock:
            keys_to_release = list(self._held_keys)
            vk_keys_to_release = list(self._held_vk_keys)
            mouse_to_release = list(self._held_mouse)
            self._held_keys.clear()
            self._held_vk_keys.clear()
            self._held_mouse.clear()
            self._ls_x = 0.0
            self._ls_y = 0.0
            self._stick_w = False
            self._stick_s = False
            self._car_gas_held = False
            self._car_brake_held = False
            self._steer_x = 0.0
            self._steer_phase = 0.0
            self._rs_x = 0.0
            self._rs_y = 0.0
            self._l3_held = False
            self._auto_sprint_held = False
            self._trigger_l2_held = False
            self._trigger_r2_held = False
            self._rem_x = 0.0
            self._rem_y = 0.0

        release_inputs: list[INPUT] = []
        for key_name in keys_to_release:
            release_inputs.append(self._make_key_input(key_name, False))
        for vk_name in vk_keys_to_release:
            release_inputs.append(self._make_vk_input(vk_name, False))

        up_flags = {
            "left": MOUSEEVENTF_LEFTUP,
            "right": MOUSEEVENTF_RIGHTUP,
            "middle": MOUSEEVENTF_MIDDLEUP,
        }
        for btn in mouse_to_release:
            flag = up_flags.get(btn)
            if flag:
                release_inputs.append(
                    INPUT(
                        type=INPUT_MOUSE,
                        _input=_INPUT_UNION(
                            mi=MOUSEINPUT(
                                dx=0,
                                dy=0,
                                mouseData=0,
                                dwFlags=flag,
                                time=0,
                                dwExtraInfo=0,
                            )
                        ),
                    )
                )

        if release_inputs:
            self._send_inputs(*release_inputs)
