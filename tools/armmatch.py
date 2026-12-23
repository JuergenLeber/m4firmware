#!/usr/bin/env python3
"""
armmatch.py - name functions/data in a Cortex-M flash image by matching
library object files (.a/.o) against it.

Every function (STT_FUNC with size) of every object is compared with the
image, relocated fields masked; a function found at exactly one address is
named. Relocations of matched functions then name callees (bl/b.w) and the
data/functions referenced from their literal pools; referenced sections
(.rodata..., .data...) are located and their symbols named too.

  armmatch.py --image fw.bin --base 0x08000000 [--skip N] --lib libc_nano.a --obj foo.o ... -o syms.txt

Output lines: "0xADDR name   # lib(object)" for tools/armdis.py.
"""
import argparse
import os
import struct
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from sdkmatch import ar_members, Obj  # noqa: E402  (generic ELF32 LE reader)

# relocation types (ARM ELF ABI) and the bytes they patch
R_ARM_ABS32, R_ARM_REL32, R_ARM_THM_CALL, R_ARM_TARGET1 = 2, 3, 10, 38
R_ARM_THM_JUMP24, R_ARM_THM_JUMP19 = 30, 51
R_ARM_THM_MOVW_ABS_NC, R_ARM_THM_MOVT_ABS = 47, 48
R_ARM_THM_JUMP11, R_ARM_THM_JUMP8 = 102, 103
R_ARM_THM_PC8, R_ARM_THM_PC12, R_ARM_THM_ALU_PREL_11_0 = 11, 54, 53
R_ARM_PREL31 = 42
RELOC_SIZE = {R_ARM_ABS32: 4, R_ARM_REL32: 4, R_ARM_TARGET1: 4, R_ARM_PREL31: 4,
              R_ARM_THM_CALL: 4, R_ARM_THM_JUMP24: 4, R_ARM_THM_JUMP19: 4,
              R_ARM_THM_MOVW_ABS_NC: 4, R_ARM_THM_MOVT_ABS: 4, R_ARM_THM_PC12: 4,
              R_ARM_THM_ALU_PREL_11_0: 4, R_ARM_THM_JUMP11: 2, R_ARM_THM_JUMP8: 2, R_ARM_THM_PC8: 2}


