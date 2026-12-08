import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api, mediaUrl, thumbUrl } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { AMBER, CREAM, INK, cream, ghostBtn, mono, sans } from '../ui';
import type { DatasetFrame, DatasetSchema, DatasetSection } from '../types';
import './Dataset.css';
type Sel = Record<string, string[]>;
type Camera = Extract<DatasetSection, {
    widget: 'camera';
}>;
const RED = '#e06060';
const BLUE = '#6E8FD8';
const OTHER = String.fromCharCode(0) + 'other';
const PANEL_W = 420;
const LABEL_W = 118;
const SIDE8 = [0, 1, 2, 3, 4, 3, 2, 1];
const TRACK: [
    number,
    number
][] = [[1, -0.01], [2, 0.07], [3, 0.27], [4, 0.72], [5, 0.99]];
const PART: [
    number,
    number
][] = [[0, 0.13], [0.13, 0.42], [0.42, 0.66], [0.66, 1]];
const GAP = 6;
const MEET = ['xMidYMid', 'meet'].join(' ');
const cx = (...parts: (string | false | undefined)[]) => parts.filter(Boolean).join(' ');
const tileEl = (el: HTMLElement | null) => { while (el && el.dataset.i === undefined)
    el = el.parentElement; return el; };
const tileAt = (el: HTMLElement | null) => { const at = tileEl(el); return at ? +at.dataset.i! : -1; };
type Peek = {
    i: number;
    x: number;
    y: number;
    w: number;
    h: number;
};
function peekBox(i: number, r: DOMRect, ratio: number): Peek {
    const vw = window.innerWidth, vh = window.innerHeight, pad = 12;
    let h = Math.min(vh * 0.72, 640), w = h * ratio;
    const right = vw - r.right >= r.left;
    const room = (right ? vw - r.right : r.left) - 2 * pad;
    if (w > room && room >= 180) {
        w = room;
        h = w / ratio;
    }
    const x = right ? Math.min(r.right + pad, vw - w - pad) : Math.max(pad, r.left - pad - w);
    const y = Math.max(pad, Math.min(vh - h - pad, r.top + r.height / 2 - h / 2));
    return { i, x, y, w, h };
}
type Comp = {
    act: string[];
    cls: Uint8Array;
    off: (string | null)[];
    offAx: Uint8Array;
    offCam: Uint8Array;
    counts: Record<string, Record<string, number>>;
};
function compute(frames: DatasetFrame[], sel: Sel, schema: DatasetSchema, axes: string[], cam: Camera | null): Comp {
    const act = Object.keys(sel).filter((k) => sel[k]!.length);
    const allowed = Math.max(1, 2 * Math.floor(act.length / 4));
    const near = new Set(cam ? [cam.side, cam.distance, cam.height, cam.aim] : []);
    const ax = new Set(axes), sd = new Set(cam ? [cam.side, cam.distance] : []);
    const at = (tag: string, key: string) => schema.tags[tag]?.values.findIndex((v) => v.key === key) ?? -1;
    const dist = (f: DatasetFrame, tag: string) => {
        const v = f.tags[tag];
        if (v === undefined)
            return 2;
        const set = sel[tag];
        if (set!.includes(v))
            return 0;
        if (near.has(tag)) {
            const vi = at(tag, v);
            for (const s of set!)
                if (Math.abs(at(tag, s) - vi) === 1)
                    return 1;
        }
        return 2;
    };
    const n = frames.length, cls = new Uint8Array(n), off: (string | null)[] = new Array(n).fill(null);
    const offAx = new Uint8Array(n), offCam = new Uint8Array(n);
    frames.forEach((f, i) => {
        let sc = 0, nb = 0, b = '', oa = 0, oc = 0;
        for (const tag of act) {
            const d = dist(f, tag);
            if (!d)
                continue;
            sc += d;
            nb++;
            b = tag;
            if (d === 2 && !ax.has(tag))
                oa = 1;
            if (!sd.has(tag))
                oc = 1;
        }
        cls[i] = sc === 0 ? 0 : sc <= allowed ? 1 : 2;
        off[i] = nb === 0 ? null : nb === 1 ? b : '*';
        offAx[i] = oa;
        offCam[i] = oc;
    });
    const counts: Record<string, Record<string, number>> = {};
    for (const tag of Object.keys(schema.tags))
        counts[tag] = {};
    frames.forEach((f, i) => {
        const o = off[i];
        if (o === '*')
            return;
        for (const tag of Object.keys(counts)) {
            if (o && o !== tag)
                continue;
            const v = f.tags[tag];
            if (v !== undefined)
                counts[tag]![v] = (counts[tag]![v] ?? 0) + 1;
        }
    });
    return { act, cls, off, offAx, offCam, counts };
}
type Row = {
    y: number;
    h: number;
    items: {
        i: number;
        x: number;
        w: number;
    }[];
};
function layout(view: number[], ratio: (i: number) => number, W: number, H: number) {
    const rows: Row[] = [];
    let cur: number[] = [], sum = 0, y = 0;
    const close = (last: boolean) => {
        const h = last && sum * H + GAP * (cur.length - 1) < W ? H : (W - GAP * (cur.length - 1)) / sum;
        let x = 0;
        const items = cur.map((i) => { const w = ratio(i) * h, it = { i, x, w }; x += w + GAP; return it; });
        rows.push({ y, h, items });
        y += h + GAP;
        cur = [];
        sum = 0;
    };
    view.forEach((i) => { cur.push(i); sum += ratio(i); if (sum * H + GAP * (cur.length - 1) >= W)
        close(false); });
    if (cur.length)
        close(true);
    return { rows, height: y };
}
function visible(rows: Row[], top: number, bottom: number): [
    number,
    number
] {
    let lo = 0, hi = rows.length - 1;
    if (hi < 0)
        return [0, -1];
    while (lo < hi) {
        const m = (lo + hi) >> 1;
        if (rows[m]!.y + rows[m]!.h < top)
            lo = m + 1;
        else
            hi = m;
    }
    let end = lo;
    while (end + 1 < rows.length && rows[end + 1]!.y <= bottom)
        end++;
    return [lo, end];
}
const tier = (h: number) => { const px = h * (window.devicePixelRatio || 1); return px <= 400 ? 'wall' : px <= 600 ? 'tile' : 'grid'; };
export function Dataset() {
    const { vocab, cat, navigate, flash } = useStore();
    const schema = vocab?.dataset as DatasetSchema | null | undefined;
    const [frames, setFrames] = useState<DatasetFrame[] | null>(null);
    const [mode, setMode] = useState('vision');
    const [read, setRead] = useState(0);
    const [open, setOpen] = useState(false);
    const [sel, setSel] = useState<Sel>({});
    const [picked, setPicked] = useState(-1);
    const [axes, setAxes] = useState<string[]>([]);
    const [wide, setWide] = useState<string[]>([]);
    const [tile, setTile] = useState(150);
    const [det, setDet] = useState(-1);
    const [every, setEvery] = useState(false);
    const scroller = useRef<HTMLDivElement | null>(null);
    const rail = useRef<HTMLDivElement | null>(null);
    const [thumb, setThumb] = useState({ top: 0, h: 1 });
    const measure = useCallback(() => {
        const d = scroller.current;
        if (!d || !d.scrollHeight)
            return;
        setThumb({ top: d.scrollTop / d.scrollHeight, h: Math.min(1, d.clientHeight / d.scrollHeight) });
    }, []);
    useEffect(() => {
        const d = scroller.current;
        if (!open || !d)
            return;
        const ro = new ResizeObserver(measure);
        ro.observe(d);
        Array.from(d.children).forEach((c) => ro.observe(c));
        measure();
        return () => ro.disconnect();
    }, [open, every, measure]);
    const dragFrom = (e: React.PointerEvent, startTop: number) => {
        const d = scroller.current, r = rail.current;
        if (!d || !r)
            return;
        const y0 = e.clientY, per = d.scrollHeight / r.clientHeight;
        const move = (ev: PointerEvent) => { d.scrollTop = startTop + (ev.clientY - y0) * per; };
        const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
        window.addEventListener('pointermove', move);
        window.addEventListener('pointerup', up);
    };
    const thumbDown = (e: React.PointerEvent) => { e.stopPropagation(); e.preventDefault(); dragFrom(e, scroller.current?.scrollTop ?? 0); };
    const railDown = (e: React.PointerEvent) => {
        const d = scroller.current, r = rail.current;
        if (!d || !r)
            return;
        e.preventDefault();
        const at = (e.clientY - r.getBoundingClientRect().top) / r.clientHeight;
        d.scrollTop = at * d.scrollHeight - d.clientHeight / 2;
        dragFrom(e, d.scrollTop);
    };
    const cam = useMemo(() => {
        for (const tab of schema?.tabs ?? [])
            for (const s of tab.sections)
                if (s.widget === 'camera')
                    return s as Camera;
        return null;
    }, [schema]);
    useEffect(() => {
        for (const tab of schema?.tabs ?? [])
            for (const s of tab.sections)
                if (s.widget === 'ribbons') {
                    setAxes(s.tags);
                    return;
                }
        setAxes([]);
    }, [schema]);
    const load = useCallback(() => {
        api.get<{
            mode: string;
            items: DatasetFrame[];
            read: number;
        }>(`/api/dataset?category=${encodeURIComponent(cat)}`)
            .then((r) => { setFrames(r.items); setMode(r.mode); setRead(r.read); })
            .catch((e) => { setFrames([]); flash(String((e as Error)?.message ?? e)); });
    }, [cat, flash]);
    useEffect(() => { setFrames(null); setSel({}); setPicked(-1); setDet(-1); load(); }, [load]);
    const all = useMemo(() => frames ?? [], [frames]);
    const comp = useMemo(() => schema ? compute(all, sel, schema, axes, cam) : null, [all, sel, schema, axes, cam]);
    const view = useMemo(() => {
        if (!comp || !comp.act.length)
            return all.map((_, i) => i);
        const pf: number[] = [], cl: number[] = [], rest: number[] = [];
        all.forEach((_, i) => { if (i !== picked)
            (comp.cls[i] === 0 ? pf : comp.cls[i] === 1 ? cl : rest).push(i); });
        return picked >= 0 ? [picked, ...pf, ...cl, ...rest] : [...pf, ...cl, ...rest];
    }, [all, comp, picked]);
    const stats = useMemo(() => {
        const first: Record<string, Record<string, number>> = {}, freq: Record<string, Record<string, number>> = {};
        all.forEach((f, i) => {
            for (const [tag, v] of Object.entries(f.tags)) {
                const fr = freq[tag] ?? (freq[tag] = {}), fi = first[tag] ?? (first[tag] = {});
                fr[v] = (fr[v] ?? 0) + 1;
                if (fi[v] === undefined)
                    fi[v] = i;
            }
        });
        return { first, freq };
    }, [all]);
    const letGo = useCallback(() => { setSel({}); setPicked(-1); }, []);
    const pickFrom = useCallback((i: number) => {
        if (!schema)
            return;
        if (picked === i) {
            letGo();
            return;
        }
        const want = new Set<string>(axes);
        for (const tab of schema.tabs)
            for (const s of tab.sections) {
                if (s.widget === 'camera')
                    [s.side, s.distance, s.height, s.aim].forEach((x) => want.add(x));
                else if (s.widget === 'swatches' || (s.widget === 'cards' && s.size !== 'small'))
                    s.tags.forEach((x) => want.add(x));
            }
        const next: Sel = {};
        for (const tag of want) {
            const v = all[i]?.tags[tag];
            if (v !== undefined)
                next[tag] = [v];
        }
        setSel(next);
        setPicked(i);
    }, [schema, axes, all, picked, letGo]);
    const toggle = useCallback((tag: string, key: string, only: boolean) => {
        setPicked(-1);
        setSel((p) => {
            const cur = p[tag] ?? [];
            if (only) {
                const had = cur.length === 1 && cur[0] === key;
                return { ...p, [tag]: had ? [] : [key] };
            }
            return { ...p, [tag]: cur.includes(key) ? cur.filter((v) => v !== key) : [...cur, key] };
        });
    }, []);
    const setMany = useCallback((next: Sel) => { setPicked(-1); setSel((p) => ({ ...p, ...next })); }, []);
    const clearTags = useCallback((tags: string[]) => {
        setPicked(-1);
        setSel((p) => { const n = { ...p }; tags.forEach((x) => delete n[x]); return n; });
    }, []);
    useEffect(() => {
        const key = (e: KeyboardEvent) => {
            const el = e.target as HTMLElement;
            if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT')
                return;
            if (det >= 0) {
                if (e.key === 'ArrowRight' && det + 1 < view.length)
                    setDet(det + 1);
                else if (e.key === 'ArrowLeft' && det > 0)
                    setDet(det - 1);
                else if (e.key === 'Escape')
                    setDet(-1);
                return;
            }
            if (e.key === 'Escape')
                letGo();
        };
        document.addEventListener('keydown', key);
        return () => document.removeEventListener('keydown', key);
    }, [det, view.length, letGo]);
    if (!schema || !comp)
        return null;
    const P: Part = { schema, comp, sel, toggle, setMany, clearTags, stats, frames: all };
    const nPerfect = comp.act.length ? view.filter((i) => comp.cls[i] === 0).length : 0;
    const nClose = comp.act.length ? view.filter((i) => comp.cls[i] === 1).length : 0;
    const shown = det >= 0 && det < view.length ? all[view[det]!] : null;
    const star = async (f: DatasetFrame) => {
        try {
            await api.put(`/api/renders/${f.render_id}/star`, { starred: !f.starred });
            setFrames((xs) => (xs ?? []).map((x) => (x.render_id === f.render_id ? { ...x, starred: x.starred ? 0 : 1 } : x)));
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    };
    const remove = async (f: DatasetFrame) => {
        try {
            const r = await api.post<{
                cascade: string;
            }>('/api/renders/bulk-delete', { ids: [f.render_id], cascade: 'shot' });
            flash(r.cascade);
            setDet(-1);
            letGo();
            load();
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    };
    return (<div className="dset" style={{ position: 'absolute', inset: 0, display: 'flex', background: INK }}>
      {open && <Drawer P={P} cam={cam} axes={axes} setAxes={setAxes} wide={wide} setWide={setWide} every={every} setEvery={setEvery} box={scroller} onScroll={measure}/>}

      <div className={cx('handle', open && 'on')}>
        <button type="button" className="toggle" onClick={() => setOpen(!open)} title={t('dataset.drawer')} aria-expanded={open}>
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path d={open ? 'M9 2 L4 7 L9 12' : 'M5 2 L10 7 L5 12'} fill="none" stroke="currentColor" strokeWidth="2"/>
          </svg>
          <span>{t('dataset.drawer')}</span>
        </button>
        {open && thumb.h < 1 && (<div className="rail" ref={rail} onPointerDown={railDown}>
            <div className="thumb" style={{ top: `${thumb.top * 100}%`, height: `${thumb.h * 100}%` }} onPointerDown={thumbDown}/>
          </div>)}
      </div>

      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        <div className="bar">
          {comp.act.length > 0 && <>
            <span className="stat p">{t('dataset.perfect')}<b>{nPerfect}</b></span>
            <span className="stat c">{t('dataset.close')}<b>{nClose}</b></span>
          </>}
          <span className="hint">{t('dataset.frames', { n: all.length })}</span>
          <span className="hint">{mode === 'vision' ? t('dataset.reading', { n: read, total: all.length }) : t('dataset.source_brief')}</span>
          <span style={{ flex: 1 }}/>
          <input type="range" min={90} max={420} value={tile} title={t('dataset.size')} onChange={(e) => setTile(+e.target.value)}/>
          {comp.act.length > 0 && <button type="button" style={ghostBtn} onClick={letGo}>{t('dataset.clear')}</button>}
        </div>
        {frames && frames.length === 0 && <Empty text={t('dataset.empty')}/>}
        {frames && frames.length > 0 && comp.act.length > 0 && nPerfect + nClose === 0 && <Empty text={t('dataset.none_match')}/>}
        <Grid frames={all} view={view} comp={comp} picked={picked} tile={tile} onOpen={(k) => setDet(k)}/>
      </div>

      {shown && (<div onClick={() => setDet(-1)} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(8,6,5,.94)', display: 'flex' }}>
          <div style={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
            <img src={mediaUrl(shown.file_path)} alt="" style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain' }}/>
          </div>
          <div onClick={(e) => e.stopPropagation()} style={{ width: PANEL_W, flex: 'none', background: INK, borderLeft: `1px solid ${cream(0.12)}`, overflow: 'auto', padding: '16px 18px' }}>
            <div style={{ font: `600 11px ${mono}`, letterSpacing: '.12em', color: CREAM }}>
              {t('dataset.set', { n: shown.set_no ?? '' })} · {det + 1} / {view.length}
            </div>
            <div style={{ font: `13px/1.4 ${sans}`, color: cream(0.75), margin: '6px 0 12px' }}>{shown.title}</div>
            <div style={{ display: 'flex', gap: 8, marginBottom: 14 }}>
              <button type="button" style={{ ...ghostBtn, color: shown.starred ? AMBER : CREAM, fontWeight: shown.starred ? 700 : 400 }} onClick={() => star(shown)}>★</button>
              
              <button type="button" style={{ ...ghostBtn, color: picked === view[det] ? AMBER : CREAM, fontWeight: picked === view[det] ? 700 : 400 }} onClick={() => { pickFrom(view[det]!); setDet(-1); }}>{t('dataset.like_this')}</button>
              <button type="button" style={ghostBtn} onClick={() => navigate({ page: 'scenes', setViewId: shown.scene_id, sceneDrawerId: null }, t('nav.dataset'))}>
                {t('dataset.open_set')}
              </button>
              <button type="button" style={ghostBtn} onClick={() => remove(shown)}>{t('menu.delete_frame')}</button>
            </div>
            <div style={{ font: `9px ${mono}`, letterSpacing: '.18em', color: cream(0.42), marginBottom: 6 }}>
              {shown.source === 'vision' ? t('dataset.source_vision') : t('dataset.source_brief')}
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse', tableLayout: 'fixed' }}>
              <colgroup><col style={{ width: LABEL_W }}/><col /></colgroup>
              <thead><tr><th style={th}>{t('dataset.tag')}</th><th style={th}>{t('dataset.value')}</th></tr></thead>
              <tbody>
                {Object.keys(schema.tags).map((tag) => {
                const v = shown.tags[tag];
                if (v === undefined)
                    return null;
                const on = (sel[tag] ?? []).includes(v);
                return (<tr key={tag}>
                      <td style={td}>{schema.tags[tag]!.label}</td>
                      <td style={{ ...td, color: on ? AMBER : CREAM, fontWeight: on ? 700 : 400, cursor: 'pointer' }} onClick={() => toggle(tag, v, false)}>{valueLabel(schema, tag, v)}</td>
                    </tr>);
            })}
              </tbody>
            </table>
          </div>
        </div>)}
    </div>);
}
type Part = {
    schema: DatasetSchema;
    comp: Comp;
    sel: Sel;
    frames: DatasetFrame[];
    toggle: (tag: string, key: string, only: boolean) => void;
    setMany: (next: Sel) => void;
    clearTags: (tags: string[]) => void;
    stats: {
        first: Record<string, Record<string, number>>;
        freq: Record<string, Record<string, number>>;
    };
};
const valueLabel = (schema: DatasetSchema, tag: string, key: string) => schema.tags[tag]?.values.find((v) => v.key === key)?.label ?? key;
const picks = (sel: Sel, tag: string) => sel[tag] ?? [];
const sectionTags = (s: DatasetSection) => s.widget === 'camera' ? [s.side, s.distance, s.height, s.aim] : s.tags;
type BoxRef = React.MutableRefObject<HTMLDivElement | null>;
function Drawer({ P, cam, axes, setAxes, wide, setWide, every, setEvery, box, onScroll }: {
    P: Part;
    cam: Camera | null;
    axes: string[];
    setAxes: (a: string[]) => void;
    wide: string[];
    setWide: (w: string[]) => void;
    every: boolean;
    setEvery: (o: boolean) => void;
    box: BoxRef;
    onScroll: () => void;
}) {
    const parts = useRef<Record<string, HTMLElement | null>>({});
    const go = (id: string, isAll: boolean) => {
        if (isAll)
            setEvery(true);
        requestAnimationFrame(() => parts.current[id]?.scrollIntoView({ block: 'start', behavior: 'smooth' }));
    };
    const tabOn = (tab: DatasetSchema['tabs'][number]) => {
        const tags = tab.all ? Object.keys(P.schema.tags) : tab.sections.flatMap(sectionTags);
        return tags.some((x) => picks(P.sel, x).length);
    };
    return (<div className="drawer" ref={box} onScroll={onScroll}>
      <div className="nav">
        {P.schema.tabs.map((tab) => (<span key={tab.id} className={tabOn(tab) ? 'on' : undefined} onClick={() => go(tab.id, tab.all)}>{tab.label}</span>))}
      </div>
      {P.schema.tabs.map((tab) => tab.all ? (<details key={tab.id} ref={(el) => { parts.current[tab.id] = el; }} open={every} onToggle={(e) => { const o = (e.target as HTMLDetailsElement).open; if (o !== every)
            setEvery(o); }}>
          <summary>{t('dataset.every_tag')}</summary>
          {every ? <AllTags P={P}/> : null}
        </details>) : (<div key={tab.id} ref={(el) => { parts.current[tab.id] = el; }}>
          {tab.sections.map((s, k) => (<Section key={k} P={P} title={s.label} tags={s.widget === 'ribbons' ? axes : sectionTags(s)}>
              {s.widget === 'ribbons' && <Ribbons P={P} axes={axes} setAxes={setAxes} wide={wide} setWide={setWide} cam={cam}/>}
              {s.widget === 'camera' && <CameraDial P={P} cam={s}/>}
              {s.widget === 'cards' && (<div className={cx('cards', s.size ?? 'big', picks(P.sel, s.tags[0]!).length > 0 && 'has')}>
                  <Cards P={P} tag={s.tags[0]!} kind="card" cols={s.size === 'small' ? 5 : 0}/>
                </div>)}
              {s.widget === 'swatches' && (<div className={cx('tiles', picks(P.sel, s.tags[0]!).length > 0 && 'has')}>
                  <Cards P={P} tag={s.tags[0]!} kind="swatch" cols={4}/>
                </div>)}
            </Section>))}
        </div>))}
    </div>);
}
function Section({ P, title, tags, children }: {
    P: Part;
    title: string;
    tags: string[];
    children: React.ReactNode;
}) {
    const n = tags.filter((x) => picks(P.sel, x).length).length;
    return (<div className="sec">
      <h3><span className={n ? 'on' : undefined}>{title}</span>
        {n ? <span className="x" onClick={() => P.clearTags(tags)}>{t('dataset.clear_one')}</span> : null}</h3>
      {children}
    </div>);
}
type RNode = {
    k: string;
    n: number;
    of?: string[];
    h: number;
    y: number;
};
const short = (s: string, n: number) => s.length > n ? s.slice(0, Math.max(1, n - 1)) + '…' : s;
function Ribbons({ P, axes, setAxes, wide, setWide, cam }: {
    P: Part;
    axes: string[];
    setAxes: (a: string[]) => void;
    wide: string[];
    setWide: (w: string[]) => void;
    cam: Camera | null;
}) {
    const [hov, setHov] = useState<string | null>(null);
    const W = 600, H = 340, PAD = 110, NW = 10, GAPR = 6, MAXN = 7;
    const { frames, comp, sel, schema } = P;
    const base = frames.map((_, i) => i).filter((i) => !comp.offAx[i]);
    const cols = axes.map((tag) => {
        const c = new Map<string, number>();
        for (const i of base) {
            const k = frames[i]!.tags[tag] ?? '';
            c.set(k, (c.get(k) ?? 0) + 1);
        }
        let nodes: RNode[] = [...c.entries()].map(([k, n]) => ({ k, n, h: 0, y: 0 })).sort((a, b) => b.n - a.n);
        const mx = wide.includes(tag) ? 80 : MAXN;
        if (nodes.length > mx + 1) {
            const rest = nodes.slice(mx);
            nodes = nodes.slice(0, mx);
            nodes.push({ k: OTHER, n: rest.reduce((s, x) => s + x.n, 0), of: rest.map((x) => x.k), h: 0, y: 0 });
        }
        return { tag, nodes };
    });
    const nodeOf = (ci: number, v: string) => cols[ci]!.nodes.find((n) => n.k === v) ?? cols[ci]!.nodes.find((n) => n.k === OTHER);
    const total = base.length || 1, widest = Math.max(...cols.map((c) => c.nodes.length), 1);
    const gap = Math.min(GAPR, H * 0.3 / Math.max(1, widest - 1)), mh = Math.min(3, H * 0.12 / widest);
    const unit = Math.max(0, (H - gap * (widest - 1) - mh * widest) / total);
    const X = (i: number) => PAD + i * (W - PAD * 2 - NW) / Math.max(1, cols.length - 1);
    cols.forEach((col) => {
        const st = col.nodes.reduce((s, n) => s + Math.max(mh, n.n * unit), 0) + gap * (col.nodes.length - 1);
        let y = (H - st) / 2;
        col.nodes.forEach((n) => { n.h = Math.max(mh, n.n * unit); n.y = y; y += n.h + gap; });
    });
    const pinned = (ci: number, n: RNode): boolean | null => {
        const s = picks(sel, cols[ci]!.tag);
        if (!s.length)
            return null;
        return n.k === OTHER ? n.of!.some((k) => s.includes(k)) : s.includes(n.k);
    };
    const anyPin = cols.some((c) => picks(sel, c.tag).length);
    type Link = {
        a: number;
        s: RNode;
        t: RNode;
        n: number;
        d: string;
        on: boolean;
    };
    const links: Link[] = [];
    for (let a = 0; a < cols.length - 1; a++) {
        const lk = new Map<string, {
            s: RNode;
            t: RNode;
            n: number;
        }>();
        for (const i of base) {
            const s = nodeOf(a, frames[i]!.tags[cols[a]!.tag] ?? ''), tt = nodeOf(a + 1, frames[i]!.tags[cols[a + 1]!.tag] ?? '');
            if (!s || !tt)
                continue;
            const id = s.k + '|' + tt.k;
            let l = lk.get(id);
            if (!l)
                lk.set(id, l = { s, t: tt, n: 0 });
            l.n++;
        }
        const so: Record<string, number> = {}, to: Record<string, number> = {};
        cols[a]!.nodes.forEach((n) => { so[n.k] = n.y; });
        cols[a + 1]!.nodes.forEach((n) => { to[n.k] = n.y; });
        const sO = cols[a]!.nodes.map((n) => n.k), tO = cols[a + 1]!.nodes.map((n) => n.k);
        [...lk.values()].sort((x, y) => sO.indexOf(x.s.k) - sO.indexOf(y.s.k) || tO.indexOf(x.t.k) - tO.indexOf(y.t.k)).forEach((l) => {
            const h0 = l.s.h * l.n / Math.max(1, l.s.n), h1 = l.t.h * l.n / Math.max(1, l.t.n), y0 = so[l.s.k], y1 = to[l.t.k];
            so[l.s.k]! += h0;
            to[l.t.k]! += h1;
            const x0 = X(a) + NW, x1 = X(a + 1), mid = (x0 + x1) / 2;
            const on = pinned(a, l.s) !== false && pinned(a + 1, l.t) !== false;
            links.push({ a, s: l.s, t: l.t, n: l.n, on, d: `M${x0},${y0} C${mid},${y0} ${mid},${y1} ${x1},${y1} L${x1},${y1! + h1} C${mid},${y1! + h1} ${mid},${y0! + h0} ${x0},${y0! + h0} Z` });
        });
    }
    const name = (tag: string, n: RNode) => n.k === OTHER ? t('dataset.other') : n.k === '' ? t('dataset.not_tagged') : valueLabel(schema, tag, n.k);
    const keysOf = (n: RNode) => n.k === OTHER ? n.of! : n.k === '' ? [] : [n.k];
    const pinNode = (ci: number, n: RNode) => {
        const tag = cols[ci]!.tag;
        if (n.k === OTHER) {
            setWide([...wide, tag]);
            return;
        }
        const s = picks(sel, tag), ks = keysOf(n);
        const same = ks.length > 0 && ks.every((x) => s.includes(x)) && s.length === ks.length;
        P.setMany({ [tag]: same ? [] : ks });
    };
    const pinRibbon = (l: Link) => P.setMany({ [cols[l.a]!.tag]: keysOf(l.s), [cols[l.a + 1]!.tag]: keysOf(l.t) });
    const lit = (l: Link) => hov === `${l.a}:${l.s.k}` || hov === `${l.a + 1}:${l.t.k}`;
    const span = cols.length > 1 ? X(1) - X(0) : W;
    const room = (ci: number) => Math.floor(((ci === 0 ? X(0) : span - NW) - 16) / 5.6);
    const camTags = cam ? [cam.side, cam.distance, cam.height, cam.aim] : [];
    const choices = Object.keys(schema.tags).filter((x) => !camTags.includes(x));
    const txt = (size: number): React.CSSProperties => ({ font: `${size}px ${mono}` });
    return <>
    <div className="flowsel">{axes.map((tag, i) => (<select key={i} value={tag} style={{ left: `${((X(i) + NW / 2) / W * 100).toFixed(2)}%` }} onChange={(e) => { P.clearTags([tag]); setWide(wide.filter((x) => x !== tag)); setAxes(axes.map((x, j) => j === i ? e.target.value : x)); }}>
        {choices.map((o) => <option key={o} value={o} disabled={axes.includes(o) && o !== tag}>{schema.tags[o]!.label}</option>)}
      </select>))}</div>
    <svg viewBox={`0 0 ${W} ${H + 18}`} style={{ display: 'block', width: '100%' }} onMouseLeave={() => setHov(null)}>
      {links.map((l, k) => (<path key={k} d={l.d} fill={AMBER} fillOpacity={lit(l) ? 0.42 : l.on ? (anyPin ? 0.34 : 0.13) : 0.035} style={{ cursor: 'pointer' }} onClick={() => pinRibbon(l)}>
          <title>{`${name(cols[l.a]!.tag, l.s)} → ${name(cols[l.a + 1]!.tag, l.t)}: ${l.n}`}</title>
        </path>))}
      {cols.map((col, ci) => col.nodes.map((n) => {
            const p = pinned(ci, n), dim = anyPin && p === false, id = `${ci}:${n.k}`, h = hov === id;
            const lx = ci === 0 ? X(ci) - 8 : X(ci) + NW + 8, anchor = ci === 0 ? 'end' : 'start', nm = name(col.tag, n);
            const tall = n.h >= 11 || p || h;
            const ink = p ? AMBER : h ? CREAM : cream(dim ? 0.3 : 0.75);
            return (<g key={id} style={{ cursor: 'pointer' }} onClick={() => pinNode(ci, n)} onMouseEnter={() => setHov(id)}>
            <rect x={X(ci) - 3} y={n.y - 1} width={NW + 6} height={n.h + 2} fill="transparent"/>
            <rect x={X(ci)} y={n.y} width={NW} height={n.h} rx={2} fill={p ? AMBER : h ? CREAM : cream(dim ? 0.18 : 0.55)}/>
            <title>{`${nm}: ${n.n}`}</title>
            {tall ? (<text x={lx} y={n.y + n.h / 2 + (n.h > 24 ? -1 : 4)} textAnchor={anchor} style={{ font: `11px ${sans}`, fill: ink, fontWeight: p || h ? 700 : 400, textDecoration: n.k === OTHER ? 'underline' : 'none' }}>
                {short(n.k === OTHER ? `${nm} (${n.of!.length})` : nm, room(ci) - (n.h <= 24 ? String(n.n).length + 2 : 0))}
                {n.h <= 24 ? <tspan style={{ ...txt(9), fill: cream(0.4), fontWeight: 400 }}>{'  ' + n.n}</tspan> : null}
              </text>) : null}
            {n.h > 24 ? <text x={lx} y={n.y + n.h / 2 + 11} textAnchor={anchor} style={{ ...txt(9), fill: cream(0.4) }}>{n.n}</text> : null}
          </g>);
        }))}
      {cols.map((col, ci) => wide.includes(col.tag) ? (<text key={'w' + ci} x={X(ci) + NW / 2} y={H + 14} textAnchor="middle" style={{ ...txt(9), fill: AMBER, cursor: 'pointer', textDecoration: 'underline' }} onClick={() => setWide(wide.filter((x) => x !== col.tag))}>{t('dataset.fewer')}</text>) : null)}
    </svg>
  </>;
}
function arc(r0: number, r1: number, a0: number, a1: number) {
    const p = (r: number, a: number) => [r * Math.sin(a), -r * Math.cos(a)];
    const [x0, y0] = p(r1, a0), [x1, y1] = p(r1, a1), [x2, y2] = p(r0, a1), [x3, y3] = p(r0, a0);
    return `M${x0},${y0}A${r1},${r1} 0 0 1 ${x1},${y1}L${x2},${y2}A${r0},${r0} 0 0 0 ${x3},${y3}Z`;
}
function CameraDial({ P, cam }: {
    P: Part;
    cam: Camera;
}) {
    const { schema, frames, comp, sel } = P;
    const vals = (tag: string) => schema.tags[tag]?.values ?? [];
    const sideV = vals(cam.side), distV = vals(cam.distance), hV = vals(cam.height), aV = vals(cam.aim);
    const idx = (list: {
        key: string;
    }[], key: string | undefined) => key === undefined ? -1 : list.findIndex((v) => v.key === key);
    const sides = picks(sel, cam.side).map((k) => idx(sideV, k)), dists = picks(sel, cam.distance).map((k) => idx(distV, k));
    const G = new Map<string, number>();
    let mx = 1;
    frames.forEach((f, i) => {
        if (comp.offCam[i])
            return;
        const s = idx(sideV, f.tags[cam.side]), d = idx(distV, f.tags[cam.distance]);
        if (s < 0 || d < 0)
            return;
        const k = s + '|' + d, n = (G.get(k) ?? 0) + 1;
        G.set(k, n);
        if (n > mx)
            mx = n;
    });
    const pinDial = (s5: number, d: number) => {
        const same = sides.length === 1 && sides[0] === s5 && dists.length === 1 && dists[0] === d;
        P.setMany(same ? { [cam.side]: [], [cam.distance]: [] } : { [cam.side]: [sideV[s5]!.key], [cam.distance]: [distV[d]!.key] });
    };
    const step = 2 * Math.PI / 8, slices: React.ReactNode[] = [];
    for (let d = 0; d < 4; d++)
        for (let k = 0; k < 8; k++) {
            const r0 = 14 + d * 21, a0 = k * step - step / 2, s5 = SIDE8[k], n = G.get(s5 + '|' + d) ?? 0;
            const sideOn = sides.includes(s5!), hit = sideOn && (dists.length ? dists.includes(d) : true);
            const fill = hit && sides.length && dists.length ? BLUE
                : sideOn || (!sides.length && dists.includes(d)) ? 'rgba(110,143,216,.28)'
                    : cream(n ? +(0.05 + 0.25 * n / mx).toFixed(3) : 0.03);
            slices.push(<path key={`${d}:${k}`} d={arc(r0, r0 + 21, a0, a0 + step)} fill={fill} stroke={cream(0.22)} strokeWidth={0.6} style={{ cursor: 'pointer' }} onClick={() => pinDial(s5!, d)}>
        <title>{`${sideV[s5!]?.label}, ${distV[d]?.label}: ${n}`}</title>
      </path>);
            if (!n)
                slices.push(<text key={`z${d}:${k}`} x={(r0 + 10.5) * Math.sin(k * step)} y={-(r0 + 10.5) * Math.cos(k * step) + 2.5} textAnchor="middle" style={{ font: `7px ${mono}`, fill: RED, pointerEvents: 'none' }}>0</text>);
        }
    const hc = comp.counts[cam.height] ?? {}, ac = comp.counts[cam.aim] ?? {};
    const hs = picks(sel, cam.height), as = picks(sel, cam.aim);
    const top = 12, h = 212, y = (f: number) => top + f * h;
    const ring = (r: number) => hV[r]?.key ?? '';
    const label = (size: number, fill: string, bold = false): React.CSSProperties => ({ font: `${size}px ${mono}`, letterSpacing: '.12em', fill, fontWeight: bold ? 700 : 400, pointerEvents: 'none' });
    return (<div className="cam">
      <div>
        <svg viewBox="-118 -118 236 236" style={{ width: '100%', display: 'block' }}>
          <circle r={14} fill={cream(0.08)} stroke={cream(0.3)} strokeWidth={0.6}/>
          {slices}
          {([[0, 'dataset.dial_front'], [2, 'dataset.dial_side'], [4, 'dataset.dial_rear'], [6, 'dataset.dial_side']] as [
            number,
            string
        ][]).map(([k, key]) => (<text key={k} x={108 * Math.sin(k * step)} y={-108 * Math.cos(k * step) + 3} textAnchor="middle" style={{ font: `8px ${mono}`, fill: cream(0.4), pointerEvents: 'none' }}>{t(key)}</text>))}
        </svg>
      </div>
      <div style={{ paddingLeft: 30 }}>
        <svg viewBox="0 0 330 236" style={{ width: '100%', display: 'block' }}>
          {aV.slice(0, 4).map((v, i) => {
            const on = as.includes(v.key), n = ac[v.key] ?? 0, mid = y((PART[i]![0] + PART[i]![1]) / 2);
            return (<g key={v.key} style={{ cursor: 'pointer' }} onClick={() => P.toggle(cam.aim, v.key, true)}>
                <rect x={56} y={y(PART[i]![0]) + 1} width={180} height={(PART[i]![1] - PART[i]![0]) * h - 2} rx={5} fill={on ? 'rgba(110,143,216,.34)' : cream(0.03)} stroke={on ? BLUE : cream(0.08)} strokeWidth={0.7}/>
                <text x={228} y={mid + 3} textAnchor="end" style={label(8.5, on ? CREAM : cream(0.4), on)}>{v.label.toUpperCase()}</text>
                <text x={228} y={mid + 15} textAnchor="end" style={{ ...label(8, n ? cream(0.4) : RED), letterSpacing: 0 }}>{n}</text>
              </g>);
        })}
          {schema.figure ? (<image href={schema.figure} x={112 - h * 0.29 / 2} y={top} width={h * 0.29} height={h} preserveAspectRatio={MEET} opacity={0.9} style={{ pointerEvents: 'none' }}/>) : null}
          <line x1={26} y1={y(-0.01)} x2={26} y2={y(0.99)} stroke={cream(0.15)}/>
          {TRACK.map(([r, ty]) => {
            const on = hs.includes(ring(r)), n = hc[ring(r)] ?? 0;
            return (<g key={r} style={{ cursor: 'pointer' }} onClick={() => P.toggle(cam.height, ring(r), true)}>
                <circle cx={26} cy={y(ty)} r={12} fill="transparent"/>
                <circle cx={26} cy={y(ty)} r={on ? 7 : 4} fill={on ? BLUE : cream(0.28)}/>
                <text x={6} y={y(ty) + 3} textAnchor="end" style={{ ...label(8, n ? cream(0.45) : RED), letterSpacing: 0 }}>{n}</text>
                <title>{`${hV[r]?.label}: ${n}`}</title>
              </g>);
        })}
          {([[0, 'dataset.over', 8], [6, 'dataset.under', 202]] as [
            number,
            string,
            number
        ][]).map(([r, key, yy]) => {
            const on = hs.includes(ring(r)), n = hc[ring(r)] ?? 0;
            return (<g key={key} style={{ cursor: 'pointer' }} onClick={() => P.toggle(cam.height, ring(r), true)}>
                <rect x={248} y={yy} width={74} height={26} rx={5} fill={on ? 'rgba(110,143,216,.3)' : 'transparent'} stroke={on ? BLUE : cream(0.15)} strokeWidth={0.8}/>
                <text x={285} y={yy + 16.5} textAnchor="middle" style={label(8.5, on ? CREAM : cream(0.5), on)}>{`${t(key)} ${n}`}</text>
                <title>{`${hV[r]?.label}: ${n}`}</title>
              </g>);
        })}
        </svg>
      </div>
    </div>);
}
function cardGroups(P: Part, tag: string, cols: number): {
    vals: string[];
    other: boolean;
}[] {
    const fr = P.stats.freq[tag] ?? {}, s = picks(P.sel, tag);
    const all = (P.schema.tags[tag]?.values ?? []).map((v) => v.key);
    if (!cols)
        return all.map((v) => ({ vals: [v], other: false }));
    const seen = all.filter((v) => (fr[v] ?? 0) > 0 || s.includes(v));
    if (seen.length <= cols || seen.length % cols === 0)
        return seen.map((v) => ({ vals: [v], other: false }));
    const slots = cols * Math.floor(seen.length / cols);
    const keep = new Set([...seen].sort((a, b) => (fr[b] ?? 0) - (fr[a] ?? 0) || all.indexOf(a) - all.indexOf(b)).slice(0, slots - 1));
    return [...seen.filter((v) => keep.has(v)).map((v) => ({ vals: [v], other: false })), { vals: seen.filter((v) => !keep.has(v)), other: true }];
}
function Cards({ P, tag, kind, cols }: {
    P: Part;
    tag: string;
    kind: 'card' | 'swatch';
    cols: number;
}) {
    const s = picks(P.sel, tag), first = P.stats.first[tag] ?? {}, c = P.comp.counts[tag] ?? {};
    const values = P.schema.tags[tag]?.values ?? [];
    return <>{cardGroups(P, tag, cols).map(({ vals, other }) => {
            const v = values.find((x) => x.key === vals[0]);
            const name = other ? t('dataset.other') : v?.label ?? vals[0];
            const n = vals.reduce((sum, x) => sum + (c[x] ?? 0), 0), on = vals.every((x) => s.includes(x));
            const pi = vals.map((x) => first[x]).find((x) => x !== undefined);
            const img = pi !== undefined ? `url('${thumbUrl(P.frames[pi]!.file_path, 'wall')}')` : '';
            const click = () => {
                if (vals.length === 1) {
                    P.toggle(tag, vals[0]!, false);
                    return;
                }
                P.setMany({ [tag]: on ? s.filter((x) => !vals.includes(x)) : [...new Set([...s, ...vals])] });
            };
            const title = other ? vals.map((x) => values.find((y) => y.key === x)?.label ?? x).join(', ') : undefined;
            if (kind === 'swatch')
                return (<div key={other ? OTHER : vals[0]} title={title} className={cx('lt', on && 'sel', !n && 'zero')} onClick={click}>
        <div className="sw" style={img ? { backgroundImage: img } : undefined}>
          <i className={img ? '' : 'full'} style={{ background: (!other && v?.swatch) || '#2a2521' }}/>
        </div>
        <div className="nm"><span>{name}</span><span className="c">{n}</span></div>
      </div>);
            return (<div key={other ? OTHER : vals[0]} title={title} className={cx('card', on && 'sel', !n && 'zero')} onClick={click} style={img ? { backgroundImage: `linear-gradient(180deg,rgba(22,19,17,0) 40%,rgba(22,19,17,1)),${img}` } : undefined}>
        <div className="t">{name}</div><div className="c">{n}</div>
      </div>);
        })}</>;
}
function AllTags({ P }: {
    P: Part;
}) {
    const [open, setOpen] = useState<Record<string, boolean>>({});
    const seen = new Set<string>(), out: React.ReactNode[] = [];
    for (const tab of P.schema.tabs) {
        const tags = (tab.all ? [...tab.tags, ...Object.keys(P.schema.tags)] : tab.sections.flatMap(sectionTags))
            .filter((x, k, xs) => !seen.has(x) && xs.indexOf(x) === k);
        if (!tags.length)
            continue;
        out.push(<div key={'g' + tab.id} className="grp">{tab.label}</div>);
        for (const tag of tags) {
            seen.add(tag);
            const def = P.schema.tags[tag];
            if (!def)
                continue;
            const c = P.comp.counts[tag] ?? {}, s = picks(P.sel, tag);
            const isOpen = open[tag] !== undefined ? open[tag] : def.values.length <= 30;
            out.push(<div key={tag} className="fac">
          <h4 onClick={() => setOpen({ ...open, [tag]: !isOpen })}>
            <span>{def.label}{s.length ? <span className="on"> ({s.length})</span> : null}</span><span>{isOpen ? '−' : '+'}</span>
          </h4>
          {isOpen && def.values.map((v) => {
                    const n = c[v.key] ?? 0;
                    return (<div key={v.key} className={cx('v', s.includes(v.key) && 'sel', !n && 'zero')} onClick={() => P.toggle(tag, v.key, false)}>
                <span>{v.label}</span><span className="c">{n}</span>
              </div>);
                })}
        </div>);
        }
    }
    return <>{out}</>;
}
function Grid({ frames, view, comp, picked, tile, onOpen }: {
    frames: DatasetFrame[];
    view: number[];
    comp: Comp;
    picked: number;
    tile: number;
    onOpen: (k: number) => void;
}) {
    const el = useRef<HTMLDivElement>(null);
    const [box, setBox] = useState({ w: 1000, h: 800 });
    const [top, setTop] = useState(0);
    const back = useRef<number | null>(null), was = useRef(false), timer = useRef(0), over = useRef(-1);
    const [peek, setPeek] = useState<Peek | null>(null);
    const hide = () => { clearTimeout(timer.current); over.current = -1; setPeek(null); };
    const hover = (e: React.MouseEvent) => {
        const at = tileEl(e.target as HTMLElement), i = at ? +at.dataset.i! : -1;
        if (i === over.current)
            return;
        clearTimeout(timer.current);
        over.current = i;
        setPeek(null);
        if (!at || i < 0)
            return;
        timer.current = window.setTimeout(() => {
            const f = frames[i], ratio = f && f.width > 0 && f.height > 0 ? f.width / f.height : 0.667;
            setPeek(peekBox(i, at.getBoundingClientRect(), ratio));
        }, 260);
    };
    const L = useMemo(() => layout(view, (i) => {
        const f = frames[i];
        return f && f.width > 0 && f.height > 0 ? f.width / f.height : 0.667;
    }, Math.max(100, box.w - 24), tile), [view, frames, box.w, tile]);
    useLayoutEffect(() => {
        const g = el.current!;
        const ro = new ResizeObserver(() => setBox({ w: g.clientWidth, h: g.clientHeight }));
        ro.observe(g);
        setBox({ w: g.clientWidth, h: g.clientHeight });
        return () => ro.disconnect();
    }, []);
    const on = comp.act.length > 0;
    useLayoutEffect(() => {
        const g = el.current;
        if (!g || on === was.current)
            return;
        if (on) {
            back.current = g.scrollTop;
            g.scrollTop = 0;
        }
        else {
            g.scrollTop = back.current ?? 0;
            back.current = null;
        }
        was.current = on;
        setTop(g.scrollTop);
    }, [on]);
    useEffect(() => () => clearTimeout(timer.current), []);
    const pos = useMemo(() => { const m = new Map<number, number>(); view.forEach((i, k) => m.set(i, k)); return m; }, [view]);
    const [lo, hi] = visible(L.rows, top - 600, top + box.h + 600);
    const tiles: React.ReactNode[] = [];
    for (let r = lo; r <= hi; r++) {
        const row = L.rows[r];
        for (const it of row!.items) {
            const i = it.i, f = frames[i], c = on ? comp.cls[i] : 0;
            tiles.push(<div key={f!.render_id} className={cx('tile', on && `k${c}`, i === picked && 'me')} data-i={i} style={{ transform: `translate(${it.x}px,${row!.y}px)`, width: it.w, height: row!.h }}>
          <img decoding="async" draggable={false} src={thumbUrl(f!.file_path, tier(row!.h))} alt="" onLoad={(e) => e.currentTarget.classList.add('in')}/>
          {f!.starred ? <span className="st">★</span> : null}
          {on && c === 1 ? <span className="cl">{t('dataset.close')}</span> : null}
          {i === picked ? <span className="me">{t('dataset.selected')}</span> : null}
        </div>);
        }
    }
    const shown = peek ? frames[peek.i] : null;
    return (<div className="grid" ref={el} onScroll={(e) => { hide(); setTop((e.target as HTMLDivElement).scrollTop); }} onMouseOver={hover} onMouseLeave={hide} onClick={(e) => { const i = tileAt(e.target as HTMLElement); hide(); if (i >= 0)
        onOpen(pos.get(i) ?? 0); }}>
      <div style={{ position: 'relative', height: L.height }}>{tiles}</div>
      {peek && shown && (<div className="peek" style={{ left: peek.x, top: peek.y, width: peek.w, height: peek.h }}>
          <img decoding="async" src={thumbUrl(shown.file_path, 'grid')} alt=""/>
        </div>)}
    </div>);
}
const th: React.CSSProperties = { textAlign: 'left', font: `9px ${mono}`, letterSpacing: '.16em', color: cream(0.42), padding: '4px 4px 6px', borderBottom: `1px solid ${cream(0.1)}` };
const td: React.CSSProperties = { font: `11px/1.35 ${mono}`, color: cream(0.6), padding: '5px 4px', borderBottom: `1px solid ${cream(0.06)}`, overflowWrap: 'anywhere', verticalAlign: 'top' };
function Empty({ text }: {
    text: string;
}) {
    return <div style={{ font: `13px ${sans}`, color: cream(0.5), padding: 30 }}>{text}</div>;
}
