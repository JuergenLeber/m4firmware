// Access to the M4's web server, using only what the old web interface
// uses: the five CGIs, the .shtml pages (read for their current values),
// /sd/m4/dir.txt and the two POST upload handlers. See docs/internals.md, section
// "ESP web interface" for what each one does on the ESP and the STM32.
//
// Everything that reaches the STM32 (ROM page, file list, uploads) holds
// the CPC while it runs, so nothing here polls on its own.

import { hex, hmacSha1 } from './sha1';

export class HttpError extends Error {
  constructor(public status: number, url: string) {
    super(`${url}: HTTP ${status}`);
  }
}

async function get(url: string): Promise<string> {
  const r = await fetch(url, { cache: 'no-store' });
  if (!r.ok) throw new HttpError(r.status, url);
  return r.text();
}

/** Query string with %20 for spaces, as the old pages' links send it. */
function query(params: Record<string, string>): string {
  return Object.entries(params)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
    .join('&');
}

export type CgiName = 'config' | 'checkbox' | 'checkbox2' | 'checkbox3' | 'checkbox4';

export interface CgiResult {
  /** The page the CGI answered with. */
  html: string;
  /** The answer was restart.shtml, whose SSI tag resets the M4. */
  restarting: boolean;
}

/** One CGI call. The old forms send one setting per request; so does this. */
export async function cgi(name: CgiName, params: Record<string, string>): Promise<CgiResult> {
  const html = await get(`/${name}.cgi?${query(params)}`);
  return { html, restarting: /<title>\s*Restarting/i.test(html) };
}

function parse(html: string): Document {
  return new DOMParser().parseFromString(html, 'text/html');
}

function inputValue(doc: Document, name: string): string {
  return doc.querySelector<HTMLInputElement>(`input[name="${name}"]`)?.getAttribute('value') ?? '';
}

function inputChecked(doc: Document, name: string): boolean {
  return doc.querySelector<HTMLInputElement>(`input[name="${name}"]`)?.hasAttribute('checked') ?? false;
}

/** The text of the cell after the one labelled `label` in a table row. */
function rowText(doc: Document, label: string): string {
  for (const tr of doc.querySelectorAll('tr')) {
    const cells = tr.querySelectorAll('td');
    if (cells.length >= 2 && cells[0].textContent?.trim() === label) return cells[1].textContent?.trim() ?? '';
  }
  return '';
}

// ---- settings.shtml ---------------------------------------------------------

export interface Settings {
  time: string;
  zone: string;
  ntp: string;
  name: string;
  ssid: string;
  password: string;
  dhcp: boolean;
  ip: string;
  netmask: string;
  gateway: string;
  dns1: string;
  dns2: string;
  mac: string;
  version: string;
}

export function parseSettings(html: string): Settings {
  const d = parse(html);
  return {
    time: rowText(d, 'Time/Date'),
    zone: inputValue(d, 'zone'),
    ntp: inputValue(d, 'ntp'),
    name: inputValue(d, 'navn'),
    ssid: inputValue(d, 'ssid'),
    password: inputValue(d, 'pw'),
    dhcp: inputChecked(d, 'dhcp'),
    ip: inputValue(d, 'ip'),
    netmask: inputValue(d, 'nm'),
    gateway: inputValue(d, 'gw'),
    dns1: inputValue(d, 'dns1'),
    dns2: inputValue(d, 'dns2'),
    mac: rowText(d, 'MAC address'),
    version: rowText(d, 'Version'),
  };
}

/** Reads settings.shtml. Its time tag also starts a new NTP request on the ESP. */
export async function loadSettings(): Promise<Settings> {
  return parseSettings(await get('/settings.shtml'));
}

// ---- roms.shtml -------------------------------------------------------------

