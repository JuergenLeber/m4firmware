#!/usr/bin/env python3
"""
espdis.py - reassemblable disassembler for ESP8266 (Xtensa LX106) firmware
images in the classic non-OS SDK layout (image at flash 0x0 + irom0 at
flash 0x10000).

Like armdis.py it produces GNU-as source that rebuilds the image
byte-for-byte, with code/flash/DRAM references expressed through labels.

  * code discovery is done with a small built-in LX106 decoder (lengths,
    branches, call0, l32r literals, returns), recursive descent from the
    entry point, exception vectors, function pointers in literals/data and
    speculative decoding of gaps
  * instruction text comes from xtensa-lx106-elf-objdump (on a synthetic ELF
    with one section per proven code run), operands with targets are
    replaced by labels
  * the source is assembled with --no-transform and every instruction is
    compared with the original; mismatches fall back to raw bytes

Usage:
  espdis.py --image ESPFIRM.BIN --skip 0x200 --outdir src [--symbols symbols.txt]
"""
import argparse
import bisect
import os
import re
import struct
import subprocess
import sys
import tempfile
from collections import defaultdict

XT = os.environ.get("XTENSA_PREFIX",
                    os.path.expanduser("~/.platformio/packages/toolchain-xtensa/bin/xtensa-lx106-elf-"))

IROM_FLASH_OFS = 0x10000
IROM_BASE = 0x40200000 + IROM_FLASH_OFS


# ---------------------------------------------------------------------------
# image parsing

class Region:
    def __init__(self, name, addr, data, code, section):
        self.name, self.addr, self.data, self.code, self.section = name, addr, data, code, section
        self.end = addr + len(data)


def parse_image(raw):
    magic, nseg, fmode, fsize, entry = struct.unpack_from("<BBBBI", raw, 0)
    assert magic == 0xE9, "not an ESP8266 image"
    p = 8
    segs = []
    for _ in range(nseg):
        a, l = struct.unpack_from("<II", raw, p)
        segs.append((a, raw[p + 8:p + 8 + l]))
        p += 8 + l
    hdr = dict(flash_mode=fmode, flash_size_freq=fsize, entry=entry, nseg=nseg)
    irom = raw[IROM_FLASH_OFS:]
    return hdr, segs, irom


def seg_section(a, idx):
    if 0x3FFE8000 <= a < 0x40000000:
        return ("dram0_%d" % idx, f".dram0.seg{idx}", False)
    if 0x40100000 <= a < 0x40110000:
        return ("iram0_%d" % idx, f".iram0.seg{idx}", True)
    raise ValueError(hex(a))


# ---------------------------------------------------------------------------
# LX106 decoder (only what is needed for flow analysis)

def sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


class Insn:
    __slots__ = ("addr", "size", "kind", "target", "lit", "term", "call", "invalid")

    def __init__(self, addr, size):
        self.addr, self.size = addr, size
        self.kind = None      # 'br', 'j', 'call', 'loop'
        self.target = None
        self.lit = None       # l32r literal address
        self.term = False
        self.call = False
        self.invalid = False


INVALID = set()     # addresses objdump/GAS refused (filled by the oracle loop in main)


