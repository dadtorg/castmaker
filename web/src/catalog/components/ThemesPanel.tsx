import { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { AMBER, CREAM, cream, ghostBtn, mono, primaryBtn, sans } from '../ui';
import { openThemeInstall } from './ThemeInstall';

interface Inspected {
    id: string;
    version: string;
    digest: string;
    hosts: string[];
    gigabytes: number;
    installed: { digest: string; version: string } | null | undefined;
}

export interface ThemeFiles {
    pending: Record<string, { gigabytes: number; message: string }>;
    job: {
        state: string; step: string; seconds: number; error: string;
        steps_done?: number; steps_total?: number;
        detail?: { file?: string; file_index?: number; file_count?: number; gb_done?: number; gb_total?: number; mbps?: number; connections?: number; phase?: string };
        frames?: Record<string, { media_path: string; skipped: boolean; seconds?: number | null }>;
    } | null;
}

const field: React.CSSProperties = {
    width: '100%', background: '#161311', border: `1px solid ${cream(0.18)}`, borderRadius: 5,
    color: CREAM, font: `12px ${mono}`, padding: '8px 10px', boxSizing: 'border-box',
};

                                                                                                          
export function ThemesPanel() {
    const { meta, reloadMeta, flash } = useStore();
    const [path, setPath] = useState('');
    const [found, setFound] = useState<Inspected | null>(null);
    const [digest, setDigest] = useState('');
    const [hosts, setHosts] = useState<string[]>([]);
    const [budget, setBudget] = useState('3');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [files, setFiles] = useState<ThemeFiles | null>(null);
    useEffect(() => {
        let alive = true;
        const read = () => api.get<ThemeFiles>('/api/themes/files').then((v) => { if (alive) setFiles(v); }).catch(() => undefined);
        void read();
        const timer = setInterval(read, 5000);
        return () => { alive = false; clearInterval(timer); };
    }, []);
    const inspect = async () => {
        setBusy(true); setError(''); setFound(null);
        try {
            const seen = await api.post<Inspected>('/api/themes/inspect', { path });
            setFound(seen); setHosts([]); setDigest('');
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        }
        finally { setBusy(false); }
    };
    const install = async () => {
        if (!found) return;
        setBusy(true); setError('');
        try {
            const answer = await api.post<{ started?: boolean }>('/api/themes/install', { path, sha256: digest.trim(), accept_hosts: hosts, model_budget: Number(budget) || undefined });
            flash(t('themes.installed', { id: found.id }));
            openThemeInstall(found.id, answer.started === true);
            setFound(null); setPath(''); setDigest('');
            reloadMeta();
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        }
        finally { setBusy(false); }
    };
    const matches = found !== null && digest.trim().toLowerCase() === found.digest;
    const allHosts = found !== null && found.hosts.every((h) => hosts.includes(h));
    const themes = Object.entries(meta?.categories ?? {});
    return (<div style={{ display: 'flex', flexDirection: 'column', gap: 22, maxWidth: 760 }}>
      <section>
        <div style={{ font: `600 11px ${mono}`, letterSpacing: '.16em', color: cream(0.55), marginBottom: 10 }}>{t('themes.installed_title')}</div>
        {themes.map(([id, vocab]) => {
            const waiting = files?.pending?.[id];
            return (<div key={id} style={{ display: 'flex', gap: 14, alignItems: 'baseline', padding: '6px 0', borderTop: `1px solid ${cream(0.08)}` }}>
            <span style={{ font: `600 12px ${mono}`, color: CREAM, minWidth: 110 }}>{vocab.label}</span>
            <span style={{ font: `12px ${sans}`, color: waiting ? AMBER : cream(0.55) }}>
              {!waiting ? t('themes.files_ready')
                : files?.job?.state === 'running' ? t('themes.files_arriving', { gb: waiting.gigabytes })
                    : t('themes.files_waiting', { gb: waiting.gigabytes })}
            </span>
          </div>);
        })}
        {files?.job && files.job.state === 'running' && (<div style={{ marginTop: 10, font: `12px ${sans}`, color: AMBER }}>
            {t('themes.files_running', { step: files.job.step, s: Math.round(files.job.seconds) })}
          </div>)}
        {files?.job && files.job.state === 'failed' && (<div style={{ marginTop: 10, font: `12px ${sans}`, color: '#E58C7A' }}>{files.job.error}</div>)}
      </section>

      <section style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ font: `600 11px ${mono}`, letterSpacing: '.16em', color: cream(0.55) }}>{t('themes.add_title')}</div>
        <p style={{ margin: 0, font: `12.5px/1.6 ${sans}`, color: cream(0.6) }}>{t('themes.add_hint')}</p>
        <div style={{ display: 'flex', gap: 8 }}>
          <input value={path} onChange={(e) => setPath(e.target.value)} placeholder={t('themes.path_placeholder')} style={field}/>
          <button type="button" disabled={busy || !path.trim()} onClick={() => void inspect()} style={{ ...ghostBtn, opacity: busy || !path.trim() ? 0.4 : 1 }}>{t('themes.check')}</button>
        </div>
        {found && (<div style={{ display: 'flex', flexDirection: 'column', gap: 10, border: `1px solid ${cream(0.14)}`, borderRadius: 7, padding: 14 }}>
            <div style={{ font: `13px ${sans}`, color: CREAM }}>{t('themes.found', { id: found.id, version: found.version, gb: found.gigabytes })}</div>
            {found.installed && <div style={{ font: `12px ${sans}`, color: cream(0.55) }}>{t('themes.replaces', { version: found.installed.version })}</div>}
            <label style={{ display: 'flex', flexDirection: 'column', gap: 5, font: `12px ${sans}`, color: cream(0.7) }}>
              {t('themes.digest_label')}
              <input value={digest} onChange={(e) => setDigest(e.target.value)} placeholder={t('themes.digest_placeholder')} style={field}/>
              {digest.trim() !== '' && !matches && <span style={{ color: '#E58C7A' }}>{t('themes.digest_mismatch')}</span>}
            </label>
            {found.hosts.map((h) => (<label key={h} style={{ display: 'flex', gap: 8, alignItems: 'center', font: `12px ${sans}`, color: cream(0.75) }}>
                <input type="checkbox" checked={hosts.includes(h)} onChange={(e) => setHosts((now) => e.target.checked ? [...now, h] : now.filter((x) => x !== h))}/>
                {t('themes.allow_host', { host: h })}
              </label>))}
            <label style={{ display: 'flex', gap: 8, alignItems: 'center', font: `12px ${sans}`, color: cream(0.75) }}>
              {t('themes.budget_label')}
              <input value={budget} onChange={(e) => setBudget(e.target.value)} style={{ ...field, width: 80 }}/>
            </label>
            <p style={{ margin: 0, font: `12px/1.6 ${sans}`, color: cream(0.5) }}>{t('themes.after_install')}</p>
            <div>
              <button type="button" disabled={busy || !matches || !allHosts} onClick={() => void install()} style={{ ...primaryBtn, opacity: busy || !matches || !allHosts ? 0.4 : 1 }}>{t('themes.install')}</button>
            </div>
          </div>)}
        {error && <div style={{ font: `12px ${sans}`, color: '#E58C7A' }}>{error}</div>}
      </section>
    </div>);
}
