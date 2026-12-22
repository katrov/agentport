#!/usr/bin/env python3
"""IPv4, на котором DSH должен принимать соединения.

Caddy ходит на agent-net через net_edge: у этой сети маршрут по умолчанию.
Первый адрес из hostname -I может принадлежать internal-сети net_secrets,
особенно после VPN, когда net_edge переезжает в 198.18.0.0/15.
"""
from __future__ import annotations

import fcntl
import socket
import struct
import subprocess
import sys

SIOCGIFADDR = 0x8915


def iface_ipv4(name: str) -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        packed = fcntl.ioctl(
            sock.fileno(),
            SIOCGIFADDR,
            struct.pack("256s", name.encode("ascii")[:15]),
        )
    finally:
        sock.close()
    return socket.inet_ntoa(packed[20:24])


def default_route_iface() -> str:
    try:
        with open("/proc/net/route", encoding="ascii") as fh:
            next(fh, None)
            for line in fh:
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "00000000":
                    return parts[0]
    except OSError:
        return ""
    return ""


def hostname_ipv4() -> str:
    try:
        out = subprocess.check_output(["hostname", "-I"], text=True)
    except (OSError, subprocess.CalledProcessError):
        return ""
    for item in out.split():
        if item.count(".") == 3:
            return item
    return ""


def bind_ip() -> str:
    iface = default_route_iface()
    if iface:
        try:
            return iface_ipv4(iface)
        except OSError:
            pass
    return hostname_ipv4()


def main() -> int:
    ip = bind_ip()
    if not ip:
        print("dsh bind-ip: не удалось определить IPv4", file=sys.stderr)
        return 1
    print(ip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
