# RV32IMA CPU: TODO

Status as of 2026-11-28. This list leaves out the **immediate generator**, which is already in progress
(I-type and S-type are done; B, U, J and the format-select mux are still open).

### What already exists

| Component | Inputs | Outputs | Notes |
|---|---|---|---|
| Instruction Decoder | Instruction (32) | opcode, rd, funct3, rs1, rs2, funct7, funct5, aq, rl, csr_addr | Only slices fields out. It doesn't make any control signals. |
| register unit | Out reg indx A/B, In reg indx, Input enable, Output enable, Input data | Output data A, Output data B | 31 registers. x0 is a constant 0. |
| RV32IMA ALU | A, B, Opcode (5 bit) | Result | 10 base ops, M extension (8 ops), A extension unit (SWAP/MIN/MAX/MINU/MAXU). Delay is **5855**, mostly from the divider. |
| JMP-COND unit | A, B, Op (funct3), PC, Shift | New PC, Override | Handles conditional branches only. |
| PC register and counter | Ovrw Trigger, Ovrw Value | PC | Built from `delay_line_word` + `add` with constant 4. |

---

## 1. Control unit (main decoder): missing completely

This is the biggest missing piece. Build a component that takes `opcode` (7 bits), plus `funct3`,
`funct7` and `funct5` where needed, and outputs every control line the datapath uses:

- [ ] **Imm format select** (3 bits, into the immediate generator): I / S / B / U / J.
- [ ] **RegWrite** (into register unit `Input enable`): on for OP, OP-IMM, LOAD, LUI, AUIPC, JAL,
      JALR and AMO. Off for STORE, BRANCH, FENCE and SYSTEM.
- [ ] **ALU src A select**: rs1 normally, **PC** for AUIPC, and memory data for AMOs (see §6).
- [ ] **ALU src B select**: rs2 for OP, BRANCH and AMO. Immediate for OP-IMM, LOAD, STORE, AUIPC and JALR.
- [ ] **Writeback select** (see §4): ALU result / load data / PC+4 / immediate (LUI) / SC result.
- [ ] **MemRead / MemWrite**, plus **mem size** (byte/half/word, taken from funct3) and **load signedness**.
- [ ] **IsBranch / IsJAL / IsJALR**: these go to the JMP-COND unit (see §3).
- [ ] **IsAMO / IsLR / IsSC**: these come from opcode `0101111` plus funct5.
- [ ] Decide what illegal or unsupported opcodes do: treat them as a NOP, or raise a halt signal.

Opcodes to recognize: `0110011` OP, `0010011` OP-IMM, `0000011` LOAD, `0100011` STORE, `1100011` BRANCH,
`1101111` JAL, `1100111` JALR, `0110111` LUI, `0010111` AUIPC, `0101111` AMO, `0001111` FENCE, `1110011` SYSTEM.

## 2. ALU control (funct to the ALU's 5-bit opcode)

- [ ] **Write down the ALU's 5-bit opcode table.** Which output of the 5-bit decoder selects which
      operation isn't labeled anywhere in the circuit. Add it to the ALU's description, and label the
      decoder outputs or add comments next to them.
- [ ] Build the mapping from (opcode, funct3, funct7, funct5) to the ALU opcode:
  - [ ] OP (`0110011`, funct7 `0000000` or `0100000`): ADD/SUB, SLL, SLT, SLTU, XOR, SRL/SRA, OR, AND.
  - [ ] OP with funct7 = `0000001`: MUL, MULH, MULHSU, MULHU, DIV, DIVU, REM, REMU.
  - [ ] OP-IMM: **funct7 must be ignored**, except bit 30 for SRLI/SRAI. Otherwise an ADDI with a
        negative immediate decodes as SUB. Also, SLLI/SRLI/SRAI shift by the immediate's low 5 bits.
  - [ ] LOAD / STORE / AUIPC / JALR: force ADD (to compute the address or PC+imm).
  - [ ] AMO (funct5): AMOADD → ADD, AMOXOR → XOR, AMOAND → AND, AMOOR → OR,
        AMOMIN/MAX/MINU/MAXU → the A unit's ops, AMOSWAP → SWAP. LR/SC → ADD with B=0, or pass rs1
        straight through as the address.
