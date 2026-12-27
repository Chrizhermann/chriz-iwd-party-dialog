# Changelog

## v0.2.0 - 2026-12-28

- **Live EEex Options toggle (IWD:EE only):** Adds an in-game toggle (*Party-Wide Class, Kit & Race Dialogue Checks*, default **On**, persisted in `Baldur.lua`) under *Options -> EEex Options*.
- **Shared *Chriz QoL* hub:** Shows a standalone *Party Dialogue* / *Gruppen-Dialoge* tab when installed alone and merges cleanly into a compact single-column *Chriz QoL* tab alongside *Round Clock* and *Summon Formations* (`<= 8` entries/column, zero right-edge clipping). Bilingual EN / DE labels; changes take effect starting with the next dialogue.

## v0.1.0 - 2026-11-17

- Initial standalone release for Icewind Dale: Enhanced Edition 2.7.3.0 (Windows x64 + EEex).
- Evaluates world and quest dialogue class, kit, class-level, original-class, and race checks
  across all living party members in the current area (`LastTalkedToBy`, `Protagonist`, `Player1`,
  and Tiernon's `Player1..Player6` Necromancer check).
- Preserves `Player1`-only checks in personal companion dialogues (`Cassia`, `Karihi`, `Minerva`,
  `Vito`, `Bethany`, `Guldruk`, etc.).
- Deduplicates identical multi-check reply buttons at the same state while showing genuinely
  distinct options side by side.
- Switches active dialogue speaker, chat-log attribution, `LastTalkedToBy`, class-reward delivery,
  and speaker/gender/race/class tokens (`<GABBER>`, `<RACE>`, `<CLASS>`, `<GIRLBOY>`, `<SIRMAAM>`,
  `<PRO_*>`) to the qualifying party member while keeping `<CHARNAME>` as `Player1` and restoring
  `Player1` tokens when the conversation ends.
- Keeps peaceful/quest non-Paladin and non-Blackguard options available alongside class options in
  Albion (`DALBION` / `L#INAJ`) and Vexing Thoughts (`DVEXING`).
