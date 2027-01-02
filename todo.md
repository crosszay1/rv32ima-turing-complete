# RV32IMA CPU: TODO

Three parts: **engineering** (§1–§9), **testing** (§10–§15), and **labeling, docs and housekeeping** (§16–§18).
**§0** has the latest simulation results.

Finished items and older status notes are removed. For those, including the §1 signal table, the bug write-ups and
any section number that no longer exists, see the old version: `git show 4c058a8:todo.md`.

### Status (2027-01-01)

**A working single-cycle RV32IMA CPU.** Every RV32IMA instruction gives the right result in simulation (§0),
and no known bugs are open in it. The old top level `V0` is split in two: **`CPU core`** is the CPU, and **`CPU+Board`**
is the board around it (RAM, ports, `CPU core`, `Address decoder`, `Power system` and `UART system`). Components are in `CPU components/...`
and `Board components/...`. Done since 2026-12-12:

- ALU: `Result` reconnected, shifts use only the low 5 bits, and the divider and MULH/MULHSU/MULHU fixed.
- Memory Unit: load path rebuilt, so only one source drives `Output`. It now takes a single 32-bit load input.
- Board: circular dependency gone (`INSTRUCTION` must stay the top RAM port), one RAM shared by code and data,
  ECALL/EBREAK halt, and programs load through the assembler (`CPU+Board/spec.isa`, RV32IMA).
- Jumps: backward branches and jumps fixed.
- A extension: all 9 AMOs, and LR/SC through the new `reservation unit`.
- Halt on faults (§8a), done (2026-12-19/20): a word whose low bits aren't `11` (`BAD_LOW`, which includes 0), a
  misaligned jump target (`BAD_PC`) or a misaligned load/store/atomic (`BAD_MEM`) sets a sticky `ERROR` bit and
  halts, and the halted instruction's register and memory writes are blocked.
- `tools/regress.py` runs in CI on every push (§0).
- `CPU core` has generic memory pins (`Address`, `Write_data`, `Size`, `Read_enable`, `Write_enable`,
  `MEM_ACCESS`, `READ_DATA` in) and debug outputs (`ERROR`, `Current PC`, `INSTRUCTION`). The board drives one
  32-bit RAM load port and, through a size decoder, the 8/16/32-bit store ports.
- Memory map (§8d), done (2026-12-22): the PC resets to `0x80000000`, RAM and I/O are decoded, and an access to an
  address that doesn't exist (`BAD_ADDR`) sets `ERROR` and halts.
- Power-off (§8f), done (2026-12-22): storing `0x5555` to `0x11100000`, or the power button, halts the CPU.
- UART (§8f), mostly done (2026-12-23): key input and the status register are wired, and printed characters show on the
  screen. Newline, backspace and scrolling aren't built.
- CSRs (§8b), storage done (2026-12-28, `3d8f056`): `register unit` in `CSR unit parts` stores the CSRs and the privilege
  bit, and handles the register side of traps and MRET.
- CSR operations (§8b), built inside `CSR unit` (2026-12-29, `dcb5910`): all six work when the unit is simulated alone.
  `CSR unit` is in `CPU core` and makes the halt decision (§8a).
- CSR instructions (§8b), done (2027-01-01, `d0b36e0`): all six work in the whole CPU and are tested by
  `tools/regress.py`, and the assembler knows them (`a0fecc1`). The other SYSTEM instructions still halt.

Not handled yet: newline on the screen, traps and the timer (§8).

### What's next (in order)

1. **Finish the UART (§8f):** try real keys in game, then handle newline, backspace and a full screen.
2. Simulated keyboard in `tools/regress.py` (§8f)
3. Traps and MRET (§8c): the PC redirect first, then ECALL and MRET, then `KILL` and the faults
4. Timer and its interrupt (§8e)
5. Program loading (rest of §8g)

Alongside that: the in-game tests in Part 2.

### What already exists

