#!/usr/bin/env python3
"""
sdkmatch.py - name ESP8266 SDK functions/data in a firmware image by matching
the object files of the SDK libraries against it.

The SDK libraries contain relocatable objects. Every code section of every
object is compared with the image (relocated fields masked); a section that
matches at exactly one place is "located". Its symbols give names, and its
relocations locate further things:
  * call0/l32r/j relocations: the instruction in the image gives the target
    address -> named symbol or the address of another section (e.g. the
    object's .literal or .rodata)
  * 32-bit data relocations: the word in the image gives the address
    -> named symbol or another section's address
Located non-code sections (literals, .rodata, .data) are propagated the same
way until nothing new is found.

Output: a symbols file for tools/espdis.py ("0xADDR name").

  sdkmatch.py --image ESPFIRM.BIN --skip 0x200 --lib DIR/libmain.a ... -o symbols-sdk.txt

The libraries used for M4 v2.0.8: ESP8266_NONOS_SDK commit 86acbd8
(release/v2.2.x, "2.2.1(cfd48f3)"), see `make sdk-symbols`.
"""
import argparse
import os
import re
import struct
import subprocess
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
import espdis  # noqa: E402  (image parsing, LX106 decoder)

R_XTENSA_32 = 1
R_XTENSA_ASM_EXPAND = 11
R_XTENSA_SLOT0_OP = 20
CODE_SEC = re.compile(r"^\.(text|irom0\.text|irom\.text|iram\.text|text\..*|irom0\.text\..*|entry\.text|literal.*|irom0\.literal.*)$")


# ---------------------------------------------------------------------------
# archive / ELF reading

def ar_members(path):
    d = open(path, "rb").read()
    assert d[:8] == b"!<arch>\n", path
    p = 8
    longnames = b""
    while p + 60 <= len(d):
        h = d[p:p + 60]
        name = h[:16].decode().strip()
        size = int(h[48:58].decode().strip())
        body = d[p + 60:p + 60 + size]
        p += 60 + size + (size & 1)
        if name == "//":
            longnames = body
            continue
        if name in ("/", "/SYM64/"):
            continue
        if name.startswith("/") and name[1:].isdigit():
            o = int(name[1:])
            name = longnames[o:longnames.index(b"\n", o)].decode().rstrip("/")
        else:
            name = name.rstrip("/")
        yield name, body


