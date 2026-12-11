import { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { AMBER, CREAM, cream, mono, sans, serif } from '../ui';
import { dropBtn } from './ThemeDrop';
import type { ThemeFiles } from './ThemesPanel';

const OPEN_EVENT = 'castden:theme-install';
export const MACHINE_START = 'castmaker:machine-start';

export type InstallPhase = 'restarting' | 'restart_by_hand' | 'machine_starting';

interface Opened {
    id: string;
    started: boolean;
    phase?: InstallPhase;
}

export function openThemeInstall(id: string, started: boolean, phase?: InstallPhase): void {
    window.dispatchEvent(new CustomEvent(OPEN_EVENT, { detail: { id, started, phase } }));
}

export function startMachine(): void {
    window.dispatchEvent(new Event(MACHINE_START));
}

const STEPS = ['themes.step_room', 'themes.step_files', 'themes.step_load', 'themes.step_proof'];

                                                                                                                    
export function ThemeInstall() {
    const { meta, setCat, setPage } = useStore();
    const [open, setOpen] = useState<Opened | null>(null);
    const [files, setFiles] = useState<ThemeFiles | null>(null);
    const [retrying, setRetrying] = useState(false);
                                                                                     
    const [rates, setRates] = useState<number[]>([]);
    useEffect(() => {
        const show = (event: Event) => setOpen((event as CustomEvent<Opened>).detail);
        window.addEventListener(OPEN_EVENT, show);
        return () => window.removeEventListener(OPEN_EVENT, show);
    }, []);
    useEffect(() => {
        if (!open) return;
        let alive = true;
        setRates([]);
        const read = () => api.get<ThemeFiles>('/api/themes/files').then((v) => {
            if (!alive) return;
            setFiles(v);
            const mbps = v.job?.state === 'running' ? v.job.detail?.mbps : undefined;
            if (typeof mbps === 'number') setRates((now) => [...now, mbps].slice(-120));
        }).catch(() => undefined);
        void read();
        const timer = setInterval(read, 2000);
        return () => { alive = false; clearInterval(timer); };
    }, [open]);
    if (!open) return null;
    const vocab = meta?.categories?.[open.id];
    const label = vocab?.label ?? open.id;
    const job = files?.job ?? null;
    const waiting = files?.pending?.[open.id];
    const running = job?.state === 'running';
    const failed = job?.state === 'failed';
    const ready = !running && !failed && files !== null && !waiting;
    const phase = open.phase;
    const consented = waiting?.model_budget !== null && waiting?.model_budget !== undefined;
    const restarting = phase === 'restarting' || phase === 'restart_by_hand';
    const starting = phase === 'machine_starting' && !running && !failed && !!waiting;
    const stopped = !restarting && !starting && !running && !failed && !!waiting && !open.started;
    const done = ready ? STEPS.length : (job?.steps_done ?? 0);
    const detail = (running || failed) ? job?.detail ?? {} : {};
    const proof = job?.frames?.[open.id];
    const retry = async () => {
        setRetrying(true);
        try {
            const answer = await api.post<{ started: boolean }>('/api/themes/prepare', {});
            setOpen({ id: open.id, started: answer.started });
        }
        finally { setRetrying(false); }
    };
    const first = () => {
        setOpen(null);
        setCat(open.id);
        setPage('cards');
    };
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 85, background: 'rgba(6,5,4,.72)', display: 'grid', placeItems: 'center', padding: 24 }}>
      <div role="dialog" aria-label={t('themes.install_title', { label })} style={{ width: 'min(620px, 94vw)', background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10, padding: '26px 28px 24px', display: 'flex', flexDirection: 'column', gap: 22 }}>
        <div style={{ font: `13px ${mono}`, letterSpacing: '.2em', color: cream(0.62) }}>{t('themes.install_kicker')}</div>
        <div style={{ font: `italic 500 30px/1.2 ${serif}`, color: CREAM }}>
          {ready ? t('themes.ready_title', { label }) : t('themes.install_title', { label })}
        </div>
        <ol style={{ margin: 0, paddingLeft: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 8 }}>
          {STEPS.map((key, index) => {
            const state = index < done ? 'done' : (running && index === done) ? 'now' : (failed && index === done) ? 'failed' : 'later';
            return (<li key={key} style={{ display: 'flex', gap: 10, alignItems: 'baseline', font: `15px/1.5 ${sans}`, color: state === 'later' ? cream(0.62) : state === 'failed' ? '#E58C7A' : CREAM }}>
                <span style={{ font: `600 13px ${mono}`, minWidth: 22, color: state === 'done' ? AMBER : 'inherit' }}>{state === 'done' ? '✓' : `${index + 1}.`}</span>
                <span>{t(key)}</span>
              </li>);
        })}
        </ol>
        {(running || failed) && job && (<div style={{ display: 'flex', flexDirection: 'column', gap: 6, borderTop: `1px solid ${cream(0.1)}`, paddingTop: 12 }}>
            <div style={{ font: `14px/1.6 ${sans}`, color: cream(0.85) }}>{job.step}</div>
            {typeof detail.file === 'string' && (<div style={{ font: `13px ${mono}`, color: CREAM }}>
                {typeof detail.file_index === 'number' && typeof detail.file_count === 'number'
                                                                                                    
                    ? t('themes.file_of', { i: detail.file_index, n: detail.file_count, name: detail.file })
                    : detail.file}
              </div>)}
            {typeof detail.gb_done === 'number' && typeof detail.gb_total === 'number' && detail.gb_total > 0 && (<div aria-hidden style={{ height: 6, borderRadius: 3, background: cream(0.08), overflow: 'hidden' }}>
                <div style={{ height: '100%', width: `${Math.min(100, Math.max(2, (detail.gb_done / detail.gb_total) * 100))}%`, background: AMBER, transition: 'width 600ms ease' }}/>
              </div>)}
            {typeof detail.gb_done === 'number' && typeof detail.gb_total === 'number' && (<div style={{ font: `14px ${sans}`, color: cream(0.62), fontVariantNumeric: 'tabular-nums' }}>
                {t('themes.bytes', { done: detail.gb_done.toFixed(2), total: detail.gb_total.toFixed(2) })}
                {typeof detail.mbps === 'number' && ` · ${t('themes.rate', { mbps: detail.mbps, c: typeof detail.connections === 'number' ? detail.connections : 1 })}`}
              </div>)}
            {rates.length > 1 && <RateChart values={rates}/>}
            <div style={{ font: `13px ${mono}`, color: cream(0.62) }}>{t('themes.elapsed', { s: Math.round(job.seconds) })}</div>
          </div>)}
        {failed && job && <div role="alert" style={{ font: `14px/1.6 ${sans}`, color: '#E58C7A' }}>{job.error}</div>}
        {phase === 'restarting' && <p className="theme-restarting" style={{ margin: 0, font: `600 14px/1.6 ${sans}`, color: AMBER }}>{t('themes.restarting')}</p>}
        {phase === 'restart_by_hand' && <p role="alert" style={{ margin: 0, font: `14px/1.6 ${sans}`, color: '#E58C7A' }}>{t('themes.restart_by_hand')}</p>}
        {starting && waiting && (<div className="theme-starting" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <p style={{ margin: 0, font: `600 14px/1.6 ${sans}`, color: CREAM }}>{t('themes.machine_starting')}</p>
            <p style={{ margin: 0, font: `600 14px/1.6 ${sans}`, color: AMBER }}>{t('themes.first_install_short', { gb: waiting.gigabytes })}</p>
          </div>)}
        {stopped && waiting && <p style={{ margin: 0, font: `14px/1.6 ${sans}`, color: cream(0.85) }}>{consented ? t('themes.stopped', { gb: waiting.gigabytes }) : waiting.message}</p>}
        {ready && <p style={{ margin: 0, font: `14px/1.6 ${sans}`, color: cream(0.85) }}>{t('themes.ready_hint')}</p>}
        {ready && proof && proof.media_path && (<figure style={{ margin: 0, display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'center' }}>
            <img src={`/media/${proof.media_path}`} alt={t('themes.proof_alt', { label })} style={{ maxHeight: '38vh', maxWidth: '100%', borderRadius: 6, border: `1px solid ${cream(0.14)}` }}/>
            <figcaption style={{ font: `13px ${mono}`, color: cream(0.62) }}>{t('themes.proof_caption', { s: Math.round(proof.seconds ?? 0) })}</figcaption>
          </figure>)}
        {ready && proof?.skipped && <p style={{ margin: 0, font: `14px/1.6 ${sans}`, color: cream(0.62) }}>{t('themes.proof_skipped')}</p>}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <button type="button" onClick={() => setOpen(null)} style={dropBtn(false)}>{ready ? t('action.close') : t('themes.hide')}</button>
          {failed && <button type="button" disabled={retrying} onClick={() => void retry()} style={dropBtn(true)}>{t('themes.retry')}</button>}
          {stopped && consented && <button type="button" onClick={() => { startMachine(); setOpen({ ...open, phase: 'machine_starting' }); }} style={dropBtn(true)}>{t('themes.start_machine')}</button>}
          {ready && <button type="button" onClick={first} style={dropBtn(true)}>{t('themes.make_first', { noun: (vocab?.noun ?? '').toUpperCase() })}</button>}
        </div>
      </div>
    </div>);
}

                                                                                            
export function RateChart({ values }: { values: number[] }) {
    const width = 560;
    const height = 48;
    const top = Math.max(...values, 1);
    const step = width / Math.max(values.length - 1, 1);
    const y = (one: number) => height - 2 - (one / top) * (height - 6);
    const line = values.map((one, index) => `${index === 0 ? 'M' : 'L'} ${(index * step).toFixed(1)} ${y(one).toFixed(1)}`).join(' ');
    const last = values[values.length - 1] ?? 0;
    return (<svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={t('themes.rate_chart', { mbps: Math.round(last) })} style={{ width: '100%', height, display: 'block' }}>
      <path d={`${line} L ${width} ${height} L 0 ${height} Z`} fill={AMBER} opacity={0.12}/>
      <path d={line} fill="none" stroke={AMBER} strokeWidth={1.6} strokeLinejoin="round"/>
    </svg>);
}
