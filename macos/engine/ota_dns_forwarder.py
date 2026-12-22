"""Short-lived DNS forwarder prototype for the macOS OTA network path.

Quasar A/AAAA answers use the local fixture. Every other valid query goes to
an explicitly selected upstream DNS server. LAN binding requires an explicit
client IP. This module does not configure DHCP, PF, system DNS or the station.
"""

from __future__ import annotations

import argparse
import ipaddress
import socket
import socketserver
import struct
from threading import Thread
from threading import Timer

from ota_dns_loopback import FIXTURE_HOST, HEADER, InvalidQuery, _question, answer


class UpstreamFailure(OSError):
    pass


def _read_exact(sock: socket.socket, length: int) -> bytes:
    result = bytearray()
    while len(result) < length:
        chunk = sock.recv(length - len(result))
        if not chunk:
            raise UpstreamFailure("short upstream DNS reply")
        result.extend(chunk)
    return bytes(result)


def _valid_reply(query: bytes, reply: bytes) -> bool:
    if len(reply) < HEADER.size or reply[:2] != query[:2]:
        return False
    try:
        return _question(query)[:3] == _question(reply, response=True)[:3]
    except InvalidQuery:
        return False


def _exchange(query: bytes, upstream: tuple[str, int], timeout: float, tcp: bool = False) -> bytes:
    if tcp:
        with socket.create_connection(upstream, timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(struct.pack("!H", len(query)) + query)
            size = struct.unpack("!H", _read_exact(sock, 2))[0]
            if size < HEADER.size:
                raise UpstreamFailure("short upstream DNS reply")
            reply = _read_exact(sock, size)
    else:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.connect(upstream)
            sock.send(query)
            reply = sock.recv(65535)
    if not _valid_reply(query, reply):
        raise UpstreamFailure("upstream DNS reply does not match query")
    if not tcp and struct.unpack_from("!H", reply, 2)[0] & 0x0200:
        return _exchange(query, upstream, timeout, tcp=True)
    return reply


def resolve(query: bytes, answer_ip: str, upstream: tuple[str, int], *, tcp: bool = False) -> bytes:
    """Resolve one query, preserving the original ID and question."""
    ipaddress.IPv4Address(answer_ip)
    try:
        name, _, _, end = _question(query)
    except InvalidQuery:
        return answer(query, answer_ip)  # FORMERR
    if name == FIXTURE_HOST:
        return answer(query, answer_ip)
    try:
        return _exchange(query, upstream, 2.0, tcp=tcp)
    except (OSError, ValueError):
        transaction, flags, *_ = HEADER.unpack_from(query)
        error_flags = 0x8082 | (flags & 0x0100)
        return HEADER.pack(transaction, error_flags, 1, 0, 0, 0) + query[12:end]


def _client_allowed(server: socketserver.BaseServer, source: str) -> bool:
    allowed = server.allowed_client
    return allowed is None or ipaddress.ip_address(source.split("%", 1)[0]) == ipaddress.ip_address(allowed)


class _UDPHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        if not _client_allowed(self.server, self.client_address[0]):
            return
        packet, socket = self.request
        response = resolve(packet, self.server.answer_ip, self.server.upstream)
        socket.sendto(response, self.client_address)


class _TCPHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        if not _client_allowed(self.server, self.client_address[0]):
            return
        self.request.settimeout(4.0)
        try:
            while True:
                prefix = self.request.recv(2)
                if not prefix:
                    return
                if len(prefix) < 2:
                    prefix += _read_exact(self.request, 2 - len(prefix))
                size = struct.unpack("!H", prefix)[0]
                if size < HEADER.size:
                    return
                query = _read_exact(self.request, size)
                response = resolve(query, self.server.answer_ip, self.server.upstream, tcp=True)
                self.request.sendall(struct.pack("!H", len(response)) + response)
        except (OSError, ValueError):
            return


class _UDPServer(socketserver.ThreadingUDPServer):
    daemon_threads = True


class _TCPServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class ForwarderServer:
    """UDP and TCP DNS on the same explicitly selected IPv4 address and port."""

    def __init__(self, answer_ip: str, upstream_ip: str, upstream_port: int = 53,
                 listen_ip: str = "127.0.0.1", listen_port: int = 0,
                 allowed_client: str | None = None):
        local = ipaddress.IPv4Address(answer_ip)
        remote = ipaddress.IPv4Address(upstream_ip)
        listener = ipaddress.IPv4Address(listen_ip)
        if listener.is_unspecified or listener.is_multicast or listener.is_reserved:
            raise ValueError("A specific local IPv4 listener is required")
        if not listener.is_loopback and (local != listener or allowed_client is None):
            raise ValueError("LAN mode requires its own address and an explicit client IP")
        client = str(ipaddress.IPv4Address(allowed_client)) if allowed_client else None
        if remote == local or not 1 <= upstream_port <= 65535:
            raise ValueError("Upstream DNS must differ from the local answer")
        if listen_port != 0 and not 1024 <= listen_port <= 65535:
            raise ValueError("A privileged local DNS port is not allowed")
        self.udp = _UDPServer((str(listener), listen_port), _UDPHandler)
        try:
            self.tcp = _TCPServer(self.udp.server_address, _TCPHandler)
        except BaseException:
            self.udp.server_close()
            raise
        for server in (self.udp, self.tcp):
            server.answer_ip = str(local)
            server.upstream = (str(remote), upstream_port)
            server.allowed_client = client
        self.threads: list[Thread] = []

    @property
    def port(self) -> int:
        return self.udp.server_address[1]

    def __enter__(self) -> "ForwarderServer":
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
    parser = argparse.ArgumentParser(description="Temporary Quasar DNS forwarder")
    parser.add_argument("--upstream", required=True, help="IPv4-адрес обычного DNS-сервера")
    parser.add_argument("--listen", default="127.0.0.1", help="IPv4-адрес локального интерфейса")
    parser.add_argument("--client", help="Единственный IPv4-адрес тестового клиента (обязателен для LAN)")
    parser.add_argument("--port", type=int, default=5355)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 600:
        parser.error("--seconds должен быть от 1 до 600")
    with ForwarderServer(args.listen, args.upstream, listen_ip=args.listen,
                         listen_port=args.port, allowed_client=args.client) as proxy:
        def stop() -> None:
            proxy.udp.shutdown()
            proxy.tcp.shutdown()

        timer = Timer(args.seconds, stop)
        timer.daemon = True
        timer.start()
        print(f"DNS-прокси на {args.listen}:{proxy.port}, {args.seconds} с", flush=True)
        try:
            timer.join()
        except KeyboardInterrupt:
            pass
        finally:
            timer.cancel()


if __name__ == "__main__":
    main()
