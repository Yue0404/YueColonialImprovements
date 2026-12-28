"""模组清单与诊断依赖的离线检查。"""
import ast
from collections import Counter
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "YueColonialImprovements"
GENERATED = ("Yue_CI.dep", "ArtDefs/Improvements.artdef", "ArtDefs/Farms.artdef")


def check_generated_pair(mod):
    """干净克隆可没有生成文件。出现时必须成对存在且内容可用。"""
    paths = [mod / name for name in GENERATED]
    for path in paths:
        if path.exists() and not path.is_file():
            raise AssertionError(f"生成路径不是文件 {path}")
    present = [path.is_file() for path in paths]
    if not any(present):
        return False
    if not all(present):
        raise AssertionError("三个生成文件必须同时存在")
    dep, art, farms = (ET.parse(path).getroot() for path in paths)
    if (dep.tag != "AssetObjects..GameDependencyData"
            or any(root.tag != "AssetObjects..ArtDefSet" for root in (art, farms))):
        raise AssertionError("生成文件的 XML 根节点不正确")
    references = [e.get("text") for e in dep.findall("ArtDefDependencies/Element/ArtDefPath")]
    if references != ["Improvements.artdef", "Farms.artdef"]:
        raise AssertionError("依赖文件缺少改良设施美术定义引用")
    names = [e.get("text") for e in art.findall(".//m_Name")]
    import sys
    sys.path.insert(0, str(ROOT))
    from tools.generate_art import KINDS
    for kind in KINDS:
        if "IMPROVEMENT_Yue_CI_" + kind not in names:
            raise AssertionError(f"缺少生成的改良设施 {kind}")
    farm_collection = next(
        (c for c in farms.findall("m_RootCollections/Element")
         if c.find("m_CollectionName") is not None
         and c.find("m_CollectionName").get("text") == "Farms"), None
    )
    if farm_collection is None:
        raise AssertionError("缺少农场集合")
    entries = farm_collection.findall("Element")
    names = [e.find("m_Name").get("text") for e in entries]
    if len(names) != 12 or len(set(names)) != len(names):
        raise AssertionError("农场条目必须为 12 个且名称唯一")
    for entry in entries:
        references = [e.find("m_ElementName").get("text")
                      for e in entry.findall(".//m_Values/Element")
                      if e.find("m_ParamName") is not None
                      and e.find("m_ParamName").get("text") == "Improvement"]
        if references != ["IMPROVEMENT_Yue_CI_FARM"]:
            raise AssertionError("农场未绑定殖民农场")
    return True


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.root = ET.parse(MOD / "Yue_CI.modinfo").getroot()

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
                if name not in GENERATED:
                    self.assertTrue((MOD / name).is_file())
        for f in self.root.findall("./InGameActions/*/File"):
            with self.subTest(reference=f.text):
                self.assertIn(f.text, names)

    def test_update_art_loads_dependency(self):
        actions = self.root.findall("./InGameActions/UpdateArt")
        self.assertEqual(len(actions), 1)
        self.assertEqual([f.text for f in actions[0].findall("File")], ["Yue_CI.dep"])
        self.assertIn("Yue_CI.dep", [f.text for f in self.root.findall("./Files/File")])
        self.assertIsNotNone(self.root.get("id"))

    def test_generator_source_and_generated_pair(self):
        source = ROOT / "tools" / "generate_art.py"
        ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        self.assertIn("Yue_CI.dep", [f.text for f in self.root.findall("./Files/File")])
        check_generated_pair(MOD)

    def test_generated_pair_requires_both_files(self):
        # 测试专用目录随测试结束自动清理，不依赖游戏路径。
        with tempfile.TemporaryDirectory(prefix=".manifest-test-", dir=ROOT) as tmp:
            mod = Path(tmp)
            self.assertFalse(check_generated_pair(mod))
            (mod / "Yue_CI.dep").write_text("<invalid/>", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "同时存在"):
                check_generated_pair(mod)
            (mod / "ArtDefs").mkdir()
            (mod / "ArtDefs/Improvements.artdef").write_text("<invalid/>", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "同时存在"):
                check_generated_pair(mod)
            (mod / "ArtDefs/Farms.artdef").write_text("<invalid/>", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "根节点"):
                check_generated_pair(mod)

    def test_trace_import_precedes_consumers(self):
        actions = list(self.root.find("InGameActions"))
        imported = [f.text for a in actions if a.tag == "ImportFiles" for f in a.findall("File")]
        trace = "Yue_CI_Trace.lua"
        self.assertEqual(imported.count(trace), 1)
        for name in ("Yue_CI_Rules.lua", "Yue_CI_UnitPanel.lua", "Yue_CI_PlotInfo.lua"):
            with self.subTest(name=name):
                self.assertIn(name, imported)
                self.assertLess(imported.index(trace), imported.index(name))
        trace_action = next(i for i, a in enumerate(actions)
                            if a.tag == "ImportFiles" and any(f.text == trace for f in a.findall("File")))
        gameplay_action = next(i for i, a in enumerate(actions) if a.tag == "AddGameplayScripts")
        self.assertLess(trace_action, gameplay_action)