def decode(mem, a):
    if a in INVALID:
        return None
    b0 = mem.u8(a)
    if b0 is None:
        return None
    op0 = b0 & 15
    if op0 >= 8:
        if op0 >= 14:
            return None
        b1 = mem.u8(a + 1)
        if b1 is None:
            return None
        ins = Insn(a, 2)
        t = (b0 >> 4) & 15
        r = (b1 >> 4) & 15
        if op0 == 0xC and t >= 8:                     # BEQZ.N / BNEZ.N
            imm6 = ((t & 3) << 4) | r
            ins.kind, ins.target = 'br', a + 4 + imm6
        elif op0 == 0xD:
            s = b1 & 15
            if r == 15:
                if t == 0 and s == 0:                  # RET.N
                    ins.term = True
                elif t == 1:                           # RETW.N (windowed, not on LX106)
                    return None
                elif t == 6:                           # ILL.N
                    return None
            elif r != 0:                               # MOV.N (r=0); others reserved
                return None
        return ins
    b1, b2 = mem.u8(a + 1), mem.u8(a + 2)
    if b1 is None or b2 is None:
        return None
    w = b0 | (b1 << 8) | (b2 << 16)
    ins = Insn(a, 3)
    if w == 0:
        return None                                    # ILL
    if op0 == 1:                                       # L32R
        imm16 = w >> 8
        ins.lit = ((a + 3) & ~3) + ((imm16 - 0x10000) << 2)
    elif op0 == 5:                                     # CALLn
        n = (w >> 4) & 3
        if n != 0:
            return None
        off = sext(w >> 6, 18)
        ins.kind, ins.target, ins.call = 'call', (a & ~3) + (off << 2) + 4, True
    elif op0 == 6:
        n = (w >> 4) & 3
        m = (w >> 6) & 3
        if n == 0:                                     # J
            ins.kind, ins.target, ins.term = 'j', a + 4 + sext(w >> 6, 18), True
        elif n == 1:                                   # BEQZ/BNEZ/BLTZ/BGEZ
            ins.kind, ins.target = 'br', a + 4 + sext(w >> 12, 12)
        elif n == 2:                                   # BEQI/BNEI/BLTI/BGEI
            ins.kind, ins.target = 'br', a + 4 + sext(w >> 16, 8)
        else:
            if m == 0:                                 # ENTRY (windowed)
                return None
            if m == 1:
                r = (w >> 12) & 15
                if r in (8, 9, 10):                    # LOOP/LOOPNEZ/LOOPGTZ
                    ins.kind, ins.target = 'loop', a + 4 + (w >> 16)
                else:
                    return None                        # BF/BT: no boolean option
            else:                                      # BLTUI/BGEUI
                ins.kind, ins.target = 'br', a + 4 + sext(w >> 16, 8)
    elif op0 == 7:                                     # RRI8 branches
        ins.kind, ins.target = 'br', a + 4 + sext(w >> 16, 8)
    elif op0 == 0:
        op1 = (w >> 16) & 15
        op2 = (w >> 20) & 15
        r = (w >> 12) & 15
        s = (w >> 8) & 15
        t = (w >> 4) & 15
        if op1 == 0 and op2 == 0:
            if r == 0:
                m, n = t >> 2, t & 3
                if m == 0:
                    return None                        # ILL
                if m == 2:
                    if n == 0:                         # RET
                        if s != 0:
                            return None
                        ins.term = True
                    elif n == 2:                       # JX
                        ins.term = True
                    else:
                        return None
                elif m == 3:
                    if n == 0:                         # CALLX0
                        ins.call = True
                    else:
                        return None
                else:
                    return None
            elif r == 3:                               # RFE/RFUE/RFDE, RFI
                if not ((t == 0 and s in (0, 1, 2)) or t == 1):
                    return None
                ins.term = True
    elif op0 == 2:                                     # LSAI
        r = (w >> 12) & 15
        if r in (3, 7, 8, 11, 14, 15):                 # reserved / CACHE / L32AI / S32C1I / S32RI
            return None
    elif op0 in (3, 4):                                # LSCI (FP) / MAC16: not on LX106
        return None
    if op0 == 0:
        op1 = (w >> 16) & 15
        op2 = (w >> 20) & 15
        r = (w >> 12) & 15
        if op1 >= 6:                                   # CUST, LSCX/LSC4 (FP, windowed), FP0/FP1
            return None
        if op1 == 0:
            if op2 in (5, 7):                          # TLB, reserved
                return None
            if op2 == 0 and r >= 8:                    # ANY4/ALL4/ANY8/ALL8 (booleans), reserved
                return None
            if op2 == 0 and r == 1:                    # MOVSP (windowed)
                return None
            if op2 == 4 and r in (5, 7, 8, 9, 10, 11, 12, 13):   # ROTW etc.
                return None
        if op1 == 2 and op2 < 8:
            return None
        if op1 == 1 and op2 in (5, 7, 14, 15):         # reserved, IMP (cache/ICT)
            return None
        if op1 == 3 and op2 in (14, 15):               # RUR/WUR: no user registers
            return None
        if op1 in (4, 5):                              # EXTUI: shift + width <= 32
            shift = ((w >> 8) & 15) | ((op1 & 1) << 4)
            if shift + op2 + 1 > 32:
                return None
        if op1 == 3 and op2 in (12, 13):               # MOVF/MOVT (booleans)
            return None
    return ins


# ---------------------------------------------------------------------------

