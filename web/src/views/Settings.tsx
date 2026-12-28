import type { ComponentChildren } from 'preact';
import { useEffect, useState } from 'preact/hooks';
import { cgi, clearWebLogin, getWebLogin, setWebLogin, webLoginProblem, type CgiResult, type Settings, type WebLogin } from '../api';
import { Card, Field, Toggle, useUi } from '../ui';

const ipRe = /^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$/;

/** One form per CGI request, like the old page: each sends exactly its own parameters. */
function Form({ title, onSubmit, children, button = 'Save', note, extra }: {
  title?: string; onSubmit: (data: Record<string, string>) => void; children: ComponentChildren; button?: string; note?: string;
  /** More buttons, left of the submit button. */
  extra?: ComponentChildren;
}) {
  const { busy } = useUi();
  return (
    <form
      class="form"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>);
      }}
    >
      {title && <h3>{title}</h3>}
      {children}
      <div class="form-foot">
        {note && <span class="muted small">{note}</span>}
        {extra}
        <button class="btn" disabled={!!busy}>{button}</button>
      </div>
    </form>
  );
}

export function SettingsView({ settings, onSaved }: { settings: Settings | null; onSaved: () => void }) {
  const { run, notify, busy } = useUi();
  const [showPw, setShowPw] = useState(false);
  const [showWebPw, setShowWebPw] = useState(false);
  const [login, setLogin] = useState<WebLogin | 'loading' | 'error'>('loading');
  const loadLogin = () => getWebLogin().then(setLogin, () => setLogin('error'));
  useEffect(() => void loadLogin(), []);
  const s = settings;
  if (!s) return <p class="muted">Loading…</p>;

  const save = async (what: string, action: () => Promise<CgiResult>, done: string) => {
    const r = await run(what, action, done);
    if (r && !r.restarting) onSaved();
  };
  const bad = (msg: string) => (notify('error', msg), false);

  return (
    <div class="grid" key={JSON.stringify(s)}>
      <Card title="General">
        <dl class="facts">
          <dt>Time</dt><dd>{s.time || <span class="muted">not set yet</span>}</dd>
        </dl>
        <Form onSubmit={(d) => /^-?\d{1,2}$/.test(d.zone.trim()) ? save('Time zone', () => cgi('config', { zone: d.zone.trim() }), 'Time zone saved.') : bad('Time zone: whole hours, for example 1 or -5.')}>
          <Field label="Time zone" hint="Hours from UTC. EU summer time is added automatically.">
            <input name="zone" defaultValue={s.zone} inputMode="numeric" size={4} />
          </Field>
        </Form>
        <Form onSubmit={(d) => save('NTP server', () => cgi('config', { ntp: d.ntp.trim().slice(0, 31) }), 'NTP server saved.')}>
          <Field label="NTP server"><input name="ntp" defaultValue={s.ntp} maxLength={31} autocomplete="off" /></Field>
        </Form>
        <Form onSubmit={(d) => d.navn.trim() ? save('Name', () => cgi('config', { navn: d.navn.trim() }), 'Name saved.') : bad('Enter a name.')}>
          <Field label="Device name" hint="Up to 14 characters; the board stores it in capitals.">
            <input name="navn" defaultValue={s.name} maxLength={14} autocomplete="off" />
          </Field>
        </Form>
      </Card>

      <Card title="Wi-Fi">
        <Form
          button="Save and restart"
          note="The M4 restarts to join the network."
          onSubmit={(d) => d.ssid.trim() ? save('Wi-Fi', () => cgi('config', { ssid: d.ssid, pw: d.pw.slice(0, 63) }), 'Wi-Fi saved.') : bad('Enter the network name.')}
        >
          <Field label="Network (SSID)"><input name="ssid" defaultValue={s.ssid} maxLength={32} autocomplete="off" /></Field>
          <Field label="Password">
            <span class="input-row">
              <input name="pw" type={showPw ? 'text' : 'password'} defaultValue={s.password} maxLength={63} autocomplete="off" />
              <button type="button" class="btn small ghost" onClick={() => setShowPw(!showPw)}>{showPw ? 'Hide' : 'Show'}</button>
            </span>
          </Field>
        </Form>
      </Card>

      <Card title="Network">
        <Toggle
          label="Use DHCP"
          checked={s.dhcp}
          onChange={(v) => save('DHCP', () => cgi('checkbox', v ? { dhcp: 'on' } : {}), v ? 'DHCP on.' : 'DHCP off.')}
        />
        <Form
          title="Address"
          button="Save and restart"
          note={s.dhcp ? 'Shows the current DHCP lease. Turn DHCP off to use these.' : undefined}
          onSubmit={(d) =>
            [d.ip, d.nm, d.gw].every((x) => ipRe.test(x.trim()))
              ? save('Address', () => cgi('config', { ip: d.ip.trim(), nm: d.nm.trim(), gw: d.gw.trim() }), 'Address saved.')
              : bad('Enter IP, subnet and gateway as four numbers, like 192.168.1.50.')
          }
        >
          <Field label="IP address"><input name="ip" defaultValue={s.ip} inputMode="decimal" /></Field>
          <Field label="Subnet mask"><input name="nm" defaultValue={s.netmask} inputMode="decimal" /></Field>
          <Field label="Gateway"><input name="gw" defaultValue={s.gateway} inputMode="decimal" /></Field>
        </Form>
        <Form
          title="DNS"
          button="Save and restart"
          onSubmit={(d) =>
            [d.dns1, d.dns2].every((x) => ipRe.test(x.trim()))
              ? save('DNS', () => cgi('config', { dns1: d.dns1.trim(), dns2: d.dns2.trim() }), 'DNS saved.')
              : bad('Enter both DNS servers as four numbers.')
          }
        >
          <Field label="DNS 1"><input name="dns1" defaultValue={s.dns1} inputMode="decimal" /></Field>
          <Field label="DNS 2"><input name="dns2" defaultValue={s.dns2} inputMode="decimal" /></Field>
        </Form>
      </Card>

      <Card title="Web login">
        <dl class="facts">
          <dt>Status</dt>
          <dd>
            {login === 'loading' ? <span class="muted">Loading…</span>
              : login === 'error' ? <span class="muted">unknown (couldn't read /m4/webauth.txt)</span>
              : login.on ? (login.user ? <>On, user <b>{login.user}</b></> : 'On')
              : 'Off: anyone on your network can use this page.'}
          </dd>
        </dl>
        <p class="muted small">Forgot the login? Delete /m4/webauth.txt on the SD card.</p>
        <Form
          button="Save login"
          note="Your browser then asks for it."
          extra={
            <button
              type="button"
              class="btn ghost"
              disabled={!!busy || (typeof login === 'object' && !login.on)}
              onClick={async () => { if (await run('Web login', clearWebLogin, 'Web login off.')) loadLogin(); }}
            >
              Turn off
            </button>
          }
          onSubmit={async (d) => {
            const problem = webLoginProblem(d.wuser, d.wpw);
            if (problem) return bad(problem);
            if (await run('Web login', () => setWebLogin(d.wuser, d.wpw).then(() => true), 'Web login saved.')) location.reload();
          }}
        >
          <Field label="User">
            <input name="wuser" key={typeof login === 'object' ? login.user : ''} defaultValue={typeof login === 'object' ? login.user : ''} maxLength={62} autocomplete="off" />
          </Field>
          <Field label="Password">
            <span class="input-row">
              <input name="wpw" type={showWebPw ? 'text' : 'password'} maxLength={62} autocomplete="new-password" placeholder={typeof login === 'object' && login.on ? 'new password' : ''} />
              <button type="button" class="btn small ghost" onClick={() => setShowWebPw(!showWebPw)}>{showWebPw ? 'Hide' : 'Show'}</button>
            </span>
          </Field>
        </Form>
      </Card>

      <Card title="System">
        <dl class="facts">
          <dt>Firmware</dt><dd>{s.version}</dd>
          <dt>MAC address</dt><dd class="mono">{s.mac}</dd>
        </dl>
      </Card>
    </div>
  );
}
