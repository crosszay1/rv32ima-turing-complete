# RV32IMA CPU: TODO

The list has three parts: **engineering** (§1–§9), **testing** (§10–§15), and **labeling, docs and
housekeeping** (§16–§18). **§0** lists the bugs found in the Verilog export review on 2026-12-11. Fix those first.

Update 2026-12-11 (`a34dc60`): fixed the `32-bit maker` bit-0 bug, the RAM endianness, the inverted Memory Unit
`Enable`, the width mismatches and the loose wire ends (§0a/§0b). The rest of §0a is still open. Component
delays went **up** in the same commit (ALU 5855 → 13269, `V0` 5892 → 13287); see §0b.

Update 2026-12-12 (`edd11c8`): fixed all three `tc2verilog.py` bugs (§0d). A re-export of `edd11c8` (§0e) found
a few more things to check in game. Loose wire ends are intentional (see [`docs/decisions.md`](docs/decisions.md)).

Update 2026-12-12 (review of `06fddea`): every item was checked against a new export plus simulations. Two new
bugs came out of `a34dc60`: the **ALU `Result` pin isn't connected** (the ALU always outputs 0), and the
**Memory Unit's indexers cut down the load address**, not the load data. Both are in §0a; fix the ALU first,
since no ALU or whole-CPU test means anything until then. Stale items in §3–§18 were updated.

Update 2026-12-12 (`a469189`, `d1d6617`, `77dcb81`): **both new bugs are fixed** and checked in simulation.
The ALU `Result` is reconnected (`1 + 2` = 3; the ALU delay is back to 5855 and `V0` is at 5965). The Memory
Unit's indexers now sit on the load data, so every port gets the full address. The instruction delay line
and Halt were fixed in `V0`. Still open in §0a: the JMP negative offset, JALR `& ~1`, AMOs and SC.W.

Update 2026-12-15: **`V0` is single-cycle and the circular dependency is gone** (confirmed in game). The
`INSTRUCTION` load port moved to the top of the RAM stack, so the instruction register, flush mux and halt
hold mux were removed. Code and data share one RAM, so there's no separate instruction memory to build (§5).
Still open in §0a: the JMP negative offset, JALR `& ~1`, AMOs and SC.W.

Update 2026-12-16 (`fc224b5` → `c73b23f`): **`V0` has a program loader and a rebuilt Memory Unit load path.** The
RAM is in assembler mode with an RV32IM `spec.isa` and a first test program attached (§5, §15), and it's linked to
the register probes. The Memory Unit no longer shorts its load outputs together (§0a). Checked by simulating
all of `V0` (§0e). The same four items in §0a are still open; JMP negative offsets and JALR come first, since
loops and function returns don't work without them.

Update 2026-12-17 (`3209c5e`, `0ca199a`, `e35c50b`): **jumps work.** The JMP unit's negative offsets are fixed, and
the JALR `& ~1` bug turned out to be a `tc2verilog.py` bug, not a circuit bug (§0a, §0d). Backward loops and
function call/return run correctly in a simulation of all of `V0`. Still open in §0a: AMOs and SC.W.

Update 2026-12-17 (`d2ee441` → `355dd22`): **the A extension is done.** `V0` has an `AMO LOAD` port, AMOs store the
ALU result, and the new `reservation unit` handles LR/SC (§6). The test program in `V0/new_program.asm` passes in
game: AMOADD, AMOMIN, AMOMINU, and LR/SC success and failure. That closes the AMO and SC.W bugs in §0a.

Update 2026-12-17: **the next goal is system support**: CSRs, traps, a timer interrupt and memory-mapped I/O. The
full plan is in §8.

Status as of 2026-12-05. The **JMP-COND unit** now handles gating, JAL and JALR (`JMP-COND unit mk2`,
`c6f3c87`); it still needs testing (§13). The **memory unit** is built (`5bbddc8` → `b415bae`): a byte-addressed,
little-endian 2^32-byte RAM with 8/16/32-bit load and store ports, picked by `funct3`, with new 8→32 and
16→32 sign/zero extenders for LB/LH/LBU/LHU (see §5). The register unit got debug outputs (`0c8277d`).
The **control unit** is built, fixed up (`04e2180`, `db51713`) and committed as
its own component in `Project components/Control unit`. It still needs to be tested signal by signal. The **ALU opcode table** is now written down in
[`docs/ALU/opcodes.md`](docs/ALU/opcodes.md), and the slow-divider decision is in
[`docs/decisions.md`](docs/decisions.md). The **immediate generator** was finished on 2026-11-29, and
the PC component now has a **PC+4** output.

### What's next (in order)

0. Fix the bugs in §0 (found 2026-12-11 by exporting `f0fac81` to Verilog and simulating it). Five are fixed
   in `a34dc60`; the ALU `Result`, the Memory Unit load addresses, the instruction delay line and Halt were
   fixed 2026-12-12, the Memory Unit load path 2026-12-16, and the JMP negative offsets 2026-12-17 (the JALR
   `& ~1` bug was an export error). AMOs and SC.W were fixed 2026-12-17 too.
   Next up: halt on illegal opcodes and misaligned accesses/jumps (§8a).
1. Test every decider against the signal table in §1 (see §10), and test the memory unit (§14a).
2. ~~Fix the JMP-COND unit (§3: gating, JAL, JALR).~~ Done in `JMP-COND unit mk2` (`c6f3c87`). Test it (§13).
3. ~~Set up the shared RAM in `V0`: size and program loading (§0b, §5).~~ Done 2026-12-15. ~~Finish the datapath
   muxes (§4).~~ Done 2026-12-17.
4. ~~Add the missing **load signedness** output to the control unit.~~ Not needed: the memory unit takes
   `funct3` directly.
5. ~~Build the memory / load-store unit (§5).~~ Done 2026-12-04.
6. **Build system support (§8)**, in this order:
   0. Fault detection (§8a); traps reuse its signals
   1. CSR unit and CSR instructions (§8b)
   2. Traps and MRET (§8c)
   3. Memory map and address decoder (§8d)
   4. Timer and its interrupt (§8e)
   5. UART and power-off (§8f)
   6. Reset and program loading (§8g)

### What already exists

