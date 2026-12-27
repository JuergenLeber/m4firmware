import { control } from '../api';
import { Card, Field, useUi } from '../ui';
import { Firmware } from './Firmware';

export function Control() {
  const { run, busy } = useUi();

  const textAction = (label: string, button: string, placeholder: string, action: (v: string) => ReturnType<typeof control.run>, done: (v: string) => string) => (
    <form
      class="inline"
      onSubmit={(e) => {
        e.preventDefault();
        const v = (new FormData(e.currentTarget).get('v') as string).trim();
        if (v) run(button, () => action(v), done(v));
      }}
    >
      <Field label={label}>
        <span class="input-row">
          <input name="v" placeholder={placeholder} autocomplete="off" />
          <button class="btn" disabled={!!busy}>{button}</button>
        </span>
      </Field>
    </form>
  );

  return (
    <div class="grid">
      <Card title="CPC">
        <div class="actions">
          <button class="btn" disabled={!!busy} onClick={() => run('CPC reset', control.cpcReset, 'CPC reset.')}>Reset CPC</button>
          <button class="btn" disabled={!!busy} onClick={() => run('Pause', control.cpcPause, 'CPC paused or resumed.')}>Pause / resume</button>
          <button class="btn" disabled={!!busy} onClick={() => run('Hack menu', control.hackMenu, 'Hack menu opened on the CPC.')}>Hack menu (NMI)</button>
          <button class="btn" disabled={!!busy} onClick={() => run('Cartridge', control.startCart, 'Cartridge started.')}>Start cartridge</button>
        </div>
        {textAction('Run a file on the CPC', 'Run', 'GAME.BAS', control.run, (v) => `${v} started.`)}
        {textAction("Change the CPC's folder", 'CD', '/GAMES', control.cd, (v) => `The CPC's folder is now ${v}.`)}
      </Card>
      <Card title="M4 board">
        <p class="muted">Restarts the M4 and the CPC. Uploaded ROMs are flashed during the start.</p>
        <div class="actions">
          <button
            class="btn warn"
            disabled={!!busy}
            onClick={() => confirm('Reset the M4 board? The CPC restarts as well.') && run('M4 reset', control.m4Reset, undefined, { restarts: true })}
          >
            Reset M4
          </button>
        </div>
      </Card>
      <Firmware />
    </div>
  );
}
