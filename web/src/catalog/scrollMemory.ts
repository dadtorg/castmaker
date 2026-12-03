import { useEffect, useLayoutEffect, useRef, useState } from 'react';
const WARMUP_MS = 4000;
const QUIET_MS = 1200;
const CEILING_MS = 12000;
const STORE_KEY = 'castden.scroll';
const MAX_KEYS = 240;
const FLUSH_MS = 300;
function readStore(): Map<string, number> {
    try {
        const raw = sessionStorage.getItem(STORE_KEY);
        if (!raw)
            return new Map();
        const parsed = JSON.parse(raw) as Record<string, number>;
        return new Map(Object.entries(parsed).filter(([, top]) => typeof top === 'number' && top > 0));
    }
    catch {
        return new Map();
    }
}
function writeStore(positions: Map<string, number>): void {
    try {
        sessionStorage.setItem(STORE_KEY, JSON.stringify(Object.fromEntries(positions)));
    }
    catch {
    }
}
export function useScrollMemory(el: HTMLElement | null, key: string): void {
    const [positions] = useState<Map<string, number>>(readStore);
    const keyRef = useRef(key);
    const chase = useRef<number | null>(null);
    const stopChase = useRef<() => void>(() => { });
    const flushTimer = useRef<number | undefined>(undefined);
    useEffect(() => {
        if (!el)
            return;
        const flush = () => {
            window.clearTimeout(flushTimer.current);
            flushTimer.current = window.setTimeout(() => writeStore(positions), FLUSH_MS);
        };
        const record = () => {
            if (chase.current !== null)
                return;
            const top = el.scrollTop;
            positions.delete(keyRef.current);
            if (top > 0)
                positions.set(keyRef.current, top);
            while (positions.size > MAX_KEYS) {
                const oldest = positions.keys().next().value;
                if (oldest === undefined)
                    break;
                positions.delete(oldest);
            }
            flush();
        };
        const surrender = () => stopChase.current();
        const settle = () => {
            window.clearTimeout(flushTimer.current);
            writeStore(positions);
        };
        el.addEventListener('scroll', record, { passive: true });
        el.addEventListener('wheel', surrender, { passive: true });
        el.addEventListener('touchstart', surrender, { passive: true });
        el.addEventListener('pointerdown', surrender, { passive: true });
        window.addEventListener('keydown', surrender);
        window.addEventListener('pagehide', settle);
        document.addEventListener('visibilitychange', settle);
        return () => {
            el.removeEventListener('scroll', record);
            el.removeEventListener('wheel', surrender);
            el.removeEventListener('touchstart', surrender);
            el.removeEventListener('pointerdown', surrender);
            window.removeEventListener('keydown', surrender);
            window.removeEventListener('pagehide', settle);
            document.removeEventListener('visibilitychange', settle);
            settle();
        };
    }, [el, positions]);
    useLayoutEffect(() => {
        keyRef.current = key;
        if (!el)
            return;
        const target = positions.get(key) ?? 0;
        el.scrollTop = target;
        if (target === 0 || Math.abs(el.scrollTop - target) <= 1)
            return;
        chase.current = target;
        let frame = 0;
        let tallest = el.scrollHeight;
        const ceiling = performance.now() + CEILING_MS;
        let quietUntil = performance.now() + WARMUP_MS;
        const stop = () => {
            cancelAnimationFrame(frame);
            chase.current = null;
            stopChase.current = () => { };
        };
        stopChase.current = stop;
        const tick = () => {
            const goal = chase.current;
            if (goal === null)
                return;
            if (el.scrollHeight > tallest) {
                tallest = el.scrollHeight;
                quietUntil = performance.now() + QUIET_MS;
            }
            el.scrollTop = goal;
            const now = performance.now();
            if (Math.abs(el.scrollTop - goal) <= 1 || now > quietUntil || now > ceiling) {
                stop();
                return;
            }
            frame = requestAnimationFrame(tick);
        };
        frame = requestAnimationFrame(tick);
        return stop;
    }, [el, key, positions]);
}
