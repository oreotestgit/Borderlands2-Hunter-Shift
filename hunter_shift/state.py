"""
Hunter Shift: which characters have it on, who they are right now, the timer, the skill points, and the saves.

The character's REAL self never leaves the save file. While the mode is on, every save the game writes gets the real
class, skills, points and looks back (_on_generate), so the character also loads in a game without the mods; level,
guns, money and missions are saved as they are. The hunter of the moment goes to settings/hunter_shift_characters.json,
keyed by the save's own guid, and is put back on after every load.
"""

from __future__ import annotations

import ctypes
import json
import random
import shutil
import time
from pathlib import Path
from typing import Any

import unrealsdk
from mods_base import SETTINGS_DIR, hook
from unrealsdk import logging
from unrealsdk.hooks import Type

from . import engine as core
from . import engine as game
from . import engine
from . import engine as c
from . import hunters, tree

FILE = SETTINGS_DIR / "hunter_shift_characters.json"
FIRST_LEVEL = 4  # the first skill point comes at level 5
PC = "WillowGame.WillowPlayerController:"
OVERLAYS = ("EchoVersionGFxMovie", "WillowHUDGFxMovie", "WillowGFxColiseumOverlayMovie")   # up while playing; any other is a menu
WARN_S = 60.0    # the last stretch counts down on screen

_data: dict[str, dict[str, Any]] = {}
_loaded = [False]
_active = [""]  # guid of the character the mode is applied to right now
_pending = [0.0]  # when to look at the character again (0 = nothing to do)
_want: list[bool | None] = [None]  # what the settings' switch asked for
_busy = [False]  # our own calls: don't react to them


def _st(key: str, default: Any) -> Any:
    from . import settings

    return settings.get(key, default)


def _load() -> None:
    if _loaded[0]:
        return
    _loaded[0] = True
    try:
        _data.update(json.loads(FILE.read_text(encoding="utf-8")))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        logging.error(f"[Hunter Shift] hunter shift file couldn't be read, kept as .bad: {exc!r}")
        try:
            FILE.replace(FILE.with_suffix(".bad"))
        except OSError:
            pass


def _store() -> None:
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_data, indent=1), encoding="utf-8")
        tmp.replace(FILE)
    except OSError as exc:
        logging.error(f"[Hunter Shift] hunter shift not written: {exc!r}")


def guid(pc: Any) -> str:
    save = pc.GetCachedSaveGame()
    if save is None:
        return ""
    g = save.SaveGuid
    return "-".join(f"{int(v) & 0xFFFFFFFF:08x}" for v in (g.A, g.B, g.C, g.D))


def entry(pc: Any) -> dict[str, Any] | None:
    _load()
    return _data.get(guid(pc))


def is_on() -> bool:
    """The mode is running on the character being played."""
    return bool(_active[0])


def alone(pc: Any) -> bool:
    """Only in our own game, by ourselves: a switch starts the body over, which a co-op game's other PCs wouldn't follow."""
    return int(pc.Role) == 3 and len(pc.WorldInfo.GRI.PRIArray) <= 1


# ---------------------------------------------------------------- points

def total_points(pc: Any) -> int:
    return max(0, int(pc.PlayerReplicationInfo.ExpLevel) - FIRST_LEVEL) * max(1, int(_st("rando.shift_points", 1)))


def refresh_points(pc: Any) -> None:
    if is_on():
        pc.PlayerReplicationInfo.GeneralSkillPoints = max(0, total_points(pc) - sum(tree.grades(pc).values()))


# ---------------------------------------------------------------- becoming somebody

def minutes() -> float:
    return max(1.0, float(_st("rando.shift_minutes", 30)))


def safe(pc: Any) -> bool:
    """Not in a vehicle, down, in a menu or cutscene, or in the middle of an action skill."""
    pawn = pc.Pawn
    if not c.is_a(pawn, "WillowPlayerPawn") or pawn.IsInjured() or pawn.GetHealth() <= 0 or pc.PlayerSkillTree is None:
        return False
    movie = pc.GFxUIManager.GetPlayingMovie() if pc.GFxUIManager is not None else None
    if pc.bCinematicMode or (movie is not None and movie.Class.Name not in OVERLAYS):
        return False
    skill = pc.PlayerSkillTree.GetActionSkill()
    return not pawn.IsActionSkillRunning() and (skill is None or not pc.GetSkillManager().IsSkillActive(pc, skill))


