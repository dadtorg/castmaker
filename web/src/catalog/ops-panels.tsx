import React, { useContext, useEffect, useState } from 'react';
import { SetupContext } from './integration';
import { useStore } from './store';
import { t } from './i18n';
import { AMBER, CREAM, amberBox, cream, disabledBtn, ghostBtn, mono, primaryBtn, sans, serif } from './ui';
import {
    checkRecipes, fetchPerformanceReport, fetchPodStatus,
    fetchRenderingStatus, fetchStalePlates, listBackups, makeBackup,
    resetPerformanceReport, restoreBackup, rewriteStalePlates, stopPod, verifyBackup,
} from './ops';
import type {
    BackupManifest, PerformanceReport, PodStatus, RenderingStatus, StalePlatesPlan,
} from './ops';

const label: React.CSSProperties = { font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) };
const sectionTitle: React.CSSProperties = { font: `500 18px ${serif}`, color: CREAM, marginBottom: 10 };
const lead: React.CSSProperties = { font: `13px/1.6 ${sans}`, color: cream(0.55), maxWidth: '70ch', marginBottom: 16 };
const num = (n: number | null | undefined) => (n ?? 0).toLocaleString();
const bytes = (n: number | null | undefined) => {
    const v = n ?? 0;
    if (v < 1024) return `${v} B`;
    const units = ['KB', 'MB', 'GB', 'TB'];
    let value = v;
    let i = -1;
    do { value /= 1024; i++; } while (value >= 1024 && i < units.length - 1);
    return `${value.toFixed(1)} ${units[i]}`;
};

function Stat({ k, v, alarm }: { k: string; v: React.ReactNode; alarm?: boolean }) {
    return (<div style={{ border: `1px solid ${cream(0.12)}`, borderRadius: 6, padding: '11px 13px' }}>
      <div style={label}>{k}</div>
      <div style={{ font: `600 20px ${mono}`, color: alarm ? '#E0857B' : CREAM, marginTop: 8, wordBreak: 'break-all' }}>{v}</div>
    </div>);
}

function StatGrid({ children }: { children: React.ReactNode }) {
    return <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 12, marginBottom: 18 }}>{children}</div>;
}

function Note({ text }: { text: string }) {
    return <div style={{ ...amberBox, marginBottom: 14 }}>{text}</div>;
}

                                                                              
                  
                                                                              

export function RenderingPanel() {
    const [status, setStatus] = useState<RenderingStatus | null>(null);
    const [error, setError] = useState('');
    const [checking, setChecking] = useState(false);
    const [checked, setChecked] = useState<{ ready: boolean; problems: string[] } | null>(null);
    const load = () => {
        setError('');
        fetchRenderingStatus().then(setStatus).catch(() => setError(t('ops.rendering.unavailable')));
    };
    useEffect(load, []);
    const runCheck = () => {
        setChecking(true);
        setError('');
        checkRecipes().then(setChecked).catch((e) => {
            setChecked(null);
            setError(e instanceof Error && e.message ? e.message : t('ops.rendering.unavailable'));
        }).finally(() => setChecking(false));
    };
    return <div style={{ maxWidth: 820 }}>
      <div style={sectionTitle}>{t('ops.rendering.title')}</div>
      <p style={lead}>{t('ops.rendering.lead')}</p>
      {error && <Note text={error} />}
      {!status ? <div style={{ font: `italic 14px ${serif}`, color: cream(0.4) }}>{t('settings.loading')}</div> : <>
        <div role="status" style={{ font: `11px/1.8 ${mono}`, color: status.reachable ? cream(0.65) : AMBER,
            padding: '14px 0', borderTop: `1px solid ${cream(0.14)}`, borderBottom: `1px solid ${cream(0.14)}`, marginBottom: 16 }}>
          {status.message}
        </div>
        <StatGrid>
          <Stat k={t('ops.rendering.gpu')} v={status.gpu?.name || '—'} />
          <Stat k={t('ops.rendering.vram_free')} v={status.gpu ? bytes(status.gpu.vram_free_bytes) : '—'} />
          <Stat k={t('ops.rendering.queue_running')} v={status.queue ? num(status.queue.running) : '—'} />
          <Stat k={t('ops.rendering.queue_pending')} v={status.queue ? num(status.queue.pending) : '—'} />
        </StatGrid>
        <div style={{ ...label, marginBottom: 8 }}>{t('ops.rendering.jobs_by_lane')}</div>
        <StatGrid>
          {Object.entries(status.jobs).flatMap(([lane, states]) =>
            Object.entries(states).map(([state, n]) => (
              <Stat key={`${lane}:${state}`} k={`${lane} · ${state}`} v={num(n)} />
            )))}
        </StatGrid>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
          <button type="button" style={ghostBtn} onClick={load}>{t('action.refresh')}</button>
          <button type="button" style={checking ? disabledBtn : primaryBtn} disabled={checking} onClick={runCheck}>
            {checking ? t('ops.rendering.checking') : t('ops.rendering.check_recipes')}
          </button>
        </div>
        {checked && (checked.ready
          ? <div style={{ font: `12px ${mono}`, color: '#8FBF8A' }}>{t('ops.rendering.recipes_ready')}</div>
          : <Note text={t('ops.rendering.recipes_needs', { detail: checked.problems.join('; ') })} />)}
      </>}
    </div>;
}

                                                                              
                                                                            
                                                                              

