import { useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import type { Job } from '../types';
import { AMBER, CREAM, cream, mono, systemPill } from '../ui';
const KEEP_BUSY_KEY = 'castden.keep_busy_tip.dismissed';

function keepBusyDismissed(): boolean {
    try {
        return localStorage.getItem(KEEP_BUSY_KEY) === '1';
    }
    catch {
        return false;
    }
}

export function JobDock() {
    const { jobs, meta, vocab, action, goToJobTarget } = useStore();
    const [open, setOpen] = useState(false);
    const [tipGone, setTipGone] = useState(keepBusyDismissed);
    const ourLanes = new Set(Object.keys(meta?.lanes ?? {}));
    const isOurs = (j: Job) => (ourLanes.size ? ourLanes.has(j.lane) : j.lane !== 'pod');
    const ours = jobs.filter(isOurs);
    const foreign = jobs.filter((j) => !isOurs(j));
    const running = ours.filter((j) => j.state === 'running').length;
    const queued = ours.filter((j) => j.state === 'queued').length;
    const errored = jobs.filter((j) => j.state === 'error');
    const writing = ours.filter((j) => j.lane === 'writer' && j.state === 'running').length;
    const rendering = ours.filter((j) => j.lane === 'render' && j.state === 'running').length;
    const queuedRenders = ours.filter((j) => j.lane === 'render' && j.state === 'queued');
    const renderQueued = queuedRenders.length;
    const oldestWaitMs = queuedRenders.reduce((worst, j) => {
        const age = Date.now() - new Date(j.created_at).getTime();
        return Number.isFinite(age) && age > worst ? age : worst;
    }, 0);
    const stalled = meta?.render_lane_owner === 'farm' && rendering === 0 && oldestWaitMs > 180000;
    if (jobs.length === 0 || (ours.length === 0 && errored.length === 0))
        return null;
    const parts: string[] = [];
    if (writing)
        parts.push(t('job.n_writing', { n: writing }));
    if (rendering)
        parts.push(t('job.n_rendering', { n: rendering }));
    if (queued)
        parts.push(t('job.n_queued', { n: queued }));
    if (errored.length)
        parts.push(t('job.n_error', { n: errored.length }));
    if (stalled)
        parts.push(t('job.farm_not_attached'));
    const summary = parts.join(' · ') || t('job.finishing');
    const laneLabels: Record<string, string> = {
        writer: `${(meta?.providers.writer ?? t('job.writer')).toUpperCase()} — ${t('job.lane_prompts')}`,
        render: `${(meta?.providers.renderer ?? t('action.render')).toUpperCase()} — ${t('job.lane_images')}`,
        lab: t('job.lab'),
        pod: t('job.pod'),
    };
    const lanes = [
        'render',
        'writer',
        ...Array.from(ourLanes).filter((lane) => !DOCK_SKIPS.includes(lane)),
    ];
    return (<div style={{ position: 'fixed', left: '50%', transform: 'translateX(-50%)', bottom: 14, zIndex: 35, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, maxWidth: 'calc(100vw - 28px)' }}>
      {open && (<div style={{ background: 'rgba(29,25,22,.96)', border: `1px solid ${cream(0.14)}`, borderRadius: 10, boxShadow: '0 18px 44px rgba(0,0,0,.6)', overflow: 'hidden', maxWidth: '100%', width: errored.length ? 'min(960px, calc(100vw - 28px))' : undefined }}>
          {stalled && (<div style={{ borderBottom: `1px solid ${cream(0.12)}`, background: 'rgba(217,164,65,.08)', padding: '10px 18px' }}>
              <div style={{ font: `600 9px ${mono}`, letterSpacing: '.2em', color: AMBER }}>{t('job.render_lane_unclaimed')}</div>
              <div style={{ font: `10.5px/1.6 ${mono}`, color: cream(0.7), marginTop: 4 }}>
                {renderQueued} render{renderQueued === 1 ? '' : 's'} waiting. This app queues
                them; the render farm does the work, and it is not running.
              </div>
            </div>)}
          {errored.length > 0 && (<ErrorPanel errored={errored} onClearAll={() => action(() => api.post<{
                    message: string;
                }>('/api/jobs/clear-errors'))} onRetry={(id) => action(() => api.post(`/api/jobs/${id}/retry`))} onDismiss={(id) => action(() => api.del(`/api/jobs/${id}`))}/>)}
          <div style={{ display: 'flex', overflowX: 'auto', maxWidth: '100%' }}>
            {lanes.map((lane, laneIndex) => {
                const visible = jobs.filter((j) => j.lane === lane && j.state !== 'queued' && j.state !== 'error');
                const laneQueued = jobs.filter((j) => j.lane === lane && j.state === 'queued');
                const slotCount = Math.max(meta?.lanes?.[lane] ?? 3, 1);
                const shown = Math.max(slotCount, Math.min(visible.length, slotCount));
                const slots: (Job | null)[] = Array.from({ length: shown }, (_, i) => visible[i] ?? null);
                const hidden = Math.max(0, visible.length - slots.length);
                return (<div key={lane} style={{ padding: '10px 16px', display: 'flex', flexDirection: 'column', gap: 7, borderLeft: laneIndex ? `1px solid ${cream(0.1)}` : 'none', minWidth: 250, flex: 'none' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 10 }}>
                    <span style={{ font: `600 7.5px ${mono}`, letterSpacing: '.2em', color: cream(0.45) }}>
                      {laneLabels[lane] ?? lane.toUpperCase()}
                    </span>
                    <span style={{ font: `7.5px ${mono}`, color: cream(0.35), flex: 'none' }}>
                      {[
                        laneQueued.length ? t('job.n_queued', { n: `+${laneQueued.length}` }) : '',
                        hidden ? t('job.n_more', { n: hidden }) : '',
                    ].filter(Boolean).join(' · ')}
                    </span>
                  </div>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {slots.map((job, i) => (<DockSlot key={job?.id ?? `idle-${i}`} job={job} onGo={goToJobTarget}/>))}
                  </div>
                </div>);
            })}
          </div>
          
          {foreign.length > 0 && (<div style={{ borderTop: `1px solid ${cream(0.1)}`, padding: '7px 16px', font: `7.5px ${mono}`, letterSpacing: '.14em', color: cream(0.3) }}>
              {t('job.farm_tickets', { count: foreign.length })}
            </div>)}
        </div>)}
      {rendering > 0 && !tipGone && vocab && (<div role="note" style={{
                display: 'flex', alignItems: 'center', gap: 12, maxWidth: 560,
                font: `10.5px/1.5 ${mono}`, color: cream(0.72),
                background: 'rgba(29,25,22,.92)', border: `1px solid ${cream(0.14)}`,
                padding: '8px 13px', borderRadius: 8,
            }}>
          <span>{t('job.keep_busy', { noun: vocab.noun.toLowerCase() })}</span>
          <span role="button" tabIndex={0} onClick={() => {
                try {
                    localStorage.setItem(KEEP_BUSY_KEY, '1');
                }
                catch { }
                setTipGone(true);
            }} style={{ cursor: 'pointer', flex: 'none', font: `600 8.5px ${mono}`, letterSpacing: '.14em', color: AMBER }}>
            {t('action.dismiss')}
          </span>
        </div>)}
      <div onClick={() => setOpen((o) => !o)} style={systemPill}>
        <span style={{
            width: 5, height: 5, borderRadius: 99,
            background: errored.length ? AMBER : running ? CREAM : cream(0.3),
            animation: running ? 'catPulse 1.4s infinite' : 'none', flex: 'none',
        }}/>
        <span>{summary}</span>
      </div>
    </div>);
}
const DOCK_SKIPS = ['render', 'writer', 'lab'];
const MACHINE_LOSS = ['MachineStopped', 'RendererStarting', 'ComfyRenderUnreachable', 'DurableRenderUnresolved'];
export function plainFault(error: string | null): string {
    const text = (error ?? '').trim();
    if (MACHINE_LOSS.includes(text.split(':', 1)[0]!.trim()))
        return t('job.fault_machine_lost');
    if (text.startsWith('Rendering was interrupted before its result arrived'))
        return t('job.fault_interrupted');
    return '';
}
const faultKey = (error: string | null) => plainFault(error) || (error ?? '')
    .replace(/\b[0-9a-f]{8,}\b/gi, '#')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 200) || t('job.unknown_error');
