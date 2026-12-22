import unittest

from adb_station_profile import evaluate, parse


class ADBStationProfileTests(unittest.TestCase):
    def test_android_0921_profile_matches_generic_checks_but_not_exact_sku(self):
        values = parse("""AB_PLATFORM=yandexstation_2
AB_DEVICE=yandexstation_2
AB_SDK=28
AB_BUILD_ID=PPR1.180610.011.5000000921
AB_KERNEL=4.9.113-custom
AB_ARCH=aarch64
AB_BOOT=boot-token
AB_UID=2000
AB_MAC=aa:bb:cc:dd:ee:ff
""")
        self.assertNotIn("AB_MAC", values)
        result = evaluate(values)
        self.assertTrue(result["station_max"])
        self.assertTrue(result["build_0921"])
        self.assertTrue(result["exploit_build"])
        self.assertFalse(result["install_allowed"])
        self.assertEqual(result["exact_sku"], "unknown")

    def test_user_reported_1259_build_is_blocked(self):
        result = evaluate(parse("""AB_DEVICE=yandexstation_2
AB_BUILD_ID=PPR1.180610.011.5000001259
AB_UID=0
"""))
        self.assertFalse(result["build_0921"])
        self.assertFalse(result["install_allowed"])
        self.assertTrue(any("0921" in reason for reason in result["blockers"]))


if __name__ == "__main__":
    unittest.main()
