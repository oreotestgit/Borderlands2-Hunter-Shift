"""
One page of random skills in the live skill tree: six rows out of the hunter's own three branches, each skill in the
row it always had. The class's own definitions are only changed for the moment the tree is built. Game thread only.
"""

from __future__ import annotations

import random
import time
from typing import Any

import unrealsdk
from unrealsdk import logging
from unrealsdk.hooks import Block, Type, add_hook, remove_hook
from unrealsdk.unreal import WeakPointer

from .hunters import HUNTERS, KEEP, find, tree_of

POST_RENDER = "WillowGame.WillowGameViewportClient:PostRender"
OURS = "HunterShift"
ROWS = (3, 3, 2, 3, 3, 2)   # skills per row
TIER_POINTS = 5

# These do nothing without a co-op partner
SOLO_USELESS = {"GD_Siren_Skills.Harmony.Res", "GD_Lilac_Skills_Mania.Skills.RedeemTheSoul"}
# These live off the stacks of another skill: drawn, they bring it along
_CHAOS = "GD_Tulip_Mechromancer_Skills.EmbraceChaos."
NEEDS = {_CHAOS + s: _CHAOS + "Anarchy" for s in ("SmallerLighterFaster", "PreshrunkCyberpunk", "Discord", "TypecastIconoclast",
                                                  "RationalAnarchist", "WithClaws")}
# Krieg's skills count on these: no cell on the screen, switched on by the game itself when the tree is built
HELPERS = {"krieg": (
    "GD_Lilac_Skills_Bloodlust.Skills._Bloodlust",
    "GD_Lilac_Skills_Hellborn.Skills.FireStatusDetector",
    "GD_Lilac_Skills_Hellborn.Skills.AppliedStatusEffectListener",
)}


def _skill(path: str) -> Any:
    return find("SkillDefinition", path)


def _own(pc: Any) -> tuple[Any, Any, list[Any]]:
    """The class's tree definition, its root and its own three branches."""
    d = tree_of(pc.PlayerClass)
    return d, d.Root, [b for b in d.Root.Children if b is not None and not b.Name.startswith(OURS)]


# ---------------------------------------------------------------- the draw

def roll(key: str, cls: Any) -> list[list[str]]:
    """A new random page for this hunter: six rows of skill paths. Every row has skills the hunter really has there."""
    helpers = HELPERS.get(key, ())
    pools: list[list[str]] = [[] for _ in ROWS]
    for b in tree_of(cls).Root.Children:
        for i, tier in enumerate(b.Tiers):
            for s in tier.Skills:
                p = s._path_name() if s is not None else ""
                if p and i < len(pools) and p not in helpers and p not in SOLO_USELESS and p not in pools[i]:
                    pools[i].append(p)
    page = [random.sample(pool, min(n, len(pool))) for pool, n in zip(pools, ROWS)]
    need = {NEEDS[p] for row in page for p in row if p in NEEDS}
    for p in need:
        i = next((i for i, pool in enumerate(pools) if p in pool), None)
        if i is not None and p not in page[i]:
            page[i][random.randrange(len(page[i]))] = p
    return page


# ---------------------------------------------------------------- our branch

_pins: list[str] = []   # what we keep in memory: "class|path"


def _pin(o: Any) -> None:
    if o is not None and not o.ObjectFlags & KEEP:
        o.ObjectFlags |= KEEP
        _pins.append(f"{o.Class.Name}|{o._path_name()}")


def release() -> None:
    """The last hunter's skills may leave memory again (six hunters at once is a lot for a 32-bit game)."""
    for p in _pins:
        cls, _, path = p.partition("|")
        o = find(cls, path)
        if o is not None:
            o.ObjectFlags &= ~KEEP
    _pins.clear()


def _make(cls: str, like: Any, name: str) -> Any:
    outer = like.Outer
    o = find(cls, f"{outer._path_name()}.{name}")
    if o is None:
        o = unrealsdk.construct_object(cls, outer, name, KEEP, like)
        _pins.append(f"{cls}|{o._path_name()}")
    else:
        _pin(o)
    return o


def _cells(n: int) -> list[bool]:
    return [[False, False, False], [False, True, False], [True, False, True], [True, True, True]][min(n, 3)]


def _empty(like: Any, side: str) -> Any:
    """A tree with nothing in it. The skill screen always asks for three and hangs on a missing one."""
    branch = _make("SkillTreeBranchDefinition", like, f"{OURS}_{side}")
    layout = _make("SkillTreeBranchLayoutDefinition", like.Layout, f"{OURS}_{side}_Layout")
    layout.Tiers = like.Layout.Tiers
    branch.Tiers = like.Tiers
    branch.Children.clear()
    branch.Layout = layout
    branch.BranchName = ""
    for i in range(len(branch.Tiers)):
        layout.Tiers[i].bCellIsOccupied = _cells(0)
        branch.Tiers[i].Skills.clear()
    return branch


