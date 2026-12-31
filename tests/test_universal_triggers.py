import unittest

import native_walk
import universal_triggers as ut


class TriggerCollectionTests(unittest.TestCase):
    def test_collection_parses_with_expected_keys(self):
        root = "Puppet{\n" + ut.trigger_collection() + "\n}\n"
        structure = native_walk.authored_structure(
            [("/ProjectItems/Test", root)])
        groups = {g["name"]: g for g in structure["trigger_groups"]}
        self.assertEqual(
            set(groups),
            {"Neo Eyes", "Head Direction", "Left Arm", "Right Arm",
             "Expression", "Legs"})
        keys = {t["name"]: t["key"] for g in groups.values()
                for t in g["triggers"]}
        self.assertEqual(keys["Frontal"], "1")
        self.assertEqual(keys["Profile Left"], "4")
        self.assertEqual(keys["Wave"], "Q")
        self.assertEqual(keys["Point Left"], "A")
        self.assertEqual(keys["Point Right"], "D")
        self.assertEqual(keys["Thumbs Up"], "T")
        self.assertEqual(keys["Angry"], "G")
        self.assertEqual(keys["Happy"], "H")
        self.assertEqual(keys["Shocked"], "O")
        self.assertEqual(keys["Sarcastic"], "K")
        self.assertEqual(keys["Hold Mic"], "M")
        self.assertEqual(keys["Hold Pint"], "U")
        self.assertEqual(keys["Hold Phone"], "P")
        self.assertEqual(keys["Sit"], "S")
        self.assertEqual(keys["Closed eyes"], "B")
        self.assertEqual(keys["Open eyes"], "N")
        # Defaults: frontal head, open eyes, rest arms, neutral, stand.
        self.assertEqual(groups["Head Direction"]["default"],
                         "Tr1-Frontal")
        self.assertEqual(groups["Neo Eyes"]["default"], "Tr1-Open")
        self.assertEqual(groups["Left Arm"]["default"], "Tr1-Rest")
        self.assertEqual(groups["Expression"]["default"], "Tr1-Neutral")
        self.assertEqual(groups["Legs"]["default"], "Tr1-Stand")
        # No key conflicts except V (reset, shared across groups).
        all_keys = [t["key"] for g in groups.values() for t in g["triggers"]]
        for key in set(all_keys):
            if key != "V":
                self.assertEqual(all_keys.count(key), 1, key)

    def test_trigger_refs(self):
        self.assertEqual(ut.trigger_ref("Neo Eyes", "Blink"),
                         "Tg1-Neo Eyes/Tr2-Blink")
        self.assertEqual(ut.trigger_ref("Head Direction", "Frontal"),
                         "Tg2-Head Direction/Tr1-Frontal")
        self.assertEqual(ut.trigger_ref("Legs", "Sit"),
                         "Tg6-Legs/Tr2-Sit")


if __name__ == "__main__":
    unittest.main()


class SkinAliasTests(unittest.TestCase):
    def test_alias_json_escapes_backslashes(self):
        # Regression: re.subn plain-string replacement ate half the
        # backslashes, leaving \G in the alias path; Ch failed with
        # "Unexpected char: G" (invalid JSON escape).
        import json
        import re
        skin = ('Skin{\n\taliasJSON = "{\\"fullpath\\":\\"D:\\\\\\\\'
                'Desktop\\\\\\\\old.psd\\"}"\n'
                '\t_bAutoUpdateFromFilesystem = true,\n}\n')
        out = ut._scrub_skin_alias(skin, "Bootneck.psd")
        raw = re.search(r'aliasJSON = "((?:[^"\\]|\\.)*)"', out).group(1)
        alias = json.loads(json.loads('"' + raw + '"'))
        # Absolute gathered-media alias exactly as Ch writes it;
        # relative fullpath -> "Alias: Invalid ascend count '1'".
        self.assertEqual(
            alias,
            {"ascendcount_base": 1, "ascendcount_target": 3,
             "fullpath": "C:\\Bootneck.tmp\\Ch Media\\"
                         "Gathered Media\\Bootneck.psd",
             "platform": 1, "server_name": "",
             "server_volume_name": "", "target_is_folder": False})
        self.assertIn("_bAutoUpdateFromFilesystem = false", out)
