# chriz-iwd-party-dialog

Standalone EEex/WeiDU mod ("Chriz Icewind Dale Party Dialog") for Icewind Dale: Enhanced Edition
(Windows x64, 2.7.3.0): evaluates conversation and quest class, kit, and race checks across all
living party members in the current area and switches the speaking party member (including
dialogue/protagonist tokens and dialogue log attribution) when another party member steps forward.

## Working Agreements

- Target: IWD:EE 2.7.3.0 (`icewind.exe` timestamp `0x6A18D7E9`, image size `0x3563000`) with EEex.
- Follow the mandatory "We Overwrite" compatibility policy in the `bg-modding` skill
  (`compatibility-policy.md`): never gate, warn, or abort on pre-existing game data. Missing EEex
  logs one plain line at install/startup and leaves native behavior intact; never show in-game
  technical notices.
- Pure runtime EEex hook (`override/M_CIPDLG.lua`): zero `.DLG`, `.BCS`, or `dialog.tlk` edits,
  order-independent with Tweaks Anthology `#1290` (*NPCs Respond to the Main Character*) and NPC
  mods.
- Personal companion dialogues (initiating talk directly with a joined party member) stay strictly
  bound to `Player1`. World and quest NPC dialogues evaluate class, kit, and race checks across
  living party members in the same area.
- Describe component behavior in `docs/components.md` in engine-neutral terms.
- Offline test suite: `pytest` (real WeiDU 249 synthetic installs, Lua 5.2 + LuaJIT 2.1 runtime
  PE/hook/rollback checks, real `icewind.exe` read-only signature checks when present, and full
  dialogue condition/token/speaker emulation).
- Never modify Christopher's live game installs or saves, never launch a game while he is working
  or streaming, and only push/tag/release or pin in `chriz-bg-collection` with his explicit OK.
