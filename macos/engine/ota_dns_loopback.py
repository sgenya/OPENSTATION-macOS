"""Loopback-only DNS fixture for the Quasar OTA protocol.

This is an isolated protocol test, not a DNS service for the station. It never
changes system DNS and refuses names outside the narrow fixture allowlist.
"""

from __future__ import annotations

import ipaddress
import socketserver
import struct


FIXTURE_HOST = "quasar.yandex.net"
HEADER = struct.Struct("!HHHHHH")
QUESTION_TRAILER = struct.Struct("!HH")


class InvalidQuery(ValueError):
    pass


def _question(packet: bytes, *, response: bool = False) -> tuple[str, int, int, int]:
    if len(packet) < HEADER.size:
        raise InvalidQuery("short header")
    _, flags, count, answers, authorities, additionals = HEADER.unpack_from(packet)
    if bool(flags & 0x8000) != response or flags & 0x7800 or count != 1:
        raise InvalidQuery("unsupported DNS query")
    if not response and (answers or authorities or additionals > 1):
        raise InvalidQuery("unsupported DNS query")
    offset = HEADER.size
    labels: list[str] = []
    while True:
        if offset >= len(packet):
            raise InvalidQuery("truncated name")
        length = packet[offset]
        offset += 1
        if length == 0:
            break
        if length > 63 or offset + length > len(packet):
            raise InvalidQuery("invalid label")
        try:
            labels.append(packet[offset:offset + length].decode("ascii"))
        except UnicodeDecodeError as error:
            raise InvalidQuery("non-ASCII label") from error
        offset += length
    if offset + QUESTION_TRAILER.size > len(packet):
        raise InvalidQuery("truncated question")
    qtype, qclass = QUESTION_TRAILER.unpack_from(packet, offset)
    offset += QUESTION_TRAILER.size
    question_end = offset
    if response:
        return ".".join(labels).lower(), qtype, qclass, question_end
    if additionals:
        # A regular EDNS OPT record may follow the question; it is not echoed.
        if offset + 11 > len(packet) or packet[offset] != 0:
            raise InvalidQuery("invalid EDNS record")
        opt_type, _, _, data_length = struct.unpack_from("!HHIH", packet, offset + 1)
        offset += 11 + data_length
        if opt_type != 41:
            raise InvalidQuery("unsupported additional record")
    if offset != len(packet) or not labels or len(".".join(labels)) > 253:
        raise InvalidQuery("unsupported question shape")
    return ".".join(labels).lower(), qtype, qclass, question_end


def answer(query: bytes, address: str = "127.0.0.1") -> bytes:
    """Answer only the fixture hostname; all other names receive REFUSED."""
    ip = ipaddress.IPv4Address(address).packed
    transaction = query[:2].ljust(2, b"\x00")
    query_flags = struct.unpack_from("!H", query, 2)[0] if len(query) >= 4 else 0
    rd = query_flags & 0x0100
    try:
        name, qtype, qclass, end = _question(query)
    except InvalidQuery:
        return HEADER.pack(int.from_bytes(transaction, "big"), 0x8000 | rd | 1, 0, 0, 0, 0)
    if name != FIXTURE_HOST or qclass != 1:
        return HEADER.pack(int.from_bytes(transaction, "big"), 0x8000 | rd | 5, 1, 0, 0, 0) + query[12:end]
    include_a = qtype == 1
    header = HEADER.pack(int.from_bytes(transaction, "big"), 0x8480 | rd, 1, int(include_a), 0, 0)
    result = header + query[12:end]
    if include_a:
        result += struct.pack("!HHHIH4s", 0xC00C, 1, 1, 60, 4, ip)
    return result


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        packet, socket = self.request
        socket.sendto(answer(packet, self.server.answer_ip), self.client_address)


class LoopbackDnsServer(socketserver.ThreadingUDPServer):
    daemon_threads = True

    def __init__(self, answer_ip: str = "127.0.0.1"):
        ipaddress.IPv4Address(answer_ip)
        self.answer_ip = answer_ip
        super().__init__(("127.0.0.1", 0), _Handler)
