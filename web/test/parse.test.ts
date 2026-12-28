// The parsers run against the board's real pages (esp8266-firmware/www),
// with each SSI tag replaced the way ssi_handler fills it.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { UPLOAD_FAILED, cartridgeLoader, cgiPath, listedSize, normalizeFolder, findStartFile, insideImage, parentDir, parseDir, parseRoms, parseSettings } from '../src/api';

const wwwDir = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'esp8266-firmware', 'www');
const www = (f: string) => readFileSync(join(wwwDir, f), 'utf8');

function ssi(html: string, tags: Record<string, string>): string {
  return html.replace(/<!--#(\w+)-->/g, (_, t) => (t in tags ? tags[t] : `<b>${t}</b>`));
}
const value = (v: string) => `<input value="${v}"`;

describe('settings.shtml', () => {
  it('reads every value', () => {
    const html = ssi(www('settings.shtml'), {
      time: '12:34:56 2026-12-27',
      tz: value('1'),
      ntp: value('pool.ntp.org'),
      name: value('M4BOARD'),
      ssid: value('MyNet'),
      pw: value('secret pw'),
      dhcp: '<input checked',
      ip: value('192.168.1.50'),
      nm: value('255.255.255.0'),
      gw: value('192.168.1.1'),
      dns1: value('8.8.8.8'),
      dns2: value('1.1.1.1'),
      mac: '5C:CF:7F:01:02:03',
      ver: '3.0.0',
    });
    expect(parseSettings(html)).toEqual({
      time: '12:34:56 2026-12-27',
      zone: '1',
      ntp: 'pool.ntp.org',
      name: 'M4BOARD',
      ssid: 'MyNet',
      password: 'secret pw',
      dhcp: true,
      ip: '192.168.1.50',
      netmask: '255.255.255.0',
      gateway: '192.168.1.1',
      dns1: '8.8.8.8',
      dns2: '1.1.1.1',
      mac: '5C:CF:7F:01:02:03',
      version: '3.0.0',
    });
  });

  it('reads DHCP off and an unset time', () => {
    const s = parseSettings(ssi(www('settings.shtml'), { dhcp: '<input', time: '' }));
    expect(s.dhcp).toBe(false);
    expect(s.time).toBe('');
  });
});

describe('roms.shtml', () => {
  it('reads the config and the 32 slot names in order', () => {
    let n = 0;
    const html = www('roms.shtml').replace(/<!--#(\w+)-->/g, (_, t) => {
      switch (t) {
        case 'm4en': return '<input checked';
        case 'm4': return value('6');
        case 'm4rb': return value('0');
        case 'lwen': return '<input';
        case 'lwsl': return value('2');
        case 'rs16': return '<input checked';
        case 'romn': { const i = n++; return i === 3 ? '' : `ROM ${i}`; }
        default: return `<b>${t}</b>`;
      }
    });
    const r = parseRoms(html);
    expect(r).toMatchObject({ m4Enabled: true, m4Slot: '6', romboardStart: '0', lowerEnabled: false, lowerSlot: '2', only16: true });
    expect(r.slots).toHaveLength(32);
    expect(r.slots[0]).toBe('ROM 0');
    expect(r.slots[3]).toBe('');
    expect(r.slots[31]).toBe('ROM 31');
  });
});

describe('dir.txt', () => {
  it('parses and sorts folders, images, then files', () => {
    const l = parseDir('/GAMES/\r\nzeta.bas,1,1200\r\nSUB,0,0\r\nDISC.DSK,1,194816\r\nalpha,with comma.txt,1,5\r\n');
    expect(l.dir).toBe('/GAMES/');
    expect(l.entries.map((e) => e.name)).toEqual(['SUB', 'DISC.DSK', 'alpha,with comma.txt', 'zeta.bas']);
    expect(l.entries[0]).toMatchObject({ isDir: true, isImage: false, size: '' });
    expect(l.entries[1]).toMatchObject({ isDir: false, isImage: true, size: '194816' });
  });

  it('builds the paths the CGIs expect', () => {
    expect(cgiPath('/')).toBe('');
    expect(cgiPath('/GAMES/')).toBe('/GAMES');
    expect(parentDir('/GAMES/SUB/')).toBe('/GAMES/');
    expect(parentDir('/GAMES/')).toBe('/');
    expect(insideImage('/GAMES/DISC.DSK/')).toBe(true);
    expect(insideImage('/GAMES/')).toBe(false);
  });
});

