"""在内存数据库执行完整设施 SQL，验证资源过滤和百科入口。"""
from pathlib import Path
import sqlite3
import unittest


SQL = Path(__file__).resolve().parents[1] / "YueColonialImprovements" / "Yue_CI.sql"
KINDS = (
    "MINE", "PASTURE", "OIL_WELL", "OFFSHORE_OIL_RIG", "FARM",
    "FISHING_BOATS", "PLANTATION", "CAMP", "QUARRY",
)

SCHEMA = """
CREATE TABLE Types (Type TEXT PRIMARY KEY, Kind TEXT);
CREATE TABLE Improvements (
    ImprovementType TEXT PRIMARY KEY, Name TEXT, Description TEXT, Icon TEXT,
    Buildable INTEGER, CanBuildOutsideTerritory INTEGER, Housing INTEGER,
    EnforceTerrain INTEGER, Appeal INTEGER
);
CREATE TABLE Resources (ResourceType TEXT PRIMARY KEY, ResourceClassType TEXT);
CREATE TABLE Improvement_ValidResources (
    ImprovementType TEXT, ResourceType TEXT, MustRemoveFeature INTEGER,
    PRIMARY KEY (ImprovementType, ResourceType)
);
CREATE TABLE Improvement_ValidBuildUnits (
    ImprovementType TEXT, UnitType TEXT, ConsumesCharge INTEGER, ValidRepairOnly INTEGER,
    PRIMARY KEY (ImprovementType, UnitType)
);
CREATE TABLE CivilopediaPageExcludes (
    SectionId TEXT, PageId TEXT, PRIMARY KEY (SectionId, PageId)
);
CREATE TABLE DynamicModifiers (ModifierType TEXT, CollectionType TEXT, EffectType TEXT);
CREATE TABLE Requirements (RequirementId TEXT, RequirementType TEXT);
CREATE TABLE RequirementArguments (RequirementId TEXT, Name TEXT, Value TEXT);
CREATE TABLE RequirementSets (RequirementSetId TEXT, RequirementSetType TEXT);
CREATE TABLE RequirementSetRequirements (RequirementSetId TEXT, RequirementId TEXT);
CREATE TABLE Modifiers (ModifierId TEXT, ModifierType TEXT, SubjectRequirementSetId TEXT);
CREATE TABLE ModifierArguments (ModifierId TEXT, Name TEXT, Value TEXT);
"""


class ImprovementSqlTests(unittest.TestCase):
    def database(self, farm_resource=False):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        db.executemany(
            "INSERT INTO Improvements VALUES (?, '名称', '描述', '图标', 0, 0, 3, 1, 2)",
            [("IMPROVEMENT_" + kind,) for kind in KINDS] + [("IMPROVEMENT_OTHER",)],
        )
        db.executemany(
            "INSERT INTO Resources VALUES (?, ?)",
            [("RESOURCE_LUXURY", "RESOURCECLASS_LUXURY"),
             ("RESOURCE_STRATEGIC", "RESOURCECLASS_STRATEGIC"),
             ("RESOURCE_BONUS", "RESOURCECLASS_BONUS")],
        )
        for kind in KINDS:
            improvement = "IMPROVEMENT_" + kind
            db.execute("INSERT INTO Improvement_ValidResources VALUES (?, 'RESOURCE_BONUS', 0)", (improvement,))
            if kind != "FARM" or farm_resource:
                resource = "RESOURCE_LUXURY" if kind != "OIL_WELL" else "RESOURCE_STRATEGIC"
                db.execute("INSERT INTO Improvement_ValidResources VALUES (?, ?, 1)", (improvement, resource))
            db.execute("INSERT INTO Improvement_ValidBuildUnits VALUES (?, 'UNIT_BUILDER', 1, 0)", (improvement,))
            db.execute("INSERT INTO Improvement_ValidBuildUnits VALUES (?, 'UNIT_ENGINEER', 0, 1)", (improvement,))
        db.executescript(SQL.read_text(encoding="utf-8"))
        return db

    def test_facilities_and_resource_filters(self):
        db = self.database(farm_resource=True)
        for kind in KINDS:
            with self.subTest(kind=kind):
                name = "IMPROVEMENT_Yue_CI_" + kind
                self.assertEqual(db.execute(
                    "SELECT Kind FROM Types WHERE Type=?", (name,)
                ).fetchone(), ("KIND_IMPROVEMENT",))
                self.assertEqual(db.execute(
                    "SELECT Buildable, CanBuildOutsideTerritory, Housing, EnforceTerrain, Appeal FROM Improvements WHERE ImprovementType=?",
                    (name,),
                ).fetchone(), (1, 1, 0, 0, 2))
                expected = "RESOURCE_STRATEGIC" if kind == "OIL_WELL" else "RESOURCE_LUXURY"
                self.assertEqual(db.execute(
                    "SELECT ResourceType, MustRemoveFeature FROM Improvement_ValidResources WHERE ImprovementType=?",
                    (name,),
                ).fetchall(), [(expected, 1)])
                self.assertCountEqual(db.execute(
                    "SELECT UnitType, ConsumesCharge, ValidRepairOnly FROM Improvement_ValidBuildUnits WHERE ImprovementType=?",
                    (name,),
                ).fetchall(), [("UNIT_BUILDER", 1, 0), ("UNIT_ENGINEER", 0, 1)])
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM Types WHERE Type LIKE 'IMPROVEMENT_Yue_CI_%'"
        ).fetchone(), (9,))
        self.assertEqual(db.execute("SELECT * FROM CivilopediaPageExcludes").fetchall(), [])

    def test_farm_visibility_without_and_with_matching_resource(self):
        for matching in (False, True):
            with self.subTest(matching=matching):
                db = self.database(farm_resource=matching)
                farm = "IMPROVEMENT_Yue_CI_FARM"
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM Improvements WHERE ImprovementType=?", (farm,)
                ).fetchone())
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM Improvement_ValidBuildUnits WHERE ImprovementType=?", (farm,)
                ).fetchone(), (2 if matching else 0,))
                self.assertEqual(db.execute(
                    "SELECT 1 FROM CivilopediaPageExcludes WHERE SectionId='IMPROVEMENTS' AND PageId=?", (farm,)
                ).fetchone() is None, matching)

    def test_no_global_occupation_definitions(self):
        db = self.database()
        for table in ("DynamicModifiers", "Requirements", "RequirementArguments",
                      "RequirementSets", "RequirementSetRequirements", "Modifiers", "ModifierArguments"):
            with self.subTest(table=table):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone(), (0,))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM Types WHERE Kind='KIND_MODIFIER'").fetchone(), (0,))


if __name__ == "__main__":
    unittest.main()