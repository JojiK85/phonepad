"""Unit and integration tests for PhonePad."""

from __future__ import annotations

import asyncio
import ctypes
from pathlib import Path
import tempfile
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from input_kbm import INPUT, KBMBackend
from input_xbox import XboxBackend
import network_utils
from server import PhonePadServer


def test_sendinput_struct_size() -> None:
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected


def test_kbm_uncharted_mapping_and_auto_sprint() -> None:
    kbm = KBMBackend(dry_run=True)

    # Uncharted default: auto_sprint is OFF so pushing stick forward does NOT press LShift (Roll)
    kbm.set_left_stick(0.0, 0.95)
    assert "W" in kbm._held_keys
    assert "LSHIFT" not in kbm._held_keys

    # Enable auto-sprint for other games -> LSHIFT activates on full forward stick
    kbm.set_config(auto_sprint=True)
    kbm.set_left_stick(0.0, 0.95)
    assert "LSHIFT" in kbm._held_keys
    kbm.set_config(auto_sprint=False)
    assert "LSHIFT" not in kbm._held_keys

    # Uncharted: Legacy of Thieves Collection exact screenshot mappings
    kbm.set_button("A", True)          # Jump / Shoulder Swap -> Space
    kbm.set_button("B", True)          # Roll / Evade / Take Cover -> C
    kbm.set_button("X", True)          # Melee -> F
    kbm.set_button("Y", True)          # Interact -> E
    kbm.set_button("L1", True)         # Rope / Grapple -> Q
    kbm.set_button("R1", True)         # Reload -> R
    kbm.set_button("GRENADE", True)    # Grenade -> G
    kbm.set_button("L3", True)         # Mark Enemy / Handbrake -> LShift
    kbm.set_button("R3", True)         # Zoom Scope -> Middle Mouse
    kbm.set_button("DPAD_UP", True)    # Hint -> T
    kbm.set_button("DPAD_RIGHT", True) # Weapon 2 -> 2
    kbm.set_button("DPAD_DOWN", True)  # Target Last Attacker -> Tab
    kbm.set_button("DPAD_LEFT", True)  # Weapon 1 -> 1
    kbm.set_button("BACK", True)       # Journal -> J
    kbm.set_button("START", True)      # Pause -> Esc
    kbm.set_trigger("L2", 0.9)         # Aim -> Right Mouse
    kbm.set_trigger("R2", 0.9)         # Fire -> Left Mouse

    assert {
        "W",
        "SPACE",
        "C",
        "F",
        "E",
        "Q",
        "R",
        "G",
        "LSHIFT",
        "T",
        "2",
        "TAB",
        "1",
        "J",
        "ESC",
    }.issubset(kbm._held_keys)
    assert {"right", "left", "middle"}.issubset(kbm._held_mouse)

    # Sub-pixel accumulation + right-stick tick
    kbm.move_mouse(0.6, 0.6, apply_invert=False)
    kbm.move_mouse(0.6, 0.6, apply_invert=False)
    assert abs(kbm._rem_x - 0.2) < 1e-6
    assert abs(kbm._rem_y - 0.2) < 1e-6

    kbm.set_right_stick(0.8, 0.5)
    kbm.tick(1.0 / 60.0)

    # Gyro Car Steering (proportional WASD + full lock)
    kbm.release_all()
    kbm.set_steer(-0.9)
    assert "A" in kbm._held_keys
    assert "D" not in kbm._held_keys
    kbm.set_steer(0.5)
    kbm.tick(0.02)
    assert "A" not in kbm._held_keys
    kbm.set_steer(0.0)
    assert "D" not in kbm._held_keys

    # Car Mode pedals & standard PC racing controls
    kbm.set_button("CAR_GAS", True)
    kbm.set_left_stick(-0.8, 0.0) # Steering with stick must NOT cancel Auto Gas W
    assert "W" in kbm._held_keys
    assert "A" in kbm._held_keys
    kbm.set_button("CAR_BRAKE", True)
    kbm.set_button("CAR_HANDBRAKE", True)
    kbm.set_button("CAR_NITRO", True)
    kbm.set_button("CAR_EXIT", True)
    kbm.set_button("CAR_HORN", True)
    assert {"W", "S", "SPACE", "LSHIFT", "E"}.issubset(kbm._held_keys)
    assert "left" in kbm._held_mouse

    # Windows quick keys + disconnect / panic release clears everything
    kbm.quick_key("LWIN", True)
    kbm.quick_key("BACKSPACE", True)
    kbm.quick_key("DELETE", True)
    kbm.quick_key("F12", True)
    kbm.quick_key("GRAVE", True)
    kbm.quick_key("RCTRL", True)
    kbm.quick_key("WINR")
    kbm.quick_key("CTRLA")
    assert {"LWIN", "BACKSPACE", "DELETE", "F12", "GRAVE", "RCTRL"}.issubset(kbm._held_vk_keys)

    # Trackpad scroll, horizontal scroll, and pinch zoom
    kbm.mouse_action("scroll", dy=1.0)
    kbm.mouse_action("hscroll", dy=1.0)
    kbm.mouse_action("zoom", dy=1.0)

    kbm.release_all()
    assert len(kbm._held_keys) == 0
    assert len(kbm._held_vk_keys) == 0
    assert len(kbm._held_mouse) == 0
    assert kbm._rs_x == 0.0 and kbm._rs_y == 0.0