| Component | Inputs | Outputs | Notes |
|---|---|---|---|
| Instruction Decoder | Instruction (32) | opcode, rd, funct3, rs1, rs2, funct7, funct5, aq, rl, csr_addr | Only slices fields out. It doesn't make any control signals. |
| register unit | Out reg indx A/B, In reg indx, Input enable, Output enable, Input data | Output data A, Output data B | 31 registers. x0 is a constant 0. Debug view: 32 memory probes, not output pins (`0c8277d`). |
| RV32IMA ALU | A, B, Opcode (5 bit) | Result | 10 base ops, M extension (8 ops), A extension unit (SWAP/MIN/MAX/MINU/MAXU). Opcode table in [`docs/ALU/opcodes.md`](docs/ALU/opcodes.md). Delay is **5855**, mostly from the divider. |
| JMP-COND unit mk2 | funct3, rs1, rs2, PC, Imm, Branch, Jump, JALR | New PC, Override | Override = (Branch AND condition) OR Jump OR JALR. New PC = PC + Imm, or `(rs1 + Imm) & ~1` for JALR. Replaces the old `JMP-COND unit` (deleted; mk2 kept its custom ID). In-game tests are in §13. |
| PC register and counter | Ovrw Trigger, Ovrw Value, HOLD | PC, PC+4 | Built from `delay_line_word` + `add` with constant 4. `HOLD` freezes the PC. In `CPU core` it's driven by Halt OR `ERROR` OR the fault signals (§8a) OR the core's own `HOLD` input. Resets to `0x80000000` (`681a18b`). |
| Datapath | ALU result, Memory output, PC+4, IMM (LUI), SC_FAIL, CSR_DATA, WB sel (3) | (unlabeled) | The writeback mux. WB sel: 0 = ALU, 1 = memory, 2 = PC+4, 3 = immediate, 4 = SC result, 5 = old CSR value. |
| reservation unit | isSC, isLR, RS1 | SC_FAIL | Stores the LR address and a valid bit. `SC_FAIL` goes to rd and blocks the store. Any SC clears the reservation. No description. |
| Immediate generator (`Intermediete generator`) | Instruction (32), Format select (3) | Immidiete (32) | B, I, J, S and U sub-components, each feeding a `switch_word` driven by a 3-bit decoder. Format select: **0=B, 1=I, 2=J, 3=S, 4=U**. Values 5–7 aren't used. Has a description. |
| Control unit (`Control unit`) | Opcode (7), Funct3, Funct5, Funct7, REG/MEM HOLD | Imm format, Regwrite, WB sel, ALU opcode, ALU A select, ALU B select, MemWrite, MemRead, Mem size, Address select, Branch, JALR, Jump, IsAMO, IsLr, IsSc, Halt | Opcode class line decoder feeds one decider per signal (in `parts/deciders`). ALU opcode uses the smaller version in `parts/Minified deciders`. Mem size is `funct3[1:0]`. `REG/MEM HOLD` = 1 forces RegWrite and MemWrite to 0 (`68f6e29`). Committed; the draft copy is still in `Control unit parts & drafts/Control unit`. Simulates correctly; in-game tests are in §10. No description. |
| Memory Unit | Read data (32), Address (32), Store Data (32), funct3 (3), Enable, Write | Output (32) | Takes one 32-bit load input (`Read data`, from the board's 32-bit RAM load port via `CPU core`'s `READ_DATA`) and picks the byte or halfword from it by `funct3` and the address. Loads go through 8→32 / 16→32 sign or zero extenders (`funct3[2]`); only one source drives `Output`. Stores go out through `CPU core`'s generic pins to the board's 8/16/32-bit store ports, so SB/SH need no read-modify-write. The old RAM-side outputs (`L_8_ENBL`, `S_32_VAL`, …) still exist and reach `CPU core`'s `L_*`/`S_*` pins, which the board doesn't use. Loads and stores simulate correctly; in-game tests are in §14a. No description. |
| Extenders (`General components/extenders`) | | | 8→32 and 16→32 sign and zero extenders (`b42b786`, shift fix `8e3acb3`), plus the old 32→64 ones moved here. |
| `CPU core` | Instruction, READ_DATA, AMO_DATA, HOLD, ERROR_IN, TIME (64), MITP | PC + FETCH_ENBL, Address, Write_data, Size (2), Read_enable, Write_enable, MEM_ACCESS, AMO_ADDR + AMO_ENBL, ERROR, Current PC, INSTRUCTION | The whole CPU without the RAM. `HOLD` is ORed with the Control unit's Halt into the PC HOLD and REG/MEM HOLD, but doesn't set `ERROR`; on the board the `Power system` drives it. `ERROR_IN` does set `ERROR`; `BAD_ADDR` drives it. `TIME` and `MITP` go to `CSR unit`. The board drives `TIME` from the game's `time` part; nothing drives `MITP` yet (§8e). The old `L_*`/`S_*` pins are left over and unconnected (§8d). |
| `Address decoder` (`Board components/`) | Address, Mem access, Read enable, Write enable | RAM, IO, UART, TIMER, POWER, BAD_ADDR, RAM_LOAD_EN, RAM_STORE_EN | See §8d. `IO` and `TIMER` aren't used yet. |
| `Power system` (`Board components/`) | Write enable, Power, Store data, Power button | HOLD | See §8f. Halts from a register, so the halt starts on the tick after the store. |
| `UART system` (`Board components/`) | ADDRESS, UART, WRITE ENABLE, STORE DATA, Read Enable, Event data, Event waiting | PRINT_ENABLE, PRINT_CHAR, Read next, Read data | See §8f. `Read data` goes to the load mux on `CPU+Board`. |
| `Screen cursor` (`Board components/`) | PRINT_ENABLE | (unlabeled, 12 bits) | The text RAM address for the next character. Goes up by 1 per print and wraps to 0 after 3840. |
| `CSR unit` | INSTRUCTION, PC, RS1, ADDRESS, TARGET, ILLEGAL_OP, BAD_PC, BAD_MEM, BAD_ADDR, IS_LR, HOLD, TIME, MITP | CSR_DATA, KILL, STOP, UNHANDLED, REDIRECT, REDIRECT_PC | See §8a and §8b. `PC`, `ADDRESS`, `TARGET` and `IS_LR` are for traps and aren't used inside yet. `REDIRECT` and `REDIRECT_PC` aren't driven. `CSR_DATA` goes to the `Datapath`. |

---

## 0. Simulation results

### 2027-01-01, commit `905163c`

`tools/regress.py` passes, 240/240 in the default run, locally and in CI. This is the first run where CSR instructions
have to work in the whole CPU instead of halting. `TIME` reads as 0 in the export, and `time`/`timeh` aren't tested.

**Assembler** (`a0fecc1`): the bit patterns of the CSR instructions in `CPU+Board/spec.isa` match the encoder in
`tools/regress.py`. Not loaded in the game yet.

### 2026-12-30, commit `7d07fc2`

`tools/regress.py` passes locally, 240/240 in the default run. CSR instructions are in the model now, but they're still
expected to halt, because `CSR_DATA` isn't connected in `CPU core`.

**`CSR unit` cleanup** (`1763943`, `d351761`): the unit from before (`1bf47f3`) and the current one gave the same outputs on
all 200,000 ticks of random inputs (one-off simulation of the Verilog exports).

### 2026-12-29, commit `1bf47f3`

`tools/regress.py` passes locally, 240/240 in the default run: 100 normal, 100 fault and 40 device (UART printing, the
screen and power-off). It doesn't cover CSR instructions; it still expects them to halt.

**`CSR unit` alone** (one-off simulation of the Verilog export): all six CSR operations write the right value to
`mscratch` and output the old one. Set/clear with `rs1` field 0, `funct3` 0 and 4, and killed instructions write nothing.
`minstret` counts instructions, and stops while `HOLD` is on.

### 2026-12-23, commit `06756c6`

`tools/regress.py` passes with the memory map (`--map mmio`) and the UART on the board: 300/300 normal and 100/100
fault programs in CI. It doesn't test the UART or power-off yet. Those were checked with one-off simulations:

