import { render } from 'preact';
import { useCallback, useEffect, useState } from 'preact/hooks';
import './style.css';
import { loadSettings, type Settings } from './api';
import { UiProvider } from './ui';
import { Overview } from './views/Overview';
import { Files } from './views/Files';
import { Roms } from './views/Roms';
import { Control } from './views/Control';
import { SettingsView } from './views/Settings';

const tabs = [
  { id: 'overview', label: 'Overview' },
  { id: 'files', label: 'Files' },
  { id: 'roms', label: 'ROMs' },
  { id: 'control', label: 'Control' },
  { id: 'settings', label: 'Settings' },
] as const;
type Tab = (typeof tabs)[number]['id'];

function currentTab(): Tab {
  const h = location.hash.replace(/^#\/?/, '');
  return (tabs.find((t) => t.id === h)?.id ?? 'overview') as Tab;
}

function App() {
  const [tab, setTab] = useState<Tab>(currentTab);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [settingsError, setSettingsError] = useState<string | null>(null);
  // Bumped after an M4 restart, so the open view reloads its data.
  const [epoch, setEpoch] = useState(0);

  useEffect(() => {
    const onHash = () => setTab(currentTab());
    addEventListener('hashchange', onHash);
    return () => removeEventListener('hashchange', onHash);
  }, []);

  const reloadSettings = useCallback(async () => {
    try {
      setSettings(await loadSettings());
      setSettingsError(null);
    } catch (e) {
      setSettingsError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    reloadSettings();
  }, [epoch, reloadSettings]);

  const onRestarted = useCallback(() => setEpoch((e) => e + 1), []);

  return (
    <UiProvider onRestarted={onRestarted}>
      <header class="top">
        <div class="brand">
          <span class="logo">M4</span>
          <div>
            <div class="brand-name">{settings?.name || 'M4 Board'}</div>
            <div class="brand-sub">{settings ? `v${settings.version} · ${settings.ip || 'no IP'}` : 'connecting…'}</div>
          </div>
        </div>
        <nav class="tabs" aria-label="Sections">
          {tabs.map((t) => (
            <a key={t.id} href={`#/${t.id}`} class={t.id === tab ? 'tab active' : 'tab'} aria-current={t.id === tab ? 'page' : undefined}>
              {t.label}
            </a>
          ))}
        </nav>
      </header>
      <main class="main" key={epoch}>
        {tab === 'overview' && <Overview settings={settings} error={settingsError} onReload={reloadSettings} />}
        {tab === 'files' && <Files />}
        {tab === 'roms' && <Roms />}
        {tab === 'control' && <Control />}
        {tab === 'settings' && <SettingsView settings={settings} onSaved={reloadSettings} />}
      </main>
      <footer class="foot">
        <a href="/classic.shtml">Classic interface</a>
        <span>M4 Board firmware {settings?.version ?? ''}</span>
      </footer>
    </UiProvider>
  );
}

render(<App />, document.getElementById('app')!);