def test_network_discovery_qr_and_tls() -> None:
    sample_ipconfig = """
Windows IP Configuration

Ethernet adapter Bluetooth Network Connection:

   Connection-specific DNS Suffix  . :
   IPv4 Address. . . . . . . . . . . : 192.168.44.10
   Subnet Mask . . . . . . . . . . . : 255.255.255.0

Wireless LAN adapter Local Area Connection* 10:

   IPv4 Address. . . . . . . . . . . : 192.168.137.1

Ethernet adapter vEthernet (WSL (Hyper-V firewall)):

   IPv4 Address. . . . . . . . . . . : 172.29.144.1
"""
    with patch("network_utils.subprocess.run") as mock_run:
        mock_run.return_value.stdout = sample_ipconfig
        with patch("network_utils._discover_socket_ips", return_value=[]):
            addrs = network_utils.discover_ipv4_addresses()

    ips = [a.ip for a in addrs]
    assert "192.168.44.10" in ips
    assert "192.168.137.1" in ips
    primary = network_utils.pick_primary_address(addrs)
    assert primary is not None
    assert primary.ip == "192.168.44.10"
    assert primary.category == "bluetooth"

    qr = network_utils.render_qr_terminal("https://192.168.44.10:8766")
    assert len(qr.splitlines()) >= 10

    with tempfile.TemporaryDirectory() as tmp:
        ctx = network_utils.ensure_self_signed_ssl(Path(tmp), ["192.168.44.10"])
        assert ctx is not None
        assert (Path(tmp) / "phonepad-cert.pem").exists()


def test_xbox_backend_graceful_status() -> None:
    xb = XboxBackend()
    assert isinstance(xb.available, bool)
    if not xb.available:
        assert xb.reason
    xb.release_all()
    xb.close()


class TestPhonePadServer(AioHTTPTestCase):
    async def get_application(self) -> web.Application:
        self.pad_server = PhonePadServer(
            port=8765,
            https_port=8766,
            requested_mode="kbm",
            dry_run=True,
        )
        return self.pad_server.create_app()

    async def test_http_websocket_and_shutdown(self) -> None:
        resp = await self.client.get("/")
        assert resp.status == 200
        html = await resp.text()
        assert "PHONEPAD" in html

        status_resp = await self.client.get("/api/status")
        assert status_resp.status == 200
        assert status_resp.headers.get("Access-Control-Allow-Origin") == "*"
        status_json = await status_resp.json()
        assert status_json["mode"] == "kbm"
        assert status_json["httpsPort"] == 8766
        assert status_json["mdnsHost"] == "phonepad.local"

        sw_resp = await self.client.get("/sw.js")
        assert sw_resp.status == 200
        assert sw_resp.headers.get("Service-Worker-Allowed") == "/"

        with tempfile.TemporaryDirectory() as tmp:
            assert network_utils.ensure_self_signed_ssl(Path(tmp), ["127.0.0.1"]) is not None
            assert (Path(tmp) / "phonepad-ca.crt").exists()

        udp = network_utils.UDPDiscoveryResponder(http_port=8765, https_port=8766)
        udp.start()
        udp.stop()

        manifest_resp = await self.client.get("/manifest.json")
        assert manifest_resp.status == 200
        manifest_json = await manifest_resp.json()
        assert manifest_json["display"] == "standalone"
        assert manifest_json["orientation"] == "any"

        icon_resp = await self.client.get("/static/icon-192.png")
        assert icon_resp.status == 200

        js_resp = await self.client.get("/static/app.js")
        assert js_resp.status == 200

        async with self.client.ws_connect("/ws") as ws:
            init_msg = await ws.receive_json()
            assert init_msg["t"] == "status"
            assert init_msg["httpsPort"] == 8766

            await ws.send_json({"t": "ping", "ts": 123.4})
            pong = await ws.receive_json()
            assert pong["t"] == "pong"
            assert pong["ts"] == 123.4

            await ws.send_json({"t": "btn", "id": "A", "down": True})
            await ws.send_json({"t": "btn", "id": "R1", "down": True})
            await ws.send_json({"t": "ls", "x": 0.0, "y": 0.95})
            await ws.send_json({"t": "steer", "x": -0.95})
            await asyncio.sleep(0.05)
            assert "SPACE" in self.pad_server.kbm._held_keys
            assert "R" in self.pad_server.kbm._held_keys
            assert "W" in self.pad_server.kbm._held_keys
            assert "A" in self.pad_server.kbm._held_keys
            assert "LSHIFT" not in self.pad_server.kbm._held_keys

            await ws.send_json({"t": "shutdown"})
            bye_msg = await ws.receive_json()
            assert bye_msg["t"] == "status"
            assert self.pad_server.stop_event is not None
            assert self.pad_server.stop_event.is_set()

        # After WebSocket closes, held inputs must be released automatically
        await asyncio.sleep(0.05)
        assert len(self.pad_server.kbm._held_keys) == 0
        assert len(self.pad_server.kbm._held_mouse) == 0
