# Chriz Icewind Dale Party Dialog

Let **any living party member in the current area** step forward for class, kit, and race
dialogue checks in **Icewind Dale: Enhanced Edition** — so you never have to juggle party
order or lose dialogue branches locked behind `Player1` alone.

Included in **[Chriz Easy IWD](https://bg.chrizfader.org/iwd)** · Download standalone from
**[Latest Release](https://github.com/Chrizhermann/chriz-iwd-party-dialog/releases/latest)**

---

## Part 1: For Players

### What It Solves

- **Full-party dialogue checks:** Over 40 world and quest NPC conversations in IWD:EE gate
  quests, lore replies, peaceful outcomes, and class-specific rewards behind whoever started
  the talk (`LastTalkedToBy`). This mod checks every living party member in the same area.
- **Works alongside Tweaks Anthology:** Compatible with Tweaks Anthology component `1290`
  (*NPCs Respond to the Main Character*). Bard, Paladin, Druid, Cleric, Ranger, Mage, Thief,
  Dwarf, Elf, Gnome, and Halfling options remain unlocked even when `Player1` has another
  class or race.
- **Natural speaker handover:** When a companion qualifies, that party member steps forward
  as the active speaker and receives class-specific dialogue rewards.
- **Personal talks stay personal:** Direct conversations with joined companions (friendships,
  romances, banters, player-initiated talks) still check `Player1` only.
- **Live in-game toggle (IWD:EE only):** Toggle on or off anytime inside EEex Options (*Party
  Dialogue*, or merged into *Chriz QoL* alongside other Chriz QoL mods); defaults to **On** and
  applies starting with the next conversation.

### Requirements

- **Icewind Dale: Enhanced Edition 2.7.3.0** (Windows x64)
- **EEex** (installed, with the game launched via `InfinityLoader.exe`)

### Standalone Install

1. Close Icewind Dale: Enhanced Edition completely.
2. Download the archive from
   **[Latest Release](https://github.com/Chrizhermann/chriz-iwd-party-dialog/releases/latest)**
   and extract it into your IWD:EE game folder (next to `chitin.key`, so
   `setup-chriz-iwd-party-dialog.exe` sits beside `chriz-iwd-party-dialog/`).
3. Run `setup-chriz-iwd-party-dialog.exe` **after EEex** (load order relative to Tweaks
   Anthology and companion mods does not matter).
4. Launch the game via `InfinityLoader.exe`. Because it installs only a runtime Lua hook and
   never modifies `.DLG`, `.BCS`, or `dialog.tlk`, it is safe to add or remove mid-campaign.

---

## Part 2: How It Works, Tests & License

### Technical Summary

- **Pure runtime EEex hook:** `setup-chriz-iwd-party-dialog.tp2` installs
  `override/M_CIPDLG.lua` when `override/M___EEex.lua` is present (and logs one line without
  aborting if EEex is missing).
- **Party qualification & compound checks:** Evaluates `LastTalkedToBy`, `Protagonist`,
  `Player1`, and Tiernon's `Player1..Player6` Necromancer check across living party members in
  the area. Compound checks (e.g. a non-Blackguard Paladin or high-INT Bard) must be met by
  the same character.
- **Token & speaker handover:** Updates the active speaker, reply preview name, log
  attribution, `LastTalkedToBy`, and speaker tokens (`<GABBER>`, `<RACE>`, `<CLASS>`,
  `<GIRLBOY>`, `<SIRMAAM>`, `<MANWOMAN>`, `<PRO_RACE>`, `<PRO_CLASS>`, etc.) while keeping
  `<CHARNAME>` as `Player1` and restoring `Player1` tokens when dialogue ends.
- **Deduplication & non-blocking choices:** Deduplicates identical multi-check reply buttons
  and keeps peaceful/quest choices available alongside class locks in *Albion* (`DALBION` /
  `L#INAJ`) and *Vexing Thoughts* (`DVEXING`).

### Documentation, Tests & Packaging

- Full specification: [docs/components.md](docs/components.md) · Changelog: [CHANGELOG.md](CHANGELOG.md)

```powershell
pytest
python tools/build_release.py --weidu path\to\weidu.exe
```

## License

Licensed under the [MIT License](LICENSE).