export function RunpodPanel() {
    const onSetup = useContext(SetupContext);
    const [pod, setPod] = useState<PodStatus | null>(null);
    const [error, setError] = useState('');
    const [confirming, setConfirming] = useState(false);
    const [notice, setNotice] = useState('');
    const [stopping, setStopping] = useState(false);
    const load = () => {
        setError('');
        fetchPodStatus().then(setPod).catch(() => setError(t('ops.runpod.unavailable')));
    };
    useEffect(load, []);
    const doStop = () => {
        setStopping(true);
        setNotice('');
        stopPod().then((outcome) => {
            setConfirming(false);
            if (outcome && typeof outcome.said === 'string') setNotice(outcome.said);
            load();
        }).catch(() => setError(t('ops.runpod.stop_failed'))).finally(() => setStopping(false));
    };
    const known = pod?.asked === true;
    const running = !!pod?.pod_id;
    const when = (seconds?: number | null) => typeof seconds === 'number' ? new Date(seconds * 1000).toLocaleString() : '—';
    return <div style={{ maxWidth: 760 }}>
      <div style={sectionTitle}>{t('ops.runpod.title')}</div>
      <p style={lead}>{t('ops.runpod.lead')}</p>
      {error && <Note text={error} />}
      {notice && <Note text={notice} />}
      {!pod ? <div style={{ font: `italic 14px ${serif}`, color: cream(0.4) }}>{t('settings.loading')}</div>
        : !known ? <>
          <Note text={pod.anomaly ? String(pod.anomaly) : t('ops.runpod.no_managed_install')} />
          <button type="button" style={primaryBtn} onClick={() => onSetup?.()} disabled={!onSetup}>{t('ops.open_setup')}</button>
        </> : <>
          {pod.released && pod.released_said ? <Note text={String(pod.released_said)} /> : null}
          {Array.isArray(pod.foreign) && pod.foreign.length > 0
            ? <Note text={t('ops.runpod.foreign', { n: pod.foreign.length, ids: pod.foreign.map((f) => String(f.id || '')).join(', ') })} /> : null}
          <StatGrid>
            <Stat k={t('ops.runpod.status')} v={running ? String(pod.status || '—') : t('ops.runpod.stopped')} />
            <Stat k={t('ops.rendering.gpu')} v={running && pod.gpu ? String(pod.gpu) : '—'} />
            <Stat k={t('ops.runpod.hourly_price')} v={running && typeof pod.hourly === 'number' ? `$${pod.hourly.toFixed(3)}/h` : '—'} />
            <Stat k={t('ops.runpod.retained_disk')} v={typeof pod.volume?.size_gb === 'number' ? `${pod.volume.size_gb} GB` : '—'} />
            <Stat k={t('ops.runpod.monthly_cost')} v={typeof pod.volume?.monthly_usd === 'number' ? `$${pod.volume.monthly_usd.toFixed(2)}/mo` : '—'} />
            <Stat k={t('ops.runpod.idle_release')} v={when(pod.idle_release_at)} />
            <Stat k={t('ops.runpod.deadline')} v={running ? when(pod.deadline_at) : '—'} />
          </StatGrid>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
            <button type="button" style={ghostBtn} onClick={load}>{t('action.refresh')}</button>
            {running && !pod.stopping && (!confirming
              ? <button type="button" style={primaryBtn} onClick={() => setConfirming(true)}>{t('ops.runpod.stop')}</button>
              : confirming ? <>
                <span style={{ font: `12px ${mono}`, color: AMBER }}>{t('ops.runpod.stop_confirm')}</span>
                <button type="button" style={stopping ? disabledBtn : primaryBtn} disabled={stopping} onClick={doStop}>
                  {stopping ? t('ops.runpod.stopping') : t('ops.runpod.confirm')}
                </button>
                <button type="button" style={ghostBtn} onClick={() => setConfirming(false)}>{t('action.cancel')}</button>
              </> : null)}
          </div>
        </>}
    </div>;
}

                                                                              
                                                                                     
                                                                              

