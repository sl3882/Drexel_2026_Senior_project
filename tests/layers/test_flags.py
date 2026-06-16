from __future__ import annotations

import unittest

from extractor.lib.flags import (
    Flag,
    FlagName,
    FlagStore,
    FlagType,
    make_flag,
)


class FlagTests(unittest.TestCase):
    def test_unknown_flag_name_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Flag(
                name="surprise_flag",
                label="Surprise",
                message="Unexpected flag names should not spread.",
                type=FlagType.WARNING,
            )

    def test_flag_store_dedupes_field_and_general_flags(self) -> None:
        flag = make_flag(
            name=FlagName.MODEL_REVIEWED,
            label="Model Reviewed",
            message="Reviewed.",
            flag_type=FlagType.INFO,
        )
        store = FlagStore()

        store.append("issuer_name", flag)
        store.append("issuer_name", flag)
        store.append_general(flag)
        store.append_general(flag)

        self.assertEqual(1, len(store.flags("issuer_name")))
        self.assertEqual(1, len(store.general_flags()))
        self.assertEqual(["issuer_name"], list(store.by_field()))


if __name__ == "__main__":
    unittest.main()