class Memory:
    def __init__(self, regions):
        self.regions = sorted(regions, key=lambda r: r.addr)
        self.starts = [r.addr for r in self.regions]

    def region(self, a):
        i = bisect.bisect_right(self.starts, a) - 1
        if i >= 0 and a < self.regions[i].end:
            return self.regions[i]
        return None

    def u8(self, a):
        r = self.region(a)
        return r.data[a - r.addr] if r else None

    def u32(self, a):
        r = self.region(a)
        if not r or a + 4 > r.end:
            return None
        return struct.unpack_from("<I", r.data, a - r.addr)[0]

    def inr(self, a):
        return self.region(a) is not None

    def is_code_region(self, a):
        r = self.region(a)
        return r is not None and r.code


class Analyzer:
    def __init__(self, mem, syms, forced):
        self.mem = mem
        self.ins = {}
        self.owner = {}
        self.data = {}
        self.funcs = set()
        self.labels = set()
        self.datarefs = set()
        self.ptrwords = {}
        self.queue = []
        self.bad = set()
        self.syms = syms
        self.forced = forced
        self.blobs = {}
        self.jtab_entries = set()
        self.pending_jx = set()

    def mark_data(self, a, n, kind):
        for i in range(n):
            if (a + i) not in self.owner:
                self.data.setdefault(a + i, kind)

    def add_entry(self, a, func=False):
        if not self.mem.is_code_region(a):
            return
        (self.funcs if func else self.labels).add(a)
        if a not in self.ins and a not in self.bad:
            self.queue.append(a)

    def trace(self, start):
        a = start
        pend = []
        while True:
            if not self.mem.is_code_region(a) or a in self.ins:
                break
            if a in self.data:
                break
            if a in self.owner:
                return False
            ins = decode(self.mem, a)
            if ins is None or not self._valid(ins) or \
                    any((a + i) in self.data or (a + i) in self.owner for i in range(1, ins.size)):
                if pend:
                    break       # e.g. fell through after a call to a noreturn function
                return False
            pend.append(ins)
            if ins.term and ins.kind is None and ins.size == 3 and self._is_jx(a):
                self.pending_jx.add(a)
            if ins.lit is not None:
                self.mark_data(ins.lit, 4, 'lit')
                self.datarefs.add(ins.lit)
            if ins.term:
                break
            a += ins.size
        for ins in pend:
            self.ins[ins.addr] = ins
            for i in range(ins.size):
                self.owner[ins.addr + i] = ins.addr
        for ins in pend:
            if ins.target is not None:
                if ins.kind == 'loop':
                    self.labels.add(ins.target)
                    self.add_entry(ins.target)
                else:
                    self.add_entry(ins.target, func=(ins.kind == 'call'))
            if ins.lit is not None:
                self._literal(ins.lit)
        return True

    def _w(self, a):
        return self.mem.u8(a) | (self.mem.u8(a + 1) << 8) | (self.mem.u8(a + 2) << 16)

    def _is_jx(self, a):
        w = self._w(a)
        return (w & 0xfff0ff) == 0x0000a0

    B4CONSTU = [32768, 65536, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 32, 64, 128, 256]

    def _jtable(self, pend):
        """l32r aB, TABLE ; addx2 aT, aI, aI ; add aT, aT, aB ; jx aT
        -> TABLE is a sequence of 3-byte `j` instructions."""
        base = stride = n = None
        boundreg = idxreg = None
        plus = 0
        for p in reversed(pend[:-1]):
            if boundreg is not None and n is None:
                imm = self._movi(p.addr, p.size, boundreg)
                if imm is not None:
                    n = imm + plus
            if p.size == 3:
                w = self._w(p.addr)
                op0, op1, op2 = w & 15, (w >> 16) & 15, (w >> 20) & 15
                if op0 == 0 and op1 == 0 and op2 == 9 and stride is None:     # ADDX2
                    stride, idxreg = 3, (w >> 8) & 15
                if op0 == 0 and op1 == 0 and op2 == 10 and stride is None:    # ADDX4 -> address table
                    stride, idxreg = 4, (w >> 8) & 15
                if p.lit is not None and base is None:
                    v = self.mem.u32(p.lit)
                    if v is not None and self.mem.is_code_region(v):
                        base = v
                if op0 == 6 and ((w >> 4) & 3) == 3 and ((w >> 6) & 3) in (2, 3) and n is None:  # BLTUI/BGEUI
                    n = self.B4CONSTU[(w >> 12) & 15]
                if op0 == 7 and ((w >> 12) & 15) in (3, 11) and n is None and boundreg is None:  # BLTU/BGEU
                    rs, rt = (w >> 8) & 15, (w >> 4) & 15
                    if rs == idxreg:          # b?? idx, K   -> idx < K
                        boundreg, plus = rt, 0
                    elif rt == idxreg:        # b?? K, idx   -> idx <= K
                        boundreg, plus = rs, 1
        if base is None and stride == 4:
            for p in reversed(pend[:-1]):
                if p.lit is not None:
                    v = self.mem.u32(p.lit)
                    if v is not None and self.mem.inr(v):
                        base = v
                        break
        if base is None or stride is None or n is None or n > 256:
            return False
        if stride == 4:
            for i in range(n):
                w = base + 4 * i
                v = self.mem.u32(w)
                if v is None or not self.mem.is_code_region(v):
                    break
                self.mark_data(w, 4, 'jt')
                self.ptrwords[w] = v
                self.labels.add(v)
                self.queue.append(v)
            self.datarefs.add(base)
            return True
        for i in range(n):
            e = base + stride * i
            ins = decode(self.mem, e)
            if ins is None or ins.kind != 'j':
                break
            self.labels.add(e)
            self.jtab_entries.add(e)
            self.queue.append(e)
        return True

    def _context(self, a, k=14):
        """up to k decoded instructions ending with the one at a (walking back linearly)"""
        ctx = [self.ins[a]]
        p = a - 1
        while len(ctx) < k and p in self.owner:
            ia = self.owner[p]
            ctx.insert(0, self.ins[ia])
            p = ia - 1
        return ctx

    def resolve_jx(self):
        for a in sorted(self.pending_jx):
            if a in self.ins and self._jtable(self._context(a)):
                self.pending_jx.discard(a)

    def _movi(self, a, size, reg):
        """immediate of `movi reg, imm` / `movi.n reg, imm` at a, else None"""
        b0, b1 = self.mem.u8(a), self.mem.u8(a + 1)
        if size == 2:
            t = (b0 >> 4) & 15
            if (b0 & 15) == 0xC and t < 8 and (b1 & 15) == reg:
                imm = ((t & 7) << 4) | (b1 >> 4)
                return imm if imm < 96 else imm - 128
            return None
        w = self._w(a)
        if (w & 15) == 2 and ((w >> 12) & 15) == 0xA and ((w >> 4) & 15) == reg:
            return sext((((w >> 8) & 15) << 8) | (w >> 16), 12)
        return None

    def _valid(self, ins):
        if ins.lit is not None:
            if not self.mem.inr(ins.lit) or ins.lit in self.owner or self.mem.u32(ins.lit) is None:
                return False
        if ins.target is not None:
            t = ins.target
            if not self.mem.is_code_region(t) or (t in self.owner and t not in self.ins):
                return False
            if ins.kind == 'call' and (t % 4 or decode(self.mem, t) is None):
                return False
        return True

    def _literal(self, la):
        v = self.mem.u32(la)
        if v is None:
            return
        if self.mem.inr(v):
            self.ptrwords[la] = v
            if self.mem.is_code_region(v) and v % 4 == 0 and self._plausible_func(v):
                self.add_entry(v, func=True)
            else:
                self.datarefs.add(v)

    def _plausible_func(self, a):
        if a in self.ins:
            return True
        if a in self.owner or a in self.data:
            return False
        return self._speculate(a)

    def drain(self):
        while self.queue:
            a = self.queue.pop()
            if a in self.ins or a in self.bad:
                continue
            if not self.trace(a):
                self.bad.add(a)
                self.funcs.discard(a)
                self.labels.discard(a)
                print(f"warning: could not trace code at {a:#x}", file=sys.stderr)

    def _speculate(self, start, limit=3000):
        a = start
        lits = set()
        for _ in range(limit):
            if a in lits:
                return True
            if not self.mem.is_code_region(a) or a in self.data:
                return False
            if a != start and a in self.datarefs:
                return False
            if a in self.ins:
                return True
            if a in self.owner:
                return False
            ins = decode(self.mem, a)
            if ins is None:
                return False
            if ins.lit is not None:
                if not self.mem.inr(ins.lit) or ins.lit in self.owner:
                    return False
                lits.add(ins.lit)
            if ins.target is not None:
                t = ins.target
                if not self.mem.is_code_region(t) or (t in self.owner and t not in self.ins) or t in self.data:
                    return False
                if ins.kind == 'call' and decode(self.mem, t) is None:
                    return False
            if ins.term:
                return True
            a += ins.size
        return False

    def scan_data_pointers(self):
        for r in self.mem.regions:
            for w in range(r.addr, r.end - 3, 4):
                if w in self.owner or w in self.ptrwords or self.data.get(w) in ('blob', 'jt'):
                    continue
                v = self.mem.u32(w)
                if v is None or not self.mem.inr(v):
                    continue
                if r.code and w not in self.data:
                    continue        # unknown bytes in code regions: decided later
                if self.mem.is_code_region(v) and v % 4 == 0 and v not in self.data and self._plausible_func(v):
                    self.ptrwords[w] = v
                    self.add_entry(v, func=True)
                elif not (v in self.owner and self.owner[v] != v):
                    self.ptrwords[w] = v
                    self.datarefs.add(v)

    def scan_gaps(self):
        for r in self.mem.regions:
            if not r.code:
                continue
            a = r.addr
            while a < r.end:
                if a in self.owner or a in self.data:
                    a += 1
                    continue
                g = a
                while g < r.end and g not in self.owner and g not in self.data:
                    g += 1
                c = (a + 3) & ~3
                while c < g:
                    if c not in self.bad and c not in self.datarefs and self._speculate(c):
                        self.add_entry(c, func=True)
                        self.drain()
                        break
                    c += 4
                a = g

    def run(self, entries):
        for a, (typ, size) in self.forced.items():
            if typ == 'blob':
                self.blobs[a] = size
                for i in range(size):
                    self.data[a + i] = 'blob'
                self.datarefs.add(a)
            elif typ in ('code', 'func'):
                self.add_entry(a, func=(typ == 'func'))
            elif typ == 'data':
                self.mark_data(a, size or 1, 'data')
                self.datarefs.add(a)
        for e in entries:
            self.add_entry(e, func=True)
        self.drain()
        for _ in range(1000):
            n = len(self.ins)
            self.resolve_jx()
            self.drain()
            self.scan_data_pointers()
            self.drain()
            self.scan_gaps()
            self.drain()
            if len(self.ins) == n:
                break
        for a in sorted(self.pending_jx):
            print(f"warning: unresolved jx table at {a:#x}", file=sys.stderr)
        # literal words in code regions: pointer symbolisation
        for la in [a for a, k in self.data.items() if k == 'lit']:
            if la % 4 == 0 and la not in self.ptrwords:
                v = self.mem.u32(la)
                if v is not None and self.mem.inr(v) and not (v in self.owner and self.owner[v] != v):
                    self.ptrwords[la] = v
                    self.datarefs.add(v)