class Obj:
    def __init__(self, lib, name, data):
        self.lib, self.name, self.d = lib, name, data
        d = data
        shoff = struct.unpack_from("<I", d, 0x20)[0]
        shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 0x2E)
        self.sh = [struct.unpack_from("<IIIIIIIIII", d, shoff + i * shentsize) for i in range(shnum)]
        so = self.sh[shstrndx][4]
        self.secname = [self._str(so, s[0]) for s in self.sh]
        self.syms = []
        self.relocs = defaultdict(list)   # target section idx -> [(off, type, symidx, addend)]
        for i, s in enumerate(self.sh):
            if s[1] == 2:      # SYMTAB
                stro = self.sh[s[6]][4]
                for k in range(s[5] // 16):
                    nm, val, size, info, other, shndx = struct.unpack_from("<IIIBBH", d, s[4] + 16 * k)
                    self.syms.append((self._str(stro, nm), val, size, info >> 4, info & 15, shndx))
        for i, s in enumerate(self.sh):
            if s[1] == 4:      # RELA (Xtensa)
                tgt = s[7]
                for k in range(s[5] // 12):
                    off, info, add = struct.unpack_from("<IIi", d, s[4] + 12 * k)
                    self.relocs[tgt].append((off, info & 0xff, info >> 8, add))
            elif s[1] == 9:    # REL (ARM): addend is stored in the section contents
                tgt = s[7]
                ts = self.sh[tgt]
                for k in range(s[5] // 8):
                    off, info = struct.unpack_from("<II", d, s[4] + 8 * k)
                    typ = info & 0xff
                    add = 0
                    if typ in (2, 3, 38) and off + 4 <= ts[5] and ts[1] == 1:   # ABS32/REL32/TARGET1
                        add = struct.unpack_from("<i", d, ts[4] + off)[0]
                    self.relocs[tgt].append((off, typ, info >> 8, add))

    def _str(self, base, off):
        e = self.d.index(b"\0", base + off)
        return self.d[base + off:e].decode(errors="replace")

    def content(self, idx):
        s = self.sh[idx]
        return self.d[s[4]:s[4] + s[5]] if s[1] != 8 else None   # NOBITS

    def is_code(self, idx):
        s = self.sh[idx]
        return s[1] == 1 and (s[2] & 4) and s[5] > 0


# ---------------------------------------------------------------------------
# relaxation-tolerant function matching
#
# GNU ld relaxes "l32r aX, lit ; callx0 aX" (marked R_XTENSA_ASM_EXPAND) into
# "call0 target" when in range, removes literals that became unused and
# adjusts branches. So functions are compared instruction by instruction with
# all PC-relative fields masked, and every ASM_EXPAND call site may appear
# either as l32r+callx0 or as call0.

class BytesMem:
    def __init__(self, data):
        self.data = data

    def u8(self, a):
        return self.data[a] if 0 <= a < len(self.data) else None


def widen(b):
    """wide (24-bit) equivalent of a density instruction - ld may widen narrow
    instructions during relaxation to keep alignment"""
    op0, t, s, r = b[0] & 15, b[0] >> 4, b[1] & 15, b[1] >> 4
    if op0 == 0x8:                                   # L32I.N at, as, r*4
        return bytes([(t << 4) | 2, (2 << 4) | s, r])
    if op0 == 0x9:                                   # S32I.N
        return bytes([(t << 4) | 2, (6 << 4) | s, r])
    if op0 == 0xA:                                   # ADD.N ar, as, at
        return bytes([t << 4, (r << 4) | s, 0x80])
    if op0 == 0xB:                                   # ADDI.N ar, as, imm (0 -> -1)
        imm = -1 if t == 0 else t
        return bytes([(r << 4) | 2, (0xC << 4) | s, imm & 0xff])
    if op0 == 0xC:
        if t < 8:                                    # MOVI.N as, imm7
            imm = ((t & 7) << 4) | r
            imm = imm if imm < 96 else imm - 128
            imm &= 0xfff
            return bytes([(s << 4) | 2, (0xA << 4) | (imm >> 8), imm & 0xff])
        m = 0 if t < 12 else 1                       # BEQZ.N / BNEZ.N -> BEQZ / BNEZ
        return bytes([(m << 6) | 0x16, s, 0])
    if op0 == 0xD and r == 0:                        # MOV.N at, as -> OR at, as, as
        return bytes([s << 4, (t << 4) | s, 0x20])
    if op0 == 0xD and r == 15 and s == 0:
        if t == 0:
            return bytes([0x80, 0x00, 0x00])         # RET
        if t == 3:
            return bytes([0xf0, 0x20, 0x00])         # NOP
    return None


def insn_mask(b, ins):
    """canonical masked bytes of one instruction (wide form, PC-relative fields cleared)"""
    if ins.size == 2:
        w = widen(b)
        if w is not None:
            b = w
            ins = espdis.decode(BytesMem(w), 0)
    m = bytearray(b)
    if ins.lit is not None:
        m[1] = m[2] = 0
    elif ins.kind in ("call", "j"):
        m[0] &= 0x3f
        m[1] = m[2] = 0
    elif ins.kind in ("br", "loop"):
        if len(m) == 2:
            m[0] &= 0xcf
            m[1] &= 0x0f
        elif (b[0] & 15) == 6 and ((b[0] >> 4) & 3) == 1:      # BZ: imm12
            m[1] &= 0x0f
            m[2] = 0
        else:
            m[2] = 0
    return bytes(m)


class Func:
    """tokens of an SDK function: ('i', masked, size, objoff) or ('call', reg, objoff)"""
    def __init__(self, obj, oi, si, sym, val, size):
        self.obj, self.oi, self.si, self.sym, self.val, self.size = obj, oi, si, sym, val, size
        sec = obj.content(si)
        expand = {off for off, t, _, _ in obj.relocs.get(si, []) if t == R_XTENSA_ASM_EXPAND}
        mem = BytesMem(sec)
        self.tokens = []
        a = val
        self.ok = True
        while a < val + size:
            ins = espdis.decode(mem, a)
            if ins is None:
                self.ok = False
                return
            if a in expand and ins.lit is not None:
                nxt = espdis.decode(mem, a + 3)
                if nxt is None or not nxt.call:
                    self.ok = False
                    return
                self.tokens.append(("call", sec[a], a))
                a += 6
                continue
            self.tokens.append(("i", insn_mask(sec[a:a + ins.size], ins), ins.size, a))
            a += ins.size
        self.sig = self.tokens[0][1] if self.tokens and self.tokens[0][0] == "i" else None


def match_at(mem, f, addr):
    """returns {objoff: image address} if f matches at addr, else None"""
    pos = addr
    amap = {}
    for t in f.tokens:
        if t[0] == "call":
            ins = espdis.decode(mem, pos)
            if ins is None:
                return None
            amap[t[2]] = pos
            if ins.kind == "call":
                pos += 3
                continue
            if ins.lit is None or mem.u8(pos) != t[1]:
                return None
            nxt = espdis.decode(mem, pos + 3)
            if nxt is None or not nxt.call:
                return None
            pos += 6
            continue
        _, mb, size, off = t
        ins = espdis.decode(mem, pos)
        if ins is None:
            return None
        b = bytes(mem.u8(pos + i) for i in range(ins.size))
        if insn_mask(b, ins) != mb:
            return None
        amap[off] = pos
        pos += ins.size
    return amap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--skip", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--lib", action="append", required=True)
    ap.add_argument("--min-size", type=int, default=12)
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    raw = open(a.image, "rb").read()[a.skip:]
    hdr, segs, irom = espdis.parse_image(raw)
    regions = []
    for i, (ad, d) in enumerate(segs):
        n, sec, code = espdis.seg_section(ad, i)
        regions.append(espdis.Region(n, ad, d, code, sec))
    regions.append(espdis.Region("irom0", espdis.IROM_BASE, irom, True, ".irom0.text"))
    mem = espdis.Memory(regions)

    objs = []
    for lib in a.lib:
        for name, body in ar_members(lib):
            if body[:4] == b"\x7fELF":
                objs.append(Obj(os.path.basename(lib), name, body))

    # SDK functions
    funcs = []
    for oi, o in enumerate(objs):
        for nm, val, size, bind, typ, shndx in o.syms:
            if typ == 2 and size >= a.min_size and 0 < shndx < len(o.sh) and o.is_code(shndx):
                f = Func(o, oi, shndx, nm, val, size)
                if f.ok and f.sig is not None:
                    funcs.append(f)
    bysig = defaultdict(list)
    for f in funcs:
        bysig[f.sig].append(f)
    print(f"{len(objs)} objects, {len(funcs)} SDK functions", file=sys.stderr)

    # index of image candidates (4-aligned addresses in code regions)
    hits = defaultdict(list)          # func -> [addr]
    for r in regions:
        if not r.code:
            continue
        for ad in range(r.addr, r.end - 3, 4):
            ins = espdis.decode(mem, ad)
            if ins is None:
                continue
            b = bytes(mem.u8(ad + i) for i in range(ins.size))
            for f in bysig.get(insn_mask(b, ins), ()):
                am = match_at(mem, f, ad)
                if am is not None:
                    hits[id(f)].append((ad, am))

    names = {}
    def add_name(addr, name, bind, origin):
        if name and not name.startswith(".L") and mem.inr(addr):
            names.setdefault(addr, set()).add((name, bind, origin))

    located = {}
    nuniq = 0
    matched = []
    for f in funcs:
        h = hits.get(id(f), [])
        if len(h) == 1:
            nuniq += 1
            matched.append((f, h[0][0], h[0][1]))
    print(f"functions matched uniquely: {nuniq} "
          f"(ambiguous {sum(1 for f in funcs if len(hits.get(id(f), [])) > 1)})", file=sys.stderr)

    def sym_at(o, shndx, off):
        for nm, val, size, bind, typ, sh in o.syms:
            if sh == shndx and typ in (1, 2) and val == off and nm:
                return nm, bind
        return None, None

    def resolve(o, oi, symi, add, tgt_img):
        """a relocation against symbol symi (+add) resolved to image address tgt_img"""
        snm, sval, ssz, sbind, styp, sshndx = o.syms[symi]
        if styp == 3:                                   # section symbol
            nm, b = sym_at(o, sshndx, add)
            if nm:
                add_name(tgt_img, nm, b, o.name)
            if 0 < sshndx < len(o.sh) and (oi, sshndx) not in located:
                located[(oi, sshndx)] = tgt_img - add
                todo.append((oi, sshndx))
        elif snm:
            add_name(tgt_img - add, snm, sbind if sshndx else 1, o.name)

    todo = []
    for f, ad, am in matched:
        o, oi, si = f.obj, f.oi, f.si
        add_name(ad, f.sym, 1, o.name)
        rel = {}
        for off, t, symi, add in o.relocs.get(si, []):
            rel.setdefault(off, []).append((t, symi, add))
        for t in f.tokens:
            off = t[3] if t[0] == "i" else t[2]
            ia = am.get(off)
            if ia is None:
                continue
            for rt, symi, add in rel.get(off, []):
                if rt == R_XTENSA_ASM_EXPAND or rt == R_XTENSA_SLOT0_OP:
                    ins = espdis.decode(mem, ia)
                    if ins is None:
                        continue
                    if rt == R_XTENSA_ASM_EXPAND:
                        if ins.kind == "call":
                            tgt = ins.target
                        elif ins.lit is not None:
                            tgt = mem.u32(ins.lit)
                        else:
                            continue
                        if tgt is not None:
                            resolve(o, oi, symi, add, tgt)
                    elif ins.lit is not None and t[0] == "i":
                        # literal word: follow the literal's own relocation
                        snm, sval, ssz, sbind, styp, sshndx = o.syms[symi]
                        lit_obj_sec = sshndx
                        lit_obj_off = (sval if styp != 3 else 0) + add
                        v = mem.u32(ins.lit)
                        for off2, t2, symi2, add2 in o.relocs.get(lit_obj_sec, []):
                            if off2 == lit_obj_off and t2 == R_XTENSA_32 and v is not None:
                                resolve(o, oi, symi2, add2, v)
                    elif ins.kind in ("call", "j") and t[0] == "i":
                        resolve(o, oi, symi, add, ins.target)

    # located non-code sections (.rodata/.data/...): names and pointer relocations
    seen = set()
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        oi, si = key
        o = objs[oi]
        base = located[key]
        if o.sh[si][1] != 1 or o.is_code(si):
            continue
        for nm, val, size, bind, typ, shndx in o.syms:
            if shndx == si and typ in (1, 2) and nm:
                add_name(base + val, nm, bind, o.name)
        for off, rt, symi, add in o.relocs.get(si, []):
            if rt == R_XTENSA_32:
                v = mem.u32(base + off)
                if v is not None:
                    resolve(o, oi, symi, add, v)

    # one name per address, unique names
    used = defaultdict(list)
    chosen = {}
    for addr, cands in sorted(names.items()):
        g = sorted({n for n, b, _ in cands if b == 1}) or sorted({n for n, b, _ in cands})
        chosen[addr] = g[0]
        used[g[0]].append(addr)
    lines = []
    for addr in sorted(chosen):
        n = chosen[addr]
        if len(used[n]) > 1:
            n = f"{n}_{addr:08x}"
        lines.append(f"{addr:#010x}  {n}")
    with open(a.out, "w") as fh:
        fh.write("# generated by tools/sdkmatch.py - names from the ESP8266 non-OS SDK libraries\n")
        fh.write("\n".join(lines) + "\n")
    nfunc = sum(1 for ad in chosen if mem.is_code_region(ad))
    print(f"names: {len(chosen)} ({nfunc} in code regions, {len(chosen) - nfunc} data)", file=sys.stderr)


if __name__ == "__main__":
    main()
