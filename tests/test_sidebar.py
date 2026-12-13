"""Finanzplaner sidebar preference updates."""

import unittest

from custom_components.finanzplaner.const import PANEL_URL
from custom_components.finanzplaner.sidebar import _sidebar_update


class SidebarTests(unittest.TestCase):
    def test_round_trip_preserves_other_panels_order_and_unknown_settings(self):
        original = {
            "hiddenPanels": ["history", "map"],
            "panelOrder": ["energy", PANEL_URL, "logbook"],
            "future": {"setting": "unchanged"},
        }
        hidden = _sidebar_update(original, False)
        self.assertEqual(original["hiddenPanels"], ["history", "map"])
        self.assertEqual(hidden["hiddenPanels"], ["history", "map", PANEL_URL])
        self.assertEqual(hidden["panelOrder"], original["panelOrder"])
        self.assertIsNone(_sidebar_update(hidden, False))
        self.assertEqual(_sidebar_update(hidden, True), original)

    def test_manual_hiding_is_respected_even_after_a_grant(self):
        sidebar = {"hiddenPanels": [PANEL_URL, "history"]}
        self.assertIsNone(_sidebar_update(sidebar, False))
        self.assertIsNone(_sidebar_update(sidebar, True))

    def test_initially_visible_users_need_no_write(self):
        self.assertIsNone(_sidebar_update({}, True))
        hidden = _sidebar_update({}, False)
        self.assertEqual(hidden["hiddenPanels"], [PANEL_URL])
        self.assertNotIn(PANEL_URL, _sidebar_update(hidden, True)["hiddenPanels"])

    def test_unrecognized_preferences_are_never_overwritten(self):
        for value in (None, [], {"hiddenPanels": "map"}, {"hiddenPanels": None}):
            with self.subTest(value=value):
                self.assertIsNone(_sidebar_update(value, False))
