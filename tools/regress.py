#!/usr/bin/env python3
"""regress.py - random-program regression test for the CPU+Board RV32IMA CPU.

Exports CPU+Board to Verilog with tc2verilog.py, simulates it in Icarus Verilog, and
compares it tick by tick with a Python RV32IMA reference model. Every tick checks the PC,
the fetched instruction, the register write, the writes into the RAM, HOLD and ERROR. At
the end of each program it also checks all 31 registers and the data region of RAM.

    python3 tools/regress.py                    # both suites (normal + fault), mmio map
    python3 tools/regress.py --map flat         # the board before the memory map is wired
    python3 tools/regress.py --suite normal -n 300
    python3 tools/regress.py --suite fault --kinds mem,jump
    python3 tools/regress.py --suite normal --program 1042     # rerun one program

Memory maps (--map)
  mmio    The default: the memory map of todo.md section 8d. The PC resets to 0x80000000,
          RAM is at 0x80000000 and up (bit 31 set), I/O is 0x10000000-0x11FFFFFF, and a
          load, store or atomic anywhere else halts with ERROR (BAD_ADDR). I/O loads read 0
          and I/O stores don't touch RAM (no devices are built yet).
  flat    The board before the map is wired: the PC resets to 0, every address goes to RAM
          (cut down to the RAM size), no address faults. The I/O block and the addr kind
          are left out.

Suites
  normal  Random programs that use every RV32IMA instruction: ALU and M ops with edge-case
          operands, loads/stores at every aligned offset, AMOs, LR/SC success and failure,
          forward branches, counted loops (backward branches), forward and backward JAL/JALR,
          calls and returns, odd JALR targets, FENCE, and untaken branches whose target
          is misaligned. With --map mmio, also loads, stores, LR/SC and AMOs at unused I/O
          addresses (read 0, write nothing). Each program ends with ECALL, which must halt
          the CPU.
  fault   Each program runs some random code, then one faulting instruction. The CPU must
          halt on exactly that instruction (HOLD = 1, PC frozen) with no register or memory
          write, and ERROR must match. Kinds:
            mem      misaligned LH/LHU/LW/SH/SW/LR/SC/AMO            -> ERROR
            addr     aligned load/store/LR/SC/AMO to an unmapped      -> ERROR
                     address (mmio only)
            jump     misaligned target of a taken branch, JAL, JALR  -> ERROR
            word     instruction whose low bits aren't 11 (0, 8, ...) -> ERROR
            illegal  unknown opcode with low bits 11 (0xFFFFFFFF...) -> halt, no ERROR
            system   ECALL, EBREAK, CSR*, MRET, WFI                  -> halt, no ERROR

The model encodes the behaviour the CPU is meant to have (todo.md sections 8a and 8d).
When the design changes (CSRs, traps, devices), change the model here in the same commit.

On a failure the program listing, image and a side-by-side trace go to
build/regress/failures/<suite>[-<kind>]-<seed>/, and the exit code is 1.
"""

import argparse
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build" / "regress"

# ---------------------------------------------------------------------------------------
# Design constants. Change these when the design changes (e.g. new devices in sections 8e/8f).
# ---------------------------------------------------------------------------------------

TOP = "CPU+Board"                # schematic exported as the top module (folder name)
TOP_MODULE = "CPU_Board"         # its Verilog module name
CORE_MODULE = "CPU_core"         # the core inside TOP (holds everything but the RAM)
REGFILE_MODULE = "register_unit"
PC_MODULE = "PC_register_and_counter"

RAM_SIZE = 1 << 16               # export size (--ram-size); the export wraps addresses
DATA_SIZE = 0x1000
MAX_TICKS = 20000                # safety cap per program

# Address layout, per memory map (--map). The program image goes into the RAM at offset
# addr - RAM_BASE; RAM_BASE's low bits are 0, so that's also what the export's own
# truncation of the address to the RAM size gives.
MAPS = {
    # Section 8d: RAM at 0x80000000 and up, I/O at 0x10000000-0x11FFFFFF, the rest faults.
    "mmio": dict(RAM_BASE=0x80000000, RESET_PC=0x80000000, PROG_LIMIT=0x80007000,
                 DATA_BASE=0x80008000),
    # Before the map is wired: everything is RAM, the PC resets to 0.
    "flat": dict(RAM_BASE=0x00000000, RESET_PC=0x00000000, PROG_LIMIT=0x00007000,
                 DATA_BASE=0x00008000),
}
MAP = "mmio"
RAM_BASE = RESET_PC = PROG_LIMIT = DATA_BASE = 0   # set by use_map() below
# PROG_LIMIT: the program must end below this.
# DATA_BASE: loads, stores and AMOs stay in [DATA_BASE, DATA_BASE+DATA_SIZE), apart from
# the I/O block and the addr fault kind.

IO_LO, IO_HI = 0x10000000, 0x11FFFFFF        # I/O region (mmio map)
# I/O addresses that stay unused once the devices of 8e/8f exist: not the UART
# (0x10000000-0x100000FF), TIMER (0x1100xxxx) or POWER (0x1110xxxx). Each range leaves 16
# bytes of room at the top for the I/O block's offsets.
IO_UNUSED = [(0x10000100, 0x10FFFFF0), (0x11010000, 0x110FFFF0), (0x11110000, 0x11FFFFF0)]


def use_map(name):
    global MAP, RAM_BASE, RESET_PC, PROG_LIMIT, DATA_BASE
    MAP = name
    m = MAPS[name]
    RAM_BASE, RESET_PC, PROG_LIMIT, DATA_BASE = (m["RAM_BASE"], m["RESET_PC"],
                                                  m["PROG_LIMIT"], m["DATA_BASE"])


use_map(MAP)


def region(addr):
    """Where a load/store/atomic address goes: 'ram', 'io' or 'bad' (BAD_ADDR)."""
    if MAP == "flat" or addr & 0x80000000:
        return "ram"
    if IO_LO <= addr <= IO_HI:
        return "io"
    return "bad"

# Section 6: ordinary stores do not clear an LR reservation, only SC (or a new LR) does.
STORE_CLEARS_RESERVATION = False

MASK = 0xFFFFFFFF


def sx(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def s32(v):
    return sx(v, 32)


# ---------------------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------------------

OP_LOAD, OP_FENCE, OP_IMM, OP_AUIPC = 0x03, 0x0F, 0x13, 0x17
OP_STORE, OP_AMO, OP_OP, OP_LUI = 0x23, 0x2F, 0x33, 0x37
OP_BRANCH, OP_JALR, OP_JAL, OP_SYSTEM = 0x63, 0x67, 0x6F, 0x73
VALID_OPCODES = {OP_LOAD, OP_FENCE, OP_IMM, OP_AUIPC, OP_STORE, OP_AMO, OP_OP, OP_LUI,
                 OP_BRANCH, OP_JALR, OP_JAL, OP_SYSTEM}

R_OPS = {  # name: (funct7, funct3)
    "add": (0x00, 0), "sub": (0x20, 0), "sll": (0x00, 1), "slt": (0x00, 2),
    "sltu": (0x00, 3), "xor": (0x00, 4), "srl": (0x00, 5), "sra": (0x20, 5),
    "or": (0x00, 6), "and": (0x00, 7),
    "mul": (0x01, 0), "mulh": (0x01, 1), "mulhsu": (0x01, 2), "mulhu": (0x01, 3),
    "div": (0x01, 4), "divu": (0x01, 5), "rem": (0x01, 6), "remu": (0x01, 7),
}
R_NAMES = {v: k for k, v in R_OPS.items()}
I_OPS = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
SHIFT_IMM = {"slli": (0x00, 1), "srli": (0x00, 5), "srai": (0x20, 5)}
LOADS = {"lb": 0, "lh": 1, "lw": 2, "lbu": 4, "lhu": 5}
STORES = {"sb": 0, "sh": 1, "sw": 2}
BRANCHES = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}
AMOS = {  # name: funct5
    "lr.w": 0x02, "sc.w": 0x03, "amoswap.w": 0x01, "amoadd.w": 0x00, "amoxor.w": 0x04,
    "amoand.w": 0x0C, "amoor.w": 0x08, "amomin.w": 0x10, "amomax.w": 0x14,
    "amominu.w": 0x18, "amomaxu.w": 0x1C,
}
AMO_NAMES = {v: k for k, v in AMOS.items()}
AMO_RMW = [n for n in AMOS if n not in ("lr.w", "sc.w")]
SIZE_OF_F3 = {0: 1, 1: 2, 2: 4}


