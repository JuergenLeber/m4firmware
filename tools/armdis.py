#!/usr/bin/env python3
"""
armdis.py - reassemblable disassembler for Cortex-M (Thumb-2) flash images.

Turns a raw flash image into a GNU-as source file that rebuilds the
image byte-for-byte, with every code/flash address referenced through a
label so the code can be edited and grown (instructions inserted, functions
added) and the linker fixes up the references.

Pipeline:
  1. recursive-descent code discovery from the vector table, extra entry
     points, function pointers found in literal pools/data, and prologue
     scanning of left-over gaps
  2. classification of literal pools, jump tables (tbb/tbh) and data
  3. emission of a .S file; PC-relative operands become labels, absolute
     flash pointers in data become `.word label`
  4. per-instruction encoding check: every instruction is assembled at its
     original address and compared; instructions GNU as encodes
     differently fall back to an explicit width suffix and finally to
     `.inst` (with the disassembly kept as a comment)

Usage:
  armdis.py --base 0x08000000 --image fw.bin --out fw.S [--symbols syms.txt ...]
            [--ram 0x20000000:0x20020000] ...

symbols file (optional, one per line, '#' comments):
  0x08001234  name             [code|func|data|word|byte|ascii]   [size]
  -> names an address; optional type forces classification
"""
import argparse
import os
import re
import struct
import subprocess
import sys
import tempfile
from collections import defaultdict

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
from capstone import arm as A

TOOLPREFIX = os.environ.get("ARM_PREFIX", "arm-none-eabi-")

# instructions after which execution never falls through
def is_terminator(ins):
    m = ins.mnemonic
    ops = ins.operands
    if ins.id == A.ARM_INS_B and ins.cc in (A.ARM_CC_AL, A.ARM_CC_INVALID) and not in_it(ins):
        return True
    if ins.id in (A.ARM_INS_BX,) and ins.cc in (A.ARM_CC_AL, A.ARM_CC_INVALID) and not in_it(ins):
        return True
    if ins.id in (A.ARM_INS_TBB, A.ARM_INS_TBH):
        return True
    if ins.id in (A.ARM_INS_POP, A.ARM_INS_LDM, A.ARM_INS_LDR) and not in_it(ins):
        for o in ops:
            if o.type == A.ARM_OP_REG and o.reg == A.ARM_REG_PC and ins.cc in (A.ARM_CC_AL, A.ARM_CC_INVALID):
                return True
    if ins.id == A.ARM_INS_MOV and ops and ops[0].type == A.ARM_OP_REG and ops[0].reg == A.ARM_REG_PC and not in_it(ins):
        return True
    if ins.id == A.ARM_INS_UDF:
        return True
    return False


_it_state = {}


def in_it(ins):
    return _it_state.get(ins.address, False)


class Image:
    def __init__(self, data, base):
        self.data = data
        self.base = base
        self.end = base + len(data)

    def inr(self, a):
        return self.base <= a < self.end

    def u32(self, a):
        return struct.unpack_from("<I", self.data, a - self.base)[0]

    def u16(self, a):
        return struct.unpack_from("<H", self.data, a - self.base)[0]

    def u8(self, a):
        return self.data[a - self.base]