- [ ] **Check the ALU's result for every op** before connecting it up. Commit `0bbccd5` says the RV32IM ALU
      was "untested", and the A extension merge (`24bc061`) hasn't been tested either. Edge cases to test:
  - [ ] DIV/REM by zero: DIV → `0xFFFFFFFF`, DIVU → `0xFFFFFFFF`, REM/REMU → the dividend.
  - [ ] Signed overflow: `0x80000000 / -1` → `0x80000000`, and the REM is 0.
  - [ ] MULH, MULHSU and MULHU with negative operands. MULH was patched once already (`a1bed48`).
  - [ ] SRA with shift amounts ≥ 32. Only the low 5 bits of B should be used. The SRA shift pin had to be
        fixed in `9c9f3b1`, so retest it.
  - [ ] SLT vs SLTU at `0x7FFFFFFF` / `0x80000000`.
- [ ] Fill in the ALU description. Right now it just says `"The RV"`.

## 3. JMP-COND unit: needs gating, JAL and JALR

- [ ] **Add an enable / IsBranch input.** Right now `Override` depends only on funct3, A and B. That means
      any non-branch instruction whose funct3 bits happen to satisfy a condition would jump. For example,
      an ADD with funct3=000 where rs1 == rs2 looks like a BEQ.
- [ ] **JAL**: an unconditional jump to PC + J-immediate. It needs a way to force `Override` on without the
      COND unit.
- [ ] **JALR**: target = `(rs1 + I-immediate) & ~1`. It isn't PC-relative, so the JMP unit's
      `PC + Shift` adder needs a mux on its base input (PC or rs1). Clear bit 0 of the result.
- [ ] Confirm `Shift` is the already sign-extended B/J immediate, with bit 0 = 0 (so no extra shift is
      applied inside).
- [ ] Decide what happens on a misaligned target (one not divisible by 4): ignore it, or halt.
- [ ] Run the branch tests: BEQ, BNE, BLT, BGE, BLTU, BGEU, each taken and not taken, with forward and
      backward offsets.

## 4. Datapath glue (muxes)

- [ ] **ALU A mux**: rs1 / PC / memory data.
- [ ] **ALU B mux**: rs2 / immediate.
- [ ] **Writeback mux** into register unit `Input data`:
  - ALU result (OP, OP-IMM, AUIPC)
  - load data (LOAD, LR, and the old memory value for AMOs)
  - **PC+4** (JAL, JALR)
  - immediate (LUI)
  - SC result (0 = success, 1 = fail)
- [ ] **PC+4 output.** The PC component only outputs `PC`. Add a `PC+4` output, since the adder is
      already inside, so it can be used for the link register in JAL and JALR.

## 5. Memory and load/store unit: missing completely

- [ ] **Instruction memory**: a Program/ROM component addressed by PC. Check whether TC's address input is
      a byte address or a word index. If it's a word index, feed it `PC >> 2`. Check the endianness
      setting (RISC-V is little-endian).
- [ ] **Data memory**: a RAM component. Pick a size and a memory map (for example code at `0x0000`, data
      and stack above it). Decide whether instructions and data share one memory or use two separate ones.
- [ ] **Load unit** (between RAM and the writeback mux):
  - [ ] Pick the byte or halfword using `addr[1:0]`.
  - [ ] LB / LH: sign-extend 8→32 and 16→32. The existing extenders are 32→64, so they won't work here.
        New 8→32 and 16→32 sign and zero extenders are needed.
  - [ ] LBU / LHU: zero-extend.
  - [ ] LW: pass through.
- [ ] **Store unit**:
  - [ ] SB / SH: write only the addressed byte or half. Either use a RAM with byte enables, or do
        read-modify-write (mask and merge rs2 into the existing word).
  - [ ] SW: write the full word.
- [ ] Decide on a misaligned-access policy (halt, ignore, or allow).
- [ ] Optional memory-mapped I/O: a console or LED output at a fixed address, so test programs can
      report pass/fail.

## 6. A extension: memory side

The A extension unit only does the math. The atomic behavior still has to be built:

- [ ] **LR.W**: load mem[rs1] into rd, and set a **reservation register** (address + valid bit).
- [ ] **SC.W**: if the reservation is valid and matches rs1, store rs2 and write 0 to rd. Otherwise write 1
      to rd and skip the store. Clear the reservation either way.