# ---------------------------------------------------------------------------
# instruction text via objdump

def write_elf(path, sections):
    """Minimal ELF32 LE (EM_XTENSA) with one PROGBITS/AX section per (addr, bytes)."""
    shstr = b"\0.shstrtab\0"
    names = []
    for i, _ in enumerate(sections):
        names.append(len(shstr))
        shstr += f".c{i}\0".encode()
    body = bytearray()
    offs = []
    for a, d in sections:
        offs.append(0x34 + len(body))
        body += d
    shstr_off = 0x34 + len(body)
    body += shstr
    while len(body) % 4:
        body += b"\0"
    shoff = 0x34 + len(body)
    nsec = len(sections) + 2
    eh = b"\x7fELF\x01\x01\x01" + b"\0" * 9
    eh += struct.pack("<HHIIIIIHHHHHH", 1, 94, 1, 0, 0, shoff, 0x300, 0x34, 0, 0, 40, nsec, nsec - 1)
    sh = bytearray(b"\0" * 40)
    for (a, d), o, n in zip(sections, offs, names):
        sh += struct.pack("<IIIIIIIIII", n, 1, 6, a, o, len(d), 0, 0, 1, 0)
    sh += struct.pack("<IIIIIIIIII", 1, 3, 0, 0, shstr_off, len(shstr), 0, 0, 1, 0)
    open(path, "wb").write(eh + body + sh)


