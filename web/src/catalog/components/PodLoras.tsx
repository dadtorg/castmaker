import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { AMBER, CREAM, cream, fieldInput, ghostBtn, mono, primaryBtn, serif } from '../ui';
interface LoraRow {
    file: string;
    source: 'official' | 'yours';
    used_by: string[];
    state: 'on_drive' | 'installing' | 'failed';
    error: string;
    progress: string;
    model_name: string;
}
interface Listing {
    reported: boolean;
    loras: LoraRow[];
    confirm_word: string;
    settings: Record<string, string>;
}
interface Found {
    file: string;
    bytes: number;
    model_name: string;
    base_model: string;
    cost: {
        hourly: number;
        cap: number;
    };
}
export const OPEN_POD_LORAS = 'castmaker:open-pod-loras';
const POLL_MS = 3000;
const OPEN_KEY = 'castden.podloras.open';
function readOpen(): boolean {
    try {
        return localStorage.getItem(OPEN_KEY) !== '0';
    }
    catch {
        return true;
    }
}
function writeOpen(open: boolean): void {
    try {
        localStorage.setItem(OPEN_KEY, open ? '1' : '0');
    }
    catch { }
}
const BAD = '#E0857B';
const OK = '#5FBFA0';
const size = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(2)} GB` : `${(b / 1e6).toFixed(0)} MB`);
const said = (err: unknown) => String((err as Error)?.message || err);
export function PodLoras() {
    const [open, setOpen] = useState(readOpen);
    const [list, setList] = useState<Listing | null>(null);
    const [fault, setFault] = useState('');
    const [adding, setAdding] = useState(false);
    const [link, setLink] = useState('');
    const [found, setFound] = useState<Found | null>(null);
    const [busy, setBusy] = useState<'' | 'look' | 'install'>('');
    const [refusal, setRefusal] = useState('');
    const load = useCallback(() => {
        api.get<Listing>('/api/pod/loras').then((l) => { setList(l); setFault(''); }).catch((e) => setFault(said(e)));
    }, []);
    useEffect(load, [load]);
    const installing = Boolean(list?.loras.some((r) => r.state === 'installing'));
    useEffect(() => {
        if (!installing)
            return;
        const timer = window.setInterval(load, POLL_MS);
        return () => window.clearInterval(timer);
    }, [installing, load]);
    const close = () => { setAdding(false); setLink(''); setFound(null); setRefusal(''); };
    const lookUp = async () => {
        setBusy('look');
        setRefusal('');
        setFound(null);
        try {
            setFound(await api.post<Found>('/api/pod/loras/lookup', { link }));
        }
        catch (e) {
            setRefusal(said(e));
        }
        finally {
            setBusy('');
        }
    };
    const install = async () => {
        setBusy('install');
        setRefusal('');
        try {
            setList(await api.post<Listing>('/api/pod/loras', { link, confirm: list?.confirm_word ?? '' }));
            close();
        }
        catch (e) {
            setRefusal(said(e));
        }
        finally {
            setBusy('');
        }
    };
    const remove = async (file: string) => {
        try {
            setList(await api.post<Listing>('/api/pod/loras/remove', { file }));
        }
        catch (e) {
            setFault(said(e));
        }
    };
    const usedBy = (row: LoraRow) => (row.source === 'yours'
        ? t('podloras.all_settings')
        : row.used_by.map((gid) => list?.settings[gid] ?? gid).join(', '));
    return (<section style={{ display: 'grid', gap: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <button type="button" aria-expanded={open} onClick={() => { setOpen(!open); writeOpen(!open); }} style={{ flex: 1, display: 'flex', alignItems: 'baseline', gap: 10, background: 'transparent', border: 'none',
            padding: 0, cursor: 'pointer', color: CREAM, textAlign: 'left' }}>
          <span style={{ font: `12px ${mono}`, color: cream(0.5), width: 12 }}>{open ? '▾' : '▸'}</span>
          <span style={{ font: `500 22px ${serif}` }}>{t('podloras.title')}</span>
          {list && <span style={{ font: `11px ${mono}`, color: cream(0.45) }}>{t('podloras.count', { count: list.loras.length })}</span>}
          {installing && <span className="castden-working" style={{ font: `600 10px ${mono}`, letterSpacing: '.12em', color: AMBER }}>
            {t('podloras.state_installing')}</span>}
        </button>
        {open && !adding && <button type="button" onClick={() => setAdding(true)} style={primaryBtn}>{t('podloras.add')}</button>}
      </div>
      {open && <>
      <div style={{ font: `11px/1.6 ${mono}`, color: cream(0.5) }}>{t('podloras.hint')}</div>

      {adding && (<div style={{ position: 'relative', display: 'grid', gap: 10, padding: 16, border: `1px solid ${cream(0.14)}`, borderRadius: 4 }}>
          {busy && <div className="castden-busybar"/>}
          <input autoFocus value={link} placeholder={t('podloras.link_placeholder')} onChange={(e) => { setLink(e.target.value); setFound(null); setRefusal(''); }} style={{ ...fieldInput, marginTop: 0, font: `12px ${mono}` }}/>
          {found && (<div style={{ display: 'grid', gap: 4, font: `12px/1.6 ${mono}`, color: cream(0.85) }}>
              <div>{found.model_name} · {found.file}</div>
              <div>{t('podloras.found_line', { size: size(found.bytes), base: found.base_model || '?' })}</div>
              <div>{t('podloras.cost_line', { hourly: found.cost.hourly.toFixed(2), cap: found.cost.cap.toFixed(2) })}</div>
            </div>)}
          {refusal && <div style={{ font: `11px/1.6 ${mono}`, color: BAD }}>{refusal}</div>}
          <div style={{ display: 'flex', gap: 8 }}>
            {found
                    ? <button type="button" disabled={Boolean(busy)} onClick={install} style={primaryBtn} className={busy === 'install' ? 'castden-working' : undefined}>
                  {busy === 'install' ? t('podloras.starting') : t('podloras.install')}
                </button>
                    : <button type="button" disabled={Boolean(busy) || !link.trim()} onClick={lookUp} style={primaryBtn} className={busy === 'look' ? 'castden-working' : undefined}>
                  {busy === 'look' ? t('podloras.looking') : t('podloras.look_up')}
                </button>}
            <button type="button" onClick={close} style={ghostBtn}>{t('podloras.cancel')}</button>
          </div>
        </div>)}

      {fault && <div style={{ font: `11px/1.6 ${mono}`, color: BAD }}>{fault}</div>}
      {list && !list.reported && <div style={{ font: `11px/1.6 ${mono}`, color: AMBER }}>{t('podloras.not_reported')}</div>}
      {list && list.reported && list.loras.length === 0 && (<div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('podloras.empty')}</div>)}
      {list && list.loras.length > 0 && (<div style={{ display: 'grid' }}>
          {list.loras.map((row) => (<div key={row.file} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,2fr) 90px minmax(0,1fr) 110px 80px',
                        gap: 12, alignItems: 'center', padding: '8px 2px', borderBottom: `1px solid ${cream(0.06)}` }}>
              <span title={row.file} style={{ font: `12px ${mono}`, color: CREAM, overflow: 'hidden',
                        textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{row.file}</span>
              <span style={{ font: `600 9px ${mono}`, letterSpacing: '.12em', color: row.source === 'official' ? cream(0.5) : AMBER }}>
                {row.source === 'official' ? t('podloras.official') : t('podloras.yours')}
              </span>
              <span style={{ font: `11px ${mono}`, color: cream(0.6) }}>{usedBy(row)}</span>
              <span className={row.state === 'installing' ? 'castden-working' : undefined} style={{ font: `11px ${mono}`, color: row.state === 'failed' ? BAD : row.state === 'installing' ? AMBER : OK }}>
                {row.state === 'failed' ? t('podloras.state_failed')
                        : row.state === 'installing' ? t('podloras.state_installing') : t('podloras.state_on_drive')}
              </span>
              {row.source === 'yours' && row.state !== 'installing'
                        ? <button type="button" onClick={() => remove(row.file)} style={{ ...ghostBtn, padding: '3px 8px', font: `600 8.5px ${mono}` }}>
                    {t('podloras.remove')}
                  </button>
                        : <span />}
              {row.progress && (<div style={{ gridColumn: '1 / -1', font: `10.5px/1.5 ${mono}`, color: AMBER }}>{row.progress}</div>)}
              {row.error && (<div style={{ gridColumn: '1 / -1', font: `10.5px/1.5 ${mono}`, color: BAD, whiteSpace: 'pre-wrap' }}>{row.error}</div>)}
            </div>))}
        </div>)}
      </>}
    </section>);
}
