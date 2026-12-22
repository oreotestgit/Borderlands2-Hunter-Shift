"""The options, and keeping the on/off switch in step with the character being played."""

from __future__ import annotations

from typing import Any

from mods_base import BoolOption, SliderOption

ready = [False]      # the saved settings are read
_syncing = [False]   # we are moving the switch ourselves


def _on(_opt: Any, value: Any) -> None:
    if ready[0] and not _syncing[0]:
        from . import state

        state.want(bool(value))


def _points(_opt: Any, _value: Any) -> None:
    if ready[0]:
        from . import state

        state.poke()


on = BoolOption(
    "on", False, display_name="Hunter Shift on", on_change_anytime=_on,
    description="You become another Vault Hunter with a random page of their skills, and again every time the time below is up. "
                "Stays with this character until you turn it off; your own character is kept safe and comes back.",
)
minutes = SliderOption(
    "minutes", 30, min_value=1, max_value=120, step=1, is_integer=True, display_name="Minutes per hunter",
    description="How long you stay one hunter. Only counts while you're playing, not in menus or loading.",
)
points = SliderOption(
    "points", 1, min_value=1, max_value=10, step=1, is_integer=True, display_name="Skill points per level", on_change_anytime=_points,
    description="1 is the normal game. A page holds about 60.",
)
keep = BoolOption(
    "keep", True, display_name="Keep each hunter's tree",
    description="On: a hunter who comes back has the same page and the points you spent in it. Off: a new random page and every point "
                "back each time.",
)
ALL = [on, minutes, points, keep]
_KEYS = {"rando.shift_minutes": minutes, "rando.shift_points": points, "rando.shift_keep": keep}


def get(key: str, _default: Any) -> Any:
    return _KEYS[key].value


def sync_shift(value: bool) -> None:
    _syncing[0] = True
    try:
        if on.value != value:
            on.value = value
    finally:
        _syncing[0] = False