| Component | Inputs | Outputs | Notes |
|---|---|---|---|
| Instruction Decoder | Instruction (32) | opcode, rd, funct3, rs1, rs2, funct7, funct5, aq, rl, csr_addr | Only slices fields out. It doesn't make any control signals. |
| register unit | Out reg indx A/B, In reg indx, Input enable, Output enable, Input data | Output data A, Output data B | 31 registers. x0 is a constant 0. Debug view: 32 memory probes, not output pins (`0c8277d`). |
| RV32IMA ALU | A, B, Opcode (5 bit) | Result | 10 base ops, M extension (8 ops), A extension unit (SWAP/MIN/MAX/MINU/MAXU). Opcode table in [`docs/ALU/opcodes.md`](docs/ALU/opcodes.md). `Result` was unconnected in `a34dc60` and reconnected in `a469189` (see §0a). Delay is **5855**, mostly from the divider. |
| JMP-COND unit mk2 | funct3, rs1, rs2, PC, Imm, Branch, Jump, JALR | New PC, Override | Override = (Branch AND condition) OR Jump OR JALR. New PC = PC + Imm, or `(rs1 + Imm) & ~1` for JALR. Replaces the old `JMP-COND unit` (deleted; mk2 kept its custom ID). **Not yet tested.** |
| PC register and counter | Ovrw Trigger, Ovrw Value | PC, PC+4 | Built from `delay_line_word` + `add` with constant 4. |
| Immediate generator (`Intermediete generator`) | Instruction (32), Format select (3) | Immidiete (32) | B, I, J, S and U sub-components, each feeding a `switch_word` driven by a 3-bit decoder. Format select: **0=B, 1=I, 2=J, 3=S, 4=U**. Values 5–7 aren't used. Has a description. |
| Control unit (`Control unit`) | Opcode (7), Funct3, Funct5, Funct7 | Imm format, Regwrite, WB sel, ALU opcode, ALU A select, ALU B select, MemWrite, MemRead, Mem size, Address select, Branch, JALR, Jump, IsAMO, IsLr, IsSc, Halt | Opcode class line decoder feeds one decider per signal (in `parts/deciders`). ALU opcode uses the smaller version in `parts/Minified deciders`. Mem size is `funct3[1:0]`. Committed; the draft copy is still in `Control unit parts & drafts/Control unit`. **Not yet fully tested.** No description. |
| Memory Unit | Address (32), Store Data (32), funct3 (3), Enable, Write | Output (32) | One 2^32-byte RAM, byte-addressed, little-endian (RAM flag set in `a34dc60`). `Enable` goes through a NOT gate into the decoder (fixed in `a34dc60`). 8/16/32-bit load and store ports chosen from `funct3` (byte/half/word), so SB/SH need no read-modify-write. Loads go through 8→32 / 16→32 sign or zero extenders (`funct3[2]`); 8/16-bit static indexers on the `Load 8` / `Load 16` data feed them (moved off the address in `d1d6617`). Muxes pick sign or zero extension, then one switch per size drives `Output`, so only one source is on the wire (`c84a047`). RAM-side pins are labeled (`L_8_ENBL`, `S_32_VAL`, …). Loads and stores simulate correctly; in-game tests are in §14a. No description. |
| Extenders (`General components/extenders`) | | | 8→32 and 16→32 sign and zero extenders (`b42b786`, shift fix `8e3acb3`), plus the old 32→64 ones moved here. |

---

## 0. Bugs found in the Verilog export review (2026-12-11, commit `f0fac81`)

Method: exported every schematic with `tools/tc2verilog.py` (as CI does), compiled with Icarus Verilog,
read the modules the top-level CPU (`V0`) uses against the JSON, and simulated the key blocks with
testbenches. Items are marked **[sim]** when a simulation proved them, and **[check in game]** when they
depend on a pin width or pin position the converter might get wrong.

### 0a. Confirmed bugs

