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

## Known issues in the original

After the pirate steals treasure, the original game can restore a stale
inventory count even though the stolen objects have moved to the pirate's
lair. This can prevent the player from passing the narrow tunnel or picking
up items despite having space. The patched copy saves and restores the
count across the module handoff; the original is preserved unchanged.
See [issue #5](https://github.com/n7jti/adventure/issues/5) and
`tests\test_adventure_pirate.py` for the reproduction.

A [user-provided Gemini report](https://share.google/aimode/cjOFygadFP22XaWEP)
discusses this class of bug. Its explanation that this port bypasses `DROP`
does not match the preserved source: the pirate calls `FNDROP%` in
`adventure_pdp11\advent.bas`, BASIC line 10170. The observed mismatch occurs
when the updated `HOLDNG%` is not saved before `ADVNTR` reloads it. The
report's broader historical claims have not been independently verified.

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
