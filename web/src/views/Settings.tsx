import type { ComponentChildren } from 'preact';
import { useState } from 'preact/hooks';
import { cgi, type CgiResult, type Settings } from '../api';
import { Card, Field, Toggle, useUi } from '../ui';

const ipRe = /^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$/;

/** One form per CGI request, like the old page: each sends exactly its own parameters. */
function Form({ title, onSubmit, children, button = 'Save', note }: {
  title?: string; onSubmit: (data: Record<string, string>) => void; children: ComponentChildren; button?: string; note?: string;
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
        <button class="btn" disabled={!!busy}>{button}</button>
      </div>
    </form>
  );
}

export function SettingsView({ settings, onSaved }: { settings: Settings | null; onSaved: () => void }) {
  const { run, notify } = useUi();
  const [showPw, setShowPw] = useState(false);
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
            <input name="zone" value={s.zone} inputMode="numeric" size={4} />
          </Field>
        </Form>
        <Form onSubmit={(d) => save('NTP server', () => cgi('config', { ntp: d.ntp.trim().slice(0, 31) }), 'NTP server saved.')}>
          <Field label="NTP server"><input name="ntp" value={s.ntp} maxLength={31} autocomplete="off" /></Field>
        </Form>
        <Form onSubmit={(d) => d.navn.trim() ? save('Name', () => cgi('config', { navn: d.navn.trim() }), 'Name saved.') : bad('Enter a name.')}>
          <Field label="Device name" hint="Up to 14 characters; the board stores it in capitals.">
            <input name="navn" value={s.name} maxLength={14} autocomplete="off" />
          </Field>
        </Form>
      </Card>

      <Card title="Wi-Fi">
        <Form
          button="Save and restart"
          note="The M4 restarts to join the network."
          onSubmit={(d) => d.ssid.trim() ? save('Wi-Fi', () => cgi('config', { ssid: d.ssid, pw: d.pw.slice(0, 63) }), 'Wi-Fi saved.') : bad('Enter the network name.')}
        >
          <Field label="Network (SSID)"><input name="ssid" value={s.ssid} maxLength={32} autocomplete="off" /></Field>
          <Field label="Password">
            <span class="input-row">
              <input name="pw" type={showPw ? 'text' : 'password'} value={s.password} maxLength={63} autocomplete="off" />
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
          <Field label="IP address"><input name="ip" value={s.ip} inputMode="decimal" /></Field>
          <Field label="Subnet mask"><input name="nm" value={s.netmask} inputMode="decimal" /></Field>
          <Field label="Gateway"><input name="gw" value={s.gateway} inputMode="decimal" /></Field>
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
          <Field label="DNS 1"><input name="dns1" value={s.dns1} inputMode="decimal" /></Field>
          <Field label="DNS 2"><input name="dns2" value={s.dns2} inputMode="decimal" /></Field>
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
