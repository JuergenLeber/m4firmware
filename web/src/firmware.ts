// Checks an M4FIRM.BIN or ESPFIRM.BIN in the browser before it is uploaded,
// the same way the board checks it at start-up (docs/development.md "File formats").
//
// Container: 0x200-byte header, then the payload.
//   0x00 CRC32 (STM32 hardware CRC over the whole file with this field zeroed)
//   0x04 version major<<16 | minor<<8 | patch
//   0x08 total file size
//   0x0C header size (0x200)

export type FirmwareKind = 'm4' | 'esp';

export interface FirmwareCheck {
  kind?: FirmwareKind;
  /** Where the board looks for it at start-up. */
  target?: '/M4FIRM.BIN' | '/ESPFIRM.BIN';
  version?: string;
  size: number;
  /** Why the board would refuse it (or it would do harm); empty when fine. */
  problems: string[];
}

const HDR = 0x200;
// The bootloader writes the whole file from 0x08008000 and erases as many
// sectors as it needs; from 0x08040000 (sector 6) on, the firmware keeps its
// own data, so the image has to end below that.
const M4_MAX = 0x08040000 - 0x08008000;
// ESP: flash 0 up to the end of the irom0 window (0x100000), plus the header.
const ESP_MAX = 0x100000 + HDR;

const table = (() => {
  const t = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i << 24;
    for (let k = 0; k < 8; k++) c = c & 0x80000000 ? (c << 1) ^ 0x04c11db7 : c << 1;
    t[i] = c >>> 0;
  }
  return t;
})();

/**
 * STM32 hardware CRC: poly 0x04C11DB7, init 0xFFFFFFFF, 32-bit little-endian
 * words fed most significant bit first, no reflection, no final XOR.
 * With `zeroFirstWord` the first word counts as 0 (the CRC field itself).
 */
export function stm32Crc(data: Uint8Array, zeroFirstWord = false): number {
  let crc = 0xffffffff;
  const step = (b: number) => (crc = ((crc << 8) ^ table[((crc >>> 24) ^ b) & 0xff]) >>> 0);
  for (let i = 0; i + 3 < data.length; i += 4) {
    if (zeroFirstWord && i === 0) {
      step(0), step(0), step(0), step(0);
    } else {
      step(data[i + 3]), step(data[i + 2]), step(data[i + 1]), step(data[i]);
    }
  }
  return crc;
}

const hex = (n: number) => '0x' + n.toString(16).toUpperCase().padStart(8, '0');

export function checkFirmware(bytes: Uint8Array): FirmwareCheck {
  const size = bytes.length;
  const problems: string[] = [];
  if (size <= HDR + 8) return { size, problems: ['This is too short to be M4 firmware.'] };
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const crc = v.getUint32(0, true);
  const ver = v.getUint32(4, true);
  const total = v.getUint32(8, true);
  const hdr = v.getUint32(12, true);
  const version = `${ver >>> 16}.${(ver >>> 8) & 0xff}.${ver & 0xff}`;

  // What the payload is: an ESP8266 flash image starts with 0xE9; the STM32
  // firmware with its vector table (stack in RAM, odd reset vector in flash).
  const sp = v.getUint32(HDR, true);
  const reset = v.getUint32(HDR + 4, true);
  let kind: FirmwareKind | undefined;
  if (bytes[HDR] === 0xe9) kind = 'esp';
  else if (((sp >= 0x10000000 && sp <= 0x10010000) || (sp >= 0x20000000 && sp <= 0x20030000)) && reset & 1 && reset >= 0x08008200 && reset < 0x08040000)
    kind = 'm4';

  if (hdr !== HDR) problems.push(`The header size is ${hex(hdr)} instead of 0x200: this isn't an M4 firmware file.`);
  if (!kind) problems.push("It is neither STM32 firmware (M4FIRM.BIN) nor an ESP8266 image (ESPFIRM.BIN).");
  if (total !== size) problems.push(`The header says ${total} bytes, the file has ${size}: it is cut off or padded.`);
  if (size % 4) problems.push('Its size is not a multiple of 4 bytes.');
  else if (hdr === HDR) {
    const calc = stm32Crc(bytes, true);
    if (calc !== crc) problems.push(`The CRC doesn't match (header ${hex(crc)}, file ${hex(calc)}): the file is damaged, and the board would skip it.`);
  }
  if (kind === 'm4' && size > M4_MAX) problems.push(`At ${size} bytes it would overwrite the firmware's data in flash sector 6 (max ${M4_MAX}).`);
  if (kind === 'esp' && size > ESP_MAX) problems.push(`At ${size} bytes it doesn't fit the ESP's flash window (max ${ESP_MAX}).`);

  return {
    kind,
    target: kind === 'm4' ? '/M4FIRM.BIN' : kind === 'esp' ? '/ESPFIRM.BIN' : undefined,
    version,
    size,
    problems,
  };
}
