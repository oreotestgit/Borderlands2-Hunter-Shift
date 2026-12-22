"""
The Vault Hunters and becoming one of them on the spot: the game's own class switch, which starts the character over at
a spawn point with nothing, wrapped in "take a snapshot, switch, put everything back". Game thread only.
"""

from __future__ import annotations

from typing import Any, NamedTuple

import unrealsdk
from unrealsdk.hooks import Block, Type, add_hook, remove_hook

from . import engine as c

# Not in the middle of a switch: the gear handed back isn't loot (challenge progress), and a character that's still empty
# must never be saved. And the game's own reading of the last save on every new body: with the save's class it hands out all
# the gear a second time, with another one it takes a new save slot.
HELD = ("WillowGame.WillowPlayerController:LoadCachedSaveGame",
        "WillowGame.WillowPlayerStats:IncrementIntStat", "WillowGame.WillowPlayerController:SaveGame",
        "WillowGame.WillowSaveGameManager:SaveGame")
HOLD = "hunter_shift_hold"
KEEP = 0x4000  # RF_Standalone: not garbage collected


class Hunter(NamedTuple):
    key: str
    name: str
    cls: str       # PlayerClassDefinition


HUNTERS: dict[str, Hunter] = {h.key: h for h in (
    Hunter("maya", "Maya", "GD_Siren.Character.CharClass_Siren"),
    Hunter("salvador", "Salvador", "GD_Mercenary.Character.CharClass_Mercenary"),
    Hunter("zero", "Zer0", "GD_Assassin.Character.CharClass_Assassin"),
    Hunter("axton", "Axton", "GD_Soldier.Character.CharClass_Soldier"),
    Hunter("gaige", "Gaige", "GD_Tulip_Mechromancer.Character.CharClass_Mechromancer"),
    Hunter("krieg", "Krieg", "GD_Lilac_PlayerClass.Character.CharClass_LilacPlayerClass"),
)}


def find(cls: str, path: str) -> Any:
    try:
        return unrealsdk.find_object(cls, path)
    except ValueError:
        return None


def available() -> list[str]:
    """Who can be played right now (hunters whose DLC is missing aren't)."""
    return [h.key for h in HUNTERS.values() if find("PlayerClassDefinition", h.cls) is not None]


def who(pc: Any) -> str:
    """The hunter being played ('' if it's none of these)."""
    path = pc.PlayerClass._path_name().lower() if pc is not None and pc.PlayerClass is not None else ""
    return next((h.key for h in HUNTERS.values() if h.cls.lower() == path), "")


def ensure(key: str) -> Any:
    """That hunter's class, with the body and skills in memory. They only stay there while something uses them."""
    h = HUNTERS[key]
    cls = find("PlayerClassDefinition", h.cls)
    if cls is None:
        raise RuntimeError(f"{h.name} isn't in the game")
    if find("WillowPlayerPawn", cls.PawnArchetypePath) is None or find("SkillTreeDefinition", cls.SkillTreePath) is None:
        unrealsdk.load_package(str(cls.PawnArchetypePath).split(".")[0] + "_SF")
    if find("WillowPlayerPawn", cls.PawnArchetypePath) is None or find("SkillTreeDefinition", cls.SkillTreePath) is None:
        raise RuntimeError(f"{h.name}'s body didn't load")
    return cls


def tree_of(cls: Any) -> Any:
    return find("SkillTreeDefinition", cls.SkillTreePath)


# ---------------------------------------------------------------- class mods: each hunter's own goes back on

def class_mod(pc: Any) -> int:
    """The equipped class mod's own number (0 = none)."""
    inv = pc.Pawn.InvManager.ItemChain if pc.Pawn is not None and pc.Pawn.InvManager is not None else None
    while inv is not None:
        if c.is_a(inv, "WillowClassMod"):
            return int(inv.DefinitionData.UniqueId)
        inv = inv.Inventory
    return 0