LINE_RE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]+)\s+(\S+)\s*(.*)$")


def render(an, tmp):
    """objdump text for every known instruction."""
    mem = an.mem
    runs = []
    for a in sorted(an.ins):
        if runs and runs[-1][1] == a:
            runs[-1][1] = a + an.ins[a].size
        else:
            runs.append([a, a + an.ins[a].size])
    secs = []
    for s, e in runs:
        r = mem.region(s)
        secs.append((s, r.data[s - r.addr:e - r.addr]))
    elf = os.path.join(tmp, "code.elf")
    text = {}
    # objdump copes badly with thousands of sections in one file: chunk
    for i in range(0, len(secs), 2000):
        write_elf(elf, secs[i:i + 2000])
        out2 = subprocess.run([XT + "objdump", "-d", "-z", elf], capture_output=True, text=True).stdout
        for line in out2.splitlines():
            m = LINE_RE.match(line)
            if m:
                a = int(m.group(1), 16)
                text[a] = (m.group(3) + " " + m.group(4)).strip()
    missing = [a for a in an.ins if a not in text]
    if missing:
        raise RuntimeError(f"objdump gave no text for {len(missing)} insns, e.g. {missing[:5]}")
    return text


# ---------------------------------------------------------------------------
# emission

class Emitter:
    def __init__(self, an, text, regions, syms):
        self.an, self.text, self.regions, self.syms = an, text, regions, syms
        ls = set(an.funcs) | set(an.labels)
        for v in an.ptrwords.values():
            ls.add(v)
        for d in an.datarefs:
            if an.mem.inr(d):
                ls.add(d)
        ls |= {a for a in syms if an.mem.inr(a)}
        ls = {l for l in ls if not (l in an.owner and an.owner[l] != l)}
        # labels inside blobs other than at the start are not emittable
        ls = {l for l in ls if an.data.get(l) != 'blob' or l in an.blobs}
        self.labelset = ls
        self.sorted = sorted(ls)

    def lab(self, a):
        n = self.syms.get(a)
        if n:
            return n
        if a in self.an.funcs and a in self.an.ins:
            return f"fn_{a:08x}"
        if a in self.an.ins:
            return f"loc_{a:08x}"
        return f"dat_{a:08x}"

    def expr(self, t):
        if t in self.labelset:
            return self.lab(t)
        r = self.an.mem.region(t)
        i = bisect.bisect_right(self.sorted, t) - 1
        while i >= 0 and (self.sorted[i] < r.addr):
            i = -1
        if i < 0:
            return f"{t:#x}"
        b = self.sorted[i]
        return f"{self.lab(b)}+{t - b:#x}"

    def ins_text(self, ins):
        t = self.text[ins.addr]
        mnem, _, ops = t.partition(" ")
        if ins.target is not None or ins.lit is not None:
            tgt = ins.lit if ins.lit is not None else ins.target
            parts = [p.strip() for p in ops.split(",")]
            parts[-1] = self.expr(tgt)
            return f"{mnem} {', '.join(parts)}"
        return t

    def emit_region(self, r, variants, check=False):
        an = self.an
        out = [f"\t.section {r.section}, \"ax\"" if r.code else f"\t.section {r.section}, \"aw\""]
        linemap = {}
        a = r.addr
        while a < r.end:
            if a in self.labelset:
                name = self.lab(a)
                if a in an.ins and a in an.funcs:
                    out.append("")
                    if a % 4 == 0:
                        out.append("\t.align 4")
                    out.append(f"\t.global {name}")
                    out.append(f"\t.type {name}, @function")
                else:
                    if a % 4 == 0 and an.data.get(a) == 'lit':
                        out.append("\t.align 4")
                    out.append(f"\t.global {name}")
                out.append(f"{name}:")
            if a in an.ins:
                ins = an.ins[a]
                if check:
                    out.append(f".Lc_{a:x}:")
                linemap[len(out) + 1] = a
                raw = r.data[a - r.addr:a - r.addr + ins.size]
                if variants.get(a, 0) == 2:
                    out.append(f"\t.byte {', '.join(f'0x{b:02x}' for b in raw):<32}# {a:08x}: {self.text[a]}")
                else:
                    out.append(f"\t{self.ins_text(ins):<40}# {a:08x}")
                a += ins.size
                continue
            if a in an.blobs:
                n = an.blobs[a]
                fn = f"{self.lab(a)}.bin"
                self.blobfiles[fn] = r.data[a - r.addr:a - r.addr + n]
                out.append(f"\t.incbin \"{fn}\"{'':<16}# {a:08x}..{a + n:08x}")
                a += n
                continue
            if a in an.ptrwords and a % 4 == 0:
                out.append(f"\t.word {self.expr(an.ptrwords[a]):<34}# {a:08x}")
                a += 4
                continue
            stop = a + 1
            while stop < r.end and stop not in self.labelset and stop not in an.ins \
                    and stop not in an.ptrwords:
                stop += 1
            out.extend(emit_bytes(r.data[a - r.addr:stop - r.addr], a))
            a = stop
        if check:
            out.append(f".Lc_{a:x}:")
        out.append("")
        return out, linemap


