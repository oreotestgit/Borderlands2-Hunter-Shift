# Hunter Shift for Borderlands 2

Every 30 minutes you become a different Vault Hunter, live, with no loading screen. You get their body, arms, voice and action skill, and one random page of their skills to put your points in.

![A hunter's random page of skills](images/skills.jpg)

## How it works

- **Your level, guns, money, missions and spot in the world stay the same.** Only who you are changes.
- **Every hunter gets a turn** before anyone comes back.
- **Each hunter keeps their page.** When one comes back, they have the same skills with your points still in them. New points from levels you gained are waiting.
- **It waits for a good moment:** never in a menu, in a vehicle, while you're down or during an action skill.
- Each hunter also gets their own class mod back.

## Options

| Option | Default | What it does |
|---|---|---|
| Hunter Shift on | Off | Turns it on for the character you're playing. It stays on for that character until you turn it off. |
| Minutes per hunter | 30 | 1 to 120. Menus and loading don't count. |
| Skill points per level | 1 | 1 to 10. A page holds about 60 points. |
| Keep each hunter's tree | On | Off gives a new random page and all points back every time. |

There are also two keys you can set in the game's key bindings: **Next hunter now** and **Hunter Shift on / off**.

## Requirements

- Borderlands 2 on PC, with the Vault Hunters you want to play as (their DLC)
- The Python SDK mod manager: [willow2-mod-manager](https://github.com/bl-sdk/willow2-mod-manager/releases/latest)

## Installation

### 1. Install the mod manager (skip this if you already have it)

1. Install the Microsoft Visual C++ Redistributable: [vc_redist.x86.exe](https://aka.ms/vs/17/release/vc_redist.x86.exe).
2. Download `willow2-sdk.zip` from the [willow2-mod-manager releases page](https://github.com/bl-sdk/willow2-mod-manager/releases/latest). Don't download the "Source code" files.
3. Open your game folder. In Steam: right-click the game, then **Manage → Browse local files**. The default is `C:\Program Files (x86)\Steam\steamapps\common\Borderlands 2`.
4. Extract everything in the zip straight into the game folder so the folders merge. If it asks to overwrite files, say yes.
5. Start the game. You should see a new **MODS** option on the main menu.

The official guide with pictures and a video is on the [SDK mod database](https://bl-sdk.github.io/).

### 2. Install Hunter Shift

1. Download **`hunter_shift.sdkmod`** from the [latest release](../../releases/latest).
2. Put it in the **`sdk_mods`** folder inside your game folder. Don't unzip it.
3. Start the game, open **MODS**, select **Hunter Shift** and enable it.
4. Load your character, open the mod's options in the pause menu and turn on **Hunter Shift on**.

## Uninstall

Turn **Hunter Shift on** off first, so your own character comes back, then disable the mod in the MODS menu or delete `hunter_shift.sdkmod` from the `sdk_mods` folder.

## Your save is safe

The save file always gets your real character: class, skills, points and looks. Only level, gear, money and missions carry over. Turning Hunter Shift on also copies your save files to `sdk_mods/settings/hunter_shift_backups` first. Back up your saves yourself too, like with any mod.

## Notes

- Single player only. It won't turn on in co-op.
- The game stutters for a moment when you switch.
- It can't run at the same time as [Dual Class](https://github.com/oreotestgit/Borderlands2-Dual-Class) or [Randomized Vault Hunter](https://github.com/oreotestgit/Borderlands2-Randomized-Vault-Hunter). Turning it on turns those off for that character.
- Found a problem? [Open an issue](../../issues).

A fan-made mod, not affiliated with or endorsed by Gearbox Software or 2K.
