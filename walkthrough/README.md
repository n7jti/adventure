# Adventure walkthrough

# !! Spoiler Alert !!

These full walthroughs contain serious spoilers!!

`walkthrough_350.txt` contains player commands and answers, one per line.
`walkthrough_350_transcript.txt` records a successful run of the patched game,
including the game's prompts and responses. Entries marked `[Player: ...]`
show supplied input; all other text is game output. The transcript contains
spoilers.

The route is adapted from [Sean L. Palmer's 350-point walkthrough](https://github.com/wh0am1-dev/adventure/blob/master/walkthroughs/walkthrough2.txt),
which its author released to the public domain. The route was adjusted for
the BASIC-PLUS port, its vocabulary, and a reproducible automated run.
The source walkthrough is annotated but is not a prompt-by-prompt transcript.

## Run the walkthrough

From the repository root in PowerShell, create a fresh temporary game
directory and feed the commands to the patched version:

```powershell
$game = Join-Path ([System.IO.Path]::GetTempPath()) ([System.IO.Path]::GetRandomFileName())
New-Item -ItemType Directory -Path $game | Out-Null
Copy-Item adventure_pdp11_patched\advent.bas,adventure_pdp11_patched\advntr.bas,adventure_pdp11_patched\advent.txt $game
(@('n') + @(Get-Content walkthrough\walkthrough_350.txt)) |
    python -m interpreter.basic (Join-Path $game 'advent.bas') --seed 15 --date 1978-01-03 --time 16:00
```

The initial `n` answers the game's instructions question; it is not part of
the command file. The file includes later answers to the game's questions.
`ENTER` in external walkthrough prose means press the Enter key, not type
the word `ENTER`.

Seed **15**, date `1978-01-03`, and time `16:00` are verified with this
route for both `adventure_pdp11_patched\` and the unmodified
`adventure_pdp11\` source. The game reports 350/350 and adventurer
grandmaster. The transcript records the patched version under those same
settings. Tests use fresh temporary directories to avoid reusing generated
game databases.

Other seeds can change dwarf and pirate encounters, prompt timing, and the
commands needed to finish. Seed 2 is used for shorter checkpoints and the
pirate regression; it is not verified for this complete route. For interactive
play, respond to events as they occur rather than assuming this fixed route
will work unchanged.
