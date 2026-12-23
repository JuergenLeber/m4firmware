#!/usr/bin/env python3
"""
m4img.py - M4 board firmware container (M4FIRM.BIN / ESPFIRM.BIN).

Layout (little endian), 0x200 byte header followed by the payload:

  0x00  u32  crc        STM32 hardware CRC32 (poly 0x04C11DB7, init 0xFFFFFFFF,
                        32-bit words, no reflection, no final xor) over the whole
                        file with this field set to 0
  0x04  u32  version    e.g. 0x00020008 = v2.0.8 (major<<16 | minor<<8 | patch)
  0x08  u32  size       total file size including header
  0x0C  u32  hdrsize    0x200
  0x10  ...  zero padding up to 0x200

The bootloader writes the whole file (header included) to 0x08008000 and
starts the application at 0x08008200. The STM32 firmware uses the same
container for the ESP8266 image.

  m4img.py pack   --version 2.0.8 payload.bin OUT.BIN
  m4img.py unpack IN.BIN payload.bin
  m4img.py info   IN.BIN
"""
import argparse
import struct
import sys

HDR = 0x200


def stm32_crc(data: bytes) -> int:
    if len(data) % 4:
        raise ValueError("length must be a multiple of 4")
    crc = 0xFFFFFFFF
    for (w,) in struct.iter_unpack("<I", data):
        crc ^= w
        for _ in range(32):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
    return crc


def parse_version(s: str) -> int:
    if s.lower().startswith("0x"):
        return int(s, 16)
    a, b, c = (int(x) for x in s.split("."))
    return (a << 16) | (b << 8) | c


def fmt_version(v: int) -> str:
    return f"{v >> 16}.{(v >> 8) & 0xff}.{v & 0xff}"


def pack(payload: bytes, version: int) -> bytes:
    payload += b"\0" * (-len(payload) % 4)
    total = HDR + len(payload)
    img = bytearray(struct.pack("<IIII", 0, version, total, HDR) + b"\0" * (HDR - 16) + payload)
    struct.pack_into("<I", img, 0, stm32_crc(bytes(img)))
    return bytes(img)


def check(img: bytes):
    crc, version, total, hdr = struct.unpack_from("<IIII", img)
    z = bytearray(img)
    z[0:4] = b"\0\0\0\0"
    calc = stm32_crc(bytes(z))
    return crc, calc, version, total, hdr


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--version", required=True)
    p.add_argument("payload")
    p.add_argument("out")
    u = sub.add_parser("unpack")
    u.add_argument("image")
    u.add_argument("payload")
    i = sub.add_parser("info")
    i.add_argument("image")
    a = ap.parse_args()

    if a.cmd == "pack":
        img = pack(open(a.payload, "rb").read(), parse_version(a.version))
        open(a.out, "wb").write(img)
        print(f"{a.out}: v{fmt_version(parse_version(a.version))}, {len(img)} bytes, crc {struct.unpack_from('<I', img)[0]:#010x}")
    elif a.cmd == "unpack":
        img = open(a.image, "rb").read()
        open(a.payload, "wb").write(img[HDR:])
    else:
        img = open(a.image, "rb").read()
        crc, calc, version, total, hdr = check(img)
        ok = crc == calc and total == len(img) and hdr == HDR
        print(f"version {fmt_version(version)} size {total} (file {len(img)}) hdr {hdr:#x} "
              f"crc {crc:#010x} calc {calc:#010x} -> {'OK' if ok else 'BAD'}")
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
