import socket
import struct
from threading import Thread
import unittest
from unittest.mock import patch

from ota_dns_forwarder import ForwarderServer, UpstreamFailure, _valid_reply, resolve
from ota_dns_loopback import HEADER
from test_ota_dns_loopback import query


def read_exact(sock: socket.socket, length: int) -> bytes:
    result = bytearray()
    while len(result) < length:
        result.extend(sock.recv(length - len(result)))
    return bytes(result)


class ForwarderTests(unittest.TestCase):
    def test_quasar_is_local_and_upstream_is_not_contacted(self):
        with patch("ota_dns_forwarder._exchange", side_effect=AssertionError("upstream contacted")):
            a = resolve(query("quasar.yandex.net"), "192.0.2.7", ("127.0.0.1", 5354))
            aaaa = resolve(query("quasar.yandex.net", 28), "192.0.2.7", ("127.0.0.1", 5354))
        self.assertEqual(a[-4:], b"\xc0\x00\x02\x07")
        self.assertEqual(HEADER.unpack_from(aaaa)[3], 0)

    def test_other_name_is_forwarded_to_explicit_upstream(self):
        upstream = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        upstream.bind(("127.0.0.1", 0))
        upstream.settimeout(2)
        def responder():
            request, peer = upstream.recvfrom(512)
            response = HEADER.pack(0x1234, 0x8180, 1, 1, 0, 0) + request[12:]
            response += struct.pack("!HHHIH4s", 0xC00C, 1, 1, 60, 4, b"\xc6\x33\x64\x09")
            upstream.sendto(response, peer)
        thread = Thread(target=responder)
        thread.start()
        try:
            response = resolve(query("example.com"), "192.0.2.7", upstream.getsockname())
            self.assertEqual(response[-4:], b"\xc6\x33\x64\x09")
            self.assertEqual(HEADER.unpack_from(response)[3], 1)
        finally:
            thread.join()
            upstream.close()

    def test_wrong_upstream_reply_becomes_servfail(self):
        request = query("example.com")
        wrong = HEADER.pack(0x5678, 0x8180, 1, 0, 0, 0) + request[12:]
        self.assertFalse(_valid_reply(request, wrong))
        with patch("ota_dns_forwarder._exchange", side_effect=UpstreamFailure("mismatch")):
            response = resolve(request, "192.0.2.7", ("127.0.0.1", 5354))
        self.assertEqual(HEADER.unpack_from(response)[1] & 15, 2)

    def test_udp_and_tcp_listeners_stay_on_loopback(self):
        request = query("quasar.yandex.net")
        with ForwarderServer("192.0.2.7", "127.0.0.1", 5354) as proxy:
            self.assertEqual(proxy.udp.server_address[0], "127.0.0.1")
            self.assertEqual(proxy.tcp.server_address[0], "127.0.0.1")
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.settimeout(2)
                udp.sendto(request, ("127.0.0.1", proxy.port))
                self.assertEqual(udp.recvfrom(512)[0][-4:], b"\xc0\x00\x02\x07")
            with socket.create_connection(("127.0.0.1", proxy.port), timeout=2) as tcp:
                tcp.sendall(struct.pack("!H", len(request)) + request)
                length = struct.unpack("!H", read_exact(tcp, 2))[0]
                self.assertEqual(read_exact(tcp, length)[-4:], b"\xc0\x00\x02\x07")

    def test_lan_listener_requires_one_client_and_high_port(self):
        with self.assertRaises(ValueError):
            ForwarderServer("192.168.2.1", "172.20.10.1", listen_ip="192.168.2.1")
        with self.assertRaises(ValueError):
            ForwarderServer("192.168.2.1", "172.20.10.1", listen_ip="0.0.0.0",
                            allowed_client="192.168.2.3")
        with self.assertRaises(ValueError):
            ForwarderServer("192.168.2.1", "172.20.10.1", listen_ip="192.168.2.1",
                            listen_port=53, allowed_client="192.168.2.3")


if __name__ == "__main__":
    unittest.main()
