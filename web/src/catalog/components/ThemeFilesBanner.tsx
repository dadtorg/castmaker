import { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { AMBER, cream, mono, sans } from '../ui';
import type { ThemeFiles } from './ThemesPanel';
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
