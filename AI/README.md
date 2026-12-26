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
Keep the upstream Adventure source intact and prefer general, tested dialect
semantics over game-specific workarounds.

In the walkthrough, **ENTER means press the Enter key**, not type the word
`ENTER` into the game. Do not copy that instruction into the command script.
The game itself also has a motion vocabulary; `HOUSE` is an actual command
that moves from the starting road into the building.

## Checkpoint: 2026-12-26

- Draft PR #2, branch `dev/basic-plus-adventure-startup`, contains the current
  progress. Check its current status before continuing.
- Database initialization and the game-loop handoff work for the tested
  startup. With open hours and the answer `n` to the instructions prompt,
  the first five game commands are `house`, `get lamp`, `xyzzy`, `on lamp`,
  and `e`. The tested locations are 1, 3, 3, 11, 11, and 10; the lamp is
  carried and lit at the final checkpoint.
- The default test suite passes, with the 350-point test explicitly skipped.
  The opt-in full walkthrough **does not pass**. The most recent deterministic
  attempt got past the checkpoint, then encountered problems around the bird,
  snake, and dwarves and ended at 53 points. This is not a verified solution
  or a diagnosis of the cause.
- `adventure_pdp11\walkthrough_350.txt` is an unverified candidate route, not
  proof of a 350-point solution. It contains gameplay commands; the test
  harness supplies the startup answer separately.

## Where to look

- `interpreter\basic.py`: runtime, BASIC-PLUS expressions and statements,
  mapped files, CHAIN, error handling, tracing, debugger, and CLI.
- `interpreter\syntax.py`: lexer, statement splitting, and AST helpers.
- `adventure_pdp11\advent.bas`: entry program, database setup, and one side
  of the CHAIN handoff.
- `adventure_pdp11\advntr.bas`: game loop, commands, travel, and scoring.
- `adventure_pdp11\advent.txt`: source data for locations, travel, vocabulary,
  objects, and messages. The archive and documentation are in the same folder.
- `tests\test_adventure_startup.py`: the proven first-five-command checkpoint;
  its input hook captures state at each prompt and pauses before a sixth move.
- `tests\test_adventure_350.py`: offline subprocess test and final score
  assertion. It is intentionally opt-in until the route works.
- `tests\test_basic_plus_regressions.py`, `tests\test_basic_chain.py`, and
  `tests\test_debug_diagnostics.py`: focused interpreter and diagnostic tests.

The fixture files were moved from `adventure\` without changing their bytes.
Runtime database files and `.pkl` snapshots are generated and ignored. Keep
tests isolated in temporary directories, especially on Windows.

## Reproduce and diagnose

From the repository root in PowerShell:

```powershell
python -m unittest discover -s tests -v
python -m interpreter.basic --test

# This test is expected to fail until the full route works.
$env:ADVENTURE_RUN_350 = "1"
python -m unittest discover -s tests -p test_adventure_350.py -v
Remove-Item Env:\ADVENTURE_RUN_350
```

The integration test fixes the seed to 1, date to `1978-01-03`, and time to
`16:00`. These avoid nondeterministic randomization and off-hours startup
prompts; verify prompt consumption before changing the route. CLI options
include `--seed`, `--date`, `--time`, `--trace`, `--trace-limit`, and
`--state-dump`; use `--debug FILE` for the interactive debugger. The runtime
also offers bounded `enable_trace` events and `state_snapshot()`. Trace and
state dumps can be large: put diagnostic output in a temporary location.

Important prior fixes include mapped-array restoration on file reopen,
`MAT INPUT`'s item count, nested `IF`/`ELSE`, integer versus floating
division, and duplicate execution of function bodies. Their focused tests
should remain green. Some implementation shortcuts remain: for example,
`FNYESX` has a special runtime path and file-backed arrays use pickle
snapshots alongside record buffers. Do not assume these are faithful general
BASIC-PLUS semantics; isolate and test any correction.

## Suggested continuation

1. Reproduce the opt-in walkthrough and identify the first divergence from a
   verified command route, including the bird's location and inventory state.
   The route or prompt alignment may be wrong; do not assume the runtime is
   always the cause.
2. Reduce each suspected interpreter defect to a small BASIC regression test.
   Use trace events and snapshots to inspect commands, locations, arrays,
   CHAIN handoffs, file channels, and error state; fix the underlying behavior.
3. Extend the integration checkpoint incrementally through later encounters.
   Account for deterministic dwarves, pirate, lamp life, and questions without
   weakening normal game logic or fabricating a score.
4. Finish only when the game reports 350 out of 350, the full test passes
   without an opt-in skip, and the focused regressions still pass. Update
   this handoff and the PR as the actual state changes.
