import type { AccentPill, Axis, Card, CardAxisKey, CastingRules } from './types';
import { authoringText, type RosterAuthoring } from './packageAuthoring';
export interface Slot {
    value: string;
    count: number;
    group: string | null;
}
export interface GroupTally {
    label: string;
    slots: Slot[];
    count: number;
}
export interface AxisTally {
    key: CardAxisKey;
    label: string;
    optional: boolean;
    slots: Slot[];
    strays: Slot[];
    blank: number;
    used: number;
    offered: number;
    groups: GroupTally[] | null;
    top: Slot | null;
}
export interface RosterStats {
    total: number;
    axes: AxisTally[];
    combinations: number;
}
function axisOptions(axis: Axis): Slot[] {
    if (axis.groups?.length) {
        const offered = axis.options?.length ? new Set(axis.options) : null;
        return axis.groups.flatMap((group) => group.options.filter((value) => !offered || offered.has(value))
            .map((value) => ({ value, count: 0, group: group.label })));
    }
    return axis.options.map((value) => ({ value, count: 0, group: null }));
}
export function signature(card: Card, axes: Axis[]): string {
    return axes.map((axis) => String(card[axis.key] ?? '')).join('\u0001');
}
export function rosterStats(cards: Card[], axes: Axis[]): RosterStats {
    const tallies = axes.map<AxisTally>((axis) => {
        const slots = axisOptions(axis);
        const index = new Map(slots.map((slot) => [slot.value, slot]));
        const strays = new Map<string, Slot>();
        let blank = 0;
        for (const card of cards) {
            const value = String(card[axis.key] ?? '').trim();
            if (!value) {
                blank++;
                continue;
            }
            const slot = index.get(value);
            if (slot) {
                slot.count++;
                continue;
            }
            const stray = strays.get(value);
            if (stray)
                stray.count++;
            else
                strays.set(value, { value, count: 1, group: null });
        }
        const groups = axis.groups?.length
            ? axis.groups.map<GroupTally>((group) => {
                const owned = group.options.map((value) => index.get(value)!).filter(Boolean);
                return {
                    label: group.label,
                    slots: owned,
                    count: owned.reduce((sum, slot) => sum + slot.count, 0),
                };
            })
            : null;
        const ranked = [...slots].sort((a, b) => b.count - a.count);
        return {
            key: axis.key,
            label: axis.label,
            optional: !!axis.optional,
            slots,
            strays: [...strays.values()].sort((a, b) => b.count - a.count),
            blank,
            used: slots.filter((slot) => slot.count > 0).length,
            offered: slots.length,
            groups,
            top: ranked[0]?.count ? ranked[0] : null,
        };
    });
    return {
        total: cards.length,
        axes: tallies,
        combinations: new Set(cards.map((card) => signature(card, axes))).size,
    };
}
export const OTHER = '__other__';
export const UNSET = '__unset__';
export interface FlowNode {
    id: string;
    label: string;
    count: number;
}
export interface FlowColumn {
    key: CardAxisKey;
    label: string;
    nodes: FlowNode[];
    folded: number;
}
export interface FlowLink {
    source: string;
    target: string;
    count: number;
}
export interface Flow {
    columns: FlowColumn[];
    links: FlowLink[][];
    total: number;
}
function bucketOf(card: Card, axis: Axis, groupByValue: Map<string, string>): string {
    const value = String(card[axis.key] ?? '').trim();
    if (!value)
        return UNSET;
    return groupByValue.get(value) ?? value;
}
function groupIndex(axis: Axis): Map<string, string> {
    const index = new Map<string, string>();
    for (const group of axis.groups ?? []) {
        for (const option of group.options)
            index.set(option, group.label);
    }
    return index;
}
export function buildFlow(cards: Card[], picked: Axis[], maxNodes = 6): Flow {
    const indexes = picked.map(groupIndex);
    const paths = cards.map((card) => picked.map((axis, i) => bucketOf(card, axis, indexes[i]!)));
    const columns = picked.map<FlowColumn>((axis, i) => {
        const counts = new Map<string, number>();
        for (const path of paths)
            counts.set(path[i]!, (counts.get(path[i]!) ?? 0) + 1);
        const unset = counts.get(UNSET) ?? 0;
        counts.delete(UNSET);
        const ranked = [...counts.entries()].sort((a, b) => b[1] - a[1]);
        const kept = ranked.slice(0, maxNodes);
        const tail = ranked.slice(maxNodes);
        const nodes: FlowNode[] = kept.map(([label, count]) => ({ id: label, label, count }));
        if (tail.length) {
            nodes.push({ id: OTHER, label: OTHER, count: tail.reduce((s, [, n]) => s + n, 0) });
        }
        if (unset)
            nodes.push({ id: UNSET, label: UNSET, count: unset });
        return { key: axis.key, label: axis.label, nodes, folded: tail.length };
    });
    const alive = columns.map((column) => new Set(column.nodes.map((node) => node.id)));
    const land = (bucket: string, i: number) => (alive[i]!.has(bucket) ? bucket : OTHER);
    const links: FlowLink[][] = [];
    for (let i = 0; i + 1 < picked.length; i++) {
        const pair = new Map<string, number>();
        for (const path of paths) {
            const key = `${land(path[i]!, i)}\0${land(path[i + 1]!, i + 1)}`;
            pair.set(key, (pair.get(key) ?? 0) + 1);
        }
        links.push([...pair.entries()]
            .map(([key, count]) => {
            const [source, target] = key.split('\0') as [
                string,
                string
            ];
            return { source, target, count };
        })
            .sort((a, b) => b.count - a.count));
    }
    return { columns, links, total: cards.length };
}
export function hairSwatch(value: string, config?: RosterAuthoring): string {
    if (config?.swatches[value])
        return config.swatches[value];
    for (const [pattern, hex] of config?.swatch_words ?? []) {
        if (new RegExp(pattern, 'i').test(value))
            return hex;
    }
    return '#6B655C';
}
export type DraftKind = 'similar' | 'unique' | 'opposite';
export interface Draft {
    authoring: RosterAuthoring;
    kind: DraftKind;
    fields: Partial<Record<CardAxisKey, string>>;
    brief: string;
    swapped: CardAxisKey | null;
    swaps: CardAxisKey[];
    changed: CardAxisKey[];
    heldGroup: string | null;
    novel: boolean;
    locks: Locks;
}
const unseeded = () => Math.random();
let rand: () => number = unseeded;
export function draftSeed(print: string, pins: string, kind: DraftKind, roll: number): string {
    return [print, pins, kind, String(roll)].join('|');
}
function seededRandom(seed: string): () => number {
    let h = 2166136261 >>> 0;
    for (let i = 0; i < seed.length; i++)
        h = Math.imul(h ^ seed.charCodeAt(i), 16777619) >>> 0;
    let a = h;
    return () => {
        a = (a + 0x6D2B79F5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}
const sample = <T,>(list: T[]): T => list[Math.floor(rand() * list.length)]!;
function weighted<T>(items: T[], weights: number[]): T {
    const total = weights.reduce((sum, weight) => sum + weight, 0);
    let ticket = rand() * total;
    for (let i = 0; i < items.length; i++) {
        ticket -= weights[i]!;
        if (ticket < 0)
            return items[i]!;
    }
    return items[items.length - 1]!;
}
const POOL_FLOOR = 3;
const POOL_SHARE = 0.6;
function coldest(slots: Slot[]): Slot | null {
    if (!slots.length)
        return null;
    const sorted = [...slots].sort((a, b) => a.count - b.count);
    const unused = sorted.filter((slot) => slot.count === 0).length;
    return sample(sorted.slice(0, Math.max(POOL_FLOOR, unused)));
}
function thin(slots: Slot[]): Slot | null {
    if (!slots.length)
        return null;
    const sorted = [...slots].sort((a, b) => a.count - b.count);
    const unused = sorted.filter((slot) => slot.count === 0);
    const half = sorted.slice(0, Math.max(POOL_FLOOR, Math.ceil(sorted.length * POOL_SHARE)));
    return sample([...half, ...unused, ...unused]);
}
function houseValue(tally: AxisTally): string {
    if (tally.optional && tally.blank >= (tally.top?.count ?? 0))
        return '';
    return tally.top?.value ?? thin(tally.slots)?.value ?? '';
}
const GROUP_FLOOR = 0.35;
function pickGroup(tally: AxisTally, end: 'room' | 'cold'): GroupTally | null {
    const groups = tally.groups;
    if (!groups?.length)
        return null;
    const busiest = groups.reduce((most, group) => Math.max(most, group.count), 0);
    return weighted(groups, groups.map((group) => GROUP_FLOOR + (end === 'room'
        ? group.slots.filter((slot) => slot.count === 0).length / (group.slots.length || 1)
        : (busiest - group.count) / (busiest || 1))));
}
function composeBrief(kind: DraftKind, fields: Partial<Record<CardAxisKey, string>>, axes: Axis[], swaps: CardAxisKey[], config: RosterAuthoring, factsOnly = false): string {
    const phrase = (key: CardAxisKey, value: string) => authoringText(config.clauses[key] ?? '{value}', { value });
    const spoken = new Set<CardAxisKey>([config.lead_axis, ...config.excluded_axes,
        ...config.hair_order, config.hair_worn_axis]);
    const secondary = fields[config.secondary_axis];
    const lead = [fields[config.lead_axis], secondary ? phrase(config.secondary_axis, secondary) : '']
        .filter(Boolean).join(', ');
    const body = axes.filter(axis => !spoken.has(axis.key) && axis.key !== config.secondary_axis)
        .map(axis => fields[axis.key] ? phrase(axis.key, fields[axis.key]!) : '')
        .filter(Boolean).join('; ');
    const grouped = config.hair_order.map(key => fields[key]).filter(Boolean);
    const wornValue = fields[config.hair_worn_axis];
    const groupedText = grouped.length ? authoringText(config.hair_template, {
        value: grouped.join(', '),
        worn: wornValue ? authoringText(config.hair_worn_template, { value: wornValue }) : '',
    }) : '';
    const hair = new Set<CardAxisKey>([...config.hair_order, config.hair_worn_axis]);
    const changed = swaps.filter(key => fields[key] && !hair.has(key))
        .map(key => phrase(key, fields[key]!));
    const hook = changed.length
        ? authoringText(config.hook, { value: changed.join(' and ') }) : '';
    const spec = [lead && `${lead}.`, body && `${body[0]!.toUpperCase()}${body.slice(1)}.`, groupedText]
        .filter(Boolean).join(' ');
    if (factsOnly)
        return '';
    return [config.openers[kind], spec, hook, config.closer].filter(Boolean).join(' ');
}
export interface HeadlineBit {
    text: string;
    accent: boolean;
}
export function headline(draft: Draft, age: number | null, axes: Axis[]): HeadlineBit[] {
    const config = draft.authoring;
    const bits: HeadlineBit[] = [];
    const say = (text: string, accent = false) => {
        if (text)
            bits.push({ text, accent });
    };
    say(age != null ? authoringText(config.headline_age, { age }) : config.headline_prefix);
    const spoken = new Set<CardAxisKey>(config.headline_omit);
    for (const segment of config.headline_segments) {
        segment.keys.forEach(key => spoken.add(key));
        const present = segment.keys.filter(key => !!draft.fields[key]);
        if (!present.length)
            continue;
        say(segment.prefix ?? '');
        present.forEach((key, index) => {
            if (index)
                say(' ');
            const value = draft.fields[key]!;
            say(segment.lower ? value.toLowerCase() : value, (draft.changed ?? draft.swaps).includes(key));
        });
        say(segment.suffix ?? '');
    }
    for (const axis of axes) {
        if (spoken.has(axis.key) || !draft.fields[axis.key])
            continue;
        say(', ');
        say(draft.fields[axis.key]!.toLowerCase(), (draft.changed ?? draft.swaps).includes(axis.key));
    }
    say('.');
    return bits;
}
export type Locks = Partial<Record<CardAxisKey, string>>;
function allowed(tally: AxisTally, bucket: string): Slot[] {
    if (bucket === UNSET)
        return [];
    return tally.slots.filter((slot) => slot.group === bucket || slot.value === bucket);
}
export type Offered = Partial<Record<CardAxisKey, string>>[];
function fresh(pool: Slot[], key: CardAxisKey, offered: Offered): Slot[] {
    if (!offered.length)
        return pool;
    const seen = new Set(offered.map((fields) => fields[key]).filter(Boolean));
    if (!seen.size)
        return pool;
    const rest = pool.filter((slot) => !seen.has(slot.value));
    return rest.length ? rest : pool;
}
function settleCompatibility(fields: Partial<Record<CardAxisKey, string>>, byKey: Map<CardAxisKey, AxisTally>, locks: Locks, keep: CardAxisKey[], pick: (slots: Slot[]) => Slot | null, config: RosterAuthoring): void {
    const { left_axis: left, right_axis: right } = config.compatibility;
    const leftValues = new Set(config.too_short);
    const rightValues = new Set(config.needs_length);
    const length = fields[left] ?? '';
    const worn = fields[right] ?? '';
    if (!length || !worn)
        return;
    if (!leftValues.has(length) || !rightValues.has(worn))
        return;
    const lengthHeld = left in locks || keep.includes(left);
    const wornHeld = right in locks || keep.includes(right);
    if (left in locks && right in locks)
        return;
    if (wornHeld && !(lengthHeld && !(left in locks) && !(right in locks))) {
        const pool = (byKey.get(left)?.slots ?? [])
            .filter((slot) => !leftValues.has(slot.value));
        if (pool.length)
            fields[left] = pick(pool)?.value ?? fields[left];
        return;
    }
    const pool = (byKey.get(right)?.slots ?? [])
        .filter((slot) => !rightValues.has(slot.value));
    fields[right] = (pool.length && pick(pool)?.value) || '';
}
const LENGTH_COLUMN = 'hair_length' as CardAxisKey;
const LENGTH_TABLES: [
    keyof CastingRules,
    CardAxisKey
][] = [
    ['worn_allowed_by_length', 'hair_worn' as CardAxisKey],
    ['texture_allowed_by_length', 'hair_texture' as CardAxisKey],
];
function withoutNever(tally: AxisTally, banned: string[] | undefined): AxisTally {
    if (!banned?.length)
        return tally;
    const drop = new Set(banned);
    const slots = tally.slots.filter((slot) => !drop.has(slot.value));
    const groups = tally.groups
        ? tally.groups.map((group) => ({ ...group, slots: group.slots.filter((slot) => !drop.has(slot.value)) }))
            .filter((group) => group.slots.length)
        : null;
    const ranked = [...slots].sort((a, b) => b.count - a.count);
    return { ...tally, slots, groups, top: ranked[0]?.count ? ranked[0] : null };
}
function settleCasting(fields: Partial<Record<CardAxisKey, string>>, byKey: Map<CardAxisKey, AxisTally>, locks: Locks, keep: CardAxisKey[], pick: (slots: Slot[]) => Slot | null, casting: CastingRules | undefined): void {
    if (!casting)
        return;
    for (const [table, key] of LENGTH_TABLES) {
        const rules = casting[table] as Record<string, string[]> | undefined;
        const length = fields[LENGTH_COLUMN] ?? '';
        const value = fields[key] ?? '';
        const allowed = rules?.[length];
        if (!rules || !allowed || !value || allowed.includes(value))
            continue;
        const rank = (column: CardAxisKey) => (column in locks ? 2 : keep.includes(column) ? 1 : 0);
        const lengthRank = rank(LENGTH_COLUMN);
        const valueRank = rank(key);
        if (lengthRank === 2 && valueRank === 2)
            continue;
        if (valueRank <= lengthRank) {
            const pool = (byKey.get(key)?.slots ?? []).filter((slot) => allowed.includes(slot.value));
            fields[key] = (pool.length && pick(pool)?.value) || '';
            continue;
        }
        const lengths = (byKey.get(LENGTH_COLUMN)?.slots ?? []).filter((slot) => {
            const holds = rules[slot.value];
            return !holds || holds.includes(value);
        });
        if (lengths.length)
            fields[LENGTH_COLUMN] = pick(lengths)?.value ?? length;
    }
}
export function withPills(draft: Draft, on: string[], pills: AccentPill[], axes: Axis[], casting?: CastingRules): Draft {
    const chosen = pills.filter((pill) => on.includes(pill.key));
    if (!chosen.length)
        return draft;
    const config = draft.authoring;
    const fields = { ...draft.fields };
    const sentences: string[] = [];
    for (const pill of chosen) {
        if (pill.axis && pill.options?.length) {
            const allowed = pill.axis === config.compatibility.right_axis
                ? casting?.worn_allowed_by_length?.[fields[config.compatibility.left_axis] ?? '']
                : undefined;
            const option = pill.options.find((o) => !allowed || allowed.includes(o));
            if (option) {
                fields[pill.axis] = option;
                continue;
            }
        }
        sentences.push(pill.text);
    }
    const brief = composeBrief(draft.kind, fields, axes, draft.swaps, config, !!casting?.brief_facts_only);
    return { ...draft, fields, brief: [brief, ...sentences].filter(Boolean).join(' ') };
}
export function withPillText(brief: string, on: string[], pills: AccentPill[]): string {
    const sentences = pills.filter((pill) => on.includes(pill.key)).map((pill) => pill.text);
    const typed = brief.trim();
    if (!typed || !sentences.length)
        return brief;
    return [/[.!?…]$/.test(typed) ? typed : `${typed}.`, ...sentences].join(' ');
}
export function customBrief(text: string, config?: RosterAuthoring, casting?: CastingRules): string {
    const typed = text.trim();
    if (!typed)
        return '';
    if (!casting?.custom_closer || casting?.brief_facts_only)
        return typed;
    const closer = config?.closer?.trim();
    if (!closer)
        return typed;
    return `${typed}${/[.!?\u2026]$/.test(typed) ? '' : '.'} ${closer}`;
}
export function buildDraft(kind: DraftKind, stats: RosterStats, axes: Axis[], taken: Set<string>, locks: Locks = {}, offered: Offered = [], config?: RosterAuthoring, casting?: CastingRules, seed?: string): Draft {
    if (!config)
        throw new Error('Package roster authoring is unavailable');
    rand = seed ? seededRandom(seed) : unseeded;
    try {
        return draftWith(kind, stats, axes, taken, locks, offered, config, casting);
    }
    finally {
        rand = unseeded;
    }
}
function draftWith(kind: DraftKind, stats: RosterStats, axes: Axis[], taken: Set<string>, locks: Locks, offered: Offered, config: RosterAuthoring, casting: CastingRules | undefined): Draft {
    const rawByKey = new Map(stats.axes.map((tally) => [tally.key, tally]));
    const byKey = new Map(stats.axes.map((tally) => [tally.key, withoutNever(tally, casting?.never_deal?.[tally.key])]));
    const look = byKey.get(config.group_axis);
    const held = kind === 'unique' ? pickGroup(look ?? ({} as AxisTally), 'room')
        : kind === 'opposite' ? pickGroup(look ?? ({} as AxisTally), 'cold')
            : null;
    const swappable = axes
        .map((axis) => axis.key)
        .filter((key) => !config.pinned.includes(key) && !(key in locks)
        && (byKey.get(key)?.slots.length ?? 0) > 1);
    const end: 'room' | 'cold' = kind === 'opposite' ? 'cold' : 'room';
    const explore = (tally: AxisTally, key: CardAxisKey): Slot[] => {
        const family = key === config.group_axis && held
            ? held
            : tally.groups?.length ? pickGroup(tally, end) : null;
        return fresh(family?.slots.length ? family.slots : tally.slots, key, offered);
    };
    const hairKeys = new Set<CardAxisKey>([...config.hair_order, config.hair_worn_axis]);
    const pickSwaps = (): CardAxisKey[] => {
        if (kind !== 'similar' || !swappable.length)
            return [];
        const shown = swappable.filter(key => !config.headline_omit.includes(key));
        const hair = shown.filter(key => hairKeys.has(key));
        const other = shown.filter(key => !hairKeys.has(key));
        const firstHair = hair.length ? sample(hair) : null;
        const rest = hair.filter((key) => key !== firstHair);
        const secondHair = rest.length ? sample(rest) : null;
        const picked = [other.length ? sample(other) : null, firstHair, secondHair]
            .filter((key): key is CardAxisKey => key !== null);
        return picked.length ? picked : [sample(swappable)];
    };
    const roll = (): {
        fields: Partial<Record<CardAxisKey, string>>;
        swaps: CardAxisKey[];
    } => {
        const swaps = pickSwaps();
        const fields: Partial<Record<CardAxisKey, string>> = {};
        for (const axis of axes) {
            const tally = byKey.get(axis.key);
            if (!tally)
                continue;
            const lock = locks[axis.key];
            if (lock !== undefined) {
                const pool = allowed(rawByKey.get(axis.key) ?? tally, lock);
                if (!pool.length) {
                    fields[axis.key] = '';
                    continue;
                }
                const ranked = [...pool].sort((a, b) => b.count - a.count);
                const open = fresh(pool, axis.key, offered);
                fields[axis.key] = kind === 'similar'
                    ? ranked[0]!.value
                    : (kind === 'unique' ? thin(open) : coldest(open))?.value ?? ranked[0]!.value;
                continue;
            }
            if (config.pinned.includes(axis.key)) {
                fields[axis.key] = houseValue(tally);
                continue;
            }
            if (kind === 'similar') {
                const house = houseValue(tally);
                if (swaps.includes(axis.key)) {
                    const away = explore(tally, axis.key).filter(slot => slot.value !== house);
                    const pool = away.length ? away : tally.slots.filter(slot => slot.value !== house);
                    fields[axis.key] = thin(pool)?.value ?? house;
                }
                else {
                    fields[axis.key] = house;
                }
                continue;
            }
            const pool = explore(tally, axis.key);
            const chosen = kind === 'unique' ? thin(pool) : coldest(pool);
            fields[axis.key] = chosen?.value ?? houseValue(tally);
        }
        const lead = fields[config.lead_axis], second = fields[config.secondary_axis];
        if (lead && second && lead.toLowerCase() === second.toLowerCase()
            && !(config.secondary_axis in locks)) {
            const tally = byKey.get(config.secondary_axis);
            const others = (tally?.slots ?? []).filter(slot => slot.value.toLowerCase() !== lead.toLowerCase());
            fields[config.secondary_axis] = kind === 'similar' && !swaps.includes(config.secondary_axis)
                ? '' : (kind === 'opposite' ? coldest(others) : thin(others))?.value ?? '';
        }
        const pick: (slots: Slot[]) => Slot | null = kind === 'similar'
            ? (slots) => [...slots].sort((a, b) => b.count - a.count)[0] ?? null
            : kind === 'unique' ? thin : coldest;
        for (let pass = 0; pass < 3; pass++) {
            const before = JSON.stringify(fields);
            settleCompatibility(fields, byKey, locks, swaps, pick, config);
            settleCasting(fields, byKey, locks, swaps, pick, casting);
            if (JSON.stringify(fields) === before)
                break;
        }
        return { fields, swaps };
    };
    let attempt = roll();
    let novel = false;
    for (let i = 0; i < 24; i++) {
        const key = axes.map((axis) => attempt.fields[axis.key] ?? '').join('\u0001');
        if (!taken.has(key)) {
            novel = true;
            break;
        }
        attempt = roll();
    }
    const changed = kind === 'similar' ? attempt.swaps : axes
        .map((axis) => axis.key)
        .filter((key) => {
        const value = attempt.fields[key] ?? '';
        const slot = rawByKey.get(key)?.slots.find((s) => s.value === value);
        return !!value && !config.pinned.includes(key) && (slot?.count ?? 0) <= 1;
    });
    return {
        kind,
        locks,
        fields: attempt.fields,
        changed,
        authoring: config,
        brief: composeBrief(kind, attempt.fields, axes, attempt.swaps, config, !!casting?.brief_facts_only),
        swapped: attempt.swaps[0] ?? null,
        swaps: attempt.swaps,
        heldGroup: kind === 'unique' ? held?.label ?? null : null,
        novel,
    };
}
export type VariationKind = 'lead' | 'hair' | 'face' | 'accessories';
export const VARIATION_KINDS: VariationKind[] = ['lead', 'hair', 'face', 'accessories'];
export function variationAxes(config: RosterAuthoring, which: VariationKind): CardAxisKey[] {
    return which === 'lead' ? [config.lead_axis, config.secondary_axis]
        : which === 'hair' ? [...config.hair_order, config.hair_worn_axis] : [];
}
export function redraft(draft: Draft, fields: Partial<Record<CardAxisKey, string>>, axes: Axis[], casting: CastingRules | undefined): Draft {
    return { ...draft, fields,
        brief: composeBrief(draft.kind, fields, axes, draft.swaps, draft.authoring, !!casting?.brief_facts_only) };
}
export function variationDraft(card: Card, cards: Card[], axes: Axis[], config: RosterAuthoring, casting: CastingRules | undefined, which: VariationKind): Draft {
    const vary = new Set<CardAxisKey>(variationAxes(config, which));
    const locks: Locks = {};
    for (const axis of axes) {
        if (vary.has(axis.key))
            continue;
        const own = String(card[axis.key] ?? '');
        locks[axis.key] = own || UNSET;
    }
    const stats = rosterStats(cards, axes);
    const taken = new Set(cards.map((c) => signature(c, axes)));
    const shown = axes.map((a) => a.key).filter((k) => vary.has(k) && !config.headline_omit.includes(k));
    let draft = buildDraft('unique', stats, axes, taken, locks, [], config, casting);
    if (!vary.size) {
        const own: Partial<Record<CardAxisKey, string>> = {};
        for (const axis of axes)
            if (card[axis.key])
                own[axis.key] = String(card[axis.key]);
        return redraft(draft, own, axes, casting);
    }
    for (let i = 0; i < 6 && shown.every((k) => (draft.fields[k] ?? '') === String(card[k] ?? '')); i++) {
        draft = buildDraft('unique', stats, axes, taken, locks, [], config, casting);
    }
    return draft;
}
