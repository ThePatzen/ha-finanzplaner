import asyncio
import sys
import types
import unittest
from unittest.mock import patch

from custom_components.finanzplaner import core
from custom_components.finanzplaner.storage import (
    FinanceStore,
    migrate_store_data,
    normalize_current_store_data,
)


class AccountsAndMigrationTests(unittest.TestCase):
    def test_current_store_assigns_stable_ids_to_legacy_import_history(self):
        stored = {
            "version": 2,
            "imports": [{"filename": "rent.mt940", "accepted": 2}],
        }

        first = normalize_current_store_data(stored, "Test")
        second = normalize_current_store_data(stored, "Test")

        self.assertRegex(first["imports"][0]["id"], r"^import-[0-9a-f]{24}$")
        self.assertEqual(first["imports"][0]["id"], second["imports"][0]["id"])

    def test_normalizes_iban_for_matching_without_changing_display_data(self):
        self.assertEqual(
            core.normalize_account_reference(" at12 3456 7890 1234 5678 "),
            "AT123456789012345678",
        )

    def test_migrates_old_bookings_to_one_stable_account(self):
        migrated = migrate_store_data(
            {
                "version": 1,
                "settings": {"household_name": "Testhaushalt"},
                "accounts": [],
                "plan_items": [],
                "bookings": [
                    {
                        "id": "booking-1",
                        "account": " AT12 3456 7890 1234 5678 ",
                        "allocations": [],
                    },
                    {
                        "id": "booking-2",
                        "account": "AT123456789012345678",
                        "allocations": [],
                    },
                ],
                "imports": [],
                "rules": [],
            },
            "Testhaushalt",
        )

        self.assertEqual(migrated["version"], 6)
        self.assertEqual(len(migrated["accounts"]), 1)
        self.assertEqual(
            migrated["bookings"][0]["account_id"],
            migrated["bookings"][1]["account_id"],
        )
        self.assertEqual(
            migrated["bookings"][0]["account_reference"],
            "AT123456789012345678",
        )
        self.assertEqual(migrated["accounts"][0]["owner_targets"], [])
        self.assertIsNone(migrated["accounts"][0]["bank"])

    def test_migration_uses_existing_account_id_for_bookings(self):
        migrated = migrate_store_data(
            {
                "version": 1,
                "accounts": [
                    {
                        "id": "legacy-account",
                        "account_reference": " AT12 3456 7890 1234 5678 ",
                    }
                ],
                "bookings": [
                    {"id": "booking-1", "account": "AT123456789012345678"}
                ],
            },
            "Testhaushalt",
        )

        self.assertEqual(migrated["accounts"][0]["id"], "legacy-account")
        self.assertIsNone(migrated["accounts"][0]["bank"])
        self.assertEqual(
            migrated["bookings"][0]["account_id"], "legacy-account"
        )

    def test_shared_account_does_not_assign_booking_to_its_owners(self):
        migrated = migrate_store_data(
            {
                "version": 1,
                "accounts": [
                    {
                        "id": "account-1",
                        "account_reference": "BANK-ACCOUNT-42",
                        "owner_targets": ["person.alex", "person.sam"],
                    }
                ],
                "bookings": [
                    {
                        "id": "booking-1",
                        "account": "BANK-ACCOUNT-42",
                        "amount": -100.0,
                        "allocations": [],
                        "status": "unresolved",
                    }
                ],
            },
            "Testhaushalt",
        )

        self.assertEqual(migrated["bookings"][0]["account_id"], "account-1")
        self.assertEqual(migrated["bookings"][0]["allocations"], [])

    def test_finance_store_forwards_legacy_version_to_store_migration_hook(self):
        legacy_data = {
            "version": 1,
            "accounts": [],
            "bookings": [],
        }

        class FakeStore:
            def __init__(self, hass, version, key):
                self.hass = hass
                self.version = version
                self.key = key

            async def async_load(self):
                return await self._async_migrate_func(1, 0, legacy_data)

            async def async_save(self, data):
                self.saved = data

        fake_storage = types.ModuleType("homeassistant.helpers.storage")
        fake_storage.Store = FakeStore
        fake_homeassistant = types.ModuleType("homeassistant")
        fake_helpers = types.ModuleType("homeassistant.helpers")

        with patch.dict(
            sys.modules,
            {
                "homeassistant": fake_homeassistant,
                "homeassistant.helpers": fake_helpers,
                "homeassistant.helpers.storage": fake_storage,
            },
        ):
            store = FinanceStore(object(), "Testhaushalt")
            loaded = asyncio.run(store.async_load())
            v3 = {"version": 3, "rules": [{"id": "test", "direction": "expense"}]}
            upgraded = asyncio.run(store._store._async_migrate_func(3, 0, v3))
            v4 = dict(upgraded, version=4)
            v4.pop("dismissed_rule_suggestions")
            current = asyncio.run(store._store._async_migrate_func(4, 0, v4))
            self.assertEqual(current, {**v4, "version": 6, "dismissed_rule_suggestions": []})
            v5 = dict(current, version=5)
            v5.pop("prediction_feedback")
            self.assertEqual(asyncio.run(store._store._async_migrate_func(5, 0, v5)), current)
            v5["dismissed_rule_suggestions"] = ["a" * 64, "invalid", "a" * 64]
            self.assertEqual(migrate_store_data(v5, "Testhaushalt")["dismissed_rule_suggestions"], ["a" * 64])

        self.assertEqual(loaded["version"], 6)
        self.assertEqual(upgraded["version"], 6)
        self.assertEqual(upgraded["rules"][0]["conditions"], {
            "operator": "and", "items": [{"direction": "expense"}],
        })

    def test_finance_store_normalizes_v2_without_rewriting_historical_account_links(self):
        current_data = {
            "version": 2,
            "accounts": [
                {
                    "id": "configured-account",
                    "account_reference": "BANK-ACCOUNT-42",
                    "owner_targets": ["person.alex"],
                    "active": False,
                }
            ],
            "bookings": [
                {
                    "id": "booking-1",
                    "account": "DIFFERENT-REFERENCE",
                    "account_reference": "DIFFERENT-REFERENCE",
                    "account_id": "configured-account",
                    "allocations": [],
                }
            ],
        }

        class FakeStore:
            def __init__(self, hass, version, key):
                self._async_migrate_func = None

            async def async_load(self):
                return current_data

            async def async_save(self, data):
                self.saved = data

        fake_storage = types.ModuleType("homeassistant.helpers.storage")
        fake_storage.Store = FakeStore
        fake_homeassistant = types.ModuleType("homeassistant")
        fake_helpers = types.ModuleType("homeassistant.helpers")

        with patch.dict(
            sys.modules,
            {
                "homeassistant": fake_homeassistant,
                "homeassistant.helpers": fake_helpers,
                "homeassistant.helpers.storage": fake_storage,
            },
        ):
            store = FinanceStore(object(), "Testhaushalt")
            loaded = asyncio.run(store.async_load())

        self.assertEqual(loaded["bookings"][0]["account_id"], "configured-account")
        self.assertEqual(loaded["accounts"][0]["owner_targets"], ["person.alex"])
        self.assertFalse(loaded["accounts"][0]["active"])

    def test_current_store_backfills_camt_sender_from_saved_source_data(self):
        source = core.parse_camt053_records(
            """<Document><BkToCstmrStmt><Stmt>
              <Ntry><Amt Ccy="EUR">6.08</Amt><CdtDbtInd>DBIT</CdtDbtInd>
                <BookgDt><Dt>2026-08-17</Dt></BookgDt>
                <NtryDtls><TxDtls><RltdPties>
                  <Dbtr><Nm>Egger David</Nm></Dbtr>
                  <Cdtr><Nm>Marktgemeinde Telfs</Nm></Cdtr>
                </RltdPties></TxDtls></NtryDtls>
              </Ntry>
            </Stmt></BkToCstmrStmt></Document>"""
        )[0].source_data
        source["format"] = "CAMT.053"

        normalized = normalize_current_store_data(
            {
                "version": 2,
                "accounts": [],
                "bookings": [{
                    "id": "booking-1",
                    "account": "",
                    "source_data": source,
                }],
            },
            "Testhaushalt",
        )

        self.assertEqual(normalized["bookings"][0]["sender"], "Egger David")
        self.assertEqual(normalized["bookings"][0]["id"], "booking-1")


if __name__ == "__main__":
    unittest.main()
