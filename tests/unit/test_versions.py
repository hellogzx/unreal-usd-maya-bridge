import unittest

from ue_maya_bridge.versions import require_maya_version, require_supported_maya


class MayaVersionTests(unittest.TestCase):
    def test_supported_years_and_updates(self):
        for value, expected in (
            ("2023", "2023"),
            ("2023.3", "2023"),
            ("2024", "2024"),
            ("2024.2", "2024"),
        ):
            self.assertEqual(require_supported_maya(value), expected)

    def test_other_hosts_and_malformed_versions_rejected(self):
        for value in ("2022", "2025", "20240", "2024beta", None, ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                require_supported_maya(value)

    def test_exact_acceptance_check_remains_available(self):
        self.assertEqual(require_maya_version("2024.2", "2024"), "2024")
        with self.assertRaises(ValueError):
            require_maya_version("2024", "2023")