- **UART:** with a simulated keyboard, a program that polls the status and echoes keys read 200 of 200 keys in order.
- **Power-off:** `sw` and `sh` of `0x5555` halt before the next instruction. A load, another value, or a store to the
  UART doesn't halt.

### 2026-12-21, commit `051494c`

`tools/regress.py` passes on `CPU+Board`: CI green, and locally 200/200 programs in the default run (normal and
fault suites). The `fault/word` suite now passes too, thanks to `BAD_LOW`. (Run before the harness got `--map`;
that run is now `--map flat`.)

### 2026-12-19, commit `119fd98`: `tools/regress.py`

The random-program checker is now in the repo: `python3 tools/regress.py` exports `V0`, runs it in Icarus Verilog
and compares it tick by tick with a Python RV32IMA model (PC, instruction, register write, memory writes, HOLD,
ERROR, then all registers and the data region of RAM). See [`tools/README.md`](tools/README.md).

- **Normal suite: 300 programs, 205,826 ticks, no mismatches.** Same coverage as below, plus taken backward
  branches of every type and untaken branches with a misaligned target.
- **Fault suite (100 programs):** misaligned LH/LW/SH/SW/LR/SC/AMO (`BAD_MEM`), misaligned branch/JAL/JALR targets
  (`BAD_PC`), unknown opcodes and SYSTEM instructions all halt on the right instruction with nothing written, and
  ERROR is right. **`word` fails as expected:** words whose low bits aren't `11` (e.g. `0x00100000`,
  `0x00000012`) run, and ones with an unknown opcode (e.g. `0xFFFFFFFC`) halt without ERROR. Only `0` is caught.
  Fixed by `BAD_LOW` (§8a).
- Checked that the harness catches bugs: dropping `BAD_MEM` or `BAD_PC`, ignoring HOLD in the PC, making every
  SC succeed, a wrong byte in V0's 16-bit store wiring, and SRA computed as SRL each fail.

### 2026-12-17, commit `1486154`

Exported with `tools/tc2verilog.py` (1 MB RAM) and run in Icarus Verilog: 79 modules, 0 errors, 115 warnings. `V0`
was compared, tick by tick, with a separate RV32IMA model written in Python: PC, instruction, register writes,
memory writes and Halt.

- **300 random programs, 197,484 instructions, no mismatches.** Covers every RV32IMA instruction: branches taken and
  not taken in both directions, odd JALR targets, every aligned byte/halfword offset, all AMOs, SC success and
  failure, and random `aq`/`rl` bits. Operands include the edge cases (0, −1, `0x7FFFFFFF`, `0x80000000`).
- Control: the same test on `c73b23f` (2026-12-16), which had known jump and AMO bugs, fails in all 16 programs tried.
- Whole programs: `V0/new_program.asm` (now `CPU+Board/new_program.asm`) ends with x31 = 0 (pass), recursive
  Fibonacci(12) = 144, and a bubble sort of 8 signed numbers is correct.
- After reset the PC and all registers are 0.
- Memory Unit: `Enable` = 0 turns off every port and outputs 0. `Write` and `funct3` pick the right port.
- Halt: as of `1486154`, before the §8a fault logic. Run it again (§8a).

The simulation can't show how the **game** treats width mismatches, z-states and out-of-range RAM addresses, so the
in-game tests in Part 2 still matter. Warnings to check in game, in components `CPU core` uses:

- [ ] Nets narrower than the pin, which the game must zero-extend: SLT/SLTU in the `RV32IMA ALU` at (39, −31) and
      (39, −28), `SC_FAIL` in the `Datapath` at (−49, −20), and the constant 4 in the `PC register and counter`.
- [ ] `register unit`: 32-bit nets into 5-bit custom inputs at (8, −112) and (−29, −80), and 5-bit nets into 32-bit
      switches at (−24, −88) and (−33, −80).
- [ ] `Memory Unit`: 3-/4-bit clash on the size decoder at (−110, 89) / (−121, 89).

"Wire end touches no pin" warnings are intentional loose wires (see [`docs/decisions.md`](docs/decisions.md)).

---

# Part 1: Engineering

## 1. Control unit (main decoder): built

Built on 2026-12-01. It's a component that takes `opcode` (7 bits), plus `funct3`,
`funct7` and `funct5` where needed, and outputs every control line the datapath uses.

Opcodes to recognize: `0110011` OP, `0010011` OP-IMM, `0000011` LOAD, `0100011` STORE, `1100011` BRANCH,
`1101111` JAL, `1100111` JALR, `0110111` LUI, `0010111` AUIPC, `0101111` AMO, `0001111` FENCE, `1110011` SYSTEM.

## 5. Memory and load/store unit: built, program loading works

- [x] Build the memory map in §8d.
- [ ] Memory-mapped I/O: power-off, key input and printing to the screen done, timer to do (§8e).

## 6. A extension: memory side (done 2026-12-17)

The A extension unit only does the math. The atomic behavior is built in `CPU core` and the `reservation unit`:

- [ ] Decide whether any store to the reserved address clears the reservation. It's optional on a single
      hart, but simple to add. As built, ordinary stores don't clear it; only an SC does (or a new LR replaces it).

## 7. Timing / clocking decisions

- [ ] After v1 works: replace the ripple-array divider with a carry-lookahead (log-time) divider.
- [ ] **PC stall/enable.** Partly done: the PC has a 1-bit `HOLD` input with a hold mux (`af5281b`,
      `cc926fd`), driven by Halt, `ERROR` and the faults (§8a). AMOs turned out not to need it (§6). A multi-cycle divider would still
      need a sequencer that drives it.
- [ ] **Reset.** Make sure the PC starts at the reset vector and the registers start at 0. In simulation the
      PC resets to `0x80000000` and all registers to 0; check in game.

## 7a. Running on an FPGA

