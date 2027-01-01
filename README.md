# Adventure BASIC-PLUS interpreter

This repository contains a Python interpreter for the PDP-11 BASIC-PLUS
dialect used by Keith Barnett's 1977 port of Colossal Cave Adventure. The
interpreter uses the Python standard library.

The project started from a Microsoft BASIC interpreter, but Microsoft BASIC
compatibility is explicitly a **non-goal**. The interpreter targets the
BASIC-PLUS behavior needed by Adventure, not every feature of the dialect.

## Status

The interpreter initializes the Adventure database and runs both the
original and patched games through a complete automated walkthrough. The
default integration tests use a fixed random seed and clock, and verify
that each game reports **350 out of 350 points** and adventurer grandmaster
status.

## Run Adventure

From the repository root:

```powershell
python -m interpreter.basic adventure_pdp11_patched\advent.bas
```

The game creates its database files alongside the Adventure source. To use
the same open-hours clock and random seed as the 350-point test, run:

```powershell
python -m interpreter.basic adventure_pdp11_patched\advent.bas --seed 15 --date 1978-01-03 --time 16:00
```

The unmodified original is also available at
`adventure_pdp11\advent.bas`. Each source directory has its own generated
database files.

The interpreter also supports `--trace FILE`, `--trace-limit`, and
`--state-dump FILE`. To start the interactive debugger, run:

```powershell
python -m interpreter.basic --debug adventure_pdp11_patched\advent.bas
```

## Remove Adventure time limits

Adventure does not use a separate configuration file for its opening hours
or suspended-game restart delay. These settings are stored in the generated
`ADVENT.ADV` database beside the BASIC source, so each source directory has
its own settings. The original and patched sources both support the
wizard/maintenance flow.

To configure the patched game:

1. Start `adventure_pdp11_patched\advent.bas` and enter `MAGIC MODE` as the
   first game command.
2. When asked for wizard proof, use the initial wizard settings: the magic
   word is `DWARF` and the magic number is `11111`. Answer the second
   challenge with `CV@QE`, not the number or the word again. The program
   computes this response by subtracting each digit of the number from the
   character code of the corresponding letter of the word, working from
   right to left. If you changed the settings, use their current values.
3. Enter the maintenance path that changes prime-time hours. Set each of
   **Weekdays**, **Weekends**, and **Holidays** to `From: 0` and `Till: 24`.
   A zero hour mask means open all day.
4. Continue through the short-game and magic-word prompts. At **Latency for
   restart**, enter `0` to remove the restart wait, or leave it blank to keep
   the current value. Positive values below 45 minutes are raised to 45.

The settings are written to `ADVENT.ADV` when maintenance completes. Deleting
that generated database or starting in a fresh source directory restores the
program's initialized defaults, so repeat the procedure if the database is
recreated. `HOURS` reports the current opening-hour settings during play.

Older generated databases may contain messages without line endings, causing
prompts and text to run together. To regenerate the patched game's data,
remove its generated `ADVENT.DAT`, `ADVENT.CPY`, and `ADVENT.ADV` files and
their `.json` and `.pkl` sidecars, then start the game again. This resets
saved games, wizard settings, hours, and other customizations. Do not remove
the `.bas` or `.txt` source files. Existing databases also retain the old
maintenance prompt until regenerated.

## Tests

Run the complete test suite and interpreter diagnostics:

```powershell
python -m unittest discover -s tests -v
python -m interpreter.basic --test
```

The 350-point walkthrough runs as part of the default suite. To run it
separately:

```powershell
python -m unittest discover -s tests -p test_adventure_350.py -v
```

The tests read `walkthrough\walkthrough_350.txt`, supply the initial answer
separately, and fix the seed, date, and time for reproducibility. See
`walkthrough\README.md` for attribution, instructions, and a complete
prompt-and-response transcript. Other seeds can produce different random
encounters.

## Known issues in the original and patched fixes

# !! SPOILER ALERT !!
The discussion of the various patches contain some mile spoilers. Stop reading here if you want to play through the game. 

