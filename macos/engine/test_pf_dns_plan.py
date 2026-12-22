import unittest

from pf_dns_plan import render


class PfDnsPlanTests(unittest.TestCase):
    def test_scopes_rule_to_one_client_on_bridge100(self):
        rule = render("192.168.2.3", "192.168.2.1")
        self.assertIn("on bridge100", rule)
        self.assertIn("from 192.168.2.3 to 192.168.2.1 port 53", rule)
        self.assertIn("-> 192.168.2.1 port 5355", rule)
        self.assertNotIn("from any", rule)

    def test_rejects_addresses_or_ports_outside_test_scope(self):
        for client, gateway, port in (
            ("192.168.3.2", "192.168.2.1", 5355),
            ("192.168.2.1", "192.168.2.1", 5355),
            ("0.0.0.0", "192.168.2.1", 5355),
            ("192.168.2.255", "192.168.2.1", 5355),
            ("192.0.2.3", "192.0.2.1", 5355),
            ("192.168.2.3", "192.168.2.1", 53),
        ):
            with self.subTest(client=client, gateway=gateway, port=port):
                with self.assertRaises(ValueError):
                    render(client, gateway, port=port)


if __name__ == "__main__":
    unittest.main()
