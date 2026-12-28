import { Fragment } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import {
  cdOnCpc, cgiPath, deletePath, downloadUrl, findStartFile, insideImage, listDir, loadDir, makeDir, openDirKey, parentDir, runFile, startCartridge, uploadFile,
  type DirEntry, type Listing,
} from '../api';
import { Card, Progress, formatSize, useUi } from '../ui';

interface Upload { name: string; sent: number; total: number; index: number; count: number }

export function Files() {
  const { run, busy, notify } = useUi();
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const show = async (p: Promise<Listing | undefined>) => {
    const l = await p;
    if (l) {
      setListing(l);
      setError(null);
    }
  };

  useEffect(() => {
    const wanted = sessionStorage.getItem(openDirKey);
    sessionStorage.removeItem(openDirKey);
    (wanted ? listDir(wanted) : loadDir()).then(setListing, (e) => setError(String(e)));
  }, []);

  const dir = listing?.dir ?? '/';
  const inImage = insideImage(dir);
  const open = (d: string) => show(run('Reading the folder', () => listDir(d)));
  const refresh = () => open(dir);

  const uploadAll = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length || upload) return;
    // Inside a disc image the files go to the image's folder, as in the old page.
    const target = inImage ? parentDir(dir) : dir;
    let ok = 0;
    for (const [i, f] of list.entries()) {
      setUpload({ name: f.name, sent: 0, total: f.size, index: i + 1, count: list.length });
      try {
        await uploadFile(f, target + f.name, (sent, total) =>
          setUpload({ name: f.name, sent, total, index: i + 1, count: list.length }),
        );
        ok++;
      } catch (e) {
        notify('error', `${f.name}: ${e instanceof Error ? e.message : e}`);
      }
    }
    setUpload(null);
    if (ok) notify('ok', ok === 1 ? `${list[0].name} uploaded.` : `${ok} files uploaded.`);
    await show(run('Reading the folder', () => listDir(target)));
  };

  const remove = (e: DirEntry) => {
    const what = e.isDir ? `the folder ${e.name}` : e.name;
    if (!confirm(`Delete ${what}?`)) return;
    show(run(`Deleting ${e.name}`, async () => (await deletePath(dir + e.name), listDir(dir)), `${e.name} deleted.`));
  };

  // Looks inside the image for its loader and runs it, like RUN"DISC on the CPC.
  const start = async (e: DirEntry) => {
    const image = dir + e.name + '/';
    const r = await run(`Starting ${e.name}`, async () => {
      const inner = await listDir(image);
      const file = findStartFile(inner.entries, e.name);
      if (file) await runFile(image + file.name);
      return { inner, file };
    });
    if (!r) return;
    if (r.file) {
      notify('ok', `${r.file.name.trim()} from ${e.name} started on the CPC.`);
    } else {
      setListing(r.inner);
      notify('info', `${e.name} has no clear start file. Pick one and press Run.`);
    }
  };

  // Flashes the .cpr into the M4's cartridge flash and boots it (|CTRUP and |CTR on the CPC).
  const startCart = (e: DirEntry) => {
    if (!confirm(`Flash ${e.name} as the cartridge and start it? The M4 restarts first, and the cartridge in its flash is replaced.`)) return;
    run(`Starting ${e.name}`, () => startCartridge(dir + e.name), `${e.name} is being flashed; the CPC starts it when done.`);
  };

  const mkdir = () => {
    const name = prompt('Name of the new folder')?.trim();
    if (!name) return;
    show(run('Creating the folder', async () => (await makeDir(dir + name), listDir(dir)), `${name} created.`));
  };

  const crumbs = cgiPath(dir).split('/').filter(Boolean);

  return (
    <Card
      title="Files"
      actions={
        <>
          <button class="btn ghost" onClick={refresh} disabled={!!busy}>Refresh</button>
          <button class="btn ghost" onClick={mkdir} disabled={!!busy || inImage}>New folder</button>
          <button class="btn ghost" onClick={() => run('CD on the CPC', () => cdOnCpc(dir), `The CPC's folder is now ${dir}.`)} disabled={!!busy}>
            CD on CPC
          </button>
          <button class="btn" onClick={() => fileInput.current?.click()} disabled={!!busy || !!upload}>Upload</button>
          <input ref={fileInput} type="file" multiple hidden onChange={(e) => (uploadAll(e.currentTarget.files ?? []), (e.currentTarget.value = ''))} />
        </>
      }
    >
      <nav class="crumbs" aria-label="Folder">
        <button class="crumb" onClick={() => open('/')} disabled={!!busy}>SD card</button>
        {crumbs.map((c, i) => (
          <Fragment key={i}>
            <span class="crumb-sep">/</span>
            <button class="crumb" onClick={() => open('/' + crumbs.slice(0, i + 1).join('/') + '/')} disabled={!!busy || i === crumbs.length - 1}>
              {c}
            </button>
          </Fragment>
        ))}
      </nav>

      {upload && (
        <Progress
          value={upload.total ? upload.sent / upload.total : 0}
          label={`${upload.count > 1 ? `${upload.index}/${upload.count} · ` : ''}${upload.name} · ${formatSize(String(upload.sent))} of ${formatSize(String(upload.total))}`}
        />
      )}

      <div
        class={dragging ? 'drop dragging' : 'drop'}
        onDragOver={(e) => (e.preventDefault(), setDragging(true))}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (e.dataTransfer?.files) uploadAll(e.dataTransfer.files);
        }}
      >
        {error && !listing && <p class="error">Couldn't read the file list: {error}</p>}
        {!listing && !error && <p class="muted">Loading…</p>}
        {listing && (
          <table class="list">
            <thead>
              <tr><th>Name</th><th class="num">Size</th><th class="act" aria-label="Actions" /></tr>
            </thead>
            <tbody>
              {dir !== '/' && (
                <tr>
                  <td colSpan={3}><button class="link" onClick={() => open(parentDir(dir))} disabled={!!busy}>↩ Up</button></td>
                </tr>
              )}
              {listing.entries.map((e) => (
                <tr key={e.name}>
                  <td>
                    {e.isDir || e.isImage ? (
                      <button class="link" onClick={() => open(dir + e.name + '/')} disabled={!!busy}>
                        <span class="icon" aria-hidden="true">{e.isDir ? '📁' : '💾'}</span>{e.name}
                      </button>
                    ) : inImage ? (
                      <span><span class="icon" aria-hidden="true">📄</span>{e.name}</span>
                    ) : (
                      <a href={downloadUrl(dir + e.name)} download={e.name}><span class="icon" aria-hidden="true">📄</span>{e.name}</a>
                    )}
                  </td>
                  <td class="num">{formatSize(e.size)}</td>
                  <td class="act">
                    {e.isImage && /\.dsk$/i.test(e.name) && (
                      <button class="btn small" disabled={!!busy} onClick={() => start(e)} title="Runs the disc's loader (DISC, a menu, or its only program)">
                        Start
                      </button>
                    )}
                    {e.isImage && /\.cpr$/i.test(e.name) && !inImage && (
                      <button class="btn small" disabled={!!busy} onClick={() => startCart(e)} title="Flashes the cartridge into the M4 and boots it (|CTRUP and |CTR)">
                        Start
                      </button>
                    )}
                    {!e.isDir && !e.isImage && (
                      <button class="btn small" disabled={!!busy} onClick={() => run(`Starting ${e.name}`, () => runFile(dir + e.name), `${e.name} started on the CPC.`)}>
                        Run
                      </button>
                    )}
                    <button class="btn small ghost danger" disabled={!!busy} onClick={() => remove(e)}>Delete</button>
                  </td>
                </tr>
              ))}
              {!listing.entries.length && (
                <tr><td colSpan={3} class="muted">This folder is empty.</td></tr>
              )}
            </tbody>
          </table>
        )}
        <p class="drop-hint">Drop files here to upload them to {inImage ? parentDir(dir) : dir}</p>
      </div>
    </Card>
  );
}
