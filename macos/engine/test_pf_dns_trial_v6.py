import unittest

from pf_dns_trial import PFCTL, trial
from pf_dns_trial_v6 import ANCHOR, preflight


class PfDnsTrialV6Tests(unittest.TestCase):
    def test_preflight_validates_address_empty_anchor_and_proxy(self):
        calls = []
        connected = []

        def run(*args, input_text=None):
            calls.append((args, input_text))
            if args[1:] == ("bridge100",):
                return "bridge100: flags=8a63<UP,RUNNING>\n\tinet6 fe80::1%bridge100 prefixlen 64"
            if args[-2:] == ("-s", "info"):
                return "Status: Enabled"
            if args[-2:] == ("-s", "nat") and "-a" not in args:
                return 'rdr-anchor "com.apple/*" all'
            return ""

        rule = preflight("fe80::2", "fe80::1", 5356, run, lambda: connected.append(True))
        self.assertIn("from fe80::2 to fe80::1", rule)
        self.assertEqual(connected, [True])
        self.assertEqual(calls[-1][0], (PFCTL, "-n", "-a", ANCHOR, "-f", "-"))

    def test_preflight_rejects_wrong_bridge_address_before_pf(self):
        calls = []

        def run(*args, input_text=None):
            calls.append(args)
            return "bridge100: flags=8a63<UP,RUNNING>\n\tinet6 fe80::3%bridge100 prefixlen 64"

        with self.assertRaises(RuntimeError):
            preflight("fe80::2", "fe80::1", 5356, run)
        self.assertEqual(len(calls), 1)

    def test_trial_uses_only_v6_anchor_and_removes_it(self):
        calls = []

        def run(*args, input_text=None):
            calls.append(args)
            if args[-2:] == ("-s", "nat"):
                return "rdr on bridge100 inet6 from fe80::2 to fe80::1 port = 53 -> fe80::1 port 5356"
            return ""

        def stop(_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            trial("rdr pass on bridge100 inet6 port 53 -> fe80::1 port 5356",
                  30, run, stop, anchor=ANCHOR)
        self.assertEqual(calls[0], (PFCTL, "-a", ANCHOR, "-f", "-"))
        self.assertEqual(calls[-1], (PFCTL, "-a", ANCHOR, "-F", "all"))


if __name__ == "__main__":
    unittest.main()