export function StalePlatesSection() {
    const { meta } = useStore();
    const [plan, setPlan] = useState<StalePlatesPlan | null>(null);
    const [busy, setBusy] = useState<string | null>(null);
    const [message, setMessage] = useState('');
    const refresh = () => { fetchStalePlates().then(setPlan).catch(() => undefined); };
    useEffect(refresh, []);
    if (!plan) return null;
    const rewrite = (category: string, count: number) => {
        setBusy(category);
        rewriteStalePlates(category, count, false).then((result) => {
            setMessage(result.refused || t('ops.data.rewrite_queued', { n: result.queued }));
            refresh();
        }).finally(() => setBusy(null));
    };
    return <div style={{ marginBottom: 26 }}>
      <div style={{ font: `600 13px ${mono}`, letterSpacing: '.12em', color: AMBER, marginBottom: 10 }}>
        {t('ops.data.stale_title')}
      </div>
      {message && <Note text={message} />}
      {plan.genres.length === 0 ? <div style={{ font: `italic 14px ${serif}`, color: cream(0.45) }}>{t('ops.data.stale_empty')}</div> : <>
        <div style={{ font: `italic 13px ${serif}`, color: cream(0.7), marginBottom: 10 }}>{t('ops.data.stale_note')}</div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {plan.genres.map((g) => {
            const vocab = meta?.categories?.[g.category as keyof typeof meta.categories];
            return (<div key={g.category} style={{ display: 'flex', alignItems: 'center', gap: 12,
              border: `1px solid ${cream(0.1)}`, borderRadius: 6, padding: '10px 14px' }}>
            <div style={{ font: `13px ${mono}`, color: CREAM, minWidth: 90 }}>{vocab?.label || g.category}</div>
            <div style={{ font: `12px ${sans}`, color: cream(0.55), flex: 1 }}>
              {t('ops.data.stale_detail', {
                  n: g.cards + g.outfits, cards: g.cards, outfits: g.outfits,
                  cards_word: vocab?.page_label || '', outfits_word: vocab?.wardrobe_label || '',
              })}
              {g.held > 0 && <> · {t('ops.data.stale_held', { held: g.held })}</>}
            </div>
            <button type="button" style={g.rewritable === 0 || busy === g.category ? disabledBtn : ghostBtn}
                    disabled={g.rewritable === 0 || busy === g.category} onClick={() => rewrite(g.category, g.rewritable)}>
              {busy === g.category ? t('action.working') : t('ops.data.rewrite_action', { n: g.rewritable })}
            </button>
          </div>);
          })}
        </div>
      </>}
    </div>;
}

