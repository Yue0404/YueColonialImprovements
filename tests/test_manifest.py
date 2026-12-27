"""模组清单与诊断依赖的离线检查。"""
from collections import Counter
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

MOD = Path(__file__).resolve().parents[1] / "YunaForeignResources"


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.root = ET.parse(MOD / "YunaForeignResources.modinfo").getroot()

    def test_action_ids_unique(self):
        ids = [action.get("id") for action in self.root.find("InGameActions")]
        self.assertNotIn(None, ids)
        self.assertEqual([k for k, n in Counter(ids).items() if n > 1], [])

    def test_import_files_registered_once(self):
        names = [f.text for action in self.root.findall("./InGameActions/ImportFiles")
                 for f in action.findall("File")]
        self.assertEqual([k for k, n in Counter(names).items() if n > 1], [])

    def test_files_list_unique_and_present(self):
        names = [f.text for f in self.root.findall("./Files/File")]
        self.assertEqual([k for k, n in Counter(names).items() if n > 1], [])
        for name in names:
            with self.subTest(name=name):
                self.assertTrue((MOD / name).is_file())
        for f in self.root.findall("./InGameActions/*/File"):
            with self.subTest(reference=f.text):
                self.assertIn(f.text, names)

    def test_trace_import_precedes_consumers(self):
        actions = list(self.root.find("InGameActions"))
        imported = [f.text for a in actions if a.tag == "ImportFiles" for f in a.findall("File")]
        trace = "YFRE_Trace.lua"
        self.assertEqual(imported.count(trace), 1)
        for name in ("YFRE_Rules.lua", "YFRE_UnitPanel.lua", "YFRE_PlotInfo.lua"):
            with self.subTest(name=name):
                self.assertIn(name, imported)
                self.assertLess(imported.index(trace), imported.index(name))
        trace_action = next(i for i, a in enumerate(actions)
                            if a.tag == "ImportFiles" and any(f.text == trace for f in a.findall("File")))
        gameplay_action = next(i for i, a in enumerate(actions) if a.tag == "AddGameplayScripts")
        self.assertLess(trace_action, gameplay_action)
