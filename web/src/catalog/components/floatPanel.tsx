import React, { useCallback, useLayoutEffect, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { CREAM, cream, sans } from '../ui';
interface Box {
    left: number;
    width: number;
    top?: number;
    bottom?: number;
    maxHeight: number;
}
export function FloatPanel({ anchor, open, onClose, minWidth = 0, maxWidth = 720, idealHeight = 520, children, panelRef, }: {
    anchor: React.RefObject<HTMLElement | null>;
    open: boolean;
    onClose: () => void;
    minWidth?: number;
    maxWidth?: number;
    idealHeight?: number;
    children: React.ReactNode;
    panelRef?: React.RefObject<HTMLDivElement>;
}) {
    const own = useRef<HTMLDivElement>(null);
    const panel = panelRef ?? own;
    const [box, setBox] = useState<Box | null>(null);
    const place = useCallback(() => {
        const el = anchor.current;
        if (!el)
            return;
        const r = el.getBoundingClientRect();
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const gutter = 12;
        const width = Math.min(Math.max(r.width, minWidth), maxWidth, vw - gutter * 2);
        const left = Math.min(Math.max(gutter, r.right - width), vw - gutter - width);
        const below = vh - r.bottom - gutter - 4;
        const above = r.top - gutter - 4;
        if (below >= Math.min(idealHeight, 320) || below >= above) {
            setBox({ left, width, top: r.bottom + 4, maxHeight: Math.min(idealHeight, below) });
        }
        else {
            setBox({ left, width, bottom: vh - r.top + 4, maxHeight: Math.min(idealHeight, above) });
        }
    }, [anchor, minWidth, maxWidth, idealHeight]);
    useLayoutEffect(() => {
        if (!open) {
            setBox(null);
            return;
        }
        place();
    }, [open, place]);
    useEffect(() => {
        if (!open)
            return;
        const move = () => place();
        window.addEventListener('resize', move);
        window.addEventListener('scroll', move, true);
        const away = (event: MouseEvent) => {
            const target = event.target as Node;
            if (anchor.current?.contains(target) || panel.current?.contains(target))
                return;
            onClose();
        };
        document.addEventListener('mousedown', away);
        return () => {
            window.removeEventListener('resize', move);
            window.removeEventListener('scroll', move, true);
            document.removeEventListener('mousedown', away);
        };
    }, [open, place, anchor, panel, onClose]);
    if (!open || !box)
        return null;
    return createPortal(<div ref={panel} onClick={(e) => e.stopPropagation()} style={{
            position: 'fixed', zIndex: 110, left: box.left, width: box.width,
            top: box.top, bottom: box.bottom, maxHeight: box.maxHeight,
            display: 'flex', flexDirection: 'column',
            background: '#12100E', border: `1px solid ${cream(0.22)}`, borderRadius: 6,
            boxShadow: '0 26px 60px rgba(0,0,0,.72)', overflow: 'hidden',
        }}>
      {children}
    </div>, document.body);
}
export function PickerSearch({ value, onChange, placeholder, }: {
    value: string;
    onChange: (next: string) => void;
    placeholder: string;
}) {
    return (<input autoFocus value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} style={{
            flex: 'none', margin: 6, padding: '8px 10px', boxSizing: 'border-box',
            background: '#1A1714', color: CREAM, border: `1px solid ${cream(0.2)}`,
            borderRadius: 5, font: `13px ${sans}`, outline: 'none',
        }}/>);
}
