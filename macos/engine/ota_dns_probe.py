"""Short-lived LAN DNS probe for an ordinary test client.

This program does not change DHCP, system DNS, firewall or Internet Sharing.
It answers only the fixture name on an explicitly selected local IPv4 address
and an unprivileged UDP port. It is not part of the installer application.
"""

from __future__ import annotations

import argparse
import ipaddress
import socketserver
from threading import Timer

from ota_dns_loopback import _Handler


class LanDnsProbe(socketserver.ThreadingUDPServer):
    daemon_threads = True

    def __init__(self, bind_ip: str, port: int = 5354):
        ip = ipaddress.IPv4Address(bind_ip)
        if ip.is_unspecified or ip.is_multicast or ip.is_reserved or ip.is_loopback:
            raise ValueError("Укажите конкретный локальный IPv4-адрес сетевого интерфейса")
        if not 1024 <= port <= 65535:
            raise ValueError("Для пробы нужен непривилегированный UDP-порт")
        self.answer_ip = str(ip)
        super().__init__((str(ip), port), _Handler)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Temporary Quasar DNS probe; no system network changes")
    parser.add_argument("--bind", required=True, help="IPv4-адрес интерфейса Mac, доступного тестовому клиенту")
    parser.add_argument("--port", type=int, default=5354)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 600:
        parser.error("--seconds должен быть от 1 до 600")
    with LanDnsProbe(args.bind, args.port) as server:
        timer = Timer(args.seconds, server.shutdown)
        timer.daemon = True
        timer.start()
        print(f"DNS-проба на {args.bind}:{server.server_address[1]} UDP, {args.seconds} с", flush=True)
        try:
            server.serve_forever(poll_interval=0.1)
        except KeyboardInterrupt:
            pass
        finally:
            timer.cancel()


if __name__ == "__main__":
    main()
