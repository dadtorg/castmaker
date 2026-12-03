import * as telemetry from './telemetry';
export class ApiError extends Error {
    code: string;
    status: number;
    detail: any;
    retryAfter: number | null;
    constructor(status: number, code: string, message: string, detail: any, retryAfter: number | null = null) {
        super(message);
        this.status = status;
        this.code = code;
        this.detail = detail;
        this.retryAfter = retryAfter;
    }
}
export function catalogPath(path: string): string {
    if (!path.startsWith('/api/') || /[\\#\u0000-\u001f]/.test(path))
        throw new Error('Studio requests must use a local API path.');
    const pathname = path.split('?')[0] ?? '';
    for (const segment of pathname.split('/')) {
        const decoded = decodeURIComponent(segment);
        if (decoded === '.' || decoded === '..' || /[\\/\u0000-\u001f]/.test(decoded))
            throw new Error('Invalid Studio API path.');
    }
    return path.startsWith('/api/studio/') ? path : path.replace('/api/', '/api/studio/');
}
function retryAfterSeconds(response: Response): number | null {
    const raw = response.headers?.get?.('Retry-After');
    if (raw == null || raw.trim() === '')
        return null;
    const seconds = Number(raw);
    return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
}
function validationMessage(errors: any[]): string {
    const first = errors[0];
    if (!first?.msg)
        return 'Invalid input';
    const path = Array.isArray(first.loc)
        ? first.loc.filter((seg: unknown) => seg !== 'body' && typeof seg !== 'number')
        : [];
    const field = path.length > 0 ? String(path[path.length - 1]) : '';
    const one = field ? `${field}: ${first.msg}` : String(first.msg);
    return errors.length > 1 ? `${one} (and ${errors.length - 1} more)` : one;
}
export interface ReadOptions {
    priority?: 'foreground' | 'background';
    signal?: AbortSignal;
}
const MAX_READS = 4;
const READ_TIMEOUT_MS = 20000;
interface QueuedRead {
    start: () => void;
    background: boolean;
}
const reads = new Map<string, {
    promise: Promise<unknown>;
    entry: QueuedRead;
}>();
const readQueue: QueuedRead[] = [];
let activeReads = 0;
let activeBackground = 0;
function drainReads() {
    while (activeReads < MAX_READS && readQueue.length) {
        const urgent = readQueue.findIndex(item => !item.background);
        if (urgent < 0 && activeBackground >= 2)
            return;
        const [next] = readQueue.splice(urgent < 0 ? 0 : urgent, 1);
        next!.start();
    }
}
function read<T>(path: string, options: ReadOptions = {}): Promise<T> {
    const shared = !options.signal && reads.get(path);
    if (shared) {
        if (options.priority !== 'background' && readQueue.includes(shared.entry)) {
            shared.entry.background = false;
            drainReads();
        }
        return shared.promise as Promise<T>;
    }
    const started = performance.now();
    let entry: QueuedRead;
    const result = new Promise<T>((resolve, reject) => {
        entry = {
            background: options.priority === 'background',
            start: () => {
                options.signal?.removeEventListener('abort', cancelQueued);
                if (options.signal?.aborted) {
                    reject(options.signal.reason);
                    return;
                }
                activeReads += 1;
                const background = entry.background;
                if (background)
                    activeBackground += 1;
                send<T>('GET', path, undefined, options.signal, started).then(resolve, reject).finally(() => {
                    activeReads -= 1;
                    if (background)
                        activeBackground -= 1;
                    drainReads();
                });
            },
        };
        const cancelQueued = () => {
            const index = readQueue.indexOf(entry);
            if (index >= 0)
                readQueue.splice(index, 1);
            reject(options.signal?.reason ?? new DOMException('Read cancelled', 'AbortError'));
        };
        if (options.signal?.aborted) {
            cancelQueued();
            return;
        }
        options.signal?.addEventListener('abort', cancelQueued, { once: true });
        readQueue.push(entry);
        drainReads();
    });
    if (!options.signal) {
        reads.set(path, { promise: result, entry: entry! });
        const remove = () => {
            if (reads.get(path)?.promise === result)
                reads.delete(path);
        };
        result.then(remove, remove);
    }
    return result;
}
function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    if (method === 'GET')
        return read<T>(path);
    reads.clear();
    return send<T>(method, path, body).finally(() => reads.clear());
}
async function send<T>(method: string, path: string, body?: unknown, signal?: AbortSignal, started = performance.now()): Promise<T> {
    const controller = method === 'GET' ? new AbortController() : undefined;
    const abort = () => controller?.abort(signal?.reason);
    signal?.addEventListener('abort', abort, { once: true });
    if (signal?.aborted)
        abort();
    const timeout = controller ? setTimeout(() => controller.abort(new ApiError(0, 'read_timeout', 'The server took too long to answer. Please try again.', null)), READ_TIMEOUT_MS) : undefined;
    let status = 0;
    try {
        const response = await fetch(catalogPath(path), {
            method,
            credentials: 'same-origin',
            redirect: 'error',
            headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
            body: body !== undefined ? JSON.stringify(body) : undefined,
            signal: controller?.signal,
        });
        status = response.status;
        if (!response.ok) {
            let payload: any = null;
            try {
                payload = await response.json();
            }
            catch {
            }
            const err = payload?.error ?? payload?.detail ?? {};
            const message = typeof err === 'string'
                ? err
                : err.message ?? (Array.isArray(err) ? validationMessage(err) : 'Request failed');
            throw new ApiError(response.status, err.code ?? 'error', message, err.detail ?? err, retryAfterSeconds(response));
        }
        return await response.json() as T;
    }
    catch (error) {
        if (controller?.signal.aborted)
            throw controller.signal.reason;
        throw error;
    }
    finally {
        clearTimeout(timeout);
        signal?.removeEventListener('abort', abort);
        telemetry.record(method, path, status, performance.now() - started);
    }
}
export function pollAfterCompletion(task: () => Promise<void>, delay: number, immediate = true): () => void {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
        try {
            await task();
        }
        catch { }
        finally {
            if (!stopped)
                timer = setTimeout(tick, delay);
        }
    };
    if (immediate)
        void tick();
    else
        timer = setTimeout(tick, delay);
    return () => { stopped = true; clearTimeout(timer); };
}
export const api = {
    get: <T>(path: string, options?: ReadOptions) => read<T>(path, options),
    post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
    patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
    put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
    del: <T>(path: string) => request<T>('DELETE', path),
};
export function mediaOrigin(configured: string | undefined, pageUrl: string): string {
    if (!configured)
        return '';
    if (/^:\d+$/.test(configured)) {
        const url = new URL(pageUrl);
        url.port = configured.slice(1);
        return url.origin;
    }
    const url = new URL(configured);
    if (!['http:', 'https:'].includes(url.protocol))
        throw new Error('Media origin must use HTTP or HTTPS');
    return url.origin;
}
function mediaFile(filePath: string): string {
    const parts = filePath.split('/');
    if (!filePath || parts.some(part => !part || part === '.' || part === '..' || /[\\\u0000-\u001f]/.test(part)))
        throw new Error('Invalid Studio image path.');
    return parts.map(encodeURIComponent).join('/');
}
export const mediaUrl = (filePath: string) => `/api/studio/media/${mediaFile(filePath)}`;
export type Tier = 'wall' | 'tile' | 'grid' | 'plate';
export const thumbUrl = (filePath: string, tier: Tier) => `/api/studio/media/thumb/${tier}/${mediaFile(filePath)}`;
export interface ExportReady {
    token: string;
    filename: string;
    count: number;
    bytes: number;
}
export async function prepareExport(path: string, body?: unknown): Promise<ExportReady> {
    return request<ExportReady>('POST', path, body ?? {});
}
export function collectExport(ready: ExportReady): void {
    const link = document.createElement('a');
    link.href = catalogPath(`/api/exports/${encodeURIComponent(ready.token)}`);
    link.download = ready.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
}
