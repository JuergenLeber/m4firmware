import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { checkFirmware, stm32Crc } from '../src/firmware';

const top = join(dirname(fileURLToPath(import.meta.url)), '..', '..');

describe('stm32Crc', () => {
  it('matches tools/m4img.py', () => {
    expect(stm32Crc(Uint8Array.from({ length: 16 }, (_, i) => i))).toBe(0x081b46ca);
    expect(stm32Crc(new Uint8Array(8))).toBe(0x6904bb59);
  });
});

// The builds are not committed; check them when they are there.
const builds: [string, string, string][] = [
  ['stm32-firmware/build/M4FIRM.BIN', 'm4', '/M4FIRM.BIN'],
  ['esp8266-firmware/build/ESPFIRM.BIN', 'esp', '/ESPFIRM.BIN'],
  ['m4hardware/M4FIRM.BIN', 'm4', '/M4FIRM.BIN'],
  ['m4hardware/ESPFIRM.BIN', 'esp', '/ESPFIRM.BIN'],
];

describe('checkFirmware', () => {
  for (const [path, kind, target] of builds) {
    it.skipIf(!existsSync(join(top, path)))(`accepts ${path}`, () => {
      const c = checkFirmware(new Uint8Array(readFileSync(join(top, path))));
      expect(c.problems).toEqual([]);
      expect(c.kind).toBe(kind);
      expect(c.target).toBe(target);
    });
  }

  const esp = join(top, 'esp8266-firmware/build/ESPFIRM.BIN');
  it.skipIf(!existsSync(esp))('finds a damaged or cut-off file', () => {
    const good = new Uint8Array(readFileSync(esp));
    const flipped = good.slice();
    flipped[0x1234] ^= 0x10;
    expect(checkFirmware(flipped).problems.join()).toMatch(/CRC/);
    expect(checkFirmware(good.slice(0, good.length - 4096)).problems.join()).toMatch(/cut off/);
  });

  it('refuses other files', () => {
    expect(checkFirmware(new Uint8Array(100)).problems.length).toBeGreaterThan(0);
    expect(checkFirmware(new Uint8Array(0x1000)).problems.join()).toMatch(/header size/);
  });
});
