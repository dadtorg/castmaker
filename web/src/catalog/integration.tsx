import { createContext, useContext, useEffect, useState } from 'react';
import type { Snapshot } from '../onboarding/contract.ts';
import { CREAM, cream, ghostBtn, mono, primaryBtn, sans, serif } from './ui';

export const SetupContext = createContext<((target?: 'renderer') => void) | null>(null);

export async function readReadiness(signal?: AbortSignal): Promise<Snapshot> {
    const controller = new AbortController();
    const abort = () => controller.abort(signal?.reason);
    signal?.addEventListener('abort', abort, { once: true });
    if (signal?.aborted) abort();
    const deadline = setTimeout(() => controller.abort(), 10_000);
    try {
        const response = await fetch('/api/readiness', { signal: controller.signal, credentials: 'same-origin', redirect: 'error' });
        if (!response.ok) throw new Error('Studio could not read its connection status.');
        const snapshot = await response.json() as Snapshot;
        if (!snapshot.module || !Array.isArray(snapshot.components))
            throw new Error('Studio received an incomplete connection status.');
        return snapshot;
    } finally {
        clearTimeout(deadline);
        signal?.removeEventListener('abort', abort);
    }
}

export function SetupPanel() {
    const onSetup = useContext(SetupContext);
    return <div style={{ maxWidth: 720 }}>
        <div style={{ font: `500 25px ${serif}`, color: CREAM }}>Your Studio connections</div>
        <p style={{ font: `14px/1.65 ${sans}`, color: cream(.6) }}>
            Connect your prompt assistant and renderer, install RPG, or resume an unfinished setup. Your characters, scenes and images stay in your local catalog.
        </p>
        <button type="button" style={primaryBtn} onClick={() => onSetup?.()} disabled={!onSetup}>OPEN SETUP</button>
    </div>;
}

export function ConnectionPanel({ section }: { section: 'farm' | 'runpod' | 'data' }) {
    const onSetup = useContext(SetupContext);
    const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
    const [error, setError] = useState('');
    const [attempt, setAttempt] = useState(0);
    useEffect(() => {
        const controller = new AbortController();
        setError('');
        readReadiness(controller.signal).then(setSnapshot).catch(() => {
            if (!controller.signal.aborted) setError('Connection status is unavailable. Your catalog is kept.');
        });
        return () => controller.abort();
    }, [attempt]);
    const title = section === 'data' ? 'Your local catalog' : section === 'runpod' ? 'RunPod connection' : 'Rendering connection';
    const renderer = snapshot?.components.find(component => component.id === 'renderer');
    return <div style={{ maxWidth: 760 }}>
        <div style={{ font: `500 25px ${serif}`, color: CREAM }}>{title}</div>
        <p style={{ font: `14px/1.65 ${sans}`, color: cream(.6) }}>
            {section === 'data' ? 'Characters, outfits, scenes, prompts and images are stored locally. Disconnecting a provider keeps your work available.'
                : section === 'runpod' ? 'Connect a running ComfyUI instance from your RunPod account in setup. Instance billing and power controls remain in your RunPod account.'
                    : 'The renderer handles the tasks you request. Connection checks do not start image generation.'}
        </p>
        <div role="status" style={{ font: `11px/1.8 ${mono}`, color: cream(.65), padding: '16px 0', borderTop: `1px solid ${cream(.14)}` }}>
            {error || (!snapshot ? 'Reading local status…' : section === 'data'
                ? snapshot.module.installed ? 'RPG is installed. Your catalog is available.' : 'Install RPG in setup to prepare your catalog.'
                : renderer?.message || 'Connect rendering in setup.')}
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
            <button type="button" style={primaryBtn} onClick={() => onSetup?.()} disabled={!onSetup}>OPEN SETUP</button>
            <button type="button" style={ghostBtn} onClick={() => setAttempt(value => value + 1)}>REFRESH STATUS</button>
            <a href="/#writer" style={{ ...ghostBtn, textDecoration: 'none', display: 'inline-flex', alignItems: 'center' }}>SET UP THE WRITER</a>
        </div>
    </div>;
}