The `adventure_pdp11\` directory preserves the original source byte-for-byte.
All fixes described in this section are implemented only in
`adventure_pdp11_patched\`.

After the pirate steals treasure, the original game can restore a stale
inventory count even though the stolen objects have moved to the pirate's
lair. This can prevent the player from passing the narrow tunnel or picking
up items despite having space. The patched copy saves and restores the
count across the module handoff; the original is preserved unchanged.
See [issue #5](https://github.com/n7jti/adventure/issues/5) and
`tests\test_adventure_pirate.py` for the reproduction.

The original date/calendar code depends on a PDP-11 `SYS` calendar service
that is unavailable in the Python interpreter and assumes a 1977-era
two-digit year. The patched source instead applies a date window: years
`00` through `69` are interpreted as `2000` through `2069`, while years
`70` through `99` remain in the twentieth century. Its weekday calculation
uses the corrected day count, so Saturday and Sunday correctly use weekend
hours. Regression coverage is in `tests\test_review_calendar.py`; see
[issue #28](https://github.com/n7jti/adventure/issues/28) and
[issue #29](https://github.com/n7jti/adventure/issues/29).

The patched game includes midnight when reporting opening intervals; the
original can omit it. See [issue #32](https://github.com/n7jti/adventure/issues/32).
The interpreter preserves the complete day label in formatted output; see
[issue #31](https://github.com/n7jti/adventure/issues/31).

The patched game corrects "Do yo wish to change the hours?" to "Do you wish
to change the hours?" in its maintenance prompt. See
[issue #37](https://github.com/n7jti/adventure/issues/37) and
`tests\test_adventure_wizard.py`.

The patched `advent.bas` accepts a restart latency of zero, allowing immediate
resumption of a suspended game. Unlike the original, it distinguishes zero
from a blank response, which leaves the current latency unchanged. Positive
values below 45 minutes are still raised to 45. See
[issue #39](https://github.com/n7jti/adventure/issues/39) and
`tests\test_adventure_wizard.py`.

## Maze solver (spoilers)

`tools\maze.py` reads the patched `advent.txt` and finds paths through the
"all different" maze south of the west end of the long hall:

```powershell
python tools\maze.py                          # long hall to the vending machine
python tools\maze.py "twisting maze of little" # from a maze room to both ends
python tools\maze.py 136                      # the same, by room number
python tools\maze.py --map                    # every maze room and exit
```

A room can be given as its description or any part that matches only one
room; case and punctuation are ignored.

Add `--maze alike` for the "all alike" maze, where the pirate hides his
chest:

```powershell
python tools\maze.py --maze alike           # hall of mists to chest and brink
python tools\maze.py --maze alike s e s     # from where those moves leave you
python tools\maze.py --maze alike 57        # from a room number
```

Its rooms share descriptions, so give the moves made from the west end of the
hall of mists, including the move into the maze. A direction with no exit
leaves you in the same room, as in the game. The tool shows routes back to the
hall, to the chest and to the brink of the pit. Routes ignore dwarves, the
pirate and lamp life. Other mazes can be added to the `MAZES` table in the
script.

## Sources and references

- Adventure source:
  [Keith Barnett's BASIC-PLUS port](https://www.ifarchive.org/if-archive/games/source/basic/Adventure_BASIC-PLUS.tgz),
  from the [IF Archive](https://www.ifarchive.org/indexes/if-archive/games/source/basic/).
- DEC BASIC-PLUS Language Manual, July 1975, DEC-11-ORBPB-A-D:
  [archive record](https://archive.org/details/bitsavers_decpdp11rsASICPLUSLangManJul75_11025218),
  [PDF](https://archive.org/download/bitsavers_decpdp11rsASICPLUSLangManJul75_11025218/DEC-11-ORBPB-A-D_BASIC-PLUS_LangMan_Jul75.pdf),
  and [searchable OCR](https://archive.org/download/bitsavers_decpdp11rsASICPLUSLangManJul75_11025218/DEC-11-ORBPB-A-D_BASIC-PLUS_LangMan_Jul75_djvu.txt).

## License

The repository's [license](LICENSE) covers the Python interpreter. The
Adventure BASIC source is included without changing its own licensing.
