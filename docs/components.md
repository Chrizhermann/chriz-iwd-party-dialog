# Components

## Component 0 — Party-Wide Class, Kit & Race Checks in World Dialogues (EEex)

**Label:** `chriz-iwd-party-dialog-main`

### Behavior

1. **Party-Wide Class, Kit & Race Qualification**
   - In conversations with world and quest NPCs (including initial meetings with unjoined
     companions and companion interjections inside world conversations), any requirement for a
     character's class, kit, class level, original class, or race is satisfied if **any living
     party member in the same area** meets the requirement.
   - Compound requirements on that character (such as a Paladin who is not a Blackguard, a Druid
     who is not a Shaman, a good-aligned Cleric, a female Bard, an Elf Ranger, or a Bard with high
     Intelligence) must all be met by the **same** living party member.
   - Dead party members and party members in other areas cannot satisfy dialogue checks.

2. **Companion Personal Dialogues Remain Personal**
   - Talking directly to a joined party companion (friendship talks, romance talks, player-initiated
     dialogues, and party banters) continues to check `Player1` only.

3. **Speaker Handover & Name/Race/Class/Gender References**
   - The character currently speaking is checked first; otherwise party slots 1 through 6 are
     checked in portrait order.
   - When another party member qualifies for an opening greeting or a chosen reply, that party
     member steps forward as the active speaker:
     - Any name preview inside the reply button itself already uses that party member's name.
     - Selecting the reply attributes the spoken line (`<Name> - <Reply>`) to that party member and
       updates the NPC's conversation partner (`LastTalkedToBy`), including class-specific item
       rewards handed directly to the speaker.
     - Subsequent NPC lines refer to that party member's name, race, class, and gender/honorific
       forms (`<GABBER>`, `<RACE>`, `<CLASS>`, `<SIRMAAM>`, `<GIRLBOY>`, `<MANWOMAN>`,
       `<LADYLORD>`, `<BROTHERSISTER>`, `<PRO_RACE>`, `<PRO_CLASS>`, `<PRO_GIRLBOY>`,
       `<PRO_MANWOMAN>`, etc.), while `<CHARNAME>` remains `Player1`'s name.
     - Follow-up ability/alignment checks during that exchange also evaluate against the party
       member now speaking until another party member steps in or the conversation ends.
     - When the conversation ends, all protagonist tokens return to `Player1`.

4. **Multi-Check Deduplication & Non-Blocking Exceptions**
   - If multiple satisfied checks at the same dialogue state lead to the exact same visible reply
     text, target state, and outcome, only one button is shown. If multiple satisfied checks offer
     different lines or outcomes (for example, both a Bard option and a Dwarf option with Tiernon),
     all qualifying options appear.
   - Generic fallback lines that exist only when no one in the party has a special class, kit, or
     race disappear once a living party member unlocks the specialized option — **except** where a
     class or kit normally locks the party into combat or out of a quest:
     - **Albion (`DALBION` / `L#INAJ`)**: Peaceful and healer replies remain available alongside
       the Paladin reply if any living party member in the area is not a Paladin.
     - **Vexing Thoughts (`DVEXING`)**: Accepting the *Vexed Armor* quest remains available
       alongside the Blackguard reply if any living party member in the area is not a Blackguard.

5. **Live In-Game EEex Toggle (IWD:EE Only)**
   - Registers a live toggle (*Party-Wide Class, Kit & Race Dialogue Checks* / *Gruppenweite
     Klassen-, Kit- & Rassen-Dialoge*, default **On**) in the shared `_G.CZQoL_Options` EEex
     Options hub (shows standalone tab *Party Dialogue* / *Gruppen-Dialoge*, or merges into
     *Chriz QoL* when paired with another Chriz QoL mod such as *Summon Formations*).
   - Persists in `Baldur.lua` under `[Chriz IWD Party Dialog] / Party Wide Dialogue Checks`.
   - Turning it off or back on leaves dialogue files and saves untouched and takes effect cleanly
     starting with the next conversation.
   - Deliberately scoped to **IWD:EE only** (no BG1/BG2/EET port).
