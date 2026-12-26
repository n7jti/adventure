# adventure
This repo contains an AI generated Pythong Basic Interpreter build specifically to run the 1977 version of Adventure for the PDP 11

The license text file only covers the python interpreter.  The license for the adventure basic source itself is left untouched. 

## Dialect scope

The interpreter targets the PDP-11 BASIC-PLUS dialect needed by Adventure.
Although it started from a Microsoft BASIC interpreter, Microsoft BASIC
compatibility is a **non-goal** and does not constrain BASIC-PLUS behavior.

## Current status

The BASIC-PLUS interpreter initializes Adventure and runs the first five game
commands in the automated startup test. Full gameplay and the 350-point
walkthrough are not yet supported; later commands may fail.

Run the game from the repository root with Python:

```powershell
python -m interpreter.basic adventure_pdp11\advent.bas
```

Adventure creates its database files alongside the source files. The
interpreter also supports `--debug FILE`, `--trace FILE`, `--state-dump FILE`,
and the deterministic `--seed`, `--time HH:MM`, and `--date YYYY-MM-DD`
options.

Run the regression tests with:

```powershell
python -m unittest discover -s tests -v
python -m interpreter.basic --test
```

The unfinished 350-point test is skipped by default. To run it explicitly
and see current progress:

```powershell
$env:ADVENTURE_RUN_350 = "1"
python -m unittest discover -s tests -p test_adventure_350.py -v
```