- [x] **ALU `Result` is not connected [sim] (new, from `a34dc60`).** The `Result` output was moved from
      (46, −38) to (64, −37), and the new `splitter_word_4` at (44, −38) and four `splitter_bit_8`s lead
      nowhere: no wire reaches the pin. The export has `Result = 0`, and `1 + 2` gives 0 in simulation. The pin
      also moved on the component's outline, so in `V0` the ALU result wire now ends loose at (44, 33), and
      `ALU_result` is a constant 0. Fix: wire the switch outputs back to `Result` (the splitters look
      unfinished; delete them if they aren't needed), then reconnect the wire in `V0`. Probably also explains
      the delay/gate changes in §0b.
      **Fixed in `a469189` [sim]:** the splitters are gone and `Result` is back at (46, −38), so the `V0`
      wire connects again. Re-simulated: ADD `1 + 2` = 3, SUB `5 − 7` = `fffffffe`, and SLT/SLTU correct at
      `0x7FFFFFFF` / `0x80000000`.
- [x] **Memory Unit: the load addresses are cut down [check in game] (new, from `a34dc60`).** The 8/16-bit
      static indexers added in `a34dc60` sit on `Address`, not on the load data: the `Load 8` port gets
      `Address[7:0]` and `Load 16` gets `Address[15:0]`, so LB/LBU above address 255 and LH/LHU above 65535
      read the wrong place. (`Load 32` and the store ports get the full address.) The load data still goes
      straight into the extenders, hence the export's 32-bit → 8/16-bit warnings at (114, −118…−124). Fix: feed
      the full address to every port and move the indexers onto the `Load 8` / `Load 16` data.
      **Fixed in `d1d6617` [sim]:** every port gets the full address, and the indexers sit on the load data.
      At address `0x12345`: LB/LBU of `0x80` → `ffffff80` / `00000080`, LH/LHU of `0x8001` → `ffff8001` /
      `00008001`, and LW is correct. Check in game (§14a).
- [x] **Memory Unit: load outputs shorted together.** Several load paths drove the `Output` wire at once: an idle
      path put out a real 0, not a z-state (`b656f08`). Also, a switch that is on doesn't pass on a z-state from
      the switch before it, so chained switches don't work.
      **Fixed 2026-12-16 [sim]** (`629758a` → `c73b23f`): muxes pick the sign/zero extender, one switch per size
      drives `Output`, and the swapped sign/zero wires were corrected. Finish the in-game tests in §14a.
- [x] **JMP unit: negative offsets are wrong [sim].** The adder gets `B = Imm[30:0]`, `Sub = Imm[31]`, so it
      computes `PC − Imm[30:0]`, not `PC + Imm`. Example: JAL −8 at `0x100` → `0x80000108` (should be `0xF8`).
      Every backward branch and loop breaks. Fix: feed all 32 bits of Imm to an `add` (Sub = 0).
      Still there on 2026-12-16 (re-simulated in `V0`: JAL −8 at `0x0C` → `0x80000014`, and a BNE loop fails the
      same way).
      **Fixed 2026-12-17 [sim]** (`3209c5e`, then the reversed PC/rs1 mux in `0ca199a`): New PC and Override are
      correct in 40,000 edge + random cases, and backward JAL, BNE and BLT work in `V0`.
- [x] **`32-bit maker` drops bit 0 [sim].** Bit 0 is tied to 0, and the `_0` input wire ends at (-8, -124)
      without touching the pin. As a result, I-type and S-type immediates lose their low bit: `addi -1` adds
      −2, `addi 2047` adds 2046, `srai 3` shifts by 2, and `sb x, 1(y)` stores to offset 0. B/J/U are fine
      only because their bit 0 is always 0. Fix: reconnect `_0` inside `32-bit maker`.
      **Fixed in `a34dc60`** (the `_0` wire now reaches the pin). Re-simulated 2026-12-12: `addi -1` →
      `ffffffff`, `addi 2047` → `7ff`, S-type +1/−1 correct.
- [x] **JALR `& ~1` scrambles the target [sim, check in game].** Its `splitter_word_4` is fixed at 8 bits
      (every working splitter in the repo is auto width). `0x1235 + 4` → `0x00030200`, `0x1000 − 4` →
      `0x100` (re-simulated 2026-12-12). Still there on 2026-12-16: `jalr` to `0x10` goes to `0x10000`. Simpler fix: AND with the constant `0xFFFFFFFE`.
      **Not a circuit bug:** the exporter had the splitter width wrong (§0d), fixed 2026-12-17 in `e35c50b`.
      Re-simulated: odd targets, negative immediates, the link value and call/return are all correct.
- [x] **Circular dependency in `V0`.** First worked around with a delay line on the instruction (`f0fac81`),
      which broke timing and was patched on 2026-12-12 (`77dcb81`: PC − 4 adder, flush mux, halt hold mux).
      **Fixed properly 2026-12-15 [sim, loop error confirmed gone in game]:**
  - Cause: the `INSTRUCTION` load port was at the bottom of the RAM stack. The game seems to make a load port
    depend on the ports stacked above it, so the fetch depended on the store addresses, which come from the
    ALU. (Inferred: it matches `V0` with and without the delay line, and Symphony.)
  - Fix: `INSTRUCTION` is now the top port, then loads, then stores. **Keep the fetch port at the top.**
  - Removed: the `Instruction register`, `Flush mux`, NOP constant, `Halt hold mux` and `Executing PC` adder.
    `Current PC` is the running instruction's own address again, and the link uses the PC component's `PC+4`.
  - Taken branches and jumps no longer cost a bubble tick, and a store to the very next instruction takes
    effect.
  - Simulated: forward JAL/BEQ, BNE not taken, JAL link, AUIPC, SW/LW, overwriting the next instruction, ECALL.
- [x] **Halt doesn't halt.** **Fixed 2026-12-12, simplified 2026-12-15 [sim]:** `HOLD` freezes the PC, so
      ECALL is fetched again every tick (it writes nothing) and nothing after it runs. Check in game.
- [x] **AMOs compute the wrong thing:** **Fixed 2026-12-17 [tested in game]** (`d2ee441` → `66df2b6`), see §6.
  - [x] The ALU A mux only uses bit 0 of `ALU A select` (AUIPC → PC). Bit 1 (memory data, for AMOs) isn't
        wired, so the ALU computes `rs1 op rs2` instead of `mem op rs2`.
  - [x] The Memory Unit's `Store Data` is always rs2, never the ALU result, so every AMO behaves like
        AMOSWAP.
  - [x] rd gets 0 instead of the old memory value [sim, 2026-12-16]: with `Write` on, the Memory Unit turns all
        of its load ports off.
  - [x] The read and the write happen in the same tick with no sequencing (see §6, §7). Not a problem: the
        separate `AMO LOAD` port reads the old value in the same tick, so no sequencer is needed.
- [x] **SC.W always fails but still stores.** `SC output` is just the `IsSc` bit, so rd always gets 1, while
      MemWrite is on for SC. There's no reservation register (§6), so any LR/SC retry loop never ends.
      **Fixed 2026-12-17 [tested in game]** (`452d782` → `73ab4b0`): the `reservation unit` drives `SC_FAIL`, which
      goes to rd and blocks the store.

### 0b. Check in game

- [x] **RAM in `V0`:** the JSON has `buffer_size: 0`, `settings [0,0,0]`, `little_endian: false` (on the RAM
      and on every port), and no program. Check the size and endianness settings.
      **Fixed in `a34dc60`:** the RAM is now `little_endian: true`. A program is attached since `fff3125` (§5).
- [x] **RAM size in `V0`:** kept small on purpose, because a 2^32-byte RAM makes the game lag. The Verilog export
      sets the size itself with `--ram-size` (CI uses 2^32, `824219d`). If a program needs more memory in game,
      raise it; Symphony's `Main Memory` uses `buffer_size 16777216` (16 MB).
- [x] **Memory Unit `Enable` looks inverted.** It's wired to the 3-bit decoder's **disable** pin. In
      simulation the ports fire only when Enable = 0: real loads and stores do nothing, and every other
      instruction triggers a load. Check which decoder pin the Enable wire lands on.
      **Fixed in `a34dc60`:** `Enable` now goes through a `not_bit` first. Test it (§14a).
- [x] **SRA/SRL by a large register amount.** `asr` and `lsr` get `B[7:0]` (`lsl` has a 5-bit static
      indexer in front of it), so an rs2 with a low byte ≥ 32 gives all sign bits (SRA) or 0 (SRL) instead
      of shifting by `rs2 & 31`. SRAI/SRLI are fine. Fix: add the same 5-bit indexer in front of both.
      **Fixed 2026-12-14 [sim]:** both now have a 5-bit static indexer. SRL/SRA/SLL by 32, 33, 36, 255 and
      `0xFFFFFFE4` shift by `rs2 & 31` (by 32 → unchanged). The export's "5-bit net into 8-bit `amount`"
      warnings for `asr`/`lsr` are harmless (`lsl` always had one).
- [x] **Width mismatches in `V0`:** the 8-/16-bit load ports into the Memory Unit's 32-bit `Load 8` /
      `Load 16` pins, and the 1-bit `IsSc` into the 32-bit `SC output`. Inside the ALU, the 1-bit SLT/SLTU
      outputs go into 32-bit switches. Check that the game zero-extends these.
      **Partly fixed in `a34dc60`:** the `Datapath` `SC output` input is now 1 bit. But the Memory Unit's new
      indexers ended up on the address instead of the load data, and the ALU's new `Result` splitters left
      `Result` unconnected: both are now bugs in §0a. Retest SLT/SLTU (§12) once `Result` is reconnected.
      Both were fixed 2026-12-12, and SLT/SLTU simulate correctly. The game still has to zero-extend them.
- [x] **Loose wire ends:** `RV32IMA ALU` (6, near x = 5, y −53…−61), `register unit` (3, next to Reg 0),
      `A extension unit` (2, near (25, −83)) and `M extension` (2, near (−118, −85)).
      **Not a bug:** loose wires are kept on purpose, for readability (see
      [`docs/decisions.md`](docs/decisions.md)). The converter's "wire end touches no pin" warnings for them
      can be ignored.
- [x] **Delays went up in `a34dc60`:** RV32IMA ALU 5855 → 13269, `V0` 5892 → 13287, JMP-COND unit mk2
      98 → 203. (`register unit` went 10 → 9 and is back to 10 at HEAD. Gate counts went down: ALU
      200372 → 129398.) The likely cause is the unconnected ALU `Result` (§0a): reconnect it first, then see
      whether the ALU is back to ~5855. The re-export also flags the splitters on that path: a 32-bit net into
      an 8-bit `splitter_word_4` at (43, −38), and 2-bit nets into 8-bit `splitter_bit_8`s at x = 46…52,
      y −39…−24.
      **Resolved in `a469189`:** with `Result` reconnected and the splitters removed, the ALU is back to 5855
      and `V0` is at 5965. The JMP-COND unit mk2 is still at 203.

### 0c. Verified OK in simulation (still test in game)

- Control unit: every output is correct for all RV32IMA instructions, including ADDI with a negative
  immediate, SRAI vs SRLI, all 11 AMOs, LR/SC, ECALL (Halt) and FENCE (a no-op). See §10/§11.
- Immediate generator: B, J and U are correct; I and S are correct again after `a34dc60` (re-simulated
  2026-12-12).
- COND unit: all 6 branch conditions are correct, including signed and unsigned edge cases. See §13.
  Gating re-checked 2026-12-12: BEQ with Branch = 0 doesn't fire; with Branch = 1 it does.
- Writeback mux (`Datapath`) and PC+4.

### 0d. `tools/tc2verilog.py` bugs

- [x] Output pin width: it reads `cc_output` `settings[0]` as a width mode, but it's the **label
      direction**. This made `register unit` `Output data A` export as 8 bits (it's 32 in game). Fixed
      2026-12-12: an output pin's width now always comes from its wire.
- [x] `asr` is exported as a logical shift: the ternary mixes `$signed(...)` with an unsigned branch.
      Fixed 2026-12-12: both branches are `$signed` now (checked in Icarus: `80000010 >>> 4` = `f8000001`).
- [x] RAM ports are always exported little-endian; the RAM's `little_endian` flag is ignored. (Harmless for
      `V0` now that its RAM is little-endian, but still wrong.) Fixed 2026-12-12: the RAM's flag sets the byte order.
- [x] Splitter width: `word_size` is the width of each **output**, but the exporter divided it by the number of
      outputs. This caused the false JALR `& ~1` bug in §0a. Fixed 2026-12-17 (`e35c50b`).

### 0e. Re-export of `edd11c8` (2026-12-12)

Ran `tools/tc2verilog.py -v` as CI does: 78 modules, 9 errors, 165 warnings, and Icarus compiles it cleanly.
All 9 errors are the draft `8-bit RV-Divider`, which uses a component that isn't in the repo (the CPU doesn't
use it). It was deleted in `f85ba0e`; at `06fddea` the export has 0 errors and 148 warnings. `register unit` `Output data A` now exports as 32 bits. The I/S immediates were re-simulated on 2026-12-12
(correct). SLT/SLTU were retested after `a469189` (correct).

