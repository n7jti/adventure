# Adventure interpreter handoff

This is a checkpoint for a future contributor or AI if session context is
lost. Recheck the repository, tests, and PR before relying on status details:
they may have changed since this handoff.

## Goal and scope

Run Keith Barnett's 1977 PDP-11 BASIC-PLUS port of Colossal Cave Adventure
with the Python interpreter, then verify a complete automated 350-point game.
The interpreter started as Microsoft BASIC, but **Microsoft BASIC
compatibility is explicitly a non-goal**. Prioritize the BASIC-PLUS behavior
needed by the game; existing Microsoft-style behavior is not a guarantee.
Keep the upstream source in `adventure_pdp11\` intact. The separate
`adventure_pdp11_patched\` copy contains the documented game-source fix;
prefer general, tested dialect semantics over game-specific interpreter
workarounds.

## Source ownership rule

Never alter any `.bas` file without specific instructions from the user.
Assume the BASIC source is correct unless overwhelming evidence shows
otherwise; evidence alone does not grant permission to edit it. The upstream
unpatched source in `adventure_pdp11\` must never be changed and must remain
byte-for-byte unchanged. If a specifically authorized Adventure source fix
is needed, make it only in `adventure_pdp11_patched\` and add regression
coverage. Prefer a demonstrated interpreter fix when appropriate.

In the walkthrough, **ENTER means press the Enter key**, not type the word
`ENTER` into the game. Do not copy that instruction into the command script.
The game itself also has a motion vocabulary; `HOUSE` is an actual command
that moves from the starting road into the building.

## Checkpoint

- PR #3 was squash-merged into `main` at `ff7e0d3`. Its review fixes have
  been merged into the 350-point branch, `dev/basic-plus-350-walkthrough`.
- The 15 unresolved review threads on PR #2 were reproduced and addressed
  locally with regression tests. GitHub thread status has not been changed.
- Further review covered `RESUME NEXT`, failed and expression-targeted
  `CHAIN`, typed array assignments, and debugger stepping and branch
  locations. Focused regression tests cover these cases.
- Database initialization and the game-loop handoff work for the tested
  startup. With open hours and the answer `n` to the instructions prompt,
  the first five game commands are `house`, `get lamp`, `xyzzy`, `on lamp`,
  and `e`. The tested locations are 1, 3, 3, 11, 11, and 10; the lamp is
  carried and lit at the final checkpoint.
- A default integration test runs the first 37 walkthrough commands through
  `drop gold` with seed 2 and observes an in-play score of 123/350. It inserts
  `score` and `no` only in the harness, verifies five deposited treasures and
  continued play, and checks prompt alignment. The walkthrough uses the
  port's vocabulary `jewelry`, `spices`, and `diamonds`.
- A second seed-2 checkpoint reaches `oil door` on turn 71, verifies the
  door opens and the game reaches the next prompt. Conditional modifiers on
  quoted assignments previously failed because masking strings as whitespace
  truncated the statement; the parser now preserves the boundaries.
- Open date/calendar issues #28 and #29 are scoped to the patched source:
  weekend detection must use the corrected date-window calculation rather than
  the unavailable PDP-11 `SYS` calendar service, and calendar conversion uses
  the `00-69` to `2000-2069` year window. Do not modify the original source
  while resolving them.
- The default full walkthrough test runs with seed 15 and the fixed startup
  clock, and the game reports 350/350 and adventurer grandmaster. The route
  retrieves the axe and throws it at a dwarf to escape the pirate's lair.
  At Witt's End it waits for both cave-closing countdowns and declines the
  hint three times; the final sequence moves the second rod before blasting.
- `walkthrough\walkthrough_350.txt` contains the verified gameplay
  commands and hint answers; the test harness supplies the startup answer
  separately. Changing the route or seed can change random encounters and
  prompt alignment.
- The user approved extending the route beyond spelling and prompt fixes.
  The interpreter previously treated `CLOSED%=-1%` as a `CLOSE` statement;
  recognizing the keyword boundary allows the game to enter the endgame.
- Seed 2 exposes an upstream inventory-count defect after a pirate theft.
  At turn 114, four treasures move to location 114 and the live `HOLDNG%`
  falls from 5 to 1. `ADVENT`'s `FNSETVAR%` closes the mapped files without
  saving `HOLDNG%` in `OTHER%(10%)`; `ADVNTR`'s `FNVARSET%` then restores
  the old value 5. Dropping the lamp leaves the inventory empty, but the
  game still refuses the narrow tunnel because the count is 4. Later, with
  only the lamp, vase, and pillow carried, the count reaches 7 and the game
  refuses to pick up the eggs. A no-theft control and both consequences are
  characterized in `tests\test_adventure_pirate.py`. The original game is
  unchanged. The separate patched `advent.bas` restores `HOLDNG%` from
  `OTHER%(10%)` on entry and saves it before chaining; focused tests verify
  correct inventory and passage behavior. The seed-15 route scores 350/350
  in both versions.

## Where to look

- `interpreter\basic.py`: runtime, BASIC-PLUS expressions and statements,
  mapped files, CHAIN, error handling, tracing, debugger, and CLI.
- `interpreter\syntax.py`: lexer, statement splitting, and AST helpers.
- `adventure_pdp11\advent.bas`: entry program, database setup, and one side
  of the CHAIN handoff.
- `adventure_pdp11\advntr.bas`: game loop, commands, travel, and scoring.
- `adventure_pdp11\advent.txt`: source data for locations, travel, vocabulary,
  objects, and messages. The archive and documentation are in the same folder.
- `adventure_pdp11_patched\`: separate runnable game source with the pirate
  handoff fix; generated game data must remain isolated from the original.
- `walkthrough\`: attributed command file, reproducible run instructions,
  and prompt-and-response transcript of the patched 350-point run.
- `tests\test_adventure_startup.py`: the first-five-command, 100-point, and
  oil-door checkpoints; its input hook captures state at each prompt.
- `tests\test_adventure_pirate.py`: seed-2 pirate handoff, no-theft control,
  and player-visible consequence of the original stale count.
- `tests\test_adventure_350.py`: default offline subprocess test asserting
  the final 350/350 score and grandmaster status.
- `tests\test_basic_plus_regressions.py`, `tests\test_basic_chain.py`, and
  `tests\test_debug_diagnostics.py`: focused interpreter and diagnostic tests.
- `tests\test_review_values.py`, `tests\test_review_file_io.py`, and
  `tests\test_review_control.py`: reproductions for the unresolved review
  threads on PR #2. Check those threads for the original report and status.

The fixture files were moved from `adventure\` without changing their bytes.
Runtime database files and `.json` snapshots are generated and ignored. Keep
tests isolated in temporary directories, especially on Windows.

## Reproduce and diagnose

From the repository root in PowerShell:

```powershell
python -m unittest discover -s tests -v
python -m interpreter.basic --test