def _branch(key: str, page: list[list[str]], like: Any) -> Any:
    branch = _make("SkillTreeBranchDefinition", like, OURS)
    layout = _make("SkillTreeBranchLayoutDefinition", like.Layout, OURS + "_Layout")
    layout.Tiers = like.Layout.Tiers
    branch.Tiers = like.Tiers
    branch.Children.clear()
    branch.Layout = layout
    branch.BranchName = HUNTERS[key].name
    below = need = 0
    for i in range(len(branch.Tiers)):
        here = [s for s in map(_skill, page[i] if i < len(page) else ()) if s is not None]
        for s in here:
            _pin(s)
        layout.Tiers[i].bCellIsOccupied = _cells(len(here))
        below += sum(s.MaxGrade for s in here)
        if i == len(ROWS) - 1:
            here += [s for s in map(_skill, HELPERS.get(key, ())) if s is not None]
        tier = branch.Tiers[i]
        tier.Skills = here
        # five points open the next row, less if this and the rows above can't hold that many
        step = min(TIER_POINTS, below - need) if i < len(ROWS) - 1 else 1
        tier.PointsToUnlockNextTier = step
        need += step
    return branch


# ---------------------------------------------------------------- the live tree

def is_applied(pc: Any) -> bool:
    t = pc.PlayerSkillTree if pc is not None else None
    if t is None or len(t.Branches) != 4:
        return False
    d = t.Branches[2].Definition
    return d is not None and d.Name.startswith(OURS)


def rows(pc: Any) -> dict[str, tuple[Any, int]]:
    return {r.Definition._path_name(): (r.Definition, int(r.Grade)) for r in pc.PlayerSkillTree.Skills if r.Definition is not None}


def action(pc: Any) -> str:
    """The class's action skill."""
    d = tree_of(pc.PlayerClass)
    root = d.Root if d is not None else None
    return "" if root is None else next((s._path_name() for t in root.Tiers for s in t.Skills if s is not None), "")


def grades(pc: Any) -> dict[str, int]:
    """{skill path: grade} of everything invested, without what comes free."""
    if pc is None or pc.PlayerSkillTree is None:
        return {}
    free = {p for ps in HELPERS.values() for p in ps}
    return {p: g for p, (_, g) in rows(pc).items() if g > 0 and p not in free}


def apply(pc: Any, key: str, page: list[list[str]], wanted: dict[str, int], health: float = 1.0) -> None:
    """The page on the character, with these grades, and this part of its health once the skills run."""
    d, root, own = _own(pc)
    for o in (d, root, *own, *(b.Layout for b in own), *(s for b in (root, *own) for t in b.Tiers for s in t.Skills)):
        _pin(o)   # nothing in the game holds on to a tree once it's built
    tree = pc.PlayerSkillTree
    branches = [_empty(own[0], "Left"), _branch(key, page, own[0]), _empty(own[0], "Right")]
    pc.GetSkillManager().DeactivateAllSkillTreeSkillsForPlayer(pc)
    try:
        root.Children = branches
        # Initialize appends: without this every branch would be in there twice. It also starts Krieg's helpers.
        tree.Branches.clear()
        tree.Tiers.clear()
        tree.Skills.clear()
        tree.bInitialized = False
        tree.Initialize(d)
    finally:
        root.Children = own
    for path, (skill, _) in rows(pc).items():
        if int(wanted.get(path, 0)) > 0:
            tree.SetSkillGrade(skill, min(int(wanted[path]), skill.MaxGrade))
    _wake_soon(pc, health)


def open_page(pc: Any) -> None:
    """The action skill's point: everything is locked without it."""
    from . import state

    path = action(pc)
    if path and state.total_points(pc) > 0 and not grades(pc).get(path):
        pc.PlayerSkillTree.SetSkillGrade(_skill(path), 1)


# Switching skills off (DeactivateAllSkillTreeSkillsForPlayer) only finishes on the game's next tick, and takes what was
# started since with it. So the invested skills are started a moment later, by a hook of our own.
WAKE_S = 0.4         # game time, after the last change
WAKE_AGAIN_S = 1.0   # a second look
WAKE = "hunter_shift_wake"
STARTED_BY_US = (0, 4)   # skill types CheckSkillActivation starts: passive, proficiency (kill skills etc. wait for a trigger)

_waking: dict[str, Any] = {}


