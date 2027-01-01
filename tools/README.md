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
* `--aligned-ram` is for FPGA synthesis. By default a RAM port can start at any byte, as in the
  game, which synthesis tools can only build out of flip-flops. With this option each access
  stays inside one 32-bit word and stores become one write port with a byte mask, so tools can use
  LUT RAM. (Loads still answer in the same tick, so block RAM needs a change to the circuit.) Only use
  it on boards that block misaligned accesses, as `CPU+Board` does: a misaligned one gives
  different results from the game. `python3 tools/regress.py --aligned-ram` tests this export.

## Regression test

    python3 tools/regress.py                       # all suites: 100 normal, 100 fault, 40 device
    python3 tools/regress.py --map flat            # the same, for the board before the memory map
    python3 tools/regress.py --suite normal -n 300 # the full random-program run
    python3 tools/regress.py --suite fault         # only the halt-on-fault cases
    python3 tools/regress.py --suite device        # UART printing, the screen and power-off
    python3 tools/regress.py --suite normal --program 42   # rerun one failing program

Exports `CPU+Board` (the old `V0`), simulates it in Icarus Verilog (`brew install icarus-verilog`) and compares
it tick by tick with a Python RV32IMA reference model: PC, instruction, register write,
writes into the RAM, HOLD and ERROR on every tick, then all registers and the data region of
RAM at the end. Programs are random but seeded, so the same command always runs the same tests.
Memory writes are read off the RAM's own store ports, not the core's pins, so a store the
address decoder blocks shows up as no write.

`--map` picks the address layout the model expects:

* **mmio** (default): the memory map in `todo.md` §8d. The PC resets to `0x80000000`, code
  starts there and data sits at `0x80008000`. Loads, stores and atomics to RAM (bit 31 set)
  work as usual, ones to I/O (`0x10000000`–`0x11FFFFFF`) go to the devices and don't touch
  RAM (unused I/O addresses read 0), and ones anywhere else (`BAD_ADDR`) halt with ERROR and write nothing.
  Fails until the map is wired on the board.
* **flat**: the board before the map is wired. The PC resets to 0, code starts at 0, data
  at `0x8000`, every address goes to RAM and there are no address faults. Same programs and
  results as before `--map` existed.

`--csr` says whether CSR instructions should run or halt:

* **auto** (default): run if `CSR unit`'s `CSR_DATA` is connected to something in `CPU core`,
  else halt. The output says which one it picked.
* **on**: `normal` programs use all six CSR instructions (`todo.md` §8b) and read every CSR back
  at the end. ECALL, EBREAK, MRET, WFI and `funct3` = 4 still halt. `time`/`timeh` aren't tested
  until the timer exists.
* **off**: every SYSTEM instruction halts.

* **normal**: random programs covering every RV32IMA instruction, edge-case operands,
  loops, calls, odd JALR targets, LR/SC success and failure. With `mmio`, also loads,
  stores, LR/SC and AMOs at I/O addresses that stay unused once the UART, timer and
  power-off exist. Each program ends with ECALL.
* **fault**: random code, then one faulting instruction (`--kinds mem,addr,jump,word,illegal,system`;
  `addr`, aligned accesses to unmapped addresses, is `mmio` only). CPU+Board must halt on
  exactly that instruction, write nothing, and set ERROR for `mem`, `addr`, `jump` and `word`
  (but not for `illegal` and `system`).
* **device** (`mmio` only): UART printing, status and key reads, filling the screen past its
  last cell, and power-off. Also checks every write into the screen's text RAM, and the whole
  screen at the end. The export has no keyboard or power button, so real keys and the button
  aren't covered, and only visible characters are printed (newline and backspace aren't
  defined yet).

A failure prints the first mismatching tick and writes the program listing, image and a
side-by-side trace to `build/regress/failures/<suite>[-<kind>]-<seed>/`. Exit code 1 on any failure.

The model in `regress.py` is the spec: when CPU+Board's intended behaviour changes (traps, timer,
devices), change the model and the design constants at the top of the file with it. When the
timer is built, or the cursor handles newline and backspace, add them to the device suite.
