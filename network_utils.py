"""Network interface discovery and terminal QR rendering for PhonePad."""

from __future__ import annotations

import datetime
import ipaddress
from pathlib import Path
import re
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

import qrcode


@dataclass(frozen=True)
class NetworkAddress:
    """Represents a discovered local IPv4 address and its adapter classification."""

    ip: str
    adapter: str
    category: str
    priority: int
    source: str

    def url(self, port: int) -> str:
        """Return the HTTP URL for this address and port."""
        return f"http://{self.ip}:{port}"


_CATEGORY_LABELS = {
    "bluetooth": "Bluetooth PAN",
    "hotspot": "Mobile Hotspot",
    "usb": "USB Tethering",
    "wifi": "Wi-Fi",
    "lan": "Ethernet / LAN",
    "virtual": "Virtual / VPN",
    "apipa": "Link-Local (No DHCP)",
    "other": "Network Adapter",
}


def _classify_adapter(adapter: str, ip: str) -> tuple[str, int]:
    """Classify a Windows network adapter name + IP into category and sort priority."""
    name = adapter.lower()

    if ip.startswith("169.254."):
        return "apipa", 90

    virtual_keywords = (
        "vethernet",
        "wsl",
        "hyper-v",
        "virtualbox",
        "vmware",
        "tailscale",
        "wireguard",
        "wg",
        "warp",
        "cloudflare",
        "vpn",
        "tap-",
        "tun",
        "zerotier",
        "hamachi",
        "loopback",
        "docker",
    )
    if any(kw in name for kw in virtual_keywords) or ip.startswith("192.168.56."):
        return "virtual", 70

    if "bluetooth" in name or ip.startswith("192.168.44."):
        return "bluetooth", 10

    if any(kw in name for kw in ("rndis", "usb", "android", "tether")):
        return "usb", 15

    # Windows Mobile Hotspot typically creates "Local Area Connection* X" with 192.168.137.1
    if ip.startswith("192.168.137.") or "local area connection*" in name:
        return "hotspot", 20

    if any(kw in name for kw in ("wi-fi", "wifi", "wlan", "wireless")):
        return "wifi", 25

    if "ethernet" in name:
        return "lan", 35

    return "other", 50


def _is_usable_ipv4(ip: str) -> bool:
    """Return True if the string is a non-loopback valid IPv4 address."""
    try:
        addr = ipaddress.IPv4Address(ip)
    except ipaddress.AddressValueError:
        return False
    return not addr.is_loopback and not addr.is_unspecified and not addr.is_multicast


def _parse_ipconfig() -> list[NetworkAddress]:
    """Parse Windows `ipconfig` output to extract adapter names and IPv4 addresses."""
    results: list[NetworkAddress] = []
    run_kwargs: dict[str, object] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 5,
    }
    if sys.platform == "win32":
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
        run_kwargs["startupinfo"] = startupinfo
    try:
        proc = subprocess.run(["ipconfig"], **run_kwargs)
    except (OSError, subprocess.SubprocessError):
        return results

    current_adapter = "Unknown Adapter"
    adapter_header_re = re.compile(r"^([^\s].*?):\s*$")
    ipv4_re = re.compile(
        r"(?:IPv4 Address|Autoconfiguration IPv4 Address|IP Address)[^:]*:\s*([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)",
        re.IGNORECASE,
    )

    for raw_line in proc.stdout.splitlines():
        line = raw_line.rstrip()
        if not line:
            continue
        header_match = adapter_header_re.match(line)
        if header_match and not line.startswith(" "):
            current_adapter = header_match.group(1).strip()
            continue

        ip_match = ipv4_re.search(line)
        if ip_match:
            ip = ip_match.group(1).strip()
            if _is_usable_ipv4(ip):
                category, priority = _classify_adapter(current_adapter, ip)
                results.append(
                    NetworkAddress(
                        ip=ip,
                        adapter=current_adapter,
                        category=category,
                        priority=priority,
                        source="ipconfig",
                    )
                )
    return results


def _discover_socket_ips() -> list[NetworkAddress]:
    """Fallback IPv4 discovery via socket.getaddrinfo."""
    results: list[NetworkAddress] = []
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return results

    for info in infos:
        ip = info[4][0]
        if _is_usable_ipv4(ip):
            category, priority = _classify_adapter("Socket Host Address", ip)
            results.append(
                NetworkAddress(
                    ip=ip,
                    adapter="Host Interface",
                    category=category,
                    priority=priority + 5,
                    source="socket",
                )
            )
    return results


def discover_ipv4_addresses() -> list[NetworkAddress]:
    """Return deduplicated local IPv4 addresses ordered by phone-connection suitability."""
    by_ip: dict[str, NetworkAddress] = {}
    for entry in _parse_ipconfig():
        existing = by_ip.get(entry.ip)
        if existing is None or entry.priority < existing.priority:
            by_ip[entry.ip] = entry

    for entry in _discover_socket_ips():
        if entry.ip not in by_ip:
            by_ip[entry.ip] = entry

    return sorted(by_ip.values(), key=lambda item: (item.priority, item.ip))


