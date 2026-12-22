import unittest

from ota_protocol import NO_ALLOW, NO_UPDATE, OTA_PATH, offer, suppress_update


class OtaProtocolTests(unittest.TestCase):
    def test_offer_shape_matches_apk(self):
        body = offer("192.168.2.1", 0x1_12345678)
        self.assertEqual(body["downloadUrl"], "https://quasar.yandex.net" + OTA_PATH)
        self.assertEqual(body["fallbackIp"], "192.168.2.1")
        self.assertEqual(body["crc32"], 0x12345678)
        self.assertEqual(body["updateId"], "150484")

    def test_suppresses_wrong_platform_or_current_build(self):
        self.assertTrue(suppress_update("platform=other&version=5000001259"))
        self.assertTrue(suppress_update("platform=yandexstation_2&version=PPR1.180610.011.5000000921"))
        self.assertFalse(suppress_update("platform=yandexstation_2&version=5000001259"))
        self.assertEqual(NO_UPDATE, {"hasUpdate": False})
        self.assertEqual(NO_ALLOW, {"allow": False})


if __name__ == "__main__":
    unittest.main()
