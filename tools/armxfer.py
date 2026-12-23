#!/usr/bin/env python3
"""
armxfer.py - carry function names from one Cortex-M image to another built
with the same compiler and libraries (here: bootloader -> application).

For every named function of the source image its code bytes are taken up to
the next function, with everything that depends on the link layout masked:
bl / b.w / b<c>.w operands and literal-pool words that point into flash or
RAM (peripheral addresses and other constants stay). A function whose masked
pattern is found exactly once in the target, at a function start, is named.

  armxfer.py --src bl.bin --src-base 0x08000000 --src-symbols names.txt \\
             --dst fw.bin --dst-base 0x08008200 --dst-skip 0x200 -o out.txt
"""
import argparse
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
import armdis  # noqa: E402


def is_ptr(v):
    return 0x20000000 <= v < 0x20030000 or 0x10000000 <= v < 0x10010000 or 0x08000000 <= v < 0x08100000


def analyze(img, base):
    an = armdis.Analyzer(armdis.Image(img, base), [], {}, {})
    an.run([], 98)
    return an


def load(path):
    out = {}
    for line in open(path):
        line = line.split("#", 1)[0].split()
        if len(line) >= 2:
            out[int(line[0], 0)] = line[1]
    return out


def pattern(img, base, an, start, end):
    """(bytes, mask) for the function at start..end, None if not code"""
    pat, mask = bytearray(), bytearray()
    a = start
    while a < end:
        o = a - base
        if a in an.ins:
            ins = an.ins[a]
            b = img[o:o + ins.size]
            m = b"\xff" * ins.size
            if ins.size == 4:
                h1, h2 = struct.unpack_from("<HH", img, o)
                if (h1 & 0xF800) == 0xF000 and (h2 & 0x8000):
                    if h2 & 0x1000:                                  # bl / b.w: keep opcode only
                        m = struct.pack("<HH", 0xF800, 0xD000)
                    else:                                            # b<c>.w: keep opcode + cond
                        m = struct.pack("<HH", 0xFBC0, 0xD000)
                    b = bytes(x & y for x, y in zip(b, m))
            pat += b
            mask += m
            a += ins.size
        elif an.data.get(a) == 'lit' and a % 4 == 0:
            v = struct.unpack_from("<I", img, o)[0]
            if is_ptr(v):
                pat += b"\0\0\0\0"
                mask += b"\0\0\0\0"
            else:
                pat += img[o:o + 4]
                mask += b"\xff\xff\xff\xff"
            a += 4
        elif an.data.get(a) in ('tbb', 'tbh'):
            pat.append(img[o])
            mask.append(0xff)
            a += 1
        else:
            break
    # trailing padding is not part of the function
    while len(pat) >= 2 and pat[-2:] == b"\0\0" and a > start + 2 and (a - 2) not in an.ins:
        pat, mask = pat[:-2], mask[:-2]
        a -= 2
    if not pat:
        return None
    return bytes(pat), bytes(mask)


def find(img, pat, mask, anchor_off, anchor):
    hits = []
    i = img.find(anchor)
    while i >= 0:
        s = i - anchor_off
        if s >= 0 and s % 2 == 0 and s + len(pat) <= len(img):
            if all((img[s + k] & mask[k]) == pat[k] for k in range(len(pat)) if mask[k]):
                hits.append(s)
                if len(hits) > 1:
                    return hits
        i = img.find(anchor, i + 1)
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--src-base", type=lambda x: int(x, 0), required=True)
    ap.add_argument("--src-skip", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--src-symbols", action="append", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--dst-base", type=lambda x: int(x, 0), required=True)
    ap.add_argument("--dst-skip", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--min-bytes", type=int, default=8, help="minimum unmasked bytes")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    src = open(a.src, "rb").read()[a.src_skip:]
    dst = open(a.dst, "rb").read()[a.dst_skip:]
    names = {}
    for p in a.src_symbols:
        for k, v in load(p).items():
            names.setdefault(k, v)
    san, dan = analyze(src, a.src_base), analyze(dst, a.dst_base)
    sstarts = sorted(x for x in san.funcs if x in san.ins)
    dstarts = set(x for x in dan.funcs if x in dan.ins)

    res = {}
    for i, s in enumerate(sstarts):
        n = names.get(s)
        if not n or re.match(r"(FUN|sub)_", n):
            continue
        e = sstarts[i + 1] if i + 1 < len(sstarts) else a.src_base + len(src)
        pm = pattern(src, a.src_base, san, s, e)
        if not pm:
            continue
        pat, mask = pm
        if sum(1 for m in mask if m) < a.min_bytes:
            continue
        # anchor: longest fully unmasked run
        best, cur = (0, 0), 0
        for k, m in enumerate(mask + b"\0"):
            if m == 0xff:
                cur += 1
            else:
                if cur > best[0]:
                    best = (cur, k - cur)
                cur = 0
        ln, off = best
        ln = min(ln, 16)
        if ln < 4:
            continue
        hits = find(dst, pat, mask, off, pat[off:off + ln])
        if len(hits) == 1:
            t = a.dst_base + hits[0]
            if t in dstarts:
                res[t] = (n, len(pat))
    with open(a.out, "w") as fh:
        fh.write(f"# generated by tools/armxfer.py from {os.path.basename(a.src)}\n")
        for t in sorted(res):
            fh.write(f"{t:#010x}  {res[t][0]:<40} # {res[t][1]} bytes\n")
    print(f"transferred {len(res)} of {sum(1 for s in sstarts if names.get(s))}", file=sys.stderr)


if __name__ == "__main__":
    main()