The goal is to put this on an FPGA. The logic in the Verilog export should carry over (one clock, no tri-state
wires). Nothing has been synthesized yet, so size and speed are unknown. To do:

- [ ] Pick the FPGA board. It decides the RAM, the clock speed and whether the CPU fits.
- [ ] **RAM:** fetch, load and AMO all read it in the same tick, but FPGA block RAM answers one clock later. Either add a
      "wait" signal that holds the CPU, or clock the RAM on the opposite edge. Decide before CSRs and traps (§8b, §8c),
      because it changes when an instruction finishes. RAM in the megabytes probably needs an external chip.
- [ ] **Divider:** all 32 steps run in one tick, which forces a slow clock. Make it multi-cycle or faster (§7).
- [ ] **UART:** replace the game's input event part and screen with a serial receiver (with a small queue) and a
      transmitter. Needs the `Print ready` input (§8f).

## 8. System support: CSRs, traps, timer and I/O

Order: see "What's next" at the top. Keep the muxes and
the wiring between blocks at the top level in `CPU core` (or `CPU+Board` for the RAM and devices), as with the rest
of the CPU.

## 8a. Halt on faults

Decided 2026-12-17: illegal opcodes, misaligned loads/stores/atomics and misaligned jump targets all halt. The PC
stays on the faulting instruction, and that instruction writes nothing.

**Built (2026-12-19, `a0ed581`, `52e7223`, `68f6e29`), all in `CPU core` (then `V0`) except the write blocking:**

- **Blank instruction:** `Instruction == 0` ("Instruct blank"). Running off the end of a program into zeroed RAM
  now halts. Replaced by `BAD_LOW` (below).
- **Misaligned jump target:** `BAD_PC = Override AND (New_PC[1:0] ≠ 0)`.
- **`ERROR`:** both faults feed a `register_bit` labeled `ERROR`, so a fault stays latched. The Control unit's
  Halt (now labeled `ECALL/HALT`) and `ERROR` go through an `or_3_bit` into the PC's `HOLD`.
- **Write blocking:** HOLD drives the Control unit's new `REG/MEM HOLD` input, which ANDs `NOT HOLD` into
  RegWrite and MemWrite.

What the CPU did on 2026-12-17, before these commits (rows marked **Now halts** are fixed, checked by `tools/regress.py`):

| Case | Result |
|---|---|
| Any SYSTEM instruction (ECALL, EBREAK, CSR ops, MRET, WFI) | halts, writes nothing |
| Unsupported opcode ending in `11`, e.g. `0xFFFFFFFF` | halts, writes nothing |
| `0x00000000` | ran as `lb x0, 0(x0)`. **Now halts.** |
| Other words with valid `opcode[6:2]` but low bits not `11`, e.g. `0x00100000` | ran as if the low bits were `11` (here, a load). **Now halts** (`BAD_LOW`). |
| Misaligned load or store | went through, across the word boundary. **Now halts** (`BAD_MEM`). |
| `jalr` to address 6 | jumped there and wrote the link register. **Now halts.** |
| Branch with `funct3` = 2 | **not caught**: not taken, keeps going |

**Moved (2026-12-29):** the halt decision is now in `CSR unit`. Behaviour is unchanged. The names below are from before the move.

- In `CSR unit`: `BAD_LOW` (from `INSTRUCTION`), `UNHANDLED = BAD_LOW OR BAD_PC OR BAD_MEM OR BAD_ADDR`, and
  `STOP = KILL = UNHANDLED OR ILLEGAL_OP OR HOLD`.
- Still in `CPU core`: the `BAD_PC` and `BAD_MEM` checks, and the `ERROR` register, which latches `UNHANDLED`. The unit's
  `HOLD` input is the core's `HOLD` pin OR `ERROR`.
- `STOP` goes to the PC's `HOLD`. `KILL` goes to the Control unit's `REG/MEM HOLD` and blocks `Read_enable`.
- `ILLEGAL_OP` is the Control unit's whole `Halt` for now, so it includes SYSTEM except the CSR instructions
  (§8c takes the rest off it).

Still to do:

- [x] **Misaligned access** (built 2026-12-19, in `CPU core`):
      `BAD_MEM = MEMORY ACCESS AND ((Addr[0] AND (size[0] OR size[1])) OR (Addr[1] AND size[1]))`, with
      `size` = the Control unit's `Mem size` and `Addr` = the Address-mux output. `MEMORY ACCESS` is a new Control
      unit output: `MemRead OR` MemWrite from before the `REG/MEM HOLD` gating, so there's no loop. `BAD_MEM` is
      the third input of the fault `or_3_bit`. Simulated: `lw`/`sw`/`lh` misaligned, and LR/SC/AMO at 2, all halt
      with no register or memory write. `lh` at 2, `lb` at 3, an aligned `sw`, and an `add` with an odd result
      all run. `Read_enable` is 0 on a halted tick, so a
      blocked UART load doesn't take a key.
- [x] **Timing of `ERROR`** (checked 2026-12-19 in simulation): HOLD = `fault OR ERROR reg OR Halt`, so the
      combinational fault reaches HOLD on the faulting instruction's own tick. `jalr` to 6, `jal` +6 and a blank
      word all halt with the PC on the faulting instruction and RegWrite = 0. An untaken `beq` with offset 6 runs
      on. HOLD overrides `Ovrw Trigger` in the PC. Caveat for §8c: `IsLr`/`IsSc` aren't gated by HOLD, so a
      faulting LR/SC would still change the reservation.
- [x] **Illegal low bits** (built, `ac6caf6`): `BAD_LOW = NAND(Instruction[0], Instruction[1])` replaces the
      `== 0` check and joins the fault OR with `BAD_PC` and `BAD_MEM`. Catches every word whose low bits aren't
      `11`, including 0.
