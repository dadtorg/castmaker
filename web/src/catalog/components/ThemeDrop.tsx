/*
  The light box a dropped theme opens (approved 2026-12-11).

  Q: What does this theme need from my renderer?   A: the title, "<theme> adds 1.05 GB to your ComfyUI."
  Groups: the card against the theme's need · the files it adds · what it reuses · (rented) what it costs
          · (someone else's theme) the publisher's digest and the hosts to allow.
  Decision: INSTALL or CANCEL. A card with too little memory leaves CANCEL only.
*/
import type { CSSProperties, ReactNode } from 'react';
import { t } from '../i18n';
import { AMBER, CREAM, cream, mono, sans, serif } from '../ui';

const TROUBLE = '#E58C7A';

export interface DroppedTheme {
    id: string;
    version: string;
    digest: string;
    known: boolean;
    hosts: string[];
    gigabytes: number;
    installed: { digest: string; version: string } | null | undefined;
    renderer?: string;
    files?: { name: string; folder: string; bytes: number; have: boolean }[];
    need_gb?: number;
    card?: { name: string; memory_gb: number; apple: boolean } | null;
    adds_gigabytes?: number;
}

// A button that cannot be pressed yet is drawn as the quiet one, never faded: faded text fails contrast.
export const dropBtn = (primary: boolean, off = false): CSSProperties => {
    const loud = primary && !off;
    return {
        cursor: off ? 'not-allowed' : 'pointer', font: `600 13px ${mono}`, letterSpacing: '.1em', borderRadius: 99,
        padding: '11px 20px', color: loud ? '#141110' : cream(0.8),
        background: loud ? CREAM : 'transparent', border: loud ? 'none' : `1px solid ${cream(0.28)}`,
    };
};

const gb = (bytes: number): string => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(2)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);

function Row({ field, value, right }: { field: ReactNode; value: ReactNode; right?: ReactNode }) {
    return (<div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 14, alignItems: 'center', padding: '9px 0', borderTop: `1px solid ${cream(0.1)}` }}>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 0 }}>
        <span style={{ font: `13px ${mono}`, color: CREAM, wordBreak: 'break-all' }}>{field}</span>
        <span style={{ font: `14px ${sans}`, color: cream(0.62) }}>{value}</span>
      </span>
      {right !== undefined && <span style={{ font: `14px ${sans}`, color: CREAM, fontVariantNumeric: 'tabular-nums', textAlign: 'right' }}>{right}</span>}
    </div>);
}

function Group({ name, children }: { name: string; children: ReactNode }) {
    return (<div style={{ display: 'flex', flexDirection: 'column' }}>
      <div style={{ font: `600 14px ${sans}`, color: CREAM, marginBottom: 8 }}>{name}</div>
      {children}
    </div>);
}