export interface RomConfig {
  m4Enabled: boolean;
  m4Slot: string;
  romboardStart: string;
  lowerEnabled: boolean;
  lowerSlot: string;
  only16: boolean;
  /** Slot names 0-31, '' for an empty slot. */
  slots: string[];
}

export function parseRoms(html: string): RomConfig {
  const d = parse(html);
  const slots: string[] = Array(32).fill('');
  for (const tr of d.querySelectorAll('tr')) {
    const cells = tr.querySelectorAll('td');
    const m = cells[0]?.textContent?.trim().match(/^Rom slot (\d+)$/);
    if (m && cells.length >= 2) slots[Number(m[1])] = cells[1].textContent?.trim() ?? '';
  }
  return {
    m4Enabled: inputChecked(d, 'm4en'),
    m4Slot: inputValue(d, 'm4'),
    romboardStart: inputValue(d, 'm4rb'),
    lowerEnabled: inputChecked(d, 'lwen'),
    lowerSlot: inputValue(d, 'lwsl'),
    only16: inputChecked(d, 'rs16'),
    slots,
  };
}

/**
 * Reads roms.shtml: the ROM config and all 32 slot names, each from the
 * STM32. The ESP counts the name tags itself, so a load must not be
 * aborted halfway, or the names come out shifted until the counter wraps.
 */
export async function loadRoms(): Promise<RomConfig> {
  return parseRoms(await get('/roms.shtml'));
}

/** ROM config CGIs answer with roms.shtml, which already has the new state. */
export async function setRomOption(
  option: 'm4en' | 'lwen' | 'rs16' | 'm4' | 'm4rb' | 'lwsl',
  value: boolean | string,
): Promise<RomConfig> {
  const checkbox = { m4en: 'checkbox2', lwen: 'checkbox3', rs16: 'checkbox4' } as const;
  let r: CgiResult;
  if (option in checkbox) {
    // A checkbox CGI sets its flag to 1 for "on" and to 0 when the parameter is missing.
    r = await cgi(checkbox[option as keyof typeof checkbox], value ? { [option]: 'on' } : {});
  } else {
    r = await cgi('config', { [option]: String(value) });
  }
  return parseRoms(r.html);
}

/** Marks a slot as removed; the ESP handles roms.shtml?rmsl=N in fs_open. */
export async function removeRom(slot: number): Promise<RomConfig> {
  return parseRoms(await get(`/roms.shtml?rmsl=${slot}`));
}

// ---- files ------------------------------------------------------------------

export interface DirEntry {
  name: string;
  isDir: boolean;
  /** A .dsk or .cpr image, which the M4 lists like a folder. */
  isImage: boolean;
  size: string;
}

export interface Listing {
  /** Current folder as the STM32 reports it, always ending in '/'. */
  dir: string;
  entries: DirEntry[];
}

const imageRe = /\.(dsk|cpr)$/i;

/**
 * A file's size the way the board's folder listing (/m4/dir.txt) shows it:
 * bytes >> 10, at least 1, in K; from 1000 on in M, then G, the same way.
 * The listing has no exact byte count.
 */
export function listedSize(bytes: number): string {
  let n = Math.max(1, Math.floor(bytes / 1024));
  for (const unit of ['K', 'M']) {
    if (n < 1000) return `${n}${unit}`;
    n = Math.max(1, Math.floor(n / 1024));
  }
  return `${n}G`;
}

export function parseDir(text: string): Listing {
  const lines = text.split('\n').map((l) => l.replace(/\r$/, ''));
  const dir = lines.shift() || '/';
  const entries: DirEntry[] = [];
  for (const line of lines) {
    if (!line) continue;
    const parts = line.split(',');
    // name,type,size with type 0 = folder, 1 = file; a name may contain commas
    const name = parts.length >= 3 ? parts.slice(0, -2).join(',') : parts[0];
    const type = parts.length >= 3 ? parts[parts.length - 2] : parts[1];
    const size = parts.length >= 3 ? parts[parts.length - 1] : '';
    const isDir = type === '0';
    entries.push({ name, isDir, isImage: !isDir && imageRe.test(name), size: isDir ? '' : size });
  }
  const rank = (e: DirEntry) => (e.isDir ? 0 : e.isImage ? 1 : 2);
  entries.sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }));
  return { dir: dir.endsWith('/') ? dir : dir + '/', entries };
}