def ascii_ok(b):
    return 0x20 <= b < 0x7f or b in (9, 10, 13)


def gas_escape(bs):
    m = {34: '\\"', 92: '\\\\', 10: '\\n', 13: '\\r', 9: '\\t'}
    return ''.join(m.get(b, chr(b)) for b in bs)


def emit_bytes(chunk, addr):
    lines = []
    i, n = 0, len(chunk)
    while i < n:
        j = i
        while j < n and ascii_ok(chunk[j]):
            j += 1
        if j - i >= 4:
            for k in range(i, j, 64):
                lines.append(f"\t.ascii \"{gas_escape(chunk[k:min(j, k + 64)])}\"")
            i = j
            continue
        if (addr + i) % 4 == 0 and n - i >= 4:
            k = i
            while k < n and ascii_ok(chunk[k]):
                k += 1
            if k - i < 4:
                w = struct.unpack_from('<I', chunk, i)[0]
                lines.append(f"\t.word 0x{w:08x}{'':<23}# {addr + i:08x}")
                i += 4
                continue
        lines.append(f"\t.byte 0x{chunk[i]:02x}")
        i += 1
    merged = []
    for l in lines:
        if l.startswith("\t.byte ") and merged and merged[-1].startswith("\t.byte ") and merged[-1].count(',') < 15:
            merged[-1] += ", " + l[7:]
        else:
            merged.append(l)
    return merged


