# Chriz Icewind Dale Party Dialog

Standalone EEex/WeiDU mod for **Icewind Dale: Enhanced Edition (2.7.3.0, Windows x64)** that lets
world and quest conversations check **all living party members in the current area** for class,
kit, and race requirements — not just `Player1` or whichever character happened to walk in front.

## What It Solves

- In vanilla IWD:EE, over 40 NPC dialogues gate quests, peaceful resolutions, lore options, and
  class/race-specific rewards behind whoever initiated the dialogue (`LastTalkedToBy`), forcing
  constant party-order micromanagement.
- With Tweaks Anthology component `1290` (*NPCs Respond to the Main Character*), those checks are
  rewritten to `Protagonist`, locking every Bard, Paladin, Druid, Cleric, Ranger, Mage, Thief,
  Dwarf, Elf, Gnome, and Halfling conversation branch out completely unless `Player1` has that
  exact class, kit, or race.
- **Chriz Icewind Dale Party Dialog** evaluates class, kit, and race checks at runtime across every
  living party member in the area, deduplicates identical multi-check replies, and switches the
  active speaker and dialogue tokens (`<GABBER>`, `<RACE>`, `<CLASS>`, `<GIRLBOY>`, `<SIRMAAM>`,
  `<MANWOMAN>`, `<PRO_RACE>`, `<PRO_CLASS>`, etc., while keeping `<CHARNAME>` as `Player1`'s name)
  to the party member who steps forward.

See [docs/components.md](docs/components.md) for the full behavior specification.

## Requirements

- **Icewind Dale: Enhanced Edition 2.7.3.0** (Windows x64)
- **EEex** (installed and launched via `InfinityLoader.exe`)

Install order relative to Tweaks Anthology (`cdtweaks`) and companion mods does not matter: this
mod installs a single runtime script (`override/M_CIPDLG.lua`) and leaves `.DLG` and `dialog.tlk`
files untouched, so it works on existing saves and uninstalls cleanly at any time.

## Testing & Packaging

```powershell
pytest
python tools/build_release.py --weidu path\to\weidu.exe
```
