#!/usr/bin/env python3
"""
webfs.py - the M4 ESP8266 firmware's built-in web file system.

Layout (little endian), stored in irom0 flash:

  table: SLOTS entries of 128 bytes
    0x00  char name[0x60]   NUL padded
    0x60  u32  size
    0x64  u32  offset       from the start of the file system
    0x68  u32  crc32        zlib CRC32 of the content
    0x6c  ...  zero
  file contents, each starting on a 16 byte boundary (zero padded)

  webfs.py unpack webfs.bin DIR     -> DIR/<files> + DIR/files.txt (order)
  webfs.py pack   DIR webfs.bin
"""
import os
import struct
import sys
import zlib

ENTRY = 128
SLOTS = 20          # table area is 0xa00 bytes in the original image
ALIGN = 16


def unpack(blob, outdir):
    os.makedirs(outdir, exist_ok=True)
    names = []
    for i in range(SLOTS):
        e = blob[i * ENTRY:(i + 1) * ENTRY]
        name = e[:0x60].split(b"\0")[0]
        if not name:
            break
        size, off, crc = struct.unpack_from("<III", e, 0x60)
        data = blob[off:off + size]
        if zlib.crc32(data) != crc:
            raise SystemExit(f"{name.decode()}: CRC mismatch")
        open(os.path.join(outdir, name.decode()), "wb").write(data)
        names.append(name.decode())
    with open(os.path.join(outdir, "files.txt"), "w") as f:
        f.write("# order of files in the web file system (max %d)\n" % SLOTS)
        f.write("\n".join(names) + "\n")
    return names


def pack(indir):
    names = [l.strip() for l in open(os.path.join(indir, "files.txt"))
             if l.strip() and not l.startswith("#")]
    if len(names) > SLOTS:
        raise SystemExit(f"too many files ({len(names)} > {SLOTS})")
    table = bytearray(SLOTS * ENTRY)
    body = bytearray()
    pos = SLOTS * ENTRY
    for i, n in enumerate(names):
        data = open(os.path.join(indir, n), "rb").read()
        if len(n.encode()) >= 0x60:
            raise SystemExit(f"name too long: {n}")
        pad = -pos % ALIGN
        body += b"\0" * pad
        pos += pad
        e = n.encode().ljust(0x60, b"\0") + struct.pack("<III", len(data), pos, zlib.crc32(data))
        table[i * ENTRY:i * ENTRY + len(e)] = e
        body += data
        pos += len(data)
    return bytes(table + body)


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ("pack", "unpack"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "unpack":
        unpack(open(sys.argv[2], "rb").read(), sys.argv[3])
    else:
        open(sys.argv[3], "wb").write(pack(sys.argv[2]))


if __name__ == "__main__":
    main()