/** True while the listing shows the inside of a disc or cartridge image. */
export function insideImage(dir: string): boolean {
  return /\.(dsk|cpr)\/$/i.test(dir);
}

/** The folder path the CGIs expect: no trailing slash ('' for the root). */
export function cgiPath(dir: string): string {
  return dir.replace(/\/$/, '');
}

export function parentDir(dir: string): string {
  const d = cgiPath(dir);
  return d.slice(0, d.lastIndexOf('/') + 1) || '/';
}

/** Reads the listing the STM32 last wrote; asks for one if there is none. */
export async function loadDir(): Promise<Listing> {
  try {
    return parseDir(await get('/sd/m4/dir.txt'));
  } catch {
    return listDir('/');
  }
}

/** Has the STM32 list `dir` into /m4/dir.txt (config.cgi?ls=), then reads it. */
export async function listDir(dir: string): Promise<Listing> {
  await cgi('config', { ls: cgiPath(dir) });
  return parseDir(await get('/sd/m4/dir.txt'));
}

/**
 * The M4's current folder, the one |CD set (with the disc image, when it is
 * inside one). The STM32 writes it to /m4/cwd.txt at every change, from
 * firmware 3.0.1 on; null if the file isn't there.
 */
export async function m4Folder(): Promise<string | null> {
  try {
    return normalizeFolder(await get('/sd/m4/cwd.txt'));
  } catch {
    return null;
  }
}

/** cwd.txt as a folder path: / separators, no doubled /, with a trailing /. */
export function normalizeFolder(text: string): string {
  let d = text.trim().replace(/\\/g, '/').replace(/\/{2,}/g, '/');
  if (!d.startsWith('/')) d = '/' + d;
  return d.endsWith('/') ? d : d + '/';
}

/** Lets another view open the file manager at a given folder. */
export const openDirKey = 'm4.openDir';

// ---- starting disc images ---------------------------------------------------

const loaderNames = ['DISC', 'DISK'];
const menuNames = ['MENU', 'START', 'RUN', 'LOADER', 'BOOT', 'GO'];
// The order in which AMSDOS tries extensions for RUN"name.
const extRank = (ext: string) => ({ '': 0, BAS: 1, BIN: 2 })[ext] ?? 3;
const skipRe = /\.(\$\$\$|BAK|SUB|COM|SYS)$/i;

function splitName(name: string): { base: string; ext: string } {
  const n = name.trim().toUpperCase();
  const dot = n.lastIndexOf('.');
  return dot < 0 ? { base: n, ext: '' } : { base: n.slice(0, dot).trim(), ext: n.slice(dot + 1).trim() };
}

/**
 * Picks the file that starts a disc: DISC/DISK, then a menu or loader name,
 * then the only BASIC file, the only binary, or the only file at all, and
 * last a file named like the image (ELITE.DSK -> ELITE.BAS; disc names have
 * at most 8 characters, so ARKANOID2.DSK also finds ARKANOID.BAS).
 * Returns undefined when that isn't clear; the user picks then.
 */
export function findStartFile(entries: DirEntry[], imageName = ''): DirEntry | undefined {
  const files = entries.filter((e) => !e.isDir && !e.isImage && !skipRe.test(e.name.trim()));
  const named = (names: string[]) =>
    files
      .filter((e) => names.includes(splitName(e.name).base) && extRank(splitName(e.name).ext) < 3)
      .sort((a, b) => names.indexOf(splitName(a.name).base) - names.indexOf(splitName(b.name).base) || extRank(splitName(a.name).ext) - extRank(splitName(b.name).ext))[0];
  const only = (ext: string) => {
    const f = files.filter((e) => splitName(e.name).ext === ext);
    return f.length === 1 ? f[0] : undefined;
  };
  return named(loaderNames) ?? named(menuNames) ?? only('BAS') ?? only('BIN') ?? (files.length === 1 ? files[0] : undefined) ?? likeImage(files, imageName);
}

