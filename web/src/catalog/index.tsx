import { useEffect, useState } from 'react';
import App from './App';
import { api } from './api';
import { setStrings } from './i18n';
import { readReadiness, SetupContext } from './integration';
import { StoreProvider } from './store';
import type { Meta } from './types';
import { CREAM, INK, cream, ghostBtn, primaryBtn, sans, serif } from './ui';
import './styles.css';

export function CatalogStudio({ onSetup }: { onSetup: (target?: 'renderer') => void }) {
    const [meta, setMeta] = useState<Meta | null>(null);
    const [status, setStatus] = useState<'loading' | 'install' | 'error'>('loading');
    const [attempt, setAttempt] = useState(0);
    useEffect(() => {
        const controller = new AbortController();
        setStatus('loading');
        void (async () => {
            try {
                const snapshot = await readReadiness(controller.signal);
                if (!snapshot.module.installed) { setStatus('install'); return; }
                const language = localStorage.getItem('castden.locale') || 'en';
                const loaded = await api.get<Meta>(`/api/meta?locale=${encodeURIComponent(language)}`, { signal: controller.signal });
                if (!loaded.categories || !Object.keys(loaded.categories).length || !loaded.strings || !Array.isArray(loaded.locales))
                    throw new Error('Incomplete Studio metadata');
                if (controller.signal.aborted) return;
                setStrings(loaded.strings, loaded.locale);
                setMeta(loaded);
            } catch {
                if (!controller.signal.aborted) setStatus('error');
            }
        })();
        return () => controller.abort();
    }, [attempt]);
    if (meta) return <SetupContext.Provider value={onSetup}><StoreProvider initialMeta={meta}><App /></StoreProvider></SetupContext.Provider>;
    return <main style={{ minHeight: '100dvh', background: INK, color: CREAM, display: 'grid', placeItems: 'center', padding: 32, boxSizing: 'border-box' }}>
        <div style={{ maxWidth: 570 }}>
            <h1 style={{ font: `500 38px ${serif}`, margin: '0 0 18px' }}>{status === 'loading' ? 'Opening your Studio' : status === 'install' ? 'Prepare your Studio' : 'Reconnect your Studio'}</h1>
            <p role="status" style={{ font: `15px/1.7 ${sans}`, color: cream(.65) }}>{status === 'loading'
                ? 'Reading your local catalog. Your providers can stay disconnected.'
                : status === 'install' ? 'Install RPG in setup to open your characters, scenes and gallery.'
                    : 'The local service could not open your catalog. Your work is kept. Retry, or open setup to repair the connection.'}</p>
            <div style={{ display: 'flex', gap: 12 }}>
                {status === 'error' && <button type="button" style={primaryBtn} onClick={() => setAttempt(value => value + 1)}>RETRY</button>}
                <button type="button" style={ghostBtn} onClick={() => onSetup()}>OPEN SETUP</button>
            </div>
        </div>
    </main>;
}
