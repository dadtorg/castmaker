import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { t } from '../i18n';
import { AMBER, CREAM, cream, mono } from '../ui';
export type MenuRow = {
    label: string;
    onClick: () => void;
    confirm?: boolean;
} | {
    heading: string;
} | null;
type Open = {
    x: number;
    y: number;
    rows: MenuRow[];
};
let show: ((menu: Open | null) => void) | null = null;
export function contextMenu(ev: React.MouseEvent, rows: (MenuRow | false | undefined)[]) {
    const kept = rows.filter((r): r is MenuRow => r !== false && r !== undefined);
    if (!show || !kept.some((r) => r !== null && !('heading' in r)))
        return;
    ev.preventDefault();
    ev.stopPropagation();
    show({ x: ev.clientX, y: ev.clientY, rows: kept });
}
export function ContextMenuHost() {
    const [menu, setMenu] = useState<Open | null>(null);
    const [armed, setArmed] = useState<number | null>(null);
    const [hover, setHover] = useState<number | null>(null);
    const [at, setAt] = useState<{
        left: number;
        top: number;
    } | null>(null);
    const panel = useRef<HTMLDivElement>(null);
    useEffect(() => {
        show = (next) => { setArmed(null); setHover(null); setAt(null); setMenu(next); };
        return () => { show = null; };
    }, []);
    useEffect(() => {
        if (!menu)
            return;
        const close = () => setMenu(null);
        const key = (ev: KeyboardEvent) => { if (ev.key === 'Escape') {
            ev.stopPropagation();
            close();
        } };
        window.addEventListener('scroll', close, true);
        window.addEventListener('resize', close);
        window.addEventListener('keydown', key, true);
        return () => {
            window.removeEventListener('scroll', close, true);
            window.removeEventListener('resize', close);
            window.removeEventListener('keydown', key, true);
        };
    }, [menu]);
    useLayoutEffect(() => {
        if (!menu || !panel.current)
            return;
        const r = panel.current.getBoundingClientRect();
        setAt({
            left: Math.max(6, Math.min(menu.x, window.innerWidth - r.width - 6)),
            top: Math.max(6, Math.min(menu.y, window.innerHeight - r.height - 6)),
        });
    }, [menu]);
    if (!menu)
        return null;
    return (<div onClick={() => setMenu(null)} onContextMenu={(ev) => { ev.preventDefault(); setMenu(null); }} style={{ position: 'fixed', inset: 0, zIndex: 200 }}>
      <div ref={panel} onClick={(ev) => ev.stopPropagation()} style={{
            position: 'fixed', left: at?.left ?? menu.x, top: at?.top ?? menu.y, visibility: at ? 'visible' : 'hidden',
            background: '#1D1916', border: `1px solid ${cream(0.22)}`, borderRadius: 7, padding: 6, minWidth: 190,
            boxShadow: '0 16px 40px rgba(0,0,0,.7)',
        }}>
        {menu.rows.map((row, i) => row === null ? (<div key={i} style={{ height: 1, background: cream(0.12), margin: '5px 4px' }}/>) : 'heading' in row ? (<div key={i} style={{ padding: '6px 10px 3px', whiteSpace: 'nowrap', cursor: 'default',
                font: `600 8px ${mono}`, letterSpacing: '.2em', textTransform: 'uppercase', color: cream(0.36) }}>
            {row.heading}
          </div>) : (<div key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => {
                if (row.confirm && armed !== i) {
                    setArmed(i);
                    return;
                }
                setMenu(null);
                row.onClick();
            }} style={{
                cursor: 'pointer', padding: '7px 10px', borderRadius: 4, whiteSpace: 'nowrap',
                font: `${armed === i ? 700 : 600} 9px ${mono}`, letterSpacing: '.14em', textTransform: 'uppercase',
                color: armed === i ? AMBER : hover === i ? CREAM : cream(0.62),
                background: hover === i ? cream(0.08) : 'transparent',
                outline: armed === i ? `2px solid ${AMBER}` : undefined, outlineOffset: -2,
            }}>
            {armed === i ? t('menu.confirm') : row.label}
          </div>))}
      </div>
    </div>);
}
