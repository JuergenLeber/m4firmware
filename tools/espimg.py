#!/usr/bin/env python3
"""
espimg.py - build the ESP8266 flash image (non-OS SDK layout) from an ELF.

  flash 0x00000: ESP image v1 (magic 0xE9) with the RAM segments
                 (header, segments, zero padding, checksum = 0xEF ^ all data bytes)
                 0xFF fill up to 0x10000
  flash 0x10000: .irom0.text (mapped at 0x40210000)

  espimg.py --elf fw.elf --segments .dram0.seg0,.dram0.seg1,.iram0.seg2,.iram0.seg3 \
            --irom .irom0.text --flash-mode 0 --flash-size-freq 0x40 -o out.bin
"""
import argparse
import os
import struct
import subprocess
import tempfile

IROM_OFS = 0x10000


def sections(elf):
    """name -> (addr, bytes) for every section with contents (ELF32 LE)."""
    d = open(elf, "rb").read()
    entry = struct.unpack_from("<I", d, 0x18)[0]
    shoff = struct.unpack_from("<I", d, 0x20)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 0x2E)
    shs = [struct.unpack_from("<IIIIIIIIII", d, shoff + i * shentsize) for i in range(shnum)]
    stroff = shs[shstrndx][4]
    out = {}
    for name, typ, flags, addr, off, size, *_ in shs:
        n = d[stroff + name:d.index(b"\0", stroff + name)].decode()
        if typ == 1:  # PROGBITS
            out[n] = (addr, d[off:off + size])
    return entry, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--irom", default=".irom0.text")
    ap.add_argument("--flash-mode", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--flash-size-freq", type=lambda x: int(x, 0), default=0x40)
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    entry, secs = sections(a.elf)
    segs = [secs[n] for n in a.segments.split(",")]
    img = bytearray(struct.pack("<BBBBI", 0xE9, len(segs), a.flash_mode, a.flash_size_freq, entry))
    cs = 0xEF
    for addr, data in segs:
        if len(data) % 4:
            raise SystemExit(f"segment at {addr:#x}: length {len(data)} not a multiple of 4")
        img += struct.pack("<II", addr, len(data)) + data
        for b in data:
            cs ^= b
    img += b"\0" * (15 - len(img) % 16)
    img.append(cs)
    if len(img) > IROM_OFS:
        raise SystemExit(f"RAM image too large: {len(img):#x} > {IROM_OFS:#x}")
    img += b"\xff" * (IROM_OFS - len(img))
    iaddr, idata = secs[a.irom]
    if iaddr != 0x40200000 + IROM_OFS:
        raise SystemExit(f"{a.irom} must be linked at {0x40200000 + IROM_OFS:#x}")
    img += idata
    open(a.out, "wb").write(img)
    print(f"{a.out}: {len(img)} bytes, entry {entry:#x}, " +
          ", ".join(f"{ad:#x}+{len(dt):#x}" for ad, dt in segs) + f", irom {len(idata):#x}")


if __name__ == "__main__":
    main()
