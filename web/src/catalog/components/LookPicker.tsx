import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api, thumbUrl } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { useStore } from '../store';
import type { Card, Vocab } from '../types';
import type { MenuRow } from './ContextMenu';
import { AMBER, CREAM, cream, ghostBtn, mono, primaryBtn, serif } from '../ui';
type Piece = {
    garment: string;
    color: string;
    fabric?: string;
};
type Entry = {
    id: string;
    kind: string;
    rating: string;
    name: string;
    pattern: string;
    pieces: Piece[];
    used: number;
    preview: string | null;
};
type Cloth = {
    garment: string;
    color: string;
    pattern: string;
    fabric: string;
};
type Palette = Cloth[] & {
    own?: boolean;
};
type PickerTables = {
    plain?: string;
    pattern_draw?: {
        [k: string]: string;
    };
    surface: {
        [k: string]: string;
    };
    companion: {
        on_light: string;
        on_dark: string;
        by_colour?: {
            [k: string]: string;
        };
    };
    default_fabrics: string[];
    curated: {
        [k: string]: {
            solids: string[];
            prints: string[];
        };
    };
    related: {
        [k: string]: string[];
    };
    light: string[];
    denim?: {
        words: string[];
        fabric: string;
        washes: {
            [k: string]: string[];
        };
        wash_names: {
            [k: string]: string;
        };
    };
    piece_fabrics: {
        words: string[];
        fabrics: string[];
    }[];
    fabric_groups?: {
        name: string;
        fabrics: string[];
    }[];
    pairs?: {
        [main: string]: string[];
    };
};
type View = {
    kinds: string[];
    kind_used: {
        [k: string]: number;
    };
    kind_previews?: {
        [k: string]: string;
    };
    her_kinds: {
        [k: string]: number;
    };
    her_colors: string[];
    entries: Entry[];
    patterns: string[];
    fabrics: string[];
    swatches: {
        [k: string]: string;
    };
    palettes: string[][];
    picker: PickerTables;
    brief?: boolean;
    layers?: {
        pieces: number;
        kinds: string[];
    };
};
type Custom = {
    look: string;
    kind: string;
    layered?: boolean;
};
type Plan = {
    looks: {
        [k: string]: number;
    };
    custom?: Custom[];
    tone: Tone;
    share: Share;
    leave_out: string[];
    colours?: string[];
    layered?: boolean;
    styling?: string;
    footwear: string;
    accessories: string;
};
type Step = 'style' | 'look' | 'palette' | 'direction' | 'ready';
const STEPS: Step[] = ['style', 'look', 'palette', 'ready'];
const WARDROBE_STEPS: Step[] = ['style', 'direction', 'ready'];
const WARDROBE_MAX = 12;
const TONE_KEY = { library: 'lookpick.w.tone.library', darker: 'lookpick.w.tone.darker', lighter: 'lookpick.w.tone.lighter' };
const SHARE_KEY = { all: 'lookpick.w.share.all', half: 'lookpick.w.share.half', few: 'lookpick.w.share.few' };
const bodyHeight = () => Math.max(300, Math.min(470, (typeof window === 'undefined' ? 800 : window.innerHeight) - 190));
const STEP_KEY: {
    [k in Step]: string;
} = {
    style: 'lookpick.step.style', look: 'lookpick.step.look', palette: 'lookpick.step.palette',
    direction: 'lookpick.step.direction', ready: 'lookpick.step.ready',
};
const rnd = <T,>(list: T[]): T => list[Math.floor(Math.random() * list.length)]!;
const words = (text: string) => text.toLowerCase().split(/[^a-z]+/).filter(Boolean);
const key = (pal: Cloth[]) => pal.map((p) => `${p.color}|${p.pattern}|${p.fabric}`).join('/');
function clothCss(p: Cloth, v: View): string {
    const a = v.swatches[p.color] ?? '#777';
    const b = v.picker.light.includes(p.color) ? '#2a2522' : '#f3eee4';
    const draw: {
        [k: string]: string;
    } = {
        stripe: `repeating-linear-gradient(90deg, ${b} 0 5px, transparent 5px 13px)`,
        check: `repeating-linear-gradient(0deg, ${b}88 0 3px, transparent 3px 12px), repeating-linear-gradient(90deg, ${b}88 0 3px, transparent 3px 12px)`,
        tartan: `repeating-linear-gradient(0deg, #00000088 0 4px, transparent 4px 9px, ${b}55 9px 10px, transparent 10px 15px), repeating-linear-gradient(90deg, #00000088 0 4px, transparent 4px 9px, ${b}55 9px 10px, transparent 10px 15px)`,
        gingham: `repeating-linear-gradient(0deg, ${b}77 0 6px, transparent 6px 12px), repeating-linear-gradient(90deg, ${b}77 0 6px, transparent 6px 12px)`,
        dots: `radial-gradient(${b} 2.2px, transparent 2.8px) 0 0/10px 10px`,
        flowers: `radial-gradient(circle at 30% 30%, ${b} 3px, transparent 4px) 0 0/15px 15px, radial-gradient(circle at 75% 70%, ${b}cc 2px, transparent 3px) 0 0/15px 15px`,
        small_flowers: `radial-gradient(circle at 30% 30%, ${b} 1.6px, transparent 2.3px) 0 0/8px 8px`,
        spots: `radial-gradient(ellipse 5px 3px at 50% 50%, #000000aa 60%, transparent 72%) 0 0/13px 10px`,
        diagonal: `repeating-linear-gradient(45deg, ${b} 0 3px, transparent 3px 7px)`,
        teardrops: `radial-gradient(ellipse 6px 4px at 40% 40%, ${b} 55%, transparent 70%) 0 0/18px 14px`,
        wash: `radial-gradient(circle at 30% 50%, ${b}aa, transparent 45%)`,
        block: `linear-gradient(90deg, transparent 55%, ${b} 55%)`,
    };
    const surface: {
        [k: string]: string;
    } = {
        sheen: 'linear-gradient(115deg, rgba(255,255,255,.22), transparent 35%, rgba(255,255,255,.12) 55%, transparent 75%)',
        gloss: 'linear-gradient(110deg, rgba(255,255,255,.28), transparent 30%, transparent 70%, rgba(255,255,255,.12))',
        velvet: 'radial-gradient(circle at 40% 40%, rgba(255,255,255,.12), rgba(0,0,0,.25) 80%)',
    };
    return [surface[v.picker.surface?.[p.fabric] ?? ''], draw[v.picker.pattern_draw?.[p.pattern] ?? ''], a].filter(Boolean).join(', ');
}
const denimPiece = (v: View, p: Cloth | Piece) => {
    const denim = v.picker.denim;
    return !!denim && (p.fabric === denim.fabric || words(p.garment).some((w) => denim.words.includes(w)));
};
const piecesOf = (v: View, e: Entry): Cloth[] => e.pieces.map((p, i) => ({
    garment: p.garment, color: p.color, fabric: p.fabric ?? '', pattern: i === 0 ? e.pattern : (v.picker.plain ?? '')
}));
const curatedOf = (v: View, k: string) => (v.picker.curated[k] ?? Object.values(v.picker.curated)[0])!;
function suggestedPalette(v: View, e: Entry): Palette {
    const base = piecesOf(v, e), mine = new Set(v.her_colors), worn = new Set(base.map((p) => p.color));
    const solids = curatedOf(v, e.kind).solids;
    const fresh = solids.find((c) => !mine.has(c) && !worn.has(c)) ?? solids[0]!;
    const main = base[0]!.color;
    return base.map((p) => (denimPiece(v, p) || p.color !== main ? p : { ...p, color: fresh }));
}
const companion = (v: View, main: string) => v.picker.companion.by_colour?.[main]
    ?? (v.picker.light.includes(main) ? v.picker.companion.on_light : v.picker.companion.on_dark);
