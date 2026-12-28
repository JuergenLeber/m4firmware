import { useEffect, useState } from 'preact/hooks';
import { cgiPath, control, m4Folder, openDirKey, type Settings } from '../api';
import { Card, useUi } from '../ui';

const openFiles = () => (location.hash = '#/files');
const openFolder = (dir: string) => {
  sessionStorage.setItem(openDirKey, dir);
  openFiles();
};

export function Overview({ settings, error, onReload }: { settings: Settings | null; error: string | null; onReload: () => void }) {
  const { run, busy } = useUi();
  const s = settings;
  const [dir, setDir] = useState<string | null | undefined>(undefined);
  const readFolder = () => {
    setDir(undefined);
    m4Folder().then(setDir);
  };
  useEffect(readFolder, []);
  // Refresh reads the settings and the M4 folder again.
  const reload = () => {
    onReload();
    readFolder();
  };
  return (
    <div class="grid">
      <Card title="Board" actions={<button class="btn ghost" onClick={reload} disabled={!!busy}>Refresh</button>}>
        {error && !s && <p class="error">Couldn't read the settings: {error}</p>}
        {!s && !error && <p class="muted">Loading…</p>}
        {s && (
          <dl class="facts">
            <dt>Name</dt><dd>{s.name}</dd>
            <dt>Firmware</dt><dd>{s.version}</dd>
            <dt>Time</dt><dd>{s.time || <span class="muted">not set yet (NTP)</span>}</dd>
            <dt>Wi-Fi</dt><dd>{s.ssid}</dd>
            <dt>Address</dt><dd>{s.ip} {s.dhcp ? <span class="tag">DHCP</span> : <span class="tag">static</span>}</dd>
            <dt>MAC</dt><dd class="mono">{s.mac}</dd>
          </dl>
        )}
      </Card>
      <Card title="Files">
        <dl class="facts">
          <dt>M4 folder</dt>
          <dd>
            {dir === undefined ? (
              <span class="muted">reading…</span>
            ) : dir === null ? (
              <span class="muted">unknown (needs firmware 3.0.1 or later)</span>
            ) : (
              <a
                href="#/files"
                class="mono"
                title="Open in Files"
                onClick={(e) => {
                  e.preventDefault();
                  openFolder(dir);
                }}
              >
                {cgiPath(dir) || '/'}
              </a>
            )}
          </dd>
        </dl>
      </Card>
      <Card title="Quick actions">
        <div class="actions">
          <button class="btn" onClick={openFiles}>Files</button>
          <button class="btn" disabled={!!busy} onClick={() => run('CPC reset', control.cpcReset, 'CPC reset.')}>Reset CPC</button>
          <button class="btn" disabled={!!busy} onClick={() => run('Pause', control.cpcPause, 'CPC paused or resumed.')}>Pause / resume CPC</button>
          <button
            class="btn warn"
            disabled={!!busy}
            onClick={() => confirm('Reset the M4 board? The CPC restarts as well.') && run('M4 reset', control.m4Reset, undefined, { restarts: true })}
          >
            Reset M4
          </button>
        </div>
        <p class="muted small">
          Files, ROMs and the file list are read from the SD card through the M4, which pauses the CPC for a moment.
          Apart from the small folder file above, this page only does that when you ask.
        </p>
      </Card>
    </div>
  );
}
