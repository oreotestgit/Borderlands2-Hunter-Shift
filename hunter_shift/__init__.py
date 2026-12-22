"""
Hunter Shift for Borderlands 2: every 30 minutes you become another Vault Hunter, live, with their own body, arms,
voice and action skill, and one random page of their skills. Level, guns, money and missions stay yours.

  state.py     which characters have it on, the timer, points and saves
  hunters.py   the Vault Hunters, and becoming one of them on the spot
  tree.py      the random page and the skill screen
  settings.py  the options
  engine.py    shared plumbing
"""

import time
from typing import Any

from mods_base import build_mod, hook, keybind
from unrealsdk import logging
from unrealsdk.hooks import Type

from . import engine, settings, state

WARN = (60, 10)   # seconds before a shift that get a message
_last = [0.0, 0.0]   # the last frame's time, seconds left then


@keybind("Next hunter now", description="Skip to the next Vault Hunter. Turns Hunter Shift on if it's off.")
def next_key() -> None:
    if state.is_on():
        state.due()
    else:
        state.want(True)


@keybind("Hunter Shift on / off", description="The same as the switch in the options.")
def toggle_key() -> None:
    state.want(not state.is_on())


def _countdown() -> None:
    left = state.left()
    if state.is_on():
        for secs in WARN:
            if left <= secs < _last[1] and left > 0:
                engine.say(f"Next Vault Hunter in {secs} seconds")
    _last[1] = left


@hook("WillowGame.WillowGameViewportClient:PostRender", Type.POST)
def _post_render(_obj: Any, _args: Any, _ret: Any, _func: Any) -> None:
    engine.frame()
    now = time.monotonic()
    dt, _last[0] = min(0.25, now - _last[0]), now
    if not engine.playing():
        return
    try:
        state.service(dt)
        if state.is_on() and engine.interactive() and state.safe(engine.pc()):
            state.shutdown()
            engine.say("Oreo Interactive has Hunter Shift built in, so this one is off")
    except RuntimeError as exc:
        engine.say(f"Not now: {exc}")
    except Exception as exc:  # noqa: BLE001
        logging.error(f"[Hunter Shift] {exc!r}")
    if state._want[0] is None and settings.on.value != state.is_on():   # another character, or it couldn't be turned on
        settings.sync_shift(state.is_on())
    _countdown()


def _on_enable() -> None:
    state.poke()   # turned on again while playing: this character may have it on


mod = build_mod(
    options=settings.ALL,
    keybinds=[next_key, toggle_key],
    hooks=[_post_render, *state.HOOKS],
    on_enable=_on_enable,
    on_disable=state.shutdown,
)
settings.ready[0] = True