def _become(pc: Any, e: dict[str, Any], key: str, page: list[list[str]] | None, wanted: dict[str, int]) -> None:
    """The hunter, their page (None: a new one) and these grades on the character."""
    here, pawn = hunters.who(pc), pc.Pawn
    health = min(1.0, pawn.GetHealth() / max(pawn.GetMaxHealth(), 1.0)) if pawn is not None else 1.0
    if here and pawn is not None:
        worn = hunters.class_mod(pc)
        if worn or here == e.get("hunter"):
            e.setdefault("coms", {})[here] = worn
    cls = hunters.ensure(key)
    page = page or tree.roll(key, cls)
    tree.release()
    if here != key:
        hunters.become(pc, key)
    tree.apply(pc, key, page, wanted, health)
    e.update(hunter=key, page=page, grades=dict(wanted))
    hunters.wear_class_mod(pc, int(e.get("coms", {}).get(key, 0)))


def _keep(pc: Any, e: dict[str, Any]) -> None:
    """The hunter being played keeps this page and the points in it for their next turn."""
    here = hunters.who(pc)
    if here and here == e.get("hunter") and e.get("page") and tree.is_applied(pc):
        e.setdefault("trees", {})[here] = {"page": e["page"], "grades": tree.grades(pc)}


def _kept(pc: Any, e: dict[str, Any], key: str) -> tuple[list[list[str]] | None, dict[str, int]]:
    """What this hunter had the last time: (page, points in it). (None, {}): a new random page, nothing spent."""
    old = e.get("trees", {}).get(key) if _st("rando.shift_keep", True) else None
    if not old:
        return None, {}
    spent = old["grades"]   # too many for the points there are now (the slider went down): the page stays, all to spend again
    return old["page"], dict(spent) if sum(spent.values()) <= total_points(pc) else {}


def _next(pc: Any, e: dict[str, Any]) -> str:
    """Everyone gets a turn before anyone comes back."""
    have = list(hunters.available())
    now = e.get("hunter")
    if not [k for k in have if k != now]:
        raise RuntimeError("no other hunter to become")
    bag = [k for k in e.get("bag", ()) if k in have]
    if not [k for k in bag if k != now]:
        # a new round in nearly the last one's order (shuffled in threes), so nobody is back before most others were on
        last = [k for k in e.get("order", ()) if k in have]
        order = last + random.sample([k for k in have if k not in last], len(have) - len(last))
        if last:
            order = [k for i in range(0, len(order), 3) for k in random.sample(order[i:i + 3], len(order[i:i + 3]))]
        e["order"] = order
        bag = order[::-1]
    key = next(k for k in reversed(bag) if k != now)
    bag.remove(key)
    e["bag"] = bag
    return key


def shift(pc: Any, key: str | None = None) -> str:
    """The next hunter, now. Who it is."""
    e = _data[_active[0]]
    key = key or _next(pc, e)
    _busy[0] = True
    try:
        _keep(pc, e)
        _become(pc, e, key, *_kept(pc, e, key))
        _finish(pc)
    finally:
        _busy[0] = False
    e["left"] = minutes() * 60
    _store()
    name = hunters.HUNTERS[key].name.upper()
    engine.say(name, "You are now")
    return name


def _finish(pc: Any) -> None:
    tree.open_page(pc)
    refresh_points(pc)


# ---------------------------------------------------------------- on / off

def _real_self(pc: Any) -> dict[str, Any]:
    save = pc.GeneratePlayerSaveGame()
    return {
        "class": hunters.who(pc),
        "level": int(save.ExpLevel),
        "points": int(save.GeneralSkillPoints),
        "skills": [[s.SkillDefinition._path_name(), int(s.Grade)] for s in save.SkillData if s.SkillDefinition and s.Grade > 0],
        "customs": [o._path_name() if o is not None else "" for o in save.AppliedCustomizations],
        "dlc": [bool(save.bIsDlcPlayerClass), int(save.DLCPlayerClassPackageId)],
    }


def _real_points(e: dict[str, Any], level: int) -> int:
    """The real build's unspent points, with the levels gained while the mode was on."""
    real = e["real"]
    return real["points"] + max(0, max(level, FIRST_LEVEL) - max(real["level"], FIRST_LEVEL))