def thumb_branch_target(img, base, a):
    """target of bl / b.w at image address a, else None"""
    o = a - base
    if o < 0 or o + 4 > len(img):
        return None
    h1, h2 = struct.unpack_from("<HH", img, o)
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) not in (0xD000, 0x9000):
        return None
    s = (h1 >> 10) & 1
    imm10 = h1 & 0x3FF
    j1, j2 = (h2 >> 13) & 1, (h2 >> 11) & 1
    imm11 = h2 & 0x7FF
    i1, i2 = 1 - (j1 ^ s), 1 - (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | (imm10 << 12) | (imm11 << 1)
    if s:
        off -= 1 << 25
    return a + 4 + off


class Func:
    def __init__(self, obj, si, name, val, size, bind):
        self.obj, self.si, self.name, self.val, self.size, self.bind = obj, si, name, val, size, bind
        sec = obj.content(si)
        self.data = bytearray(sec[val:val + size])
        self.mask = bytearray(b"\xff" * size)
        self.rel = []
        for off, typ, symi, add in obj.relocs.get(si, []):
            if val <= off < val + size:
                n = RELOC_SIZE.get(typ, 0)
                for i in range(n):
                    if off - val + i < size:
                        self.mask[off - val + i] = 0
                self.rel.append((off - val, typ, symi, add))
        for i in range(size):
            self.data[i] &= self.mask[i]
        self.data, self.mask = bytes(self.data), bytes(self.mask)
        # anchor: longest unmasked run
        best = bs = run = rs = 0
        for i, m in enumerate(self.mask):
            if m == 0xff:
                if run == 0:
                    rs = i
                run += 1
                if run > best:
                    best, bs = run, rs
            else:
                run = 0
        self.anchor_off, self.anchor = bs, self.data[bs:bs + best]


def find(img, base, f, limit=3):
    out = []
    if len(f.anchor) < 6:
        return None
    p = img.find(f.anchor)
    n = f.size
    while p >= 0 and len(out) < limit:
        st = p - f.anchor_off
        if st >= 0 and st + n <= len(img) and st % 2 == 0:
            seg = img[st:st + n]
            if all((seg[i] & f.mask[i]) == f.data[i] for i in range(n)):
                out.append(base + st)
        p = img.find(f.anchor, p + 1)
    return out


def load_objs(libs, objs):
    out = []
    for lib in libs:
        for name, body in ar_members(lib):
            if body[:4] == b"\x7fELF":
                out.append(Obj(os.path.basename(lib), name, body))
    for o in objs:
        out.append(Obj("", os.path.basename(o), open(o, "rb").read()))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--base", type=lambda x: int(x, 0), required=True)
    ap.add_argument("--skip", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--lib", action="append", default=[])
    ap.add_argument("--obj", action="append", default=[])
    ap.add_argument("--min-size", type=int, default=10)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--stats", action="store_true", help="per-library match statistics")
    a = ap.parse_args()

    img = open(a.image, "rb").read()[a.skip:]
    base = a.base
    end = base + len(img)
    objs = load_objs(a.lib, a.obj)

    funcs = []
    for o in objs:
        for nm, val, size, bind, typ, shndx in o.syms:
            if typ == 2 and size >= a.min_size and 0 < shndx < len(o.sh) and o.is_code(shndx) and nm:
                funcs.append(Func(o, shndx, nm, val & ~1, size, bind))

    names = defaultdict(set)      # addr -> {(name, bind, origin)}

    def add(addr, name, bind, origin):
        if name and not name.startswith(("$", ".L")) and base <= addr < end:
            names[addr].add((name, bind, origin))

    stats = defaultdict(lambda: [0, 0])
    matched = []
    for f in funcs:
        h = find(img, base, f)
        stats[f.obj.lib or f.obj.name][1] += 1
        if h and len(set(h)) == 1:
            matched.append((f, h[0]))
            stats[f.obj.lib or f.obj.name][0] += 1
    if a.stats:
        for k, (m, t) in sorted(stats.items()):
            print(f"  {k:28} {m:5}/{t:5}", file=sys.stderr)

    located = {}
    todo = []

    def u32(addr):
        o = addr - base
        return struct.unpack_from("<I", img, o)[0] if 0 <= o and o + 4 <= len(img) else None

    def sym_at(o, shndx, off):
        for nm, val, size, bind, typ, sh in o.syms:
            if sh == shndx and typ in (1, 2) and (val & ~1) == off and nm:
                return nm, bind
        return None, None

    def resolve(o, symi, add_, tgt):
        """relocation against symbol symi (+add_) resolves to image address tgt"""
        snm, sval, ssz, sbind, styp, sshndx = o.syms[symi]
        if styp == 3:                                       # section symbol
            nm, b = sym_at(o, sshndx, add_)
            if nm:
                add(tgt, nm, b, o.name)
            if 0 < sshndx < len(o.sh):
                k = (id(o), sshndx)
                if k not in located:
                    located[k] = (o, sshndx, tgt - add_)
                    todo.append(k)
        elif snm:
            add(tgt - add_ if styp != 2 else tgt, snm, sbind if sshndx else 1, o.name)
            if 0 < sshndx < len(o.sh) and sshndx < 0xff00:
                k = (id(o), sshndx)
                if k not in located:
                    located[k] = (o, sshndx, (tgt - add_ if styp != 2 else tgt) - (sval & ~1))
                    todo.append(k)

    def follow(o, rels, at):
        for off, typ, symi, add_ in rels:
            where = at + off
            if typ in (R_ARM_THM_CALL, R_ARM_THM_JUMP24):
                t = thumb_branch_target(img, base, where)
                if t is not None:
                    resolve(o, symi, 0, t)                  # addend is the -4 PC bias
            elif typ in (R_ARM_ABS32, R_ARM_TARGET1):
                v = u32(where)
                if v is not None:
                    styp = o.syms[symi][4]
                    if styp == 2 or (styp == 0 and v & 1):
                        v &= ~1
                    resolve(o, symi, add_, v)

    for f, ad in matched:
        add(ad, f.name, f.bind, f.obj.name)
        located.setdefault((id(f.obj), f.si), (f.obj, f.si, ad - f.val))
        follow(f.obj, f.rel, ad)

    seen = set()
    while todo:
        k = todo.pop()
        if k in seen:
            continue
        seen.add(k)
        o, si, sbase = located[k]
        if o.sh[si][1] != 1:
            continue
        for nm, val, size, bind, typ, sh in o.syms:
            if sh == si and typ in (1, 2) and nm:
                add(sbase + (val & ~1), nm, bind, o.name)
        sec_rel = [(off, t, s, ad_) for off, t, s, ad_ in o.relocs.get(si, [])]
        follow(o, sec_rel, sbase)

    used = defaultdict(list)
    chosen = {}
    for addr, c in sorted(names.items()):
        g = sorted({(n, org) for n, b, org in c if b == 1}) or sorted({(n, org) for n, b, org in c})
        chosen[addr] = g[0]
        used[g[0][0]].append(addr)
    with open(a.out, "w") as fh:
        fh.write("# generated by tools/armmatch.py\n")
        for addr in sorted(chosen):
            n, org = chosen[addr]
            if len(used[n]) > 1:
                n = f"{n}_{addr:08x}"
            fh.write(f"{addr:#010x}  {n:<40} # {org}\n")
    print(f"functions matched: {len(matched)}, names: {len(chosen)}", file=sys.stderr)


if __name__ == "__main__":
    main()
