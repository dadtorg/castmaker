import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { AMBER, CREAM, cream, ghostBtn, mono, primaryBtn, sans } from '../ui';
import { openThemeInstall, startMachine } from './ThemeInstall';
import { ThemeDrop, type DroppedTheme } from './ThemeDrop';

interface Inspected extends DroppedTheme {
    path: string;
}

export interface ThemeFiles {
    pending: Record<string, { gigabytes: number; message: string; model_budget?: number | null }>;
    job: {
        state: string; step: string; seconds: number; error: string;
        steps_done?: number; steps_total?: number;
        detail?: { file?: string; file_index?: number; file_count?: number; gb_done?: number; gb_total?: number; mbps?: number; connections?: number; phase?: string };
        frames?: Record<string, { media_path: string; skipped: boolean; seconds?: number | null }>;
    } | null;
}

interface Machine {
    hourly?: number;
    quote?: { hourly?: number | null } | null;
    disk?: { size_gb: number | null; monthly_usd: number | null } | null;
}

export const THEME_ZIP = 'castmaker:theme-zip';
export const OPEN_THEMES = 'castmaker:open-themes';
export const SETTINGS_TAB_KEY = 'castden.settings_tab';
const DOWNLOAD_MB_PER_S = 80;
const START_MINUTES = 4;
const DRIVE_PER_GB_MONTH = 0.07;
const MODEL_BUDGET = 50;
const RESTART_WAIT_MS = 120_000;

let held: File | null = null;
let wanted: string | null = null;

export const THEME_UPDATE = 'castmaker:theme-update';
const UPDATE_EVERY_MS = 3_600_000;

export interface ThemeUpdate {
    installed?: string;
    version?: string;
    label?: string;
    bytes?: number;
    available: boolean;
    trusted?: boolean;
    error?: string;
}

export function askThemeUpdate(id: string): void {
    wanted = id;
    localStorage.setItem(SETTINGS_TAB_KEY, 'themes');
    window.dispatchEvent(new Event(OPEN_THEMES));
    window.dispatchEvent(new Event(THEME_UPDATE));
}

export function readyUpdates(found: Record<string, ThemeUpdate>): [string, ThemeUpdate][] {
    return Object.entries(found).filter(([, u]) => u.available && u.trusted && !!u.version);
}

export function useThemeUpdates(): Record<string, ThemeUpdate> {
    const [found, setFound] = useState<Record<string, ThemeUpdate>>({});
    useEffect(() => {
        let alive = true;
        const read = () => api.get<{ themes: Record<string, ThemeUpdate> }>('/api/themes/updates')
            .then((v) => { if (alive) setFound(v.themes ?? {}); }).catch(() => undefined);
        void read();
        const timer = setInterval(read, UPDATE_EVERY_MS);
        return () => { alive = false; clearInterval(timer); };
    }, []);
    return found;
}

export function takeThemeZip(file: File): void {
    held = file;
    localStorage.setItem(SETTINGS_TAB_KEY, 'themes');
    window.dispatchEvent(new Event(OPEN_THEMES));
    window.dispatchEvent(new Event(THEME_ZIP));
}

export function isThemeZip(file: File | undefined | null): boolean {
    return !!file && /\.zip$/i.test(file.name);
}

export function firstInstall(gigabytes: number, hourly: number | null, perGbMonth: number): { minutes: number; cost: number | null; monthly: number } {
    const minutes = Math.max(1, Math.round(START_MINUTES + (gigabytes * 1000) / DOWNLOAD_MB_PER_S / 60));
    return {
        minutes,
        cost: hourly !== null && hourly > 0 ? (hourly * minutes) / 60 : null,
        monthly: gigabytes * perGbMonth,
    };
}

const dollars = (usd: number): string => (usd < 1 ? `${Math.max(1, Math.round(usd * 100))}¢` : `$${usd.toFixed(2)}`);

