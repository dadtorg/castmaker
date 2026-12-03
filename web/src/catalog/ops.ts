import { api } from './api';

export interface JobLaneCounts {
    [lane: string]: { [state: string]: number };
}

export interface RenderingStatus {
    reachable: boolean;
    message: string;
    gpu: { name: string | null; vram_total_bytes: number | null; vram_free_bytes: number | null } | null;
    queue: { running: number; pending: number } | null;
    jobs: JobLaneCounts;
    capabilities: { clear_finished: boolean };
}

export interface RecipeCheck {
    ready: boolean;
    problems: string[];
}

export function fetchRenderingStatus(): Promise<RenderingStatus> {
    return api.get<RenderingStatus>('/api/studio/ops/rendering/status');
}

export function checkRecipes(): Promise<RecipeCheck> {
    return api.post<RecipeCheck>('/api/studio/ops/rendering/check-recipes');
}


export interface PodStatus {
    asked?: boolean;
    pod_id?: string;
    status?: string;
    gpu?: string;
    hourly?: number;
    anomaly?: string;
    stopping?: boolean;
    released?: boolean;
    released_said?: string;
    keep_alive?: boolean;
    idle_release_at?: number | null;
    deadline_at?: number | null;
    volume?: { id?: string; size_gb?: number | null; data_center?: string; monthly_usd?: number | null } | null;
    foreign?: { id?: string; name?: string; hourly?: number | null }[];
    [key: string]: unknown;
}

                                                                        
                                                                                
                                                                            
                                                                                
async function setupFetch<T>(path: string, method: 'GET' | 'POST', body?: unknown): Promise<T> {
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), 10_000);
    try {
        const response = await fetch(path, {
            method, credentials: 'same-origin', redirect: 'error', signal: controller.signal,
            ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
        });
        if (!response.ok) throw new Error('The managed renderer status is unavailable.');
        return await response.json() as T;
    } finally {
        clearTimeout(deadline);
    }
}

export function fetchPodStatus(): Promise<PodStatus> {
    return setupFetch<PodStatus>('/api/setup/pod', 'GET');
}

export interface StopOutcome {
    said?: string;
    stopping?: boolean;
    [key: string]: unknown;
}

export function stopPod(): Promise<StopOutcome> {
    return setupFetch<StopOutcome>('/api/setup/pod/stop', 'POST', { confirm: 'stop_pod' });
}

export interface StalePlatesPlan {
    law: string;
    total: number;
    genres: { category: string; rewritable: number; cards: number; outfits: number; with_renders: number; held: number }[];
}

export function fetchStalePlates(): Promise<StalePlatesPlan> {
    return api.get<StalePlatesPlan>('/api/studio/ops/data/stale-plates');
}

export interface RewriteResult { queued: number; skipped_busy: number; refused: string }

export function rewriteStalePlates(category: string, confirmCount: number, andRender: boolean): Promise<RewriteResult> {
    return api.post<RewriteResult>('/api/studio/ops/data/stale-plates/rewrite',
        { category, confirm_count: confirmCount, and_render: andRender });
}

export interface BackupManifest {
    name: string;
    created_at: string;
    db_sha256: string;
    db_bytes: number;
    tables: { [table: string]: number };
    render_files: number;
    render_bytes: number;
}

export function listBackups(): Promise<{ backups: BackupManifest[] }> {
    return api.get<{ backups: BackupManifest[] }>('/api/studio/ops/data/backup');
}

export function makeBackup(): Promise<BackupManifest> {
    return api.post<BackupManifest>('/api/studio/ops/data/backup');
}

export function verifyBackup(name: string): Promise<{ ok: boolean; reason: string }> {
    return api.post<{ ok: boolean; reason: string }>(`/api/studio/ops/data/backup/${encodeURIComponent(name)}/verify`);
}

export interface RestoreOutcome {
    ok: boolean;
    refused: string;
    rolled_back: boolean;
    pre_restore_backup?: string;
    verify?: { ok: boolean; reason: string };
    rollback_verify?: { ok: boolean; reason: string };
}

export function restoreBackup(name: string, confirmName: string): Promise<RestoreOutcome> {
    return api.post<RestoreOutcome>('/api/studio/ops/data/backup/restore', { name, confirm_name: confirmName });
}

export interface PerformanceReport {
    events: number;
    since: number | null;
    routes: { source: string; route: string; calls: number; p50_ms: number; p95_ms: number; max_ms: number; total_ms: number; errors: number }[];
    slow: { source: string; route: string; method: string; status: number; ms: number; at: number }[];
    errors: { source: string; route: string; method: string; status: number; ms: number; at: number }[];
    bursts: { source: string; route: string; peak: number; window_s: number; at: number }[];
    loop_lag: { samples: number; p95_ms: number; max_ms: number };
    thresholds: { slow_ms: number; burst: [number, number] };
}

export function fetchPerformanceReport(): Promise<PerformanceReport> {
    return api.get<PerformanceReport>('/api/studio/ops/telemetry/report');
}

export function resetPerformanceReport(): Promise<{ ok: boolean }> {
    return api.post<{ ok: boolean }>('/api/studio/ops/telemetry/reset');
}