def wear_class_mod(pc: Any, unique: int) -> None:
    if not unique or class_mod(pc):
        return
    for item in pc.Pawn.InvManager.Backpack:
        if c.is_a(item, "WillowClassMod") and int(item.DefinitionData.UniqueId) == unique:
            pc.Pawn.InvManager.ReadyBackpackInventory(item, 0)
            return


# ---------------------------------------------------------------- the switch

def _count(pawn: Any) -> int:
    """Everything the character has, worn or not."""
    im = pawn.InvManager
    n = len(im.Backpack)
    for first in (im.InventoryChain, im.ItemChain):
        while first is not None:
            n += 1
            first = first.Inventory
    return n


def become(pc: Any, key: str, real: dict[str, Any] | None = None) -> None:
    """
    The character is this hunter from now on: same spot, level, guns, ammo, shield and money. No skills (all points
    unspent), unless real has some: {"skills": [[path, grade]], "customs": [5 paths]}.
    """
    cls = ensure(key)
    old = pc.Pawn
    if old is None or old.InvManager is None:
        raise RuntimeError("no character")
    spot, facing = c.vec(old.Location.X, old.Location.Y, old.Location.Z), (pc.Rotation.Pitch, pc.Rotation.Yaw)
    health = old.GetHealth() / max(old.GetMaxHealth(), 1.0)
    save = pc.GeneratePlayerSaveGame()
    if save is None:
        raise RuntimeError("no snapshot of the character")
    had = _count(old)
    guns, items = len(save.WeaponData), len(save.ItemData)
    save.PlayerClassDefinition = cls
    if real is None:
        save.SkillData.clear()
        save.AppliedCustomizations = (None,) * 5   # the game picks the hunter's own head and skin
    else:
        save.SkillData = [unrealsdk.make_struct("SkillSaveGameData", SkillDefinition=s, Grade=grade)
                          for s, grade in ((find("SkillDefinition", p), g) for p, g in real["skills"]) if s is not None]
        save.AppliedCustomizations = tuple(find("CustomizationDefinition", p) if p else None for p in real["customs"])
    slot = int(save.SaveGameId)
    for func in HELD:
        add_hook(func, Type.PRE, HOLD, lambda *_: Block)
    try:
        pc.ServerSwitchPlayerClass(cls)
        pawn = pc.Pawn
        if pawn is None or pawn == old or pc.PlayerClass != cls:
            raise RuntimeError(f"the game didn't switch to {HUNTERS[key].name}")
        # the same steps the game takes when it loads a save, without missions, challenges and the bank: those never left.
        # All of them whatever happens in one: the next save must not be written without the gear.
        steps = [pc.ApplyPlayerUIPreferencesData, pc.ApplyPlayerSaveGameData,
                 *((pc.ApplyPlayerCustomizationData, pc.ApplySkillSaveGameData) if real is not None else ()),
                 pc.LoadBlackMarketUpgrades, pc.ApplyItemSaveGameData, pc.ApplyResourceSaveGameData,
                 pc.ApplyInventorySlotSaveGameData, pc.ApplyInventorySaveGameData]
        for step in steps:
            try:
                step(save)
            except Exception as exc:  # noqa: BLE001
                unrealsdk.logging.error(f"[Hunter Shift] hunter shift, a step failed: {exc!r}")
    finally:
        for func in HELD:
            remove_hook(func, Type.PRE, HOLD)
        if slot >= 0:
            pc.BuildSaveGameNameFromId(slot)
    pawn.Location = spot
    pc.Rotation.Pitch, pc.Rotation.Yaw = facing
    pawn.SetHealth(max(1.0, health * pawn.GetMaxHealth()))
    now = _count(pawn)
    log = unrealsdk.logging.info if now == had else unrealsdk.logging.error
    log(f"[Hunter Shift] hunter shift: {HUNTERS[key].name}, {guns} guns and {items} items in the snapshot, {had} before, {now} after")