# ---------------------------------------------------------------------------
# build check

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r


ASFLAGS = ["--no-transform"]


def linker_script(regions):
    l = ["SECTIONS", "{"]
    for r in regions:
        l.append(f"  {r.section} {r.addr:#x} : {{ KEEP(*({r.section})) }}")
    l.append("}")
    return "\n".join(l) + "\n"


def check(an, em, regions, tmp):
    variants = {a: 0 for a in an.ins}
    s, o, e = (os.path.join(tmp, x) for x in ("chk.S", "chk.o", "chk.elf"))
    ld = os.path.join(tmp, "chk.ld")
    open(ld, "w").write(linker_script(regions))
    for it in range(30):
        lines, linemap = [], {}
        for r in regions:
            ls, lm = em.emit_region(r, variants, check=True)
            base = len(lines)
            lines += ls
            linemap.update({k + base: v for k, v in lm.items()})
        open(s, "w").write("\n".join(lines) + "\n")
        res = subprocess.run([XT + "as"] + ASFLAGS + ["-L", "-I", tmp, "-o", o, s], capture_output=True, text=True)
        if res.returncode:
            bad = set()
            for line in res.stderr.splitlines():
                m = re.match(r".*chk\.S:(\d+): Error", line)
                if m and int(m.group(1)) in linemap:
                    bad.add(linemap[int(m.group(1))])
            if not bad:
                raise RuntimeError(res.stderr[:3000])
            for a in bad:
                variants[a] = 2
            continue
        run([XT + "ld", "-T", ld, "-o", e, o])
        syms = {}
        for line in run([XT + "nm", e]).stdout.splitlines():
            p = line.split()
            if len(p) == 3 and p[2].startswith(".Lc_"):
                syms[int(p[2][4:], 16)] = int(p[0], 16)
        built = {}
        for r in regions:
            b = os.path.join(tmp, "sec.bin")
            run([XT + "objcopy", "-O", "binary", "-j", r.section, e, b])
            built[r.section] = open(b, "rb").read()
        sizebad = [a for a, i in an.ins.items()
                   if a in syms and a + i.size in syms and syms[a + i.size] - syms[a] != i.size]
        if sizebad:
            for a in sizebad:
                variants[a] = 2
            continue
        bytebad = []
        for a, i in an.ins.items():
            r = an.mem.region(a)
            off = syms.get(a, a) - r.addr
            if built[r.section][off:off + i.size] != r.data[a - r.addr:a - r.addr + i.size]:
                bytebad.append(a)
        if bytebad:
            for a in bytebad:
                variants[a] = 2
            continue
        for r in regions:
            if built[r.section] != r.data:
                bb = built[r.section]
                n = min(len(bb), len(r.data))
                d = next((i for i in range(n) if bb[i] != r.data[i]), n)
                raise RuntimeError(f"{r.section}: data mismatch at {r.addr + d:#x} ({len(bb)} vs {len(r.data)})")
        break
    else:
        raise RuntimeError("check did not converge")
    nraw = sum(1 for v in variants.values() if v == 2)
    print(f"encodings: text={len(variants) - nraw} raw-bytes={nraw} (iterations {it + 1})", file=sys.stderr)
    return variants


