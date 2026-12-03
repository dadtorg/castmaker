import { api } from './api';

const BASE = '/api/studio/ops/data';

export interface DataReport {
    database: {
        path: string; bytes: number; wal_bytes: number; shm_bytes: number;
        schema_version: number; tables: { table: string; rows: number }[];
    };
    frames: { rows: number; present: number; missing_on_this_machine: number; bytes: number };
    prune: PrunePlan;
    shrink?: ShrinkPlan;
}

export interface PrunePlan {
    keep_days: number;
    orphan_removable: number;
    orphan_bytes: number;
    orphan_starred_kept: number;
    categories: { id: string; label: string; count: number; detail: string }[];
    never_removed: string;
}

export interface ShrinkPlan {
    rows: number;
    bytes: number;
    tables: { table: string; rows: number; bytes: number }[];
    versions_stored: number;
}

export interface PruneResult {
    removed_rows?: number;
    removed_files?: number;
    bytes_freed?: number;
    removed?: number;
    refused: string;
}

export interface ShrinkResult {
    compacted: number;
    kept_full: number;
    ms: number;
    compact: CompactResult | null;
    compact_refused: string;
    after: ShrinkPlan;
}

export interface CompactResult {
    bytes_before: number;
    bytes_after: number;
    bytes_freed: number;
    ms: number;
}

export interface HealthReport {
    ok: boolean;
    integrity: string[];
    broken_links: { table: string; rowid: number; parent: string }[];
    free_bytes: number;
    wal_bytes: number;
    frames_missing: number;
    files_without_row: number;
    files_without_row_bytes: number;
    ms: number;
}

export type PurgeScope = 'bin' | 'card' | 'before' | 'rerolls' | 'pack';

export interface PurgeChoice {
    category: string;
    scope: PurgeScope;
    before?: string;
    cardId?: string;
    withCards?: boolean;
    includeStarred?: boolean;
}

export interface PurgePlan {
    scope: PurgeScope;
    category: string;
    before: string | null;
    counts: { scenes: number; cards: number; outfits: number; images: number; frames: number };
    frame_bytes: number;
    starred: { frames: number; scenes: number };
    held: { kind: string; id: string; name: string; why: string; sets: number[]; more: number }[];
    shared_sets: { id: string; set_no: number | null; title: string }[];
    busy: number;
    blocked: { code: string; n?: number; sets?: number[] }[];
    empty: boolean;
    covers_pack: boolean;
    token: string;
}

export interface PurgeResult extends PurgePlan {
    removed: PurgePlan['counts'];
    jobs_archived: number;
    files_removed: number;
    bytes_freed: number;
    file_errors: number;
    ms: number;
}

export interface PurgeCard {
    id: string;
    name: string;
    archived: number;
    created_at: string;
    scenes: number;
    outfits: number;
}

export interface PerfReport {
    db: {
        since: number | null;
        statements: number;
        p50_ms: number;
        p95_ms: number;
        slow: number;
        slow_ms: number;
        shapes: { sql: string; calls: number; p50_ms: number; p95_ms: number; max_ms: number; total_ms: number; errors: number }[];
        origins: { origin: string; calls: number; total_ms: number; p95_ms: number; max_ms: number }[];
    };
    steps: {
        hours: number;
        category: string;
        steps: {
            kind: string; lane: string; jobs: number; done: number; failed: number; open: number;
            wait_p50_ms: number; run_p50_ms: number; run_p95_ms: number; run_max_ms: number;
        }[];
    };
    writer: {
        hours: number;
        calls: number;
        writers: {
            provider: string; model: string; calls: number; failed: number; p50_ms: number; p95_ms: number;
            max_ms: number; prompt_tokens_avg: number; completion_tokens_avg: number; cached_share: number;
        }[];
    };
}

function purgeQuery(choice: PurgeChoice): string {
    const query: Record<string, string> = { category: choice.category, scope: choice.scope };
    if (choice.before && (choice.scope === 'bin' || choice.scope === 'before'))
        query.before = choice.before;
    if (choice.scope === 'card' && choice.cardId)
        query.card_id = choice.cardId;
    if (choice.scope === 'before' && choice.withCards)
        query.with_cards = 'true';
    if (choice.includeStarred)
        query.include_starred = 'true';
    return new URLSearchParams(query).toString();
}

export function fetchDataReport(): Promise<DataReport> {
    return api.get<DataReport>(`${BASE}/report`);
}

export function fetchPurgePlan(choice: PurgeChoice): Promise<PurgePlan> {
    return api.get<PurgePlan>(`${BASE}/purge/plan?${purgeQuery(choice)}`);
}

export function runPurge(choice: PurgeChoice, token: string): Promise<PurgeResult> {
    return api.post<PurgeResult>(`${BASE}/purge`, {
        category: choice.category,
        scope: choice.scope,
        token,
        card_id: choice.scope === 'card' && choice.cardId ? choice.cardId : null,
        before: choice.before && (choice.scope === 'bin' || choice.scope === 'before') ? choice.before : null,
        with_cards: choice.scope === 'before' && !!choice.withCards,
        include_starred: !!choice.includeStarred,
    });
}

export function fetchPurgeCards(category: string): Promise<{ cards: PurgeCard[] }> {
    return api.get<{ cards: PurgeCard[] }>(`${BASE}/purge/cards?${new URLSearchParams({ category }).toString()}`);
}

export function pruneOrphans(confirmCount: number, deleteFiles: boolean): Promise<PruneResult> {
    return api.post<PruneResult>(`${BASE}/prune`,
        { category: 'orphan_renders', confirm_count: confirmCount, delete_files: deleteFiles });
}

export function pruneJobs(confirmCount: number, keepDays: number): Promise<PruneResult> {
    return api.post<PruneResult>(`${BASE}/prune`,
        { category: 'jobs', confirm_count: confirmCount, keep_days: keepDays });
}

export function shrinkProvenance(): Promise<ShrinkResult> {
    return api.post<ShrinkResult>(`${BASE}/shrink`);
}

export function compactCatalog(): Promise<CompactResult> {
    return api.post<CompactResult>(`${BASE}/compact`);
}

export function fetchHealth(): Promise<HealthReport> {
    return api.get<HealthReport>(`${BASE}/health`);
}

export function fetchPerf(hours: number, category: string): Promise<PerfReport> {
    return api.get<PerfReport>(`${BASE}/perf?${new URLSearchParams({ hours: String(hours), category }).toString()}`);
}
