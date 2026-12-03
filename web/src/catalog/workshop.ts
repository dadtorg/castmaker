import { api } from './api';
import { t } from './i18n';
export type LoraLine = [
    string,
    number
];
export interface Change {
    steps?: number;
    cfg?: number;
    sampler?: string;
    scheduler?: string;
    model?: string;
    loras?: {
        remove?: string[];
        set?: LoraLine[];
    };
}
export interface Stack {
    recipe_id: string;
    base_recipe_id: string;
    steps: number;
    cfg: number;
    sampler: string;
    scheduler: string;
    engine: string;
    model: string;
    loras: LoraLine[];
}
export interface Timing {
    render_seconds?: number;
    execute_seconds?: number;
    cost?: number;
    gpu?: string;
}
export interface GridRow {
    image_id: string;
    position: number;
    label?: string;
    render_id: string | null;
    file_path: string | null;
    width: number | null;
    height: number | null;
    frozen: boolean;
    current: boolean;
    timing?: Timing;
    stack: Stack | null;
    row_kind?: 'prompt';
    typed?: string;
    repair_notes?: string[];
}
export interface MintedRecipe {
    id: string;
    genre: string;
    label: string;
    base_recipe_id: string;
    change: Change;
    archived: boolean;
    created_at: string;
}
export interface Column {
    key: string;
    label: string;
    change: Change;
    recipe_id: string;
    minted_id?: string;
    minted?: MintedRecipe | null;
}
export interface Cell {
    image_id: string;
    column_key: string;
    starred: boolean;
    discarded: boolean;
    state: 'site' | 'empty' | 'queued' | 'running' | 'done' | 'error';
    obsolete?: boolean;
    rendered_change?: Change | null;
    file_path: string | null;
    width: number | null;
    height: number | null;
    error: string | null;
    timing?: Timing;
}
export type GridKind = 'set' | 'card' | 'outfit' | 'prompt';
export interface Grid {
    id: string;
    genre: string;
    kind: GridKind;
    scene_id: string | null;
    title: string;
    set_title: string;
    set_no: number | null;
    rows: GridRow[];
    removed_rows: GridRow[];
    columns: Column[];
    base: Stack | null;
    next_key: string;
    cells: Cell[];
}
export interface FileRow {
    file: string;
    hidden: boolean;
}
export interface Files {
    reported: boolean;
    reported_at: string;
    sources: string[];
    pod: string;
    loras: FileRow[];
    models: FileRow[];
    samplers: string[];
    schedulers: string[];
}
export interface GridSummary {
    id: string;
    kind: GridKind;
    title: string;
    set_title: string;
    set_no: number | null;
    updated_at: string;
    rows: number;
    columns: number;
    counts: {
        done: number;
        queued: number;
        running: number;
        error: number;
        starred: number;
    };
    cover: string | null;
}
export interface SetOption {
    id: string;
    title: string;
    set_no: number | null;
    shots: number;
    strip: {
        file_path: string;
        width: number | null;
        height: number | null;
    }[];
}
export interface Subject {
    id: string;
    name: string;
    card_id: string;
    card_name: string;
    file_path: string;
    width: number | null;
    height: number | null;
}
export interface OfficialRecipe {
    id: string;
    label: string;
    minted: boolean;
    stack: Stack;
}
export interface RememberedColumn {
    id: string;
    label: string;
    change: Change;
    base_recipe_id: string;
}
export interface Refusal {
    image_id: string;
    column_key: string | null;
    reason: string;
}
export interface RenderOutcome {
    queued: number;
    refused: Refusal[];
    grid: Grid;
}
export interface CellRef {
    grid: Grid;
    row: GridRow;
    column: Column | null;
    key: string;
}
export const SITE = 'site';
export const MATRIX_MAX = 12;
export const shortName = (file: string) => (file.split('/').pop() ?? file).replace(/\.(safetensors|gguf|ckpt|pth?|bin)$/i, '');
export function applyChange(base: Stack, change: Change): Stack {
    const removed = new Set(change.loras?.remove ?? []);
    const wanted = new Map(change.loras?.set ?? []);
    const loras: LoraLine[] = [];
    const seen = new Set<string>();
    for (const [name, weight] of base.loras) {
        if (removed.has(name))
            continue;
        loras.push([name, wanted.get(name) ?? weight]);
        seen.add(name);
    }
    for (const [name, weight] of change.loras?.set ?? [])
        if (!seen.has(name))
            loras.push([name, weight]);
    return {
        ...base,
        steps: change.steps ?? base.steps,
        cfg: change.cfg ?? base.cfg,
        sampler: change.sampler ?? base.sampler,
        scheduler: change.scheduler ?? base.scheduler,
        model: change.model ?? base.model,
        loras,
    };
}
export function changeOf(base: Stack, edited: Stack): Change {
    const before = new Map(base.loras);
    const after = new Map(edited.loras);
    const remove = base.loras.map(([n]) => n).filter((n) => !after.has(n));
    const set = edited.loras.filter(([n, w]) => !before.has(n) || before.get(n) !== w);
    const out: Change = {};
    if (edited.steps !== base.steps)
        out.steps = edited.steps;
    if (edited.cfg !== base.cfg)
        out.cfg = edited.cfg;
    if (edited.sampler && edited.sampler !== base.sampler)
        out.sampler = edited.sampler;
    if (edited.scheduler && edited.scheduler !== base.scheduler)
        out.scheduler = edited.scheduler;
    if (edited.model && edited.model !== base.model)
        out.model = edited.model;
    if (remove.length || set.length) {
        out.loras = {};
        if (remove.length)
            out.loras.remove = remove;
        if (set.length)
            out.loras.set = set;
    }
    return out;
}
export function changeSummary(base: Stack | null, change: Change): string[] {
    const parts: string[] = [];
    const before = new Map(base?.loras ?? []);
    for (const [name, weight] of change.loras?.set ?? []) {
        parts.push(!base
            ? t('workshop.sum_set', { name: shortName(name), weight: String(weight) })
            : before.has(name)
                ? t('workshop.sum_weight', { name: shortName(name), weight: String(weight) })
                : t('workshop.sum_added', { name: shortName(name), weight: String(weight) }));
    }
    for (const name of change.loras?.remove ?? [])
        parts.push(t('workshop.sum_removed', { name: shortName(name) }));
    if (change.steps != null)
        parts.push(t('workshop.sum_steps', { n: String(change.steps) }));
    if (change.cfg != null)
        parts.push(t('workshop.sum_cfg', { n: String(change.cfg) }));
    if (change.sampler)
        parts.push(t('workshop.sum_sampler', { name: change.sampler }));
    if (change.scheduler)
        parts.push(t('workshop.sum_scheduler', { name: change.scheduler }));
    if (change.model)
        parts.push(t('workshop.sum_model', { name: shortName(change.model) }));
    return parts;
}
export const isEmpty = (change: Change) => Object.keys(change).length === 0;
export type MatrixSetting = {
    kind: 'lora';
    file: string;
} | {
    kind: 'steps' | 'cfg' | 'sampler';
};
export const settingId = (m: MatrixSetting) => (m.kind === 'lora' ? `lora:${m.file}` : m.kind);
export const settingName = (m: MatrixSetting) => m.kind === 'lora' ? shortName(m.file) : m.kind === 'cfg' ? 'CFG' : m.kind;
export const settingDefault = (m: MatrixSetting, stack: Stack) => m.kind === 'lora' ? '0, 0.4, 0.7, 1' : m.kind === 'steps' ? '8, 12, 16'
    : m.kind === 'cfg' ? '1, 1.5, 2' : stack.sampler;
