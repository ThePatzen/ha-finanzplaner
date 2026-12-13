"""Finanzplaner household access policy."""

from types import SimpleNamespace
import unittest

from custom_components.finanzplaner.access import can_access
from custom_components.finanzplaner.const import CONF_ALLOWED_USER_IDS, DOMAIN


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.entry = SimpleNamespace(options={})
        self.hass = SimpleNamespace(
            data={DOMAIN: {"household": object()}},
            config_entries=SimpleNamespace(async_get_entry=lambda key: self.entry),
        )
        self.user = SimpleNamespace(id="member", is_active=True, is_admin=False, system_generated=False)

    def test_existing_installations_default_to_administrators(self):
        self.assertFalse(can_access(self.hass, self.user))
        self.user.is_admin = True
        self.assertTrue(can_access(self.hass, self.user))

    def test_access_follows_current_options_and_account_status(self):
        self.entry.options = {CONF_ALLOWED_USER_IDS: ["member"]}
        self.assertTrue(can_access(self.hass, self.user))
        self.user.is_active = False
        self.assertFalse(can_access(self.hass, self.user))
        self.user.is_active = True
        self.entry.options = {CONF_ALLOWED_USER_IDS: ["another-member"]}
        self.assertFalse(can_access(self.hass, self.user))

    def test_unknown_system_and_unloaded_contexts_have_no_access(self):
        self.assertFalse(can_access(self.hass, None))
        self.user.is_admin = True
        self.user.system_generated = True
        self.assertFalse(can_access(self.hass, self.user))
        self.user.system_generated = False
        self.hass.data[DOMAIN].clear()
        self.assertFalse(can_access(self.hass, self.user))