- [ ] **AMO\*.W**: read `t = mem[rs1]`, write `rd = t`, then write `mem[rs1] = ALU(t, rs2)`. This needs a
      read *and* a write in the same instruction, so either use a 2-cycle sequence (see §7) or a RAM setup
      that reads and writes in one tick.
- [ ] Decide whether any store to the reserved address clears the reservation. It's optional on a single
      hart, but simple to add.
- [ ] `aq` / `rl` can be ignored on a single in-order core. Write that down as an explicit choice.

## 7. Timing / clocking decisions

- [ ] **Single-cycle or multi-cycle?** The ALU's delay of 5855 (from the divider) will set the clock if the
      design is single-cycle. Options:
  - Accept the slow clock.
  - Make DIV/REM multi-cycle and add a stall.
  - Pipeline the divider.
- [ ] **PC stall/enable.** The PC is a `delay_line_word`, so it advances every tick and has no enable. AMOs
      (and a multi-cycle divider) need a way to hold the PC. Replace it with a `register_word` plus
      load-enable, or add a hold mux.
- [ ] **Reset.** Make sure the PC starts at 0 (or wherever the reset vector is) and the registers start at 0.
- [ ] Check that a register write and a register read in the same tick behave as intended. Example:
      `addi x1,x1,1` must read the old x1 and write the new one.

## 8. SYSTEM / FENCE / CSR

- [ ] FENCE / FENCE.I: decode them as a NOP.
- [ ] ECALL / EBREAK: at minimum, use them as a **halt** signal so test programs can stop the simulation.
- [ ] Decide whether to support Zicsr. The decoder already outputs `csr_addr`, but RV32IMA doesn't require
      CSRs. If they're left out, remove the output or mark it unused.

## 9. Top-level CPU

- [ ] Build the top-level circuit that wires everything together: PC → instruction memory → decoder →
      control + immediate generator + register unit → ALU / JMP-COND → memory → writeback → PC.
- [ ] Add debug outputs (PC, current instruction, x1–x31 or a selectable register, halt) so the CPU can be
      watched in TC.

## 10. Testing

- [ ] Set up a toolchain (`riscv64-unknown-elf-gcc -march=rv32ima -mabi=ilp32` or an online assembler) plus
      a script to turn the output into a format TC's program component accepts.
- [ ] Write small test programs, one per instruction group: arithmetic, immediates, LUI/AUIPC, branches,
      JAL/JALR (function call + return), loads and stores at every size and offset, M ops, and A ops
      (LR/SC success and failure, each AMO).
- [ ] Port or adapt the official `riscv-tests` (rv32ui, rv32um, rv32ua) once the basics work.
- [ ] Write a full program: Fibonacci, or a sort over an array in RAM.

## 11. Cleanup / housekeeping

- [ ] Delete `pdka` from the repo root. It's a stray `git log` dump.
- [ ] Merge the `Components/` folder (left over from the `jmp/cond` branch) into `Project components/`.
      `Project components/JMP-COND unit` uses the `JMP unit` and `COND unit` from `Components/`, so move
      those instead of deleting them. Then remove the dead drafts: `JMP-COND unit (fail)` and
      `Comparator Half (redundant)`.
- [ ] Remove the duplicates:
  - `32to64_sign_extender` vs `32to64signextender`
  - `General components/Cond unit` vs `Components/JMP-COND unit/COND unit`
  - `ALU parts & drafts/RV32IMA ALU` vs `Project components/RV32IMA ALU`

  Check which copy is actually used before deleting.
- [ ] Rename "Intermediete" → "Immediate" (folder and component names). Check in-game that nothing
      that depends on it breaks.
- [ ] Label the unlabeled pins: I-type and S-type inputs/outputs, the A extension unit output, the
      M extension output, and the 5-bit decoder outputs. Give register labels a consistent pattern too.
      About half are blank right now: Reg 1–4 are labeled and 5, 7, 9… aren't.
- [ ] Add descriptions to the components that have none: Instruction Decoder, register unit,
      JMP-COND unit, PC, and the A extension unit.
- [ ] Add a root `README.md`: project overview, the component list, the ALU opcode table, and the
      control-signal table from §1.