export function withSetting(stack: Stack, m: MatrixSetting, value: number | string): Stack {
    if (m.kind !== 'lora') {
        if (m.kind === 'steps')
            return { ...stack, steps: Number(value) };
        if (m.kind === 'cfg')
            return { ...stack, cfg: Number(value) };
        return { ...stack, sampler: String(value) };
    }
    const rest = stack.loras.filter(([n]) => n !== m.file);
    return { ...stack, loras: Number(value) === 0 ? rest : [...rest, [m.file, Number(value)]] };
}
export function parseValues(m: MatrixSetting, text: string): (number | string)[] | null {
    const parts = text.split(',').map((v) => v.trim()).filter(Boolean);
    if (m.kind === 'sampler')
        return parts.length ? [...new Set(parts)] : null;
    const numbers = parts.map(Number);
    if (numbers.some((n) => !Number.isFinite(n) || n < 0))
        return null;
    if (m.kind === 'steps' && numbers.some((n) => !Number.isInteger(n) || n < 1))
        return null;
    return [...new Set(numbers)];
}
export interface MatrixAxis {
    name: string;
    values: (number | string)[];
}
export interface Matrix {
    x: MatrixAxis;
    y: MatrixAxis;
    at: (Column | null)[][];
}
export function matrixOf(grid: Grid): Matrix | null {
    const base = grid.base;
    if (!base || grid.rows.length !== 1 || grid.columns.length < 2)
        return null;
    const stacks = grid.columns.map((c) => applyChange(base, c.change));
    const names = [...new Set(stacks.flatMap((st) => st.loras.map(([n]) => n)))];
    const dims: [
        string,
        (st: Stack) => number | string
    ][] = [
        ...names.map((n): [
            string,
            (st: Stack) => number
        ] => [shortName(n), (st) => st.loras.find(([m]) => m === n)?.[1] ?? 0]),
        ['steps', (st) => st.steps], ['CFG', (st) => st.cfg], ['sampler', (st) => st.sampler],
        ['scheduler', (st) => st.scheduler], ['model', (st) => shortName(st.model)],
    ];
    const order = (a: number | string, b: number | string) => typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b));
    const varying = dims
        .map(([name, of]) => ({ name, of, values: [...new Set(stacks.map(of))].sort(order) }))
        .filter((d) => d.values.length > 1);
    const [first, second] = varying;
    if (varying.length !== 2 || !first || !second)
        return null;
    const [x, y] = first.values.length >= second.values.length ? [first, second] : [second, first];
    const at: (Column | null)[][] = y.values.map(() => x.values.map(() => null));
    for (const [i, column] of grid.columns.entries()) {
        const stack = stacks[i];
        const line = stack ? at[y.values.indexOf(y.of(stack))] : undefined;
        const xi = stack ? x.values.indexOf(x.of(stack)) : -1;
        if (!line || xi < 0 || line[xi])
            return null;
        line[xi] = column;
    }
    return { x: { name: x.name, values: x.values }, y: { name: y.name, values: y.values }, at };
}
export function columnStats(grid: Grid, key: string): {
    seconds: number | null;
    cost: number | null;
    wall: boolean;
} {
    const timings = key === SITE
        ? grid.rows.map((r) => r.timing ?? {})
        : grid.cells.filter((c) => c.column_key === key && c.state === 'done').map((c) => c.timing ?? {});
    const gpu = timings.map((x) => x.render_seconds).filter((x): x is number => typeof x === 'number');
    const wall = timings.map((x) => x.execute_seconds).filter((x): x is number => typeof x === 'number');
    const costs = timings.map((x) => x.cost).filter((x): x is number => typeof x === 'number');
    const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
    return gpu.length
        ? { seconds: mean(gpu), cost: mean(costs), wall: false }
        : { seconds: mean(wall), cost: null, wall: wall.length > 0 };
}
export function timeLine(timing: Timing | undefined): string {
    if (!timing)
        return '';
    const parts: string[] = [];
    if (timing.render_seconds != null) {
        parts.push(timing.gpu
            ? t('workshop.time_gpu', { seconds: timing.render_seconds.toFixed(1), gpu: timing.gpu.replace(/^NVIDIA (GeForce )?/, '') })
            : t('workshop.time_plain', { seconds: timing.render_seconds.toFixed(1) }));
    }
    else if (timing.execute_seconds != null) {
        parts.push(t('workshop.time_wall', { seconds: timing.execute_seconds.toFixed(1) }));
    }
    if (timing.cost != null)
        parts.push(t('workshop.cost', { cost: timing.cost.toFixed(4) }));
    return parts.join(' · ');
}
const query = (params: Record<string, string>) => new URLSearchParams(params).toString();
export const workshopApi = {
    grids: (genre: string) => api.get<{
        grids: GridSummary[];
    }>(`/api/workshop/grids?${query({ genre })}`),
    recipes: (genre: string) => api.get<{
        recipes: MintedRecipe[];
    }>(`/api/workshop/recipes?${query({ genre })}`),
    archiveRecipe: (id: string) => api.post<MintedRecipe>(`/api/workshop/recipes/${encodeURIComponent(id)}/archive`),
    archiveGrid: (id: string) => api.post<{
        archived: boolean;
    }>(`/api/workshop/grids/${encodeURIComponent(id)}/archive`),
    sets: (genre: string, q: string) => api.get<{
        sets: SetOption[];
    }>(`/api/workshop/sets?${query({ genre, q })}`),
    createGrid: (genre: string, sceneId: string, title?: string) => api.post<Grid>('/api/workshop/grids', { genre, scene_id: sceneId, ...(title ? { title } : {}) }),
    createSubjectGrid: (genre: string, kind: GridKind, rowIds: string[], title: string) => api.post<Grid>('/api/workshop/grids', { genre, kind, row_ids: rowIds, title }),
    createPromptGrid: (genre: string, prompts: string, title?: string) => api.post<Grid & {
        refused?: Refusal[];
    }>('/api/workshop/grids', { genre, kind: 'prompt', prompts, ...(title ? { title } : {}) }),
    addPrompts: (gridId: string, prompts: string) => api.post<Grid & {
        refused?: Refusal[];
    }>(`/api/workshop/grids/${encodeURIComponent(gridId)}/prompts`, { prompts }),
    official: (genre: string) => api.get<{
        recipes: OfficialRecipe[];
    }>(`/api/workshop/official?${query({ genre })}`),
    subjects: (genre: string, kind: GridKind) => api.get<{
        subjects: Subject[];
    }>(`/api/workshop/subjects?${query({ genre, kind })}`),
    history: (genre: string, q: string) => api.get<{
        history: RememberedColumn[];
    }>(`/api/workshop/history?${query({ genre, q })}`),
    forgetHistory: (id: string) => api.del<{
        forgotten: boolean;
    }>(`/api/workshop/history/${encodeURIComponent(id)}`),
    grid: (id: string) => api.get<Grid>(`/api/workshop/grids/${encodeURIComponent(id)}`),
    patchGrid: (id: string, body: Record<string, unknown>) => api.patch<Grid>(`/api/workshop/grids/${encodeURIComponent(id)}`, body),
    render: (id: string, body?: Record<string, never>) => api.post<RenderOutcome>(`/api/workshop/grids/${encodeURIComponent(id)}/render`, body),
    mark: (gridId: string, body: {
        image_id: string;
        column_key: string;
        starred?: boolean;
        discarded?: boolean;
    }) => api.put<Cell>(`/api/workshop/grids/${encodeURIComponent(gridId)}/cells`, body),
    mint: (gridId: string, columnKey: string, label: string) => api.post<{
        recipe: MintedRecipe;
        grid: Grid;
    }>(`/api/workshop/grids/${encodeURIComponent(gridId)}/columns/${encodeURIComponent(columnKey)}/mint`, { label }),
    files: (genre: string) => api.get<Files>(`/api/workshop/files?${query({ genre })}`),
    hideFiles: (genre: string, files: string[], hidden: boolean) => api.put<Files>('/api/workshop/files/hidden', { genre, files, hidden }),
};
