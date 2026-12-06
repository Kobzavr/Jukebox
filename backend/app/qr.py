import io
import socket

import segno


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip:
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def make_qr_svg(data: str) -> str:
    qr = segno.make(data, error="m")
    buf = io.BytesIO()
    qr.save(
        buf,
        kind="svg",
        xmldecl=False,
        svgns=True,
        omitsize=True,
        border=1,
        dark="#18181b",
        light="#ffffff",
    )
    return buf.getvalue().decode("utf-8")


def _escape_wifi_field(val: str) -> str:
    return val.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace(":", "\\:")


def build_wifi_qr_payload(ssid: str, password: str, security: str = "WPA") -> str:
    sec = security.upper() if security.upper() in ("WPA", "WEP", "NOPASS") else "WPA"
    if not password or sec == "NOPASS":
        return f"WIFI:T:nopass;S:{_escape_wifi_field(ssid)};;"
    return f"WIFI:T:{sec};S:{_escape_wifi_field(ssid)};P:{_escape_wifi_field(password)};;"
