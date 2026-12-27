import { useEffect, useRef, useState } from 'preact/hooks';
import { control, loadRoms, removeRom, setRomOption, uploadRom, type RomConfig } from '../api';
import { Card, Field, Progress, Toggle, formatSize, useUi } from '../ui';

const CARTRIDGE = 48;

export function Roms() {
  const { run, busy, notify } = useUi();
  const [cfg, setCfg] = useState<RomConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false); // uploaded ROMs wait for the next M4 start
  const [upload, setUpload] = useState<{ slot: number; name: string; sent: number; total: number } | null>(null);
  const [target, setTarget] = useState<number | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const reload = () =>
    run('Reading the ROMs', loadRoms).then((c) => {
      if (c) {
        setCfg(c);
        setError(null);
      } else setError('no answer');
    });

  useEffect(() => {
    reload();
  }, []);

  const apply = async (p: Promise<RomConfig | undefined>) => {
    const c = await p;
    if (c) setCfg(c);
  };

  const setOption = (option: Parameters<typeof setRomOption>[0], value: boolean | string, done: string) =>
    apply(run('Saving', () => setRomOption(option, value), done));

  const chooseFile = (slot: number) => {
    setTarget(slot);
    fileInput.current?.click();
  };

  const onFile = async (file: File | undefined) => {
    if (target === null || !file) return;
    const slot = target;
    let name = '';
    if (slot !== CARTRIDGE) {
      name = (prompt(`Name for slot ${slot}`, file.name.replace(/\.[^.]*$/, '')) ?? '').trim();
      if (!name) return;
      name = name.slice(0, 31);
    }
    setUpload({ slot, name: file.name, sent: 0, total: file.size });
    try {
      const c = await uploadRom(file, slot, name, (sent, total) => setUpload({ slot, name: file.name, sent, total }));
      setCfg(c);
      if (slot === CARTRIDGE) notify('ok', `${file.name} saved as the cartridge image.`);
      else if (file.size > 0x4080) notify('info', `${file.name} is larger than a 16 KB ROM, so it was saved as a file on the SD card instead.`);
      else {
        notify('ok', `${file.name} uploaded to slot ${slot}.`);
        setPending(true);
      }
    } catch (e) {
      notify('error', `Upload failed: ${e instanceof Error ? e.message : e}`);
    } finally {
      setUpload(null);
    }
  };

  const remove = (slot: number) => {
    if (!cfg || !confirm(`Remove "${cfg.slots[slot]}" from slot ${slot}?`)) return;
    apply(run('Removing', () => removeRom(slot), `Slot ${slot} removed.`).then((c) => (c && setPending(true), c)));
  };

  const numberField = (label: string, value: string, option: 'm4' | 'm4rb' | 'lwsl', hint?: string) => (
    <form
      class="inline"
      onSubmit={(e) => {
        e.preventDefault();
        const v = (new FormData(e.currentTarget).get('v') as string).trim();
        if (!/^\d+$/.test(v) || Number(v) > 31) return notify('error', `${label}: enter a slot from 0 to 31.`);
        setOption(option, v, `${label} set to ${v}.`);
      }}
    >
      <Field label={label} hint={hint}>
        <span class="input-row">
          <input name="v" inputMode="numeric" value={value} key={value} size={4} />
          <button class="btn small" disabled={!!busy}>Set</button>
        </span>
      </Field>
    </form>
  );

  return (
    <div class="grid">
      <input ref={fileInput} type="file" hidden onChange={(e) => (onFile(e.currentTarget.files?.[0]), (e.currentTarget.value = ''))} />
      {pending && (
        <div class="banner">
          <span>New or removed ROMs take effect at the next M4 start.</span>
          <button class="btn small" disabled={!!busy} onClick={() => run('M4 reset', control.m4Reset, undefined, { restarts: true })}>
            Restart M4 now
          </button>
        </div>
      )}
      <Card title="M4 ROM" actions={<button class="btn ghost" onClick={reload} disabled={!!busy}>Refresh</button>}>
        {error && !cfg && <p class="error">Couldn't read the ROM settings: {error}</p>}
        {!cfg && !error && <p class="muted">Loading…</p>}
        {cfg && (
          <div class="form">
            <Toggle label="M4 ROM enabled" checked={cfg.m4Enabled} disabled={!!busy} onChange={(v) => setOption('m4en', v, v ? 'M4 ROM enabled.' : 'M4 ROM disabled.')} />
            {numberField('M4 ROM number', cfg.m4Slot, 'm4', 'The upper ROM number the M4 ROM uses')}
            {numberField('Rom board start', cfg.romboardStart, 'm4rb')}
            <Toggle label="Lower ROM enabled" checked={cfg.lowerEnabled} disabled={!!busy} onChange={(v) => setOption('lwen', v, v ? 'Lower ROM enabled.' : 'Lower ROM disabled.')} />
            {numberField('Lower ROM slot', cfg.lowerSlot, 'lwsl')}
            <Toggle label="Use only 16 slots" checked={cfg.only16} disabled={!!busy} onChange={(v) => setOption('rs16', v, v ? 'Using 16 slots.' : 'Using 32 slots.')} />
          </div>
        )}
      </Card>

      <Card title="Cartridge" actions={<button class="btn small" disabled={!!busy || !!upload} onClick={() => chooseFile(CARTRIDGE)}>Upload</button>}>
        <p class="muted">A 256 KB or 512 KB cartridge image, saved as <span class="mono">CARTIMG.BIN</span>. Start it from Control.</p>
      </Card>

      {upload && (
        <Progress
          value={upload.total ? upload.sent / upload.total : 0}
          label={`${upload.slot === CARTRIDGE ? 'Cartridge' : `Slot ${upload.slot}`} · ${upload.name} · ${formatSize(String(upload.sent))} of ${formatSize(String(upload.total))}`}
        />
      )}

      {cfg && (
        <Card title="ROM slots" actions={<span class="muted small">{cfg.slots.filter(Boolean).length} of {cfg.only16 ? 16 : 32} used</span>}>
          <ol class="slots">
            {cfg.slots.slice(0, cfg.only16 ? 16 : 32).map((name, slot) => (
              <li key={slot} class={name ? 'slot used' : 'slot'}>
                <span class="slot-no">{slot}</span>
                <span class="slot-name">{name || <span class="muted">empty</span>}</span>
                <span class="slot-act">
                  <button class="btn small ghost" disabled={!!busy || !!upload} onClick={() => chooseFile(slot)}>{name ? 'Replace' : 'Upload'}</button>
                  {name && <button class="btn small ghost danger" disabled={!!busy || !!upload} onClick={() => remove(slot)}>Remove</button>}
                </span>
              </li>
            ))}
          </ol>
        </Card>
      )}
    </div>
  );
}
