import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import character_delete


def build_work(root):
    work = Path(root)
    for folder in ("Assets", "Characters", "CharacterViews", "Projects", "Series/demo/characters"):
        (work / folder).mkdir(parents=True, exist_ok=True)
    prepared = work / "Characters" / "Dummy_1798710000000_abcd1234"
    prepared.mkdir()
    (prepared / "Cutout.png").write_bytes(b"png")
    (prepared / "Ready.json").write_text(json.dumps({"character": "Dummy"}))
    (work / "Assets" / "Cast_Dummy_1798710000000_abcd1234.png").write_bytes(b"png")
    (work / "Assets" / "cast_dummy.png").write_bytes(b"shared")
    (work / "Assets" / "Universal_Dummy.png").write_bytes(b"png")
    (work / "Assets" / "cast_other.png").write_bytes(b"keep")
    view_id = "a" * 64
    views = work / "CharacterViews" / view_id
    views.mkdir()
    (views / "views.json").write_text(json.dumps({"id": view_id, "name": "Dummy", "views": []}))
    (views / "reference.png").write_bytes(b"png")
    other_id = "b" * 64
    other = work / "CharacterViews" / other_id
    other.mkdir()
    (other / "views.json").write_text(json.dumps({"id": other_id, "name": "Other", "views": []}))
    project = work / "Projects" / "keep.json"
    project.write_text(json.dumps({"name": "Keep", "shots": [{"asset": "Assets/cast_dummy.png"}]}))
    return work, prepared, views, other, project


class CharacterDeleteTests(unittest.TestCase):
    def test_deletes_character_but_keeps_shared_asset_and_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            work, prepared, views, other, project = build_work(tmp)
            before = project.read_bytes()
            result = character_delete.delete_character(work, "Dummy")
            self.assertFalse(prepared.exists())
            self.assertFalse(views.exists())
            self.assertTrue(other.exists())
            self.assertFalse((work / "Assets" / "Universal_Dummy.png").exists())
            self.assertFalse((work / "Assets" / "Cast_Dummy_1798710000000_abcd1234.png").exists())
            # Referenced by the project: shared asset and project preserved.
            self.assertTrue((work / "Assets" / "cast_dummy.png").exists())
            self.assertIn("Assets/cast_dummy.png", result["kept_shared"])
            self.assertEqual(project.read_bytes(), before)
            self.assertTrue((work / "Assets" / "cast_other.png").exists())

    def test_rejects_traversal_and_mismatched_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            work, prepared, *_ = build_work(tmp)
            for name, path in [
                ("../Dummy", None),
                ("Dummy", "/Characters/../Projects/keep.json"),
                ("Other", "/Characters/Dummy_1798710000000_abcd1234/Cutout.png"),
                ("Dummy", "/Assets/cast_dummy.png"),
            ]:
                with self.assertRaises(ValueError):
                    character_delete.delete_character(work, name, path)
            self.assertTrue(prepared.exists())

    def test_path_narrows_to_one_prepared_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            work, prepared, views, *_ = build_work(tmp)
            second = work / "Characters" / "Dummy_1798710001000_1234abcd"
            second.mkdir()
            (second / "Ready.json").write_text("{}")
            character_delete.delete_character(
                work, "Dummy", "/Characters/Dummy_1798710000000_abcd1234/Cutout.png")
            self.assertFalse(prepared.exists())
            self.assertTrue(second.exists())

    def test_ui_has_delete_button_confirm_and_endpoint(self):
        root = Path(__file__).resolve().parents[1]
        studio = (root / "templates" / "studio.html").read_text()
        app = (root / "app.py").read_text()
        self.assertIn("cast-delete", studio)
        self.assertIn("confirm('Delete character", studio)
        self.assertIn("fetch('/character-delete'", studio)
        self.assertIn("objectStore('cast').delete(entry.n)", studio)
        self.assertIn("path=='/character-delete'", app)


if __name__ == "__main__":
    unittest.main()