# Run the full walkthrough on its own.
python -m unittest discover -s tests -p test_adventure_350.py -v
```

The checkpoint tests fix the date to `1978-01-03` and time to `16:00`; the
first-five-command test uses seed 1, the intermediate checkpoints use seed 2,
and the full walkthrough uses seed 15.
These avoid nondeterministic randomization and off-hours startup prompts;
verify prompt consumption before changing the route. CLI options
include `--seed`, `--date`, `--time`, `--trace`, `--trace-limit`, and
`--state-dump`; use `--debug FILE` for the interactive debugger. The runtime
also offers bounded `enable_trace` events and `state_snapshot()`. Trace and
state dumps can be large: put diagnostic output in a temporary location.

For dialect questions, consult the 1975 DEC BASIC-PLUS Language Manual
(DEC-11-ORBPB-A-D), scanned by Bitsavers:

- Record: https://archive.org/details/bitsavers_decpdp11rsASICPLUSLangManJul75_11025218
- PDF: https://archive.org/download/bitsavers_decpdp11rsASICPLUSLangManJul75_11025218/DEC-11-ORBPB-A-D_BASIC-PLUS_LangMan_Jul75.pdf
- Searchable OCR: https://archive.org/download/bitsavers_decpdp11rsASICPLUSLangManJul75_11025218/DEC-11-ORBPB-A-D_BASIC-PLUS_LangMan_Jul75_djvu.txt

The manual carries a 1975 Digital Equipment Corporation copyright notice,
and the archive metadata does not establish redistribution permission, so
the manual is referenced rather than included here. Section 9.6 says chained
programs communicate through files or core common; section 11.3.2 describes
explicitly closing virtual arrays to write the current buffer, and section
11.4.3 describes file-addressed virtual arrays without stored symbol names.
This supports the handoff diagnosis: a scalar assignment does not update a
separate mapped-array element. The current runtime preserves scalar variables
across `CHAIN`, which is not established by that documentation as general
DEC semantics; changing it would not make the game's explicit stale-array
restore correct. The manual also documents array bounds, integer truncation,
`RESUME`, and `PRINT USING`.

Important prior fixes include mapped-array restoration on file reopen,
`MAT INPUT`'s item count, nested `IF`/`ELSE`, integer versus floating
division, and duplicate execution of function bodies. Their focused tests
should remain green. Some implementation shortcuts remain: for example,
`FNYESX` has a special runtime path and file-backed arrays use JSON
snapshots alongside record buffers. Do not assume these are faithful general
BASIC-PLUS semantics; isolate and test any correction.

## Suggested continuation

Preserve the upstream source byte-for-byte, and make all fixes in the patched
source with focused failing-first regressions. Keep the patched-game
regressions and full-walkthrough assertions green. Reduce independently
demonstrated dialect defects to small BASIC regressions, and update the
corresponding GitHub issue with confirmation, RCA, fix locations, and final
test results before closing it.
