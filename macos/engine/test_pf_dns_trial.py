import unittest
from unittest.mock import patch

from pf_dns_trial import ANCHOR, PFCTL, preflight, trial


class PfDnsTrialTests(unittest.TestCase):
    def test_preflight_validates_empty_anchor_and_proxy(self):
        calls = []

        def run(*args, input_text=None):
            calls.append((args, input_text))
            if args[1:] == ("bridge100",):
                return "bridge100: flags=8a63<UP,RUNNING>\n\tinet 192.168.2.1 netmask 0xffffff00"
            if args[-2:] == ("-s", "info"):
                return "Status: Enabled"
            if args[-2:] == ("-s", "nat") and "-a" not in args:
                return 'rdr-anchor "com.apple/*" all'
            return ""

        with patch("pf_dns_trial.socket.create_connection") as connect:
            rule = preflight("192.168.2.3", "192.168.2.1", 5355, run)
        self.assertIn("from 192.168.2.3 to 192.168.2.1", rule)
        connect.assert_called_once_with(("192.168.2.1", 5355), timeout=2)
        self.assertEqual(calls[-1][0], (PFCTL, "-n", "-a", ANCHOR, "-f", "-"))
        self.assertEqual(calls[-1][1], rule)

    def test_preflight_rejects_existing_anchor_content(self):
        def run(*args, input_text=None):
            if args[1:] == ("bridge100",):
                return "bridge100: flags=8a63<UP,RUNNING>\n\tinet 192.168.2.1 netmask 0xffffff00"
            if args[-2:] == ("-s", "info"):
                return "Status: Enabled"
            if "-a" not in args:
                return 'rdr-anchor "com.apple/*" all'
            return "existing rule"

        with self.assertRaises(RuntimeError):
            preflight("192.168.2.3", "192.168.2.1", 5355, run)

    def test_preflight_rejects_wrong_bridge_address_before_pf(self):
        calls = []

        def run(*args, input_text=None):
            calls.append(args)
            return "bridge100: flags=8a63<UP,RUNNING>\n\tinet 192.168.3.1 netmask 0xffffff00"

        with self.assertRaises(RuntimeError):
            preflight("192.168.2.3", "192.168.2.1", 5355, run)
        self.assertEqual(len(calls), 1)

    def test_trial_removes_only_own_anchor_on_interrupt(self):
        calls = []

        def run(*args, input_text=None):
            calls.append(args)
            if args[-2:] == ("-s", "nat"):
                return "rdr on bridge100 from 192.168.2.3 to 192.168.2.1 port = 53 -> 192.168.2.1 port 5355"
            return ""

        def stop(_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            trial("rdr pass on bridge100 port 53 -> 192.168.2.1 port 5355", 30, run, stop)
        self.assertEqual(calls[0], (PFCTL, "-a", ANCHOR, "-f", "-"))
        self.assertEqual(calls[-1], (PFCTL, "-a", ANCHOR, "-F", "all"))

    def test_trial_removes_anchor_after_failed_load(self):
        calls = []

        def run(*args, input_text=None):
            calls.append(args)
            if "-f" in args:
                raise RuntimeError("load failed")
            return ""

        with self.assertRaises(RuntimeError):
            trial("test rule", 30, run)
        self.assertEqual(calls[-1], (PFCTL, "-a", ANCHOR, "-F", "all"))

    def test_trial_removes_anchor_when_loaded_rule_is_not_visible(self):
        calls = []

        def run(*args, input_text=None):
            calls.append(args)
            return ""

        with self.assertRaises(RuntimeError):
            trial("rdr pass on bridge100 port 53 -> 192.168.2.1 port 5355", 30, run)
        self.assertEqual(calls[-1], (PFCTL, "-a", ANCHOR, "-F", "all"))


if __name__ == "__main__":
    unittest.main()
