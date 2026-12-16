import struct
import unittest

import server


class DexFormatTests(unittest.TestCase):
    def test_android_17_targets_dex_041(self):
        profile_name, profile = server.load_android_patch_profile(37)
        self.assertEqual(profile_name, "android_17.json")
        self.assertEqual(profile["dex_api"], 37)
        self.assertEqual(server.dex_version_for_api(37, "039"), 41)

    def test_rejects_dex_041_with_112_byte_header(self):
        # The fixed header is 120 bytes for DEX 041. This deliberately malformed
        # buffer is sufficient to prove header validation happens before checksums.
        data = bytearray(120)
        data[:8] = b"dex\n041\0"
        struct.pack_into("<I", data, 32, len(data))
        struct.pack_into("<I", data, 36, 112)
        with self.assertRaisesRegex(RuntimeError, "header is 112 bytes; expected 120"):
            server.validate_rebuilt_dex(bytes(data), 41, "classes.dex")

    def test_rejects_nonzero_dex_041_header_offset(self):
        data = bytearray(120)
        data[:8] = b"dex\n041\0"
        struct.pack_into("<I", data, 32, len(data))
        struct.pack_into("<I", data, 36, 120)
        struct.pack_into("<II", data, 112, len(data), 4)
        with self.assertRaisesRegex(RuntimeError, "header_offset=4"):
            server.validate_rebuilt_dex(bytes(data), 41, "classes.dex")


if __name__ == "__main__":
    unittest.main()
