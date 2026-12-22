import unittest

from pf_dns_trial import PFCTL, trial
from pf_https_trial import ANCHOR, preflight


class PfHttpsTrialTests(unittest.TestCase):
    def test_preflight_checks_empty_anchor_and_proxy(self):
        calls = []
        connected = []

        def run(*args, input_text=None):
            calls.append(args)
            if args[1:] == ("bridge100",):
                return "bridge100: flags=8a63<UP,RUNNING>\n\tinet 192.168.2.1 netmask 0xffffff00"
            if args[-2:] == ("-s", "info"):
                return "Status: Enabled"
            if args[-2:] == ("-s", "nat") and "-a" not in args:
                return 'rdr-anchor "com.apple/*" all'
            return ""

        rule = preflight("192.168.2.3", "192.168.2.1", 8443, run,
                         lambda: connected.append(True))
        self.assertEqual(connected, [True])
        self.assertIn("port 443 -> 192.168.2.1 port 8443", rule)
        self.assertEqual(calls[-1], (PFCTL, "-n", "-a", ANCHOR, "-f", "-"))

    def test_trial_removes_its_https_anchor(self):
        calls = []

        def run(*args, input_text=None):
            calls.append(args)
            if args[-2:] == ("-s", "nat"):
                return "rdr on bridge100 inet proto tcp port = 443 -> 192.168.2.1 port 8443"
            return ""

        def stop(_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            trial("rdr pass on bridge100 port 443 -> 192.168.2.1 port 8443",
                  30, run, stop, anchor=ANCHOR)
        self.assertEqual(calls[-1], (PFCTL, "-a", ANCHOR, "-F", "all"))


if __name__ == "__main__":
    unittest.main()