Re-export at `77dcb81` (2026-12-12): 0 errors, 138 warnings. The ALU splitter warnings, the Memory Unit's
32→8/16-bit warnings and the `V0` loose wire at (44, 33) are gone.

Re-export at `c73b23f` (2026-12-16): 0 errors, 141 warnings. Simulated all of `V0` with short programs:

- The test program in `V0/new_program.asm` (as of that commit) gives x4 = 35, x5 = 30, x6 = 1050.
- LB/LBU at all 4 byte offsets, LH/LHU at both halves, LW, and SB/SH/SW with read-back: all correct.
- ECALL halts.
- Still wrong: negative JAL/branch offsets, JALR, AMOADD and SC.W (§0a). (All fixed as of
  2026-12-17.)

Still flagged in components the CPU uses (SRA/SRL are in §0b; loose wire ends are
intentional and ignored):

- [x] `V0`: 8-bit net into the Memory Unit's 32-bit `Load 8`, 16-bit into `Load 16`. **Gone as of `c73b23f`:**
      the pins now export as 8 and 16 bits.
- [x] `Datapath`: 1-bit net into a 32-bit `switch_word` at (−49, −20), a side effect of the 1-bit `SC output`.
      Check that the game zero-extends it.
- [x] `register unit`: 32-bit nets into 5-bit custom inputs at (8, −112) and (−29, −80), and 5-bit nets into
      32-bit switches at (−24, −88) and (−33, −80). Check in game.
- [x] `Memory Unit`: the net at (122, −123) had 5 drivers, which the export ORed together. **Fixed
      2026-12-16:** `Output` is now driven by three switches, one per load size, and only one is on at a time
      (§0a).
- [x] `Memory Unit`: 3-/4-bit clash on the size decoder at (−110, 89) / (−121, 89). It simulates correctly; check
      in game.
- [x] `V0`: wire end at (44, 33) touches no pin. This is the ALU result wire left behind when `Result` moved
      (§0a). It is not one of the intentional loose wires. **Gone since `a469189`** (the pin is back).

---

# Part 1: Engineering

## 1. Control unit (main decoder): built, needs testing

Built on 2026-12-01. It's a component that takes `opcode` (7 bits), plus `funct3`,
`funct7` and `funct5` where needed, and outputs every control line the datapath uses:

- [x] **Imm format select** (3 bits, into the immediate generator). The generator expects
      **0=B, 1=I, 2=J, 3=S, 4=U**: BRANCH → 0; OP-IMM, LOAD, JALR → 1; JAL → 2; STORE → 3; LUI, AUIPC → 4.
- [x] **RegWrite** (into register unit `Input enable`): on for OP, OP-IMM, LOAD, LUI, AUIPC, JAL,
      JALR and AMO. Off for STORE, BRANCH, FENCE and SYSTEM.