async function restartAndWait(): Promise<boolean> {
    const asked = await fetch('/api/studio/restart', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: 'restart' }),
    }).then((r) => r.ok ? r.json() as Promise<{ restarting: boolean }> : { restarting: false }).catch(() => ({ restarting: false }));
    if (!asked.restarting)
        return false;
    await new Promise((resolve) => setTimeout(resolve, 1500));
    const deadline = Date.now() + RESTART_WAIT_MS;
    while (Date.now() < deadline) {
        try {
            const status = await fetch('/api/studio/status', { credentials: 'same-origin', cache: 'no-store' });
            if (status.ok && (await status.json() as { running?: boolean }).running)
                return true;
        }
        catch {
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
    }
    return false;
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
    const [filesNow, setFilesNow] = useState(true);
    const [machine, setMachine] = useState<Machine | null>(null);
    const [busy, setBusy] = useState('');
    const [error, setError] = useState('');
    const [files, setFiles] = useState<ThemeFiles | null>(null);
    const picker = useRef<HTMLInputElement>(null);
    const updates = useThemeUpdates();
    useEffect(() => {
        let alive = true;
        const read = () => api.get<ThemeFiles>('/api/themes/files').then((v) => { if (alive) setFiles(v); }).catch(() => undefined);
        void read();
        const timer = setInterval(read, 5000);
        return () => { alive = false; clearInterval(timer); };
    }, []);
    const show = (seen: Inspected) => {
        setFound(seen);
        setHosts(seen.known ? seen.hosts : []);
        setDigest('');
        setFilesNow(true);
        void fetch('/api/setup/machine?quote=1', { credentials: 'same-origin' })
            .then((r) => r.ok ? r.json() as Promise<Machine> : null).then(setMachine).catch(() => setMachine(null));
    };
    const upload = async (file: File) => {
        setBusy('check'); setError(''); setFound(null);
        try {
            const response = await fetch('/api/studio/themes/upload', {
                method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/zip' }, body: file,
            });
            const answer = await response.json().catch(() => ({})) as Inspected & { detail?: unknown };
            if (!response.ok)
                throw new Error(typeof answer.detail === 'string' ? answer.detail : t('themes.zip_failed'));
            show(answer);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        }
        finally { setBusy(''); }
    };
    useEffect(() => {
        const take = () => {
            const file = held;
            held = null;
            if (file)
                void upload(file);
        };
        take();
        window.addEventListener(THEME_ZIP, take);
        return () => window.removeEventListener(THEME_ZIP, take);
    }, []);
    const update = async (id: string) => {
        setBusy(`update:${id}`); setError(''); setFound(null);
        try {
            show(await api.post<Inspected>('/api/themes/update', { id }));
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        }
        finally { setBusy(''); }
    };
    useEffect(() => {
        const take = () => {
            const id = wanted;
            wanted = null;
            if (id)
                void update(id);
        };
        take();
        window.addEventListener(THEME_UPDATE, take);
        return () => window.removeEventListener(THEME_UPDATE, take);
    }, []);
    const inspect = async () => {
        setBusy('check'); setError(''); setFound(null);
        try {
            show(await api.post<Inspected>('/api/themes/inspect', { path }));
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        }
        finally { setBusy(''); }
    };
    const install = async () => {
        if (!found) return;
        const id = found.id;
        setBusy('install'); setError('');
        try {
            const answer = await api.post<{ started?: boolean; restart_required?: boolean }>('/api/themes/install', {
                path: found.path, sha256: found.known ? '' : digest.trim(), accept_hosts: hosts,
                model_budget: filesNow ? MODEL_BUDGET : undefined,
            });
            setFound(null); setPath(''); setDigest('');
            if (answer.restart_required) {
                openThemeInstall(id, false, 'restarting');
                if (!await restartAndWait()) {
                    openThemeInstall(id, false, 'restart_by_hand');
                    return;
                }
            }
            reloadMeta();
            flash(t('themes.installed', { id }));
            if (!filesNow)
                return;
            const prepared = answer.started ? { started: true } : await api.post<{ started: boolean }>('/api/themes/prepare', {}).catch(() => ({ started: false }));
            if (!prepared.started)
                startMachine();
            openThemeInstall(id, true, prepared.started ? undefined : 'machine_starting');
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : String(cause));
        }
        finally { setBusy(''); }
    };
    const themes = Object.entries(meta?.categories ?? {});
    const hourly = machine?.quote?.hourly ?? machine?.hourly ?? null;
    const perGb = machine?.disk?.size_gb && machine.disk.monthly_usd ? machine.disk.monthly_usd / machine.disk.size_gb : DRIVE_PER_GB_MONTH;
    const plan = found ? firstInstall(found.adds_gigabytes ?? found.gigabytes, typeof hourly === 'number' ? hourly : null, perGb) : null;
    return (<div style={{ display: 'flex', flexDirection: 'column', gap: 22, maxWidth: 760 }}>
      <section>
        <div style={{ font: `600 11px ${mono}`, letterSpacing: '.16em', color: cream(0.55), marginBottom: 10 }}>{t('themes.installed_title')}</div>
        {themes.map(([id, vocab]) => {
            const waiting = files?.pending?.[id];
            const offered = updates[id]?.available && updates[id]?.trusted ? updates[id] : null;
            return (<div key={id} style={{ display: 'flex', gap: 14, alignItems: 'baseline', padding: '6px 0', borderTop: `1px solid ${cream(0.08)}` }}>
            <span style={{ font: `600 12px ${mono}`, color: CREAM, minWidth: 110 }}>{vocab.label}</span>
            <span style={{ font: `12px ${sans}`, color: waiting ? AMBER : cream(0.55) }}>
              {!waiting ? t('themes.files_ready')
                : files?.job?.state === 'running' ? t('themes.files_arriving', { gb: waiting.gigabytes })
                    : t('themes.files_waiting', { gb: waiting.gigabytes })}
            </span>
            {offered && (<span style={{ marginLeft: 'auto', display: 'flex', gap: 12, alignItems: 'baseline' }}>
                <span style={{ font: `700 12px ${sans}`, color: AMBER }}>{t('themes.update_ready', { version: offered.version ?? '' })}</span>
                <button type="button" disabled={busy !== ''} onClick={() => void update(id)} style={{ ...primaryBtn, opacity: busy !== '' ? 0.4 : 1 }}>
                  {busy === `update:${id}` ? t('themes.updating') : t('themes.update')}
                </button>
              </span>)}
          </div>);
        })}
        {files?.job && files.job.state === 'running' && (<div style={{ marginTop: 10, font: `12px ${sans}`, color: AMBER }}>
            {t('themes.files_running', { step: files.job.step, s: Math.round(files.job.seconds) })}
          </div>)}
        {files?.job && files.job.state === 'failed' && (<div style={{ marginTop: 10, font: `12px ${sans}`, color: '#E58C7A' }}>{files.job.error}</div>)}
      </section>

      <section style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ font: `600 11px ${mono}`, letterSpacing: '.16em', color: cream(0.55) }}>{t('themes.add_title')}</div>
        <p style={{ margin: 0, font: `12.5px/1.6 ${sans}`, color: cream(0.6) }}>{t('themes.drop_hint')}</p>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <input ref={picker} type="file" accept=".zip,application/zip" style={{ display: 'none' }} onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file && isThemeZip(file))
                void upload(file);
        }}/>
          <button type="button" disabled={busy !== ''} onClick={() => picker.current?.click()} style={{ ...primaryBtn, opacity: busy !== '' ? 0.4 : 1 }}>
            {busy === 'check' ? t('themes.checking') : t('themes.choose_zip')}
          </button>
        </div>
        <details>
          <summary style={{ font: `11px ${mono}`, letterSpacing: '.08em', color: cream(0.5), cursor: 'pointer' }}>{t('themes.from_folder')}</summary>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <input value={path} onChange={(e) => setPath(e.target.value)} placeholder={t('themes.path_placeholder')} style={field}/>
            <button type="button" disabled={busy !== '' || !path.trim()} onClick={() => void inspect()} style={{ ...ghostBtn, opacity: busy !== '' || !path.trim() ? 0.4 : 1 }}>{t('themes.check')}</button>
          </div>
        </details>
        {found && plan && (<ThemeDrop
            found={found}
            label={meta?.categories?.[found.id]?.label ?? found.id}
            digest={digest} onDigest={setDigest}
            hosts={hosts} onHosts={setHosts}
            cost={{ minutes: plan.minutes, cost: plan.cost !== null ? dollars(plan.cost) : null, monthly: dollars(plan.monthly), hourly: typeof hourly === 'number' ? dollars(hourly) : null }}
            busy={busy === 'install'}
            error={error}
            onInstall={() => void install()}
            onCancel={() => { setFound(null); setDigest(''); setError(''); }}/>)}
        {error && !found && <div role="alert" style={{ font: `12px ${sans}`, color: '#E58C7A' }}>{error}</div>}
      </section>
    </div>);
}
