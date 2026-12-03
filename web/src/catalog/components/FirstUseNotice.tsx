import React, { useState } from 'react';
import { t } from '../i18n';
import { CREAM, INK, cream, disabledBtn, mono, primaryBtn, serif } from '../ui';
const KEY = 'castden.first_use_notice.accepted';
export function accepted(): boolean {
    try {
        return window.localStorage.getItem(KEY) === 'accepted';
    }
    catch {
        return false;
    }
}
export const ACCEPTED_EVENT = 'castden:first-use-accepted';
const RED = '#E0533D';
const WRITER = '#C9A86A';
const RENDER = '#7FA7C9';
const label: React.CSSProperties = {
    font: `600 9.5px ${mono}`, letterSpacing: '.14em', color: cream(0.55), textTransform: 'uppercase',
};
const body: React.CSSProperties = { font: `400 14px/1.5 ${serif}`, color: cream(0.85), margin: '6px 0 0' };
const card: React.CSSProperties = {
    border: `1px solid ${cream(0.14)}`, borderRadius: 8, padding: '14px 16px', background: cream(0.03),
};
function Tile({ name, value, tag, colour }: {
    name: string;
    value: string;
    tag: string;
    colour: string;
}) {
    return <div style={{ ...card, padding: '12px 14px', borderTop: `3px solid ${colour}` }}>
    <div style={{ ...label, fontSize: 8.5, color: colour }}>{tag}</div>
    <div style={{ font: `500 22px ${serif}`, margin: '6px 0 2px', color: CREAM }}>{value}</div>
    <div style={{ font: `400 12.5px ${serif}`, color: cream(0.65) }}>{name}</div>
  </div>;
}
export function FirstUseNotice() {
    const [open, setOpen] = useState(() => !accepted());
    const [ticked, setTicked] = useState(false);
    if (!open)
        return null;
    const accept = () => {
        try {
            window.localStorage.setItem(KEY, 'accepted');
        }
        catch { }
        setOpen(false);
        window.dispatchEvent(new Event(ACCEPTED_EVENT));
    };
    const writerTag = t('notice.writer_tag');
    const renderTag = t('notice.render_tag');
    const totalTag = t('notice.total_tag');
    return <div role="dialog" aria-modal="true" aria-label={t('notice.title')} style={{
            position: 'fixed', inset: 0, zIndex: 200, background: 'rgba(0,0,0,.82)',
            display: 'grid', placeItems: 'center', padding: 16
        }}>
    <div style={{ width: 'min(760px, 100%)', maxHeight: '94vh', overflowY: 'auto', background: INK,
            color: CREAM, border: `1px solid ${cream(0.18)}`, borderRadius: 12, padding: '26px 28px 24px' }}>
      <div style={{ font: `500 26px ${serif}` }}>{t('notice.title')}</div>
      <p style={{ ...body, color: cream(0.55), marginTop: 2 }}>{t('notice.intro')}</p>

      
      <div style={{ border: `2px solid ${RED}`, borderRadius: 10, padding: '16px 18px', margin: '18px 0',
            background: 'rgba(224,83,61,.10)' }}>
        <div style={{ font: `700 13px ${mono}`, letterSpacing: '.08em', color: RED }}>
          {t('notice.content_head')}
        </div>
        <p style={{ ...body, fontWeight: 600, color: CREAM, marginTop: 10 }}>{t('notice.content_1')}</p>
        <p style={{ ...body, fontWeight: 600, color: CREAM }}>{t('notice.content_2')}</p>
        <p style={{ ...body, fontWeight: 600, color: CREAM }}>{t('notice.content_3')}</p>
      </div>

      
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 12 }}>
        <div style={card}>
          <div style={label}>{t('notice.runpod_head')}</div>
          <p style={body}>{t('notice.runpod')}</p>
        </div>
        <div style={card}>
          <div style={label}>{t('notice.cost_head')}</div>
          <p style={body}>{t('notice.cost')}</p>
        </div>
      </div>

      
      <div style={{ ...card, marginTop: 12, padding: '18px 18px 16px' }}>
        <div style={label}>{t('notice.est_head')}</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: 18, alignItems: 'center', marginTop: 10 }}>
          <div>
            <div style={{ font: `500 40px/1.1 ${serif}`, color: CREAM }}>{t('notice.hero_value')}</div>
            <div style={{ font: `400 13px ${serif}`, color: cream(0.55), marginTop: 6 }}>{t('notice.hero_sub')}</div>
          </div>
          <div>
            <div style={{ ...label, fontSize: 8.5 }}>{t('notice.split_head')}</div>
            <div style={{ display: 'flex', height: 14, borderRadius: 99, overflow: 'hidden', margin: '8px 0 6px' }}>
              <div style={{ flex: 1, background: WRITER }}/>
              <div style={{ flex: 3, background: RENDER }}/>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', font: `400 12px ${serif}` }}>
              <span style={{ color: WRITER }}>{t('notice.split_writer')}</span>
              <span style={{ color: RENDER }}>{t('notice.split_render')}</span>
            </div>
          </div>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
            gap: 10, marginTop: 16 }}>
          <Tile name={t('notice.per_image')} value={t('notice.val_writer')} tag={writerTag} colour={WRITER}/>
          <Tile name={t('notice.per_image')} value={t('notice.val_render')} tag={renderTag} colour={RENDER}/>
          <Tile name={t('notice.per_image')} value={t('notice.val_total')} tag={totalTag} colour={CREAM}/>
          <Tile name={t('notice.per_hundred')} value={t('notice.val_hundred')} tag={totalTag} colour={CREAM}/>
        </div>
        <p style={{ ...body, color: cream(0.45), fontSize: 12, marginTop: 12 }}>{t('notice.est_note')}</p>
      </div>

      <label style={{ display: 'flex', gap: 10, alignItems: 'flex-start', margin: '20px 0 14px',
            font: `500 14px/1.45 ${serif}`, cursor: 'pointer' }}>
        <input type="checkbox" checked={ticked} onChange={event => setTicked(event.target.checked)} style={{ marginTop: 3 }}/>
        <span>{t('notice.accept_box')}</span>
      </label>
      <button style={ticked ? primaryBtn : disabledBtn} disabled={!ticked} onClick={accept}>
        {t('notice.accept')}
      </button>
    </div>
  </div>;
}