const letters = (s: string) => s.toUpperCase().replace(/[^A-Z0-9]/g, '');

function likeImage(files: DirEntry[], imageName: string): DirEntry | undefined {
  const image = letters(imageName.replace(/\.[^.]*$/, ''));
  if (image.length < 3) return undefined;
  const matches = files
    .map((e) => ({ e, base: letters(splitName(e.name).base), ext: splitName(e.name).ext }))
    .filter((m) => m.base.length >= 3 && extRank(m.ext) < 3 && (image.startsWith(m.base) || m.base.startsWith(image)));
  // Closest name first (same name, then the longest shared part), then BASIC before binaries.
  matches.sort((a, b) => Math.abs(a.base.length - image.length) - Math.abs(b.base.length - image.length) || extRank(a.ext) - extRank(b.ext));
  if (!matches.length) return undefined;
  const [best, next] = matches;
  // Two equally good candidates (GAME1.BAS, GAME2.BAS): let the user pick.
  if (next && Math.abs(next.base.length - image.length) === Math.abs(best.base.length - image.length) && next.ext === best.ext) return undefined;
  return best.e;
}

export const deletePath = (path: string) => cgi('config', { rm: path });
export const makeDir = (path: string) => cgi('config', { mkdir: path });
/**
 * Runs a file on the CPC (the ESP then resets the CPC). From firmware
 * 3.0.3 on, the M4 leaves cartridge mode for it; older firmware boots a
 * running cartridge again instead.
 */
export const runFile = (path: string) => cgi('config', { run2: path });
/** Where startCartridge writes its BASIC loader. */
export const CART_LOADER = '/m4/cart.bas';

/**
 * A tokenized BASIC program with an AMSDOS header:
 * 10 |CD,"<folder>":|CTRUP,"<path>":|CTR
 * (|CD with an absolute path needs firmware 3.0.3 or later.)
 * |CTRUP flashes the .cpr into the M4's cartridge flash and |CTR boots it,
 * like typing both on the CPC. Throws if the path can't go in a BASIC string.
 */
export function cartridgeLoader(path: string): Uint8Array<ArrayBuffer> {
  if (!/^[\x20-\x7e]+$/.test(path) || path.includes('"')) throw new Error('the path has characters BASIC strings cannot hold');
  const rsx = (name: string) => [0x7c, 0x00, ...[...name].map((c, i) => c.charCodeAt(0) | (i === name.length - 1 ? 0x80 : 0))];
  const str = (s: string) => [0x22, ...[...s].map((c) => c.charCodeAt(0)), 0x22];
  const tokens = [...rsx('CD'), 0x2c, ...str(cgiPath(parentDir(path)) || '/'), 0x01, ...rsx('CTRUP'), 0x2c, ...str(path), 0x01, ...rsx('CTR')];
  const lineLen = 4 + tokens.length + 1;
  if (lineLen > 255) throw new Error('the path is too long for a BASIC line');
  const prog = [lineLen & 0xff, lineLen >> 8, 10, 0, ...tokens, 0x00, 0x00, 0x00];
  const h = new Uint8Array(128);
  h.set([...'CART    BAS'].map((c) => c.charCodeAt(0)), 1);
  h[0x12] = 0; // BASIC
  h[0x15] = 0x70; h[0x16] = 0x01; // load address 0x0170
  h[0x18] = prog.length & 0xff; h[0x19] = prog.length >> 8;
  h[0x40] = prog.length & 0xff; h[0x41] = prog.length >> 8;
  let sum = 0;
  for (let i = 0; i <= 0x42; i++) sum += h[i];
  h[0x43] = sum & 0xff; h[0x44] = (sum >> 8) & 0xff;
  const out = new Uint8Array(128 + prog.length);
  out.set(h);
  out.set(prog, 128);
  return out;
}