function Fit({ have, need, card }: { have: number; need: number; card: string }) {
    const top = Math.max(have, need, 0.01) * 1.12;
    const ok = have >= need;
    return (<div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ font: `14px ${sans}`, color: cream(0.62) }}>{card}</div>
      <span data-figure style={{ position: 'relative', height: 10, borderRadius: 2, background: cream(0.08) }}>
        <span style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${(have / top) * 100}%`, borderRadius: 2, background: ok ? AMBER : TROUBLE }}/>
        <span style={{ position: 'absolute', left: `${(need / top) * 100}%`, top: -4, bottom: -4, width: 2, background: CREAM }}/>
      </span>
      <span style={{ font: `14px ${sans}`, color: cream(0.62), fontVariantNumeric: 'tabular-nums' }}>
        <b style={{ color: CREAM, fontWeight: 600 }}>{have} GB</b>{'  ·  '}{t('themes.drop_needs', { gb: need })}
      </span>
    </div>);
}

export function Note({ tone, children }: { tone: 'ok' | 'warn' | 'trouble'; children: ReactNode }) {
    const colour = { ok: '#63C0A0', warn: AMBER, trouble: TROUBLE }[tone];
    return (<div style={{ display: 'flex', gap: 12, alignItems: 'baseline', font: `14px/1.6 ${sans}`, color: cream(0.85) }}>
      <span aria-hidden style={{ width: 7, height: 7, borderRadius: 99, background: colour, flexShrink: 0, transform: 'translateY(-1px)' }}/>
      <span>{children}</span>
    </div>);
}

const inputStyle: CSSProperties = {
    display: 'block', width: '100%', marginTop: 4, padding: '9px 12px', boxSizing: 'border-box',
    border: `1px solid ${cream(0.22)}`, borderRadius: 4, background: '#161311', font: `13px ${mono}`, color: CREAM,
};

export function ThemeDrop({ found, label, digest, onDigest, hosts, onHosts, cost, busy, error, onInstall, onCancel }: {
    found: DroppedTheme;
    label: string;
    digest: string;
    onDigest: (value: string) => void;
    hosts: string[];
    onHosts: (value: string[]) => void;
    cost: { minutes: number; cost: string | null; monthly: string; hourly: string | null };
    busy: boolean;
    error: string;
    onInstall: () => void;
    onCancel: () => void;
}) {
    const rented = found.renderer === 'rented';
    const files = found.files ?? [];
    const adds = files.filter((one) => !one.have);
    const kept = files.filter((one) => one.have);
    const addsBytes = adds.reduce((sum, one) => sum + one.bytes, 0);
    const need = found.need_gb ?? 0;
    const card = found.card ?? null;
    const tooBig = card !== null && !card.apple && need > 0 && card.memory_gb < need;
    const name = `${label} ${found.version}`;
    const matches = found.known || digest.trim().toLowerCase() === found.digest;
    const allHosts = found.hosts.every((h) => hosts.includes(h));
    const off = busy || !matches || !allHosts;
    const title = tooBig ? t('themes.drop_too_big', { name })
        : adds.length === 0 && files.length > 0 ? t('themes.drop_nothing', { name })
            : rented ? t('themes.drop_adds_rented', { name, gb: gb(addsBytes || found.gigabytes * 1e9) })
                : t('themes.drop_adds_local', { name, gb: gb(addsBytes || found.gigabytes * 1e9) });
    const folder = (one: { folder: string }) => (rented ? t('themes.drop_on_drive', { folder: one.folder }) : `models/${one.folder}`);
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 85, background: 'rgba(6,5,4,.72)', display: 'grid', placeItems: 'center', padding: 24, overflowY: 'auto' }}>
      <div role="dialog" aria-label={title} className="theme-found" style={{
            width: 'min(640px, 94vw)', background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            padding: '26px 28px 24px', display: 'flex', flexDirection: 'column', gap: 30, boxSizing: 'border-box',
        }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ font: `13px ${mono}`, letterSpacing: '.2em', color: cream(0.62) }}>{t('themes.install_kicker')}</div>
          <div style={{ font: `italic 500 30px/1.2 ${serif}`, color: CREAM }}>{title}</div>
          {found.installed && <div style={{ font: `14px ${sans}`, color: cream(0.62) }}>{t('themes.replaces', { version: found.installed.version })}</div>}
        </div>
        {card !== null && need > 0 && <Fit have={card.memory_gb} need={need} card={card.name}/>}
        {tooBig && <Note tone="trouble">{t('themes.drop_too_big_note', { gb: need })}</Note>}
        {!tooBig && !found.known && (<Group name={t('themes.drop_from_other')}>
            <Row field={t('themes.drop_digest')} value={<>
                <input value={digest} onChange={(e) => onDigest(e.target.value)} placeholder={t('themes.digest_placeholder')} style={inputStyle}/>
                {digest.trim() !== '' && !matches && <span style={{ color: TROUBLE }}>{t('themes.digest_mismatch')}</span>}
              </>}/>
            {found.hosts.length > 0 && <Row field={t('themes.drop_hosts')} value={<span style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 4 }}>
                {found.hosts.map((h) => (<label key={h} style={{ display: 'flex', gap: 10, alignItems: 'center', cursor: 'pointer' }}>
                    <input type="checkbox" checked={hosts.includes(h)} onChange={(e) => onHosts(e.target.checked ? [...hosts, h] : hosts.filter((x) => x !== h))}/>
                    {h}
                  </label>))}
              </span>}/>}
          </Group>)}
        {!tooBig && adds.length > 0 && (<Group name={adds.length === 1 ? t('themes.drop_adds_one') : t('themes.drop_adds_many', { n: adds.length })}>
            {adds.map((one) => <Row key={one.name} field={one.name} value={folder(one)} right={gb(one.bytes)}/>)}
          </Group>)}
        {!tooBig && kept.length > 0 && (<Group name={t('themes.drop_uses')}>
            <Row field={kept.length === 1 ? kept[0]!.name : t('themes.drop_kept_files', { n: kept.length })}
              value={rented ? t('themes.drop_on_your_drive') : t('themes.drop_in_your_comfyui')}
              right={gb(kept.reduce((sum, one) => sum + one.bytes, 0))}/>
          </Group>)}
        {!tooBig && rented && addsBytes > 0 && (<Group name={t('themes.drop_costs')}>
            <Row field={t('themes.drop_first_install')} value={t('themes.drop_machine_time', { min: cost.minutes })} right={cost.cost ?? undefined}/>
            <Row field={t('themes.drop_drive_grows', { gb: gb(addsBytes) })} value={t('themes.drop_drive_billed')} right={t('themes.drop_a_month', { monthly: cost.monthly })}/>
          </Group>)}
        {error !== '' && <div role="alert" style={{ font: `14px/1.6 ${sans}`, color: TROUBLE }}>{error}</div>}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
          <button type="button" style={dropBtn(false)} onClick={onCancel}>{t('action.cancel')}</button>
          {!tooBig && (<button type="button" disabled={off} style={dropBtn(true, off)} onClick={onInstall}>
              {busy ? t('themes.installing') : t('themes.install')}
            </button>)}
        </div>
      </div>
    </div>);
}
