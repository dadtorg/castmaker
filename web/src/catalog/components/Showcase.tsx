import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { api, thumbUrl } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { cream, mono } from '../ui';
const HOLD_MS = 3000;
const FADE_MS = 1000;
type Shot = {
    id: string;
    src: string;
};
type FitMode = 'cover' | 'contain';
const FILL_CEILING = 0.2;
function fitFor(el: HTMLImageElement): FitMode {
    if (!el.naturalWidth || !el.naturalHeight)
        return 'contain';
    const frame = el.naturalWidth / el.naturalHeight;
    const screen = window.innerWidth / window.innerHeight;
    const kept = Math.min(frame / screen, screen / frame);
    return 1 - kept <= FILL_CEILING ? 'cover' : 'contain';
}
function shuffle<T>(items: T[]): T[] {
    const deck = [...items];
    for (let i = deck.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [deck[i], deck[j]] = [deck[j]!, deck[i]!];
    }
    return deck;
}
function reshuffle<T>(items: T[], last: T | undefined): T[] {
    const deck = shuffle(items);
    if (deck.length > 1 && deck[0] === last)
        [deck[0], deck[1]] = [deck[1]!, deck[0]!];
    return deck;
}
type Deck<T> = {
    items: T[];
    pos: number;
};
function useDeck<T>(sources: T[], round: string) {
    const [deck, setDeck] = useState<Deck<T>>(() => ({ items: shuffle(sources), pos: 0 }));
    const dealt = useRef(round);
    useEffect(() => {
        if (dealt.current === round)
            return;
        dealt.current = round;
        setDeck({ items: shuffle(sources), pos: 0 });
    }, [round, sources]);
    const step = (dir: 1 | -1) => setDeck((d) => {
        const next = d.pos + dir;
        if (next >= d.items.length) {
            return { items: reshuffle(sources, d.items[d.items.length - 1]), pos: 0 };
        }
        if (next < 0)
            return { ...d, pos: d.items.length - 1 };
        return { ...d, pos: next };
    });
    const current: T | undefined = deck.items[deck.pos];
    const peek: T | undefined = deck.items[deck.pos + 1];
    return { deck, step, current, peek };
}
function Frames({ shots, round, picked }: {
    shots: Shot[];
    round: string;
    picked: string[];
}) {
    const { deck, step, current, peek } = useDeck(shots, round);
    const src = current?.src ?? '';
    const [srcs, setSrcs] = useState<[
        string,
        string
    ]>(() => [src, '']);
    const [top, setTop] = useState(0);
    const [fits, setFits] = useState<[
        FitMode,
        FitMode
    ]>(['contain', 'contain']);
    const settle = (which: number, el: HTMLImageElement) => {
        const choice = fitFor(el);
        setFits((held) => {
            if (held[which] === choice)
                return held;
            const next: [
                FitMode,
                FitMode
            ] = [held[0], held[1]];
            next[which] = choice;
            return next;
        });
    };
    const topRef = useRef(0);
    const first = useRef<HTMLImageElement>(null);
    const second = useRef<HTMLImageElement>(null);
    const layers = [first, second];
    const seen = useRef(src);
    useEffect(() => {
        if (seen.current === src)
            return;
        seen.current = src;
        const dark = 1 - topRef.current;
        setSrcs((held) => {
            const next: [
                string,
                string
            ] = [held[0], held[1]];
            next[dark] = src;
            return next;
        });
    }, [src]);
    useEffect(() => {
        const dark = 1 - topRef.current;
        const el = layers[dark]!.current;
        if (!el || !srcs[dark] || srcs[dark] === srcs[topRef.current])
            return;
        let spent = false;
        let raf = 0;
        const flip = () => {
            if (spent)
                return;
            spent = true;
            raf = requestAnimationFrame(() => {
                topRef.current = dark;
                setTop(dark);
            });
        };
        if (el.complete && el.naturalWidth > 0) {
            settle(dark, el);
            flip();
        }
        else {
            el.addEventListener('load', flip);
            el.addEventListener('error', flip);
        }
        return () => {
            cancelAnimationFrame(raf);
            el.removeEventListener('load', flip);
            el.removeEventListener('error', flip);
        };
    }, [srcs]);
    useEffect(() => {
        const again = () => layers.forEach((ref, i) => {
            const el = ref.current;
            if (el)
                settle(i, el);
        });
        window.addEventListener('resize', again);
        return () => window.removeEventListener('resize', again);
    }, []);
    useEffect(() => {
        if (!peek)
            return;
        const img = new Image();
        img.decoding = 'async';
        img.src = peek.src;
    }, [peek]);
    useEffect(() => {
        const timer = window.setTimeout(() => step(1), HOLD_MS + FADE_MS);
        return () => clearTimeout(timer);
    }, [deck.pos, deck.items]);
    useKeys(step);
    const layer: CSSProperties = {
        position: 'absolute', inset: 0, width: '100%', height: '100%',
        transition: 'opacity ' + FADE_MS + 'ms linear',
    };
    return (<>
      
      {srcs.map((held, i) => held ? (<img key={i} ref={layers[i]} src={held} alt="" onLoad={(event) => settle(i, event.currentTarget)} style={{ ...layer, objectFit: fits[i], opacity: top === i ? 1 : 0 }}/>) : null)}
      <Hint pos={deck.pos} total={deck.items.length} picked={picked}/>
    </>);
}
function useKeys(step: (dir: 1 | -1) => void) {
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'ArrowRight') {
                e.preventDefault();
                step(1);
            }
            if (e.key === 'ArrowLeft') {
                e.preventDefault();
                step(-1);
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    });
}
function Hint({ pos, total, picked }: {
    pos: number;
    total: number;
    picked: string[];
}) {
    return (<div style={{
            position: 'absolute', left: 22, bottom: 18, zIndex: 2, pointerEvents: 'none',
            font: `8.5px ${mono}`, letterSpacing: '.18em', color: cream(0.3),
        }}>
      {`${pos + 1} / ${total}`}
      {picked.length ? (<span style={{ marginLeft: 14, color: cream(0.75) }}>{picked.join(' + ')}</span>) : null}
      <span style={{ marginLeft: 14 }}>{t('showcase.hint')}</span>
    </div>);
}
type CornerId = 'tl' | 'tr' | 'bl' | 'br';
type Counted = Record<string, number>;
type Cloud = {
    categories: Record<string, string[]>;
    totals: Counted;
    counts: Counted;
    image_ids: string[] | null;
};
const CORNERS: {
    at: CornerId;
    label: () => string;
    categories: string[];
}[] = [
    { at: 'tl', label: () => t('showcase.corner.hair'), categories: ['hair_color', 'hair_style'] },
    { at: 'tr', label: () => t('showcase.corner.wear'), categories: ['cloth', 'fabric', 'worn'] },
    { at: 'bl', label: () => t('showcase.corner.body'), categories: ['marks', 'figure', 'body_pose'] },
    { at: 'br', label: () => t('showcase.corner.act'), categories: ['activity', 'emotion'] },
];
const PLACE: Record<CornerId, CSSProperties> = {
    tl: { top: 0, left: 0, flexDirection: 'column', alignItems: 'flex-start' },
    tr: { top: 0, right: 0, flexDirection: 'column', alignItems: 'flex-end' },
    bl: { bottom: 0, left: 0, flexDirection: 'column-reverse', alignItems: 'flex-start', paddingBottom: 44 },
    br: { bottom: 0, right: 0, flexDirection: 'column-reverse', alignItems: 'flex-end', paddingBottom: 44 },
};
const NEAR = 230;
const FAR = 620;
const PANEL = 400;
const TALLEST = '48vh';
const MIN_SHOTS = 20;
function ease(t: number): number {
    const x = Math.min(1, Math.max(0, t));
    return x * x * (3 - 2 * x);
}
function usePointer() {
    const [at, setAt] = useState<{
        x: number;
        y: number;
        w: number;
        h: number;
    } | null>(null);
    useEffect(() => {
        let raf = 0;
        let last: {
            x: number;
            y: number;
            w: number;
            h: number;
        } | null = null;
        const onMove = (event: MouseEvent) => {
            last = {
                x: event.clientX, y: event.clientY,
                w: window.innerWidth, h: window.innerHeight,
            };
            if (raf)
                return;
            raf = requestAnimationFrame(() => { raf = 0; setAt(last); });
        };
        const onGone = () => setAt(null);
        window.addEventListener('mousemove', onMove);
        document.addEventListener('mouseleave', onGone);
        return () => {
            cancelAnimationFrame(raf);
            window.removeEventListener('mousemove', onMove);
            document.removeEventListener('mouseleave', onGone);
        };
    }, []);
    return at;
}
function Chip({ text, count, size, on, dead, onClick }: {
    text: string;
    count: number | null;
    size: number;
    on: boolean;
    dead: boolean;
    onClick: () => void;
}) {
    return (<div onClick={dead ? undefined : onClick} style={{
            cursor: dead ? 'default' : 'pointer',
            font: `600 ${size}px ${mono}`, letterSpacing: '.06em',
            color: on ? '#000' : cream(dead ? 0.22 : 0.72),
            background: on ? cream(0.9) : 'transparent',
            border: `1px solid ${cream(on ? 0.9 : dead ? 0.09 : 0.2)}`,
            borderRadius: 99, padding: '4px 9px', whiteSpace: 'nowrap',
        }}>
      {text}
      
      {count === null ? null : on ? (<span style={{ marginLeft: 6, opacity: 0.55 }}>×</span>) : (<span style={{ marginLeft: 6, opacity: 0.5 }}>{count}</span>)}
    </div>);
}
function Corners({ cloud, picked, onToggle, onClear }: {
    cloud: Cloud | null;
    picked: string[];
    onToggle: (phrase: string) => void;
    onClear: () => void;
}) {
    const at = usePointer();
    const boxes = useRef<Partial<Record<CornerId, HTMLDivElement | null>>>({});
    if (!cloud)
        return null;
    return (<>
      {CORNERS.map((corner) => {
            const phrases = corner.categories
                .flatMap((key) => cloud.categories[key] ?? [])
                .filter((word) => (cloud.totals[word] ?? 0) >= MIN_SHOTS);
            if (!phrases.length)
                return null;
            const right = corner.at === 'tr' || corner.at === 'br';
            const low = corner.at === 'bl' || corner.at === 'br';
            let near = 0;
            if (at) {
                const gap = Math.hypot(at.x - (right ? at.w : 0), at.y - (low ? at.h : 0));
                near = ease((FAR - gap) / (FAR - NEAR));
            }
            const box = boxes.current[corner.at]?.getBoundingClientRect();
            const over = !!(at && box
                && at.x >= box.left && at.x <= box.right
                && at.y >= box.top && at.y <= box.bottom);
            const presence = over ? 1 : near;
            const most = Math.max(...phrases.map((word) => cloud.totals[word] ?? 0), 1);
            return (<div key={corner.at} ref={(el) => { boxes.current[corner.at] = el; }} className="showcase-corner" data-over={over ? '1' : '0'} onClick={(event) => event.stopPropagation()} style={{
                    position: 'absolute', zIndex: 3, boxSizing: 'border-box',
                    display: 'flex', gap: 9, padding: 18, width: PANEL,
                    maxHeight: TALLEST, overflowY: 'auto',
                    pointerEvents: over ? 'auto' : 'none',
                    ...PLACE[corner.at],
                }}>
            <div style={{
                    font: `600 8.5px ${mono}`, letterSpacing: '.18em',
                    color: cream(0.16 + 0.52 * presence),
                    transition: 'color 140ms linear',
                }}>
              {corner.label()}
            </div>
            <div style={{
                    display: 'flex', flexWrap: 'wrap', gap: 6,
                    justifyContent: right ? 'flex-end' : 'flex-start',
                    opacity: presence,
                    transition: 'opacity 140ms linear',
                }}>
              <Chip text={t('showcase.filter.all')} count={null} size={10} on={!picked.length} dead={false} onClick={onClear}/>
              {phrases.map((word) => (<Chip key={word} text={word} count={cloud.counts[word] ?? 0} size={9 + Math.round(5 * Math.sqrt((cloud.totals[word] ?? 0) / most))} on={picked.includes(word)} dead={(cloud.counts[word] ?? 0) === 0} onClick={() => onToggle(word)}/>))}
            </div>
          </div>);
        })}
    </>);
}
function Stage({ shots, onClose }: {
    shots: Shot[];
    onClose: () => void;
}) {
    const root = useRef<HTMLDivElement>(null);
    const { cat } = useStore();
    const every = useRef(shots);
    const [cloud, setCloud] = useState<Cloud | null>(null);
    const [wanted, setWanted] = useState<string[]>([]);
    const [round, setRound] = useState<{
        picked: string[];
        shots: Shot[];
    }>(() => ({ picked: [], shots: every.current }));
    const applied = useRef<string[]>([]);
    useEffect(() => {
        let gone = false;
        const query = new URLSearchParams({ category: cat });
        for (const word of wanted)
            query.append('picked', word);
        api.get<Cloud>(`/api/keywords/cloud?${query}`)
            .then((found) => {
            if (gone)
                return;
            setCloud(found);
            const kept = found.image_ids === null
                ? every.current
                : (() => {
                    const ids = new Set(found.image_ids);
                    return every.current.filter((shot) => ids.has(shot.id));
                })();
            if (kept.length) {
                applied.current = wanted;
                setRound({ picked: wanted, shots: kept });
                return;
            }
            setWanted(applied.current);
        })
            .catch(() => {
            if (!gone && wanted.length)
                setWanted(applied.current);
        });
        return () => { gone = true; };
    }, [cat, wanted]);
    useEffect(() => {
        void root.current?.requestFullscreen?.().catch(() => undefined);
        const onChange = () => {
            if (!document.fullscreenElement)
                onClose();
        };
        document.addEventListener('fullscreenchange', onChange);
        return () => {
            document.removeEventListener('fullscreenchange', onChange);
            if (document.fullscreenElement)
                void document.exitFullscreen().catch(() => undefined);
        };
    }, []);
    return (<div ref={root} onClick={onClose} style={{
            position: 'fixed', inset: 0, zIndex: 200, background: '#000',
            overflow: 'hidden', cursor: 'pointer',
        }}>
      <Frames shots={round.shots} round={round.picked.join('|')} picked={round.picked}/>
      {(<Corners cloud={cloud} picked={wanted} onToggle={(word) => setWanted((held) => held.includes(word) ? held.filter((one) => one !== word) : [...held, word])} onClear={() => setWanted([])}/>)}
    </div>);
}
export function ShowcaseButton() {
    const { page, gallery, flash } = useStore();
    const frames = useMemo(() => gallery.flatMap((group) => group.items
        .filter((item) => !!item.current.file_path)
        .map((item) => ({
        id: item.image_id,
        src: thumbUrl(item.current.file_path, 'plate'),
    }))), [gallery]);

    const [open, setOpen] = useState(false);
    const shots = frames;
    const title = t('showcase.title');
    const empty = t('showcase.empty');
    if (page !== 'gallery')
        return null;
    return (<>
      <div onClick={() => (shots.length ? setOpen(true) : flash(empty))} title={title} style={{
            cursor: 'pointer', font: `600 9px ${mono}`, letterSpacing: '.18em',
            color: shots.length ? cream(0.62) : cream(0.3),
            border: `1px solid ${cream(shots.length ? 0.22 : 0.12)}`, borderRadius: 99,
            padding: '5px 13px', marginRight: 10, whiteSpace: 'nowrap',
        }}>
        {t('showcase.pill')}
      </div>
      {open && (<Stage shots={shots} onClose={() => setOpen(false)}/>)}
    </>);
}