function dress(v: View, base: Cloth[], main: string, print: string, wash: string, second?: string): Cloth[] {
    const plain = v.picker.plain ?? '';
    const ref0 = base[0]!.color, printOn = base.findIndex((p) => !denimPiece(v, p));
    return base.map((p, i) => {
        if (denimPiece(v, p))
            return wash ? { ...p, color: wash, pattern: plain } : p;
        const color = i === 0 || p.color === ref0 ? main : (second ?? companion(v, main));
        return { ...p, color, pattern: print && i === printOn ? print : plain };
    });
}
export function paletteOptions(v: View, entry: Entry, ord: 'popular' | 'uncommon', patterned: boolean): Palette[] {
    const plain = v.picker.plain ?? '';
    const base = piecesOf(v, entry), out: Palette[] = [suggestedPalette(v, entry)], seen = new Set([key(out[0]!)]);
    const push = (pal: Cloth[]) => {
        if (!seen.has(key(pal))) {
            seen.add(key(pal));
            out.push(pal);
        }
    };
    const cur = curatedOf(v, entry.kind);
    if (ord === 'popular') {
        if (patterned) {
            cur.prints.forEach((pr) => cur.solids.slice(0, 6).forEach((m) => push(dress(v, base, m, pr, ''))));
            return out.slice(1, 33);
        }
        const denim = base.some((p) => denimPiece(v, p));
        cur.solids.forEach((m) => (denim ? (v.picker.denim?.washes[m] ?? []) : ['']).forEach((w) => push(dress(v, base, m, '', w))));
        cur.solids.forEach((m) => (v.picker.pairs?.[m] ?? []).forEach((s) => (denim ? (v.picker.denim?.washes[m] ?? []).slice(0, 1) : ['']).forEach((w) => push(dress(v, base, m, '', w, s)))));
        return out.slice(0, 48);
    }
    const mine = new Set(v.her_colors), prints = v.patterns.filter((p) => p !== plain);
    v.palettes.filter((p) => !mine.has(p[0]!)).forEach((pal, i) => push(base.map((p, j) => denimPiece(v, p) ? p : {
        ...p, color: j === 0 ? pal[0]! : j === 1 ? pal[1]! : p.color,
        pattern: patterned && j === 0 ? prints[i % prints.length] ?? plain : plain,
    })));
    return out.slice(0, 32);
}
export function surprisePalette(v: View, e: Entry, ord: 'popular' | 'uncommon', patterned: boolean, random: () => number = Math.random): {
    palette: Palette;
    patterned: boolean;
} {
    const printable = v.patterns.length > 0 && curatedOf(v, e.kind).prints.length > 0;
    const printed = ord === 'popular' ? (patterned || (printable && random() < 0.3)) && printable : patterned;
    let list = paletteOptions(v, e, ord, printed);
    if (list.length < 2) {
        const other: 'popular' | 'uncommon' = ord === 'popular' ? 'uncommon' : 'popular';
        const seen = new Set(list.map(key));
        list = list.concat(paletteOptions(v, e, other, false).filter((p) => !seen.has(key(p))));
    }
    return { palette: list[Math.floor(random() * list.length)]!, patterned: printed };
}
export type Tone = 'library' | 'darker' | 'lighter';
export type Share = 'all' | 'half' | 'few';
export type Direction = {
    tone: Tone;
    share: Share;
    out: string[];
    colours?: string[];
};
export type WardrobeRow = {
    kind: string;
    entry: Entry | null;
    palette: Palette | null;
    toned: boolean;
};
export function shade(hex: string | undefined): number {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex ?? '');
    if (!m)
        return 0.5;
    const [r, g, b] = [0, 2, 4].map((i) => {
        const c = parseInt(m[1]!.slice(i, i + 2), 16) / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}
const DARK_BELOW = 0.09, LIGHT_ABOVE = 0.5;
export const leans = (v: View, colour: string, tone: Tone) => tone === 'library' || (tone === 'darker' ? shade(v.swatches[colour]) < DARK_BELOW : shade(v.swatches[colour]) > LIGHT_ABOVE);
const mainColour = (v: View, pal: Cloth[]) => (pal.find((p) => !denimPiece(v, p)) ?? pal[0]!).color;
export const wearsAny = (e: Entry, out: string[]) => out.some((f) => {
    const word = f.toLowerCase();
    return e.name.toLowerCase().includes(word)
        || e.pieces.some((p) => p.fabric === f || p.garment.toLowerCase().includes(word));
});
export function libraryFabrics(v: View): string[] {
    const count: {
        [k: string]: number;
    } = {};
    v.entries.forEach((e) => e.pieces.forEach((p) => { if (p.fabric)
        count[p.fabric] = (count[p.fabric] ?? 0) + 1; }));
    return Object.keys(count).sort((a, b) => count[b]! - count[a]! || a.localeCompare(b));
}
export function tonedRows(count: number, dir: Direction): boolean[] {
    if (dir.tone === 'library')
        return Array(count).fill(false);
    if (dir.share === 'all')
        return Array(count).fill(true);
    if (dir.share === 'half')
        return Array.from({ length: count }, (_, i) => i % 2 === 0);
    const second = Math.floor(count / 2);
    return Array.from({ length: count }, (_, i) => i === 0 || (count > 2 && i === second));
}
export function dealWardrobeRow(v: View, kind: string, tone: Tone, out: string[], ord: 'popular' | 'uncommon', taken: WardrobeRow[], random: () => number = Math.random, colours: string[] = []): WardrobeRow {
    const ok = (list: Entry[]) => list.filter((e) => !wearsAny(e, out));
    let pool = ok(v.entries.filter((e) => e.kind === kind));
    if (!pool.length)
        pool = ok((v.picker.related?.[kind] ?? []).flatMap((k) => v.entries.filter((e) => e.kind === k)));
    if (!pool.length)
        return { kind, entry: null, palette: null, toned: false };
    const worn = new Set(taken.map((r) => r.entry?.id));
    const fresh = pool.filter((e) => !worn.has(e.id));
    if (fresh.length)
        pool = fresh;
    const floor = Math.min(...pool.map((e) => e.used));
    pool = pool.filter((e) => e.used === floor);
    const entry = pool[Math.floor(random() * pool.length)]!;
    const mains = new Set(taken.filter((r) => r.palette).map((r) => mainColour(v, r.palette!)));
    const unworn = <T,>(list: T[], main: (x: T) => string) => {
        const left = list.filter((x) => !mains.has(main(x)));
        return left.length ? left : list;
    };
    const all = Object.keys(v.swatches);
    const named = colours.filter((c) => all.includes(c));
    const story = curatedOf(v, entry.kind).solids.filter((c) => leans(v, c, tone));
    const leaning = tone === 'library' ? [] : story.length ? story : all.filter((c) => leans(v, c, tone));
    const wanted = named.length ? named : leaning;
    if (!wanted.length) {
        const seen = new Set<string>(), listed: Palette[] = [];
        for (const pal of [...paletteOptions(v, entry, ord, false), ...paletteOptions(v, entry, ord === 'popular' ? 'uncommon' : 'popular', false)]) {
            if (!seen.has(key(pal))) {
                seen.add(key(pal));
                listed.push(pal);
            }
        }
        const list = unworn(listed, (pal) => mainColour(v, pal));
        return { kind, entry, palette: list[Math.floor(random() * list.length)]!, toned: false };
    }
    const list = unworn(wanted, (c) => c);
    const main = list[Math.floor(random() * list.length)]!;
    const ranked = [...all].filter((c) => c !== main).sort((x, y) => shade(v.swatches[x]) - shade(v.swatches[y]));
    const second = tone === 'darker' ? ranked[0] : tone === 'lighter' ? ranked[ranked.length - 1] : companion(v, main);
    const palette = dress(v, piecesOf(v, entry), main, '', '').map((p) => (denimPiece(v, p) || p.color === main ? p : { ...p, color: second ?? p.color }));
    return { kind, entry, palette, toned: tone !== 'library' && leaning.length > 0 };
}
export function dealWardrobe(v: View, counts: {
    [k: string]: number;
}, dir: Direction, ord: 'popular' | 'uncommon', random: () => number = Math.random): WardrobeRow[] {
    const kinds = v.kinds.flatMap((k) => Array(counts[k] ?? 0).fill(k) as string[]);
    const toned = tonedRows(kinds.length, dir);
    const rows: WardrobeRow[] = [];
    kinds.forEach((k, i) => rows.push(dealWardrobeRow(v, k, toned[i] ? dir.tone : 'library', dir.out, ord, rows, random, dir.colours)));
    return rows;
}
export async function anotherLike(card: Card, outfitId: string): Promise<unknown> {
    const hand = (card.casting?.looks_hand ?? []).find((h) => h.outfit === outfitId);
    if (hand?.custom) {
        return api.post(`/api/cards/${card.id}/looks/pick`, {
            custom: hand.custom, ...(hand.design ? { kind: hand.design } : {}), ...(hand.layered ? { layered: true } : {}),
        });
    }
    const kind = hand?.kind ?? hand?.design;
    if (kind) {
        const v = await api.get<View>(`/api/cards/${card.id}/looks/picker`);
        const row = dealWardrobeRow(v, kind, 'library', [], 'popular', []);
        if (row.entry && row.palette) {
            return api.post(`/api/cards/${card.id}/looks/pick`, {
                kind, entry: row.entry.id,
                palette: row.palette.map((p) => ({ garment: p.garment, color: p.color, pattern: p.pattern, fabric: p.fabric })),
            });
        }
    }
    return api.post(`/api/cards/${card.id}/looks`, {});
}
export async function fillWardrobe(cardId: string, kinds: string[]): Promise<number> {
    const v = await api.get<View>(`/api/cards/${cardId}/looks/picker`);
    const counts: {
        [k: string]: number;
    } = {};
    for (const k of kinds)
        counts[k] = (counts[k] ?? 0) + 1;
    const rows = dealWardrobe(v, counts, { tone: 'library', share: 'half', out: [] }, 'popular');
    let made = 0;
    for (const r of rows) {
        if (!r.entry || !r.palette)
            continue;
        await api.post(`/api/cards/${cardId}/looks/pick`, {
            kind: r.kind, entry: r.entry.id,
            palette: r.palette.map((p) => ({ garment: p.garment, color: p.color, pattern: p.pattern, fabric: p.fabric })),
        });
        made += 1;
    }
    return made;
}
export function wardrobeRows(card: Pick<Card, 'id' | 'age_ok'>, vocab: Vocab | null, run: {
    action: <T>(fn: () => Promise<T>) => Promise<T | null>;
    flash: (m: string) => void;
    refresh: () => unknown;
}, openPicker?: () => void): MenuRow[] {
    const bundles = card.age_ok ? vocab?.casting?.looks?.bundles ?? [] : [];
    return [
        ...(openPicker && card.age_ok ? [{ label: t('lookpick.new_look', { outfit: (vocab?.outfit_noun ?? 'outfit').toUpperCase() }), onClick: openPicker }] : []),
        ...(bundles.length ? [{ heading: t('menu.fill', { what: vocab?.wardrobe_label ?? '' }) }] : []),
        ...bundles.map((b) => ({
            label: `${b.label} · ${b.looks.length}`,
            onClick: () => {
                void run.action(() => fillWardrobe(card.id, b.looks)).then((made) => {
                    if (made) {
                        run.flash(t('lookpick.w.queued', { count: made }));
                        void run.refresh();
                    }
                });
            },
        })),
    ];
}
export function LookPicker({ card, onClose, onManual }: {
    card: Card;
    onClose: () => void;
    onManual: () => void;
}) {
    const { action, flash, refresh, vocab } = useStore();
    const [view, setView] = useState<View | null>(null);
    const [order, setOrder] = useState<'popular' | 'uncommon'>('popular');
    const [patterned, setPatterned] = useState(false);
    const [step, setStep] = useState<Step>('style');
    const [kind, setKind] = useState<string | null>(null);
    const [entry, setEntry] = useState<Entry | null>(null);
    const [palette, setPalette] = useState<Palette | null>(null);
    const [building, setBuilding] = useState(false);
    const [note, setNote] = useState('');
    const [busy, setBusy] = useState(false);
    const [hover, setHover] = useState<string | null>(null);
    const [peek, setPeek] = useState<{
        src: string;
        left: number;
        top: number;
    } | null>(null);
    const [fading, setFading] = useState(false);
    const [many, setMany] = useState(false);
    const [counts, setCounts] = useState<{
        [k: string]: number;
    }>({});
    const [dir, setDir] = useState<Direction>({ tone: 'library', share: 'half', out: [] });
    const [shoes, setShoes] = useState('');
    const [extras, setExtras] = useState('');
    const [styling, setStyling] = useState('');
    const [layered, setLayered] = useState<boolean | null>(null);
    const [rows, setRows] = useState<WardrobeRow[]>([]);
    const [brief, setBrief] = useState('');
    const [reading, setReading] = useState(false);
    const [customs, setCustoms] = useState<Custom[]>([]);
    const [customText, setCustomText] = useState('');
    const total = Object.values(counts).reduce((a, b) => a + b, 0) + customs.length;
    const BODY_HEIGHT = bodyHeight();
    const STYLE_TILE = Math.floor((BODY_HEIGHT - 17) / 2);
    const steps = many ? WARDROBE_STEPS : STEPS;
    const body = useRef<HTMLDivElement>(null);
    useEscapeLayer(true, onClose);
    useEffect(() => {
        let live = true;
        api.get<View>(`/api/cards/${card.id}/looks/picker`)
            .then((v) => {
            if (live)
                setView(v);
        })
            .catch(() => {
            if (live)
                onManual();
        });
        return () => { live = false; };
    }, [card.id]);
    const v = view;
    const plain = v?.picker.plain ?? '';
    const byKind = (k: string) => (v?.entries ?? []).filter((e) => e.kind === k);
    const herHas = (k: string) => v?.her_kinds[k] ?? 0;
    const denimOf = v?.picker.denim;
    const isDenim = (p: Cloth | Piece) => !!v && denimPiece(v, p);
    const hasPatterns = (v?.patterns.length ?? 0) > 0;
    const suggestedKind = () => [...(v?.kinds ?? [])].sort((a, b) => herHas(a) - herHas(b) || (v!.kind_used[a] ?? 0) - (v!.kind_used[b] ?? 0))[0];
    const suggestedEntry = (list: Entry[]) => [...list].sort((a, b) => a.used - b.used || Number(b.rating === 'perfect') - Number(a.rating === 'perfect'))[0];
    function lookList(): Entry[] {
        if (!v || !kind)
            return [];
        const own = [...byKind(kind)].sort(order === 'popular'
            ? (a, b) => Number(b.rating === 'perfect') - Number(a.rating === 'perfect') || b.used - a.used
            : (a, b) => a.used - b.used);
        const want = Math.max(17, Math.ceil((own.length + 1) / 6) * 6 - 1);
        const more = [...(v.picker.related?.[kind] ?? []).flatMap((k) => byKind(k)), ...v.entries]
            .filter((e, i, all) => !own.includes(e) && all.indexOf(e) === i);
        return own.concat(more.slice(0, Math.max(0, want - own.length)));
    }
    function palList(): Palette[] {
        if (!v || !entry)
            return [];
        let list = paletteOptions(v, entry, order, patterned);
        if (palette?.own)
            list = [palette, ...list.filter((p) => key(p) !== key(palette))];
        const want = Math.max(6, Math.ceil((list.length + 2) / 4) * 4 - 2);
        if (list.length < want) {
            const other = paletteOptions(v, entry, order === 'popular' ? 'uncommon' : 'popular', patterned).filter((p) => !list.some((q) => key(q) === key(p)));
            list = list.concat(other.slice(0, want - list.length));
        }
        return list.slice(0, want);
    }
    const orderedKinds = () => [...(v?.kinds ?? [])].sort(order === 'popular'
        ? (a, b) => byKind(b).filter((e) => e.rating === 'perfect').length - byKind(a).filter((e) => e.rating === 'perfect').length
        : (a, b) => herHas(a) - herHas(b) || (v!.kind_used[a] ?? 0) - (v!.kind_used[b] ?? 0));
    const go = (next: Step) => {
        setFading(true);
        window.setTimeout(() => {
            setStep(next);
            setBuilding(false);
            setFading(false);
            const el = body.current;
            if (el) {
                el.scrollTop = 0;
                window.requestAnimationFrame(() => {
                    const picked = document.getElementById('lookpick-picked');
                    if (picked)
                        el.scrollTop = Math.max(0, picked.offsetTop - 8);
                });
            }
        }, 180);
    };
    function randomize() {
        if (!v)
            return;
        let k = kind, e = entry;
        if (order === 'uncommon') {
            const unseen = (list: Entry[]) => list.filter((x) => !x.preview);
            const least = (list: Entry[]) => {
                const floor = Math.min(...list.map((x) => x.used));
                return list.filter((x) => x.used === floor);
            };
            if (step === 'style') {
                const open = v.kinds.filter((x) => unseen(byKind(x)).length);
                k = rnd(open.length ? open : v.kinds);
                e = null;
            }
            if (step === 'style' || step === 'look') {
                const own = byKind(k!);
                e = rnd(unseen(own).length ? unseen(own) : least(own));
            }
        }
        else {
            if (step === 'style') {
                k = rnd(v.kinds);
                e = null;
            }
            if (step === 'style' || step === 'look')
                e = rnd(byKind(k!));
        }
        const pick = surprisePalette(v, e!, order, patterned);
        setKind(k);
        setEntry(e);
        setPalette(pick.palette);
        setPatterned(pick.patterned);
        go('ready');
    }
    const ready = rows.filter((r) => r.entry && r.palette);
    const pickedHere = many
        ? (step === 'ready' ? ready.length + customs.length > 0 : total > 0)
        : step === 'style' ? !!kind : step === 'look' ? !!entry : step === 'palette' ? !!palette : true;
    const setMode = (on: boolean) => {
        setMany(on);
        setStep('style');
        setKind(null);
        setEntry(null);
        setPalette(null);
        setCounts({});
        setRows([]);
        setCustoms([]);
    };
    const bump = (k: string, by: number) => {
        if (by > 0 && total >= WARDROBE_MAX)
            return;
        setCounts({ ...counts, [k]: Math.max(0, (counts[k] ?? 0) + by) });
    };
    const dealOne = (i: number, list: WardrobeRow[]) => {
        const others = list.filter((_, j) => j !== i);
        const next = dealWardrobeRow(v!, list[i]!.kind, list[i]!.toned ? dir.tone : 'library', dir.out, order, others, Math.random, dir.colours);
        return list.map((r, j) => (j === i ? { ...next, toned: list[i]!.toned && next.toned } : r));
    };
    const forward = () => {
        const next = steps[steps.indexOf(step) + 1]!;
        if (many && next === 'ready' && v)
            setRows(dealWardrobe(v, counts, dir, order));
        go(next);
    };
    async function suggest() {
        if (!brief.trim() || reading)
            return;
        setReading(true);
        const plan = await action(() => api.post<Plan>(`/api/cards/${card.id}/looks/plan`, { brief: brief.trim() }));
        setReading(false);
        if (!plan)
            return;
        setCounts(plan.looks);
        setCustoms(plan.custom ?? []);
        setDir({ tone: plan.tone, share: plan.share, out: plan.leave_out, colours: plan.colours ?? [] });
        if (plan.layered && v?.layers)
            setLayered(true);
        if (plan.styling)
            setStyling(plan.styling);
        if (plan.footwear)
            setShoes(plan.footwear);
        if (plan.accessories)
            setExtras(plan.accessories);
    }
    const wardrobeNote = (custom = false) => [
        !custom && styling.trim() && `${styling.trim().replace(/[.\s]+$/, '')}.`,
        shoes.trim() && t('lookpick.w.note_footwear', { text: shoes.trim() }),
        extras.trim() && t('lookpick.w.note_accessories', { text: extras.trim() }),
    ].filter(Boolean).join(' ').slice(0, 500);
    const addCustom = () => {
        const look = customText.trim();
        if (!look || total >= WARDROBE_MAX)
            return;
        setCustoms([...customs, { look, kind: '' }]);
        setCustomText('');
    };
    async function createAll() {
        if (!(ready.length + customs.length) || busy)
            return;
        setBusy(true);
        let made = 0, left = customs;
        for (const c of customs) {
            const done = await action(() => api.post(`/api/cards/${card.id}/looks/pick`, {
                custom: c.look, ...(c.kind ? { kind: c.kind } : {}), note: wardrobeNote(true),
                ...(v?.layers && (c.layered || layered !== null) ? { layered: layered ?? true } : {}),
            }));
            if (!done)
                break;
            made += 1;
            left = left.filter((x) => x !== c);
        }
        setCustoms(left);
        if (left.length) {
            setBusy(false);
            if (made) {
                flash(t('lookpick.w.queued', { count: made }));
                void refresh();
            }
            return;
        }
        for (const r of ready) {
            const done = await action(() => api.post(`/api/cards/${card.id}/looks/pick`, {
                kind: r.kind, entry: r.entry!.id, note: wardrobeNote(), ...(layered === null ? {} : { layered }),
                palette: r.palette!.map((p) => ({ garment: p.garment, color: p.color, pattern: p.pattern, fabric: p.fabric })),
            }));
            if (!done)
                break;
            made += 1;
        }
        setBusy(false);
        if (made) {
            flash(t('lookpick.w.queued', { count: made }));
            void refresh();
        }
        if (made === ready.length + customs.length)
            onClose();
        else
            setRows(rows.filter((r) => !ready.slice(0, Math.max(0, made - customs.length)).includes(r)));
    }
    async function create() {
        if (!entry || !palette || !kind || busy)
            return;
        setBusy(true);
        const done = await action(() => api.post(`/api/cards/${card.id}/looks/pick`, {
            kind, entry: entry.id, note, ...(layered === null ? {} : { layered }),
            palette: palette.map((p) => ({ garment: p.garment, color: p.color, pattern: p.pattern, fabric: p.fabric })),
        }));
        setBusy(false);
        if (done) {
            flash(t('action.queued'));
            void refresh();
            onClose();
        }
    }
    const showPeek = (src: string | null, el: HTMLElement) => {
        if (!src) {
            setPeek(null);
            return;
        }
        const r = el.getBoundingClientRect();
        setPeek({ src, left: r.right + 296 < window.innerWidth ? r.right + 12 : r.left - 292,
            top: Math.max(10, Math.min(r.top - 60, window.innerHeight - 380)) });
    };
    const label = useMemo(() => {
        if (!v)
            return '';
        if (many) {
            const n = step === 'ready' ? ready.length + customs.length : total;
            return n ? t('lookpick.w.total', { count: n }) : t('lookpick.w.pick_styles');
        }
        if (!pickedHere && step !== 'ready') {
            const el = body.current;
            return el && el.scrollHeight > el.clientHeight + 4 ? t('lookpick.scroll_more') : t('lookpick.pick_one');
        }
        const colours = palette && (step === 'palette' || step === 'ready') ? [...new Set(palette.map((p) => p.color))].join(' + ') : '';
        return [kind, entry && step !== 'style' ? entry.name : '', colours].filter(Boolean).join(' · ');
    }, [v, step, kind, entry, palette, pickedHere, building, order, patterned, many, total, rows, customs]);
    const kindShot = (k: string): string | null => {
        const shot = v?.kind_previews?.[k] ?? suggestedEntry(byKind(k).filter((e) => e.preview))?.preview ?? null;
        return shot ? thumbUrl(shot, 'grid') : null;
    };
    const slab = (id: string, picked: boolean, height: number | string, inner: React.ReactNode, onClick: () => void, extra?: React.CSSProperties, onEnter?: (el: HTMLElement) => void, pic?: string | null) => {
        const anyPicked = step === 'style' ? !!kind : step === 'look' ? !!entry : !!palette;
        const lit = hover === id;
        return (<div key={id} id={picked ? 'lookpick-picked' : undefined} onClick={onClick} onMouseEnter={(ev) => { setHover(id); onEnter?.(ev.currentTarget); }} onMouseLeave={() => { setHover(null); setPeek(null); }} style={{
                position: 'relative', cursor: 'pointer', height, boxSizing: 'border-box',
                border: `1px solid ${picked ? AMBER : lit ? 'rgba(217,164,65,.55)' : cream(0.14)}`, borderRadius: 9,
                padding: '10px 12px', overflow: 'hidden', display: 'flex', flexDirection: 'column', justifyContent: 'flex-end',
                background: lit ? 'linear-gradient(155deg, rgba(217,164,65,.17), rgba(239,231,219,.04) 55%)'
                    : 'linear-gradient(155deg, rgba(217,164,65,.08), rgba(239,231,219,.02) 55%)',
                opacity: anyPicked && !picked && !lit ? 0.4 : 1,
                transition: 'opacity .15s ease, border-color .15s ease, background .15s ease',
                ...(pic ? { isolation: 'isolate' as const } : {}),
                ...extra,
            }}>
        {pic && (<div style={{ position: 'absolute', inset: 0, zIndex: -1, backgroundSize: 'cover', backgroundPosition: 'center top',
                    backgroundImage: `linear-gradient(to top, rgba(24,21,18,.94) 0%, rgba(24,21,18,.6) 34%, rgba(24,21,18,0) 62%), url(${pic})` }}/>)}
        {inner}
      </div>);
    };
    const rec = (text: string) => (<div style={{ position: 'absolute', top: 8, left: 10, font: `600 7px ${mono}`, letterSpacing: '.16em', color: AMBER }}>{text}</div>);
    const big = (text: string, size = 19, italic = false) => (<div style={{ font: `${italic ? 'italic ' : ''}400 ${size}px/1.1 ${serif}`, color: CREAM }}>{text}</div>);
    const lab = (text: string, title?: string) => (<div title={title} style={{ font: `7.5px ${mono}`, letterSpacing: '.13em', color: cream(0.42), marginTop: 5,
            textTransform: 'uppercase', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{text}</div>);
    const special = (id: string, tag: string, title: string, onClick: () => void, height: number, tone: 'rand' | 'write' | 'custom') => slab(id, false, height, (<>
        <div style={{ font: `600 7.5px ${mono}`, letterSpacing: '.16em', color: cream(0.6), marginBottom: 'auto' }}>{tag}</div>
        {big(title, 19, true)}
      </>), onClick, {
        justifyContent: 'space-between',
        ...(tone === 'rand' ? { background: 'linear-gradient(155deg, rgba(120,170,200,.2), rgba(239,231,219,.02) 60%)', borderColor: 'rgba(120,170,200,.4)' }
            : tone === 'write' ? { background: 'transparent', borderStyle: 'dashed' }
                : { borderStyle: 'dashed', borderColor: 'rgba(217,164,65,.45)' }),
    });
    const grid = (cols: number, children: React.ReactNode) => (<div style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: 9, paddingBottom: 4 }}>{children}</div>);
    const band = (p: Cloth, height: number | string, extra?: React.CSSProperties) => (<div style={{ height, borderRadius: 4, border: `1px solid ${cream(0.18)}`, background: clothCss(p, v!), ...extra }}/>);
    const palLabel = (pal: Cloth[]) => pal.map((p) => isDenim(p)
        ? `${denimOf?.wash_names[p.color] ?? p.color} ${p.garment}`
        : `${p.color}${p.pattern !== plain ? ` ${p.pattern.toLowerCase()}` : ''} ${p.garment}`).join(' · ');
    function fabricOptions(p: Cloth) {
        const all = [...v!.fabrics].sort((a, b) => a.localeCompare(b));
        const row = (v!.picker.piece_fabrics ?? []).find((r) => words(p.garment).some((w) => r.words.includes(w)));
        const first = (row?.fabrics ?? v!.picker.default_fabrics).filter((f) => all.includes(f));
        if (p.fabric && !first.includes(p.fabric))
            first.unshift(p.fabric);
        return (<>
        {first.map((f) => <option key={f} value={f}>{f}</option>)}
        <option disabled>──────────</option>
        {all.filter((f) => !first.includes(f)).map((f) => <option key={f} value={f}>{f}</option>)}
      </>);
    }
    const setPiece = (i: number, change: Partial<Cloth>) => setPalette(Object.assign((palette ?? []).map((p, j) => (j === i ? { ...p, ...change } : p)), { own: true }));
    function stage(): React.ReactNode {
        if (!v)
            return <div style={{ font: `600 9px ${mono}`, letterSpacing: '.16em', color: cream(0.5), padding: 20 }}>{t('lookpick.loading')}</div>;
        if (step === 'style') {
            const sk = suggestedKind();
            return grid(6, <>
        {orderedKinds().slice(0, 10).map((k) => slab(`k:${k}`, many ? !!counts[k] : k === kind, STYLE_TILE, (<>
            {k === sk && rec(t('lookpick.recommended'))}
            {many && !!counts[k] && (<div style={{ position: 'absolute', top: 6, right: 8, display: 'flex', alignItems: 'center', gap: 7 }}>
                <span onClick={(ev) => { ev.stopPropagation(); bump(k, -1); }} title={t('lookpick.w.one_less')} style={{ font: `600 12px ${mono}`, color: CREAM, border: `1px solid ${cream(0.3)}`, borderRadius: 4, padding: '0 6px', lineHeight: '16px' }}>−</span>
                <span style={{ font: `700 13px ${mono}`, color: AMBER }}>×{counts[k]}</span>
              </div>)}
            {big(k.charAt(0).toUpperCase() + k.slice(1))}
            {lab(`${t('lookpick.n_looks', { count: byKind(k).length })}${herHas(k) ? '' : ` · ${t('lookpick.new_in_wardrobe')}`}`)}
          </>), many ? () => bump(k, 1) : () => { setKind(k); setEntry(null); setPalette(null); }, many ? { opacity: 1, ...(counts[k] ? { borderWidth: 2, padding: '9px 11px' } : {}) } : undefined, (el) => showPeek(kindShot(k), el), kindShot(k)))}
        {special('rand', t('lookpick.randomize'), t('lookpick.surprise_me'), many ? () => {
                    const least = [...v.kinds].sort((a, b) => herHas(a) - herHas(b) || (v.kind_used[a] ?? 0) - (v.kind_used[b] ?? 0));
                    setCounts(Object.fromEntries(least.slice(0, 6).map((k) => [k, 1])));
                } : randomize, STYLE_TILE, 'rand')}
        {special('write', t('lookpick.advanced'), t('lookpick.manual_form'), onManual, STYLE_TILE, 'write')}
      </>);
        }
        if (step === 'direction') {
            const chip = (on: boolean, text: string, onClick: () => void, family = false) => (<span key={`${family ? 'all:' : ''}${text}`} onClick={onClick} style={{
                    cursor: 'pointer', font: `${on ? 700 : 600} 9px ${mono}`, letterSpacing: '.14em', padding: on ? '5px 11px' : '6px 12px',
                    borderRadius: family ? 5 : 99, whiteSpace: 'nowrap', textTransform: 'uppercase',
                    background: family ? cream(0.06) : 'transparent',
                    color: on ? AMBER : cream(0.55), border: on ? `2px solid ${AMBER}` : `1px solid ${cream(0.18)}`,
                }}>{text}</span>);
            const name = (text: string) => (<div style={{ font: `600 8.5px ${mono}`, letterSpacing: '.2em', color: cream(0.45) }}>{text}</div>);
            const line = (value: string, set: (s: string) => void, hint: string) => (<input value={value} maxLength={200} placeholder={hint} onChange={(ev) => set(ev.target.value)} style={{ ...selectStyle, font: `italic 400 15px ${serif}`, padding: '7px 10px' }}/>);
            const tones: Tone[] = ['library', 'darker', 'lighter'], shares: Share[] = ['all', 'half', 'few'];
            return (<div style={{ display: 'grid', gridTemplateColumns: '150px 1fr', gap: '11px 14px', alignItems: 'center', padding: '4px 0' }}>
          {name(t('lookpick.w.colour'))}
          <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap' }}>
            {tones.map((x) => chip(dir.tone === x, t(TONE_KEY[x]), () => setDir({ ...dir, tone: x })))}
          </div>
          {dir.tone !== 'library' && name(t('lookpick.w.how_many'))}
          {dir.tone !== 'library' && (<div style={{ display: 'flex', gap: 7, flexWrap: 'wrap' }}>
              {shares.map((x) => chip(dir.share === x, t(SHARE_KEY[x]), () => setDir({ ...dir, share: x })))}
            </div>)}
          {name(t('lookpick.w.colours'))}
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            {Object.keys(v.swatches).map((c) => {
                    const on = (dir.colours ?? []).includes(c);
                    return (<span key={c} title={c} onClick={() => setDir({ ...dir, colours: on ? (dir.colours ?? []).filter((o) => o !== c) : [...(dir.colours ?? []), c] })} style={{ width: 19, height: 19, borderRadius: '50%', cursor: 'pointer', background: v.swatches[c], border: `1px solid ${cream(0.25)}`,
                            boxShadow: on ? `rgba(29,25,22,1) 0 0 0 2px, ${AMBER} 0 0 0 4px` : undefined }}/>);
                })}
            {(dir.colours ?? []).length > 0 && (<span style={{ font: `700 9px ${mono}`, letterSpacing: '.12em', color: AMBER, textTransform: 'uppercase', marginLeft: 6 }}>{(dir.colours ?? []).join(' · ')}</span>)}
          </div>
          {name(t('lookpick.w.leave_out'))}
          
          <div>
          {(v.picker.fabric_groups ?? []).length > 0 && (<div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', marginBottom: 7 }}>
              {(v.picker.fabric_groups ?? []).map((g) => {
                        const on = g.fabrics.every((f) => dir.out.includes(f));
                        const text = t('lookpick.w.family', { name: g.name });
                        return chip(on, on ? `${text} ×` : text, () => setDir({
                            ...dir,
                            out: on ? dir.out.filter((o) => !g.fabrics.includes(o))
                                : [...dir.out, ...g.fabrics.filter((f) => !dir.out.includes(f))],
                        }), true);
                    })}
            </div>)}
          <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap' }}>
            {libraryFabrics(v).slice(0, 14).map((f) => chip(dir.out.includes(f), dir.out.includes(f) ? `${f} ×` : f, () => setDir({ ...dir, out: dir.out.includes(f) ? dir.out.filter((o) => o !== f) : [...dir.out, f] })))}
          </div>
          </div>
          {name(t('lookpick.w.styling'))}
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {line(styling, setStyling, t('lookpick.w.styling_hint'))}
            {v.layers && chip(layered === true, t('lookpick.layered'), () => setLayered(layered === true ? null : true))}
          </div>
          {name(t('lookpick.w.footwear'))}
          {line(shoes, setShoes, t('lookpick.w.footwear_hint'))}
          {name(t('lookpick.w.custom'))}
          <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', alignItems: 'center' }}>
            {customs.map((c, i) => chip(true, `${c.look} ×`, () => setCustoms(customs.filter((_, j) => j !== i))))}
            <input value={customText} maxLength={200} placeholder={t('lookpick.w.custom_hint')} onChange={(ev) => setCustomText(ev.target.value)} onKeyDown={(ev) => { if (ev.key === 'Enter')
                addCustom(); }} style={{ ...selectStyle, flex: 1, minWidth: 220, font: `italic 400 15px ${serif}`, padding: '7px 10px' }}/>
            {chip(false, t('lookpick.w.add'), addCustom)}
          </div>
          {name(t('lookpick.w.accessories'))}
          {line(extras, setExtras, t('lookpick.w.accessories_hint'))}
        </div>);
        }
        if (many && step === 'ready') {
            const act = (text: string, onClick: () => void) => (<span onClick={onClick} style={{ cursor: 'pointer', font: `600 8.5px ${mono}`, letterSpacing: '.16em', padding: '5px 11px',
                    borderRadius: 99, color: cream(0.6), border: `1px solid ${cream(0.18)}`, whiteSpace: 'nowrap' }}>{text}</span>);
            return (<div>
          {rows.map((r, i) => (<div key={i} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '9px 0', borderBottom: `1px solid ${cream(0.08)}` }} onMouseEnter={(ev) => showPeek(r.entry?.preview ? thumbUrl(r.entry.preview, 'grid') : null, ev.currentTarget)} onMouseLeave={() => setPeek(null)}>
              <div style={{ display: 'flex', gap: 3, flex: 'none', width: 92 }}>
                {(r.palette ?? []).map((p, j) => <React.Fragment key={j}>{band(p, 26, { flex: 1 })}</React.Fragment>)}
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ font: `400 18px/1.15 ${serif}`, color: CREAM, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  <i style={{ color: AMBER }}>{r.kind}</i>
                  {r.entry ? t('lookpick.built_on', { look: r.entry.name.toLowerCase() }) : ` · ${t('lookpick.w.none_left', { fabrics: dir.out.join(', ').toLowerCase() })}`}
                </div>
                {r.palette && lab(palLabel(r.palette), palLabel(r.palette))}
              </div>
              {r.toned && <span style={{ font: `700 9px ${mono}`, letterSpacing: '.14em', color: AMBER, textTransform: 'uppercase' }}>{t(TONE_KEY[dir.tone])}</span>}
              {r.entry && act(t('lookpick.w.reroll'), () => setRows(dealOne(i, rows)))}
              {act(t('lookpick.w.drop'), () => setRows(rows.filter((_, j) => j !== i)))}
            </div>))}
          {customs.map((c, i) => (<div key={`c${i}`} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '9px 0', borderBottom: `1px solid ${cream(0.08)}` }}>
              <div style={{ flex: 'none', width: 92, height: 26, borderRadius: 4, border: `1px dashed ${cream(0.3)}` }}/>
              <div style={{ flex: 1, minWidth: 0, font: `400 18px/1.15 ${serif}`, color: CREAM, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                <i style={{ color: AMBER }}>{t('lookpick.w.custom_row')}</i>, {c.look}
              </div>
              {act(t('lookpick.w.drop'), () => setCustoms(customs.filter((_, j) => j !== i)))}
            </div>))}
          {wardrobeNote() && (<div style={{ font: `italic 400 15px/1.5 ${serif}`, color: cream(0.6), padding: '10px 0 4px' }}>{wardrobeNote()}</div>)}
        </div>);
        }
        if (step === 'look') {
            const se = suggestedEntry(byKind(kind!));
            return grid(6, <>
        {lookList().map((e) => slab(`e:${e.id}`, e === entry, 86, (<>
            {e === se && rec(t('lookpick.recommended'))}
            {big(e.name, 17)}
            {lab(e.kind !== kind ? t('lookpick.also', { kind: e.kind }) : e.pieces.map((p) => p.garment).join(' · '))}
          </>), () => { setEntry(e); setPalette(null); }, undefined, (el) => showPeek(e.preview ? thumbUrl(e.preview, 'grid') : null, el)))}
        {special('rand', t('lookpick.randomize'), t('lookpick.surprise_me'), randomize, 86, 'rand')}
      </>);
        }
        if (step === 'palette' && building && palette) {
            return (<div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-evenly', gap: 18, minHeight: BODY_HEIGHT - 4, padding: '6px 0' }}>
          {palette.map((p, i) => (<div key={i} style={{ display: 'grid', gridTemplateColumns: hasPatterns ? '130px 1fr 130px 130px' : '130px 1fr 130px', gap: '12px 14px', alignItems: 'center' }}>
              <div style={{ font: `400 17px ${serif}`, color: CREAM }}>{p.garment}</div>
              <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                {Object.keys(v.swatches).map((c) => (<span key={c} title={c} onClick={() => setPiece(i, { color: c })} style={{
                            width: 17, height: 17, borderRadius: '50%', cursor: 'pointer', background: v.swatches[c],
                            border: `1px solid ${cream(0.25)}`, boxShadow: p.color === c ? 'rgba(29,25,22,1) 0 0 0 2px, rgba(239,231,219,1) 0 0 0 3px' : undefined,
                        }}/>))}
              </div>
              {hasPatterns && (<select value={p.pattern} onChange={(ev) => setPiece(i, { pattern: ev.target.value })} style={selectStyle}>
                  {v.patterns.map((o) => <option key={o} value={o}>{o}</option>)}
                </select>)}
              <select value={p.fabric} onChange={(ev) => setPiece(i, { fabric: ev.target.value })} style={selectStyle}>
                {fabricOptions(p)}
              </select>
              {band(p, 28, { gridColumn: '1 / -1' })}
            </div>))}
        </div>);
        }
        if (step === 'palette') {
            const list = palList();
            return grid(4, <>
        {list.map((pal, i) => slab(`p:${key(pal)}`, !!palette && key(pal) === key(palette), 141, (<>
            {pal.own ? rec(t('lookpick.your_swatch')) : i === (list[0]?.own ? 1 : 0) && !patterned && rec(t('lookpick.recommended'))}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 3, flex: 1, marginTop: 16 }}>
              {pal.map((p, j) => <React.Fragment key={j}>{band(p, '100%', { flex: 1, minHeight: 14 })}</React.Fragment>)}
            </div>
            {lab(palLabel(pal), palLabel(pal))}
          </>), () => setPalette(pal), { justifyContent: 'flex-start' }))}
        {special('custom', t('lookpick.custom'), t('lookpick.build_each'), () => {
                    if (!palette)
                        setPalette(suggestedPalette(v, entry!));
                    setBuilding(true);
                }, 141, 'custom')}
        {special('rand', t('lookpick.randomize'), t('lookpick.surprise_me'), randomize, 141, 'rand')}
      </>);
        }
        return (<div style={{ display: 'flex', gap: 18, alignItems: 'stretch', height: BODY_HEIGHT - 4 }}>
        {entry?.preview && (<div style={{ height: '100%', aspectRatio: '140 / 172', flex: 'none', boxSizing: 'border-box',
                    border: '6px solid #F8F5EE', borderBottomWidth: 16,
                    backgroundImage: `url(${thumbUrl(entry.preview, 'grid')})`, backgroundSize: 'cover', backgroundPosition: 'center top' }}/>)}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0 }}>
          <div style={{ font: `400 22px/1.25 ${serif}`, color: CREAM }}>
            <i style={{ color: AMBER }}>{kind}</i>{t('lookpick.built_on', { look: entry?.name.toLowerCase() ?? '' })}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {(palette ?? []).map((p, i) => (<div key={i} style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                {band(p, 20, { width: 110, flex: 'none' })}
                <span style={{ font: `8px ${mono}`, letterSpacing: '.14em', color: cream(0.45), textTransform: 'uppercase' }}>
                  {palLabel([p])} · {p.fabric}
                </span>
              </div>))}
          </div>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 5 }}>
              <div style={{ font: `8px ${mono}`, letterSpacing: '.22em', color: cream(0.4) }}>{t('lookpick.creative_note')}</div>
              <div style={{ flex: 1 }}/>
              {v.layers && (() => {
                const on = layered ?? v.layers.kinds.includes(kind ?? '');
                return (<span onClick={() => setLayered(!on)} style={{
                        cursor: 'pointer', font: `${on ? 700 : 600} 8.5px ${mono}`, letterSpacing: '.16em', padding: on ? '4px 10px' : '5px 11px',
                        borderRadius: 99, color: on ? AMBER : cream(0.5), border: on ? `2px solid ${AMBER}` : `1px solid ${cream(0.18)}`,
                    }}>{t('lookpick.layered')}</span>);
            })()}
            </div>
            <textarea value={note} maxLength={500} onChange={(ev) => setNote(ev.target.value)} placeholder={t('lookpick.note_placeholder')} style={{ flex: 1, minHeight: 60, resize: 'none', boxSizing: 'border-box', outline: 'none',
                background: cream(0.04), border: `1px solid ${cream(0.14)}`, borderRadius: 6, color: CREAM,
                font: `italic 400 15px/1.5 ${serif}`, padding: '10px 12px' }}/>
          </div>
        </div>
      </div>);
    }
    const at = steps.indexOf(step);
    const pill = (on: boolean, text: string, onClick: () => void) => (<span onClick={onClick} style={{
            cursor: 'pointer', font: `600 8.5px ${mono}`, letterSpacing: '.16em', padding: '5px 11px', borderRadius: 99,
            whiteSpace: 'nowrap', color: on ? '#161311' : cream(0.45), background: on ? CREAM : 'transparent',
            border: `1px solid ${on ? CREAM : cream(0.16)}`,
        }}>{text}</span>);
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 80, background: 'rgba(6,5,4,.8)', display: 'grid', placeItems: 'center', padding: '2vh 16px' }}>
      <div style={{ width: 'min(940px, 96vw)', background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.72)', display: 'flex', flexDirection: 'column' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '14px 18px 12px', flexWrap: 'wrap' }}>
          <div style={{ font: `600 9px ${mono}`, letterSpacing: '.26em', color: AMBER }}>
            {t('lookpick.new_look', { outfit: (vocab?.outfit_noun ?? 'outfit').toUpperCase() })} — {card.name.toUpperCase()}
          </div>
          <div style={{ display: 'flex', gap: 12, font: `600 9px ${mono}`, letterSpacing: '.2em' }}>
            {steps.map((s, i) => (<span key={s} onClick={i < at ? () => go(s) : undefined} style={{
                cursor: i < at ? 'pointer' : 'default',
                color: i === at ? CREAM : i < at ? cream(0.7) : cream(0.3),
                borderBottom: i === at ? `1px solid ${AMBER}` : undefined, paddingBottom: i === at ? 3 : 0,
            }}>{t(STEP_KEY[s])}</span>))}
          </div>
          <div style={{ flex: 1 }}/>
          {step === 'style' && pill(!many, t('lookpick.w.one'), () => { if (many)
        setMode(false); })}
          {step === 'style' && pill(many, t('lookpick.w.many'), () => { if (!many)
        setMode(true); })}
          {step === 'style' && <span style={{ width: 1, height: 16, background: cream(0.16) }}/>}
          {step !== 'ready' && pill(order === 'popular', t('lookpick.popular'), () => setOrder('popular'))}
          {step !== 'ready' && pill(order === 'uncommon', t('lookpick.uncommon'), () => setOrder('uncommon'))}
          {step === 'palette' && !building && hasPatterns && pill(patterned, t('lookpick.pattern'), () => setPatterned(!patterned))}
          {pill(false, t('action.close'), onClose)}
        </div>
        <div ref={body} style={{ padding: '2px 18px', height: BODY_HEIGHT, overflow: 'auto' }}>
          <div style={{ opacity: fading ? 0 : 1, transform: fading ? 'translateY(6px)' : 'none', transition: 'opacity .18s ease, transform .18s ease' }}>
            {stage()}
          </div>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto minmax(0, 1fr)', alignItems: 'center', gap: 12, padding: '12px 18px 14px',
            marginTop: 12, borderTop: `1px solid ${cream(0.1)}`, minHeight: 62, boxSizing: 'border-box' }}>
          {many && step === 'style' && v?.brief ? (<div style={{ gridColumn: '1 / 3', display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
              <input value={brief} maxLength={500} placeholder={t('lookpick.w.brief_hint')} onChange={(ev) => setBrief(ev.target.value)} onKeyDown={(ev) => { if (ev.key === 'Enter')
            void suggest(); }} style={{ ...selectStyle, flex: 1, minWidth: 0, font: `italic 400 15px ${serif}`, padding: '7px 10px' }}/>
              <button type="button" disabled={reading || !brief.trim()} onClick={() => void suggest()} style={{ ...ghostBtn, opacity: reading || !brief.trim() ? 0.5 : 1, whiteSpace: 'nowrap' }}>
                {reading ? t('lookpick.w.reading') : t('lookpick.w.suggest')}
              </button>
              {total > 0 && (<span style={{ font: `700 9px ${mono}`, letterSpacing: '.16em', color: AMBER, whiteSpace: 'nowrap' }}>{label}</span>)}
            </div>) : (<>
              <div>
                {step !== 'style' && (<button type="button" onClick={() => go(steps[at - 1]!)} style={ghostBtn}>{t('lookpick.previous')}</button>)}
              </div>
              <div style={{ font: `600 8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.55), textTransform: 'uppercase',
                whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 420, textAlign: 'center' }}>{label}</div>
            </>)}
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            {pickedHere && v && (<button type="button" disabled={busy} onClick={() => (step === 'ready' ? void (many ? createAll() : create()) : forward())} style={{ ...primaryBtn, opacity: busy ? 0.5 : 1 }}>
                {step !== 'ready' ? t('lookpick.next') : many ? t('lookpick.w.create', { count: ready.length + customs.length }) : t('lookpick.create')}
              </button>)}
          </div>
        </div>
      </div>
      {peek && (<div style={{ position: 'fixed', zIndex: 90, left: peek.left, top: peek.top, width: 280, aspectRatio: '140 / 172',
                backgroundImage: `url(${peek.src})`, backgroundSize: 'cover', backgroundPosition: 'center top', border: '8px solid #F8F5EE', borderBottomWidth: 20,
                boxShadow: '0 24px 60px rgba(0,0,0,.7)', pointerEvents: 'none', boxSizing: 'border-box' }}/>)}
    </div>);
}
const selectStyle: React.CSSProperties = {
    width: '100%', background: '#161311', border: `1px solid ${cream(0.18)}`, borderRadius: 5, color: CREAM,
    font: `11px ${mono}`, padding: '6px 8px', boxSizing: 'border-box',
};
