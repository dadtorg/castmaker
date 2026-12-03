const FLUSH_MS = 5000;
const MAX_PENDING = 400;
export interface ClientEvent {
    route: string;
    method: string;
    status: number;
    ms: number;
    at: number;
}
let pending: ClientEvent[] = [];
let dropped = 0;
let timer: number | undefined;
export function maskRoute(path: string): string {
    return path
        .split('?')[0]!
        .replace(/\/[A-Za-z]+_[0-9a-f]{6,}/g, '/{id}')
        .replace(/\/[0-9a-f]{12,}/g, '/{id}');
}
export function record(method: string, path: string, status: number, ms: number): void {
    const route = maskRoute(path);
    if (route.startsWith('/api/telemetry') || route.startsWith('/api/studio/ops/telemetry'))
        return;
    if (pending.length >= MAX_PENDING) {
        dropped += 1;
        return;
    }
    pending.push({ route, method, status, ms: Math.round(ms * 10) / 10, at: Date.now() });
    if (timer === undefined)
        timer = window.setTimeout(flush, FLUSH_MS);
}
export async function flush(): Promise<void> {
    window.clearTimeout(timer);
    timer = undefined;
    if (!pending.length)
        return;
    const batch = pending;
    pending = [];
    if (dropped) {
        batch.push({ route: '/{dropped}', method: 'INTERNAL', status: 0, ms: dropped, at: Date.now() });
        dropped = 0;
    }
    try {
        await fetch('/api/studio/ops/telemetry/client', {
            method: 'POST',
            credentials: 'same-origin',
            redirect: 'error',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ events: batch }),
            keepalive: true,
        });
    }
    catch {
    }
}
if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'hidden')
            void flush();
    });
}