def _wake_soon(pc: Any, health: float) -> None:
    _waking.update(pc=WeakPointer(pc), due=pc.WorldInfo.TimeSeconds + WAKE_S, left=2, tries=20, since=time.monotonic(), health=health)
    remove_hook(POST_RENDER, Type.POST, WAKE)
    add_hook(POST_RENDER, Type.POST, WAKE, _on_wake_frame)


def _on_wake_frame(*_: Any) -> None:
    try:
        pc = _waking["pc"]()
        if pc is None or pc.WorldInfo is None or pc.PlayerSkillTree is None:   # gone, or loading
            done = pc is None or time.monotonic() - _waking["since"] > 60
        else:
            now = pc.WorldInfo.TimeSeconds   # stands still while the game is paused, like the switching off does
            if _waking["due"] - 2 < now < _waking["due"]:
                return
            _waking["left"] -= wake(pc)
            part = _waking.pop("health", None)   # (maximum health is only right now that the skills run)
            if part is not None and pc.Pawn is not None and pc.Pawn.GetHealth() > 0:
                pc.Pawn.SetHealth(max(1.0, part * pc.Pawn.GetMaxHealth()))
            _waking["tries"] -= 1
            _waking["due"] = now + WAKE_AGAIN_S
            done = _waking["left"] <= 0 or _waking["tries"] <= 0
    except Exception as exc:  # noqa: BLE001
        logging.error(f"[Hunter Shift] shift skills not started: {exc!r}")
        done = True
    if done:
        remove_hook(POST_RENDER, Type.POST, WAKE)


def wake(pc: Any) -> bool:
    """
    Starts every invested passive that isn't running, the way the game does. False: some are still being switched off.
    Never call SkillEffectManager.ActivateSkill / DeactivateSkill from Python: a skill that (de)activates another one
    re-enters the function while the SDK has it marked native, and the game hangs for good.
    """
    want = {p: s for p, (s, g) in rows(pc).items() if g > 0 and int(s.SkillType) in STARTED_BY_US}
    running, ending = set(), set()
    for a in pc.GetSkillManager().ActiveSkills:
        path = a.Definition._path_name() if a.Definition is not None and a.SkillInstigator == pc else None
        if path in want:
            (running if int(a.SkillState) and not a.bWantsToDeactivate else ending).add(path)
    for path, skill in want.items():
        if path not in running and path not in ending:
            pc.CheckSkillActivation(skill)
    return not ending


# ---------------------------------------------------------------- the skill screen: one page in the middle

SCREEN = "WillowGame.SkillTreeGFxObject:"
HOOK = "hunter_shift_screen"
SKILLS = "_level0.skills"


def _on_tree(obj: Any, args: Any, _ret: Any, _func: Any) -> None:
    """The last of the three trees is in place: the empty ones go, and the arrows to them."""
    if args.TreeNum == 2:
        _hide(obj, "Tree1", "Tree3", "arrowLeft", "arrowRight")


def _hide(screen: Any, *clips: str) -> None:
    if screen.Movie is not None and is_applied(screen.WPCOwner):
        for clip in clips:
            screen.Movie.SetVariableBool(f"{SKILLS}.{clip}._visible", False)


def _on_move(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    """Moving through the page shows the arrows again."""
    _hide(obj, "arrowLeft", "arrowRight")


def _on_overview(obj: Any, _args: Any, _ret: Any, _func: Any) -> Any:
    """All trees side by side: there's one."""
    return (Block, True) if is_applied(obj.WPCOwner) else None


def _on_open(obj: Any, args: Any, _ret: Any, _func: Any) -> None:
    if args.WPC is not None and is_applied(args.WPC):
        obj.Tooltips_Overview = ""


def close_screen(pc: Any) -> None:
    """An open skill screen still belongs to the old tree. Opened again it's right."""
    movie = pc.GFxUIManager.GetPlayingMovie() if pc.GFxUIManager is not None else None
    if movie is not None and movie.Class.Name == "StatusMenuExGFxMovie" and not movie.bClosing:
        movie.Hide()


_HOOKS: list[tuple[str, Any, Any]] = [
    (SCREEN + "HandleOpen", Type.PRE, _on_open),
    (SCREEN + "extInitTree", Type.POST, _on_tree),
    (SCREEN + "PostNav", Type.POST, _on_move),
    (SCREEN + "ToggleOverviewMode", Type.PRE, _on_overview),
]


def enable() -> None:
    for func, kind, cb in _HOOKS:
        remove_hook(func, kind, HOOK)
        add_hook(func, kind, HOOK, cb)


def disable() -> None:
    for func, kind, _ in _HOOKS:
        remove_hook(func, kind, HOOK)
    remove_hook(POST_RENDER, Type.POST, WAKE)
