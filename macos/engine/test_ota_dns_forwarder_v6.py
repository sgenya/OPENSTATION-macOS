import unittest
from unittest.mock import patch

from ota_dns_forwarder import _client_allowed
from ota_dns_forwarder_v6 import ForwarderServerV6


class ForwarderV6Tests(unittest.TestCase):
    def test_denies_other_ipv6_client(self):
        class Server:
            allowed_client = "fe80::2"

        self.assertTrue(_client_allowed(Server(), "fe80::2%bridge100"))
        self.assertFalse(_client_allowed(Server(), "fe80::3%bridge100"))
        self.assertFalse(_client_allowed(Server(), "192.168.2.3"))

    def test_requires_scoped_bridge_listener_and_link_local_client(self):
        for listen, client in (
            ("::1", "fe80::2"),
            ("fe80::1", "fe80::2"),
            ("fe80::1%en0", "fe80::2"),
            ("fe80::1%bridge100", "2001:db8::2"),
            ("fe80::1%bridge100", "fe80::2%en0"),
        ):
            with self.subTest(listen=listen, client=client):
                with self.assertRaises(ValueError):
                    ForwarderServerV6("192.168.2.1", "172.20.10.1", listen, client)

    def test_binds_only_scoped_ipv6_and_one_client(self):
        with patch("ota_dns_forwarder_v6._UDPServerV6") as udp, patch(
            "ota_dns_forwarder_v6._TCPServerV6"
        ) as tcp, patch("ota_dns_forwarder_v6.socket.if_nametoindex", return_value=32):
            udp.return_value.server_address = ("fe80::1", 5356, 0, 32)
            server = ForwarderServerV6("192.168.2.1", "172.20.10.1",
                                       "fe80::1%bridge100", "fe80::2")
        self.assertEqual(udp.call_args.args[0], ("fe80::1", 5356, 0, 32))
        tcp.assert_called_once()
        self.assertEqual(server.udp.allowed_client, "fe80::2")
        self.assertEqual(server.tcp.answer_ip, "192.168.2.1")


if __name__ == "__main__":
    unittest.main()
