import unittest

from pf_https_plan import render


class PfHttpsPlanTests(unittest.TestCase):
    def test_limits_443_redirect_to_one_client(self):
        rule = render("192.168.2.3", "192.168.2.1")
        self.assertIn("on bridge100 inet proto tcp", rule)
        self.assertIn("from 192.168.2.3 to 192.168.2.1 port 443", rule)
        self.assertIn("-> 192.168.2.1 port 8443", rule)

    def test_rejects_other_network_or_privileged_proxy(self):
        for client, gateway, port in (
            ("192.168.3.3", "192.168.2.1", 8443),
            ("192.168.2.1", "192.168.2.1", 8443),
            ("192.168.2.255", "192.168.2.1", 8443),
            ("192.0.2.3", "192.0.2.1", 8443),
            ("192.168.2.3", "192.168.2.1", 443),
        ):
            with self.subTest(client=client, gateway=gateway, port=port):
                with self.assertRaises(ValueError):
                    render(client, gateway, port=port)


if __name__ == "__main__":
    unittest.main()