def _backup() -> None:
    """Every character's save file as it is before the mode touches anything: the last ten times are kept."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)   # Documents, wherever it was moved to
        saves = list((Path(buf.value) / "My Games/Borderlands 2/WillowGame/SaveData").glob("*/Save*.sav"))
        root = SETTINGS_DIR / "hunter_shift_backups"
        to = root / time.strftime("%Y-%m-%d %H-%M-%S")
        for f in saves:
            (to / f.parent.name).mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to / f.parent.name / f.name)
        for old in sorted(p for p in root.iterdir() if p.is_dir())[:-10]:
            shutil.rmtree(old, ignore_errors=True)
    except OSError as exc:
        logging.error(f"[Hunter Shift] hunter shift: saves not backed up: {exc!r}")


def turn_on(pc: Any) -> str:
    """The mode for this character, until turned off (it comes back by itself every time it's loaded)."""
    if is_on():
        return ""
    if engine.interactive():
        raise RuntimeError("Oreo Interactive is on: it has Hunter Shift built in")
    if not hunters.who(pc):
        raise RuntimeError("this character's class isn't one it can give back")
    if not alone(pc):
        raise RuntimeError("only when playing alone")
    key = guid(pc)
    if not key:
        raise RuntimeError("no character loaded")
    engine.others_aside(pc, __package__)
    _load()
    _backup()
    old = _data.get(key) or {}
    _busy[0] = True
    try:
        real = _real_self(pc)
    finally:
        _busy[0] = False
    _data[key] = {"on": True, "real": real, "hunter": real["class"], "bag": old.get("bag", []), "order": old.get("order", []), "coms": old.get("coms", {}), "trees": old.get("trees", {}),
                  "left": minutes() * 60}
    _store()  # the real character is on disk before anything is touched
    _active[0] = key
    try:
        tree.enable()
        return shift(pc)
    except Exception:
        turn_off(pc)
        raise


def turn_off(pc: Any) -> None:
    if not is_on():
        return
    e = _data[_active[0]]
    real = e["real"]
    _busy[0] = True
    try:
        here = hunters.who(pc)
        if here and pc.Pawn is not None:
            e.setdefault("coms", {})[here] = hunters.class_mod(pc)
        _keep(pc, e)
        tree.disable()
        hunters.become(pc, real["class"], real)
        tree.release()
        hunters.wear_class_mod(pc, int(e["coms"].get(real["class"], 0)))
        pc.PlayerReplicationInfo.GeneralSkillPoints = _real_points(e, int(pc.PlayerReplicationInfo.ExpLevel))
        e["on"] = False
        _active[0] = ""
    finally:
        _busy[0] = False
    _store()


# ---------------------------------------------------------------- following the game

@hook(PC + "ApplySkillSaveGameData", Type.POST)
def _on_apply(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    """The character was just read from its save (loading in, every map change), as its real self: ours comes back a moment later."""
    if not _busy[0] and obj == game.local_pc():
        _active[0] = ""
        _pending[0] = time.monotonic() + 0.3


@hook(PC + "GeneratePlayerSaveGame", Type.POST)
def _on_generate(obj: Any, _args: Any, ret: Any, _func: Any) -> None:
    """The game made a save: the real self goes in, ours goes to our own file."""
    if ret is None or _busy[0] or obj != game.local_pc():
        return
    e = _data.get(_active[0])
    if e is None:
        return
    if tree.is_applied(obj):
        e["grades"] = tree.grades(obj)
        if obj.Pawn is not None:
            e.setdefault("coms", {})[e["hunter"]] = hunters.class_mod(obj)
    real = e["real"]
    cls = hunters.find("PlayerClassDefinition", hunters.HUNTERS[real["class"]].cls)
    if cls is None:
        logging.error("[Hunter Shift] hunter shift: the real class isn't loaded, this save keeps the current one")
        return
    ret.PlayerClassDefinition = cls
    ret.bIsDlcPlayerClass, ret.DLCPlayerClassPackageId = real["dlc"]
    skills = []
    for path, grade in real["skills"]:
        s = _skill_in_memory(cls, path)
        if s is not None:
            skills.append(unrealsdk.make_struct("SkillSaveGameData", SkillDefinition=s, Grade=grade))
    ret.SkillData = skills
    ret.GeneralSkillPoints = _real_points(e, int(ret.ExpLevel))
    ret.AppliedCustomizations = tuple(hunters.find("CustomizationDefinition", p) if p else None for p in real["customs"])
    _store()


def _skill_in_memory(cls: Any, path: str) -> Any:
    """A skill of the real class. While somebody else is being played its package may have left memory."""
    s = hunters.find("SkillDefinition", path)
    if s is None:
        unrealsdk.load_package(str(cls.PawnArchetypePath).split(".")[0] + "_SF")
        s = hunters.find("SkillDefinition", path)
        if s is None:
            logging.error(f"[Hunter Shift] hunter shift: skill not found for the save: {path}")
    return s


@hook(PC + "OnExpLevelChange", Type.POST)
def _on_level(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    if is_on() and not _busy[0] and obj == game.local_pc():
        _pending[0] = time.monotonic() + 0.2


@hook(PC + "ServerUpgradeSkill", Type.POST)
def _on_upgrade(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    if is_on() and not _busy[0] and obj == game.local_pc():
        refresh_points(obj)


@hook(PC + "ResetSkillTree", Type.POST)
def _on_respec(obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    """Points refunded (New-U, or anything else that does it): the action skill gets its one back, or everything stays locked."""
    if is_on() and not _busy[0] and obj == game.local_pc():
        _pending[0] = time.monotonic() + 0.2


HOOKS = (_on_apply, _on_generate, _on_level, _on_upgrade, _on_respec)


def poke() -> None:
    """Look at the character again soon (a setting changed)."""
    _pending[0] = time.monotonic() + 0.1


def want(on: bool) -> None:
    """The settings' switch: applied on the game thread, once in game."""
    _want[0] = on
    poke()


def due() -> None:
    """The next hunter at the first safe moment."""
    if is_on():
        _data[_active[0]]["left"] = 0.0


def shutdown() -> None:
    """The mod is being turned off: the real character back (the mode stays remembered for when it's on again)."""
    pc = game.local_pc()
    key = _active[0]
    if pc is None or not key:
        return
    try:
        turn_off(pc)
        _data[key]["on"] = True
        _store()
    except Exception as exc:  # noqa: BLE001
        logging.error(f"[Hunter Shift] hunter shift off: {exc!r}")


def left() -> float:
    """Seconds to the next shift (0 = due, waiting for a safe moment)."""
    e = _data.get(_active[0])
    return max(0.0, float(e.get("left", 0.0))) if e else 0.0


def _look(pc: Any) -> None:
    """Something changed: the settings' switch, a level, or the character was just loaded."""
    want_ = _want[0]
    if want_ is not None and want_ != is_on():
        if not safe(pc):
            poke()
            return
        _want[0] = None
        try:
            (turn_on if want_ else turn_off)(pc)
        finally:
            from . import settings

            settings.sync_shift(is_on())
        return
    _want[0] = None
    if is_on():
        tree.open_page(pc)
        if sum(tree.grades(pc).values()) > total_points(pc):   # fewer points a level than before: all back to spend again
            _busy[0] = True
            try:
                tree.apply(pc, hunters.who(pc), _data[_active[0]]["page"], {})
                tree.open_page(pc)
            finally:
                _busy[0] = False
        refresh_points(pc)
        return
    e = entry(pc)
    if not e or not e["on"] or not alone(pc) or engine.interactive():
        return
    if pc.Pawn is None or not c.is_a(pc.Pawn, "WillowPlayerPawn"):
        poke()
        return
    _active[0] = guid(pc)
    tree.enable()
    _busy[0] = True
    try:
        if e["hunter"] not in hunters.available():
            e["hunter"], e["page"] = _next(pc, e), None
            e["grades"] = {}
        spent = e.get("grades", {})
        _become(pc, e, e["hunter"], e.get("page"), spent if sum(spent.values()) <= total_points(pc) else {})
        _finish(pc)
    except Exception:
        _active[0] = ""
        raise
    finally:
        _busy[0] = False


def service(dt: float) -> None:
    """Every frame in game (never paused, never in a menu's world): the timer, and whatever is waiting."""
    if _pending[0] and time.monotonic() >= _pending[0]:
        _pending[0] = 0.0
        pc = game.local_pc()
        if pc is not None:
            _look(pc)
        return
    e = _data.get(_active[0])
    if e is None:
        return
    before = float(e.get("left", 0.0))
    e["left"] = min(before, minutes() * 60) - dt
    if e["left"] <= 0:
        e["left"] = 0.0
        pc = game.local_pc()
        if pc is not None and alone(pc) and safe(pc):
            try:
                shift(pc)
            except Exception:
                e["left"] = 30.0   # not every frame
                raise