export function BackupSection() {
    const [backups, setBackups] = useState<BackupManifest[]>([]);
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState('');
    const [confirmName, setConfirmName] = useState<string | null>(null);
    const [typed, setTyped] = useState('');
    const refresh = () => { listBackups().then((r) => setBackups(r.backups)).catch(() => undefined); };
    useEffect(refresh, []);
    const create = () => {
        setBusy(true);
        makeBackup().then(() => { setMessage(t('ops.data.backup_made')); refresh(); })
            .catch(() => setMessage(t('ops.data.backup_failed'))).finally(() => setBusy(false));
    };
    const verify = (name: string) => {
        verifyBackup(name).then((r) => setMessage(r.ok ? t('ops.data.backup_verified') : r.reason)).catch(() => setMessage(t('ops.data.unavailable')));
    };
    const restore = (name: string) => {
        setBusy(true);
        restoreBackup(name, typed).then((r) => {
            if (r.refused) { setMessage(r.refused); return; }
            setMessage(r.ok ? t('ops.data.restore_done')
                : r.rolled_back ? t('ops.data.restore_rolled_back')
                : r.rollback_verify ? t('ops.data.restore_rollback_failed') : t('ops.data.restore_failed'));
            setConfirmName(null); setTyped('');
        }).catch(() => setMessage(t('ops.data.restore_failed'))).finally(() => { setBusy(false); refresh(); });
    };
    return <div>
      <div style={{ font: `600 13px ${mono}`, letterSpacing: '.12em', color: AMBER, marginBottom: 10 }}>{t('ops.data.backup_title')}</div>
      <p style={{ ...lead, marginBottom: 10 }}>{t('ops.data.backup_lead')}</p>
      {message && <Note text={message} />}
      <button type="button" style={busy ? disabledBtn : primaryBtn} disabled={busy} onClick={create}>
        {busy ? t('action.working') : t('ops.data.backup_now')}
      </button>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 16 }}>
        {backups.map((b) => (<div key={b.name} style={{ border: `1px solid ${cream(0.1)}`, borderRadius: 6, padding: '10px 14px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <div style={{ font: `13px ${mono}`, color: CREAM }}>{b.name}</div>
            <div style={{ font: `11px ${mono}`, color: cream(0.5) }}>{bytes(b.db_bytes)} · {num(b.render_files)} {t('ops.data.frames')} · {bytes(b.render_bytes)}</div>
            <div style={{ flex: 1 }} />
            <button type="button" style={ghostBtn} onClick={() => verify(b.name)}>{t('ops.data.verify')}</button>
            {confirmName !== b.name
              ? <button type="button" style={ghostBtn} onClick={() => { setConfirmName(b.name); setTyped(''); }}>{t('ops.data.restore')}</button>
              : null}
          </div>
          {confirmName === b.name && <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span style={{ font: `11px ${mono}`, color: AMBER }}>{t('ops.data.restore_confirm', { name: b.name })}</span>
            <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={b.name}
                   style={{ font: `12px ${mono}`, background: 'transparent', border: `1px solid ${cream(0.2)}`, borderRadius: 4, color: CREAM, padding: '5px 8px' }} />
            <button type="button" style={typed !== b.name || busy ? disabledBtn : primaryBtn} disabled={typed !== b.name || busy}
                    onClick={() => restore(b.name)}>{busy ? t('action.working') : t('ops.data.restore_go')}</button>
            <button type="button" style={ghostBtn} onClick={() => setConfirmName(null)}>{t('action.cancel')}</button>
          </div>}
        </div>))}
      </div>
    </div>;
}

                                                                              
                    
                                                                              

export function PerformancePanel() {
    const [report, setReport] = useState<PerformanceReport | null>(null);
    const load = () => { fetchPerformanceReport().then(setReport).catch(() => setReport(null)); };
    useEffect(load, []);
    return <div style={{ maxWidth: 900 }}>
      <div style={sectionTitle}>{t('ops.performance.title')}</div>
      <p style={lead}>{t('ops.performance.lead')}</p>
      {!report ? <div style={{ font: `italic 14px ${serif}`, color: cream(0.4) }}>{t('settings.loading')}</div> : <>
        <StatGrid>
          <Stat k={t('ops.performance.events')} v={num(report.events)} />
          <Stat k={t('ops.performance.loop_lag_p95')} v={`${report.loop_lag.p95_ms} ms`} alarm={report.loop_lag.p95_ms > 250} />
          <Stat k={t('ops.performance.slow_calls')} v={num(report.slow.length)} alarm={report.slow.length > 0} />
          <Stat k={t('ops.performance.bursts')} v={num(report.bursts.length)} alarm={report.bursts.length > 0} />
        </StatGrid>
        <div style={{ display: 'flex', gap: 10, marginBottom: 16 }}>
          <button type="button" style={ghostBtn} onClick={load}>{t('action.refresh')}</button>
          <button type="button" style={ghostBtn} onClick={() => resetPerformanceReport().then(load)}>{t('ops.performance.reset')}</button>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {report.routes.slice(0, 15).map((row) => (<div key={`${row.source}:${row.route}`}
              style={{ display: 'flex', gap: 14, font: `12px ${mono}`, color: cream(0.6), padding: '6px 0', borderBottom: `1px solid ${cream(0.08)}` }}>
            <span style={{ color: cream(0.4), minWidth: 60 }}>{row.source}</span>
            <span style={{ flex: 1, color: CREAM, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{row.route}</span>
            <span>{row.calls}×</span>
            <span>p50 {row.p50_ms}ms</span>
            <span>p95 {row.p95_ms}ms</span>
            {row.errors > 0 && <span style={{ color: '#E0857B' }}>{row.errors} err</span>}
          </div>))}
        </div>
      </>}
    </div>;
}
