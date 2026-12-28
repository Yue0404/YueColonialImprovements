"""本机美术定义生成器的离线回归测试。"""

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
    ET.ElementTree(root).write(base / "ArtDefs" / "Improvements.artdef", encoding="utf-8")
    dep = ET.Element("AssetObjects..GameDependencyData")
    identity = ET.SubElement(dep, "ID")
    ET.SubElement(identity, "name", text="Civ6")
    ET.SubElement(identity, "id", text="original")
    systems = ET.SubElement(dep, "SystemDependencies")
    for name in ("Landmarks", "Water", "Camera", "IconManager"):
        system = ET.SubElement(systems, "Element")
        ET.SubElement(system, "ConsumerName", text=name)
        paths = ET.SubElement(system, "ArtDefDependencyPaths")
        ET.SubElement(paths, "Element", text="Original.artdef")
        libs = ET.SubElement(system, "LibraryDependencies")
        ET.SubElement(libs, "Element", text="SkyBoxTexture")
        ET.SubElement(system, "LoadsLibraries").text = "true"
    ET.SubElement(dep, "ArtDefDependencies")
    libraries = ET.SubElement(dep, "LibraryDependencies")
    for name in ("Landmark", "CameraAnimation"):
        item = ET.SubElement(libraries, "Element")
        ET.SubElement(item, "LibraryName", text=name)
        ET.SubElement(item, "PackageDependencies")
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

    def test_improvements_and_special_cases(self):
        root = ET.fromstring(art.render(self.base)["ArtDefs/Improvements.artdef"])
        collection = art.named_collection(art.required(root, "m_RootCollections"), "Improvement")
        entries = collection.findall("Element")
        self.assertEqual(
            [art.required(e, "m_Name").get("text") for e in entries],
            ["IMPROVEMENT_YFRE_" + k for k in art.KINDS],
        )
        for entry in entries:
            name = art.required(entry, "m_Name").get("text")
            children = art.required(entry, "m_ChildCollections")
            if name.endswith(("OIL_WELL", "OFFSHORE_OIL_RIG")):
                strategic = art.named_collection(children, "StrategicView")
                self.assertTrue(all(
                    art.required(e, "m_Fields/m_Values/Element/m_CollectionIsLocked").text == "false"
                    for e in strategic.findall("Element")
                ))
                landmark = art.named_collection(children, "Landmark")
                self.assertEqual(art.required(landmark, "Element/m_Name").get("text"), "Landmark1")
            if name.endswith("FISHING_BOATS"):
                self.assertEqual(art.named_collection(children, "Audio").findall("Element"), [])

    def test_dependency_references(self):
        root = ET.fromstring(art.render(self.base)["YFRE.dep"])
        self.assertEqual(art.required(root, "ID/id").get("text"), art.MOD_ID)
        self.assertEqual(
            art.required(root, "ArtDefDependencies/Element/ArtDefPath").get("text"),
            "Improvements.artdef",
        )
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
        self.assertEqual(art.required(systems["Camera"], "LoadsLibraries").text, "false")
        self.assertEqual(len(art.required(root, "LibraryDependencies")), 1)

    def test_refuses_overwrite_before_writing_any_file(self):
        output = self.root / "output"
        output.mkdir()
        existing = output / "YFRE.dep"
        existing.write_text("保留", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            art.write_files(output, self.base, art.render(self.base))
        self.assertEqual(existing.read_text(encoding="utf-8"), "保留")
        self.assertFalse((output / "ArtDefs" / "Improvements.artdef").exists())

    def test_check_and_repeated_generation(self):
        files = art.render(self.base)
        one, two = self.root / "one", self.root / "two"
        art.write_files(one, self.base, files)
        art.write_files(two, self.base, files)
        for name in files:
            self.assertEqual((one / name).read_bytes(), (two / name).read_bytes())
        self.assertTrue(art.check_files(one, files))
        (one / "YFRE.dep").write_text("<different/>", encoding="utf-8")
        self.assertFalse(art.check_files(one, files))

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
        self.assertEqual(len(files), 2)
        for data in files.values():
            ET.fromstring(data)


if __name__ == "__main__":
    unittest.main()
