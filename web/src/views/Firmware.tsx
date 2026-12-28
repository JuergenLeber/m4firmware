import { useRef, useState } from 'preact/hooks';
import { control, listDir, listedSize, loadSettings, readReport, uploadFile, waitForBoard, waitForBoardGone } from '../api';
import { checkFirmware, type FirmwareCheck } from '../firmware';
import { Card, Progress, formatSize, useUi } from '../ui';

interface Picked { file: File; check: FirmwareCheck }
interface Upload { name: string; sent: number; total: number }
type Step = 'pick' | 'uploaded' | 'installing' | 'done';
interface Result { ok: boolean; lines: string[]; report?: string | null }

const label = { m4: 'STM32 firmware', esp: 'ESP8266 firmware' } as const;

/**
 * Firmware update: the files are checked here first (header, size, the CRC
 * the board checks), then uploaded to the card's root, their size on the card
 * compared, and after the M4 reset the result checked: the board deletes both
 * files at start-up, so a file still there was never looked at.
 */
export function Firmware() {
  const { run, busy, notify } = useUi();
  const [picked, setPicked] = useState<Picked[]>([]);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [step, setStep] = useState<Step>('pick');
  const [phase, setPhase] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const pick = async (files: FileList | null) => {
    if (!files?.length) return;
    const list: Picked[] = [];
    for (const file of Array.from(files)) list.push({ file, check: checkFirmware(new Uint8Array(await file.arrayBuffer())) });
    const kinds = list.map((p) => p.check.kind).filter(Boolean);
    if (new Set(kinds).size !== kinds.length) {
      notify('error', 'Pick at most one STM32 and one ESP8266 firmware.');
      return;
    }
    setPicked(list);
    setStep('pick');
    setResult(null);
  };

  const fine = picked.length > 0 && picked.every((p) => !p.check.problems.length);
  const hasEsp = picked.some((p) => p.check.kind === 'esp');

  const uploadAll = () =>
    run('Uploading the firmware', async () => {
      for (const { file, check } of picked) {
        const name = check.target!.slice(1);
        setUpload({ name, sent: 0, total: file.size });
        await uploadFile(file, check.target!, (sent, total) => setUpload({ name, sent, total }));
      }
      setUpload(null);
      // Compare what arrived with what was sent.
      const root = await listDir('/');
      const wrong: string[] = [];
      for (const { file, check } of picked) {
        const name = check.target!.slice(1);
        const e = root.entries.find((x) => !x.isDir && x.name.toUpperCase() === name);
        if (!e) wrong.push(`${name} is not on the card.`);
        else if (e.size.toUpperCase() !== listedSize(file.size))
          wrong.push(`${name} is ${e.size} on the card instead of ${listedSize(file.size)} (${file.size} bytes).`);
      }
      if (wrong.length) throw new Error(wrong.join(' ') + ' Upload it again.');
      setStep('uploaded');
      notify('ok', 'Uploaded and checked. Restart the M4 to install.');
    }).finally(() => setUpload(null));

  const install = () =>
    run('Installing the firmware', async () => {
      setStep('installing');
      setPhase('Restarting the M4…');
      try {
        await control.m4Reset();
      } catch {
        /* the reset can cut off the answer */
      }
      if (hasEsp) {
        // The STM32 puts the ESP into its boot loader to flash it: the board
        // goes offline for a while, then comes back with the new firmware.
        setPhase('Waiting for the ESP to be flashed…');
        const gone = await waitForBoardGone(30000);
        setPhase(gone ? 'Flashing the ESP, this takes about a minute…' : 'Waiting for the board…');
        if (!(await waitForBoard(gone ? 240000 : 60000))) throw new Error("The board didn't come back. Power-cycle it and check report.txt on the card.");
      } else if (!(await waitForBoard(60000))) {
        throw new Error("The board didn't come back. Power-cycle it.");
      }
      // The board deletes both files during its start, installed or not. The
      // ESP may answer before the STM32 is through (it only restarts the
      // STM32), so look again until they are gone.
      setPhase('Checking the result…');
      const names = picked.map((p) => p.check.target!.slice(1));
      let left = names;
      for (const end = Date.now() + 45000; ; ) {
        await new Promise((r) => setTimeout(r, 3000));
        try {
          const root = await listDir('/');
          left = names.filter((n) => root.entries.some((x) => !x.isDir && x.name.toUpperCase() === n));
          if (!left.length) break;
        } catch {
          /* the STM32 is still starting */
        }
        if (Date.now() > end) break;
      }

      const lines: string[] = [];
      let ok = !left.length;
      for (const name of left)
        lines.push(`${name} is still on the card: the board didn't look at it during this start (the card was probably not ready). Restart the M4 again, or power-cycle it.`);
      const report = hasEsp ? await readReport() : undefined;
      if (hasEsp && report != null) {
        if (/CRC mismatch|failed/i.test(report)) ok = false;
        lines.push(/success/i.test(report) ? 'The ESP reports: programming success.' : 'The ESP report does not say success, see below.');
      }
      try {
        const s = await loadSettings();
        lines.push(`The board now reports version ${s.version}.`);
      } catch {
        /* not essential */
      }
      if (ok && !lines.length) lines.push('Installed.');
      setResult({ ok, lines, report });
      setStep('done');
      return true;
    }).then((done) => {
      setPhase('');
      // After an error the files are still uploaded: allow another restart.
      if (!done) setStep('uploaded');
    });

  return (
    <Card title="Firmware update" wide>
      <p class="muted small">
        Pick M4FIRM.BIN and/or ESPFIRM.BIN. They are checked here first (type, size and the CRC the board checks), uploaded to the root of
        the SD card and compared there. The M4 installs them when it restarts.
      </p>
      <div class="actions">
        <button class="btn ghost" disabled={!!busy} onClick={() => input.current?.click()}>Choose files…</button>
        <input ref={input} type="file" accept=".bin,.BIN" multiple hidden onChange={(e) => (pick(e.currentTarget.files), (e.currentTarget.value = ''))} />
        <button class="btn" disabled={!!busy || !fine || step === 'installing'} onClick={uploadAll}>Upload</button>
        <button class="btn warn" disabled={!!busy || step !== 'uploaded'} onClick={() => confirm('Restart the M4 now to install the firmware? The CPC restarts as well.') && install()}>
          Restart M4 to install
        </button>
      </div>

      {picked.length > 0 && (
        <table class="list">
          <thead>
            <tr><th>File</th><th>Type</th><th>Version</th><th class="num">Size</th><th>Check</th></tr>
          </thead>
          <tbody>
            {picked.map(({ file, check }) => (
              <tr key={file.name}>
                <td>{file.name}</td>
                <td>{check.kind ? label[check.kind] : '?'}</td>
                <td>{check.version ?? ''}</td>
                <td class="num">{formatSize(String(check.size))}</td>
                <td>{check.problems.length ? <span class="error">{check.problems.join(' ')}</span> : <span class="tag">OK → {check.target}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {upload && <Progress value={upload.total ? upload.sent / upload.total : 0} label={`${upload.name} · ${formatSize(String(upload.sent))} of ${formatSize(String(upload.total))}`} />}
      {phase && <p class="muted">{phase}</p>}
      {result && (
        <div class={result.ok ? 'result ok' : 'result bad'}>
          {result.lines.map((l) => <p key={l}>{l}</p>)}
          {result.report && <pre class="mono small">{result.report}</pre>}
        </div>
      )}
    </Card>
  );
}
