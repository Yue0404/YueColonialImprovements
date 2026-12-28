"""本机美术定义生成器的离线回归测试。"""

from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import generate_art as art


def fixture(base: Path) -> None:
    """创建只含测试所需字段的输入。"""
    (base / "ArtDefs").mkdir(parents=True)
    root = ET.Element("AssetObjects..ArtDefSet")
    collections = ET.SubElement(root, "m_RootCollections")
    collection = ET.SubElement(collections, "Element")
    ET.SubElement(collection, "m_CollectionName", text="Improvement")
    for kind in (*art.KINDS, "EXTRA"):
        entry = ET.SubElement(collection, "Element")
        ET.SubElement(entry, "m_Name", text="IMPROVEMENT_" + kind)
        children = ET.SubElement(entry, "m_ChildCollections")
        for label, count in (("Audio", 1), ("StrategicView", 2), ("Landmark", 1)):
            group = ET.SubElement(children, "Element")
            ET.SubElement(group, "m_CollectionName", text=label)
            for i in range(count):
                child = ET.SubElement(group, "Element")
                ET.SubElement(child, "m_Name", text=f"{label}{i}")
                values = ET.SubElement(ET.SubElement(child, "m_Fields"), "m_Values")
                value = ET.SubElement(values, "Element")
                ET.SubElement(value, "m_CollectionIsLocked").text = "true"
                ET.SubElement(value, "m_TestSource", text=kind)
    ET.ElementTree(root).write(base / "ArtDefs" / "Improvements.artdef", encoding="utf-8")
    farms = ET.Element("AssetObjects..ArtDefSet")
    ET.SubElement(farms, "m_TemplateName", text="Farms")
    collections = ET.SubElement(farms, "m_RootCollections")
    collection = ET.SubElement(collections, "Element")
    ET.SubElement(collection, "m_CollectionName", text="Farms")
    variants = [(f"LM_FARM_{i}", "IMPROVEMENT_FARM") for i in range(12)]
    variants.append(("LM_TERRACE", "IMPROVEMENT_TERRACE_FARM"))
    for name, improvement in variants:
        entry = ET.SubElement(collection, "Element")
        ET.SubElement(entry, "m_Name", text=name)
        values = ET.SubElement(ET.SubElement(entry, "m_Fields"), "m_Values")
        value = ET.SubElement(values, "Element", {"class": "AssetObjects..ArtDefReferenceValue"})
        ET.SubElement(value, "m_ElementName", text=improvement)
        ET.SubElement(value, "m_ArtDefPath", text="Improvements.artdef")
        ET.SubElement(value, "m_ParamName", text="Improvement")
    plots = ET.SubElement(collections, "Element")
    ET.SubElement(plots, "m_CollectionName", text="PlotSets")
    ET.SubElement(plots, "Element")
    ET.ElementTree(farms).write(base / "ArtDefs" / "Farms.artdef", encoding="utf-8")

    dep = ET.Element("AssetObjects..GameDependencyData")
    identity = ET.SubElement(dep, "ID")
    ET.SubElement(identity, "name", text="Civ6")
    ET.SubElement(identity, "id", text="original")
    systems = ET.SubElement(dep, "SystemDependencies")
    for name in ("Landmarks", "Farms", "Water", "Camera", "IconManager"):
        system = ET.SubElement(systems, "Element")
        ET.SubElement(system, "ConsumerName", text=name)
        paths = ET.SubElement(system, "ArtDefDependencyPaths")
        ET.SubElement(paths, "Element", text="Original.artdef")
        libs = ET.SubElement(system, "LibraryDependencies")
        ET.SubElement(libs, "Element", text="SkyBoxTexture")
        ET.SubElement(system, "LoadsLibraries").text = "true"
    ET.SubElement(dep, "ArtDefDependencies")
    libraries = ET.SubElement(dep, "LibraryDependencies")
    for name in ("Landmark", "CameraAnimation", "TileBase"):
        item = ET.SubElement(libraries, "Element")
        ET.SubElement(item, "LibraryName", text=name)
        packages = ET.SubElement(item, "PackageDependencies")
        if name == "TileBase":
            ET.SubElement(packages, "Element", text="landmarks/tilebases.blp")
    ET.ElementTree(dep).write(base / "Civ6.dep", encoding="utf-8")


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        # 临时目录位于项目内，测试结束自动清理。
        self.temp = tempfile.TemporaryDirectory(
            prefix=".art-test-", dir=Path(__file__).resolve().parents[1]
        )
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.base = self.root / "Base"
        fixture(self.base)

    def test_deterministic_and_input_unchanged(self):
        source = self.base / "ArtDefs" / "Improvements.artdef"
        before = source.read_bytes()
        self.assertEqual(art.render(self.base), art.render(self.base))
        self.assertEqual(before, source.read_bytes())

    def test_all_improvements_preserve_official_children(self):
        # 九种设施的全部子项均从对应官方定义复制，只有根名称改变。
        expected_kinds = (
            "MINE", "PASTURE", "OIL_WELL", "OFFSHORE_OIL_RIG", "FARM",
            "FISHING_BOATS", "PLANTATION", "CAMP", "QUARRY",
        )
        self.assertEqual(tuple(art.KINDS), expected_kinds)
        original = ET.parse(self.base / "ArtDefs" / "Improvements.artdef").getroot()
        generated = ET.fromstring(art.render(self.base)["ArtDefs/Improvements.artdef"])
        def entries(root):
            collection = art.named_collection(art.required(root, "m_RootCollections"), "Improvement")
            return collection.findall("Element")
        source = {art.required(e, "m_Name").get("text"): e for e in entries(original)}
        result = entries(generated)
        self.assertEqual(len(result), len(expected_kinds))
        for kind, actual in zip(expected_kinds, result):
            with self.subTest(kind=kind):
                expected = deepcopy(source["IMPROVEMENT_" + kind])
                art.required(expected, "m_Name").set("text", "IMPROVEMENT_Yue_CI_" + kind)
                self.assertEqual(art.structure(actual), art.structure(expected))

    def test_farms_preserve_only_official_farm_entries(self):
        # 农场按原有时代和地貌分别定义，只改变名称与改良设施引用。
        original = ET.parse(self.base / "ArtDefs" / "Farms.artdef").getroot()
        generated = ET.fromstring(art.render(self.base)["ArtDefs/Farms.artdef"])
        source = art.named_collection(art.required(original, "m_RootCollections"), "Farms")
        result = art.named_collection(art.required(generated, "m_RootCollections"), "Farms")
        entries = result.findall("Element")
        self.assertEqual(len(entries), 12)
        names = [art.required(e, "m_Name").get("text") for e in entries]
        self.assertEqual(len(names), len(set(names)))
        for actual, old in zip(entries, source.findall("Element")[:12], strict=True):
            expected = deepcopy(old)
            name = art.required(expected, "m_Name")
            name.set("text", "Yue_CI_" + name.get("text"))
            ref = art.required(expected, "m_Fields/m_Values/Element/m_ElementName")
            ref.set("text", "IMPROVEMENT_Yue_CI_FARM")
            self.assertEqual(art.structure(actual), art.structure(expected))
        plots = art.named_collection(art.required(generated, "m_RootCollections"), "PlotSets")
        self.assertEqual(plots.findall("Element"), [])

    def test_generator_public_functions(self):
        # 直接调用两个生成入口，验证与 render 的输出一致。
        files = art.render(self.base)
        self.assertEqual(art.structure(art.make_artdef(self.base)),
                         art.structure(ET.fromstring(files["ArtDefs/Improvements.artdef"])))
        self.assertEqual(art.structure(art.make_farms(self.base)),
                         art.structure(ET.fromstring(files["ArtDefs/Farms.artdef"])))
        self.assertEqual(art.structure(art.make_dep(self.base)),
                         art.structure(ET.fromstring(files["Yue_CI.dep"])))

    def test_dependency_references(self):
        root = ET.fromstring(art.render(self.base)["Yue_CI.dep"])
        self.assertEqual(art.required(root, "ID/id").get("text"), art.MOD_ID)
        self.assertEqual(art.required(root, "ID/name").get("text"), "YueColonialImprovements")
        paths = [art.required(e, "ArtDefPath").get("text")
                 for e in art.required(root, "ArtDefDependencies")]
        self.assertEqual(paths, ["Improvements.artdef", "Farms.artdef"])
        systems = {
            art.required(e, "ConsumerName").get("text"): e
            for e in art.required(root, "SystemDependencies")
        }
        self.assertNotIn("IconManager", systems)
        self.assertIn("ScreenWashEffects", systems)
        self.assertEqual(
            art.required(systems["Landmarks"], "ArtDefDependencyPaths/Element").get("text"),
            "Improvements.artdef",
        )
        # 农场消费者必须同时读取农场和改良设施定义。
        self.assertEqual(
            [e.get("text") for e in art.required(systems["Farms"], "ArtDefDependencyPaths")],
            ["Farms.artdef", "Improvements.artdef"],
        )
        self.assertEqual(art.required(systems["Camera"], "LoadsLibraries").text, "false")
        libraries = {
            art.required(e, "LibraryName").get("text"): e
            for e in art.required(root, "LibraryDependencies")
        }
        self.assertEqual(set(libraries), {"Landmark", "TileBase"})
        # 游戏基础包存在于原始依赖中，模组不携带该包，生成时不得声明本地包。
        self.assertEqual(len(art.required(libraries["TileBase"], "PackageDependencies")), 0)
        original = ET.parse(self.base / "Civ6.dep").getroot()
        original_tilebase = next(
            e for e in art.required(original, "LibraryDependencies")
            if art.required(e, "LibraryName").get("text") == "TileBase"
        )
        self.assertEqual(
            art.required(original_tilebase, "PackageDependencies/Element").get("text"),
            "landmarks/tilebases.blp",
        )

    def test_refuses_overwrite_before_writing_any_file(self):
        output = self.root / "output"
        output.mkdir()
        existing = output / "Yue_CI.dep"
        existing.write_text("保留", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            art.write_files(output, self.base, art.render(self.base))
        self.assertEqual(existing.read_text(encoding="utf-8"), "保留")
        self.assertFalse((output / "ArtDefs" / "Improvements.artdef").exists())

    def test_check_and_repeated_generation(self):
        files = art.render(self.base)
        self.assertEqual(set(files), {"Yue_CI.dep", "ArtDefs/Improvements.artdef", "ArtDefs/Farms.artdef"})
        one, two = self.root / "one", self.root / "two"
        art.write_files(one, self.base, files)
        art.write_files(two, self.base, files)
        for name in files:
            self.assertEqual((one / name).read_bytes(), (two / name).read_bytes())
        self.assertTrue(art.check_files(one, files))
        (one / "ArtDefs/Farms.artdef").write_text("<different/>", encoding="utf-8")
        self.assertFalse(art.check_files(one, files))
        (two / "Yue_CI.dep").write_text("<different/>", encoding="utf-8")
        self.assertFalse(art.check_files(two, files))

    def test_rejects_output_inside_base(self):
        with self.assertRaises(ValueError):
            art.write_files(self.base / "generated", self.base, art.render(self.base))

    def test_missing_input_entry_fails(self):
        path = self.base / "ArtDefs" / "Improvements.artdef"
        tree = ET.parse(path)
        collection = art.named_collection(art.required(tree.getroot(), "m_RootCollections"), "Improvement")
        collection.remove(collection.findall("Element")[0])
        tree.write(path, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "IMPROVEMENT_MINE"):
            art.render(self.base)

    def test_cli_check_is_read_only(self):
        output = self.root / "missing"
        command = [sys.executable, "-B", str(Path(art.__file__)),
                   "--base", str(self.base), "--output", str(output), "--check"]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(output.exists())


@unittest.skipUnless(os.environ.get("CIV6_BASE"), "未设置本机游戏 Base 路径")
class InstalledGameTests(unittest.TestCase):
    def test_installed_game_renders_without_writes(self):
        base = Path(os.environ["CIV6_BASE"])
        files = art.render(base)
        self.assertEqual(files, art.render(base))
        self.assertEqual(len(files), 3)
        for data in files.values():
            ET.fromstring(data)
        original_farms = ET.parse(base / "ArtDefs" / "Farms.artdef").getroot()
        generated_farms = ET.fromstring(files["ArtDefs/Farms.artdef"])
        def farm_entries(root):
            return art.named_collection(art.required(root, "m_RootCollections"), "Farms").findall("Element")
        def improvement(entry):
            return next(v for v in entry.findall("m_Fields/m_Values/Element")
                        if v.find("m_ParamName") is not None
                        and v.find("m_ParamName").get("text") == "Improvement")
        originals = [e for e in farm_entries(original_farms)
                     if art.required(improvement(e), "m_ElementName").get("text") == "IMPROVEMENT_FARM"]
        generated = farm_entries(generated_farms)
        self.assertEqual(len(originals), 12)
        for source_farm, actual_farm in zip(originals, generated, strict=True):
            expected = deepcopy(source_farm)
            name = art.required(expected, "m_Name")
            name.set("text", "Yue_CI_" + name.get("text"))
            art.required(improvement(expected), "m_ElementName").set("text", "IMPROVEMENT_Yue_CI_FARM")
            self.assertEqual(art.structure(actual_farm), art.structure(expected))
        original = ET.parse(base / "ArtDefs" / "Improvements.artdef").getroot()
        generated = ET.fromstring(files["ArtDefs/Improvements.artdef"])
        def entries(root):
            return art.named_collection(art.required(root, "m_RootCollections"), "Improvement").findall("Element")
        source = {art.required(e, "m_Name").get("text"): e for e in entries(original)}
        for kind, actual in zip(art.KINDS, entries(generated), strict=True):
            with self.subTest(kind=kind):
                expected = deepcopy(source["IMPROVEMENT_" + kind])
                art.required(expected, "m_Name").set("text", "IMPROVEMENT_Yue_CI_" + kind)
                self.assertEqual(art.structure(actual), art.structure(expected))


if __name__ == "__main__":
    unittest.main()