def enc_r(f7, rs2, rs1, f3, rd, op):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def enc_i(imm, rs1, f3, rd, op):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def enc_s(imm, rs2, rs1, f3, op=OP_STORE):
    imm &= 0xFFF
    return ((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | op


def enc_b(imm, rs2, rs1, f3):
    assert -4096 <= imm < 4096 and imm % 2 == 0, imm
    imm &= 0x1FFF
    return (((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) | (rs1 << 15) \
        | (f3 << 12) | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | OP_BRANCH


def enc_u(imm20, rd, op):
    return ((imm20 & 0xFFFFF) << 12) | (rd << 7) | op


def enc_j(imm, rd):
    assert -(1 << 20) <= imm < (1 << 20) and imm % 2 == 0, imm
    imm &= 0x1FFFFF
    return (((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) | (((imm >> 11) & 1) << 20) \
        | (((imm >> 12) & 0xFF) << 12) | (rd << 7) | OP_JAL


def enc_amo(name, rd, rs1, rs2, aq=0, rl=0):
    return enc_r((AMOS[name] << 2) | (aq << 1) | rl, rs2, rs1, 2, rd, OP_AMO)


def imm_i(w):
    return sx(w >> 20, 12)


def imm_s(w):
    return sx(((w >> 25) << 5) | ((w >> 7) & 0x1F), 12)


def imm_b(w):
    return sx((((w >> 31) & 1) << 12) | (((w >> 7) & 1) << 11) | (((w >> 25) & 0x3F) << 5)
              | (((w >> 8) & 0xF) << 1), 13)


def imm_j(w):
    return sx((((w >> 31) & 1) << 20) | (((w >> 12) & 0xFF) << 12) | (((w >> 20) & 1) << 11)
              | (((w >> 21) & 0x3FF) << 1), 21)


def disasm(w, pc=None):
    """One-line disassembly; good enough for failure reports."""
    if w is None:
        return "?"
    if w & 3 != 3:
        return f".word 0x{w:08x}"
    op, rd, f3 = w & 0x7F, (w >> 7) & 31, (w >> 12) & 7
    rs1, rs2, f7 = (w >> 15) & 31, (w >> 20) & 31, w >> 25

    def tgt(off):
        return f"{off:+d}" + (f"  -> 0x{(pc + off) & MASK:x}" if pc is not None else "")

    if op == OP_OP and (f7, f3) in R_NAMES:
        return f"{R_NAMES[(f7, f3)]} x{rd}, x{rs1}, x{rs2}"
    if op == OP_IMM:
        if f3 in (1, 5):
            name = {(0, 1): "slli", (0, 5): "srli", (0x20, 5): "srai"}.get((f7, f3))
            if name:
                return f"{name} x{rd}, x{rs1}, {rs2}"
        else:
            name = {v: k for k, v in I_OPS.items()}[f3]
            return f"{name} x{rd}, x{rs1}, {imm_i(w)}"
    if op == OP_LUI:
        return f"lui x{rd}, 0x{w >> 12:x}"
    if op == OP_AUIPC:
        return f"auipc x{rd}, 0x{w >> 12:x}"
    if op == OP_LOAD and f3 in LOADS.values():
        name = {v: k for k, v in LOADS.items()}[f3]
        return f"{name} x{rd}, {imm_i(w)}(x{rs1})"
    if op == OP_STORE and f3 in STORES.values():
        name = {v: k for k, v in STORES.items()}[f3]
        return f"{name} x{rs2}, {imm_s(w)}(x{rs1})"
    if op == OP_BRANCH and f3 in BRANCHES.values():
        name = {v: k for k, v in BRANCHES.items()}[f3]
        return f"{name} x{rs1}, x{rs2}, {tgt(imm_b(w))}"
    if op == OP_JAL:
        return f"jal x{rd}, {tgt(imm_j(w))}"
    if op == OP_JALR and f3 == 0:
        return f"jalr x{rd}, {imm_i(w)}(x{rs1})"
    if op == OP_AMO and f3 == 2 and (f7 >> 2) in AMO_NAMES:
        name = AMO_NAMES[f7 >> 2]
        sfx = (".aq" if f7 & 2 else "") + (".rl" if f7 & 1 else "")
        if name == "lr.w":
            return f"lr.w{sfx} x{rd}, (x{rs1})"
        return f"{name}{sfx} x{rd}, x{rs2}, (x{rs1})"
    if op == OP_FENCE:
        return "fence.i" if f3 == 1 else "fence"
    if op == OP_SYSTEM:
        return {0x00000073: "ecall", 0x00100073: "ebreak", 0x30200073: "mret",
                0x10500073: "wfi"}.get(w, f"system 0x{w:08x}")
    return f".word 0x{w:08x}"


# ---------------------------------------------------------------------------------------
# Reference model
# ---------------------------------------------------------------------------------------

class ModelError(Exception):
    """The generator produced an encoding whose behaviour the CPU doesn't define yet."""


class Tick:
    __slots__ = ("pc", "instr", "wreg", "stores", "halt", "why", "access")

    def __init__(self, pc, instr):
        self.pc, self.instr = pc, instr
        self.wreg = None          # (rd, value) for a write to x1..x31, else None
        self.stores = {}          # RAM offset -> byte, for the bytes written into the RAM
        self.access = None        # (address, region) of a load/store/atomic, else None
        self.halt = None          # None, "halt" (HOLD only) or "error" (HOLD and ERROR)
        self.why = ""


class Model:
    """RV32IMA as the CPU implements it: single cycle, one instruction per tick, faults halt.

    The memory map (section 8d, --map mmio): RAM is at RAM_BASE and up, wrapped to the RAM
    size like the export does. An access to neither RAM nor I/O is BAD_ADDR: it halts with
    ERROR and writes nothing, the same as a misaligned access (BAD_MEM), so an access that
    is both needs no priority. Until the devices exist (8e/8f), every I/O load reads 0 and
    every I/O store is dropped. LR/SC/AMO at I/O work the same way: the load half reads 0
    and the store half is dropped, but the reservation still works on the address (the
    reservation unit doesn't look at the address decoder), so an LR at I/O sets it and an
    SC at I/O still clears it and returns 0 or 1 as usual. Instruction fetch isn't checked
    against the map yet; the generator never runs code outside RAM."""

    def __init__(self, image, ram_size=RAM_SIZE, reset_pc=None):
        self.mem = bytearray(ram_size)
        self.mem[:len(image)] = image      # image starts at RAM offset 0 (address RAM_BASE)
        self.amask = ram_size - 1
        self.x = [0] * 32
        self.pc = RESET_PC if reset_pc is None else reset_pc
        self.res_valid = False
        self.res_addr = 0

    def off(self, a):
        return (a - RAM_BASE) & self.amask

    def load(self, a, n):
        return sum(self.mem[self.off(a + i)] << (8 * i) for i in range(n))

    def step(self):
        pc = self.pc
        w = self.load(pc, 4)
        t = Tick(pc, w)

        def halt(kind, why):
            t.halt, t.why = kind, why
            return t

        if w & 3 != 3:
            return halt("error", "blank instruction" if w == 0 else "low bits not 11")
        op, rd, f3 = w & 0x7F, (w >> 7) & 31, (w >> 12) & 7
        rs1, rs2, f7 = (w >> 15) & 31, (w >> 20) & 31, w >> 25
        a, b = self.x[rs1], self.x[rs2]
        nxt = (pc + 4) & MASK
        val = None
        stores = {}

        def bad_target(target):
            return target & 3 != 0

        if op == OP_OP:
            if (f7, f3) not in R_NAMES:
                raise ModelError(f"OP with funct7={f7:#x} funct3={f3}")
            val = alu_r(R_NAMES[(f7, f3)], a, b)
        elif op == OP_IMM:
            imm = imm_i(w)
            if f3 == 1:
                if f7 != 0:
                    raise ModelError("slli with funct7 != 0")
                val = (a << rs2) & MASK
            elif f3 == 5:
                if f7 == 0:
                    val = a >> rs2
                elif f7 == 0x20:
                    val = (s32(a) >> rs2) & MASK
                else:
                    raise ModelError("srli/srai with bad funct7")
            else:
                name = {v: k for k, v in I_OPS.items()}[f3]
                val = alu_r(name[:-1] if name != "sltiu" else "sltu", a, imm & MASK)
        elif op == OP_LUI:
            val = w & 0xFFFFF000
        elif op == OP_AUIPC:
            val = (pc + (w & 0xFFFFF000)) & MASK
        elif op == OP_JAL:
            target = (pc + imm_j(w)) & MASK
            if bad_target(target):
                return halt("error", f"misaligned jump target 0x{target:x}")
            val, nxt = (pc + 4) & MASK, target
        elif op == OP_JALR:
            if f3 != 0:
                raise ModelError("jalr with funct3 != 0")
            target = (a + imm_i(w)) & MASK & ~1
            if bad_target(target):
                return halt("error", f"misaligned jump target 0x{target:x}")
            val, nxt = (pc + 4) & MASK, target
        elif op == OP_BRANCH:
            if f3 not in BRANCHES.values():
                raise ModelError(f"branch with funct3={f3}")
            taken = {0: a == b, 1: a != b, 4: s32(a) < s32(b), 5: s32(a) >= s32(b),
                     6: a < b, 7: a >= b}[f3]
            if taken:
                target = (pc + imm_b(w)) & MASK
                if bad_target(target):
                    return halt("error", f"misaligned branch target 0x{target:x}")
                nxt = target
        elif op == OP_LOAD:
            if f3 not in LOADS.values():
                raise ModelError(f"load with funct3={f3}")
            addr = (a + imm_i(w)) & MASK
            size = SIZE_OF_F3[f3 & 3]
            t.access = (addr, region(addr))
            if addr % size:
                return halt("error", f"misaligned load at 0x{addr:x}")
            if t.access[1] == "bad":
                return halt("error", f"load from unmapped address 0x{addr:x}")
            v = self.load(addr, size) if t.access[1] == "ram" else 0
            val = v if f3 & 4 else sx(v, 8 * size) & MASK
        elif op == OP_STORE:
            if f3 not in STORES.values():
                raise ModelError(f"store with funct3={f3}")
            addr = (a + imm_s(w)) & MASK
            size = SIZE_OF_F3[f3]
            t.access = (addr, region(addr))
            if addr % size:
                return halt("error", f"misaligned store at 0x{addr:x}")
            if t.access[1] == "bad":
                return halt("error", f"store to unmapped address 0x{addr:x}")
            stores = {(addr + i) & MASK: (b >> (8 * i)) & 0xFF for i in range(size)}
            if STORE_CLEARS_RESERVATION and addr == self.res_addr:
                self.res_valid = False
        elif op == OP_AMO:
            f5 = f7 >> 2
            if f3 != 2 or f5 not in AMO_NAMES:
                raise ModelError(f"AMO with funct3={f3} funct5={f5:#x}")
            name = AMO_NAMES[f5]
            addr = a
            t.access = (addr, region(addr))
            if addr % 4:
                return halt("error", f"misaligned {name} at 0x{addr:x}")
            if t.access[1] == "bad":
                return halt("error", f"{name} at unmapped address 0x{addr:x}")
            io = t.access[1] == "io"
            if name == "lr.w":
                if rs2 != 0:
                    raise ModelError("lr.w with rs2 != 0")
                val = 0 if io else self.load(addr, 4)
                self.res_valid, self.res_addr = True, addr
            elif name == "sc.w":
                ok = self.res_valid and self.res_addr == addr
                self.res_valid = False
                val = 0 if ok else 1
                if ok:
                    stores = {(addr + i) & MASK: (b >> (8 * i)) & 0xFF for i in range(4)}
            else:
                old = 0 if io else self.load(addr, 4)
                new = amo_op(name, old, b)
                val = old
                stores = {(addr + i) & MASK: (new >> (8 * i)) & 0xFF for i in range(4)}
        elif op == OP_FENCE:
            pass                                   # FENCE / FENCE.I: no-op on one hart
        elif op == OP_SYSTEM:
            return halt("halt", "SYSTEM instruction")   # until the CSR unit (8b) and traps (8c)
        else:
            return halt("halt", "illegal opcode")

        if val is not None and rd != 0:
            self.x[rd] = val & MASK
            t.wreg = (rd, val & MASK)
        if t.access and t.access[1] == "io":
            stores = {}                            # I/O stores don't reach the RAM
        t.stores = {self.off(addr): byte for addr, byte in stores.items()}
        for o, byte in t.stores.items():
            self.mem[o] = byte
        self.pc = nxt
        return t


def alu_r(name, a, b):
    sa, sb = s32(a), s32(b)
    if name == "add":
        return (a + b) & MASK
    if name == "sub":
        return (a - b) & MASK
    if name == "sll":
        return (a << (b & 31)) & MASK
    if name == "slt":
        return int(sa < sb)
    if name == "sltu":
        return int(a < b)
    if name == "xor":
        return a ^ b
    if name == "srl":
        return a >> (b & 31)
    if name == "sra":
        return (sa >> (b & 31)) & MASK
    if name == "or":
        return a | b
    if name == "and":
        return a & b
    if name == "mul":
        return (a * b) & MASK
    if name == "mulh":
        return ((sa * sb) >> 32) & MASK
    if name == "mulhsu":
        return ((sa * b) >> 32) & MASK
    if name == "mulhu":
        return ((a * b) >> 32) & MASK
    if name == "div":
        if b == 0:
            return MASK
        if sa == -(1 << 31) and sb == -1:
            return a
        q = abs(sa) // abs(sb)
        return (-q if (sa < 0) != (sb < 0) else q) & MASK
    if name == "divu":
        return MASK if b == 0 else a // b
    if name == "rem":
        if b == 0:
            return a
        if sa == -(1 << 31) and sb == -1:
            return 0
        r = abs(sa) % abs(sb)
        return (-r if sa < 0 else r) & MASK
    if name == "remu":
        return a if b == 0 else a % b
    raise ValueError(name)


def amo_op(name, old, b):
    return {
        "amoswap.w": b,
        "amoadd.w": (old + b) & MASK,
        "amoxor.w": old ^ b,
        "amoand.w": old & b,
        "amoor.w": old | b,
        "amomin.w": old if s32(old) <= s32(b) else b,
        "amomax.w": old if s32(old) >= s32(b) else b,
        "amominu.w": min(old, b),
        "amomaxu.w": max(old, b),
    }[name]


def branch_taken(f3, a, b):
    return {0: a == b, 1: a != b, 4: s32(a) < s32(b), 5: s32(a) >= s32(b),
            6: a < b, 7: a >= b}[f3]


# ---------------------------------------------------------------------------------------
# Program generator
# ---------------------------------------------------------------------------------------

VALUE_POOL = [0, 1, 2, 3, 4, 5, 31, 32, 33, 0x7FF, 0x800, 0xFFF, 0x7FFF, 0x8000, 0xFFFF,
              0x10000, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFFE, 0xFFFFFFFF,
              0xFFFFF800, 0xFFFF8000, 0x55555555, 0xAAAAAAAA, 0x0000FF80, 0x000000FF]
FAULT_KINDS = ["mem", "addr", "jump", "word", "illegal", "system"]
MMIO_ONLY_KINDS = {"addr"}


def fault_kinds():
    """Fault kinds the current map supports (flat: the same list, in the same order, as
    before the memory map, so seeds give the same programs)."""
    return [k for k in FAULT_KINDS if MAP == "mmio" or k not in MMIO_ONLY_KINDS]

# Unmapped addresses (not RAM, not I/O) for the addr fault kind; all word aligned.
UNMAPPED = [0x00000000, 0x00000400, 0x0000FFFC, 0x0FFFFFFC, 0x12000000, 0x20000000,
            0x7FFFFFFC]


class Asm:
    """A list of instruction words. Entries can be callables (labels, pc) -> word, which are
    resolved once all labels are placed, so forward references work."""

    def __init__(self, base):
        self.base = base
        self.items = []
        self.labels = {}
        self._n = 0

    @property
    def pc(self):
        return self.base + 4 * len(self.items)

    def new_label(self):
        self._n += 1
        return f"L{self._n}"

    def place(self, name):
        self.labels[name] = self.pc

    def here(self):
        name = self.new_label()
        self.place(name)
        return name

    def emit(self, item):
        self.items.append(item)

    def assemble(self):
        out = []
        for i, it in enumerate(self.items):
            pc = self.base + 4 * i
            out.append((it(self.labels, pc) if callable(it) else it) & MASK)
        return out


class Program:
    def __init__(self, seed, suite, words, data, kind=None, fault_pc=None, fault_expect=None):
        self.seed, self.suite, self.words, self.data = seed, suite, words, data
        self.kind, self.fault_pc, self.fault_expect = kind, fault_pc, fault_expect

    def image(self):
        """The RAM contents from offset 0 (address RAM_BASE)."""
        code, data = RESET_PC - RAM_BASE, DATA_BASE - RAM_BASE
        img = bytearray(data + DATA_SIZE)
        for i, w in enumerate(self.words):
            img[code + 4 * i: code + 4 * i + 4] = w.to_bytes(4, "little")
        img[data:data + DATA_SIZE] = self.data
        return bytes(img)


class Gen:
    def __init__(self, rng):
        self.rng = rng
        self.asm = Asm(RESET_PC)
        self.protected = set()

    # -- registers and values --

    def rd(self, allow_x0=True):
        if allow_x0 and self.rng.random() < 0.04:
            return 0
        choices = [r for r in range(1, 32) if r not in self.protected]
        return self.rng.choice(choices)

    def src(self):
        return 0 if self.rng.random() < 0.05 else self.rng.randrange(1, 32)

    def value(self):
        r = self.rng.random()
        if r < 0.45:
            return self.rng.choice(VALUE_POOL)
        if r < 0.6:
            return self.rng.randrange(-64, 64) & MASK
        return self.rng.getrandbits(32)

    def imm12(self):
        r = self.rng.random()
        if r < 0.25:
            return self.rng.choice([0, 1, -1, 2, 4, 31, 2047, -2048, -2, 0x7F0])
        if r < 0.6:
            return self.rng.randrange(-32, 32)
        return self.rng.randrange(-2048, 2048)

    def li(self, r, v):
        v &= MASK
        lo = sx(v, 12)
        hi = ((v - lo) >> 12) & 0xFFFFF
        if hi == 0:
            self.asm.emit(enc_i(lo, 0, 0, r, OP_IMM))
        else:
            self.asm.emit(enc_u(hi, r, OP_LUI))
            if lo != 0 or self.rng.random() < 0.3:
                self.asm.emit(enc_i(lo, r, 0, r, OP_IMM))

    def li_label(self, r, label, adj=0):
        def parts(L):
            v = (L[label] + adj) & MASK
            lo = sx(v, 12)
            return ((v - lo) >> 12) & 0xFFFFF, lo
        self.asm.emit(lambda L, pc: enc_u(parts(L)[0], r, OP_LUI))
        self.asm.emit(lambda L, pc: enc_i(parts(L)[1], r, 0, r, OP_IMM))

    def branch_to(self, f3, rs1, rs2, label):
        self.asm.emit(lambda L, pc: enc_b(L[label] - pc, rs2, rs1, f3))

    def jal_to(self, rd, label):
        self.asm.emit(lambda L, pc: enc_j(L[label] - pc, rd))

    # -- blocks: each falls through to the next instruction when it's done --

    def alu(self):
        r = self.rng.random()
        rd = self.rd()
        if r < 0.32:
            name = self.rng.choice(list(R_OPS)[:10])
            f7, f3 = R_OPS[name]
            self.asm.emit(enc_r(f7, self.src(), self.src(), f3, rd, OP_OP))
        elif r < 0.52:
            name = self.rng.choice(list(R_OPS)[10:])
            f7, f3 = R_OPS[name]
            self.asm.emit(enc_r(f7, self.src(), self.src(), f3, rd, OP_OP))
        elif r < 0.75:
            name = self.rng.choice(list(I_OPS))
            self.asm.emit(enc_i(self.imm12(), self.src(), I_OPS[name], rd, OP_IMM))
        elif r < 0.87:
            f7, f3 = SHIFT_IMM[self.rng.choice(list(SHIFT_IMM))]
            sh = self.rng.choice([0, 1, 31, self.rng.randrange(32)])
            self.asm.emit(enc_r(f7, sh, self.src(), f3, rd, OP_IMM))
        elif r < 0.93:
            self.asm.emit(enc_u(self.rng.getrandbits(20), rd, OP_LUI))
        else:
            self.asm.emit(enc_u(self.rng.choice([0, 1, 0xFFFFF, self.rng.getrandbits(20)]),
                                rd, OP_AUIPC))

    def setreg(self):
        self.li(self.rd(allow_x0=False), self.value())

    def mext_edge(self):
        """DIV/REM edge cases: divide by zero and INT_MIN / -1."""
        r1, r2 = self.rd(False), self.rd(False)
        if self.rng.random() < 0.5:
            self.li(r1, 0x80000000)
            self.li(r2, 0xFFFFFFFF)
        else:
            self.li(r1, self.value())
            self.li(r2, 0)
        name = self.rng.choice(["div", "divu", "rem", "remu", "mulh", "mulhsu", "mulhu"])
        f7, f3 = R_OPS[name]
        self.asm.emit(enc_r(f7, r2, r1, f3, self.rd(), OP_OP))

    def fence(self):
        if self.rng.random() < 0.2:
            self.asm.emit(0x0000100F)                                     # fence.i
        else:
            self.asm.emit((self.rng.getrandbits(8) << 20) | OP_FENCE)     # fence pred, succ

    def mem(self):
        """1-4 loads/stores near one base address, so stores are often read back."""
        rb = self.rd(False)
        self.protected.add(rb)
        count = self.rng.choice([1, 1, 2, 3, 4])
        anchor = DATA_BASE + self.rng.randrange(32, DATA_SIZE - 32)
        off0 = self.rng.choice([0, self.rng.randrange(-2000, 2000), self.rng.randrange(-16, 16)])
        base = (anchor & ~3) - off0
        self.li(rb, base)
        for _ in range(count):
            if self.rng.random() < 0.5:
                name = self.rng.choice(list(LOADS))
                size = SIZE_OF_F3[LOADS[name] & 3]
            else:
                name = self.rng.choice(list(STORES))
                size = SIZE_OF_F3[STORES[name]]
            addr = (anchor & ~3) + self.rng.randrange(-16, 16, size)
            off = addr - base
            if name in LOADS:
                self.asm.emit(enc_i(off, rb, LOADS[name], self.rd(), OP_LOAD))
            else:
                self.asm.emit(enc_s(off, self.src(), rb, STORES[name]))
        self.protected.discard(rb)

    def amo(self):
        rb = self.rd(False)
        self.li(rb, DATA_BASE + self.rng.randrange(0, DATA_SIZE, 4))
        name = self.rng.choice(AMO_RMW)
        rs2 = rb if self.rng.random() < 0.1 else self.src()
        self.asm.emit(enc_amo(name, self.rd(), rb, rs2, self.rng.getrandbits(1),
                              self.rng.getrandbits(1)))

    def lrsc(self):
        rb = self.rd(False)
        self.protected.add(rb)
        addr = DATA_BASE + self.rng.randrange(8, DATA_SIZE - 8, 4)
        self.li(rb, addr)
        rnd = self.rng.getrandbits
        variant = self.rng.choice(["ok", "ok", "nolr", "other", "store", "twolr", "twice"])
        if variant != "nolr":
            self.asm.emit(enc_amo("lr.w", self.rd(), rb, 0, rnd(1), rnd(1)))
        for _ in range(self.rng.randrange(3)):
            self.alu()
        sc_base = rb
        if variant == "other":
            r2 = self.rd(False)
            self.li(r2, addr + self.rng.choice([-4, 4, 64]))
            sc_base = r2
        elif variant == "store":
            self.asm.emit(enc_s(0, self.src(), rb, 2))
        elif variant == "twolr":
            r2 = self.rd(False)
            self.li(r2, addr + 4)
            self.asm.emit(enc_amo("lr.w", self.rd(), r2, 0))
        self.asm.emit(enc_amo("sc.w", self.rd(), sc_base, self.src(), rnd(1), rnd(1)))
        if variant == "twice":     # the reservation is gone after the first SC
            self.asm.emit(enc_amo("sc.w", self.rd(), rb, self.src()))
        self.protected.discard(rb)

    def io(self):
        """Loads, stores, LR/SC and AMOs at I/O addresses that stay unused once the UART,
        timer and power-off exist (IO_UNUSED): loads read 0, stores change nothing. mmio
        map only. When the devices are built (8e/8f), keep these away from them and add
        their own tests."""
        rng = self.rng
        lo, hi = rng.choice(IO_UNUSED)
        base = rng.choice([lo, hi, rng.randrange(lo, hi, 4)])
        rb = self.rd(False)
        self.protected.add(rb)
        self.li(rb, base)
        for _ in range(rng.choice([1, 1, 2, 3])):
            r = rng.random()
            if r < 0.4:
                name = rng.choice(list(LOADS))
                size = SIZE_OF_F3[LOADS[name] & 3]
                self.asm.emit(enc_i(rng.randrange(0, 16, size), rb, LOADS[name], self.rd(),
                                    OP_LOAD))
            elif r < 0.8:
                name = rng.choice(list(STORES))
                size = SIZE_OF_F3[STORES[name]]
                self.asm.emit(enc_s(rng.randrange(0, 16, size), self.src(), rb, STORES[name]))
            else:
                name = rng.choice(list(AMOS))
                self.asm.emit(enc_amo(name, self.rd(), rb, 0 if name == "lr.w" else self.src(),
                                      rng.getrandbits(1), rng.getrandbits(1)))
        self.protected.discard(rb)

    def branch(self, depth):
        f3 = self.rng.choice(list(BRANCHES.values()))
        rs1 = self.src()
        rs2 = rs1 if self.rng.random() < 0.15 else self.src()
        end = self.asm.new_label()
        self.branch_to(f3, rs1, rs2, end)
        for _ in range(self.rng.choice([0, 1, 1, 2, 3, 5])):
            self.alu()
        self.asm.place(end)

    def loop(self, depth):
        """Counted loop: tests backward branches, taken and (on exit) not taken."""
        c = self.rd(False)
        self.protected.add(c)
        n = self.rng.randrange(1, 5)
        variant = self.rng.choice(["bne", "blt", "bltu", "bge", "bgeu", "beq"])
        one = None
        if variant in ("bgeu", "beq"):         # these need a second register holding 1
            one = self.rd(False)
            self.protected.add(one)
            self.li(one, 1)
        self.li(c, n - 1 if variant == "bge" else n)
        top = self.asm.here()
        for _ in range(self.rng.randrange(1, 5)):
            self.block(depth + 1)
        self.asm.emit(enc_i(-1, c, 0, c, OP_IMM))
        if variant == "bne":
            self.branch_to(1, c, 0, top)
        elif variant == "blt":
            self.branch_to(4, 0, c, top)       # 0 < c
        elif variant == "bltu":
            self.branch_to(6, 0, c, top)
        elif variant == "bge":
            self.branch_to(5, c, 0, top)       # c >= 0, exits at -1
        elif variant == "bgeu":
            self.branch_to(7, c, one, top)     # c >= 1 unsigned, exits at 0
        else:
            t = self.rd(False)                 # t = (c != 0), loop while t == 1
            self.asm.emit(enc_r(0, c, 0, 3, t, OP_OP))
            self.branch_to(0, t, one, top)
        self.protected.discard(c)
        self.protected.discard(one)

    def junk(self):
        for _ in range(self.rng.choice([0, 1, 2, 4])):
            self.asm.emit(self.rng.getrandbits(32) if self.rng.random() < 0.5 else 0)

    def jal_fwd(self, depth):
        end = self.asm.new_label()
        self.jal_to(self.rd(), end)
        self.junk()                            # never executed
        self.asm.place(end)

    def backjump(self, depth):
        """jal -> L2, L2 jumps back to L1, L1 jumps forward past the end."""
        l1, l2, l3 = (self.asm.new_label() for _ in range(3))
        self.jal_to(self.rd(), l2)
        self.asm.place(l1)
        self.block(depth + 1)
        self.jal_to(self.rd(), l3)
        self.asm.place(l2)
        self.block(depth + 1)
        if self.rng.random() < 0.5:
            self.jal_to(self.rd(), l1)
        else:                                  # backward JALR through AUIPC
            rb = self.rd(False)
            rd = rb if self.rng.random() < 0.2 else self.rd()
            odd = self.rng.getrandbits(1)
            self.asm.emit(enc_u(0, rb, OP_AUIPC))
            self.asm.emit(lambda L, pc: enc_i(L[l1] - (pc - 4) + odd, rb, 0, rd, OP_JALR))
        self.asm.place(l3)

    def call(self, depth):
        lr = self.rd(False)
        self.protected.add(lr)
        func, end = self.asm.new_label(), self.asm.new_label()
        self.jal_to(lr, func)
        self.jal_to(self.rd(), end)
        self.asm.place(func)
        for _ in range(self.rng.randrange(1, 4)):
            self.block(depth + 1)
        self.asm.emit(enc_i(self.rng.choice([0, 0, 1]), lr, 0,
                            0 if self.rng.random() < 0.7 else self.rd(), OP_JALR))
        self.protected.discard(lr)
        self.asm.place(end)

    def jalr_fwd(self, depth):
        rb = self.rd(False)
        rd = rb if self.rng.random() < 0.2 else self.rd()
        end = self.asm.new_label()
        odd = self.rng.getrandbits(1)          # bit 0 of the sum must be cleared
        if self.rng.random() < 0.5:
            self.asm.emit(enc_u(0, rb, OP_AUIPC))
            self.asm.emit(lambda L, pc: enc_i(L[end] - (pc - 4) + odd, rb, 0, rd, OP_JALR))
        else:
            imm = self.rng.choice([0, self.rng.randrange(-64, 64), -2048, 2047 - 1])
            self.li_label(rb, end, odd - imm)
            self.asm.emit(enc_i(imm, rb, 0, rd, OP_JALR))
        self.junk()
        self.asm.place(end)

    def cond_values(self, f3, want):
        while True:
            a, b = self.value(), self.value()
            if self.rng.random() < 0.2:
                b = a
            if branch_taken(f3, a, b) == want:
                return a, b

    def negctl(self, depth):
        """Untaken branch whose target is misaligned: must not halt."""
        f3 = self.rng.choice(list(BRANCHES.values()))
        r1, r2 = self.rd(False), self.rd(False)
        a, b = self.cond_values(f3, False)
        if r1 == r2:
            b = a
            if branch_taken(f3, a, b):
                return
        self.li(r1, a)
        self.li(r2, b)
        self.asm.emit(enc_b(4 * self.rng.randrange(-3, 4) + 2, r2, r1, f3))

    BLOCKS = [("alu", 30), ("setreg", 6), ("mem", 18), ("amo", 6), ("lrsc", 5),
              ("branch", 10), ("loop", 5), ("jal_fwd", 3), ("backjump", 2), ("call", 3),
              ("jalr_fwd", 3), ("negctl", 2), ("mext_edge", 2), ("fence", 1), ("io", 3)]
    MMIO_ONLY_BLOCKS = {"io"}

    def block(self, depth=0):
        names = [n for n, _ in self.BLOCKS if not (depth >= 2 and n in ("loop", "call", "backjump"))
                 and not (MAP != "mmio" and n in self.MMIO_ONLY_BLOCKS)]
        weights = [w for n, w in self.BLOCKS if n in names]
        name = self.rng.choices(names, weights)[0]
        fn = getattr(self, name)
        if name in ("branch", "loop", "jal_fwd", "backjump", "call", "jalr_fwd", "negctl"):
            fn(depth)
        else:
            fn()

    def prologue(self):
        for r in range(1, 32):
            self.li(r, self.value())

    # -- faults: each emits setup code, then exactly one faulting instruction --

    def fault(self, kind):
        rng, asm = self.rng, self.asm
        if kind == "mem":
            choice = rng.choice(["lh", "lhu", "lw", "sh", "sw", "lr.w", "sc.w", "amo"])
            size = 2 if choice in ("lh", "lhu", "sh") else 4
            mis = rng.randrange(1, size, 2) if size == 2 else rng.randrange(1, 4)
            addr = DATA_BASE + rng.randrange(16, DATA_SIZE - 16, 4) + mis
            rb = self.rd(False)
            if choice in LOADS or choice in STORES:
                off = rng.choice([0, rng.randrange(-64, 64)])
                self.li(rb, addr - off)
                pc = asm.pc
                if choice in LOADS:
                    asm.emit(enc_i(off, rb, LOADS[choice], self.rd(False), OP_LOAD))
                else:
                    asm.emit(enc_s(off, self.src(), rb, STORES[choice]))
            else:
                if choice == "sc.w" and rng.random() < 0.5:     # with a live reservation
                    r2 = self.rd(False)
                    while r2 == rb:
                        r2 = self.rd(False)
                    self.li(r2, addr & ~3)
                    asm.emit(enc_amo("lr.w", self.rd(), r2, 0))
                self.li(rb, addr)
                name = rng.choice(AMO_RMW) if choice == "amo" else choice
                pc = asm.pc
                asm.emit(enc_amo(name, self.rd(False), rb, 0 if name == "lr.w" else self.src()))
            return pc, "error"
        if kind == "addr":
            assert MAP == "mmio"
            choice = rng.choice(["lb", "lbu", "lh", "lhu", "lw", "sb", "sh", "sw",
                                 "lr.w", "sc.w", "amo"])
            addr = rng.choice(UNMAPPED + [rng.randrange(0, IO_LO, 4),
                                          rng.randrange(IO_HI + 1, 0x80000000, 4)])
            if choice in LOADS or choice in STORES:
                if addr < 2048 and rng.random() < 0.3:      # absolute: offset from x0
                    rb, off = 0, addr
                else:
                    rb, off = self.rd(False), rng.choice([0, rng.randrange(-64, 64, 4)])
                    self.li(rb, addr - off)
                pc = asm.pc
                if choice in LOADS:
                    asm.emit(enc_i(off, rb, LOADS[choice], self.rd(False), OP_LOAD))
                else:
                    asm.emit(enc_s(off, self.src(), rb, STORES[choice]))
            else:
                rb = self.rd(False)
                self.li(rb, addr)
                name = rng.choice(AMO_RMW) if choice == "amo" else choice
                pc = asm.pc
                asm.emit(enc_amo(name, self.rd(False), rb, 0 if name == "lr.w" else self.src()))
            return pc, "error"
        if kind == "jump":
            choice = rng.choice(["jal", "branch", "jalr", "jalr_abs"])
            if choice == "jal":
                pc = asm.pc
                asm.emit(enc_j(4 * rng.randrange(-4, 5) + 2, self.rd(False)))
            elif choice == "branch":
                f3 = rng.choice(list(BRANCHES.values()))
                r1 = self.rd(False)
                r2 = self.rd(False)
                while r2 == r1:
                    r2 = self.rd(False)
                a, b = self.cond_values(f3, True)
                self.li(r1, a)
                self.li(r2, b)
                pc = asm.pc
                asm.emit(enc_b(4 * rng.randrange(-4, 5) + 2, r2, r1, f3))
            elif choice == "jalr":
                rb = self.rd(False)
                asm.emit(enc_u(0, rb, OP_AUIPC))
                pc = asm.pc
                off = 4 * rng.randrange(-4, 6) + rng.choice([2, 3])
                asm.emit(enc_i(off, rb, 0, self.rd(False), OP_JALR))
            else:
                rb = self.rd(False)
                imm = rng.randrange(-64, 64)
                target = (asm.pc + 16) | 2 | rng.getrandbits(1)
                self.li(rb, target - imm)
                pc = asm.pc
                asm.emit(enc_i(imm, rb, 0, self.rd(False), OP_JALR))
            return pc, "error"
        if kind == "word":
            w = rng.choice([0, 0x00000008, 0x00100000, 0xFFFFFFFC, 0x00000013 & ~1,
                            rng.getrandbits(32) & ~3 | rng.randrange(3),
                            rng.getrandbits(32) & ~3 | rng.randrange(3)])
            pc = asm.pc
            asm.emit(w)
            return pc, "error"
        if kind == "illegal":
            bad = [o for o in range(32) if (o << 2 | 3) not in VALID_OPCODES]
            w = rng.choice([0xFFFFFFFF,
                            (rng.getrandbits(25) << 7) | (rng.choice(bad) << 2) | 3])
            pc = asm.pc
            asm.emit(w)
            return pc, "halt"
        if kind == "system":
            csr = enc_i(rng.choice([0x300, 0x305, 0x341, 0xC00, rng.getrandbits(12)]),
                        self.src(), rng.choice([1, 2, 3, 5, 6, 7]), self.rd(), OP_SYSTEM)
            w = rng.choice([0x00000073, 0x00100073, 0x30200073, 0x10500073, csr,
                            (rng.getrandbits(25) << 7) | OP_SYSTEM])
            pc = asm.pc
            asm.emit(w)
            return pc, "halt"
        raise ValueError(kind)


def generate(seed, suite, kind=None):
    rng = random.Random(f"{suite}:{seed}")
    g = Gen(rng)
    g.prologue()
    fault_pc = expect = None
    if suite == "normal":
        target = rng.randrange(250, 900)
        while len(g.asm.items) < target:
            g.block()
    else:
        for _ in range(rng.randrange(0, 30)):
            g.block()
        fault_pc, expect = g.fault(kind)
        for _ in range(rng.randrange(0, 4)):
            g.block()
    g.asm.emit(0x00000073)                     # ecall: halt
    words = g.asm.assemble()
    if RESET_PC + 4 * len(words) > PROG_LIMIT:
        raise RuntimeError(f"program {suite}:{seed} too long ({len(words)} words)")
    data = bytes(rng.getrandbits(8) for _ in range(DATA_SIZE))
    return Program(seed, suite, words, data, kind, fault_pc, expect)


# ---------------------------------------------------------------------------------------
# Export, testbench, simulation
# ---------------------------------------------------------------------------------------

TB_TEMPLATE = r"""`timescale 1ns/1ns
// Generated by tools/regress.py. Prints one T line per tick (sampled just before the
// rising edge), then the registers (R), the data region of RAM (M) and END.
// T fields: PC, instruction, register write (enable, index, data), HOLD, ERROR, then for
// each store port of the RAM: enable, address, and its data bytes from the lowest.
module regress_tb;
    reg clk = 1'b0;
    reg rst = 1'b0;
    {top} dut (.clk(clk), .rst(rst));
    reg [8*1024-1:0] img;
    integer ticks, dlo, dhi, i, k, after;
    initial begin
        if (!$value$plusargs("img=%s", img)) begin $display("E missing +img"); $finish; end
        if (!$value$plusargs("ticks=%d", ticks)) ticks = 1000;
        if (!$value$plusargs("dlo=%d", dlo)) dlo = 0;
        if (!$value$plusargs("dhi=%d", dhi)) dhi = 0;
        for (k = 0; k < {ram_words}; k = k + 1) dut.{ram}[k] = 32'd0;
        $readmemh(img, dut.{ram});
        #1 rst = 1'b1;
        #1 rst = 1'b0;
        after = -1;
        for (i = 0; i < ticks && after != 0; i = i + 1) begin
            #4;
            $display("T %h %h %b %h %h %b %b{port_fmt}",
                {core}.PC, {core}.Instruction,
                {rf}.Input_enable, {rf}.In_reg_indx, {rf}.Input_data,
                {pcu}.HOLD, {core}.ERROR{port_args});
            if (after > 0) after = after - 1;
            else if (after < 0 && {pcu}.HOLD === 1'b1) after = 2;
            clk = 1'b1;
            #5 clk = 1'b0;
        end
        $display("R{reg_fmt}", {reg_args});
        for (k = dlo; k < dhi; k = k + 1) $display("M %h", dut.{ram}[k]);
        $display("END");
        $finish;
    end
endmodule
"""


def module_body(src, name):
    m = re.search(r"^module %s \(.*?^endmodule" % re.escape(name), src, re.S | re.M)
    if not m:
        raise SystemExit(f"regress: module {name} not found in the export")
    return m.group(0)


def instance_of(body, module, where):
    found = re.findall(r"^\s*%s (\w+) \(" % re.escape(module), body, re.M)
    if len(found) != 1:
        raise SystemExit(f"regress: expected one {module} inside {where}, found {len(found)}")
    return found[0]


def dut_expr(expr):
    """A Verilog expression from TOP's body, with its nets referred to from the testbench."""
    return re.sub(r"(?<![\w'.])([A-Za-z_]\w*)", r"dut.\1", expr.strip())


def main_ram(top):
    """The RAM the core fetches from. The board can hold others (the screen's text RAM), so
    follow the core's Instruction pin back to the memory it reads."""
    rams = re.findall(r"reg \[31:0\] (\w+) \[0:", top)
    pin = re.search(r"^\s*%s \w+ \(.*?\.Instruction\((\w+)\)" % re.escape(CORE_MODULE), top,
                    re.S | re.M)
    net, seen = pin and pin.group(1), set()
    while net and net not in seen:
        seen.add(net)
        m = re.search(r"^\s*(?:assign|wire(?: \[[^\]]+\])?) %s = (.+?);" % re.escape(net), top,
                      re.M)
        expr = m.group(1) if m else ""
        found = [r for r in rams if re.search(r"\b%s\[" % re.escape(r), expr)]
        if len(found) == 1:
            return found[0]
        net = expr if re.fullmatch(r"[A-Za-z_]\w*", expr) else None
    raise SystemExit(f"regress: can't tell which RAM in {TOP} holds the program, found {rams}")


def ram_store_ports(top, ram):
    """The RAM's store ports, from the export's write blocks in TOP: a list of
    (enable, address, [byte 0, byte 1, ...]) Verilog expressions. Watching the RAM itself,
    instead of the core's pins, shows what really gets written once the address decoder
    gates the ports (an I/O store must not write the RAM)."""
    ports = []
    for en, body in re.findall(r"always @\(posedge clk\)\s*if \((.+?)\) begin\n(.*?)\n\s*end",
                               top, re.S):
        writes = re.findall(r"\b%s\[\((.+?) \+ (\d+)\) >> 2\]\[.*?\] <= (.+?);" % re.escape(ram),
                            body)
        if not writes:
            continue
        addrs = {w[0] for w in writes}
        if len(addrs) != 1 or [int(w[1]) for w in writes] != list(range(len(writes))):
            raise SystemExit(f"regress: can't read a RAM store port in {TOP}:\n{body}")
        ports.append((en, writes[0][0], [w[2] for w in writes]))
    if not ports:
        raise SystemExit(f"regress: found no store ports on the RAM in {TOP}")
    return ports


STORE_PORTS = []          # byte count of each RAM store port, in T-line order


def build_testbench(vsrc):
    top = module_body(vsrc, TOP_MODULE)
    ram = main_ram(top)
    ports = ram_store_ports(top, ram)
    STORE_PORTS[:] = [len(b) for _, _, b in ports]
    port_fmt = "".join(" %b %h" + " %h" * len(b) for _, _, b in ports)
    port_args = "".join(", " + ", ".join(dut_expr(e) for e in [en, addr] + b)
                        for en, addr, b in ports)
    widths = re.findall(r"localparam %s_ADDR_WIDTH = (\d+);" % re.escape(ram.removesuffix("_mem")),
                        top)
    if len(widths) != 1 or (1 << int(widths[0])) != RAM_SIZE:
        raise SystemExit(f"regress: RAM size in the export ({widths}) isn't {RAM_SIZE}")
    core_i = instance_of(top, CORE_MODULE, TOP)
    core = module_body(vsrc, CORE_MODULE)
    rf_i = instance_of(core, REGFILE_MODULE, CORE_MODULE)
    pc_i = instance_of(core, PC_MODULE, CORE_MODULE)
    rf_body = module_body(vsrc, REGFILE_MODULE)
    regs = {int(n): f"Reg_{n}_out" for n in re.findall(r"reg \[31:0\] Reg_(\d+)_out;", rf_body)}
    if sorted(regs) != list(range(1, 32)):
        raise SystemExit(f"regress: {REGFILE_MODULE} should hold Reg_1_out..Reg_31_out, found "
                         f"{sorted(regs)}")
    core_p = f"dut.{core_i}"
    rf_p = f"{core_p}.{rf_i}"
    return TB_TEMPLATE.format(
        top=TOP_MODULE, ram=ram, ram_words=RAM_SIZE // 4, core=core_p, rf=rf_p,
        port_fmt=port_fmt, port_args=port_args,
        pcu=f"{core_p}.{pc_i}", reg_fmt=" %h" * 31,
        reg_args=", ".join(f"{rf_p}.{regs[k]}" for k in range(1, 32)))


def run(cmd, **kw):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)


def prepare(args):
    BUILD.mkdir(parents=True, exist_ok=True)
    vfile = BUILD / "v0.v"
    if args.verilog:
        vfile = Path(args.verilog).resolve()
        print(f"Using {vfile}")
    else:
        t0 = time.time()
        p = run([sys.executable, "tools/tc2verilog.py", "-v", "--top", TOP,
                 "--ram-size", str(RAM_SIZE), "-o", str(vfile)])
        log = p.stderr.strip().splitlines()
        (BUILD / "export.log").write_text(p.stderr)
        summary = log[-1] if log else "(no output)"
        if p.returncode != 0 or not vfile.exists():
            print(p.stderr)
            raise SystemExit("regress: export failed")
        print(f"Exported {TOP}: {summary} ({time.time() - t0:.1f}s, log in "
              f"{(BUILD / 'export.log').relative_to(ROOT)})")
        if args.verbose:
            for line in log[:-1]:
                print("  " + line)
    vsrc = vfile.read_text()
    tb = BUILD / "regress_tb.v"
    tb.write_text(build_testbench(vsrc))
    if shutil.which("iverilog") is None or shutil.which("vvp") is None:
        raise SystemExit("regress: needs Icarus Verilog (iverilog, vvp) on PATH")
    t0 = time.time()
    sim = BUILD / "sim.vvp"
    p = run(["iverilog", "-g2012", "-o", str(sim), str(vfile), str(tb)])
    if p.returncode != 0:
        print(p.stdout + p.stderr)
        raise SystemExit("regress: iverilog failed")
    print(f"Compiled with iverilog ({time.time() - t0:.1f}s)")
    return sim


def simulate(sim, prog, tmpdir):
    img = prog.image()
    hexfile = Path(tmpdir) / f"{prog.suite}-{prog.seed}.hex"
    with open(hexfile, "w") as f:
        for i in range(0, len(img), 4):
            f.write(f"{int.from_bytes(img[i:i + 4], 'little'):08x}\n")
    data = DATA_BASE - RAM_BASE                # RAM offset of the data region
    p = subprocess.run(["vvp", "-n", str(sim), f"+img={hexfile}", f"+ticks={MAX_TICKS}",
                        f"+dlo={data // 4}", f"+dhi={(data + DATA_SIZE) // 4}"],
                       capture_output=True, text=True)
    hexfile.unlink()
    return p.stdout


# ---------------------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------------------

def hx(s):
    try:
        return int(s, 16)
    except ValueError:
        return None                            # x or z bits


class DutTick:
    def __init__(self, fields):
        v = [hx(f) for f in fields]
        self.pc, self.instr = v[0], v[1]
        we, rd, data = v[2], v[3], v[4]
        self.ok = None not in v[:7]
        self.wreg = (rd, data) if we == 1 and rd not in (0, None) else None
        self.hold, self.error = v[5], v[6]
        self.stores = {}                       # RAM offset -> byte
        k = 7
        for n in STORE_PORTS:
            en, addr, val = v[k], v[k + 1], v[k + 2:k + 2 + n]
            k += 2 + n
            if en == 1 and addr is not None and None not in val:
                for i in range(n):
                    self.stores[(addr + i) & (RAM_SIZE - 1)] = val[i]
            elif en != 0:
                self.ok = False
        self.raw = " ".join(fields)


def fmt_w(w):
    return "none" if w is None else f"x{w[0]} = 0x{w[1]:08x}"


def fmt_st(s):
    """RAM writes, keyed by RAM offset (address - RAM_BASE)."""
    if not s:
        return "none"
    return ", ".join(f"RAM[0x{a:x}]=0x{b:02x}" for a, b in sorted(s.items()))


def compare(prog, out):
    """Returns (result dict). result['fail'] is None on a pass."""
    lines = out.splitlines()
    dut = [DutTick(ln.split()[1:]) for ln in lines if ln.startswith("T ")]
    regs = next((ln.split()[1:] for ln in lines if ln.startswith("R ")), None)
    memw = [hx(ln.split()[1]) for ln in lines if ln.startswith("M ")]
    res = {"ticks": 0, "fail": None, "trace": [], "halt": None}
    if "END" not in lines:
        res["fail"] = "simulation didn't finish:\n" + out[-2000:]
        return res
    m = Model(prog.image())
    halted_at = None
    for i, d in enumerate(dut):
        try:
            e = m.step()
        except ModelError as ex:
            res["fail"] = f"harness bug: generator made an undefined instruction at tick {i}: {ex}"
            return res
        res["trace"].append((i, e, d))
        if e.halt and halted_at is None:
            halted_at = i
            res["halt"] = (e.pc, e.halt, e.why)
        diffs = []
        if not d.ok:
            diffs.append(f"x/z on a signal: {d.raw}")
        if d.pc != e.pc:
            diffs.append(f"PC: expected 0x{e.pc:08x}, got {d.pc and hex(d.pc)}")
        if d.instr != e.instr:
            diffs.append(f"instruction: expected 0x{e.instr:08x}, got {d.instr and hex(d.instr)}")
        if d.wreg != e.wreg:
            diffs.append(f"register write: expected {fmt_w(e.wreg)}, got {fmt_w(d.wreg)}")
        if d.stores != e.stores:
            diffs.append(f"memory write: expected {fmt_st(e.stores)}, got {fmt_st(d.stores)}")
        if d.hold != int(e.halt is not None):
            diffs.append(f"HOLD: expected {int(e.halt is not None)}, got {d.hold}"
                         + (f" ({e.why})" if e.halt else ""))
        if d.error != int(e.halt == "error"):
            diffs.append(f"ERROR: expected {int(e.halt == 'error')}, got {d.error}"
                         + (f" ({e.why})" if e.halt else ""))
        if diffs:
            res["ticks"] = i + 1
            res["fail"] = (f"tick {i}, pc 0x{e.pc:08x}: {disasm(e.instr, e.pc)}\n    "
                           + "\n    ".join(diffs))
            return res
    res["ticks"] = len(dut)
    want = halted_at + 3 if halted_at is not None else MAX_TICKS
    if len(dut) != want:
        res["fail"] = f"ran {len(dut)} ticks, expected {want}"
        return res
    if halted_at is None:
        res["fail"] = f"no halt within {MAX_TICKS} ticks (generator should always reach ECALL)"
        return res
    if regs is None or len(regs) != 31:
        res["fail"] = "no register dump"
        return res
    for k in range(1, 32):
        got = hx(regs[k - 1])
        if got != m.x[k]:
            res["fail"] = (f"final x{k}: expected 0x{m.x[k]:08x}, got {regs[k - 1]} "
                           f"(writes matched, so the register unit stored it wrong)")
            return res
    for j, got in enumerate(memw):
        a = DATA_BASE + 4 * j
        o = m.off(a)
        exp = int.from_bytes(m.mem[o:o + 4], "little")
        if got != exp:
            res["fail"] = (f"final memory at 0x{a:x}: expected 0x{exp:08x}, got "
                           f"{'x' if got is None else hex(got)}")
            return res
    if len(memw) != DATA_SIZE // 4:
        res["fail"] = "incomplete memory dump"
        return res
    if prog.suite == "normal" and res["halt"][1:] != ("halt", "SYSTEM instruction"):
        res["fail"] = (f"harness bug: a normal program should only stop at its ECALL, the "
                       f"model stopped at {res['halt']}")
    if prog.suite == "fault" and res["halt"][:2] != (prog.fault_pc, prog.fault_expect):
        res["fail"] = (f"harness bug: expected the model to stop at 0x{prog.fault_pc:x} "
                       f"({prog.fault_expect}), it stopped at {res['halt']}")
    return res


def failure_name(suite, kind, seed):
    return f"{suite}-{kind}-{seed}" if kind else f"{suite}-{seed}"


def save_failure(prog, res):
    d = BUILD / "failures" / failure_name(prog.suite, prog.kind, prog.seed)
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "program.lst", "w") as f:
        for i, w in enumerate(prog.words):
            pc = RESET_PC + 4 * i
            mark = "  <-- fault" if pc == prog.fault_pc else ""
            f.write(f"{pc:08x}:  {w:08x}  {disasm(w, pc)}{mark}\n")
    img = prog.image()
    with open(d / "image.hex", "w") as f:
        for i in range(0, len(img), 4):
            f.write(f"{int.from_bytes(img[i:i + 4], 'little'):08x}\n")
    with open(d / "trace.txt", "w") as f:
        f.write("tick  pc        instruction             expected / got\n")
        for i, e, dt in res["trace"]:
            f.write(f"{i:5d} {e.pc:08x}  {disasm(e.instr, e.pc):<30}"
                    f" w:{fmt_w(e.wreg)} st:{fmt_st(e.stores)} halt:{e.halt}\n")
            dut_at = "DUT" if (dt.pc, dt.instr) == (e.pc, e.instr) else \
                f"DUT {dt.pc and hex(dt.pc)} {disasm(dt.instr, dt.pc)}"
            f.write(f"{'':16}{dut_at:<30} w:{fmt_w(dt.wreg)} st:{fmt_st(dt.stores)}"
                    f" hold:{dt.hold} err:{dt.error}\n")
        f.write("\n" + (res["fail"] or "") + "\n")
    return d


# ---------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    ap.add_argument("--map", choices=list(MAPS), default="mmio",
                    help="memory map to expect (default mmio; flat = the board before the "
                         "memory map is wired)")
    ap.add_argument("--suite", choices=["normal", "fault", "all"], default="all")
    ap.add_argument("-n", type=int, default=None,
                    help="programs per suite (default: 100 normal, 100 fault)")
    ap.add_argument("--seed", default="1",
                    help="first seed; program i uses seed+i (default 1; 'random' for a new one)")
    ap.add_argument("--program", type=int, default=None, help="run only this seed")
    ap.add_argument("--kinds", default=None,
                    help="fault kinds to generate, comma separated (default: all the map "
                         "supports)")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--verilog", help="use this exported Verilog instead of exporting again")
    ap.add_argument("--max-fail", type=int, default=10, help="failures to print in detail")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    use_map(args.map)
    all_kinds = fault_kinds()
    kinds = all_kinds if args.kinds is None else [k for k in args.kinds.split(",") if k]
    for k in kinds:
        if k not in all_kinds:
            ap.error(f"unknown fault kind {k!r} for --map {MAP}; choose from "
                     f"{', '.join(all_kinds)}")
    seed0 = random.randrange(1, 1 << 30) if args.seed == "random" else int(args.seed)
    suites = ["normal", "fault"] if args.suite == "all" else [args.suite]

    jobs = []
    for suite in suites:
        if args.program is not None:
            seeds = [args.program]
        else:
            seeds = range(seed0, seed0 + (args.n if args.n is not None else 100))
        for s in seeds:
            kind = kinds[s % len(kinds)] if suite == "fault" else None
            jobs.append((suite, s, kind))

    sim = prepare(args)
    for suite, s, kind in jobs:                # stale reports from earlier runs of these programs
        shutil.rmtree(BUILD / "failures" / failure_name(suite, kind, s), ignore_errors=True)
    print(f"Running {len(jobs)} programs (map {MAP}, seed "
          f"{seed0 if args.program is None else args.program}, {args.jobs} jobs)...")
    t0 = time.time()
    tmpdir = tempfile.mkdtemp(prefix="regress-")

    def one(job):
        suite, s, kind = job
        prog = generate(s, suite, kind)
        out = simulate(sim, prog, tmpdir)
        return prog, compare(prog, out)

    stats = {}
    failures = []
    try:
        with ThreadPoolExecutor(max_workers=args.jobs) as ex:
            for prog, res in ex.map(one, jobs):
                key = prog.suite if prog.suite == "normal" else f"fault/{prog.kind}"
                st = stats.setdefault(key, [0, 0, 0])
                st[0] += 1
                st[2] += res["ticks"]
                if res["fail"]:
                    st[1] += 1
                    failures.append((prog, res))
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    for i, (prog, res) in enumerate(failures[:args.max_fail]):
        d = save_failure(prog, res)
        label = f"{prog.suite}" + (f"/{prog.kind}" if prog.kind else "")
        print(f"\nFAIL {label} seed {prog.seed}: {res['fail']}")
        print(f"    details: {d.relative_to(ROOT)}/   rerun: python3 tools/regress.py "
              + ("--map flat " if MAP == "flat" else "")
              + f"--suite {prog.suite} --program {prog.seed}"
              + (f" --kinds {prog.kind}" if prog.kind and kinds != all_kinds else ""))
    if len(failures) > args.max_fail:
        print(f"\n... and {len(failures) - args.max_fail} more failures")

    print(f"\n{'suite':<16}{'programs':>9}{'failed':>8}{'ticks':>10}")
    for key in sorted(stats, key=lambda k: (k != "normal", k)):
        n, f, t = stats[key]
        print(f"{key:<16}{n:>9}{f:>8}{t:>10}")
    total_ticks = sum(s[2] for s in stats.values())
    print(f"\n{'PASS' if not failures else 'FAIL'}: {len(jobs) - len(failures)}/{len(jobs)} "
          f"programs, {total_ticks} ticks compared, {time.time() - t0:.1f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
