// Small shared pieces: notifications, the restart overlay, buttons, cards.
import { createContext } from 'preact';
import type { ComponentChildren } from 'preact';
import { useCallback, useContext, useState } from 'preact/hooks';
import { waitForBoard, type CgiResult } from './api';

type Kind = 'ok' | 'error' | 'info';
interface Note { id: number; kind: Kind; text: string }

interface Ui {
  notify: (kind: Kind, text: string) => void;
  /** Runs an action, reports errors, and waits for the board if it restarts. */
  run: <T>(what: string, action: () => Promise<T>, done?: string, opts?: { restarts?: boolean }) => Promise<T | undefined>;
  busy: string | null;
}

const UiContext = createContext<Ui>(null as unknown as Ui);
export const useUi = () => useContext(UiContext);

let nextId = 1;

export function UiProvider({ children, onRestarted }: { children: ComponentChildren; onRestarted: () => void }) {
  const [notes, setNotes] = useState<Note[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [restart, setRestart] = useState<'waiting' | 'lost' | null>(null);

  const notify = useCallback((kind: Kind, text: string) => {
    const id = nextId++;
    setNotes((n) => [...n, { id, kind, text }]);
    setTimeout(() => setNotes((n) => n.filter((x) => x.id !== id)), kind === 'error' ? 8000 : 4000);
  }, []);

  const waitRestart = useCallback(async () => {
    setRestart('waiting');
    if (await waitForBoard()) {
      setRestart(null);
      notify('ok', 'The M4 is back.');
      onRestarted();
    } else {
      setRestart('lost');
    }
  }, [notify, onRestarted]);

  const run = useCallback(
    async <T,>(what: string, action: () => Promise<T>, done?: string, opts?: { restarts?: boolean }) => {
      setBusy(what);
      try {
        let result: T | undefined;
        try {
          result = await action();
        } catch (e) {
          // A reset can cut off the board's answer: that's expected then.
          if (!opts?.restarts) throw e;
        }
        if (opts?.restarts || (result as CgiResult | undefined)?.restarting) {
          setBusy(null);
          await waitRestart();
        } else if (done) {
          notify('ok', done);
        }
        return result;
      } catch (e) {
        notify('error', `${what} failed: ${e instanceof Error ? e.message : e}`);
        return undefined;
      } finally {
        setBusy(null);
      }
    },
    [notify, waitRestart],
  );

  return (
    <UiContext.Provider value={{ notify, run, busy }}>
      {children}
      <div class="notes" aria-live="polite">
        {notes.map((n) => (
          <div key={n.id} class={`note note-${n.kind}`}>{n.text}</div>
        ))}
      </div>
      {busy && <div class="busy" role="status"><span class="spinner" />{busy}…</div>}
      {restart && (
        <div class="overlay">
          <div class="overlay-box">
            {restart === 'waiting' ? (
              <>
                <span class="spinner big" />
                <h2>The M4 is restarting</h2>
                <p>This page reconnects as soon as the board answers again.</p>
              </>
            ) : (
              <>
                <h2>The M4 doesn't answer</h2>
                <p>
                  If its address changed (new Wi-Fi network or IP settings), open it by its new address or by
                  its name.
                </p>
                <button class="btn" onClick={waitRestart}>Try again</button>
              </>
            )}
          </div>
        </div>
      )}
    </UiContext.Provider>
  );
}

export function Card({ title, children, actions, wide }: { title: string; children: ComponentChildren; actions?: ComponentChildren; wide?: boolean }) {
  return (
    <section class={wide ? 'card wide' : 'card'}>
      <header class="card-head">
        <h2>{title}</h2>
        {actions && <div class="card-actions">{actions}</div>}
      </header>
      <div class="card-body">{children}</div>
    </section>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ComponentChildren }) {
  return (
    <label class="field">
      <span class="field-label">{label}</span>
      {children}
      {hint && <span class="field-hint">{hint}</span>}
    </label>
  );
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <label class="toggle">
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.currentTarget.checked)} />
      <span class="toggle-track" aria-hidden="true"><span class="toggle-thumb" /></span>
      <span>{label}</span>
    </label>
  );
}

export function Progress({ value, label }: { value: number; label: string }) {
  return (
    <div class="progress" role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div class="progress-bar" style={{ width: `${Math.round(value * 100)}%` }} />
      <span class="progress-label">{label}</span>
    </div>
  );
}

export function formatSize(size: string): string {
  const n = Number(size);
  if (!Number.isFinite(n) || size === '') return size;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
