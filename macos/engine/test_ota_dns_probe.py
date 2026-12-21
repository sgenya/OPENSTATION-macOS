import unittest

from ota_dns_probe import LanDnsProbe


class LanProbeTests(unittest.TestCase):
    def test_requires_specific_address_and_high_port(self):
        for address in ("0.0.0.0", "127.0.0.1", "224.0.0.1"):
            with self.assertRaises(ValueError):
                LanDnsProbe(address)
        with self.assertRaises(ValueError):
            LanDnsProbe("192.0.2.1", 53)

if __name__ == "__main__":
    unittest.main()