- [ ] Probes: `ERROR` and `ECALL/HALT` are labeled. Also probe `BAD_PC` and `BAD_MEM` separately.
- [x] **Simulate again** (2026-12-21, §0): `python3 tools/regress.py` passes, `fault/word` included.
- [ ] Tests (simulation, then in game):
  - [ ] Running off the end of a program into zeroed RAM halts at the first zero word.
  - [ ] `lw` at address 2 and `lh` at address 1 halt, rd unchanged.
  - [ ] `sw` at address 2 halts, memory unchanged.
  - [ ] `lh` at address 2 and `lb` at address 3 still work.
  - [ ] `jalr` to address 6 halts, link register unchanged, PC stays on the `jalr`.
  - [ ] An untaken branch with a target offset of 6 keeps going.
  - [ ] ECALL still halts and writes nothing.
- [ ] Later: also halt on bad `funct3` / `funct7` / `funct5` values inside a valid opcode (e.g. a branch with
      funct3 = 2).

## 8b. CSR unit (Zicsr)

**State on 2026-12-28 (`3d8f056`):** the storage is done: `CSR unit parts/register unit`, with separate read and write
`CSR address decoder`s and `64-bit reg with highlow IO` inside it. Checked by simulating the Verilog export: reads and
writes of every CSR, the 64-bit counters (including the carry and the high-half write bug, fixed in `cee2d8d`), the write
enable, `mip`, `time`/`timeh`, trap entry from machine and user mode, and MRET.

**State on 2026-12-29 (`dcb5910`):** the CSR operations are built in `CSR unit` and work in simulation (§0).

**State on 2027-01-01 (`d0b36e0`):** CSR instructions work in the whole CPU (§0). Only the optional privilege checks are left.

To build:

- [x] Store the registers in this table (`register unit`). They reset to 0. Only the bits that matter are kept, except in
      `mstatus`, which stores all 32.

  | Address | Name | Notes |
  |---|---|---|
  | `0x300` | `mstatus` | Only MIE (bit 3), MPIE (bit 7) and MPP (bits 12:11) matter |
  | `0x304` | `mie` | Only MTIE (bit 7) matters |
  | `0x305` | `mtvec` | Trap handler address. Ignore bits 1:0 when jumping |
  | `0x340` | `mscratch` | Plain storage |
  | `0x341` | `mepc` | PC to return to |
  | `0x342` | `mcause` | Why the trap happened |
  | `0x343` | `mtval` | Bad address or instruction |

- [x] Write enable on `register unit` (`29b3c4d`).
- [x] Other values (writes to the read-only ones are ignored):
  - `0x344` `mip`: bit 7 (MTIP) = the timer's "pending" line (§8e), all other bits 0
  - `0x301` `misa`: the constant `0x40101101` (RV32IMA + user mode)
  - `0x306` `mcounteren`: 3 bits, stored but not used for anything yet
  - `0xB00` / `0xB02`: low halves of the writable `mcycle` / `minstret` counters, high halves at `0xB80` / `0xB82`.
    Read-only copies at `0xC00` / `0xC02` / `0xC80` / `0xC82`.
  - `0xC01` / `0xC81`: low / high half of `mtime` (§8e)
- [x] Wire up **`register unit`** inside `CSR unit` for reads and writes (`dcb5910`), and connect all of `CSR unit`'s inputs
      in `CPU core` (`394783d`). The trap and MRET pins are still open (§8c).
- [x] **Drive the write enable:** off when the instruction isn't a CSR op, when it's killed, and for set/clear with
      `rs1` field 0.
- [x] **Drive `64 bit count`:** `NOT KILL`, so on for every instruction and off while the CPU is halted.
      Once traps exist, `KILL` also turns on for a trapped instruction, so `mcycle` will skip that tick too. It
      should count it; `minstret` shouldn't.
- [x] Delete the unconnected 8-bit delay line in `CSR unit` (`1763943`).
- [x] Any other CSR reads as 0 and ignores writes. The spec says to trap; this is
      simpler, and can be tightened later.
- [x] Add a **privilege** register next to them. Built as 1 bit, inverted: 0 = machine, 1 = user, so it resets to
      machine mode. It isn't a CSR, so
      programs can't read it directly.
- [x] Decode the instructions (`dcb5910`): opcode `1110011` with `funct3` ≠ 0 and ≠ 4. `CSR unit` takes the
      CSR address straight from the instruction, so the Instruction Decoder's `csr_addr` isn't used.

  | funct3 | Instruction | New CSR value |
  |---|---|---|
  | 1 / 5 | CSRRW / CSRRWI | `x` |
  | 2 / 6 | CSRRS / CSRRSI | `old OR x` |
  | 3 / 7 | CSRRC / CSRRCI | `old AND NOT x` |

  - `x` is rs1's value, or for funct3 5–7 the 5-bit `rs1` field itself, zero-extended
  - rd always gets the **old** value
  - CSRRS/CSRRC and their immediate forms don't write the CSR when the `rs1` field is 0
  - `funct3` = 4 is illegal (it writes nothing now; trapping on it is part of §8c)
- [x] Control unit: RegWrite is on for CSR instructions, `SYSTEM AND funct3[1:0] ≠ 0` (`387a376`, `a8e054f`).
- [x] Control unit: CSR instructions are off `Halt` (`8c9a0d5`). ECALL, EBREAK, MRET, WFI and the illegal `funct3` = 4
      keep halting until traps exist (§8c): every `tools/regress.py` program ends with an ECALL that has to halt.
      `Halt` still goes to `CSR unit`'s `ILLEGAL_OP` (the unit finds `BAD_LOW` itself).
- [x] `Datapath`: the old CSR value is **WB sel = 5** (`c0a8024`), connected to `CSR_DATA` in `CPU core` (`d0b36e0`).
- [ ] Optional, privilege checks: trap (cause 2) when user mode accesses a machine CSR (address bits 9:8 ≠ 0) or runs MRET,
      and when it reads a counter that `mcounteren` doesn't allow. Nothing stops these now. Only needed to protect against
      untrusted user code.

## 8c. Traps and MRET

A trap jumps to the handler at `mtvec` instead of finishing the current instruction. It all happens in one tick.