function ErrorPanel({ errored, onClearAll, onRetry, onDismiss, }: {
    errored: Job[];
    onClearAll: () => Promise<unknown>;
    onRetry: (id: string) => Promise<unknown>;
    onDismiss: (id: string) => Promise<unknown>;
}) {
    const [busy, setBusy] = useState<string | null>(null);
    const groups = Object.values(errored.reduce<Record<string, {
        key: string;
        jobs: Job[];
    }>>((acc, job) => {
        const key = faultKey(job.error);
        (acc[key] ??= { key, jobs: [] }).jobs.push(job);
        return acc;
    }, {})).sort((a, b) => b.jobs.length - a.jobs.length);
    const byLane = errored.reduce<Record<string, number>>((acc, job) => {
        acc[job.lane] = (acc[job.lane] ?? 0) + 1;
        return acc;
    }, {});
    const run = async (tag: string, fn: () => Promise<unknown>) => {
        if (busy)
            return;
        setBusy(tag);
        try {
            await fn();
        }
        finally {
            setBusy(null);
        }
    };
    return (<div style={{ borderBottom: `1px solid ${cream(0.12)}`, background: 'rgba(217,164,65,.06)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 18px 8px' }}>
        <div style={{ font: `600 9px ${mono}`, letterSpacing: '.2em', color: AMBER, flex: 1 }}>
          {errored.length} ERROR{errored.length === 1 ? '' : 'S'}
          {' · '}
          {Object.entries(byLane).map(([lane, n]) => `${n} ${lane}`).join(' · ')}
          {groups.length < errored.length && (<span style={{ color: cream(0.45) }}>
              {'  '}— {t('job.distinct_faults', { count: groups.length })}
            </span>)}
        </div>
        <button type="button" disabled={busy !== null} onClick={() => run('all', onClearAll)} style={{
            cursor: busy ? 'not-allowed' : 'pointer', flex: 'none',
            background: 'transparent', border: `1px solid rgba(217,164,65,.5)`,
            color: AMBER, font: `600 9px ${mono}`, letterSpacing: '.14em',
            padding: '7px 14px', borderRadius: 99, opacity: busy === 'all' ? 0.5 : 1,
        }}>
          {busy === 'all' ? t('job.clearing') : t('job.dismiss_all')}
        </button>
      </div>

      <div style={{ maxHeight: '46vh', overflowY: 'auto' }}>
        {groups.map((group) => {
            const raw = group.jobs[0]!.error || t('job.no_message');
            const plain = plainFault(group.jobs[0]!.error);
            const message = plain || raw;
            const n = group.jobs.length;
            return (<div key={group.key} style={{ padding: '10px 18px 12px', borderTop: `1px solid ${cream(0.08)}` }}>
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
                <div style={{
                    font: `11px/1.55 ${mono}`, color: cream(0.82), flex: 1, minWidth: 0,
                    whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', userSelect: 'text',
                }}>
                  {n > 1 && (<span style={{ color: AMBER, font: `600 11px ${mono}` }}>{n}× </span>)}
                  {message}
                  {plain !== '' && (<div style={{ font: `9.5px/1.5 ${mono}`, color: cream(0.4), marginTop: 3 }}>{raw}</div>)}
                </div>
                <div style={{ display: 'flex', gap: 6, flex: 'none', paddingTop: 1 }}>
                  
                  <button type="button" disabled={busy !== null} onClick={() => run(`r:${group.key}`, async () => {
                    for (const job of group.jobs)
                        await onRetry(job.id);
                })} style={{
                    cursor: busy ? 'not-allowed' : 'pointer',
                    background: 'transparent', border: `1px solid rgba(217,164,65,.45)`,
                    color: AMBER, font: `600 8.5px ${mono}`, letterSpacing: '.12em',
                    padding: '5px 11px', borderRadius: 99,
                    opacity: busy === `r:${group.key}` ? 0.5 : 1,
                }}>
                    {busy === `r:${group.key}` ? t('job.retrying') : (n > 1 ? t('job.retry_n', { n }) : t('action.retry'))}
                  </button>
                  <button type="button" disabled={busy !== null} onClick={() => run(`d:${group.key}`, async () => {
                    for (const job of group.jobs)
                        await onDismiss(job.id);
                })} style={{
                    cursor: busy ? 'not-allowed' : 'pointer',
                    background: 'transparent', border: `1px solid ${cream(0.18)}`,
                    color: cream(0.5), font: `600 8.5px ${mono}`, letterSpacing: '.12em',
                    padding: '5px 11px', borderRadius: 99,
                    opacity: busy === `d:${group.key}` ? 0.5 : 1,
                }}>
                    {busy === `d:${group.key}` ? t('job.dismissing') : t('action.dismiss')}
                  </button>
                </div>
              </div>
              
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 8 }}>
                {group.jobs.map((job) => (<span key={job.id} style={{
                        font: `10px ${mono}`, color: cream(0.5), userSelect: 'text',
                        border: `1px solid ${cream(0.12)}`, borderRadius: 4,
                        padding: '3px 8px',
                    }}>
                    <span style={{ color: cream(0.3) }}>{job.lane}</span>
                    {'  '}
                    {job.label}
                  </span>))}
              </div>
            </div>);
        })}
      </div>
    </div>);
}
function DockSlot({ job, onGo, }: {
    job: Job | null;
    onGo: (job: Job) => void;
}) {
    if (!job) {
        return (<div style={{ width: 104, border: `1px solid ${cream(0.08)}`, borderRadius: 6, padding: '6px 8px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
          <div style={{ width: 6, height: 6, borderRadius: 99, background: cream(0.15), flex: 'none' }}/>
          <span style={{ font: `600 7px ${mono}`, letterSpacing: '.08em', color: cream(0.25) }}>{t('job.idle')}</span>
        </div>
        <div style={{ font: `8px/1.4 ${mono}`, color: cream(0.25), marginTop: 3, height: 22 }}>—</div>
      </div>);
    }
    const isDone = job.state === 'done';
    return (<div onClick={() => onGo(job)} style={{
            cursor: 'pointer', width: 118,
            border: `1px solid ${cream(0.14)}`,
            borderRadius: 6, padding: '7px 9px',
            background: cream(0.02),
        }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
        <div style={{
            width: 6, height: 6, borderRadius: 99,
            background: isDone ? '#8FBF8F' : CREAM,
            animation: job.state === 'running' ? 'catPulse 1.2s infinite' : 'none', flex: 'none',
        }}/>
        <span style={{ font: `600 8px ${mono}`, letterSpacing: '.08em', color: cream(0.6) }}>
          {job.state === 'running' ? t('job.running') : isDone ? `${t('job.done')} ✓` : t('job.queued')}
        </span>
      </div>
      <div title={job.label} style={{ font: `9px/1.45 ${mono}`, color: cream(0.65), marginTop: 4, height: 26, overflow: 'hidden' }}>
        {job.label}
      </div>
    </div>);
}
