import unittest

from pf_dns_plan_v6 import render


class PfDnsPlanV6Tests(unittest.TestCase):
    def test_scopes_rule_to_one_link_local_client(self):
        rule = render("fe80::2", "fe80::1")
        self.assertIn("on bridge100 inet6", rule)
        self.assertIn("from fe80::2 to fe80::1 port 53", rule)
        self.assertIn("-> fe80::1 port 5356", rule)

    def test_rejects_non_local_or_unscoped_requests(self):
        for client, gateway, port in (
            ("2001:db8::2", "fe80::1", 5356),
            ("fe80::2", "2001:db8::1", 5356),
            ("fe80::1", "fe80::1", 5356),
            ("fe80::2%en0", "fe80::1", 5356),
            ("fe80::2", "fe80::1", 53),
        ):
            with self.subTest(client=client, gateway=gateway, port=port):
                with self.assertRaises(ValueError):
                    render(client, gateway, port=port)


if __name__ == "__main__":
    unittest.main()
