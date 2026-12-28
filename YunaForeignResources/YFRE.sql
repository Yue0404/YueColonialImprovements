-- 资源扩展加载完后，从九种普通设施读取当前规则。
CREATE TEMP TABLE YFRE_Source AS
SELECT * FROM Improvements WHERE ImprovementType IN (
    'IMPROVEMENT_MINE',
    'IMPROVEMENT_PASTURE',
    'IMPROVEMENT_OIL_WELL',
    'IMPROVEMENT_OFFSHORE_OIL_RIG',
    'IMPROVEMENT_FARM',
    'IMPROVEMENT_FISHING_BOATS',
    'IMPROVEMENT_PLANTATION',
    'IMPROVEMENT_CAMP',
    'IMPROVEMENT_QUARRY'
);

UPDATE YFRE_Source SET
  ImprovementType = replace(ImprovementType, 'IMPROVEMENT_', 'IMPROVEMENT_YFRE_'),
  Name = 'LOC_' || replace(ImprovementType, 'IMPROVEMENT_', 'IMPROVEMENT_YFRE_') || '_NAME',
  Description = 'LOC_YFRE_DESCRIPTION',
  Icon = 'ICON_' || replace(ImprovementType, 'IMPROVEMENT_', 'IMPROVEMENT_YFRE_'),
  Buildable = 1, CanBuildOutsideTerritory = 1, Housing = 0, EnforceTerrain = 0;

INSERT INTO Types (Type, Kind) SELECT ImprovementType, 'KIND_IMPROVEMENT' FROM YFRE_Source;
INSERT INTO Improvements SELECT * FROM YFRE_Source;

-- 只允许资源匹配，避免丘陵、平地和泛滥平原本身提供建造资格。海陆由 Domain 限制。
INSERT INTO Improvement_ValidResources (ImprovementType, ResourceType, MustRemoveFeature)
SELECT s.ImprovementType, v.ResourceType, v.MustRemoveFeature
FROM YFRE_Source s JOIN Improvement_ValidResources v
  ON v.ImprovementType = replace(s.ImprovementType,'IMPROVEMENT_YFRE_','IMPROVEMENT_')
JOIN Resources r ON r.ResourceType = v.ResourceType
WHERE r.ResourceClassType IN ('RESOURCECLASS_LUXURY','RESOURCECLASS_STRATEGIC');

-- 没有适配资源时不注册建造入口（例如未启用藜麦时的殖民农场）。
INSERT INTO Improvement_ValidBuildUnits (ImprovementType, UnitType, ConsumesCharge, ValidRepairOnly)
SELECT s.ImprovementType, u.UnitType, u.ConsumesCharge, u.ValidRepairOnly
FROM YFRE_Source s JOIN Improvement_ValidBuildUnits u
  ON u.ImprovementType = replace(s.ImprovementType,'IMPROVEMENT_YFRE_','IMPROVEMENT_')
WHERE EXISTS (SELECT 1 FROM Improvement_ValidResources r WHERE r.ImprovementType=s.ImprovementType);
-- 无适配资源时同步隐藏百科条目，保留内部类型，旧存档仍能识别。
INSERT OR IGNORE INTO CivilopediaPageExcludes (SectionId,PageId)
SELECT 'IMPROVEMENTS','IMPROVEMENT_YFRE_FARM'
WHERE NOT EXISTS (SELECT 1 FROM Improvement_ValidResources
                  WHERE ImprovementType='IMPROVEMENT_YFRE_FARM');
DROP TABLE YFRE_Source;

-- 游戏逻辑环境可能没有界面的 IsOccupied 方法，用动态城市属性同步占领状态。
INSERT INTO Types (Type,Kind) VALUES ('MODIFIER_YFRE_OCCUPATION','KIND_MODIFIER');
INSERT INTO DynamicModifiers (ModifierType, CollectionType, EffectType)
VALUES ('MODIFIER_YFRE_OCCUPATION','COLLECTION_ALL_CITIES','EFFECT_ADJUST_CITY_PROPERTY');
INSERT INTO Requirements (RequirementId,RequirementType) VALUES ('YFRE_OCCUPIED','REQUIREMENT_CITY_OCCUPIED');
INSERT INTO RequirementArguments (RequirementId,Name,Value) VALUES ('YFRE_OCCUPIED','OnlyOwnersCity','0');
INSERT INTO RequirementSets (RequirementSetId,RequirementSetType) VALUES ('YFRE_OCCUPIED_SET','REQUIREMENTSET_TEST_ALL');
INSERT INTO RequirementSetRequirements (RequirementSetId,RequirementId) VALUES ('YFRE_OCCUPIED_SET','YFRE_OCCUPIED');
INSERT INTO Modifiers (ModifierId,ModifierType,SubjectRequirementSetId)
VALUES ('YFRE_OCCUPATION','MODIFIER_YFRE_OCCUPATION','YFRE_OCCUPIED_SET');
INSERT INTO ModifierArguments (ModifierId,Name,Value) VALUES
  ('YFRE_OCCUPATION','Key','YFRE_Occupied'), ('YFRE_OCCUPATION','Amount','1');