- [ ] Detect each cause:

  | `mcause` | When | `mtval` |
  |---|---|---|
  | `0x80000007` | Timer interrupt (§8e) | 0 |
  | 0 | Misaligned jump target (`BAD_PC`, §8a) | the target |
  | 1 | PC outside RAM (`NOT PC[31]`; no pin for it) | the PC |
  | 2 | Illegal instruction | the instruction |
  | 3 | EBREAK (`0x00100073`) | the PC |
  | 4 | Misaligned load or LR (`BAD_MEM`, §8a) | the address |
  | 5 | Load or LR from an address that doesn't exist | the address |
  | 6 | Misaligned store, SC or AMO (`BAD_MEM`, §8a) | the address |
  | 7 | Store, SC or AMO to an address that doesn't exist | the address |
  | 8 | ECALL (`0x00000073`) in user mode | 0 |
  | 11 | ECALL in machine mode | 0 |

  If several apply, the timer interrupt wins, then cause 1, then the rest. For
  misaligned and missing at once, pick either.
- [x] **Trap inputs on `register unit`:** `Trap PC`, `Trap cause` and `Trap value` go into `mepc`, `mcause` and `mtval`.
- [ ] **On a trap**, on the same clock edge (all but the PC is built in `register unit`,
      once `CSR unit` drives its trap pins):
  - `mepc` = the **current** PC (not PC+4; the handler adds 4 itself after an ECALL)
  - `mcause` and `mtval` from the table
  - `mstatus`: MPIE = old MIE, MIE = 0, MPP = old privilege
  - privilege = machine (the bit is 0, §8b)
  - PC = `mtvec` with bits 1:0 cleared
- [ ] **Turn the §8a faults into traps:** send their signals here instead of to `HOLD`, and
      keep them from setting the `ERROR` register.
- [ ] **Cancel the trapped instruction:** reuse §8a's write blocking and extend it. No register write, memory write,
      reservation change, CSR instruction write or I/O access. Otherwise an interrupted instruction runs twice.
      This is the `KILL` output. It can't be `HOLD`, which also freezes the PC. LR/SC reservation changes aren't gated by
      anything today.
