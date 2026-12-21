import socket
import struct
from threading import Thread
import unittest

from ota_dns_loopback import LoopbackDnsServer, answer


def query(name: str, kind: int = 1) -> bytes:
    labels = b"".join(bytes([len(part)]) + part.encode("ascii") for part in name.split("."))
    return struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + labels + b"\x00" + struct.pack("!HH", kind, 1)


class LoopbackDnsTests(unittest.TestCase):
    def test_quasar_a_and_aaaa_match_apk_shape(self):
        a = answer(query("Quasar.Yandex.Net"), "192.0.2.7")
        self.assertEqual(struct.unpack_from("!HHHHHH", a), (0x1234, 0x8580, 1, 1, 0, 0))
        self.assertEqual(a[-16:], struct.pack("!HHHIH4s", 0xC00C, 1, 1, 60, 4, b"\xc0\x00\x02\x07"))
        aaaa = answer(query("quasar.yandex.net", 28))
        self.assertEqual(struct.unpack_from("!HHHHHH", aaaa), (0x1234, 0x8580, 1, 0, 0, 0))

    def test_other_names_refused_and_malformed_rejected(self):
        for name in ("example.com", "evilquasar.yandex.net", "sub.quasar.yandex.net"):
            self.assertEqual(struct.unpack_from("!H", answer(query(name)), 2)[0] & 15, 5)
        self.assertEqual(struct.unpack_from("!H", answer(b"\x12\x34"), 2)[0] & 15, 1)
        self.assertEqual(struct.unpack_from("!H", answer(query("quasar.yandex.net")[:-1]), 2)[0] & 15, 1)

    def test_edns_query_and_recursion_flag(self):
        plain = bytearray(query("quasar.yandex.net"))
        struct.pack_into("!H", plain, 2, 0)
        struct.pack_into("!H", plain, 10, 1)
        edns = bytes(plain) + struct.pack("!BHHIH", 0, 41, 1232, 0, 0)
        response = answer(edns)
        self.assertEqual(struct.unpack_from("!H", response, 2)[0], 0x8480)
        self.assertEqual(struct.unpack_from("!H", response, 10)[0], 0)
        self.assertEqual(response[-4:], b"\x7f\x00\x00\x01")

    def test_udp_server_only_listens_on_loopback(self):
        with LoopbackDnsServer("192.0.2.7") as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                    client.settimeout(2)
                    client.sendto(query("quasar.yandex.net"), server.server_address)
                    response, _ = client.recvfrom(512)
                    self.assertEqual(response[-4:], b"\xc0\x00\x02\x07")
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