/** Writes the loader for a .cpr file and runs it: the CPC flashes the cartridge, then boots it. */
export async function startCartridge(path: string): Promise<void> {
  const loader = cartridgeLoader(path);
  await uploadFile(new File([loader], 'cart.bas'), CART_LOADER);
  await runFile(CART_LOADER);
}

/** Sets the CPC's current folder. */
export const cdOnCpc = (dir: string) => cgi('config', { cd: cgiPath(dir) });

/** Download link: the ESP serves /sd/... from the SD card through the STM32. */
export function downloadUrl(path: string): string {
  return '/sd' + path.split('/').map(encodeURIComponent).join('/');
}

// ---- uploads ----------------------------------------------------------------

export type Progress = (sent: number, total: number) => void;

/**
 * Marker of /uploaderr.html, which the ESP (from 3.0.1) sends instead of the
 * POST's page when the STM32 couldn't write the whole file to the SD card.
 */
export const UPLOAD_FAILED = '<!-- m4-upload-failed -->';
const UPLOAD_FAILED_TEXT =
  'The file could not be written completely to the SD card (card full, write-protected or a write error). The file on the card is incomplete.';

function post(url: string, form: FormData, onProgress?: Progress): Promise<string> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.upload.onprogress = (e) => onProgress?.(e.loaded, e.total);
    xhr.onload = () => {
      if (xhr.status >= 400) reject(new HttpError(xhr.status, url));
      else if (xhr.responseText.includes(UPLOAD_FAILED)) reject(new Error(UPLOAD_FAILED_TEXT));
      else resolve(xhr.responseText);
    };
    xhr.onerror = () => reject(new Error(`${url}: upload failed`));
    xhr.send(form);
  });
}

/**
 * Uploads one file to `path` on the SD card (created or overwritten). The
 * ESP takes the target from the part's filename. It answers with the page
 * at the POST's URI, so this posts to the small upload.html, not to "/".
 */
export async function uploadFile(file: File, path: string, onProgress?: Progress): Promise<void> {
  const form = new FormData();
  form.append('file', file, path);
  await post('/upload.html', form, onProgress);
}

// ---- web login ----------------------------------------------------------------

/**
 * The ESP (from 3.0.4) asks for a login (HTTP Basic auth) while this file
 * exists. It holds no password, only
 * "<salt>:<HMAC-SHA1(salt, user:password)>:<user>" (32 + 1 + 40 characters,
 * then the user name for this page; the ESP checks only the first part); a
 * file in any other form lets nobody in. "user:password" may have at most
 * 63 bytes. Deleting the file turns the login off.
 */
export const WEB_LOGIN_FILE = '/m4/webauth.txt';

/** Why `user`/`password` can't be the login, or null if they can. */
export function webLoginProblem(user: string, password: string): string | null {
  if (!user) return 'Enter a user name.';
  if (!password) return 'Enter a password.';
  if (user.includes(':')) return 'The user name can\'t contain ":".';
  if (/[\r\n]/.test(user + password)) return 'No line breaks, please.';
  if (new TextEncoder().encode(`${user}:${password}`).length > 63) return 'User and password together: at most 62 characters.';
  return null;
}

export function setWebLogin(user: string, password: string) {
  const salt = hex(crypto.getRandomValues(new Uint8Array(16)));
  const enc = new TextEncoder();
  const mac = hex(hmacSha1(enc.encode(salt), enc.encode(`${user}:${password}`)));
  return uploadFile(new File([`${salt}:${mac}:${user}\n`], 'webauth.txt'), WEB_LOGIN_FILE);
}

