import { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { AMBER, cream, mono, sans } from '../ui';
import { askThemeUpdate, readyUpdates, useThemeUpdates } from './ThemesPanel';
import type { ThemeFiles } from './ThemesPanel';
import { useStore } from '../store';
import { openThemeInstall } from './ThemeInstall';

                                                                                            
export function ThemeFilesBanner() {
    const [files, setFiles] = useState<ThemeFiles | null>(null);
    useEffect(() => {
        let alive = true;
        const read = () => api.get<ThemeFiles>('/api/themes/files').then((v) => { if (alive) setFiles(v); }).catch(() => undefined);
        void read();
        const timer = setInterval(read, 5000);
        return () => { alive = false; clearInterval(timer); };
    }, []);
    if (!files?.job || files.job.state !== 'running')
        return null;
    const theme = Object.keys(files.pending ?? {})[0] ?? '';
    return (<div style={{ flex: 'none', padding: '7px 26px', background: 'rgba(214,170,90,.12)', borderBottom: `1px solid ${cream(0.12)}`, font: `12px ${sans}`, color: AMBER, display: 'flex', gap: 14, alignItems: 'baseline' }}>
      <span>{t('themes.banner_running', { step: files.job.step, s: Math.round(files.job.seconds) })}</span>
      {theme && <button type="button" onClick={() => openThemeInstall(theme, true)} style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer', font: `600 10px ${mono}`, letterSpacing: '.16em', color: AMBER, textDecoration: 'underline' }}>{t('themes.banner_open')}</button>}
    </div>);
}

const LATER_KEY = 'castmaker.theme_update_later';

/** A theme whose publisher released a newer version: one line, UPDATE takes it to the install card. */
export function ThemeUpdateBanner() {
    const { meta } = useStore();
    const updates = useThemeUpdates();
    const [later, setLater] = useState(() => sessionStorage.getItem(LATER_KEY) ?? '');
    const [id, offered] = readyUpdates(updates)[0] ?? [];
    if (!id || !offered || later === `${id}:${offered.version}`)
        return null;
    const name = offered.label || meta?.categories?.[id]?.label || id;
    const link = { background: 'none', border: 'none', padding: 0, cursor: 'pointer', font: `600 10px ${mono}`, letterSpacing: '.16em', color: AMBER, textDecoration: 'underline' } as const;
    return (<div style={{ flex: 'none', padding: '7px 26px', background: 'rgba(214,170,90,.12)', borderBottom: `1px solid ${cream(0.12)}`, font: `700 12px ${sans}`, color: AMBER, display: 'flex', gap: 14, alignItems: 'baseline' }}>
      <span>{t('themes.update_banner', { label: name, version: offered.version ?? '' })}</span>
      <button type="button" onClick={() => askThemeUpdate(id)} style={link}>{t('themes.update')}</button>
      <button type="button" onClick={() => { const key = `${id}:${offered.version}`; sessionStorage.setItem(LATER_KEY, key); setLater(key); }} style={{ ...link, color: cream(0.6) }}>{t('themes.later')}</button>
    </div>);
}
