"""Virtual Xbox 360 Controller backend using vgamepad / ViGEmBus."""

from __future__ import annotations

import time
from typing import Callable


class XboxBackend:
    """Wraps vgamepad.VX360Gamepad with graceful fallback if driver is absent."""

    def __init__(self, on_rumble: Callable[[int, int], None] | None = None) -> None:
        self.available = False
        self.reason: str | None = None
        self._vg = None
        self._pad = None
        self._on_rumble = on_rumble
        self._button_map: dict[str, int] = {}

        self._ls_direct_x = 0.0
        self._ls_direct_y = 0.0
        self._steer_x = 0.0
        self._rs_direct_x = 0.0
        self._rs_direct_y = 0.0
        self._look_vx = 0.0
        self._look_vy = 0.0
        self._last_look_ts = 0.0
        self.sensitivity = 1.3
        self.invert_y = False

        self._try_init()

    def _try_init(self) -> None:
        try:
            import vgamepad as vg  # type: ignore[import-not-found]
        except Exception as exc:
            self.available = False
            self.reason = f"vgamepad package not installed ({exc})"
            return

        try:
            pad = vg.VX360Gamepad()
        except Exception as exc:
            self.available = False
            self.reason = (
                "ViGEmBus driver not detected. Install ViGEmBus Setup x64 and restart "
                f"PhonePad to enable Xbox 360 mode ({exc})."
            )
            return

        self._vg = vg
        self._pad = pad
        btn = vg.XUSB_BUTTON
        self._button_map = {
            "A": btn.XUSB_GAMEPAD_A,
            "B": btn.XUSB_GAMEPAD_B,
            "X": btn.XUSB_GAMEPAD_X,
            "Y": btn.XUSB_GAMEPAD_Y,
            "L1": btn.XUSB_GAMEPAD_LEFT_SHOULDER,
            "LB": btn.XUSB_GAMEPAD_LEFT_SHOULDER,
            "R1": btn.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "RB": btn.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "GRENADE": btn.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "L3": btn.XUSB_GAMEPAD_LEFT_THUMB,
            "R3": btn.XUSB_GAMEPAD_RIGHT_THUMB,
            "BACK": btn.XUSB_GAMEPAD_BACK,
            "START": btn.XUSB_GAMEPAD_START,
            "GUIDE": btn.XUSB_GAMEPAD_GUIDE,
            "DPAD_UP": btn.XUSB_GAMEPAD_DPAD_UP,
            "DPAD_DOWN": btn.XUSB_GAMEPAD_DPAD_DOWN,
            "DPAD_LEFT": btn.XUSB_GAMEPAD_DPAD_LEFT,
            "DPAD_RIGHT": btn.XUSB_GAMEPAD_DPAD_RIGHT,
            "CAR_HANDBRAKE": btn.XUSB_GAMEPAD_X,
            "CAR_NITRO": btn.XUSB_GAMEPAD_A,
            "CAR_HORN": btn.XUSB_GAMEPAD_BACK,
            "CAR_EXIT": btn.XUSB_GAMEPAD_Y,
        }

        if self._on_rumble is not None:
            try:
                pad.register_notification(callback_function=self._rumble_callback)
            except Exception:
                pass

        self.available = True
        self.reason = None

    def _rumble_callback(
        self,
        client: object,
        target: object,
        large_motor: int,
        small_motor: int,
        led_number: int,
        user_data: object,
    ) -> None:
        if self._on_rumble is not None:
            self._on_rumble(int(large_motor), int(small_motor))

    def set_config(
        self,
        *,
        sensitivity: float | None = None,
        invert_y: bool | None = None,
    ) -> None:
        if sensitivity is not None:
            self.sensitivity = max(0.1, min(6.0, float(sensitivity)))
        if invert_y is not None:
            self.invert_y = bool(invert_y)

    def set_button(self, button_id: str, down: bool) -> None:
        if not self.available or self._pad is None:
            return
        bid = button_id.upper()
        if bid in ("L2", "LT", "CAR_BRAKE"):
            self.set_trigger("L2", 1.0 if down else 0.0)
            return
        if bid in ("R2", "RT", "CAR_GAS"):
            self.set_trigger("R2", 1.0 if down else 0.0)
            return
        code = self._button_map.get(bid)
        if code is None:
            return
        if down:
            self._pad.press_button(button=code)
        else:
            self._pad.release_button(button=code)
        self._pad.update()

    def set_trigger(self, trigger_id: str, value: float) -> None:
        if not self.available or self._pad is None:
            return
        val = max(0.0, min(1.0, float(value)))
        tid = trigger_id.upper()
        if tid in ("L2", "LT"):
            self._pad.left_trigger_float(value_float=val)
        elif tid in ("R2", "RT"):
            self._pad.right_trigger_float(value_float=val)
        self._pad.update()

    def set_left_stick(self, x: float, y: float) -> None:
        if not self.available or self._pad is None:
            return
        self._ls_direct_x = max(-1.0, min(1.0, float(x)))
        self._ls_direct_y = max(-1.0, min(1.0, float(y)))
        combined_x = max(-1.0, min(1.0, self._ls_direct_x + self._steer_x))
        self._pad.left_joystick_float(x_value_float=combined_x, y_value_float=self._ls_direct_y)
        self._pad.update()

    def set_steer(self, x: float) -> None:
        self._steer_x = max(-1.0, min(1.0, float(x)))
        if not self.available or self._pad is None:
            return
        combined_x = max(-1.0, min(1.0, self._ls_direct_x + self._steer_x))
        self._pad.left_joystick_float(x_value_float=combined_x, y_value_float=self._ls_direct_y)
        self._pad.update()

    def set_right_stick(self, x: float, y: float) -> None:
        if not self.available or self._pad is None:
            return
        self._rs_direct_x = max(-1.0, min(1.0, float(x)))
        self._rs_direct_y = max(-1.0, min(1.0, float(y)))
        ry = -self._rs_direct_y if self.invert_y else self._rs_direct_y
        self._pad.right_joystick_float(x_value_float=self._rs_direct_x, y_value_float=ry)
        self._pad.update()

    def push_look_delta(self, dx: float, dy: float) -> None:
        """Convert touchpad/gyro pixel deltas into momentary right-stick deflection."""
        if not self.available or self._pad is None:
            return
        scale = 0.038 * self.sensitivity
        vx = max(-1.0, min(1.0, dx * scale))
        # Touchpad +dy is down -> gamepad right stick -Y is down
        vy_raw = -dy * scale
        vy = -vy_raw if self.invert_y else vy_raw
        vy = max(-1.0, min(1.0, vy))

        self._look_vx = vx
        self._look_vy = vy
        self._last_look_ts = time.monotonic()

        rx = max(-1.0, min(1.0, self._rs_direct_x + self._look_vx))
        ry = max(-1.0, min(1.0, self._rs_direct_y + self._look_vy))
        self._pad.right_joystick_float(x_value_float=rx, y_value_float=ry)
        self._pad.update()

    def tick(self) -> None:
        """Decay momentary touchpad/gyro look deflection back to neutral when idle."""
        if not self.available or self._pad is None:
            return
        if self._look_vx == 0.0 and self._look_vy == 0.0:
            return
        if time.monotonic() - self._last_look_ts > 0.045:
            self._look_vx *= 0.45
            self._look_vy *= 0.45
            if abs(self._look_vx) < 0.02:
                self._look_vx = 0.0
            if abs(self._look_vy) < 0.02:
                self._look_vy = 0.0
            ry_direct = -self._rs_direct_y if self.invert_y else self._rs_direct_y
            rx = max(-1.0, min(1.0, self._rs_direct_x + self._look_vx))
            ry = max(-1.0, min(1.0, ry_direct + self._look_vy))
            self._pad.right_joystick_float(x_value_float=rx, y_value_float=ry)
            self._pad.update()

    def release_all(self) -> None:
        """Reset all virtual Xbox buttons, triggers, and sticks to neutral."""
        self._ls_direct_x = 0.0
        self._ls_direct_y = 0.0
        self._steer_x = 0.0
        self._rs_direct_x = 0.0
        self._rs_direct_y = 0.0
        self._look_vx = 0.0
        self._look_vy = 0.0
        if not self.available or self._pad is None:
            return
        self._pad.reset()
        self._pad.update()

    def close(self) -> None:
        self.release_all()
        if self._pad is not None:
            try:
                self._pad.unregister_notification()
            except Exception:
                pass
            self._pad = None