class Analyzer:
    def __init__(self, img, ram_ranges, symbols, forced):
        self.img = img
        self.md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
        self.md.detail = True
        self.ins = {}            # addr -> capstone insn
        self.owner = {}          # byte addr -> insn addr (for code bytes)
        self.data = {}           # byte addr -> kind ('lit', 'tbb', 'tbh', 'data', ...)
        self.funcs = set()       # function entry points (thumb)
        self.labels = set()      # branch targets
        self.datarefs = set()    # data addresses referenced
        self.jumptables = {}     # tbl addr -> (kind, n, base)
        self.ptrwords = {}       # addr of 4-byte word -> target addr (label) (+1 thumb)
        self.queue = []
        self.symbols = symbols
        self.forced = forced     # addr -> (type, size)
        self.bad_starts = set()
        self.itq = {}
        self.blobs = {}          # addr -> size, emitted via .incbin
        self.ram_ranges = ram_ranges

    # ------------------------------------------------------------ helpers
    def is_code(self, a):
        return a in self.owner

    def mark_data(self, a, n, kind):
        for i in range(n):
            if self.img.inr(a + i) and (a + i) not in self.owner:
                self.data.setdefault(a + i, kind)

    def add_entry(self, a, func=False):
        if not self.img.inr(a) or a & 1:
            return
        if func:
            self.funcs.add(a)
        else:
            self.labels.add(a)
        if a not in self.ins and a not in self.bad_starts:
            self.queue.append(a)

    def decode_one(self, a):
        off = a - self.img.base
        chunk = self.img.data[off:off + 4]
        try:
            return next(self.md.disasm(chunk, a, 1))
        except StopIteration:
            return None

    # ----------------------------------------------------------- tracing
    def trace(self, start):
        """Decode a basic-block chain linearly from start. Returns False if it
        ran into something undecodable (bad entry)."""
        a = start
        pending = []
        it_left = 0
        while True:
            if not self.img.inr(a):
                break
            if a in self.ins:
                break
            if a in self.data and self.data[a] != 'gap':
                break
            if a in self.owner:  # overlaps the middle of an instruction -> conflict
                return False
            ins = self.itq.pop(a, None) or self.decode_one(a)
            if ins is None:
                return False
            if ins.id == A.ARM_INS_IT:
                # decode the IT block in one go so capstone tracks the condition state
                n = len(ins.mnemonic) - 1
                off = a - self.img.base
                blk = list(self.md.disasm(self.img.data[off:off + 2 + 4 * n], a, 1 + n))
                for b in blk[1:]:
                    self.itq[b.address] = b
            # don't run into data
            for i in range(ins.size):
                if (a + i) in self.data and self.data[a + i] != 'gap':
                    return False if not pending else self._commit(pending)
            if ins.id == A.ARM_INS_IT:
                it_left = len(ins.mnemonic) - 1  # it, itt, itte, ...
                _it_state[a] = False
            else:
                _it_state[a] = it_left > 0
                if it_left:
                    it_left -= 1
            pending.append(ins)
            self._analyze_refs(ins, pending)
            if is_terminator(ins) and not _it_state.get(a, False):
                break
            a += ins.size
        return self._commit(pending)

    def _commit(self, pending):
        for ins in pending:
            self.ins[ins.address] = ins
            for i in range(ins.size):
                self.owner[ins.address + i] = ins.address
        return True

    def _analyze_refs(self, ins, pending):
        ops = ins.operands
        iid = ins.id
        # direct branches
        if iid in (A.ARM_INS_B, A.ARM_INS_BL, A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
            for o in ops:
                if o.type == A.ARM_OP_IMM:
                    t = o.imm & 0xffffffff
                    self.add_entry(t, func=(iid == A.ARM_INS_BL))
        # switch via address table:  adr rB, tbl ; ldr.w pc, [rB, rI, lsl #2]
        if iid == A.ARM_INS_LDR and ops[0].type == A.ARM_OP_REG and ops[0].reg == A.ARM_REG_PC \
                and ops[1].type == A.ARM_OP_MEM and ops[1].mem.index and ops[1].mem.base != A.ARM_REG_PC:
            self._addr_jumptable(ins, pending)
            return
        # PC-relative memory: literal loads, tbb/tbh
        if iid in (A.ARM_INS_TBB, A.ARM_INS_TBH):
            self._jumptable(ins, pending)
            return
        for o in ops:
            if o.type == A.ARM_OP_MEM and o.mem.base == A.ARM_REG_PC and o.mem.index == 0:
                t = ((ins.address + 4) & ~3) + o.mem.disp
                size = {A.ARM_INS_LDRB: 1, A.ARM_INS_LDRSB: 1, A.ARM_INS_LDRH: 2,
                        A.ARM_INS_LDRSH: 2, A.ARM_INS_LDRD: 8, A.ARM_INS_VLDR: 4}.get(iid, 4)
                if iid == A.ARM_INS_VLDR and ops[0].reg >= A.ARM_REG_D0 and ops[0].reg <= A.ARM_REG_D31:
                    size = 8
                self.mark_data(t, size, 'lit')
                self.datarefs.add(t)
                if size == 4 and t % 4 == 0 and self.img.inr(t + 3):
                    self._pointer_word(t)
                if size == 8:
                    for w in (t, t + 4):
                        if self.img.inr(w + 3):
                            self._pointer_word(w)
        if iid == A.ARM_INS_ADR:
            t = ((ins.address + 4) & ~3) + ops[1].imm
            self.datarefs.add(t)
        # add rX, pc, #imm  (pc-relative address formation)
        if iid in (A.ARM_INS_ADD, A.ARM_INS_ADDW, A.ARM_INS_SUB, A.ARM_INS_SUBW) and len(ops) == 3 \
                and ops[1].type == A.ARM_OP_REG and ops[1].reg == A.ARM_REG_PC and ops[2].type == A.ARM_OP_IMM:
            sign = -1 if iid in (A.ARM_INS_SUB, A.ARM_INS_SUBW) else 1
            t = ((ins.address + 4) & ~3) + sign * ops[2].imm
            self.datarefs.add(t)

    def _pointer_word(self, w):
        if self.data.get(w) == 'blob':
            return
        v = self.img.u32(w)
        if v & 1 and self.img.inr(v & ~1):
            self.ptrwords[w] = v
            self.add_entry(v & ~1, func=True)
        elif self.img.inr(v):
            self.ptrwords[w] = v
            self.datarefs.add(v)

    def _addr_jumptable(self, ins, pending):
        mem = ins.operands[1].mem
        tbl = bound = None
        for p in reversed(pending[-8:-1]):
            if tbl is None and p.id == A.ARM_INS_ADR and p.operands[0].reg == mem.base:
                tbl = ((p.address + 4) & ~3) + p.operands[1].imm
            if bound is None and p.id == A.ARM_INS_CMP and p.operands[0].type == A.ARM_OP_REG \
                    and p.operands[0].reg == mem.index and p.operands[1].type == A.ARM_OP_IMM:
                bound = p.operands[1].imm + 1
        if tbl is None or bound is None:
            print(f"warning: unresolved computed jump at {ins.address:#x}", file=sys.stderr)
            return
        self.mark_data(tbl, 4 * bound, 'jt')
        self.datarefs.add(tbl)
        for i in range(bound):
            w = tbl + 4 * i
            v = self.img.u32(w)
            if v & 1 and self.img.inr(v & ~1):
                self.ptrwords[w] = v
                self.add_entry(v & ~1)

    def _jumptable(self, ins, pending):
        """tbb [pc, rN] / tbh [pc, rN, lsl #1]. Table bound from preceding cmp rN,#k / bhi."""
        mem = ins.operands[0].mem
        idx = mem.index
        bound = None
        for p in reversed(pending[-8:-1]):
            if p.id == A.ARM_INS_CMP and p.operands[0].type == A.ARM_OP_REG and p.operands[0].reg == idx \
                    and p.operands[1].type == A.ARM_OP_IMM:
                bound = p.operands[1].imm + 1
                break
        tbl = ins.address + 4
        kind = 'tbb' if ins.id == A.ARM_INS_TBB else 'tbh'
        es = 1 if kind == 'tbb' else 2
        if bound is None:
            # fall back: read entries until a target would land inside the table
            n = 0
            lowest = None
            while True:
                e = tbl + n * es
                if lowest is not None and e >= lowest:
                    break
                v = self.img.u8(e) if es == 1 else self.img.u16(e)
                t = tbl + 2 * v
                lowest = t if lowest is None else min(lowest, t)
                n += 1
                if n > 512:
                    break
            bound = n
            print(f"warning: jump table at {tbl:#x} without bound, guessed {bound}", file=sys.stderr)
        self.jumptables[tbl] = (kind, bound)
        size = bound * es
        self.mark_data(tbl, size + (size & 1), kind)
        for i in range(bound):
            v = self.img.u8(tbl + i) if es == 1 else self.img.u16(tbl + 2 * i)
            self.add_entry(tbl + 2 * v)

    # ------------------------------------------------------------ driver
    def run(self, entries, vec_count):
        img = self.img
        # vector table
        self.mark_data(img.base, vec_count * 4, 'vec')
        for i in range(vec_count):
            w = img.base + 4 * i
            v = img.u32(w)
            if i == 0:
                continue
            if v & 1 and img.inr(v & ~1):
                self.ptrwords[w] = v
                self.add_entry(v & ~1, func=True)
        for a, (typ, size) in self.forced.items():
            if typ in ('code', 'func'):
                self.add_entry(a, func=(typ == 'func'))
            elif typ == 'blob':
                self.blobs[a] = size
                for i in range(size):
                    self.data[a + i] = 'blob'
                self.datarefs.add(a)
            else:
                self.mark_data(a, size or 1, 'data')
                self.datarefs.add(a)
        for e in entries:
            self.add_entry(e, func=True)
        self._drain()
        # gap scanning: function prologues and pointer words in data
        for _round in range(1000):
            before = len(self.ins)
            self._scan_data_pointers()
            self._drain()
            self._scan_gaps_for_prologues()
            self._drain()
            if len(self.ins) == before:
                break

    def _drain(self):
        while self.queue:
            a = self.queue.pop()
            if a in self.ins:
                continue
            if not self.trace(a):
                self.bad_starts.add(a)
                self.funcs.discard(a)
                self.labels.discard(a)
                print(f"warning: could not trace code at {a:#x}", file=sys.stderr)

    def _looks_like_func(self, a):
        if a in self.owner and a not in self.ins:
            return False
        if a in self.data and self.data[a] not in ('gap',):
            return False
        ins = self.decode_one(a)
        if ins is None:
            return False
        return ins.id in (A.ARM_INS_PUSH, A.ARM_INS_STMDB) or a in self.ins

    def _scan_gaps_for_prologues(self):
        """Speculatively decode code at the start of every unclassified gap
        (and at push-prologues inside gaps). Accepted only if the trace is
        clean: valid instructions ending in a terminator, sane literal and
        branch targets."""
        img = self.img
        a = img.base
        while a < img.end - 1:
            if a in self.owner or a in self.data:
                a += 1
                continue
            g = a
            while g < img.end and g not in self.owner and g not in self.data:
                g += 1
            # gap [a, g)
            p = a + (a & 1)
            while p + 1 < g and img.u16(p) in (0, 0xbf00):   # alignment padding
                p += 2
            cands = [p] + [q for q in range(p + 2, g - 1, 2) if self._is_prologue(q)]
            for c in cands:
                if c in self.owner or c in self.bad_starts or c in self.datarefs or self._ascii_at(c):
                    continue
                if self._speculate(c):
                    self.add_entry(c, func=True)
                    self._drain()
            a = g

    def _is_prologue(self, a):
        h = self.img.u16(a)
        return (h & 0xff00) == 0xb500 or h == 0xe92d

    def _ascii_at(self, a):
        n = 0
        while self.img.inr(a + n) and (0x20 <= self.img.u8(a + n) < 0x7f or self.img.u8(a + n) in (9, 10, 13)):
            n += 1
        # a C string: printable run terminated by NUL
        return n >= 4 and self.img.inr(a + n) and self.img.u8(a + n) == 0

    def _speculate(self, start):
        img = self.img
        a = start
        it_left = 0
        zeros = 0
        lits = set()
        for _ in range(1500):
            if a in lits:
                # ran into our own literal pool (e.g. after a call to a noreturn function)
                return True
            if not img.inr(a) or (a in self.data and self.data[a] != 'gap'):
                return False
            if a != start and a in self.datarefs:
                return False
            zeros = zeros + 1 if img.u16(a) == 0 else 0
            if zeros >= 3:
                return False
            if a in self.ins:
                return True
            if a in self.owner:
                return False
            ins = self.decode_one(a)
            if ins is None or ins.id in (A.ARM_INS_UDF, A.ARM_INS_SVC, A.ARM_INS_INVALID) or \
                    (ins.id == A.ARM_INS_BKPT and ins.operands[0].imm != 0xab):
                return False
            if ins.id == A.ARM_INS_IT:
                it_left = len(ins.mnemonic) - 1
            elif it_left:
                it_left -= 1
            for o in ins.operands:
                if o.type == A.ARM_OP_MEM and o.mem.base == A.ARM_REG_PC and o.mem.index == 0:
                    t = ((a + 4) & ~3) + o.mem.disp
                    if not img.inr(t) or t in self.owner:
                        return False
                    lits.add(t)
            if ins.id in (A.ARM_INS_B, A.ARM_INS_BL, A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
                t = [o for o in ins.operands if o.type == A.ARM_OP_IMM][0].imm & 0xffffffff
                if not img.inr(t) or t & 1 or (t in self.owner and t not in self.ins) or \
                        (t in self.data and self.data[t] != 'gap') or self.decode_one(t) is None:
                    return False
            if is_terminator(ins) and not it_left:
                return True
            a += ins.size
        return False

    def _scan_data_pointers(self):
        img = self.img
        for w in range(img.base, img.end - 3, 4):
            if w in self.owner or w in self.ptrwords:
                continue
            if self.data.get(w) in ('tbb', 'tbh', 'vec', 'blob', 'jt'):
                continue
            v = img.u32(w)
            if v & 1 and img.inr(v & ~1):
                t = v & ~1
                if t in self.ins or self._looks_like_func(t):
                    self.ptrwords[w] = v
                    self.add_entry(t, func=True)
            elif img.inr(v) and v >= img.base + 0x100 and not (v in self.owner and self.owner[v] != v):
                self.ptrwords[w] = v
                self.datarefs.add(v)


# --------------------------------------------------------------------------
# emission

def lab(a, an):
    name = an.symbols.get(a)
    if name:
        return name
    if a in an.funcs:
        return f"sub_{a:08x}"
    if a in an.ins:
        return f"loc_{a:08x}"
    return f"dat_{a:08x}"


def sym_expr(target, an, thumb=None):
    """Expression for a flash address: label or label+offset.
    thumb=None: instruction operand; True/False: data word with/without Thumb bit."""
    img = an.img
    if target in an.ins or target in an.labelset:
        base = target
    else:
        # find nearest preceding label
        base = an.nearest_label(target)
    s = lab(base, an)
    if target != base:
        s += f"+{target - base:#x}"
    if thumb is True and not (base in an.funcs and base in an.ins):
        s += "+1"
    if thumb is False and base in an.funcs and base in an.ins:
        s += "-1"   # .thumb_func symbols carry the Thumb bit
    return s


def ascii_ok(b):
    return 0x20 <= b < 0x7f or b in (9, 10, 13)


def gas_escape(bs):
    out = []
    for b in bs:
        c = chr(b)
        if c == '"':
            out.append('\\"')
        elif c == '\\':
            out.append('\\\\')
        elif b == 10:
            out.append('\\n')
        elif b == 13:
            out.append('\\r')
        elif b == 9:
            out.append('\\t')
        else:
            out.append(c)
    return ''.join(out)


IMM_BRANCH = (A.ARM_INS_B, A.ARM_INS_BL, A.ARM_INS_CBZ, A.ARM_INS_CBNZ)


def relax(m, ins, variant):
    """PC-relative instructions: variant 0 leaves the width to the assembler
    (relaxable when code moves), variant 1 pins the original width."""
    base = m[:-2] if m.endswith('.w') or m.endswith('.n') else m
    if variant == 0:
        return base
    return base + ('.w' if ins.size == 4 else '.n')


def ins_text(ins, an, variant):
    """Assembly text for an instruction. variant 0: plain, 1: width suffix."""
    m = ins.mnemonic
    opstr = ins.op_str
    iid = ins.id
    ops = ins.operands

    def width(m):
        if variant == 1 and not m.endswith('.w') and not m.endswith('.n'):
            return m + ('.w' if ins.size == 4 else '.n')
        return m

    if iid in IMM_BRANCH:
        t = [o for o in ops if o.type == A.ARM_OP_IMM][0].imm & 0xffffffff
        name = sym_expr(t, an)
        if iid in (A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
            reg = opstr.split(',')[0]
            return f"{m} {reg}, {name}"
        if iid == A.ARM_INS_BL:
            return f"bl {name}"
        return f"{relax(m, ins, variant)} {name}"
    if iid == A.ARM_INS_ADR:
        t = ((ins.address + 4) & ~3) + ops[1].imm
        reg = opstr.split(',')[0]
        return f"{relax('adr', ins, variant)} {reg}, {sym_expr(t, an)}"
    if iid in (A.ARM_INS_ADD, A.ARM_INS_ADDW, A.ARM_INS_SUB, A.ARM_INS_SUBW) and len(ops) == 3 \
            and ops[1].type == A.ARM_OP_REG and ops[1].reg == A.ARM_REG_PC and ops[2].type == A.ARM_OP_IMM:
        sign = -1 if iid in (A.ARM_INS_SUB, A.ARM_INS_SUBW) else 1
        t = ((ins.address + 4) & ~3) + sign * ops[2].imm
        reg = opstr.split(',')[0]
        return f"{relax('adr', ins, variant)} {reg}, {sym_expr(t, an)}"
    if iid in (A.ARM_INS_TBB, A.ARM_INS_TBH):
        return f"{m} {opstr}"
    # pc-relative loads
    for o in ops:
        if o.type == A.ARM_OP_MEM and o.mem.base == A.ARM_REG_PC and o.mem.index == 0:
            t = ((ins.address + 4) & ~3) + o.mem.disp
            pre = opstr[:opstr.index('[')].rstrip(', ').rstrip()
            mm = m if iid == A.ARM_INS_VLDR else relax(m, ins, variant)
            return f"{mm} {pre}, {sym_expr(t, an)}"
    return f"{width(m)} {opstr}".rstrip()


def build_listing(an, variants, args, check=False):
    """Produce lines of assembly. variants: addr -> 0/1/2 (2 = .inst)."""
    img = an.img
    out = []
    linemap = {}
    a = img.base
    out.append("\t.syntax unified")
    out.append("\t.cpu cortex-m4")
    out.append("\t.fpu fpv4-sp-d16")
    out.append("\t.thumb")
    out.append(f"\t.section {args.section}, \"ax\", %progbits")
    out.append("")
    labelset = an.labelset
    in_data = False
    while a < img.end:
        if a not in an.ins and a not in labelset and a % 4 == 2 and (a - 1) in an.owner \
                and img.inr(a + 2) and img.u16(a) in (0xbf00, 0x0000) and an.data.get(a + 2) in ('lit', 'vec'):
            # alignment padding in front of a literal pool
            out.append("\t.balign 4" if img.u16(a) == 0xbf00 else "\t.balign 4, 0")
            a += 2
            continue
        if a % 4 == 0 and a not in an.ins and an.data.get(a) == 'lit' and (a - 1) in an.owner:
            out.append("\t.balign 4")
        if a in labelset:
            name = lab(a, an)
            if a in an.funcs and a in an.ins:
                out.append("")
                out.append(f"\t.thumb_func")
                out.append(f"\t.global {name}")
                out.append(f"\t.type {name}, %function")
            elif a not in an.ins:
                out.append(f"\t.global {name}")
            out.append(f"{name}:")
        if a in an.ins:
            ins = an.ins[a]
            v = variants.get(a, 0)
            if check:
                out.append(f".Lc_{a:x}:")
            linemap[len(out) + 1] = a
            raw = img.data[a - img.base:a - img.base + ins.size]
            if v == 2:
                if ins.size == 2:
                    txt = f".inst.n 0x{struct.unpack('<H', raw)[0]:04x}"
                else:
                    hw = struct.unpack('<HH', raw)
                    txt = f".inst.w 0x{hw[0]:04x}{hw[1]:04x}"
                out.append(f"\t{txt:<40}@ {a:08x}: {ins.mnemonic} {ins.op_str}")
            else:
                out.append(f"\t{ins_text(ins, an, v):<40}@ {a:08x}")
            a += ins.size
            continue
        # data
        if a in an.blobs:
            n = an.blobs[a]
            fn = f"{lab(a, an)}.bin"
            open(os.path.join(os.path.dirname(os.path.abspath(args.out)), fn), "wb").write(
                img.data[a - img.base:a - img.base + n])
            out.append(f"\t.incbin \"{fn}\"{'':<20}@ {a:08x}..{a + n:08x}")
            a += n
            continue
        if a in an.jumptables:
            kind, n = an.jumptables[a]
            es = 1 if kind == 'tbb' else 2
            for i in range(n):
                e = a + i * es
                v = img.u8(e) if es == 1 else img.u16(e)
                t = a + 2 * v
                d = '.byte' if es == 1 else '.hword'
                out.append(f"\t{d} ({lab(t, an)}-{lab(a, an)})/2")
            a += n * es
            if kind == 'tbb' and n & 1 and a not in an.ins and a not in labelset and img.u8(a) == 0:
                out.append("\t.byte 0")
                a += 1
            continue
        if a in an.ptrwords and a % 4 == 0:
            v = an.ptrwords[a]
            if v & 1:
                t = v & ~1
                expr = sym_expr(t, an, thumb=True)
            else:
                expr = sym_expr(v, an, thumb=False)
            out.append(f"\t.word {expr:<35}@ {a:08x}")
            a += 4
            continue
        # run of plain bytes until next "interesting" address
        stop = a + 1
        while stop < img.end and stop not in labelset and stop not in an.ins and stop not in an.ptrwords \
                and stop not in an.jumptables:
            stop += 1
        chunk = img.data[a - img.base:stop - img.base]
        out.extend(emit_bytes(chunk, a))
        a = stop
    if check:
        out.append(f".Lc_{a:x}:")
    out.append("")
    return out, linemap


def emit_bytes(chunk, addr):
    lines = []
    i = 0
    n = len(chunk)
    while i < n:
        # ascii string run (>=4 printable chars, optionally NUL terminated)
        j = i
        while j < n and ascii_ok(chunk[j]):
            j += 1
        if j - i >= 4:
            s = chunk[i:j]
            for k in range(0, len(s), 64):
                part = s[k:k + 64]
                lines.append(f"\t.ascii \"{gas_escape(part)}\"")
            i = j
            continue
        # aligned words
        if (addr + i) % 4 == 0 and n - i >= 4 and not ascii_run_ahead(chunk, i):
            w = struct.unpack_from('<I', chunk, i)[0]
            lines.append(f"\t.word 0x{w:08x}{'':<25}@ {addr + i:08x}")
            i += 4
            continue
        lines.append(f"\t.byte 0x{chunk[i]:02x}")
        i += 1
    # merge consecutive .byte lines
    merged = []
    for l in lines:
        if l.startswith("\t.byte ") and merged and merged[-1].startswith("\t.byte ") and merged[-1].count(',') < 15:
            merged[-1] += ", " + l[7:]
        else:
            merged.append(l)
    return merged


def ascii_run_ahead(chunk, i):
    j = i
    while j < len(chunk) and ascii_ok(chunk[j]):
        j += 1
    return j - i >= 4


# --------------------------------------------------------------------------
# verification

def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r


def _build_check(an, variants, args, tmp):
    """Assemble+link the listing. Returns (errors{addr}, sizes_bad[], bytes_bad[], identical)."""
    img = an.img
    s = os.path.join(tmp, "chk.S")
    o = os.path.join(tmp, "chk.o")
    e = os.path.join(tmp, "chk.elf")
    b = os.path.join(tmp, "chk.bin")
    lines, linemap = build_listing(an, variants, args, check=True)
    open(s, "w").write("\n".join(lines) + "\n")
    r = subprocess.run([TOOLPREFIX + "as", "-L", "-I", os.path.dirname(os.path.abspath(args.out)), "-o", o, s],
                       capture_output=True, text=True)
    if r.returncode:
        errs = set()
        for line in r.stderr.splitlines():
            mm = re.match(r".*chk\.S:(\d+): Error", line)
            if mm and int(mm.group(1)) in linemap:
                errs.add(linemap[int(mm.group(1))])
        if not errs:
            raise RuntimeError(r.stderr)
        return errs, [], [], False
    run([TOOLPREFIX + "ld", f"-Ttext={img.base:#x}", "-o", e, o])
    run([TOOLPREFIX + "objcopy", "-O", "binary", "-j", args.section, e, b])
    syms = {}
    for line in run([TOOLPREFIX + "nm", e]).stdout.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2].startswith(".Lc_"):
            syms[int(parts[2][4:], 16)] = int(parts[0], 16)
    built = open(b, "rb").read()
    size_bad = [a for a, ins in an.ins.items()
                if a in syms and a + ins.size in syms and syms[a + ins.size] - syms[a] != ins.size]
    if size_bad:
        return set(), size_bad, [], False
    if built == img.data:
        return set(), [], [], True
    byte_bad = []
    for a, ins in an.ins.items():
        off = syms.get(a, a) - img.base
        if built[off:off + ins.size] != img.data[a - img.base:a - img.base + ins.size]:
            byte_bad.append(a)
    if not byte_bad:
        n = min(len(built), len(img.data))
        diff = next((i for i in range(n) if built[i] != img.data[i]), n)
        raise RuntimeError(f"data mismatch at {img.base + diff:#x} (sizes {len(built)} vs {len(img.data)})")
    return set(), [], byte_bad, False


def check_encodings(an, args):
    """Phase 1: everything at its original width (variant 1) must rebuild
    byte-identical; instructions that do not fall back to .inst (variant 2).
    Phase 2: PC-relative instructions are unpinned (variant 0, width chosen by
    the assembler so code can grow); those that then come out differently are
    pinned again."""
    variants = {a: 1 for a in an.ins}
    tmp = tempfile.mkdtemp(prefix="armdis_")
    for it in range(50):
        errs, sb, bb, ok = _build_check(an, variants, args, tmp)
        if ok:
            break
        for a in list(errs) + sb + bb:
            variants[a] = 2
    else:
        raise RuntimeError("phase 1 did not converge")
    for a in variants:
        if variants[a] == 1:
            variants[a] = 0
    for it2 in range(200):
        trial = dict(variants)
        for _ in range(20):
            errs, sb, bb, ok = _build_check(an, trial, args, tmp)
            # errors on pinned instructions are knock-on effects of a size change
            # elsewhere: freeze them as raw bytes for this round to find the cause
            pinned_errs = [a for a in errs if trial[a] == 1]
            if not pinned_errs:
                break
            for a in pinned_errs:
                trial[a] = 2
        if ok:
            break
        bump = [a for a in list(errs) + sb + bb if variants[a] == 0]
        if not bump:
            raise RuntimeError(f"phase 2 stuck at {[hex(a) for a in list(errs) + sb + bb][:10]}")
        for a in bump:
            variants[a] = 1
    else:
        raise RuntimeError("phase 2 did not converge")
    stats = defaultdict(int)
    for v in variants.values():
        stats[v] += 1
    print(f"encodings: relaxed/plain={stats[0]} pinned-width={stats[1]} .inst={stats[2]} "
          f"(iterations: {it + 1}+{it2 + 1})", file=sys.stderr)
    return variants


def read_sections(elf):
    """Return {addr: bytes} for every .tXXXX section of the check ELF."""
    import io
    data = open(elf, "rb").read()
    (e_shoff,) = struct.unpack_from("<I", data, 0x20)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 0x2E)
    secs = []
    for i in range(e_shnum):
        sh = struct.unpack_from("<IIIIIIIIII", data, e_shoff + i * e_shentsize)
        secs.append(sh)
    strtab = secs[e_shstrndx]
    out = {}
    for sh in secs:
        name_off, typ, flags, addr, off, size = sh[:6]
        nm = data[strtab[4] + name_off:data.index(b"\0", strtab[4] + name_off)].decode()
        if nm.startswith(".t") and typ == 1:
            out[addr] = data[off:off + size]
    return out


# --------------------------------------------------------------------------

STM32F40X_VECTORS = (
    ["_estack", "Reset_Handler", "NMI_Handler", "HardFault_Handler", "MemManage_Handler",
     "BusFault_Handler", "UsageFault_Handler", None, None, None, None, "SVC_Handler",
     "DebugMon_Handler", None, "PendSV_Handler", "SysTick_Handler"] +
    [n + "_IRQHandler" for n in (
        "WWDG PVD TAMP_STAMP RTC_WKUP FLASH RCC EXTI0 EXTI1 EXTI2 EXTI3 EXTI4 DMA1_Stream0 "
        "DMA1_Stream1 DMA1_Stream2 DMA1_Stream3 DMA1_Stream4 DMA1_Stream5 DMA1_Stream6 ADC CAN1_TX "
        "CAN1_RX0 CAN1_RX1 CAN1_SCE EXTI9_5 TIM1_BRK_TIM9 TIM1_UP_TIM10 TIM1_TRG_COM_TIM11 TIM1_CC "
        "TIM2 TIM3 TIM4 I2C1_EV I2C1_ER I2C2_EV I2C2_ER SPI1 SPI2 USART1 USART2 USART3 EXTI15_10 "
        "RTC_Alarm OTG_FS_WKUP TIM8_BRK_TIM12 TIM8_UP_TIM13 TIM8_TRG_COM_TIM14 TIM8_CC DMA1_Stream7 "
        "FSMC SDIO TIM5 SPI3 UART4 UART5 TIM6_DAC TIM7 DMA2_Stream0 DMA2_Stream1 DMA2_Stream2 "
        "DMA2_Stream3 DMA2_Stream4 ETH ETH_WKUP CAN2_TX CAN2_RX0 CAN2_RX1 CAN2_SCE OTG_FS "
        "DMA2_Stream5 DMA2_Stream6 DMA2_Stream7 USART6 I2C3_EV I2C3_ER OTG_HS_EP1_OUT OTG_HS_EP1_IN "
        "OTG_HS_WKUP OTG_HS DCMI CRYP HASH_RNG FPU").split()])


def vector_symbols(img, count, names):
    """Name vector targets. Targets shared by several vectors -> Default_Handler."""
    users = defaultdict(list)
    for i in range(1, count):
        v = img.u32(img.base + 4 * i)
        if v & 1 and img.inr(v & ~1):
            users[v & ~1].append(i)
    out = {}
    for t, idx in users.items():
        if len(idx) > 1 and 1 not in idx:
            out[t] = "Default_Handler"
        elif idx[0] < len(names) and names[idx[0]]:
            out[t] = names[idx[0]]
    return out


def load_symbols(path):
    syms, forced = {}, {}
    if not path or not os.path.exists(path):
        return syms, forced
    for line in open(path):
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        a = int(parts[0], 0)
        if len(parts) > 1 and parts[1] != '-':
            syms[a] = parts[1]
        if len(parts) > 2:
            forced[a] = (parts[2], int(parts[3], 0) if len(parts) > 3 else None)
    return syms, forced


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--base", type=lambda x: int(x, 0), required=True)
    ap.add_argument("--skip", type=lambda x: int(x, 0), default=0, help="bytes of file header to skip")
    ap.add_argument("--vectors", type=int, default=98, help="number of vector table entries")
    ap.add_argument("--vector-names", choices=["stm32f40x", "none"], default="stm32f40x")
    ap.add_argument("--entry", action="append", type=lambda x: int(x, 0), default=[])
    ap.add_argument("--symbols", action="append", default=[],
                    help="symbols file(s); earlier files take precedence")
    ap.add_argument("--section", default=".text")
    ap.add_argument("--ram", action="append", default=[])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    raw = open(args.image, "rb").read()[args.skip:]
    img = Image(raw, args.base)
    syms, forced = {}, {}
    for path in args.symbols:
        s2, f2 = load_symbols(path)
        # earlier files take precedence for names too: a name an earlier file
        # gives to another address is dropped here (a hand-written correction
        # in symbols.txt then moves a misplaced generated name)
        taken = set(syms.values())
        for k, v in s2.items():
            if v not in taken:
                syms.setdefault(k, v)
        for k, v in f2.items():
            forced.setdefault(k, v)
    # a name may only be used once
    seen = set()
    for k in sorted(syms):
        if syms[k] in seen:
            syms[k] = f"{syms[k]}_{k:08x}"
        seen.add(syms[k])
    if args.vector_names == "stm32f40x":
        for a, n in vector_symbols(img, args.vectors, STM32F40X_VECTORS).items():
            syms.setdefault(a, n)
    an = Analyzer(img, [], syms, forced)
    an.run(args.entry, args.vectors)

    # final label set: functions, branch targets, data refs, pointer targets
    labelset = set(an.funcs) | set(an.labels)
    for v in an.ptrwords.values():
        labelset.add(v & ~1 if v & 1 else v)
    for d in an.datarefs:
        if img.inr(d):
            labelset.add(d)
    for t in an.jumptables:
        labelset.add(t)
    labelset |= {a for a in syms if img.inr(a)}
    # labels must not sit in the middle of an instruction
    labelset = {l for l in labelset if not (l in an.owner and an.owner[l] != l)}
    an.labelset = labelset
    sorted_labels = sorted(labelset)
    import bisect

    def nearest(t):
        i = bisect.bisect_right(sorted_labels, t) - 1
        return sorted_labels[max(i, 0)]
    an.nearest_label = nearest

    ncode = len(an.owner)
    print(f"code bytes: {ncode} / {len(raw)} ({100 * ncode / len(raw):.1f}%), "
          f"insns: {len(an.ins)}, funcs: {len(an.funcs)}, labels: {len(labelset)}", file=sys.stderr)

    variants = check_encodings(an, args)
    lines, _ = build_listing(an, variants, args)
    header = [
        f"@ Generated by tools/armdis.py from {os.path.basename(args.image)}",
        f"@ load address {args.base:#010x}, {len(raw)} bytes",
        "",
    ]
    open(args.out, "w").write("\n".join(header + lines))


if __name__ == "__main__":
    main()