export interface WebLogin {
  on: boolean;
  /** Empty for a file without the user name. */
  user: string;
}

/** Reads the login file (through the STM32, like every /sd/ file). */
export async function getWebLogin(): Promise<WebLogin> {
  try {
    const line = (await get('/sd' + WEB_LOGIN_FILE)).split(/\r?\n/)[0];
    return { on: true, user: line.split(':').slice(2).join(':') };
  } catch (e) {
    if (e instanceof HttpError && e.status === 404) return { on: false, user: '' };
    throw e;
  }
}

export const clearWebLogin = () => deletePath(WEB_LOGIN_FILE);

/**
 * Uploads a ROM into slot 0-31 (flashed at the next M4 start), or a
 * cartridge with slot 48. A URI starting with /roms.shtml puts the ESP in
 * ROM mode; the fields go in the old form's order.
 */
export async function uploadRom(file: File, slot: number, name: string, onProgress?: Progress): Promise<RomConfig> {
  const form = new FormData();
  form.append('slotnum', String(slot));
  if (slot !== 48) form.append('slotname', name);
  form.append('uploadedfile', file, file.name);
  return parseRoms(await post('/roms.shtml', form, onProgress));
}

/** The M4 Browser ROM (cpc-rom/), built into the ESP's web file system. */
export const BROWSER_NAME = 'M4 Browser';

/** Installs the built-in M4 Browser ROM into a slot, like an upload. */
export async function installBrowser(slot: number, onProgress?: Progress): Promise<RomConfig> {
  const r = await fetch('/m4browse.rom', { cache: 'no-store' });
  if (!r.ok) throw new HttpError(r.status, '/m4browse.rom');
  const file = new File([await r.blob()], 'M4BROWSE.ROM');
  return uploadRom(file, slot, BROWSER_NAME, onProgress);
}

// ---- control ----------------------------------------------------------------

/** The control buttons; the values are the old buttons' labels. */
export const control = {
  m4Reset: () => cgi('config', { mres: 'M4 Reset' }),
  cpcReset: () => cgi('config', { cres: 'CPC Reset' }),
  cpcPause: () => cgi('config', { chlt: 'CPC Pause' }),
  hackMenu: () => cgi('config', { cnmi: 'Hack Menu' }),
  startCart: () => cgi('config', { cctr: 'Start Cart' }),
  run: (cmd: string) => cgi('config', { run: cmd }),
  cd: (dir: string) => cgi('config', { cd2: dir }),
};

/** Waits until the M4 answers again after a reset. */
/** Waits until the board stops answering (the ESP goes offline while the STM32 flashes it). */
export async function waitForBoardGone(timeoutMs: number): Promise<boolean> {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try {
      const ctl = new AbortController();
      const t = setTimeout(() => ctl.abort(), 2500);
      const r = await fetch('/upload.html', { cache: 'no-store', signal: ctl.signal });
      clearTimeout(t);
      if (!r.ok) return true;
    } catch {
      return true;
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  return false;
}

/**
 * The STM32's start-up report, written when it found an ESPFIRM.BIN. It
 * opens "report.txt" relative to the folder at start-up, which is the root.
 */
export async function readReport(): Promise<string | null> {
  try {
    return (await get('/sd/report.txt')).trim();
  } catch {
    return null;
  }
}

export async function waitForBoard(timeoutMs = 60000): Promise<boolean> {
  const end = Date.now() + timeoutMs;
  await new Promise((r) => setTimeout(r, 3000));
  while (Date.now() < end) {
    try {
      const ctl = new AbortController();
      const t = setTimeout(() => ctl.abort(), 2500);
      const r = await fetch('/upload.html', { cache: 'no-store', signal: ctl.signal });
      clearTimeout(t);
      if (r.ok) return true;
    } catch {
      /* not back yet */
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
  return false;
}
