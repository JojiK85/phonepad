"""PhonePad HTTP + WebSocket server for Windows PC gaming from an Android phone."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
from pathlib import Path
import socket
import sys
import time
from typing import Any

from aiohttp import WSMsgType, web

from input_kbm import KBMBackend
from input_xbox import XboxBackend
from network_utils import (
    MDNSResponder,
    UDPDiscoveryResponder,
    category_label,
    discover_ipv4_addresses,
    ensure_self_signed_ssl,
    pick_primary_address,
    render_qr_terminal,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CERTS_DIR = BASE_DIR / "certs"
PID_FILE = BASE_DIR / "phonepad.pid"
TICK_TASK_KEY = web.AppKey("tick_task", asyncio.Task)


class PhonePadServer:
    """Coordinates WebSocket controller input, dual backends, and safety watchdogs."""

    def __init__(
        self,
        port: int = 8765,
        https_port: int | None = 8766,
        requested_mode: str = "auto",
        dry_run: bool = False,
    ) -> None:
        self.port = port
        self.https_port = https_port
        self.dry_run = dry_run
        self.loop: asyncio.AbstractEventLoop | None = None
        self.stop_event: asyncio.Event | None = None

        self.kbm = KBMBackend(dry_run=dry_run)
        self.xbox = XboxBackend(on_rumble=self._on_xbox_rumble_threadsafe)
        self.mdns = MDNSResponder() if not dry_run else None
        self.udp_discovery = (
            UDPDiscoveryResponder(http_port=port, https_port=https_port)
            if not dry_run
            else None
        )

        if requested_mode == "xbox" and self.xbox.available:
            self.mode = "xbox"
        elif requested_mode == "kbm":
            self.mode = "kbm"
        else:
            self.mode = "xbox" if self.xbox.available else "kbm"

        self.active_ws: web.WebSocketResponse | None = None
        self._last_msg_ts: float = 0.0
        self._last_rumble_sent_ts: float = 0.0
        self._last_rumble_pair: tuple[int, int] = (0, 0)
        self._watchdog_released = True

    def _on_xbox_rumble_threadsafe(self, large_motor: int, small_motor: int) -> None:
        if self.loop is None or self.loop.is_closed():
            return
        self.loop.call_soon_threadsafe(self._handle_rumble, large_motor, small_motor)

    def _handle_rumble(self, large_motor: int, small_motor: int) -> None:
        ws = self.active_ws
        if ws is None or ws.closed or self.mode != "xbox":
            return
        pair = (large_motor, small_motor)
        now = time.monotonic()
        is_stop = pair == (0, 0)
        if not is_stop and pair == self._last_rumble_pair and (now - self._last_rumble_sent_ts) < 0.05:
            return
        if not is_stop and (now - self._last_rumble_sent_ts) < 0.045:
            return
        self._last_rumble_pair = pair
        self._last_rumble_sent_ts = now
        asyncio.create_task(
            self._safe_send(ws, {"t": "rumble", "large": large_motor, "small": small_motor})
        )

    async def _safe_send(self, ws: web.WebSocketResponse, payload: dict[str, Any]) -> None:
        if ws.closed:
            return
        try:
            await ws.send_json(payload)
        except Exception:
            pass

    def release_all_inputs(self, reason: str = "") -> None:
        self.kbm.release_all()
        self.xbox.release_all()
        if reason:
            print(f"[PhonePad] Released all inputs ({reason})")

    def status_payload(self, toast: str | None = None) -> dict[str, Any]:
        addrs = discover_ipv4_addresses()
        payload: dict[str, Any] = {
            "t": "status",
            "mode": self.mode,
            "xboxAvailable": self.xbox.available,
            "xboxReason": self.xbox.reason,
            "httpPort": self.port,
            "httpsPort": self.https_port,
            "hostname": f"{socket.gethostname()}.local",
            "mdnsHost": MDNSResponder.HOST_NAME,
            "ips": [a.ip for a in addrs if a.category != "apipa"],
        }
        if toast:
            payload["toast"] = toast
        return payload

    async def handle_index(self, request: web.Request) -> web.Response:
        index_path = STATIC_DIR / "index.html"
        return web.FileResponse(
            index_path,
            headers={"Cache-Control": "no-store, must-revalidate"},
        )

    async def handle_manifest(self, request: web.Request) -> web.Response:
        manifest_path = STATIC_DIR / "manifest.json"
        return web.FileResponse(
            manifest_path,
            headers={"Cache-Control": "no-store"},
        )

    async def handle_sw(self, request: web.Request) -> web.Response:
        sw_path = STATIC_DIR / "sw.js"
        return web.FileResponse(
            sw_path,
            headers={
                "Cache-Control": "no-store, must-revalidate",
                "Service-Worker-Allowed": "/",
            },
        )

    async def handle_ca_cert(self, request: web.Request) -> web.Response:
        ca_path = CERTS_DIR / "phonepad-ca.crt"
        if not ca_path.exists():
            return web.Response(status=404, text="CA certificate not generated")
        return web.FileResponse(
            ca_path,
            headers={
                "Content-Type": "application/x-x509-ca-cert",
                "Content-Disposition": 'attachment; filename="phonepad-ca.crt"',
                "Cache-Control": "no-store",
            },
        )

    async def handle_status(self, request: web.Request) -> web.Response:
        addrs = discover_ipv4_addresses()
        return web.json_response(
            {
                "app": "phonepad",
                "mode": self.mode,
                "xboxAvailable": self.xbox.available,
                "xboxReason": self.xbox.reason,
                "port": self.port,
                "httpsPort": self.https_port,
                "hostname": f"{socket.gethostname()}.local",
                "mdnsHost": MDNSResponder.HOST_NAME,
                "addresses": [
                    {
                        "ip": a.ip,
                        "adapter": a.adapter,
                        "category": a.category,
                        "label": category_label(a.category),
                        "url": a.url(self.port),
                    }
                    for a in addrs
                ],
            }
        )

    async def handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=15.0)
        await ws.prepare(request)

        peer = request.remote or "unknown"
        if self.active_ws is not None and not self.active_ws.closed:
            print(f"[PhonePad] Replacing previous phone connection with {peer}")
            self.release_all_inputs("new client connected")
            with contextlib.suppress(Exception):
                await self.active_ws.close(code=4000, message=b"Replaced by new controller")

        self.active_ws = ws
        self._last_msg_ts = time.monotonic()
        self._watchdog_released = False
        print(f"[PhonePad] Phone connected: {peer} (mode={self.mode.upper()})")
        await self._safe_send(ws, self.status_payload())

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    self._last_msg_ts = time.monotonic()
                    self._watchdog_released = False
                    await self._dispatch_message(ws, msg.data)
                elif msg.type == WSMsgType.ERROR:
                    print(f"[PhonePad] WebSocket error from {peer}: {ws.exception()}")
        finally:
            if self.active_ws is ws:
                self.active_ws = None
                self.release_all_inputs(f"disconnected {peer}")
            print(f"[PhonePad] Phone disconnected: {peer}")

        return ws

    async def _dispatch_message(self, ws: web.WebSocketResponse, raw: str) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(data, dict):
            return

        msg_type = data.get("t")
        if msg_type == "ping":
            await self._safe_send(ws, {"t": "pong", "ts": data.get("ts")})
            return

        if msg_type == "btn":
            btn_id = str(data.get("id", ""))
            down = bool(data.get("down", False))
            if self.mode == "xbox" and self.xbox.available:
                self.xbox.set_button(btn_id, down)
            else:
                self.kbm.set_button(btn_id, down)
            return

        if msg_type == "trig":
            trig_id = str(data.get("id", ""))
            val = float(data.get("v", 0.0))
            if self.mode == "xbox" and self.xbox.available:
                self.xbox.set_trigger(trig_id, val)
            else:
                self.kbm.set_trigger(trig_id, val)
            return

        if msg_type == "ls":
            x = float(data.get("x", 0.0))
            y = float(data.get("y", 0.0))
            if self.mode == "xbox" and self.xbox.available:
                self.xbox.set_left_stick(x, y)
            else:
                self.kbm.set_left_stick(x, y)
            return

        if msg_type == "steer":
            x = float(data.get("x", 0.0))
            if self.mode == "xbox" and self.xbox.available:
                self.xbox.set_steer(x)
            else:
                self.kbm.set_steer(x)
            return

        if msg_type == "rs":
            x = float(data.get("x", 0.0))
            y = float(data.get("y", 0.0))
            if self.mode == "xbox" and self.xbox.available:
                self.xbox.set_right_stick(x, y)
            else:
                self.kbm.set_right_stick(x, y)
            return

        if msg_type == "look":
            dx = float(data.get("dx", 0.0))
            dy = float(data.get("dy", 0.0))
            if self.mode == "xbox" and self.xbox.available:
                self.xbox.push_look_delta(dx, dy)
            else:
                self.kbm.move_mouse(dx, dy, apply_invert=True)
            return

        if msg_type == "mode":
            target = str(data.get("mode", "kbm")).lower()
            if target == "xbox":
                if self.xbox.available:
                    if self.mode != "xbox":
                        self.release_all_inputs("switched to Xbox 360")
                        self.mode = "xbox"
                    await self._safe_send(ws, self.status_payload("Switched to Xbox 360 Controller"))
                else:
                    self.mode = "kbm"
                    await self._safe_send(
                        ws,
                        self.status_payload(self.xbox.reason or "Xbox 360 driver unavailable"),
                    )
            else:
                if self.mode != "kbm":
                    self.release_all_inputs("switched to KB+M")
                    self.mode = "kbm"
                await self._safe_send(ws, self.status_payload("Switched to KB+M (Uncharted)"))
            return

        if msg_type == "cfg":
            auto_sprint = data.get("autoSprint")
            sensitivity = data.get("sensitivity")
            invert_y = data.get("invertY")
            self.kbm.set_config(
                auto_sprint=auto_sprint if auto_sprint is not None else None,
                sensitivity=sensitivity if sensitivity is not None else None,
                invert_y=invert_y if invert_y is not None else None,
            )
            self.xbox.set_config(
                sensitivity=sensitivity if sensitivity is not None else None,
                invert_y=invert_y if invert_y is not None else None,
            )
            return

        if msg_type == "mouse":
            action = str(data.get("action", ""))
            if action == "move":
                dx = float(data.get("dx", 0.0))
                dy = float(data.get("dy", 0.0))
                self.kbm.move_mouse(dx, dy, apply_invert=False)
            else:
                down = data.get("down")
                dy = float(data.get("dy", 0.0))
                self.kbm.mouse_action(action, down=down, dy=dy)
            return

        if msg_type == "key":
            text = data.get("text")
            if isinstance(text, str) and text:
                self.kbm.type_text(text)
                return
            code = str(data.get("code", ""))
            down = data.get("down")
            self.kbm.quick_key(code, down=down)
            return

        if msg_type == "release":
            self.release_all_inputs("manual panic release")
            await self._safe_send(ws, self.status_payload("All held keys & sticks released"))
            return

        if msg_type == "shutdown":
            self.release_all_inputs("phone exit request")
            await self._safe_send(ws, self.status_payload("Stopping PhonePad server on PC..."))
            self.request_shutdown()

    def request_shutdown(self) -> None:
        """Signal the server event loop to stop cleanly."""
        if self.stop_event is not None:
            self.stop_event.set()

    async def handle_shutdown(self, request: web.Request) -> web.Response:
        self.release_all_inputs("http shutdown request")
        if self.active_ws is not None and not self.active_ws.closed:
            with contextlib.suppress(Exception):
                await self.active_ws.close(code=1001, message=b"PhonePad server stopping")
        self.request_shutdown()
        return web.json_response({"ok": True, "message": "PhonePad stopping"})

    async def tick_loop(self) -> None:
        """60Hz loop for right-stick mouse integration, look decay, and disconnect watchdog."""
        last_ts = time.monotonic()
        interval = 1.0 / 60.0
        while True:
            await asyncio.sleep(interval)
            now = time.monotonic()
            dt = min(0.05, now - last_ts)
            last_ts = now

            if self.active_ws is not None and not self.active_ws.closed:
                # Safety guard if mobile browser suspends/drops without closing TCP socket
                if not self._watchdog_released and (now - self._last_msg_ts) > 3.5:
                    self.release_all_inputs("connection idle timeout")
                    self._watchdog_released = True
                elif self.mode == "xbox" and self.xbox.available:
                    self.xbox.tick()
                else:
                    self.kbm.tick(dt)

    def create_app(self) -> web.Application:
        @web.middleware
        async def headers_middleware(
            request: web.Request,
            handler: Any,
        ) -> web.StreamResponse:
            if request.method == "OPTIONS":
                return web.Response(
                    status=204,
                    headers={
                        "Access-Control-Allow-Origin": "*",
                        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                        "Access-Control-Allow-Headers": "Content-Type",
                    },
                )
            resp = await handler(request)
            if request.path == "/" or request.path.startswith("/static/") or request.path == "/sw.js":
                resp.headers["Cache-Control"] = "no-store, must-revalidate"
            if request.path.startswith("/api/"):
                resp.headers["Access-Control-Allow-Origin"] = "*"
                resp.headers["Access-Control-Allow-Private-Network"] = "true"
            return resp

        app = web.Application(middlewares=[headers_middleware])
        app.router.add_get("/", self.handle_index)
        app.router.add_get("/manifest.json", self.handle_manifest)
        app.router.add_get("/sw.js", self.handle_sw)
        app.router.add_get("/ca.crt", self.handle_ca_cert)
        app.router.add_get("/api/status", self.handle_status)
        app.router.add_post("/api/shutdown", self.handle_shutdown)
        app.router.add_get("/ws", self.handle_ws)
        app.router.add_static("/static", STATIC_DIR, show_index=False)

        async def on_startup(app_obj: web.Application) -> None:
            self.loop = asyncio.get_running_loop()
            self.stop_event = asyncio.Event()
            if self.mdns is not None:
                self.mdns.start()
            if self.udp_discovery is not None:
                self.udp_discovery.start()
            app_obj[TICK_TASK_KEY] = asyncio.create_task(self.tick_loop())

        async def on_cleanup(app_obj: web.Application) -> None:
            task = app_obj.get(TICK_TASK_KEY)
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            if self.mdns is not None:
                self.mdns.stop()
            if self.udp_discovery is not None:
                self.udp_discovery.stop()
            self.release_all_inputs("server shutdown")
            self.xbox.close()

        app.on_startup.append(on_startup)
        app.on_cleanup.append(on_cleanup)
        return app


def print_startup_banner(
    server: PhonePadServer,
    port: int,
    https_port: int | None = None,
    show_qr: bool = True,
) -> None:
    """Display PhonePad connection URLs, backend status, and terminal QR code."""
    addresses = discover_ipv4_addresses()
    primary = pick_primary_address(addresses)

    print("\n" + "=" * 64)
    print("  PHONEPAD - Wireless Android PC Game Controller")
    print("=" * 64)
    print(f"  Active Mode   : {server.mode.upper()}")
    print("  KB+M Backend  : READY (Uncharted PC defaults + Windows SendInput)")
    if server.xbox.available:
        print("  Xbox 360 Mode : READY (vgamepad + ViGEmBus)")
    else:
        print("  Xbox 360 Mode : UNAVAILABLE (KB+M works out of the box)")
        if server.xbox.reason:
            print(f"                  {server.xbox.reason}")

    print("-" * 64)
    if addresses:
        print("  Open on your Android phone browser:")
        for entry in addresses:
            tag = category_label(entry.category)
            star = "*" if primary and entry.ip == primary.ip else " "
            print(f"   {star} {entry.url(port):<26} [{tag}] {entry.adapter}")
            if https_port:
                https_url = f"https://{entry.ip}:{https_port}"
                print(f"     {https_url:<26} [HTTPS Gyro + WakeLock]")
    else:
        print("  No active non-loopback IPv4 addresses detected.")
        print(f"  Local test URL: http://127.0.0.1:{port}")

    if show_qr and primary is not None:
        qr_url = (
            f"https://{primary.ip}:{https_port}"
            if https_port
            else primary.url(port)
        )
        print("-" * 64)
        note = "HTTPS for Gyro Aim - tap Advanced -> Proceed once" if https_port else category_label(primary.category)
        print(f"  Scan QR -> {qr_url} ({note}):")
        print(render_qr_terminal(qr_url))

    print("-" * 64)
    fw_ports = f"{port} and {https_port}" if https_port else str(port)
    print(f"  Tip: If phone cannot reach PC, allow TCP port {fw_ports} in Windows Firewall.")
    print("  Press Ctrl+C to stop PhonePad cleanly.")
    print("=" * 64 + "\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PhonePad PC Game Controller Server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="HTTP + WS port (default: 8765)")
    parser.add_argument("--https-port", type=int, default=8766, help="HTTPS + WSS port for Gyro Aim (default: 8766)")
    parser.add_argument("--no-https", action="store_true", help="Disable HTTPS listener")
    parser.add_argument(
        "--mode",
        choices=("auto", "kbm", "xbox"),
        default="auto",
        help="Initial input backend (default: auto)",
    )
    parser.add_argument("--no-qr", action="store_true", help="Disable terminal QR code")
    parser.add_argument("--dry-run", action="store_true", help="Do not emit OS SendInput events")
    parser.add_argument("--log-file", default="", help="Write stdout/stderr to a log file")
    parser.add_argument("--banner-only", action="store_true", help="Print connection banner + QR and exit")
    return parser.parse_args(argv)


async def _serve_forever(
    server: PhonePadServer,
    host: str,
    port: int,
    https_port: int | None,
    ssl_ctx: object | None,
) -> None:
    import os

    app = server.create_app()
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    try:
        http_site = web.TCPSite(runner, host, port)
        await http_site.start()
        if https_port and ssl_ctx is not None:
            https_site = web.TCPSite(runner, host, https_port, ssl_context=ssl_ctx)
            await https_site.start()
        if server.stop_event is not None:
            await server.stop_event.wait()
    finally:
        with contextlib.suppress(OSError):
            PID_FILE.unlink(missing_ok=True)
        await runner.cleanup()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    log_handle = None
    if args.log_file:
        log_handle = open(args.log_file, "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = log_handle
        sys.stderr = log_handle
    elif sys.stdout is None:
        log_handle = open(BASE_DIR / "phonepad.log", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = log_handle
        sys.stderr = log_handle
    elif hasattr(sys.stdout, "reconfigure"):
        with contextlib.suppress(Exception):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    addresses = discover_ipv4_addresses()
    ssl_ctx = None
    active_https_port: int | None = None
    if not args.no_https and args.https_port > 0:
        ssl_ctx = ensure_self_signed_ssl(CERTS_DIR, [a.ip for a in addresses])
        if ssl_ctx is not None:
            active_https_port = args.https_port

    server = PhonePadServer(
        port=args.port,
        https_port=active_https_port,
        requested_mode=args.mode,
        dry_run=args.dry_run,
    )
    print_startup_banner(
        server,
        port=args.port,
        https_port=active_https_port,
        show_qr=not args.no_qr,
    )
    if sys.stdout is not None:
        sys.stdout.flush()

    if args.banner_only:
        if log_handle is not None:
            log_handle.close()
        return 0

    try:
        asyncio.run(_serve_forever(server, args.host, args.port, active_https_port, ssl_ctx))
    except KeyboardInterrupt:
        pass
    finally:
        if log_handle is not None:
            log_handle.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