- [x] **ALU src A select**: rs1 normally, **PC** for AUIPC, and memory data for AMOs (see §6).
- [x] **ALU src B select**: rs2 for OP, BRANCH and AMO. Immediate for OP-IMM, LOAD, STORE, AUIPC and JALR.
- [x] **Writeback select** (see §4): ALU result / load data / PC+4 / immediate (LUI) / SC result.
- [x] **MemRead / MemWrite**, plus **mem size** (byte/half/word, taken from funct3 as `funct3[1:0]`).
- [x] ~~**Load signedness** output (`funct3[2]`).~~ Not needed: the memory unit takes `funct3` directly and
      picks sign or zero extension itself.
- [x] **IsBranch / IsJAL / IsJALR**: these go to the JMP-COND unit (see §3).
- [x] **IsAMO / IsLR / IsSC**: these come from opcode `0101111` plus funct5.
- [x] Decide what illegal or unsupported opcodes do: there's a **Halt** decider that takes every opcode class line.
      (But in simulation the all-zero instruction doesn't trigger Halt; the fix is in §8a.)
- [x] **Commit** the control unit wiring. Fixed in `04e2180` / `db51713`, promoted to `Project components/Control unit` in `210685f`.

Opcodes to recognize: `0110011` OP, `0010011` OP-IMM, `0000011` LOAD, `0100011` STORE, `1100011` BRANCH,
`1101111` JAL, `1100111` JALR, `0110111` LUI, `0010111` AUIPC, `0101111` AMO, `0001111` FENCE, `1110011` SYSTEM.

## 2. ALU control (funct to the ALU's 5-bit opcode)

- [x] Build the mapping from (opcode, funct3, funct7, funct5) to the ALU opcode: done as the
      **ALU opcode** decider (minified version). Its output pin has no label. Per-case tests are in
      §11; ALU result tests are in §12.

## 3. JMP-COND unit: gating, JAL and JALR done (mk2)

- [x] **Add an enable / IsBranch input.** Right now `Override` depends only on funct3, A and B. That means
      any non-branch instruction whose funct3 bits happen to satisfy a condition would jump. For example,
      an ADD with funct3=000 where rs1 == rs2 looks like a BEQ.
- [x] **JAL**: an unconditional jump to PC + J-immediate. It needs a way to force `Override` on without the
      COND unit.
- [x] **JALR**: target = `(rs1 + I-immediate) & ~1`. It isn't PC-relative, so the JMP unit's
      `PC + Shift` adder needs a mux on its base input (PC or rs1). Clear bit 0 of the result.
      Done in `c6f3c87`: the condition result is ANDed with Branch, Jump and JALR force `Override`,
      the JMP unit muxes PC/rs1, and the `& ~1` part clears bit 0 for JALR.
- [x] Decide what happens on a misaligned target (one not divisible by 4): **halt** (2026-12-17). To build: §8a.

## 4. Datapath glue (muxes)

These are built in `V0` (`6b894c5`), at the top level (`ALU A mux`, `ALU B mux`, `Address mux`, and the
`Datapath` component for writeback).

- [x] **ALU A mux**: rs1 / PC / memory data. The memory-data input (for AMOs) was added 2026-12-17.
- [x] **ALU B mux**: rs2 / immediate.
- [x] **Writeback mux** into register unit `Input data` (`Datapath`, WB sel 0–4 in this order):
  - ALU result (OP, OP-IMM, AUIPC)
  - load data (LOAD, LR, and the old memory value for AMOs)
  - **PC+4** (JAL, JALR)
  - immediate (LUI)
  - SC result (0 = success, 1 = fail)
- [x] **PC+4 output.** The PC component only outputs `PC`. Add a `PC+4` output, since the adder is
      already inside, so it can be used for the link register in JAL and JALR.

## 5. Memory and load/store unit: built, program loading works

- [x] ~~**Instruction memory**: a separate Program/ROM component.~~ Not needed (2026-12-15): `V0` fetches
      from the shared RAM through its own `INSTRUCTION` load port, addressed by `Current PC`. This keeps
      self-modifying code possible.
- [x] **Load a program into the RAM.** Done 2026-12-15: the RAM's `init_data` is `assembler` (`fc224b5`),
      `V0/spec.isa` is a little-endian RV32IM definition (`77a76d5`), and the program is attached (`fff3125`).
- [x] Add the A extension (LR.W, SC.W, AMO\*.W) to `V0/spec.isa`. Done 2026-12-17 (`be739c7`).
- [x] **Data memory**: the `Memory Unit` component, a 2^32-byte RAM (`8fcd28c`), byte-addressed and
      little-endian.
- [x] Decide whether instructions and data share one RAM: yes, they share it (2026-12-15).
- [ ] Build the memory map in §8d.
- [x] **Load unit** (inside the Memory Unit):
  - [x] Pick the byte or halfword: the RAM is byte-addressed, so the 8/16-bit load ports read at the exact
        address.
  - [x] LB / LH: sign-extend 8→32 and 16→32, with the new extenders (`b42b786`, `de6d023`).
  - [x] LBU / LHU: zero-extend.
  - [x] LW: pass through.
- [x] **Store unit** (inside the Memory Unit):
  - [x] SB / SH: 8- and 16-bit store ports write only the addressed byte or half.
  - [x] SW: write the full word.
- [x] Decide on a misaligned-access policy: **halt** (2026-12-17). To build: §8a.
- [ ] Memory-mapped I/O (console, timer, power-off): no longer optional, see §8d–§8f.

## 6. A extension: memory side (done 2026-12-17)

The A extension unit only does the math. The atomic behavior is built in `V0` and the `reservation unit`:

- [x] **LR.W**: load mem[rs1] into rd, and set a **reservation register** (address + valid bit).
- [x] **SC.W**: if the reservation is valid and matches rs1, store rs2 and write 0 to rd. Otherwise write 1
      to rd and skip the store. Clear the reservation either way.
- [x] **AMO\*.W**: read `t = mem[rs1]`, write `rd = t`, then write `mem[rs1] = ALU(t, rs2)`. This needs a
      read *and* a write in the same instruction, so either use a 2-cycle sequence (see §7) or a RAM setup
      that reads and writes in one tick. Built the second way, with a separate `AMO LOAD` port.
- [ ] Decide whether any store to the reserved address clears the reservation. It's optional on a single
      hart, but simple to add. As built, ordinary stores don't clear it; only an SC does (or a new LR replaces it).

## 7. Timing / clocking decisions

- [x] **Single-cycle or multi-cycle?** Decided (see [`docs/decisions.md`](docs/decisions.md)): accept the
      slow clock set by the ripple-array divider (ALU delay 5855) for the first version.
- [ ] After v1 works: replace the ripple-array divider with a carry-lookahead (log-time) divider.
- [ ] **PC stall/enable.** Partly done: the PC has a 1-bit `HOLD` input with a hold mux (`af5281b`,
      `cc926fd`), currently driven by Halt. AMOs turned out not to need it (§6). A multi-cycle divider would still
      need a sequencer that drives it.
- [ ] **Reset.** Make sure the PC starts at the reset vector and the registers start at 0. With the §8d memory map,
      that's `0x80000000` (§8g).

## 8. System support: CSRs, traps, timer and I/O

Done so far:

- [x] FENCE / FENCE.I: decode them as a NOP. (Simulated: FENCE gives Halt = 0 and no writes.)
- [x] ECALL / EBREAK: at minimum, use them as a **halt** signal so test programs can stop the simulation.
      The decode side is done (ECALL gives Halt = 1), and since 2026-12-12 Halt latches and stops the CPU (§0a).
      EBREAK also gives Halt = 1 in simulation (2026-12-17). **§8c replaces this: they become traps.**
- [x] Decide whether to support Zicsr. Yes (2026-12-17), see §8b.

§8a comes first, then §8b–§8h in order. Keep the muxes and the wiring between blocks at the top level in `V0`, as with the rest of the CPU.

## 8a. Halt on faults

Decided 2026-12-17: illegal opcodes, misaligned loads/stores/atomics and misaligned jump targets all halt. The PC
stays on the faulting instruction, and that instruction writes nothing. Design only, not simulated yet.

- [ ] **Illegal opcodes** (in the Control unit): the `opcode class line decoder` only looks at `opcode[6:2]`, so
      `0x00000000` looks like a LOAD. Every valid 32-bit instruction ends in `11`, so add
      `BAD_LOW = NAND(Opcode[0], Opcode[1])` and OR it with the `Halt` decider's output.
- [ ] **Misaligned access** (in `V0`), with `size` = the Control unit's `Mem size` output (unused so far) and
      `Addr` = the Memory Unit's address:
      `BAD_MEM = (MemRead OR MemWrite) AND ((Addr[0] AND (size[0] OR size[1])) OR (Addr[1] AND size[1]))`.
      Use `MemWrite` straight from the Control unit, before gating, or it makes a circular dependency.
- [ ] **Misaligned jump target** (in `V0`): `BAD_JMP = Override AND New_PC[1]`. Bit 0 is always 0 already, and
      branches that aren't taken don't fault.
- [ ] **Combine** (in `V0`): `HALT_ALL = Halt OR BAD_MEM OR BAD_JMP`, into the PC's `HOLD`. Don't feed it back into
      the Control unit (possible loop).
- [ ] **Block the writes** (in `V0`): AND `NOT HALT_ALL` into RegWrite and into `MemWrite AND NOT SC_FAIL`.
      Otherwise a misaligned store still writes, and a bad JAL/JALR still changes its link register.
- [ ] Probe `Halt`, `BAD_MEM` and `BAD_JMP` separately, to tell an ECALL from a fault.
- [ ] Tests:
  - [ ] Running off the end of a program into zeroed RAM halts at the first zero word.
  - [ ] `lw` at address 2 and `lh` at address 1 halt, rd unchanged.
  - [ ] `sw` at address 2 halts, memory unchanged.
  - [ ] `lh` at address 2 and `lb` at address 3 still work.
  - [ ] `jalr` to address 6 halts, link register unchanged.
  - [ ] An untaken branch with a target offset of 6 keeps going.
- [ ] Later: also halt on bad `funct3` / `funct7` / `funct5` values inside a valid opcode (e.g. a branch with
      funct3 = 2).

## 8b. CSR unit (Zicsr)

- [ ] Build a **`CSR unit`** component that holds these registers. All are 32 bits and reset to 0.

  | Address | Name | Notes |
  |---|---|---|
  | `0x300` | `mstatus` | Only MIE (bit 3), MPIE (bit 7) and MPP (bits 12:11) matter |
  | `0x304` | `mie` | Only MTIE (bit 7) matters |
  | `0x305` | `mtvec` | Trap handler address. Ignore bits 1:0 when jumping |
  | `0x340` | `mscratch` | Plain storage |
  | `0x341` | `mepc` | PC to return to |
  | `0x342` | `mcause` | Why the trap happened |
  | `0x343` | `mtval` | Bad address or instruction |

- [ ] Add the read-only values. Writes to them are ignored:
  - `0x344` `mip`: bit 7 (MTIP) = the timer's "pending" line (§8e), all other bits 0
  - `0x301` `misa`: the constant `0x40101101` (RV32IMA + user mode)
  - `0xC00` / `0xC02` (and `0xB00` / `0xB02`): low 32 bits of a 64-bit instruction counter. High half at `0xC80` /
    `0xC82` (`0xB80` / `0xB82`). One tick is one instruction, so a single counter covers all of them.
  - `0xC01` / `0xC81`: low / high half of `mtime` (§8e)
- [ ] Any other CSR reads as 0 and ignores writes. The spec says to trap; this is
      simpler, and can be tightened later.
- [ ] Add a 2-bit **privilege** register next to them: 3 = machine, 0 = user. It resets to 3. It isn't a CSR, so
      programs can't read it directly.
- [ ] Decode the instructions: opcode `1110011` with `funct3` ≠ 0. The CSR address is `csr_addr`, which the
      Instruction Decoder already outputs.

  | funct3 | Instruction | New CSR value |
  |---|---|---|
  | 1 / 5 | CSRRW / CSRRWI | `x` |
  | 2 / 6 | CSRRS / CSRRSI | `old OR x` |
  | 3 / 7 | CSRRC / CSRRCI | `old AND NOT x` |

  - `x` is rs1's value, or for funct3 5–7 the 5-bit `rs1` field itself, zero-extended
  - rd always gets the **old** value
  - CSRRS/CSRRC and their immediate forms don't write the CSR when the `rs1` field is 0
  - `funct3` = 4 is illegal
- [ ] Control unit: turn on RegWrite for CSR instructions (it's off for all of SYSTEM now), and don't raise Halt.
- [ ] `Datapath`: add a writeback input for the old CSR value, as **WB sel = 5** (0–4 are taken).

## 8c. Traps and MRET

A trap jumps to the handler at `mtvec` instead of finishing the current instruction. It all happens in one tick.

- [ ] Detect each cause:

  | `mcause` | When | `mtval` |
  |---|---|---|
  | `0x80000007` | Timer interrupt (§8e) | 0 |
  | 0 | Misaligned jump target (`BAD_JMP`, §8a) | the target |
  | 1 | PC outside RAM | the PC |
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
- [ ] **On a trap**, on the same clock edge:
  - `mepc` = the **current** PC (not PC+4; the handler adds 4 itself after an ECALL)
  - `mcause` and `mtval` from the table
  - `mstatus`: MPIE = old MIE, MIE = 0, MPP = old privilege
  - privilege = 3
  - PC = `mtvec` with bits 1:0 cleared
- [ ] **Turn the §8a faults into traps:** send their signals here instead of to `HOLD`.
- [ ] **Cancel the trapped instruction:** reuse §8a's write blocking and extend it. No register write, memory write,
      reservation change, CSR instruction write or I/O access. Otherwise an interrupted instruction runs twice.
- [ ] **MRET** (`0x30200073`): PC = `mepc`, MIE = MPIE, MPIE = 1, privilege = MPP, MPP = 0.
- [ ] **WFI** (`0x10500073`): make it a NOP, which the spec allows.
- [ ] Illegal instructions: at minimum, trap on any opcode not listed in §1 (including §8a's `BAD_LOW`) and on any
      other SYSTEM encoding.
- [ ] PC input: add `mtvec` and `mepc` as sources in front of `Ovrw Value`, with a trap or MRET forcing
      `Ovrw Trigger` on.
- [ ] Take ECALL and EBREAK off Halt. Halt then comes only from the power-off register (§8f).
- [ ] Watch for a new circular dependency: don't swap out the fetched instruction when a trap fires. Let it decode and
      block its writes.

## 8d. Memory map and address decoder

| Address | What |
|---|---|
| `0x10000000`–`0x100000FF` | UART (§8f) |
| `0x11004000`, `0x11004004` | `mtimecmp`, low and high half (§8e) |
| `0x1100BFF8`, `0x1100BFFC` | `mtime`, low and high half (§8e) |
| `0x11100000` | Power-off / reboot (§8f) |
| `0x80000000` and up | RAM |

- [ ] Build an **address decoder** for loads and stores, with three outputs: RAM, I/O (`0x10000000`–`0x11FFFFFF`)
      and neither (traps with cause 5 or 7). Unused I/O addresses read 0 and ignore writes.
- [ ] Turn the RAM's load, store and `AMO LOAD` ports on only for RAM addresses. Otherwise a write to the UART also
      changes RAM.
- [ ] Mux I/O read data into the load data path. Byte and halfword loads must still be sign- or zero-extended.
- [ ] RAM addresses: the RAM is much smaller than 2 GB but sits at `0x80000000`, so feed it only the low address bits (or
      subtract the base) on **every** port, including `INSTRUCTION`. The export already cuts the address down by
      itself; **check what the game does**.
- [ ] RAM size: try 16 MB in game and measure the tick rate again (it was 50 kHz with the small RAM).
- [ ] Existing test programs use data addresses like `0x400`, which would now trap. Change them to
      `0x80000400` and so on.

## 8e. Timer

- [ ] **`mtime`**: a 64-bit counter. Add 1 every tick, so time is measured in instructions.
- [ ] **`mtimecmp`**: a 64-bit register written as two 32-bit halves. Reset it to all ones so nothing fires at boot.
- [ ] Pending = `mtime >= mtimecmp`, compared as **unsigned** 64-bit. It's a level, not a latch: it turns off when
      a program writes a later `mtimecmp`.
- [ ] Take the interrupt when pending AND `mie` bit 7 AND (`mstatus.MIE` OR privilege = user).

## 8f. UART and power-off

- [ ] **Output:** a store to `0x10000000` prints the low byte on the game's console.
- [ ] **Input:** a load from `0x10000000` returns the next key and **consumes** it (0 if there isn't one). It must be
      consumed exactly once, and only by a load that really runs.
- [ ] **Status:** a load from `0x10000005` returns `0x60` (ready to send), plus bit 0 = 1 if a key is waiting.
- [ ] All other UART addresses read 0 and ignore writes. No UART interrupt; programs poll it.
- [ ] **Power-off:** a store of `0x5555` to `0x11100000` raises Halt. `0x7777` means reboot: reset the CPU, or just
      halt at first.

## 8g. Reset and program loading

- [ ] The PC resets to `0x80000000`, the start of RAM.
- [ ] Boot arguments: x10 (`a0`) = 0 (the CPU number), and x11 (`a1`) = an address the program can look for data at.
      Either give x11 a reset value or run a few boot instructions first.
- [ ] Load raw binary files of a few MB into the game's RAM at chosen addresses. The current program loader uses the
      assembler, so find out how.

## 8h. Tools

- [ ] Add CSRRW/S/C, CSRRWI/SI/CI, MRET and WFI to `V0/spec.isa`. It only has FENCE and ECALL-style instructions now.
- [ ] `tc2verilog.py` doesn't support the game's console and keyboard parts, so using them inside `V0` would stop it
      from exporting. Either add support or keep those parts outside `V0` and give it I/O pins.

## 9. Top-level CPU

- [x] Build the top-level circuit that wires everything together: PC → instruction memory → decoder →
      control + immediate generator + register unit → ALU / JMP-COND → memory → writeback → PC.
      Built as `V0` (`6b894c5`). It fetches from the shared RAM in the same tick, with no delay
      line (2026-12-15, §0a).
- [ ] Add debug outputs (PC, current instruction, x1–x31 or a selectable register, halt) so the CPU can be
      watched in TC. Partly done: the register unit's 32 memory probes (`0c8277d`) are linked to the RAM in
      `V0` (`008f23b`). PC, current instruction and halt are still missing.

---

# Part 2: Testing

## 10. Control unit

- [ ] **Test every output** for each opcode class against the signal table in §1, one instruction class
      at a time. Most deciders were generated in bulk (`6c81f9a`), so check them, don't assume they're right.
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

- [ ] **Check the ALU's result for every op** before connecting it up. Commit `0bbccd5` says the RV32IM ALU
      was "untested", and the A extension merge (`24bc061`) hasn't been tested either. Edge cases:
  - [x] DIV/REM by zero: DIV → `0xFFFFFFFF`, DIVU → `0xFFFFFFFF`, REM/REMU → the dividend.
  - [x] Signed overflow: `0x80000000 / -1` → `0x80000000`, and the REM is 0.
  - [x] MULH, MULHSU and MULHU with negative operands. MULH was patched once already (`a1bed48`).
  - All 8 M ops correct in simulation on 2026-12-14 (3100 edge + random cases each, against a reference
    model). Bugs found and fixed first: `sub`'s `not_word` was fixed at 8 bits, so every divider subtract
    was wrong (`30e3ab3`); the MUL, MULH and MULHU static indexers were 31 bits wide, dropping bit 31
    (`d14e927`); MULHU's `mul` took plain 32-bit inputs, so its high half was always 0 (32→64 zero
    extenders added, committed in `e5acb94`). Check one MULHU in game (`0xFFFFFFFF × 0xFFFFFFFF` →
    `0xFFFFFFFE`) to confirm the game's auto-width `mul` gives a 64-bit product.
  - [x] SRA with shift amounts ≥ 32. Only the low 5 bits of B should be used. The SRA shift pin had to be
        fixed in `9c9f3b1`, so retest it. Correct in simulation after the 2026-12-14 indexer fix (§0b).
  - [x] SLT vs SLTU at `0x7FFFFFFF` / `0x80000000`. Correct in simulation after `a469189`.

## 13. JMP-COND unit

All of the branch, gating, JAL and JALR cases below are correct in simulation (2026-12-17, §0a). The boxes are for
the in-game tests.

- [ ] Confirm `Shift` is the already sign-extended B/J immediate, with bit 0 = 0 (so no extra shift is
      applied inside).
- [ ] Run the branch tests: BEQ, BNE, BLT, BGE, BLTU, BGEU, each taken and not taken, with forward and
      backward offsets.
- [ ] Check gating: with Branch = Jump = JALR = 0, `Override` stays 0 for every funct3 and rs1/rs2.
- [ ] JAL: `Override` = 1 and New PC = PC + J-imm, forward and backward.
- [ ] JALR: New PC = `(rs1 + I-imm) & ~1`, including an odd sum (bit 0 must be cleared) and a negative imm.

## 14a. Memory unit

All of these are correct in simulation except `Enable` = 0, which wasn't tested on its own (2026-12-16, §0e).
The boxes are for the in-game tests.

- [ ] LB / LH / LW / LBU / LHU at each byte offset, with values that have the top bit set (e.g. `0x80`,
      `0xFF`, `0x8000`), to check sign vs zero extension.
- [ ] SB / SH / SW, then read back as a word to check only the right bytes changed and the byte order is
      little-endian.
- [ ] Check that `Enable` = 0 does nothing and that `Write` picks store vs load.

## 14. Register unit timing

- [ ] Check that a register write and a register read in the same tick behave as intended. Example:
      `addi x1,x1,1` must read the old x1 and write the new one. Correct in simulation (2026-12-17); check in game.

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

- [x] Assemble programs in game: `V0/spec.isa` covers RV32IMA and the common pseudo-instructions (`77a76d5`).
- [ ] For compiled C and `riscv-tests`, set up a toolchain (`riscv64-unknown-elf-gcc -march=rv32ima -mabi=ilp32` or an online assembler) plus
      a script to turn the output into a format TC's program component accepts.
- [ ] Write small test programs, one per instruction group: arithmetic, immediates, LUI/AUIPC, branches,
      JAL/JALR (function call + return), loads and stores at every size and offset, M ops, and A ops
      (LR/SC success and failure, each AMO). Started: the first program covered ADDI,
      ADD, SUB and MUL. `V0/new_program.asm` is now the A-extension test: AMOADD, AMOMIN, AMOMINU and LR/SC pass
      in game (2026-12-17). Still to test: AMOSWAP, AMOXOR, AMOAND, AMOOR, AMOMAX, AMOMAXU.
- [ ] Port or adapt the official `riscv-tests` (rv32ui, rv32um, rv32ua) once the basics work.
- [ ] Write a full program: Fibonacci, or a sort over an array in RAM.

---

# Part 3: Labeling, docs and housekeeping

## 16. Documentation

- [x] **Write down the ALU's 5-bit opcode table.** Done in [`docs/ALU/opcodes.md`](docs/ALU/opcodes.md)
      (0=ADD … 22=SWAP).
- [ ] Write down exactly when **Halt** fires. Decided 2026-12-17: illegal opcodes, and misaligned accesses
      and jump targets (§8a, not built yet). As built, all of SYSTEM also fires it (ECALL, EBREAK and CSR ops).
      Once §8c is built, all of these trap instead, and only power-off (§8f) halts.
- [ ] Write down what **Address select** means. In `V0` it drives the `Address mux`: 1 = rs1 (AMO/LR/SC),
      0 = ALU result (normal loads/stores). **Branch** is also a raw class line.
- [ ] Write down that `aq` / `rl` are ignored, since this is a single in-order core.
- [ ] Add a root `README.md`: project overview, the component list, a link to the ALU opcode table in
      `docs/ALU/opcodes.md`, and the control-signal table from §1.

## 17. In-game labels and descriptions

- [ ] Label the unlabeled pins: I-type and S-type inputs/outputs, the A extension unit output, the
      M extension output, the 5-bit decoder outputs, and the ALU opcode decider's output.
- [ ] Add a description to the control unit listing every output and its encoding (especially
      WB sel, ALU A/B select and Imm format).
- [ ] Fill in the ALU description (right now it just says `"The RV ALU"`), including the opcode table,
      and label the 5-bit decoder outputs or add comments next to them, so it's visible in-game.
- [ ] Add descriptions to the components that have none: register unit, the A extension unit, and the
      Memory Unit (pins, and that `funct3` selects size and signedness).

## 18. Housekeeping

- [ ] Finish the "Intermediete" → "Immediate" rename. The parts folder is now
      `Immediate Generator (parts & drafts)`, but the finished component is still
      `Project components/Intermediete generator` (and the draft inside the parts folder is too). Its output pin
      and description also spell it "Immidiete". Check in-game that nothing that depends on it breaks.
- [x] Delete the leftover local folder `Project components/Intermediete generator parts & drafts/`. It holds
      only ignored backup files. (Gone as of 2026-12-12.)
- [ ] Delete `Project components/Memory Unit/spec.isa`. It's TC's sample ISA file (mov/jmp), not part of
      this project. (`V0/spec.isa` was the same sample; it's now the RV32IM definition, so keep it.)
- [ ] Remove `tools/__pycache__/` from git (added by accident in `008f23b`) and add it to `.gitignore`.
- [ ] Decide whether to keep the draft `Control unit parts & drafts/Control unit` now that the finished
      copy lives in `Project components/Control unit`, or delete it so the two don't drift apart.
