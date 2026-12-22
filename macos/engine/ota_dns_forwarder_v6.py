"""Temporary link-local IPv6 DNS listener for one Internet Sharing client."""

from __future__ import annotations

import argparse
import ipaddress
import socket
from threading import Thread, Timer

from ota_dns_forwarder import _TCPHandler, _TCPServer, _UDPHandler, _UDPServer


class _UDPServerV6(_UDPServer):
    address_family = socket.AF_INET6


class _TCPServerV6(_TCPServer):
    address_family = socket.AF_INET6


class ForwarderServerV6:
    def __init__(self, answer_ip: str, upstream_ip: str, listen_ip: str,
                 allowed_client: str, *, listen_port: int = 5356):
        answer = ipaddress.IPv4Address(answer_ip)
        upstream = ipaddress.IPv4Address(upstream_ip)
        listener = ipaddress.IPv6Address(listen_ip)
        client = ipaddress.IPv6Address(allowed_client)
        if not listener.is_link_local or listener.scope_id != "bridge100":
            raise ValueError("Listener must be bridge100's scoped link-local IPv6 address")
        if not client.is_link_local or client.scope_id:
            raise ValueError("Client must be a bare link-local IPv6 address")
        if not answer.is_private or answer == upstream or not 1024 <= listen_port <= 65535:
            raise ValueError("Invalid local answer, upstream or proxy port")
        scoped_address = (str(listener).split("%", 1)[0], listen_port, 0,
                          socket.if_nametoindex("bridge100"))
        self.udp = _UDPServerV6(scoped_address, _UDPHandler)
        try:
            self.tcp = _TCPServerV6(self.udp.server_address, _TCPHandler)
        except BaseException:
            self.udp.server_close()
            raise
        for server in (self.udp, self.tcp):
            server.answer_ip = str(answer)
            server.upstream = (str(upstream), 53)
            server.allowed_client = str(client)
        self.threads: list[Thread] = []

    def __enter__(self) -> "ForwarderServerV6":
        for server in (self.udp, self.tcp):
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.threads.append(thread)
        return self

    def __exit__(self, *_: object) -> None:
        for server in (self.udp, self.tcp):
            server.shutdown()
            server.server_close()
        for thread in self.threads:
            thread.join()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answer", required=True, help="bridge100 IPv4 returned for Quasar A")
    parser.add_argument("--upstream", required=True, help="ordinary IPv4 DNS server")
    parser.add_argument("--listen", required=True, help="bridge100 link-local IPv6 with %bridge100")
    parser.add_argument("--client", required=True, help="second Mac's bare link-local IPv6")
    parser.add_argument("--port", type=int, default=5356)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 600:
        parser.error("--seconds must be 1–600")
    with ForwarderServerV6(args.answer, args.upstream, args.listen, args.client,
                           listen_port=args.port) as proxy:
        def stop() -> None:
            proxy.udp.shutdown()
            proxy.tcp.shutdown()

        timer = Timer(args.seconds, stop)
        timer.daemon = True
        timer.start()
        print(f"IPv6 DNS proxy on {args.listen}:{args.port} for {args.seconds} s", flush=True)
        try:
            timer.join()
        except KeyboardInterrupt:
            pass
        finally:
            timer.cancel()


if __name__ == "__main__":
    main()
