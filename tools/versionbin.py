#!/usr/bin/env python3
"""Write version.bin for the M4 online upgrade (C_UPGRADE).

The file holds two little-endian words, major<<16 | minor<<8 | patch:
the M4 (STM32) version, then the ESP version. C_UPGRADE downloads a
firmware when its word is greater than the running one.
"""
import argparse
import struct


def word(version):
    major, minor, patch = (int(x) for x in version.split('.'))
    if not all(0 <= x <= 255 for x in (major, minor, patch)):
        raise SystemExit(f"version out of range: {version}")
    return major << 16 | minor << 8 | patch


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--m4', required=True, help='M4 version, e.g. 3.0.0')
    ap.add_argument('--esp', required=True, help='ESP version, e.g. 3.0.0')
    ap.add_argument('-o', '--output', required=True)
    a = ap.parse_args()
    data = struct.pack('<II', word(a.m4), word(a.esp))
    with open(a.output, 'wb') as f:
        f.write(data)
    print(f"{a.output}: M4 {a.m4}, ESP {a.esp}: {data.hex(' ')}")


if __name__ == '__main__':
    main()
