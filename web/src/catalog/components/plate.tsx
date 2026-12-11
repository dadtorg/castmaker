import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { copyText } from '../clipboard';
import { createPortal } from 'react-dom';
import { api, mediaUrl, thumbUrl, type Tier } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import type { BriefLines, Lane, PlateState, RenderRec } from '../types';
import { AMBER, CREAM, INK, cream, mono, placeholderGrad, primaryBtn, sans, serif } from '../ui';
export function useViewportActivation() {
    const ref = useRef<HTMLDivElement>(null);
    const [active, setActive] = useState(false);
    useEffect(() => {
        if (!ref.current || typeof IntersectionObserver === 'undefined') {
            setActive(true);
            return;
        }
        const observer = new IntersectionObserver(entries => {
            if (entries.some(entry => entry.isIntersecting)) {
                setActive(true);
                observer.disconnect();
            }
        }, { rootMargin: '600px' });
        observer.observe(ref.current);
        return () => observer.disconnect();
    }, []);
    return { ref, active };
}
const missingMedia = new Set<string>();
const askingMedia = new Map<string, Promise<boolean>>();
export function mediaIsMissing(url: string): Promise<boolean> {
    if (missingMedia.has(url))
        return Promise.resolve(true);
    let asked = askingMedia.get(url);
    if (asked === undefined) {
        asked = fetch(url, { cache: 'no-store' })
            .then((answer) => {
            if (answer.status === 404)
                missingMedia.add(url);
            return answer.status === 404;
        })
            .catch(() => false)
            .finally(() => askingMedia.delete(url));
        askingMedia.set(url, asked);
    }
    return asked;
}
const fresh = (url: string | null) => {
    const gone = url !== null && missingMedia.has(url);
    return { url, attempt: 0, cycle: 0, done: false, failed: gone, missing: gone };
};
export function useImageRecovery(url: string | null) {
    const [state, setState] = useState(() => fresh(url));
    if (state.url !== url)
        setState(fresh(url));
    const current = useRef(state);
    current.current = state;
    const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
    const retry = useCallback(() => {
        clearTimeout(timer.current);
        if (current.current.url !== null)
            missingMedia.delete(current.current.url);
        setState(prev => ({ ...prev, attempt: 0, cycle: prev.cycle + 1, done: false, failed: false, missing: false }));
    }, []);
    useEffect(() => {
        const recover = () => {
            if (document.visibilityState !== 'hidden' && current.current.failed && !current.current.missing)
                retry();
        };
        window.addEventListener('online', recover);
        document.addEventListener('visibilitychange', recover);
        return () => {
            clearTimeout(timer.current);
            window.removeEventListener('online', recover);
            document.removeEventListener('visibilitychange', recover);
        };
    }, [url, retry]);
    return {
        key: `${url}#${state.cycle}:${state.attempt}`,
        loaded: state.url === url && state.done,
        failed: state.url === url && state.failed,
        missing: state.url === url && state.missing,
        retry,
        onLoad: () => {
            clearTimeout(timer.current);
            setState(prev => prev.url === url ? { ...prev, done: true, failed: false } : prev);
        },
        onError: () => {
            clearTimeout(timer.current);
            if (url === null || state.url !== url)
                return;
            const attempt = state.attempt;
            void mediaIsMissing(url).then((gone) => {
                if (gone) {
                    setState(prev => prev.url === url ? { ...prev, done: false, failed: true, missing: true } : prev);
                    return;
                }
                setState(prev => prev.url === url ? { ...prev, done: false, failed: prev.attempt >= 8 } : prev);
                if (attempt >= 8)
                    return;
                const wait = Math.min(400 * 2 ** attempt, 6000) + Math.random() * 400;
                timer.current = setTimeout(() => {
                    setState(prev => prev.url === url ? { ...prev, attempt: prev.attempt + 1 } : prev);
                }, wait);
            });
        },
    };
}
export const RecoverableImage = React.forwardRef<HTMLImageElement, React.ImgHTMLAttributes<HTMLImageElement>>(function RecoverableImage({ src, onLoad, onError, ...props }, ref) {
    const recovery = useImageRecovery(src ?? null);
    return <><img {...props} ref={ref} key={recovery.key} src={recovery.missing ? undefined : src} onLoad={event => { recovery.onLoad(); onLoad?.(event); }} onError={event => { recovery.onError(); onError?.(event); }}/>
      {recovery.missing && <MissingImage file={src ?? null}/>}
      {recovery.failed && !recovery.missing && <button type="button" onPointerDown={event => event.stopPropagation()} onClick={event => { event.stopPropagation(); recovery.retry(); }} style={{ position: 'absolute', bottom: 8, left: 8, zIndex: 4 }}>{t('package.retry')}</button>}
    </>;
});
export function Frame({ src, seed, alt = '', fit = 'cover', eager = false, tier, radius, onClick, title, style, imgStyle, children, frameRef, }: {
    src?: string | null;
    seed: string;
    alt?: string;
    fit?: 'cover' | 'contain';
    eager?: boolean;
    tier?: Tier;
    radius?: number;
    onClick?: (e: React.MouseEvent) => void;
    title?: string;
    style?: React.CSSProperties;
    imgStyle?: React.CSSProperties;
    children?: React.ReactNode;
    frameRef?: React.Ref<HTMLDivElement>;
}) {
    const url = src ? (tier ? thumbUrl(src, tier) : mediaUrl(src)) : null;
    const recovery = useImageRecovery(url);
    const loaded = url !== null && recovery.loaded;
    return (<div ref={frameRef} onClick={onClick} title={title} style={{
            position: 'relative',
            overflow: 'hidden',
            background: placeholderGrad(seed),
            borderRadius: radius,
            ...style,
        }}>
      {url && !recovery.missing && (<img key={recovery.key} src={url} alt={alt} loading={eager ? 'eager' : 'lazy'} decoding="async" draggable={false} ref={(node) => {
                if (node?.complete && node.naturalWidth > 0 && !recovery.loaded)
                    recovery.onLoad();
            }} onLoad={recovery.onLoad} onError={recovery.onError} style={{
                position: 'absolute',
                inset: 0,
                width: '100%',
                height: '100%',
                display: 'block',
                objectFit: fit,
                objectPosition: fit === 'cover' ? 'center top' : undefined,
                opacity: loaded ? 1 : 0,
                transition: 'opacity .22s ease',
                ...imgStyle,
            }}/>)}
      {!loaded && url && !recovery.failed && <Shimmer />}
      {recovery.missing && <MissingImage file={src ?? null}/>}
      {recovery.failed && !recovery.missing && <button type="button" onClick={event => { event.stopPropagation(); recovery.retry(); }} style={{ position: 'absolute', bottom: 8, left: 8, zIndex: 4 }}>{t('package.retry')}</button>}
      {children}
    </div>);
}
export function MissingImage({ file }: {
    file: string | null;
}) {
    const [asked, setAsked] = useState<'' | 'asking' | 'queued' | string>('');
    const renderAgain = (event: React.MouseEvent) => {
        event.stopPropagation();
        if (file === null || asked === 'asking' || asked === 'queued')
            return;
        setAsked('asking');
        api.post('/api/renders/render-again', { file })
            .then(() => setAsked('queued'))
            .catch((cause: unknown) => setAsked(cause instanceof Error && cause.message ? cause.message : t('media.render_again_failed')));
    };
    const said = asked === 'queued' ? t('media.queued') : asked !== '' && asked !== 'asking' ? asked : '';
    return (<div role="status" style={{ position: 'absolute', top: 8, left: 8, right: 8, zIndex: 3, display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 6 }}>
      <span style={{ font: `600 8.5px ${mono}`, letterSpacing: '.14em', color: CREAM, background: 'rgba(29,25,22,.82)', border: `1px dashed ${cream(0.5)}`, borderRadius: 4, padding: '4px 7px', textTransform: 'uppercase' }}>{t('media.missing')}</span>
      {file !== null && asked !== 'queued' && (<button type="button" onPointerDown={event => event.stopPropagation()} onClick={renderAgain} disabled={asked === 'asking'} style={{ font: `600 8.5px ${mono}`, letterSpacing: '.14em', color: AMBER, background: 'rgba(29,25,22,.82)', border: `1px solid ${AMBER}`, borderRadius: 99, padding: '5px 10px', cursor: 'pointer', textTransform: 'uppercase' }}>{t('media.render_again')}</button>)}
      {said !== '' && <span style={{ font: `8.5px ${mono}`, color: CREAM, background: 'rgba(29,25,22,.82)', borderRadius: 4, padding: '3px 6px' }}>{said}</span>}
    </div>);
}
function Shimmer() {
    return (<div className="castden-shimmer" style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}/>);
}
const warmedMedia = new Set<string>();
const warmingMedia = new Map<string, HTMLImageElement>();
export function preloadMedia(paths: (string | null | undefined)[]): void {
    const wanted = new Set(paths.filter((path): path is string => !!path).slice(0, 2));
    for (const [path, img] of warmingMedia) {
        if (wanted.has(path))
            continue;
        img.onload = null;
        img.onerror = null;
        img.removeAttribute('src');
        warmingMedia.delete(path);
    }
    for (const path of wanted) {
        if (warmedMedia.has(path) || warmingMedia.has(path))
            continue;
        const img = new Image();
        img.decoding = 'async';
        img.fetchPriority = 'low';
        warmingMedia.set(path, img);
        img.onload = () => {
            warmingMedia.delete(path);
            warmedMedia.add(path);
            if (warmedMedia.size > 128)
                warmedMedia.delete(warmedMedia.values().next().value!);
        };
        img.onerror = () => { warmingMedia.delete(path); };
        img.src = mediaUrl(path);
    }
}
export function AxisOptions({ axis, current, }: {
    axis: {
        options: string[];
        groups?: {
            label: string;
            options: string[];
        }[];
    };
    current?: string;
}) {
    const known = current ? axis.options.includes(current) : true;
    return (<>
      {axis.groups
            ? axis.groups.map((group) => (<optgroup key={group.label} label={group.label}>
              {group.options.map((option) => (<option key={option} value={option}>{option}</option>))}
            </optgroup>))
            : axis.options.map((option) => (<option key={option} value={option}>{option}</option>))}
      {current && !known && <option value={current}>{current}</option>}
    </>);
}
export function PromptPeek({ prompt, corner = 'br', }: {
    prompt: string;
    negative?: string;
    meta?: string;
    corner?: 'br' | 'bl';
}) {
    const [copied, setCopied] = useState(false);
    const badgeRef = useRef<HTMLButtonElement>(null);
    if (!prompt?.trim())
        return null;
    const copy = async (event: React.MouseEvent) => {
        event.stopPropagation();
        try {
            await copyText(prompt);
            setCopied(true);
            setTimeout(() => setCopied(false), 1400);
        }
        catch {
            setCopied(false);
        }
    };
    return (<div style={{
            position: 'absolute', [corner === 'br' ? 'right' : 'left']: 8, bottom: 8,
            zIndex: 5, display: 'flex', gap: 5,
        }}>
      
      <button ref={badgeRef} type="button" aria-label={t('plate.copy_that_made')} title={t('plate.copy_the_prompt')} onClick={(e) => { e.stopPropagation(); void copy(e); }} style={{
            cursor: 'pointer', width: 26, height: 26, borderRadius: 5,
            display: 'grid', placeItems: 'center',
            background: 'rgba(12,10,8,.72)', backdropFilter: 'blur(6px)',
            border: `1px solid ${copied ? AMBER : cream(0.22)}`,
            color: copied ? AMBER : cream(0.7),
            font: `600 10px ${mono}`, padding: 0,
        }}>
        {copied ? '✓' : '¶'}
      </button>

    </div>);
}
export function HoverPlate({ src, seed, label, sub, width = 30, height = 38, dim = false, peek = 300, onClick, selected = false, }: {
    src: string | null;
    seed: string;
    label: string;
    sub?: string | null;
    width?: number;
    height?: number;
    dim?: boolean;
    peek?: number;
    onClick?: () => void;
    selected?: boolean;
}) {
    const ref = useRef<HTMLDivElement>(null);
    const [box, setBox] = useState<PeekBox | null>(null);
    const [open, setOpen] = useState(false);
    const place = useCallback(() => {
        if (ref.current)
            setBox(measure(ref.current, peek));
    }, [peek]);
    useLayoutEffect(() => {
        if (!open)
            return;
        place();
        window.addEventListener('scroll', place, true);
        window.addEventListener('resize', place);
        return () => {
            window.removeEventListener('scroll', place, true);
            window.removeEventListener('resize', place);
        };
    }, [open, place]);
    return (<Frame src={src} seed={seed} alt={label} title={label} radius={3} tier="wall" style={{
            width, height, flex: 'none',
            border: selected
                ? `2px solid ${CREAM}`
                : `1px solid ${cream(open ? 0.5 : 0.16)}`,
            opacity: dim ? 0.35 : 1,
            cursor: onClick ? 'pointer' : src ? 'zoom-in' : 'default',
        }}>
      <div ref={ref} onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} onClick={onClick} style={{ position: 'absolute', inset: 0, zIndex: 1 }}/>
      {open && src && box && createPortal(<div style={{
                position: 'fixed', zIndex: 120, left: box.left, width: box.width,
                ...(box.placeAbove ? { bottom: box.offset } : { top: box.offset }),
                background: '#15120F', border: `1px solid ${cream(0.22)}`, borderRadius: 8,
                boxShadow: '0 26px 70px rgba(0,0,0,.75)', padding: 9,
                display: 'flex', flexDirection: 'column', gap: 7, pointerEvents: 'none',
            }}>
          <img src={thumbUrl(src, 'grid')} alt={label} style={{
                width: '100%', maxHeight: box.maxHeight - 54, objectFit: 'contain',
                borderRadius: 4, display: 'block', background: '#0C0A08',
            }}/>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
            <span style={{ font: `italic 500 13.5px ${serif}`, color: CREAM }}>{label}</span>
            {sub && (<span style={{ font: `8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.4) }}>
                {sub}
              </span>)}
          </div>
        </div>, document.body)}
    </Frame>);
}
interface PeekBox {
    left: number;
    width: number;
    offset: number;
    placeAbove: boolean;
    maxHeight: number;
}
const GUTTER = 12;
const GAP = 8;
function measure(anchor: HTMLElement, preferredWidth = 420): PeekBox {
    const r = anchor.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const width = Math.min(preferredWidth, vw - GUTTER * 2);
    const left = Math.max(GUTTER, Math.min(r.right - width, vw - GUTTER - width));
    const spaceAbove = r.top - GUTTER - GAP;
    const spaceBelow = vh - r.bottom - GUTTER - GAP;
    const placeAbove = spaceAbove >= spaceBelow;
    return {
        left,
        width,
        placeAbove,
        offset: placeAbove ? vh - r.top + GAP : r.bottom + GAP,
        maxHeight: Math.max(180, Math.min(460, placeAbove ? spaceAbove : spaceBelow)),
    };
}
export function Lightbox({ render, caption, prompt, link, actions, panel, onPrev, onNext, onImageContextMenu, onClose, }: {
    render: RenderRec;
    caption?: string;
    prompt?: string;
    link?: {
        label: string;
        title?: string;
        onClick: () => void;
    };
    actions?: React.ReactNode;
    panel?: {
        node: React.ReactNode;
        onClose: () => void;
    };
    onPrev?: () => void;
    onNext?: () => void;
    onImageContextMenu?: (ev: React.MouseEvent) => void;
    onClose: () => void;
}) {
    useEscapeLayer(true, panel ? panel.onClose : onClose);
    useEffect(() => {
        if (!onPrev && !onNext)
            return;
        const onKey = (event: KeyboardEvent) => {
            const target = event.target;
            if (target instanceof HTMLElement
                && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
                return;
            if (event.key === 'ArrowLeft' && onPrev)
                onPrev();
            else if (event.key === 'ArrowRight' && onNext)
                onNext();
            else
                return;
            event.preventDefault();
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onPrev, onNext]);
    const pill: React.CSSProperties = {
        cursor: 'pointer', border: `1px solid ${cream(0.25)}`, background: 'transparent',
        color: cream(0.75), font: `600 8.5px ${mono}`, letterSpacing: '.14em',
        padding: '5px 11px', borderRadius: 99,
    };
    const arrow: React.CSSProperties = {
        position: 'absolute', top: '50%', transform: 'translateY(-50%)',
        cursor: 'pointer', font: `26px ${serif}`, color: cream(0.5), padding: 20,
    };
    return (<div onClick={onClose} style={{
            position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(6,5,4,.93)',
            display: 'flex', flexDirection: 'column', alignItems: 'center',
            justifyContent: 'center', gap: 14, padding: 28, cursor: 'zoom-out',
        }}>
      <img src={mediaUrl(render.file_path)} alt={caption ?? ''} onClick={(e) => e.stopPropagation()} onContextMenu={onImageContextMenu} style={{
            maxWidth: '100%', maxHeight: 'calc(100vh - 150px)', objectFit: 'contain',
            boxShadow: '0 40px 120px rgba(0,0,0,.8)', cursor: 'default',
        }}/>
      <div onClick={(e) => e.stopPropagation()} style={{ display: 'flex', alignItems: 'center', gap: 14, cursor: 'default' }}>
        {caption && (<span style={{ font: `italic 500 15px ${serif}`, color: cream(0.8) }}>{caption}</span>)}
        <span style={{ font: `8.5px ${mono}`, letterSpacing: '.14em', color: cream(0.4) }}>
          REV {render.revision} · {render.width}×{render.height} · SEED {render.seed} · {render.provider}
        </span>
        {prompt && (<button type="button" onClick={() => copyText(prompt).catch(() => undefined)} style={pill}>{t('action.copy_prompt')}</button>)}
        {link && (<button type="button" title={link.title} onClick={link.onClick} style={pill}>
            {link.label}
          </button>)}
        {actions}
      </div>
      <div style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.3) }}>
        {t('plate.click_anywhere_close')}
        {(onPrev || onNext) ? ` · ${t('plate.arrows_step')}` : null}
      </div>

      
      {onPrev && (<div onClick={(e) => { e.stopPropagation(); onPrev(); }} style={{ ...arrow, left: 14 }}>‹</div>)}
      {onNext && (<div onClick={(e) => { e.stopPropagation(); onNext(); }} style={{ ...arrow, right: 14 }}>›</div>)}

      
      {panel && (<div onClick={(e) => e.stopPropagation()} onKeyDown={(e) => {
                if (e.key !== 'Escape')
                    return;
                e.stopPropagation();
                panel.onClose();
            }} style={{ position: 'absolute', left: 0, right: 0, bottom: 0, zIndex: 5, cursor: 'default' }}>
          {panel.node}
        </div>)}
    </div>);
}
const DRAFT_KEY = 'castden.brief';
function readDraft(key: string): string | null {
    try {
        return localStorage.getItem(key);
    }
    catch {
        return null;
    }
}
function writeDraft(key: string, text: string | null): void {
    try {
        if (text === null)
            localStorage.removeItem(key);
        else
            localStorage.setItem(key, text);
    }
    catch {
    }
}
const REWRITE_KEY = 'castden.brief_rewrite';
export const SET_SPEC_KEY = 'castden.newset';
export function rememberedBrief(category: string): string {
    try {
        const parsed = JSON.parse(localStorage.getItem(`${SET_SPEC_KEY}.${category}`) || 'null');
        return parsed && typeof parsed.brief === 'string' ? parsed.brief : '';
    }
    catch {
        return '';
    }
}
export function rememberBrief(category: string, brief: string): void {
    const key = `${SET_SPEC_KEY}.${category}`;
    let kept: object = {};
    try {
        const parsed = JSON.parse(localStorage.getItem(key) || 'null');
        if (parsed && typeof parsed === 'object')
            kept = parsed;
    }
    catch {
    }
    try {
        localStorage.setItem(key, JSON.stringify({ ...kept, brief }));
    }
    catch {
    }
}
export interface BriefContext {
    intensity: number;
    frames?: number;
    otype?: string;
    attributes?: Record<string, unknown>;
    place?: boolean;
    opening?: boolean;
    aspect?: string;
}
export function rollsOpening(lines: BriefLines, context: BriefContext): boolean {
    const shapes = lines.moments_ratios;
    return !!context.opening || (!!shapes?.length && !!context.aspect && !shapes.includes(context.aspect));
}
function axisValue(source: string, context: BriefContext): unknown {
    if (source === 'outfit.otype')
        return context.otype;
    const prefix = 'card.attributes.';
    return source.startsWith(prefix) ? context.attributes?.[source.slice(prefix.length)] : undefined;
}
export function fittingLines(lines: BriefLines, context: BriefContext): BriefLines['lines'] {
    const asks: {
        key: string;
        group: string;
    }[] = [];
    for (const axis of lines.axes) {
        const value = axisValue(axis.source, context);
        const group = Object.keys(axis.groups).find((g) => axis.groups[g]!.includes(String(value)));
        if (group)
            asks.push({ key: axis.key, group });
    }
    const placeless = lines.lines.filter((line) => line.placeless);
    const kind = context.place && placeless.length ? placeless
        : lines.lines.filter((line) => !line.placeless);
    const rung = kind.filter((line) => (line.fits.intensity ?? []).includes(context.intensity));
    const opening = rollsOpening(lines, context);
    const sized = rung.filter((line) => line.pool || (!opening && line.fits.frames && context.frames !== undefined
        && line.fits.frames.includes(context.frames)));
    const atRung = sized.length ? sized : rung.filter((line) => !line.fits.frames);
    for (let kept = asks.length; kept > 0; kept--) {
        const fit = atRung.filter((line) => asks.slice(0, kept).every(({ key, group }) => !line.fits[key] || line.fits[key].includes(group)));
        if (fit.length)
            return fit;
    }
    return atRung;
}
export function frameParts(frames: number): ('moments' | 'close' | 'end')[] {
    return Array.from({ length: frames }, (_, k) => {
        const i = k + 1;
        return i === frames ? 'end' : i % 3 === 0 ? 'close' : 'moments';
    });
}
export function composeLine(line: BriefLines['lines'][number], frames: number | undefined, random: () => number = Math.random): string {
    if (!line.pool)
        return line.text;
    const parts = frameParts(Math.max(1, Math.min(12, frames ?? 6)));
    const bag = { moments: [...line.pool.moments], close: [...line.pool.close], end: [...line.pool.end] };
    const moments = parts.map((part) => {
        const from = bag[part].length ? bag[part] : bag.moments.length ? bag.moments : bag.close;
        return from.splice(Math.floor(random() * from.length), 1)[0];
    });
    return [line.text, ...moments.map((m, i) => `Frame ${i + 1}: ${m}`)].join('\n');
}
export function climbSpans(frames: number): [
    number,
    number,
    number
][] {
    const n = Math.max(1, Math.min(12, Math.trunc(frames)));
    const before = n - 1;
    const runs = before >= 3 ? 3 : before;
    const steps = ({ 3: [0, 1, 2], 2: [0, 2], 1: [0], 0: [] } as Record<number, number[]>)[runs]!;
    const spans: [
        number,
        number,
        number
    ][] = [];
    let first = 1;
    steps.forEach((step, k) => {
        const size = Math.floor(before / runs) + (k < before % runs ? 1 : 0);
        spans.push([first, first + size - 1, step]);
        first += size;
    });
    return [...spans, [n, n, 3]];
}
export function composeFree(line: BriefLines['lines'][number], frames: number | undefined): string {
    if (!line.free)
        return line.text;
    const rows = climbSpans(frames ?? 6).map(([a, b, step]) => a === b ? `Frame ${a}: ${line.free!.climb[step]}` : `Frames ${a} to ${b}: ${line.free!.climb[step]}`);
    return [line.free.text, ...rows].join('\n');
}
const rolled = new WeakMap<BriefLines, Set<string>>();
export function rollLine(lines: BriefLines, context: BriefContext, current: string, random: () => number = Math.random): string {
    const fit = fittingLines(lines, context);
    const open = fit.filter((line) => !current.trim().startsWith(line.text)
        && !(line.free && current.trim().startsWith(line.free.text)));
    const from = open.length ? open : fit;
    if (!from.length)
        return '';
    const seen = rolled.get(lines) ?? new Set<string>();
    rolled.set(lines, seen);
    let fresh = from.filter((line) => !seen.has(line.id));
    if (!fresh.length) {
        for (const line of from)
            seen.delete(line.id);
        fresh = from;
    }
    const line = fresh[Math.floor(random() * fresh.length)]!;
    seen.add(line.id);
    return rollsOpening(lines, context) ? composeFree(line, context.frames) : composeLine(line, context.frames, random);
}
export function BriefDice({ lines, context, current, disabled, onRoll }: {
    lines?: BriefLines;
    context: BriefContext;
    current: string;
    disabled?: boolean;
    onRoll: (idea: string) => void;
}) {
    if (!lines?.lines.length)
        return null;
    return (<button type="button" disabled={disabled} title={t('plate.brief_dice')} aria-label={t('plate.brief_dice')} onClick={() => onRoll(rollLine(lines, context, current))} style={{
            flex: 'none', width: 28, height: 28, padding: 0, display: 'grid', placeItems: 'center',
            cursor: disabled ? 'not-allowed' : 'pointer', background: 'transparent',
            border: `1px solid ${cream(0.2)}`, borderRadius: 6, color: cream(0.65),
        }}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        <rect x="1.5" y="1.5" width="13" height="13" rx="2.5" fill="none" stroke="currentColor"/>
        {[[5, 5], [11, 5], [8, 8], [5, 11], [11, 11]].map(([x, y]) => (<circle key={`${x}-${y}`} cx={x} cy={y} r="1.15" fill="currentColor"/>))}
      </svg>
    </button>);
}
export function BriefDialog({ title, kicker, value, cacheKey, busy, offersRewrite, remembered, lines, briefContext, onRun, onClose, }: {
    title: string;
    kicker: string;
    value: string;
    cacheKey: string;
    busy: boolean;
    offersRewrite?: boolean;
    remembered?: string;
    lines?: BriefLines;
    briefContext?: BriefContext;
    onRun: (brief: string, rewrite: boolean) => void;
    onClose: () => void;
}) {
    const storageKey = `${DRAFT_KEY}.${cacheKey}`;
    const [opened] = useState(() => {
        const cached = readDraft(storageKey);
        if (cached !== null && cached !== value)
            return { text: cached, restored: true, recalled: false };
        if (!value.trim() && remembered?.trim())
            return { text: remembered, restored: false, recalled: true };
        return { text: value, restored: false, recalled: false };
    });
    const [draft, setDraft] = useState(opened.text);
    const [restored, setRestored] = useState(opened.restored);
    const [recalled, setRecalled] = useState(opened.recalled);
    const [rewrite, setRewrite] = useState(() => readDraft(REWRITE_KEY) === '1');
    const chooseRewrite = (on: boolean) => {
        setRewrite(on);
        writeDraft(REWRITE_KEY, on ? '1' : '0');
    };
    const type = (next: string) => {
        setDraft(next);
        setRestored(false);
        setRecalled(false);
        writeDraft(storageKey, next === value ? null : next);
    };
    const discard = () => {
        writeDraft(storageKey, null);
        setDraft(value);
        setRestored(false);
        setRecalled(false);
    };
    useEscapeLayer(!busy, onClose);
    return (<div style={{
            position: 'fixed', inset: 0, zIndex: 80, background: 'rgba(6,5,4,.78)',
            display: 'grid', placeItems: 'center', padding: 24,
        }}>
      
      <div style={{
            width: 'min(620px, 94vw)', background: '#1D1916',
            border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.7)', padding: '22px 24px 20px',
            display: 'flex', flexDirection: 'column', gap: 14,
        }}>
        <div>
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.4) }}>
            {kicker}
          </div>
          <div style={{ font: `italic 500 24px ${serif}`, color: CREAM, marginTop: 4 }}>
            {title}
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
          <p style={{ margin: 0, font: `12.5px/1.6 ${sans}`, color: cream(0.5), maxWidth: '54ch' }}>{t('plate.brief_placeholder')}</p>
          {briefContext && <BriefDice lines={lines} context={briefContext} current={draft} disabled={busy} onRoll={type}/>}
        </div>

        <textarea autoFocus disabled={busy} value={draft} onChange={(e) => type(e.target.value)} placeholder={t('plate.brief_example')} style={{
            width: '100%', boxSizing: 'border-box', minHeight: 132,
            background: cream(0.05), border: `1px solid ${cream(0.16)}`, borderRadius: 7,
            color: busy ? cream(0.4) : CREAM, font: `italic 400 16px/1.6 ${serif}`,
            padding: '13px 15px', resize: 'vertical',
        }}/>

        
        {(restored || recalled) && (<div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: -6 }}>
            <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: AMBER }}>
              {t(recalled ? 'plate.brief_remembered' : 'plate.draft_restored')}
            </span>
            <button type="button" onClick={discard} style={{
                cursor: 'pointer', background: 'transparent',
                border: `1px solid ${cream(0.2)}`, borderRadius: 99,
                color: cream(0.55), font: `600 8.5px ${mono}`,
                letterSpacing: '.14em', padding: '4px 10px',
            }}>{t('action.discard_draft')}</button>
          </div>)}

        
        {offersRewrite && (<label style={{
                display: 'flex', alignItems: 'flex-start', gap: 9,
                cursor: busy ? 'default' : 'pointer',
                border: `1px solid ${rewrite ? cream(0.22) : cream(0.12)}`,
                borderLeft: `2px solid ${rewrite ? AMBER : cream(0.2)}`,
                borderRadius: 6, padding: '11px 13px',
            }}>
            <input type="checkbox" disabled={busy} checked={rewrite} onChange={(e) => chooseRewrite(e.target.checked)} style={{ marginTop: 2, accentColor: AMBER }}/>
            <span style={{ font: `12.5px/1.55 ${sans}`, color: CREAM }}>
              {t('plate.rewrite_all')}
              <span style={{ display: 'block', color: cream(0.45), marginTop: 3 }}>
                {rewrite ? t('plate.rewrite_all_on') : t('plate.rewrite_all_off')}
              </span>
            </span>
          </label>)}

        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <button type="button" disabled={busy || !draft.trim()} onClick={() => onRun(draft, Boolean(offersRewrite) && rewrite)} style={{
            ...primaryBtn,
            opacity: busy || !draft.trim() ? 0.45 : 1,
            cursor: busy || !draft.trim() ? 'not-allowed' : 'pointer',
        }}>
            {busy ? t('action.writing') : t('action.write_and_render')}
          </button>
          <button type="button" disabled={busy} onClick={onClose} style={{
            cursor: busy ? 'not-allowed' : 'pointer', background: 'transparent',
            border: 'none', color: cream(0.45), font: `600 9px ${mono}`,
            letterSpacing: '.14em', padding: '9px 6px',
        }}>{t('action.cancel')}</button>
          <div style={{ flex: 1 }}/>
          
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.3) }}>{t('plate.fields_lock')}</span>
        </div>
      </div>
    </div>);
}
const PENDING_CEILING_MS = 15000;
export function useStarting(busyLane: Lane | null) {
    const [starting, setStarting] = useState(false);
    useEffect(() => {
        if (busyLane)
            setStarting(false);
    }, [busyLane]);
    useEffect(() => {
        if (!starting)
            return;
        const timer = setTimeout(() => setStarting(false), PENDING_CEILING_MS);
        return () => clearTimeout(timer);
    }, [starting]);
    return [starting, setStarting] as const;
}
export function PlateAction({ plate, busyLane, disabled, onGenerate, onRegenerate, }: {
    plate: PlateState | undefined;
    busyLane: Lane | null;
    disabled?: boolean;
    onGenerate: () => Promise<unknown>;
    onRegenerate: () => Promise<unknown>;
}) {
    const state = plate ?? { status: 'absent', action: 'generate', stale: true, has_prompt: false, has_render: false };
    const regenerate = state.action === 'regenerate';
    const [pending, setPending] = useState(false);
    useEffect(() => {
        if (busyLane)
            setPending(false);
    }, [busyLane]);
    useEffect(() => {
        if (!pending)
            return;
        const timer = setTimeout(() => setPending(false), PENDING_CEILING_MS);
        return () => clearTimeout(timer);
    }, [pending]);
    const busy = busyLane !== null || pending;
    const run = async () => {
        if (busy || disabled)
            return;
        setPending(true);
        try {
            const result = await (regenerate ? onRegenerate() : onGenerate());
            if (result === null || result === undefined)
                setPending(false);
        }
        catch {
            setPending(false);
        }
    };
    const label = busyLane === 'writer' ? t('action.writing')
        : busyLane === 'render' ? t('action.rendering')
            : pending ? t('action.starting')
                : regenerate ? t('action.regenerate') : t('action.generate');
    return (<div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
      <button type="button" disabled={disabled || busy} onClick={run} style={{
            ...primaryBtn,
            background: regenerate ? 'transparent' : CREAM,
            color: regenerate ? cream(0.85) : INK,
            border: regenerate ? `1px solid ${cream(0.3)}` : 'none',
            opacity: disabled || busy ? 0.5 : 1,
            cursor: disabled || busy ? 'not-allowed' : 'pointer',
        }}>
        {label}
      </button>

      {!busy && state.stale && state.has_prompt && (<span style={{
                font: `9px ${mono}`, letterSpacing: '.08em', color: AMBER,
                border: `1px solid rgba(217,164,65,.4)`, background: 'rgba(217,164,65,.1)',
                padding: '5px 10px', borderRadius: 99,
            }}>{t('plate.brief_changed')}</span>)}
      {!busy && regenerate && (<span style={{ font: `9px ${mono}`, letterSpacing: '.08em', color: cream(0.35) }}>
          {t('gallery.same_prompt_new_seed')}
        </span>)}
    </div>);
}
export function ArchiveButton({ what, onConfirm }: {
    what: string;
    onConfirm: () => void;
}) {
    const [armed, setArmed] = useState(false);
    useEffect(() => {
        if (!armed)
            return;
        const t = window.setTimeout(() => setArmed(false), 4000);
        return () => window.clearTimeout(t);
    }, [armed]);
    return (<div onClick={(e) => {
            e.stopPropagation();
            if (!armed) {
                setArmed(true);
                return;
            }
            setArmed(false);
            onConfirm();
        }} title={armed ? t('plate.click_again_archive') : t('plate.archive_what', { what })} style={{
            cursor: 'pointer',
            font: `8.5px ${mono}`,
            letterSpacing: '.14em',
            color: armed ? AMBER : cream(0.4),
            border: `1px solid ${armed ? 'rgba(217,164,65,.5)' : 'transparent'}`,
            borderRadius: 99,
            padding: armed ? '4px 10px' : '4px 0',
            transition: 'color .15s ease',
            userSelect: 'none',
        }}>
      {armed ? t('plate.archive_confirm', { what: what.toUpperCase() }) : t('action.archive')}
    </div>);
}