# ---------------------------------------------------------------------------

def load_symbols(path):
    syms, forced = {}, {}
    if path and os.path.exists(path):
        for line in open(path):
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            p = line.split()
            a = int(p[0], 0)
            if len(p) > 1 and p[1] != '-':
                syms[a] = p[1]
            if len(p) > 2:
                forced[a] = (p[2], int(p[3], 0) if len(p) > 3 else None)
    return syms, forced


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--skip", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--symbols", action="append", default=[],
                    help="symbols file(s); earlier files take precedence")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--entry", action="append", type=lambda x: int(x, 0), default=[])
    args = ap.parse_args()

    raw = open(args.image, "rb").read()[args.skip:]
    hdr, segs, irom = parse_image(raw)
    regions = []
    for i, (a, d) in enumerate(segs):
        name, sec, code = seg_section(a, i)
        regions.append(Region(name, a, d, code, sec))
    regions.append(Region("irom0", IROM_BASE, irom, True, ".irom0.text"))
    mem = Memory(regions)
    syms, forced = {}, {}
    for path in args.symbols:
        s2, f2 = load_symbols(path)
        for k, v in s2.items():
            syms.setdefault(k, v)
        for k, v in f2.items():
            forced.setdefault(k, v)
    # a name may only be used once (hand-written names win)
    seen = {}
    for k in sorted(syms):
        if syms[k] in seen:
            syms[k] = f"{syms[k]}_{k:08x}"
        seen[syms[k]] = k
    tmp = tempfile.mkdtemp(prefix="espdis_")
    for rnd in range(20):
        an = Analyzer(mem, syms, forced)
        entries = [hdr["entry"]] + args.entry
        # exception vectors (VECBASE = 0x40100000)
        for off in (0x10, 0x20, 0x30, 0x50, 0x70):
            if decode(mem, 0x40100000 + off):
                entries.append(0x40100000 + off)
        an.run(entries)
        text = render(an, tmp)
        bad = {a for a, t in text.items() if t.startswith("excw") or t.startswith(".byte")}
        tot = sum(len(r.data) for r in regions if r.code)
        print(f"round {rnd}: code bytes {len(an.owner)} / {tot} in code regions, insns {len(an.ins)}, "
              f"funcs {len(an.funcs)}, objdump-invalid {len(bad)}", file=sys.stderr)
        if not bad:
            break
        INVALID.update(bad)
    em = Emitter(an, text, regions, syms)
    em.blobfiles = {}
    # write blobs first so the check build finds them
    for r in regions:
        em.emit_region(r, {})
    os.makedirs(args.outdir, exist_ok=True)
    for fn, d in em.blobfiles.items():
        open(os.path.join(tmp, fn), "wb").write(d)
        open(os.path.join(args.outdir, fn), "wb").write(d)
    variants = check(an, em, regions, tmp)

    for r in regions:
        lines, _ = em.emit_region(r, variants)
        hdr_lines = [f"# Generated by tools/espdis.py from {os.path.basename(args.image)}",
                     f"# {r.section}: {r.addr:#010x}..{r.end:#010x} ({len(r.data)} bytes)", ""]
        open(os.path.join(args.outdir, f"{r.name}.s"), "w").write("\n".join(hdr_lines + lines))
    # image layout description for the packer / linker script
    with open(os.path.join(args.outdir, "layout.txt"), "w") as f:
        f.write(f"entry {hdr['entry']:#010x}\nflash_mode {hdr['flash_mode']}\n"
                f"flash_size_freq {hdr['flash_size_freq']:#04x}\n")
        for r in regions:
            f.write(f"section {r.section} {r.addr:#010x} {len(r.data):#x} {r.name}.s\n")


if __name__ == "__main__":
    main()
