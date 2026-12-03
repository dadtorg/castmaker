import React, { useCallback, useEffect, useRef, useState } from 'react';
import { t } from '../i18n';
import { AMBER, CREAM, cream, mono, monoLabel, serif } from '../ui';
const GROW_LINE_PX = 19.6;
const GROW_MAX_PX = Math.round(GROW_LINE_PX * 4) + 8;
export function Field({ label, value, placeholder, onSave, warn = false, multiline = false, autoGrow = false, title, inputStyle, }: {
    label: string;
    value: string;
    placeholder?: string;
    onSave: (next: string) => void;
    warn?: boolean;
    multiline?: boolean;
    autoGrow?: boolean;
    title?: string;
    inputStyle?: React.CSSProperties;
}) {
    const [draft, setDraft] = useState(value);
    useEffect(() => setDraft(value), [value]);
    const commit = () => {
        if (draft !== value)
            onSave(draft);
    };
    const area = useRef<HTMLTextAreaElement | null>(null);
    const fit = useCallback(() => {
        const el = area.current;
        if (!el)
            return;
        el.style.height = 'auto';
        const wanted = el.scrollHeight + 2;
        el.style.height = String(Math.min(wanted, GROW_MAX_PX)) + 'px';
        el.style.overflowY = wanted > GROW_MAX_PX ? 'auto' : 'hidden';
    }, []);
    useEffect(() => {
        if (autoGrow)
            fit();
    }, [autoGrow, draft, fit]);
    useEffect(() => {
        const el = area.current;
        if (!autoGrow || !el || typeof ResizeObserver === 'undefined')
            return;
        let width = el.clientWidth;
        const observer = new ResizeObserver(() => {
            if (el.clientWidth === width)
                return;
            width = el.clientWidth;
            fit();
        });
        observer.observe(el);
        return () => observer.disconnect();
    }, [autoGrow, fit]);
    const base: React.CSSProperties = {
        width: '100%', boxSizing: 'border-box', marginTop: 5,
        background: 'transparent', border: 'none',
        borderBottom: `1px solid ${warn ? 'rgba(217,164,65,.6)' : cream(0.14)}`,
        color: CREAM, font: `400 13.5px 'Archivo', sans-serif`, padding: '4px 0',
        ...inputStyle,
    };
    const grown: React.CSSProperties = {
        ...base,
        font: `400 13.5px/1.45 'Archivo', sans-serif`,
        resize: 'none', overflowY: 'hidden', display: 'block',
    };
    return (<div title={title}>
      <div style={{ font: `8px ${mono}`, letterSpacing: '.22em', color: warn ? AMBER : cream(0.35) }}>
        {label}
      </div>
      {multiline || autoGrow ? (<textarea ref={autoGrow ? area : undefined} rows={autoGrow ? 1 : undefined} value={draft} placeholder={placeholder} onChange={(e) => setDraft(e.target.value)} onBlur={commit} style={autoGrow ? grown : { ...base, minHeight: 44 }}/>) : (<input value={draft} placeholder={placeholder} onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()} style={base}/>)}
    </div>);
}
export function DrawerHeader({ kicker, title, onClose, actions, clipTitle, }: {
    kicker: string;
    title: string;
    onClose: () => void;
    clipTitle?: boolean;
    actions?: React.ReactNode;
}) {
    return (<div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
      <div style={clipTitle ? { minWidth: 0, flex: 1 } : undefined}>
        <div style={{ font: `600 9px ${mono}`, letterSpacing: '.26em', color: '#D9C9A8' }}>{kicker}</div>
        <div title={clipTitle ? title : undefined} style={{
            font: `500 22px ${serif}`, marginTop: 6, color: CREAM,
            ...(clipTitle ? { whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' } : {}),
        }}>{title}</div>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 'none' }}>
        {actions}
        <div onClick={onClose} style={{ cursor: 'pointer', font: `14px ${mono}`, color: cream(0.5), padding: '2px 6px' }}>
          ✕
        </div>
      </div>
    </div>);
}
export function SectionLabel({ children, style }: {
    children: React.ReactNode;
    style?: React.CSSProperties;
}) {
    return <div style={{ ...monoLabel(8.5, 0.45, 0.24), marginBottom: 8, ...style }}>{children}</div>;
}
export function BusyBar({ on }: {
    on: boolean;
}) {
    if (!on)
        return null;
    return <div className="castden-busybar" aria-hidden="true"/>;
}
export function ActionBtn({ children, busyLabel, onRun, style, disabled = false, title, }: {
    children: React.ReactNode;
    busyLabel?: string;
    onRun: () => unknown;
    style?: React.CSSProperties;
    disabled?: boolean;
    title?: string;
}) {
    const [pending, setPending] = useState(false);
    const alive = useRef(true);
    useEffect(() => {
        alive.current = true;
        return () => { alive.current = false; };
    }, []);
    const run = async () => {
        if (pending || disabled)
            return;
        setPending(true);
        try {
            await onRun();
        }
        finally {
            if (alive.current)
                setPending(false);
        }
    };
    const off = pending || disabled;
    return (<button type="button" disabled={off} onClick={run} title={title} className={pending ? 'castden-working' : undefined} style={{
            ...style,
            opacity: off ? 0.5 : 1,
            cursor: pending ? 'progress' : disabled ? 'not-allowed' : 'pointer',
        }}>
      {pending ? (busyLabel ?? t('action.working')) : children}
    </button>);
}
export function Skeleton({ style }: {
    style?: React.CSSProperties;
}) {
    return (<div className="castden-shimmer" aria-hidden="true" style={{
            position: 'relative', overflow: 'hidden',
            background: cream(0.05), border: `1px solid ${cream(0.08)}`,
            borderRadius: 4, ...style,
        }}/>);
}
export function SkeletonGrid({ count, w, h, gap = 28, caption = 0, }: {
    count: number;
    w: number | string;
    h: number;
    gap?: number;
    caption?: number;
}) {
    return (<div style={{ display: 'flex', flexWrap: 'wrap', gap, alignItems: 'flex-start' }}>
      {Array.from({ length: count }, (_, i) => (<div key={i} style={{ width: w }}>
          <Skeleton style={{ width: '100%', height: h }}/>
          {caption > 0 && (<Skeleton style={{ width: '62%', height: 9, margin: '12px auto 0', borderRadius: 99 }}/>)}
          {caption > 0 && (<Skeleton style={{ width: '38%', height: 7, margin: '7px auto 0', borderRadius: 99 }}/>)}
        </div>))}
    </div>);
}
const HOVER_GRACE_MS = 180;
export function HoverMenu({ label, title, align = 'left', onClick, children, style, }: {
    label: React.ReactNode;
    title?: string;
    align?: 'left' | 'right';
    onClick?: () => void;
    children: React.ReactNode;
    style?: React.CSSProperties;
}) {
    const [open, setOpen] = useState(false);
    const timer = useRef<number>(undefined);
    useEffect(() => () => window.clearTimeout(timer.current), []);
    return (<div onMouseEnter={() => { window.clearTimeout(timer.current); setOpen(true); }} onMouseLeave={() => {
            timer.current = window.setTimeout(() => setOpen(false), HOVER_GRACE_MS);
        }} style={{ position: 'relative', flex: 'none', ...style }}>
      <div onClick={onClick} title={title} style={{ cursor: 'pointer' }}>
        {label}
      </div>
      {open && (<div style={{
                position: 'absolute', top: '100%', zIndex: 90, paddingTop: 6,
                left: align === 'left' ? 0 : undefined,
                right: align === 'right' ? 0 : undefined,
            }}>
          <div style={{
                background: '#1D1916', border: `1px solid ${cream(0.22)}`,
                borderRadius: 7, padding: 6, minWidth: 132,
                boxShadow: '0 12px 30px rgba(0,0,0,.6)',
            }}>
            {children}
          </div>
        </div>)}
    </div>);
}
export function HoverMenuItem({ label, on = false, onClick, }: {
    label: string;
    on?: boolean;
    onClick: () => void;
}) {
    return (<div onClick={onClick} style={{
            cursor: 'pointer', padding: '5px 9px', borderRadius: 4,
            font: `8.5px ${mono}`, letterSpacing: '.12em', whiteSpace: 'nowrap',
            color: on ? CREAM : cream(0.55),
            background: on ? cream(0.1) : 'transparent',
        }}>
      {label}
    </div>);
}
export function StateChip({ label, tone, pulse = false }: {
    label: string;
    tone: 'idle' | 'active' | 'amber';
    pulse?: boolean;
}) {
    const color = tone === 'amber' ? AMBER : tone === 'active' ? CREAM : cream(0.5);
    return (<span style={{
            font: `600 8px ${mono}`, letterSpacing: '.12em', color,
            border: `1px solid ${tone === 'idle' ? cream(0.25) : color}`,
            padding: '3px 8px', borderRadius: 99,
            animation: pulse ? 'catPulse 1.4s infinite' : 'none',
        }}>
      {label}
    </span>);
}
export function clock(seconds: number): string {
    const s = Math.max(0, Math.round(seconds));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
