import os
import unittest

import universal_combined as uc


class CombinedPuppetTests(unittest.TestCase):
    """Needs the three universal export fixtures; set
    NEO_UNIVERSAL_FIXTURES to the folder holding Sid_universal.puppet,
    Sid_universal_walk_left.puppet and Sid_universal_walk_right.puppet."""

    def test_combine_contract(self):
        folder = os.environ.get("NEO_UNIVERSAL_FIXTURES")
        if not folder:
            self.skipTest("NEO_UNIVERSAL_FIXTURES not set")
        def load(name):
            with open(os.path.join(folder, name), "rb") as f:
                return f.read()
        puppet, psd, summary = uc.combine_puppets(
            load("Sid_universal.puppet"),
            load("Sid_universal_walk_left.puppet"),
            load("Sid_universal_walk_right.puppet"), name="Sid")
        self.assertEqual(summary["views"],
                         ["Frontal", "Left profile", "Right profile"])
        self.assertEqual(summary["view_visibility"],
                         {"Frontal": True, "Left profile": False,
                          "Right profile": False})
        self.assertEqual(summary["puppets"], 35)
        self.assertEqual(summary["walk_tags_frontal"], 0)
        self.assertEqual(summary["walk_tags_per_profile"], 18)
        self.assertEqual(summary["skin_warp_false"], [])
        # No Sid template identity survives; trigger layers are in the
        # Skin tree Ch resolves bindings through (Wave Arm regression).
        self.assertEqual(summary["identity"]["template_markers"], [])
        self.assertEqual(summary["identity"]["gathered_psd"],
                         "Ch Media/Gathered Media/Sid.psd")
        self.assertGreater(summary["skin_layers"], 79)
        self.assertIn("Adobe.Walk.js", summary["root_behaviors"])
        self.assertEqual(summary["walk_params"]["armSwing"], 22)
        self.assertEqual(summary["walk_params"]["strength"], 55)
        groups = {g["name"]: g for g in summary["trigger_groups"]}
        self.assertEqual(groups["View"]["default"], "Tr1-Frontal")
        keys = {t["name"]: t["key"] for t in groups["View"]["triggers"]}
        self.assertEqual(keys, {"Frontal": "F", "Left profile": "J",
                                "Right profile": "L"})
        # Existing front triggers survive.
        self.assertIn("Head Direction", groups)
        self.assertIn("Left Arm", groups)
        # Re-validating the exported bytes gives the same contract.
        self.assertEqual(uc.validate_combined(puppet, psd)["puppets"], 35)


if __name__ == "__main__":
    unittest.main()