describe('findStartFile', () => {
  const list = (...names: string[]) => parseDir('/GAMES/X.DSK/\n' + names.map((n) => `${n},1,1024`).join('\n')).entries;
  const pick = (...names: string[]) => findStartFile(list(...names))?.name;

  it('prefers DISC, in the order AMSDOS tries the extensions', () => {
    expect(pick('GAME.BIN', 'DISC.BIN', 'DISC.BAS', 'MENU.BAS')).toBe('DISC.BAS');
    expect(pick('DISK.BIN', 'X.BAS')).toBe('DISK.BIN');
  });
  it('then takes a menu or loader name', () => {
    expect(pick('A.BAS', 'MENU.BAS', 'B.BAS')).toBe('MENU.BAS');
  });
  it('then the only BASIC file, the only binary or the only file', () => {
    expect(pick('GAME.BAS', 'GAME1.BIN', 'GAME2.BIN')).toBe('GAME.BAS');
    expect(pick('SCREEN.SCR', 'GAME.BIN')).toBe('GAME.BIN');
    expect(pick('ELITE')).toBe('ELITE');
    expect(pick('ELITE.$$$', 'ELITE')).toBe('ELITE');
  });
  it('last looks for a file named like the image', () => {
    const like = (image: string, ...names: string[]) => findStartFile(list(...names), image)?.name;
    expect(like('ELITE.DSK', 'ELITE.BIN', 'ELITE.BAS', 'TITLE.BAS', 'TITLE.BIN')).toBe('ELITE.BAS');
    expect(like('ARKANOID2.DSK', 'ARKANOID.BAS', 'LEVELS.BAS')).toBe('ARKANOID.BAS');
    expect(like('Head over Heels.dsk', 'HEADOVER.BIN', 'H2.BIN')).toBe('HEADOVER.BIN');
    expect(like('GAME.DSK', 'GAME1.BAS', 'GAME2.BAS', 'X.BAS')).toBeUndefined();
    expect(like('ZORK.DSK', 'A.BAS', 'B.BAS')).toBeUndefined();
  });
  it('gives up when it is not clear', () => {
    expect(pick('A.BAS', 'B.BAS')).toBeUndefined();
    expect(pick('A.BIN', 'B.BIN', 'C.SCR')).toBeUndefined();
    expect(pick()).toBeUndefined();
  });
});

describe('uploaderr.html', () => {
  it('carries the marker the upload checks for, and the normal pages do not', () => {
    expect(www('uploaderr.html')).toContain(UPLOAD_FAILED);
    for (const page of ['upload.html', 'roms.shtml']) expect(www(page)).not.toContain(UPLOAD_FAILED);
  });
});

describe('listedSize', () => {
  it('rounds like the board listing', () => {
    expect(listedSize(0)).toBe('1K');
    expect(listedSize(118476)).toBe('115K');
    expect(listedSize(540836)).toBe('528K');
    expect(listedSize(1023 * 1024)).toBe('1M');
    expect(listedSize(5 * 1024 * 1024 + 5)).toBe('5M');
  });
});

describe('normalizeFolder', () => {
  it('turns cwd.txt into a folder path', () => {
    expect(normalizeFolder('/')).toBe('/');
    expect(normalizeFolder('/GAMES')).toBe('/GAMES/');
    expect(normalizeFolder('//ELITE.DSK')).toBe('/ELITE.DSK/');
    expect(normalizeFolder('/GAMES/ELITE.DSK\r\n')).toBe('/GAMES/ELITE.DSK/');
    expect(normalizeFolder('\\GAMES\\')).toBe('/GAMES/');
  });
});

describe('cartridgeLoader', () => {
  it('tokenizes |CD, |CTRUP and |CTR with an AMSDOS header', () => {
    const f = cartridgeLoader('/games/x.cpr');
    const prog = f.slice(128);
    const rsx = (n: string) => [0x7c, 0, ...[...n].map((c, i) => c.charCodeAt(0) | (i === n.length - 1 ? 0x80 : 0))];
    const str = (s: string) => [0x22, ...[...s].map((c) => c.charCodeAt(0)), 0x22];
    const tokens = [...rsx('CD'), 0x2c, ...str('/games'), 0x01, ...rsx('CTRUP'), 0x2c, ...str('/games/x.cpr'), 0x01, ...rsx('CTR')];
    expect([...prog]).toEqual([tokens.length + 5, 0, 10, 0, ...tokens, 0, 0, 0]);
    expect(String.fromCharCode(...f.slice(1, 12))).toBe('CART    BAS');
    expect(f[0x15] | (f[0x16] << 8)).toBe(0x170);
    expect(f[0x18] | (f[0x19] << 8)).toBe(prog.length);
    expect(f[0x40] | (f[0x41] << 8)).toBe(prog.length);
    const sum = [...f.slice(0, 0x43)].reduce((a, b) => a + b, 0);
    expect(f[0x43] | (f[0x44] << 8)).toBe(sum & 0xffff);
  });
  it('uses / for a cartridge in the root', () => {
    expect([...cartridgeLoader('/x.cpr').slice(128 + 9, 128 + 12)]).toEqual([0x22, 0x2f, 0x22]);
  });
  it('refuses paths BASIC cannot hold', () => {
    expect(() => cartridgeLoader('/a"b.cpr')).toThrow();
    expect(() => cartridgeLoader('/' + 'a'.repeat(240) + '.cpr')).toThrow();
  });
});
