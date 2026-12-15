# Circuit saves in git

Turing Complete stores each component as a compressed binary `circuit.data`, which git
can't diff or merge. This repo uses a **git filter** (`tools/tcsave.py`, wired up in
`.gitattributes`):

* in your folder, `circuit.data` stays the normal binary save the game reads and writes;
* in git (commits, diffs, merges, GitHub), it's stored as readable JSON,
  one line per component and per wire.

The conversion is lossless (format from [save_monger](https://github.com/Stuffe/save_monger),
save version 16), pure Python 3, no dependencies.

## One-time setup (each person, each clone)

    python3 tools/tcsave.py install        # Windows: py tools/tcsave.py install

Do this **right after cloning / pulling this setup, before opening the game**. Until
it runs, the `circuit.data` files in your folder hold JSON text that the game can't read.

## Day to day

Nothing special: build in the game, then `git add` / `commit` / `pull` / `push` as usual
(command line, GitHub Desktop, VS Code all work). `git diff` shows exactly which components
and wires moved. **Close the circuit in the game before pulling**, or the game may save
over what you pulled.

## Merge conflicts

Two people editing different components/wires of the same circuit usually merge
automatically. If git reports a conflict in some `circuit.data`:

1. That `circuit.data` now holds JSON with `<<<<<<<` / `=======` / `>>>>>>>` markers.
   Open it in a text editor and resolve it (each line is one component or wire; often
   "keep both" is right. Mind the comma at the end of each line except the last).
2. `git add` it (refused while markers remain), then `git commit`.
3. The commit hook turns it back into a binary save. Open it in the game to check.

## Commands

    python3 tools/tcsave.py install                       # set up filter + hooks
    python3 tools/tcsave.py fix                           # rebuild saves left as JSON text
    python3 tools/tcsave.py to-json path/circuit.data     # export a copy as path/circuit.json
    python3 tools/tcsave.py to-data path/circuit.json     # build a save from JSON
    python3 tools/tcsave.py check                         # verify round-trip of every .data
    python3 tools/tcsave.py validate                      # what CI runs

CI (`.github/workflows/circuits.yml`) rejects pushes whose stored circuits are invalid,
for example if someone without the filter installed commits a raw binary save.

The game's `circuit_backup_N.data` files are git-ignored (local auto-backups).

## Verilog export

    python3 tools/tc2verilog.py -o build/verilog/rv32ima.v     # every schematic in the repo
    python3 tools/tc2verilog.py --top "RV32IMA ALU" -o alu.v    # one schematic + what it uses
    python3 tools/tc2verilog.py --check                         # only list problems

Each schematic becomes one Verilog module (custom components become instances), with the
same behaviour as the game's own Verilog export. It reads binary saves or the JSON in git, so
CI (`.github/workflows/verilog.yml`) exports straight from a checkout, compile-checks the result
with Icarus Verilog and uploads it as the `verilog` artifact of each run.

* A schematic that uses a custom component that isn't in the repo is skipped (and so is
  everything that uses it). Locally, `--lib ..` lets the tool find components in your other
  schematic folders; in CI, copy the component into the repo.
* Warnings point at likely wiring mistakes: a wire end that touches no pin, or a wire whose
  width differs from the pin it feeds.
* Stateful parts share one `clk` and an active-high `rst`. RAM is byte-addressed but
  stored as 32-bit words: byte `a` is bits `8*(a%4)` and up of `*_mem[a/4]`.
* `--ram-size 2^32` sets the size of every RAM, whatever the save says (the game lags with a
  2^32-byte RAM, so the save uses a small one). CI exports with 2^32. That
  compiles, but use a smaller size, e.g. `--ram-size 2^16`, to simulate.