- [ ] **MRET** (`0x30200073`; the `mstatus` and privilege parts are built in `register unit`): PC = `mepc`, MIE = MPIE, MPIE = 1, privilege = MPP, MPP = 0.
- [ ] **WFI** (`0x10500073`): make it a NOP, which the spec allows.
- [ ] Illegal instructions: at minimum, trap on any opcode not listed in §1 (including §8a's `BAD_LOW`) and on any
      other SYSTEM encoding.
- [ ] PC input: add `mtvec` and `mepc` as sources in front of `Ovrw Value`, with a trap or MRET forcing
      `Ovrw Trigger` on (`REDIRECT` and `REDIRECT_PC`). `mtvec` and `mepc` come out of `register unit` as 30 bits, so shift
      them left by 2. Put the mux after the `BAD_PC` check, or it makes a loop.
- [ ] Take the rest of SYSTEM (ECALL, EBREAK, MRET, WFI, `funct3` = 4) off Halt. Halt then comes only from the power-off register (§8f).
- [ ] Watch for a new circular dependency: don't swap out the fetched instruction when a trap fires. Let it decode and
      block its writes. Compute the faults from signals before `KILL` is applied (`MEM_ACCESS` already is).

## 8d. Memory map and address decoder

| Address | What |
|---|---|
| `0x10000000`–`0x100000FF` | UART (§8f) |
| `0x11004000`, `0x11004004` | `mtimecmp`, low and high half (§8e) |
| `0x1100BFF8`, `0x1100BFFC` | `mtime`, low and high half (§8e) |
| `0x11100000` | Power-off / reboot (§8f) |
| `0x80000000` and up | RAM |

**Built (2026-12-22):** `Board components/Address decoder`, on `CPU+Board`. Inputs: `Address`, `Mem access`,
`Read enable`, `Write enable` (from `CPU core`). Outputs:

- `RAM` = `Address[31]`
- `IO` = `Address[31:25] == 8` (`0x10000000`–`0x11FFFFFF`)
- `UART` = `Address[31:8] == 0x100000`, `TIMER` = `Address[31:16] == 0x1100`, `POWER` = `Address[31:16] == 0x1110`
- `BAD_ADDR` = `Mem access AND NOT (RAM OR IO)`
- `RAM_LOAD_EN` = `RAM AND Read enable`, `RAM_STORE_EN` = `RAM AND Write enable`

- [x] `RAM_LOAD_EN` drives the RAM's 32-bit load port, and `RAM_STORE_EN` the store ports through the size decoder. The
      `AMO LOAD` port is gated by bit 31 of its own address.
- [x] `BAD_ADDR` goes to `CPU core`'s `ERROR_IN`, so it halts and latches `ERROR`. Later it becomes traps 5/7 (§8c).
- [x] The PC resets to `0x80000000`.
- [x] A mux picks RAM or device data for loads.
- [ ] The RAM ports still get the full address, although the RAM is much smaller than 2 GB. The export cuts it down by
      itself; **check what the game does**.
- [ ] Remove the leftover `L_*` / `S_*` pins from `CPU core`, and the Memory Unit outputs behind them. (The unused load
      ports on the RAM are gone.)
- [x] `tools/regress.py` models the map: `--map mmio` is the default.
- [ ] RAM size: try 16 MB in game and measure the tick rate again (it was 50 kHz with the small RAM).
- [ ] Existing test programs use data addresses like `0x400`, which would now trap. Change them to
      `0x80000400` and so on.

## 8e. Timer

Only the time source is there: the game's `time` part drives `TIME` on `CPU+Board` (2027-01-01, `d8416fe`). The address
decoder's `TIMER` output isn't connected. The CPU side is ready: `CPU core` has `TIME` and
`MITP` input pins, wired through `CSR unit` to `register unit` (`394783d`).

- [ ] **`mtime`**: a 64-bit counter. Add 1 every tick, so time is measured in instructions. Decide whether the `time` part
      replaces it; `TIME` and the `mtimecmp` comparison must use the same source.
- [ ] **`mtimecmp`**: a 64-bit register written as two 32-bit halves. Reset it to all ones so nothing fires at boot.
- [ ] Pending = `mtime >= mtimecmp`, compared as **unsigned** 64-bit. It's a level, not a latch: it turns off when
      a program writes a later `mtimecmp`.
- [ ] Connect `mtime` and pending to `CPU core`'s `TIME` and `MITP` on `CPU+Board`.
- [ ] Take the interrupt when pending AND `mie` bit 7 AND (`mstatus.MIE` OR privilege = user).

## 8f. UART and power-off

**UART** (`Board components/UART system`, wired on `CPU+Board` in `836b9d9`):

- [x] **Input:** a load from `0x10000000` returns the next key and **consumes** it (0 if there isn't one). Only a load
      that really runs consumes a key.
- [x] **Status:** a load from `0x10000005` returns `0x60` (ready to send), plus bit 0 = 1 if a key is waiting.
- [x] All other UART addresses read 0 and ignore writes. No UART interrupt; programs poll it.
- [ ] Try real keys in game. This relies on the input event part giving the key in the same tick as `Read next`.
- [ ] Change the `UART` input pin from 32 bits to 1 bit.
- [x] **Output:** a store to `0x10000000` prints its low byte on the 96×40 screen (2026-12-23): `Screen cursor` gives the
      address, and a second RAM on `CPU+Board` holds the text.
- [ ] **Newline, backspace and a full screen.** The cursor only moves forward one cell and wraps to the top after 3840
      characters; control characters are stored like any other. Decide what a full screen does (scroll or wrap).
- [ ] Try `CPU+Board/asm/vibecoded_tetis.asm` in game. It's loaded on the board now, and uses both the keys and the screen.
- [ ] Add a `Print ready` input for the FPGA (§7a) and show the `0x60` only when it's on. Tie it to 1 in the game.

**Power-off** (`Board components/Power system`):

- [x] A store of `0x5555` to `0x11100000`, or the power button, halts the CPU.
- [ ] Try the button in game. The export treats it as never pressed.
- [ ] Reboot: a store of `0x7777` should reset the CPU. For now it does nothing.

**Tests:**

- [x] UART printing, the screen and power-off are in `tools/regress.py` (`--suite device`).
- [ ] Add a simulated keyboard to it, so key reads and the status bit are tested with a key waiting.

## 8g. Reset and program loading

- [x] The PC resets to `0x80000000`, the start of RAM.
- [ ] Boot arguments: x10 (`a0`) = 0 (the CPU number), and x11 (`a1`) = an address the program can look for data at.
      Either give x11 a reset value or run a few boot instructions first.
- [ ] Load raw binary files of a few MB into the game's RAM at chosen addresses. The current program loader uses the
      assembler, so find out how.

## 8h. Tools

- [x] Add CSRRW/S/C and CSRRWI/SI/CI to `CPU+Board/spec.isa` (`a0fecc1`), with the `csrr`/`csrw`/`csrs`/`csrc` shorthands.
      CSRs can be given by name or number.
- [ ] Try the CSR instructions in the game's assembler.
- [ ] Add MRET and WFI to `CPU+Board/spec.isa` (with §8c; they still halt).
- [x] Add the CSRs and all six CSR instructions to the model in `tools/regress.py` (`7d07fc2`). Tested by
      default since `CSR_DATA` was connected (`d0b36e0`); `--csr on` / `off` overrides that.
- [ ] Add traps, MRET and WFI to the model (§8c). It still expects ECALL, EBREAK, MRET and WFI to halt.
- [ ] Add `time` / `timeh` and a pending `mip` to the model once the timer exists (§8e).
- [x] `tc2verilog.py` exports a board with the push button, the keyboard (input event part) and the `time` part
      (`905163c`). They're left out, so the button is never pressed, no key is ever waiting and `TIME` is 0.

## 9. Top-level CPU

- [ ] Add debug outputs (PC, current instruction, x1–x31 or a selectable register, halt) so the CPU can be
      watched in TC. Mostly done: the register unit's 32 memory probes (`0c8277d`) are linked to the RAM
      (`008f23b`), and `CPU core` outputs `ERROR`, `Current PC` and `INSTRUCTION` (`ecf636e`, `f6cc108`). Halt
      (`ECALL/HALT`) itself isn't an output yet.

---

# Part 2: Testing

Everything in §10–§14 is already correct in simulation (§0). These boxes are for the **in-game** tests, except §14b,
which isn't built yet.

## 10. Control unit

- [ ] **Test every output** for each opcode class against the signal table in §1, one instruction class
      at a time.
- [ ] Check in-game that **Halt** fires exactly when intended (§8a, §16).

## 11. ALU opcode decider

The mapping from (opcode, funct3, funct7, funct5) to the ALU's 5-bit opcode is the **ALU opcode**
decider (minified version). Opcode table: [`docs/ALU/opcodes.md`](docs/ALU/opcodes.md). Test each case:

- [ ] OP (`0110011`, funct7 `0000000` or `0100000`): ADD/SUB, SLL, SLT, SLTU, XOR, SRL/SRA, OR, AND.
- [ ] OP with funct7 = `0000001`: MUL, MULH, MULHSU, MULHU, DIV, DIVU, REM, REMU.
- [ ] OP-IMM: **funct7 must be ignored**, except bit 30 for SRLI/SRAI. Otherwise an ADDI with a
      negative immediate decodes as SUB. Also, SLLI/SRLI/SRAI shift by the immediate's low 5 bits.
- [ ] LOAD / STORE / AUIPC / JALR: force ADD (to compute the address or PC+imm).
- [ ] AMO (funct5): AMOADD → ADD, AMOXOR → XOR, AMOAND → AND, AMOOR → OR,
      AMOMIN/MAX/MINU/MAXU → the A unit's ops, AMOSWAP → SWAP. LR/SC → ADD with B=0, or pass rs1
      straight through as the address.

## 12. ALU results

- [ ] Check the ALU's result for every op, including DIV/REM by zero, `0x80000000 / -1`, shifts by 32 or more, and
      SLT vs SLTU at `0x7FFFFFFF` / `0x80000000`.
- [ ] Check one MULHU (`0xFFFFFFFF × 0xFFFFFFFF` → `0xFFFFFFFE`) to confirm that the game's auto-width `mul` gives a
      64-bit product.

## 13. JMP-COND unit

- [ ] Confirm `Shift` is the already sign-extended B/J immediate, with bit 0 = 0 (so no extra shift is
      applied inside).
- [ ] Run the branch tests: BEQ, BNE, BLT, BGE, BLTU, BGEU, each taken and not taken, with forward and
      backward offsets.
- [ ] Check gating: with Branch = Jump = JALR = 0, `Override` stays 0 for every funct3 and rs1/rs2.
- [ ] JAL: `Override` = 1 and New PC = PC + J-imm, forward and backward.
- [ ] JALR: New PC = `(rs1 + I-imm) & ~1`, including an odd sum (bit 0 must be cleared) and a negative imm.

## 14a. Memory unit

- [ ] LB / LH / LW / LBU / LHU at each byte offset, with values that have the top bit set (e.g. `0x80`,
      `0xFF`, `0x8000`), to check sign vs zero extension.
- [ ] SB / SH / SW, then read back as a word to check only the right bytes changed and the byte order is
      little-endian.
- [ ] Check that `Enable` = 0 does nothing and that `Write` picks store vs load.

## 14. Register unit timing

- [ ] Check that a register write and a register read in the same tick behave as intended. Example:
      `addi x1,x1,1` must read the old x1 and write the new one.

## 14b. System support (§8)

- [ ] CSR instructions: all six forms return the old value. CSRRS/CSRRC with x0 don't write. `rd` = `rs1` works.
- [ ] ECALL → handler → `mepc` + 4 → MRET continues at the next instruction, from both machine and user mode.
- [ ] `mcause`, `mepc` and `mtval` are right for every cause in §8c.
- [ ] A trapped load, store or AMO changes nothing in the registers or memory.
- [ ] Timer: fires when `mtime` reaches `mtimecmp`, doesn't fire with MIE = 0 in machine mode, and does fire in user
      mode. A counting loop interrupted many times still gets the right total.
- [ ] `mtime` and `mtimecmp` compare correctly when the low half carries into the high half.
- [ ] UART: print a string, then echo typed keys with none lost or repeated.
- [ ] I/O loads and stores don't touch RAM.

## 15. Whole-CPU test programs

- [ ] For compiled C and `riscv-tests`, set up a toolchain (`riscv64-unknown-elf-gcc -march=rv32ima -mabi=ilp32` or an online assembler) plus
      a script to turn the output into a format TC's program component accepts.
- [ ] Write small in-game test programs, one per instruction group: arithmetic, immediates, LUI/AUIPC, branches,
      JAL/JALR (function call + return), loads and stores at every size and offset, M ops, and A ops
      (LR/SC success and failure, each AMO). Started: the first program covered ADDI,
      ADD, SUB and MUL. `CPU+Board/new_program.asm` (was `V0/new_program.asm`) is now the A-extension test: AMOADD, AMOMIN, AMOMINU and LR/SC pass
      in game (2026-12-17). Still to test: AMOSWAP, AMOXOR, AMOAND, AMOOR, AMOMAX, AMOMAXU.
- [ ] Port or adapt the official `riscv-tests` (rv32ui, rv32um, rv32ua) once the basics work.
- [ ] Write a full program and run it in game: Fibonacci, or a sort over an array in RAM. (Both work in simulation, §0.)

---

# Part 3: Labeling, docs and housekeeping

## 16. Documentation

- [ ] Write down exactly when **Halt** fires: the table and "Built" list in §8a, and what `ERROR` vs `ECALL/HALT` means.
      Once §8c is built, all of these trap instead, and only power-off (§8f) halts.
- [ ] Write down what **Address select** means. In `CPU core` it drives the `Address mux`: 1 = rs1 (AMO/LR/SC),
      0 = ALU result (normal loads/stores). **Branch** is also a raw class line.
- [ ] Write down that `aq` / `rl` are ignored, since this is a single in-order core.
- [ ] Add a root `README.md`: project overview, the component list, a link to the ALU opcode table in
      `docs/ALU/opcodes.md`, and the control-signal table from §1.

## 17. In-game labels and descriptions

- [ ] Label the unlabeled pins: inputs and outputs of the B/I/J/S/U-type units, and the outputs of the A extension
      unit, the M extension, the `Datapath`, the 8→32 / 16→32 extenders and the control unit's deciders.
- [ ] Add a description to the control unit listing every output and its encoding (especially
      WB sel, ALU A/B select and Imm format).
- [ ] Fill in the ALU description (right now it just says `"The RV ALU"`), including the opcode table,
      so it's visible in-game.
- [ ] Add descriptions to the components that have none: register unit, the A extension unit, the
      `Datapath`, the `reservation unit`, and the Memory Unit (pins, and that `funct3` selects size and signedness).

## 18. Housekeeping

- [ ] Finish the "Intermediete" → "Immediate" rename. The parts folder is now
      `Immediate Generator (parts & drafts)`, but the finished component is still
      `CPU components/Intermediete generator` (and the draft inside the parts folder is too). Its output pin
      and description also spell it "Immidiete". Check in-game that nothing that depends on it breaks.
- [ ] Delete `CPU components/Memory Unit/spec.isa`. It's TC's sample ISA file (mov/jmp), not part of
      this project. (`CPU+Board/spec.isa` is the RV32IMA definition, so keep it.)
- [ ] Decide whether to keep the draft `Control unit parts & drafts/Control unit` now that the finished
      copy lives in `CPU components/Control unit`, or delete it so the two don't drift apart.
