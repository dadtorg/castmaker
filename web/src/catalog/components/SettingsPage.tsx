import { ConnectionPanel, SetupPanel, readReadiness } from '../integration';
import React, { useEffect, useState } from 'react';
import { api } from '../api';
import { locale, t } from '../i18n';
import { PerformancePanel, RenderingPanel, RunpodPanel } from '../ops-panels';
import { useStore } from '../store';
import type { JobBrief } from '../types';
import { AMBER, CREAM, cream, ghostBtn, mono, sans, serif } from '../ui';
import { NotePanel, ViewerAction } from './Gallery';
import { Frame, Lightbox, preloadMedia } from './plate';
import { DataPanel } from './DataPanel';
import { PromptSettings } from './PromptSettings';
import { OPEN_POD_LORAS, PodLoras } from './PodLoras';
import { ThemeDefaults } from './ThemeDefaults';
import { OPEN_THEMES, SETTINGS_TAB_KEY, ThemesPanel } from './ThemesPanel';
type Tab = 'setup' | 'history' | 'farm' | 'runpod' | 'themes' | 'data' | 'prompts' | 'performance' | 'workshop';
const TAB_KEYS: Tab[] = ['setup', 'history', 'farm', 'runpod', 'themes', 'data', 'prompts', 'performance'];
const TAB_STORAGE_KEY = SETTINGS_TAB_KEY;
const label: React.CSSProperties = { font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) };
const num = (n: number) => n.toLocaleString();
export function SettingsPage({ workshop }: {
    workshop?: React.ReactNode;
}) {
    const { cat, vocab } = useStore();
    const [tab, setTab] = useState<Tab>(() => {
        const saved = localStorage.getItem(TAB_STORAGE_KEY) as Tab | null;
        return saved && (TAB_KEYS.includes(saved) || (saved === 'workshop' && !!workshop)) ? saved : 'setup';
    });
    const pickTab = (next: Tab) => {
        localStorage.setItem(TAB_STORAGE_KEY, next);
        setTab(next);
    };
                                                                            
                                                                               
                                                                                
                                   
    const [installed, setInstalled] = useState<boolean | null>(null);
    useEffect(() => {
        const controller = new AbortController();
        readReadiness(controller.signal).then((snapshot) => setInstalled(!!snapshot.module.installed))
            .catch(() => setInstalled(false));
        return () => controller.abort();
    }, []);
    const runpodOff = false;
    useEffect(() => {
        const open = () => pickTab('runpod');
        const themes = () => pickTab('themes');
        window.addEventListener(OPEN_POD_LORAS, open);
        window.addEventListener(OPEN_THEMES, themes);
        return () => {
            window.removeEventListener(OPEN_POD_LORAS, open);
            window.removeEventListener(OPEN_THEMES, themes);
        };
    }, []);
    const tabs: {
        key: Tab;
        text: string;
        off?: boolean;
    }[] = [
        { key: 'setup', text: t('settings.tab_setup') },
        { key: 'history', text: t('settings.tab_history') },
        { key: 'farm', text: t('settings.tab_farm') },
        { key: 'runpod', text: t('settings.tab_runpod'), off: runpodOff },
        { key: 'themes', text: t('settings.tab_themes') },
        { key: 'data', text: t('settings.tab_data') },
        { key: 'prompts', text: t('settings.tab_prompts') },
        { key: 'performance', text: t('settings.tab_performance') },
        ...(workshop ? [{ key: 'workshop' as Tab, text: t('settings.tab_workshop') }] : []),
    ];
    return (<div style={{ padding: '30px 48px 120px', maxWidth: 1180, margin: '0 auto' }}>
      <div style={{ font: `500 34px ${serif}`, marginBottom: 22 }}>{t('settings.title')}</div>

      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', borderBottom: `1px solid ${cream(0.14)}`, paddingBottom: 12, marginBottom: 24 }}>
        {tabs.map((x) => (<button key={x.key} type="button" onClick={() => pickTab(x.key)} title={undefined} style={{
                cursor: 'pointer', font: `600 11.5px ${mono}`, letterSpacing: '.16em',
                padding: '9px 19px', borderRadius: 99,
                color: tab === x.key ? '#161311' : cream(x.off ? 0.3 : 0.6),
                background: tab === x.key ? CREAM : 'transparent',
                border: `1px solid ${tab === x.key ? CREAM : cream(0.16)}`,
                opacity: x.off && tab !== x.key ? 0.55 : 1,
            }}>
            {x.text}
          </button>))}
      </div>

      {tab === 'setup' && (<div style={{ display: 'flex', gap: 36, flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <div style={{ flex: '1 1 380px', maxWidth: 520 }}><SetupPanel /><HelpReport /></div>
          {installed && <div style={{ flex: '1 1 480px', minWidth: 0 }}><ThemeDefaults /></div>}
        </div>)}
      {tab === 'history' && <HistoryPanel />}
      {tab === 'farm' && (installed ? <RenderingPanel /> : <ConnectionPanel section="farm"/>)}
      {tab === 'runpod' && (installed ? <div style={{ display: 'flex', flexDirection: 'column', gap: 34 }}><PodLoras /><RunpodPanel /></div> : <ConnectionPanel section="runpod"/>)}
      {tab === 'themes' && <ThemesPanel />}
      {tab === 'data' && (installed ? <DataPanel cat={cat} vocab={vocab} /> : <ConnectionPanel section="data"/>)}
      {tab === 'prompts' && <PromptSettings />}
      {tab === 'performance' && <PerformancePanel />}
      {tab === 'workshop' && (installed ? workshop : <ConnectionPanel section="farm"/>)}
    </div>);
}
type Subject = 'all' | 'image' | 'card' | 'outfit';
const HISTORY_LIMITS = [60, 120, 300];
const RENDER_ROUTE: Record<string, (id: string) => string> = {
    image: (id) => `/api/images/${id}/render`,
    card: (id) => `/api/cards/${id}/render-portrait`,
    outfit: (id) => `/api/outfits/${id}/render-plate`,
};
function HistoryPanel() {
    const { cat, vocab, navigate, jobs, action, flash } = useStore();
    const [subject, setSubject] = useState<Subject>('all');
    const [limit, setLimit] = useState(120);
    const [r, setR] = useState<any>(null);
    const [zoomAt, setZoomAt] = useState<number | null>(null);
    const [noteOn, setNoteOn] = useState(false);
    const [watch, setWatch] = useState<string[]>([]);
    const [reload, setReload] = useState(0);
    const feedUrl = `/api/renders/recent?category=${encodeURIComponent(cat)}&subject=${subject}&limit=${limit}`;
    const openId: string | null = zoomAt === null ? null : (r?.items || [])[zoomAt]?.id ?? null;
    useEffect(() => {
        setR(null);
        setZoomAt(null);
        api.get(feedUrl).then(setR).catch(() => setR(null));
    }, [cat, subject, limit]);
    useEffect(() => {
        if (reload === 0)
            return;
        let alive = true;
        api.get<any>(feedUrl).then((next) => {
            if (!alive)
                return;
            setR(next);
            if (!openId)
                return;
            const at = (next.items || []).findIndex((row: any) => row.id === openId);
            setZoomAt(at >= 0 ? at : null);
        }).catch(() => undefined);
        return () => { alive = false; };
    }, [reload]);
    useEffect(() => {
        if (watch.length === 0)
            return;
        const over = new Set(jobs.filter((j) => j.state === 'done' || j.state === 'error').map((j) => j.id));
        if (!watch.some((id) => over.has(id)))
            return;
        setWatch((list) => list.filter((id) => !over.has(id)));
        setReload((n) => n + 1);
    }, [jobs, watch]);
    useEffect(() => { setNoteOn(false); }, [openId]);
    useEffect(() => {
        if (zoomAt === null)
            return;
        const list: any[] = r?.items || [];
        preloadMedia([list[zoomAt + 1]?.file_path, list[zoomAt - 1]?.file_path]);
    }, [zoomAt, r]);
    if (!vocab || !r)
        return <Loading />;
    const subjects: {
        key: Subject;
        text: string;
    }[] = [
        { key: 'all', text: t('recent.all') },
        { key: 'image', text: t('nav.scenes') },
        { key: 'card', text: vocab.page_label },
        { key: 'outfit', text: vocab.wardrobe_label },
    ];
    const totals = r.totals || {};
    const grandTotal = (totals.image || 0) + (totals.card || 0) + (totals.outfit || 0);
    const items: any[] = r.items || [];
    const scopeTotal = subject === 'all' ? grandTotal : (totals[subject] || 0);
    const dayFmt = new Intl.DateTimeFormat(locale(), { weekday: 'short', month: 'short', day: 'numeric' });
    const timeFmt = new Intl.DateTimeFormat(locale(), { hour: '2-digit', minute: '2-digit' });
    const days: {
        day: string;
        items: {
            index: number;
            item: any;
        }[];
    }[] = [];
    items.forEach((item, index) => {
        const day = dayFmt.format(new Date(item.created_at));
        if (days.length === 0 || days[days.length - 1]!.day !== day)
            days.push({ day, items: [] });
        days[days.length - 1]!.items.push({ index, item });
    });
    const zoomAtIndex = zoomAt === null ? -1 : Math.min(zoomAt, items.length - 1);
    const zoomed = zoomAtIndex >= 0 ? items[zoomAtIndex] : null;
    const busy = !!zoomed && jobs.some((job) => job.target_id === zoomed.subject_id && ['queued', 'running'].includes(job.state));
    const rerender = (item: any, count = 1) => {
        const route = RENDER_ROUTE[item.subject_type];
        if (!route)
            return;
        void action(async () => {
            const { job } = await api.post<{
                job: JobBrief;
            }>(route(item.subject_id), count > 1 ? { count } : {});
            setWatch((list) => [...list, job.id]);
            flash(count > 1
                ? t('recent.batch_queued', { title: item.title || t('wall.unnamed'), count })
                : t('recent.rerender_queued', { title: item.title || t('wall.unnamed') }));
        });
    };
    const open = (item: any) => {
        if (item.card_id)
            return navigate({ page: 'cards', openCardId: item.card_id }, t('recent.title'));
        if (item.scene_id) {
            navigate({ page: 'scenes', openCardId: null, setViewId: item.scene_id, sceneCast: [] }, t('recent.title'));
        }
    };
    return (<div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      <div style={{ font: `14px/1.65 ${sans}`, color: cream(0.6), maxWidth: '74ch' }}>
        {t('recent.lead')}
      </div>

      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        {subjects.map((s) => (<button key={s.key} type="button" onClick={() => setSubject(s.key)} style={{ ...ghostBtn, ...(subject === s.key ? { background: CREAM, color: '#161311', borderColor: CREAM } : null) }}>
            {s.text}
          </button>))}
        <span style={{ width: 1, height: 22, background: cream(0.18), margin: '0 6px' }}/>
        {HISTORY_LIMITS.map((n) => (<button key={n} type="button" onClick={() => setLimit(n)} style={{ ...ghostBtn, ...(limit === n ? { background: CREAM, color: '#161311', borderColor: CREAM } : null) }}>
            {t('recent.limit_pill', { n })}
          </button>))}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 12 }}>
        <Stat k={t('recent.total')} v={num(grandTotal)}/>
        <Stat k={t('nav.scenes')} v={num(totals.image || 0)}/>
        <Stat k={vocab.page_label} v={num(totals.card || 0)}/>
        <Stat k={vocab.wardrobe_label} v={num(totals.outfit || 0)}/>
      </div>

      {items.length === 0 ? (<div style={{ font: `italic 15px ${serif}`, color: cream(0.45) }}>{t('recent.empty')}</div>) : (<>
          <div style={{ ...label }}>
            {t('recent.showing', { shown: num(items.length), total: num(scopeTotal) })}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 26 }}>
            {days.map((d) => (<section key={d.day}>
                <div style={{ font: `600 12px ${mono}`, letterSpacing: '.18em', color: AMBER,
                    borderBottom: `1px solid ${cream(0.14)}`, paddingBottom: 6, marginBottom: 12 }}>
                  {d.day}
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(150px,1fr))', gap: 14 }}>
                  {d.items.map(({ index, item }) => (<div key={item.id}>
                      
                      
                      <Frame src={item.file_path} seed={item.id} tier="wall" fit="cover" radius={4} onClick={() => setZoomAt(index)} title={t('recent.tip', {
                        provider: item.provider,
                        seed: item.seed,
                        rev: item.revision,
                    })} style={{ aspectRatio: '3 / 4', border: `1px solid ${cream(0.1)}`, cursor: 'zoom-in' }}/>
                      <div onClick={() => open(item)} title={t('recent.open_hint')} style={{ font: `13px ${mono}`, color: CREAM, marginTop: 7, cursor: 'pointer',
                        textDecoration: 'underline', textDecorationColor: cream(0.28),
                        textUnderlineOffset: 3,
                        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {item.starred ? (<span title={t('recent.is_starred')} style={{ color: AMBER }}>★ </span>) : null}
                        {item.title || t('wall.unnamed')}
                      </div>
                      {item.subtitle ? (<div style={{ font: `12px ${sans}`, color: cream(0.5), marginTop: 2,
                            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {item.subtitle}
                        </div>) : null}
                      <div style={{ font: `10px ${mono}`, letterSpacing: '.1em', color: cream(0.34), marginTop: 3 }}>
                        {timeFmt.format(new Date(item.created_at))}
                        {' · '}
                        {item.provider}
                      </div>
                    </div>))}
                </div>
              </section>))}
          </div>
        </>)}

      
      {zoomed && (<Lightbox render={zoomed} caption={[zoomed.title || t('wall.unnamed'), zoomed.subtitle].filter(Boolean).join(' · ')} link={{ label: t('recent.open'), title: t('recent.open_hint'), onClick: () => open(zoomed) }} actions={(<>
              <ViewerAction label={`↻ ${t('gallery.re_render')}`} title={busy ? t('gallery.render_in_flight') : t('gallery.same_prompt_new_seed')} disabled={busy} onClick={() => rerender(zoomed, 1)}/>
              
              {zoomed.subject_type === 'image' && (<>
                  <ViewerAction label="↻×3" title={busy ? t('gallery.render_in_flight') : t('gallery.three_seeds_hint')} disabled={busy} onClick={() => rerender(zoomed, 3)}/>
                  <ViewerAction label={`✎ ${t('gallery.note')}`} title={t('gallery.say_what_to_change')} active={noteOn} onClick={() => setNoteOn((on) => !on)}/>
                </>)}
            </>)} panel={noteOn && zoomed.subject_type === 'image' ? {
                onClose: () => setNoteOn(false),
                node: (<NotePanel imageId={zoomed.subject_id} renderId={zoomed.id} onClose={() => setNoteOn(false)} onSent={() => {
                        setNoteOn(false);
                        setReload((n) => n + 1);
                        flash(t('recent.revised', { title: zoomed.title || t('wall.unnamed') }));
                    }}/>),
            } : undefined} onPrev={zoomAtIndex > 0 ? () => setZoomAt(zoomAtIndex - 1) : undefined} onNext={zoomAtIndex < items.length - 1 ? () => setZoomAt(zoomAtIndex + 1) : undefined} onClose={() => setZoomAt(null)}/>)}
    </div>);
}
function Loading() {
    return <div style={{ font: `italic 14px ${serif}`, color: cream(0.4) }}>{t('settings.loading')}</div>;
}

function Stat({ k, v, alarm, small }: {
    k: string;
    v: any;
    alarm?: boolean;
    small?: boolean;
}) {
    return (<div style={{ border: `1px solid ${cream(0.12)}`, borderRadius: 6, padding: '11px 13px' }}>
      <div style={label}>{k}</div>
      <div style={{ font: `600 ${small ? 15 : 27}px ${mono}`, color: alarm ? '#E0857B' : CREAM, marginTop: 8, fontVariantNumeric: 'tabular-nums', wordBreak: 'break-all' }}>{v}</div>
    </div>);
}
type HelpState = 'idle' | 'busy' | 'copied' | 'failed';
function HelpReport() {
    const [state, setState] = useState<HelpState>('idle');
    const copy = async () => {
        setState('busy');
        try {
            const response = await fetch('/api/doctor', { headers: { Accept: 'application/json' } });
            const body = await response.json() as { text?: string };
            if (!response.ok || !body.text)
                throw new Error('no report');
            await navigator.clipboard.writeText(body.text);
            setState('copied');
        }
        catch {
            setState('failed');
        }
    };
    return (<div style={{ marginTop: 28, paddingTop: 20, borderTop: `1px solid ${cream(0.12)}` }}>
      <div style={{ font: `600 11px ${mono}`, letterSpacing: '.18em', color: cream(0.55), marginBottom: 8 }}>{t('settings.help_title')}</div>
      <div style={{ font: `14px/1.55 ${sans}`, color: cream(0.72), marginBottom: 14 }}>{t('settings.help_text')}</div>
      <button type="button" style={ghostBtn} disabled={state === 'busy'} onClick={() => void copy()}>
        {state === 'busy' ? t('settings.help_busy') : t('settings.help_copy')}
      </button>
      {state === 'copied' && <div style={{ marginTop: 10, font: `13px ${sans}`, color: AMBER }}>{t('settings.help_copied')}</div>}
      {state === 'failed' && <div style={{ marginTop: 10, font: `13px ${sans}`, color: cream(0.72) }}>{t('settings.help_failed')}</div>}
    </div>);
}
