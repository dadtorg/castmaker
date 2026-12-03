import React, { useEffect, useMemo, useRef, useState } from 'react';
import { thumbUrl } from '../api';
import { t } from '../i18n';
import type { Card } from '../types';
import { CREAM, INK, cream, mono, monoLabel, placeholderGrad, serif } from '../ui';
import { HoverMenu, HoverMenuItem } from './bits';
export function castOf(cards: Card[], castIds: Set<string>): Card[] {
    return cards.filter((card) => castIds.has(card.id));
}
export function normalise(text: string): string {
    return text
        .toLowerCase()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '');
}
export function matchesQuery(haystack: (string | null | undefined)[], query: string): boolean {
    const needle = normalise(query.trim());
    if (!needle)
        return true;
    const hay = normalise(haystack.filter(Boolean).join(' '));
    return needle.split(/\s+/).every((word) => hay.includes(word));
}
export type SortKey = 'name' | 'recent';
export type SortDir = 'asc' | 'desc';
export interface FaceSort {
    key: SortKey;
    dir: SortDir;
}
export type FaceRecency = Map<string, number>;
const FACE_SORT_KEY = 'castden.face_sort';
const FACE_SORT_DEFAULT: FaceSort = { key: 'recent', dir: 'desc' };
export function readFaceSort(): FaceSort {
    const saved = (localStorage.getItem(FACE_SORT_KEY) ?? '').split(':');
    const key = saved[0] === 'name' || saved[0] === 'recent' ? saved[0] : null;
    const dir = saved[1] === 'asc' || saved[1] === 'desc' ? saved[1] : null;
    return key && dir ? { key, dir } : FACE_SORT_DEFAULT;
}
export function writeFaceSort(sort: FaceSort): void {
    localStorage.setItem(FACE_SORT_KEY, `${sort.key}:${sort.dir}`);
}
export function sortCast(cards: Card[], sort: FaceSort, recency?: FaceRecency): Card[] {
    const score = (card: Card) => recency
        ? recency.get(card.id) ?? -Infinity
        : Date.parse(card.updated_at || card.created_at || '') || -Infinity;
    const sorted = [...cards].sort((a, b) => sort.key === 'name'
        ? normalise(a.name || '').localeCompare(normalise(b.name || ''))
        : score(a) - score(b));
    return sort.dir === 'asc' ? sorted : sorted.reverse();
}
export function pickCast(current: string[], id: string, additive: boolean): string[] {
    if (additive) {
        return current.includes(id) ? current.filter((x) => x !== id) : [...current, id];
    }
    return current.length === 1 && current[0] === id ? [] : [id];
}
const QUERY_PAUSE_MS = 250;
function SearchField({ query, onQuery, onEnter, placeholder, resetToken, }: {
    query: string;
    onQuery: (query: string) => void;
    onEnter?: (typed: string) => void;
    placeholder: string;
    resetToken: number;
}) {
    const [typed, setTyped] = useState(query);
    const reported = useRef(query);
    const timer = useRef<number>(undefined);
    useEffect(() => {
        if (query === reported.current)
            return;
        window.clearTimeout(timer.current);
        reported.current = query;
        setTyped(query);
    }, [query]);
    useEffect(() => {
        window.clearTimeout(timer.current);
        reported.current = query;
        setTyped(query);
    }, [resetToken]);
    useEffect(() => () => window.clearTimeout(timer.current), []);
    const report = (next: string) => {
        window.clearTimeout(timer.current);
        if (next === reported.current)
            return;
        reported.current = next;
        onQuery(next);
    };
    const type = (next: string) => {
        setTyped(next);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => report(next), QUERY_PAUSE_MS);
    };
    return (<input value={typed} onChange={(event) => type(event.target.value)} onKeyDown={(event) => {
            if (event.key !== 'Enter')
                return;
            report(typed);
            onEnter?.(typed);
        }} onBlur={() => report(typed)} placeholder={placeholder} style={{
            flex: 1, minWidth: 0, boxSizing: 'border-box',
            background: cream(0.04), border: `1px solid ${cream(0.14)}`,
            borderRadius: 99, color: CREAM, font: `400 12px ${mono}`,
            padding: '8px 14px',
        }}/>);
}
export function FilterBar({ cards, activeIds, onToggle, onClear, query, onQuery, onEnter, placeholder, collapsed, onCollapsed, right, sceneCounts, recency, }: {
    cards: Card[];
    sceneCounts?: Map<string, number>;
    recency?: FaceRecency;
    activeIds: string[];
    onToggle: (id: string, additive: boolean) => void;
    onClear: () => void;
    query: string;
    onQuery: (query: string) => void;
    onEnter?: (typed: string) => void;
    placeholder: string;
    collapsed?: boolean;
    onCollapsed?: (collapsed: boolean) => void;
    right?: React.ReactNode;
}) {
    const collapsible = onCollapsed !== undefined;
    const isOpen = !collapsible || !collapsed;
    const active = useMemo(() => new Set(activeIds), [activeIds]);
    const [resetToken, setResetToken] = useState(0);
    const [sort, setSortState] = useState<FaceSort>(readFaceSort);
    const setSort = (next: FaceSort) => { writeFaceSort(next); setSortState(next); };
    const ordered = useMemo(() => sortCast(cards, sort, recency), [cards, sort, recency]);
    return (<div style={{ marginBottom: 22 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: isOpen ? 14 : 0 }}>
        {collapsible && (<div onClick={() => onCollapsed(!collapsed)} title={isOpen ? t('filter.hide') : t('filter.show')} style={{
                cursor: 'pointer', font: `9px ${mono}`, letterSpacing: '.12em',
                color: activeIds.length ? CREAM : cream(0.5),
                border: `1px solid ${cream(0.18)}`, borderRadius: 99,
                padding: '5px 10px', whiteSpace: 'nowrap', flex: 'none',
            }}>
            {isOpen ? '▾' : '▸'} {t('filter.faces')}
            {activeIds.length > 0 ? ` · ${activeIds.length}` : ''}
          </div>)}
        
        {isOpen && cards.length > 1 && (<HoverMenu title={t('filter.sort_hint')} label={<div style={{
                    font: `9px ${mono}`, color: cream(0.5),
                    border: `1px solid ${cream(0.18)}`, borderRadius: 99,
                    padding: '5px 9px', whiteSpace: 'nowrap',
                }}>⚙</div>}>
            <div style={{ ...monoLabel(7.5, 0.35), padding: '2px 9px 4px' }}>
              {t('filter.sort_by')}
            </div>
            <HoverMenuItem label={t('filter.sort_recent')} on={sort.key === 'recent'} onClick={() => setSort({ ...sort, key: 'recent' })}/>
            <HoverMenuItem label={t('filter.sort_name')} on={sort.key === 'name'} onClick={() => setSort({ ...sort, key: 'name' })}/>
            <div style={{ height: 1, background: cream(0.12), margin: '5px 4px' }}/>
            <HoverMenuItem label={`↑ ${t('filter.sort_asc')}`} on={sort.dir === 'asc'} onClick={() => setSort({ ...sort, dir: 'asc' })}/>
            <HoverMenuItem label={`↓ ${t('filter.sort_desc')}`} on={sort.dir === 'desc'} onClick={() => setSort({ ...sort, dir: 'desc' })}/>
          </HoverMenu>)}
        <SearchField query={query} onQuery={onQuery} onEnter={onEnter} placeholder={placeholder} resetToken={resetToken}/>
        {(query || activeIds.length > 0) && (<div onClick={() => { setResetToken((n) => n + 1); onQuery(''); onClear(); }} style={{
                cursor: 'pointer', font: `9px ${mono}`, letterSpacing: '.14em',
                color: cream(0.55), border: `1px solid ${cream(0.2)}`,
                borderRadius: 99, padding: '6px 12px', whiteSpace: 'nowrap', flex: 'none',
            }}>
            {t('wall.clear_filters')}
          </div>)}
        {right}
      </div>

      {isOpen && (cards.length === 0 ? (<div style={{ font: `9px ${mono}`, letterSpacing: '.12em', color: cream(0.3) }}>
            {t('filter.nobody_cast')}
          </div>) : (<div style={{ display: 'flex', gap: 8, overflowX: 'auto', paddingBottom: 4, alignItems: 'flex-start' }}>
            <div onClick={onClear} style={{
                cursor: 'pointer', flex: 'none', width: 46, height: 61,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                textAlign: 'center', borderRadius: 4,
                font: `600 8px ${mono}`, letterSpacing: '.1em',
                color: activeIds.length === 0 ? INK : cream(0.5),
                background: activeIds.length === 0 ? CREAM : 'transparent',
                border: `1px solid ${activeIds.length === 0 ? CREAM : cream(0.2)}`,
            }}>
              {t('wall.all')}
            </div>
            {ordered.map((card) => (<FaceChip key={card.id} card={card} on={active.has(card.id)} scenes={sceneCounts?.get(card.id) ?? 0} onClick={(additive) => onToggle(card.id, additive)}/>))}
          </div>))}
    </div>);
}
function FaceChip({ card, on, scenes, onClick, }: {
    card: Card;
    on: boolean;
    scenes: number;
    onClick: (additive: boolean) => void;
}) {
    const src = card.current_render?.file_path;
    const [spot, setSpot] = useState<{
        x: number;
        y: number;
    } | null>(null);
    const chipRef = useRef<HTMLDivElement>(null);
    const show = () => {
        const rect = chipRef.current?.getBoundingClientRect();
        if (rect)
            setSpot({ x: rect.left + rect.width / 2, y: rect.top });
    };
    return (<div ref={chipRef} onClick={(event) => onClick(event.shiftKey)} onMouseEnter={show} onMouseLeave={() => setSpot(null)} style={{ cursor: 'pointer', flex: 'none', width: 46 }}>
      {spot && (<div style={{
                position: 'fixed', left: spot.x, top: spot.y - 9,
                transform: 'translate(-50%, -100%)', zIndex: 80, pointerEvents: 'none',
                background: '#1D1916', border: `1px solid ${cream(0.22)}`,
                borderRadius: 7, padding: '8px 12px', minWidth: 118,
                boxShadow: '0 12px 30px rgba(0,0,0,.6)', textAlign: 'center',
            }}>
          <div style={{ font: `italic 500 15px ${serif}`, color: CREAM, whiteSpace: 'nowrap' }}>
            {card.name || t('wall.unnamed')}
            {card.age != null ? `, ${card.age}` : ''}
          </div>
          <div style={{ font: `8px ${mono}`, letterSpacing: '.16em', color: cream(0.45), marginTop: 4 }}>
            {t('filter.n_sets', { n: scenes })}
          </div>
        </div>)}
      <div style={{
            width: 46, height: 61, borderRadius: 4, overflow: 'hidden',
            background: src ? '#241F1B' : placeholderGrad(card.id + card.name),
            outline: `2px solid ${on ? CREAM : 'transparent'}`,
            outlineOffset: -2,
            opacity: on ? 1 : 0.5,
        }}>
        {src && (<img src={thumbUrl(src, 'wall')} alt="" loading="lazy" decoding="async" style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}/>)}
      </div>
      
      <div style={{
            font: `7.5px ${mono}`, letterSpacing: '.06em', marginTop: 4,
            color: on ? CREAM : cream(0.4), textAlign: 'center',
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>
        {(card.name || t('wall.unnamed')).split(' ')[0]!.toUpperCase()}
      </div>
    </div>);
}
export type Density = 'full' | 'compact' | 'mini';
const DENSITIES: Density[] = ['full', 'compact', 'mini'];
export function useDensity(storageKey: string, onChange?: () => void): [
    Density,
    (next: Density) => void
] {
    const [density, setState] = useState<Density>(() => {
        const saved = localStorage.getItem(storageKey);
        return DENSITIES.includes(saved as Density) ? (saved as Density) : 'full';
    });
    const set = (next: Density) => {
        localStorage.setItem(storageKey, next);
        setState(next);
        onChange?.();
    };
    return [density, set];
}
export function useSessionPage(storageKey: string): [
    number,
    (next: number) => void
] {
    const read = () => {
        try {
            const saved = Number(sessionStorage.getItem(storageKey));
            return Number.isFinite(saved) && saved >= 1 ? Math.floor(saved) : 1;
        }
        catch {
            return 1;
        }
    };
    const [page, setState] = useState(read);
    const known = useRef(storageKey);
    useEffect(() => {
        if (known.current === storageKey)
            return;
        known.current = storageKey;
        setState(read());
    }, [storageKey]);
    const set = (next: number) => {
        try {
            sessionStorage.setItem(storageKey, String(next));
        }
        catch {
        }
        setState(next);
    };
    return [page, set];
}
export function useWindow(step: number, total: number, resetKey?: unknown) {
    const [limit, setLimit] = useState(step);
    const sentinel = useRef<HTMLDivElement | null>(null);
    useEffect(() => { setLimit(step); }, [step, resetKey]);
    useEffect(() => {
        const el = sentinel.current;
        if (!el || limit >= total)
            return;
        const io = new IntersectionObserver((entries) => {
            if (entries.some((e) => e.isIntersecting)) {
                setLimit((n) => Math.min(n + step, total));
            }
        }, { rootMargin: '600px' });
        io.observe(el);
        return () => io.disconnect();
    }, [step, total, limit]);
    return { limit, sentinel, more: limit < total };
}
export function usePaged<T>(items: T[], perPage: number, page: number) {
    const pageCount = Math.max(1, Math.ceil(items.length / perPage));
    const current = Math.min(Math.max(1, page), pageCount);
    const first = (current - 1) * perPage;
    return {
        page: current,
        pageCount,
        slice: items.slice(first, first + perPage),
        first: items.length === 0 ? 0 : first + 1,
        last: Math.min(first + perPage, items.length),
        total: items.length,
    };
}
export function scrollParent(from: HTMLElement | null): HTMLElement | null {
    let el: HTMLElement | null = from?.parentElement ?? null;
    while (el) {
        const overflow = getComputedStyle(el).overflowY;
        if ((overflow === 'auto' || overflow === 'scroll') && el.scrollHeight > el.clientHeight) {
            return el;
        }
        el = el.parentElement;
    }
    return null;
}
export function scrollViewToTop(from: HTMLElement | null): void {
    const el = scrollParent(from);
    if (el)
        el.scrollTo({ top: 0, behavior: 'smooth' });
    else
        window.scrollTo({ top: 0, behavior: 'smooth' });
}
export function TopButton({ count }: {
    count: number;
}) {
    const anchor = useRef<HTMLDivElement>(null);
    const [deep, setDeep] = useState(false);
    useEffect(() => {
        const el = scrollParent(anchor.current);
        if (!el) {
            setDeep(false);
            return;
        }
        const onScroll = () => setDeep(el.scrollTop > 600);
        onScroll();
        el.addEventListener('scroll', onScroll, { passive: true });
        return () => el.removeEventListener('scroll', onScroll);
    }, [count]);
    return (<div ref={anchor}>
      {deep && (<div onClick={() => scrollViewToTop(anchor.current)} title={t('page.to_top_hint')} style={{
                position: 'fixed', right: 22, bottom: 46, zIndex: 40, cursor: 'pointer',
                font: `8.5px ${mono}`, letterSpacing: '.14em', color: cream(0.6),
                background: 'rgba(16,13,11,.92)', border: `1px solid ${cream(0.2)}`,
                borderRadius: 99, padding: '7px 13px', whiteSpace: 'nowrap',
                boxShadow: '0 10px 28px rgba(0,0,0,.55)',
                backdropFilter: 'blur(6px)',
            }}>
          ↑ {t('page.to_top')}
        </div>)}
    </div>);
}
export function Pager({ page, pageCount, first, last, total, onPage, }: {
    page: number;
    pageCount: number;
    first: number;
    last: number;
    total: number;
    onPage: (page: number) => void;
}) {
    const anchor = useRef<HTMLDivElement>(null);
    if (pageCount <= 1)
        return null;
    const step = (delta: number) => {
        const next = Math.min(Math.max(1, page + delta), pageCount);
        if (next === page)
            return;
        onPage(next);
        scrollViewToTop(anchor.current);
    };
    const arrow = (glyph: string, delta: number, title: string, live: boolean) => (<div onClick={live ? () => step(delta) : undefined} title={title} style={{
            cursor: live ? 'pointer' : 'default',
            font: `14px ${mono}`, color: live ? CREAM : cream(0.2),
            padding: '2px 10px', userSelect: 'none',
        }}>
      {glyph}
    </div>);
    return (<div ref={anchor}>
      <div style={{
            position: 'fixed', right: 22, bottom: 46, zIndex: 40,
            display: 'flex', alignItems: 'center', gap: 4,
            background: 'rgba(16,13,11,.92)', border: `1px solid ${cream(0.2)}`,
            borderRadius: 99, padding: '5px 8px',
            boxShadow: '0 10px 28px rgba(0,0,0,.55)',
            backdropFilter: 'blur(6px)',
        }}>
        {arrow('‹', -1, t('page.previous'), page > 1)}
        <div style={{ font: `8.5px ${mono}`, letterSpacing: '.14em', color: cream(0.6), whiteSpace: 'nowrap' }}>
          {t('page.range', { first, last, total })}
        </div>
        {arrow('›', 1, t('page.next'), page < pageCount)}
      </div>
    </div>);
}