def pick_primary_address(addresses: list[NetworkAddress]) -> NetworkAddress | None:
    """Pick the best IPv4 address for connecting a phone directly."""
    for entry in addresses:
        if entry.category not in ("apipa", "virtual"):
            return entry
    for entry in addresses:
        if entry.category != "apipa":
            return entry
    return addresses[0] if addresses else None


def render_qr_terminal(url: str) -> str:
    """Render a compact QR code for terminal display using Unicode half-blocks."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=1,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    matrix = qr.get_matrix()

    encoding = (getattr(sys.stdout, "encoding", None) or "").lower()
    use_unicode = "utf" in encoding

    lines: list[str] = []
    if use_unicode:
        # Invert modules visually on dark terminals? Standard quiet-zone white border
        # with dark modules works reliably on dark terminals using inverted blocks:
        # True (dark module) = space, False (light quiet module) = block,
        # OR standard dark-on-light using white background blocks.
        # On dark Windows terminals, printing light modules as █ and dark modules as ' '
        # makes an inverted QR? Wait: phone cameras scan white-background dark-module QRs
        # best when light modules are solid white (█) and dark modules are dark (' ').
        height = len(matrix)
        for r in range(0, height, 2):
            top_row = matrix[r]
            bot_row = matrix[r + 1] if r + 1 < height else [False] * len(top_row)
            chars: list[str] = []
            for top_dark, bot_dark in zip(top_row, bot_row):
                top_light = not top_dark
                bot_light = not bot_dark
                if top_light and bot_light:
                    chars.append("█")
                elif top_light and not bot_light:
                    chars.append("▀")
                elif not top_light and bot_light:
                    chars.append("▄")
                else:
                    chars.append(" ")
            lines.append("  " + "".join(chars))
    else:
        for row in matrix:
            chars = ["  " if dark else "##" for dark in row]
            lines.append("  " + "".join(chars))

    return "\n".join(lines)


def category_label(category: str) -> str:
    """Human-readable label for an adapter category."""
    return _CATEGORY_LABELS.get(category, "Network Adapter")


def ensure_self_signed_ssl(cert_dir: Path, ips: list[str]) -> ssl.SSLContext | None:
    """Create/load a PhonePad Root CA and CA-signed server cert for trusted HTTPS PWA + Gyro."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except Exception:
        return None

    cert_dir.mkdir(parents=True, exist_ok=True)
    ca_cert_path = cert_dir / "phonepad-ca.crt"
    ca_key_path = cert_dir / "phonepad-ca-key.pem"
    cert_path = cert_dir / "phonepad-cert.pem"
    key_path = cert_dir / "phonepad-key.pem"
    meta_path = cert_dir / "phonepad-ips.txt"

    now = datetime.datetime.now(datetime.timezone.utc)

    # 1. Persistent local Root CA (only generated once so Android keeps trusting it)
    if not (ca_cert_path.exists() and ca_key_path.exists()):
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PhonePad Local Root CA")])
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(ca_name)
            .issuer_name(ca_name)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
                critical=False,
            )
            .sign(ca_key, hashes.SHA256())
        )
        ca_key_path.write_bytes(
            ca_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        ca_cert_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    else:
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())

    target_ips = sorted(
        {ip for ip in ips if _is_usable_ipv4(ip)} | {"127.0.0.1", "192.168.137.1"}
    )
    target_sig = "ca-v2\n" + "\n".join(target_ips)

    need_regen = not (cert_path.exists() and key_path.exists() and meta_path.exists())
    if not need_regen:
        try:
            if meta_path.read_text(encoding="utf-8").strip() != target_sig.strip():
                need_regen = True
        except OSError:
            need_regen = True

    if need_regen:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PhonePad Local Controller")])
        san_entries: list[x509.GeneralName] = [
            x509.DNSName("localhost"),
            x509.DNSName("phonepad.local"),
            x509.DNSName(f"{socket.gethostname()}.local"),
        ]
        for ip in target_ips:
            san_entries.append(x509.IPAddress(ipaddress.IPv4Address(ip)))

        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(ca_cert.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=825))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=False,
            )
            .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
            .sign(ca_key, hashes.SHA256())
        )

        key_path.write_bytes(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        # Include leaf + CA cert in chain
        cert_path.write_bytes(
            cert.public_bytes(serialization.Encoding.PEM)
            + ca_cert.public_bytes(serialization.Encoding.PEM)
        )
        meta_path.write_text(target_sig, encoding="utf-8")

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    return ctx


class MDNSResponder:
    """Lightweight mDNS responder so `phonepad.local` resolves on LAN / USB / Bluetooth."""

    MDNS_ADDR = "224.0.0.251"
    MDNS_PORT = 5353
    HOST_NAME = "phonepad.local"

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None
        self._cached_ips: list[str] = []
        self._cache_ts = 0.0

    def _local_ips(self) -> list[str]:
        now = time.monotonic()
        if now - self._cache_ts > 2.0:
            addrs = discover_ipv4_addresses()
            self._cached_ips = [
                a.ip for a in addrs if a.category not in ("apipa", "virtual")
            ] or [a.ip for a in addrs if a.category != "apipa"]
            self._cache_ts = now
        return self._cached_ips

    @staticmethod
    def _encode_name(name: str) -> bytes:
        out = bytearray()
        for part in name.strip(".").split("."):
            b = part.encode("utf-8")
            out.append(len(b))
            out.extend(b)
        out.append(0)
        return bytes(out)

    @staticmethod
    def _parse_qname(packet: bytes, offset: int) -> tuple[str, int]:
        labels: list[str] = []
        jumped = False
        orig_offset = offset
        while offset < len(packet):
            length = packet[offset]
            if length == 0:
                offset += 1
                break
            if (length & 0xC0) == 0xC0:
                if offset + 1 >= len(packet):
                    break
                ptr = ((length & 0x3F) << 8) | packet[offset + 1]
                if not jumped:
                    orig_offset = offset + 2
                    jumped = True
                offset = ptr
                continue
            offset += 1
            labels.append(packet[offset : offset + length].decode("utf-8", errors="ignore"))
            offset += length
        return ".".join(labels).lower(), (orig_offset if jumped else offset)

    @staticmethod
    def _pick_ip_for_peer(peer_ip: str, candidates: list[str]) -> str | None:
        if not candidates:
            return None
        try:
            peer_parts = peer_ip.split(".")[:3]
            for ip in candidates:
                if ip.split(".")[:3] == peer_parts:
                    return ip
        except Exception:
            pass
        return candidates[0]

    def _build_a_response(self, txid: int, ip_str: str) -> bytes:
        name_wire = self._encode_name(self.HOST_NAME)
        header = struct.pack(">HHHHHH", txid, 0x8400, 0, 1, 0, 0)
        rdata = socket.inet_aton(ip_str)
        answer = name_wire + struct.pack(">HHIH", 1, 0x8001, 60, len(rdata)) + rdata
        return header + answer

    def start(self) -> None:
        if self._thread is not None:
            return
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", self.MDNS_PORT))
            mreq = struct.pack("=4sl", socket.inet_aton(self.MDNS_ADDR), socket.INADDR_ANY)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            sock.settimeout(0.5)
            self._sock = sock
        except OSError:
            return

        self._thread = threading.Thread(target=self._run, name="phonepad-mdns", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < 12:
                continue
            txid, flags, qdcount, _, _, _ = struct.unpack(">HHHHHH", data[:12])
            if (flags & 0x8000) != 0 or qdcount == 0:
                continue
            offset = 12
            for _ in range(qdcount):
                qname, offset = self._parse_qname(data, offset)
                if offset + 4 > len(data):
                    break
                qtype, _ = struct.unpack(">HH", data[offset : offset + 4])
                offset += 4
                if qname == self.HOST_NAME and qtype in (1, 255):
                    ip = self._pick_ip_for_peer(addr[0], self._local_ips())
                    if ip:
                        pkt = self._build_a_response(txid, ip)
                        try:
                            sock.sendto(pkt, (self.MDNS_ADDR, self.MDNS_PORT))
                        except OSError:
                            pass
                        break

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None


class UDPDiscoveryResponder:
    """Lightweight UDP beacon responder so PhonePad Android APK finds the PC on any subnet."""

    DISCOVERY_PORT = 8767
    PROBE_MAGIC = b"PHONEPAD_DISCOVER"

    def __init__(self, http_port: int = 8765, https_port: int | None = 8766) -> None:
        self.http_port = http_port
        self.https_port = https_port
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("", self.DISCOVERY_PORT))
            sock.settimeout(0.5)
            self._sock = sock
        except OSError:
            return
        self._thread = threading.Thread(target=self._run, name="phonepad-udp", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        import json

        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data.startswith(self.PROBE_MAGIC):
                continue
            addrs = discover_ipv4_addresses()
            ips = [a.ip for a in addrs if a.category not in ("apipa", "virtual")]
            if not ips:
                ips = [a.ip for a in addrs if a.category != "apipa"]
            peer_ip = addr[0]
            # Order matching-subnet IP first
            ips.sort(key=lambda ip: (0 if ip.split(".")[:3] == peer_ip.split(".")[:3] else 1))
            payload = json.dumps(
                {
                    "app": "phonepad",
                    "port": self.http_port,
                    "httpsPort": self.https_port,
                    "hostname": socket.gethostname(),
                    "ips": ips,
                }
            ).encode("utf-8")
            try:
                sock.sendto(payload, addr)
            except OSError:
                pass

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
