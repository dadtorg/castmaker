import React, { useState } from 'react';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import type { Card } from '../types';
import { AMBER, CREAM, cream, mono, sans, serif } from '../ui';
export type SoulPanelKey = 'soul';
const soulSlots = (): Array<[
    string,
    string,
    string,
    string
]> => [
    ['meets', t('soul.slot.meets'), t('soul.meets.rest'), t('soul.meets.more')],
    ['world', t('soul.slot.world'), t('soul.world.rest'), t('soul.world.more')],
    ['wants', t('soul.slot.wants'), t('soul.wants.rest'), t('soul.wants.more')],
    ['tempo', t('soul.slot.tempo'), t('soul.tempo.rest'), t('soul.tempo.more')],
    ['contradiction', t('soul.slot.contradiction'), t('soul.contradiction.rest'), t('soul.contradiction.more')],
];
type Slots = Record<string, {
    baseline: string;
    giving_more: string;
}>;
type SlotTable = Array<[
    string,
    string,
    string,
    string
]>;
interface Panel {
    column: SoulPanelKey;
    title: string;
    table: SlotTable;
    allowBriefFallback: boolean;
    generic: string[];
}
function readSlots(card: Card, column: SoulPanelKey): Slots {
    const raw = (card as unknown as Record<string, unknown>)[column];
    if (typeof raw === 'string') {
        try {
            const parsed = JSON.parse(raw);
            return (parsed && typeof parsed === 'object' ? parsed : {}) as Slots;
        }
        catch {
            return {} as Slots;
        }
    }
    return (raw ?? {}) as Slots;
}
function panelState(card: Card, panel: Panel) {
    const slots = readSlots(card, panel.column);
    const filled = panel.table.filter(([k]) => slots[k]?.baseline?.trim()).length;
    return { slots, filled, legacy: panel.allowBriefFallback && filled === 0 };
}
const help = () => [
    [t('soul.what_is'), t('soul.what_is_body')],
    [t('soul.one_instant'), t('soul.one_instant_body')],
    [t('soul.drawable_only'), t('soul.drawable_only_body')],
    [t('soul.giving_more_hint'), t('soul.giving_more_body')],
    [t('soul.never_wardrobe'), t('soul.flesh_bone')],
];
function HelpDot() {
    const [open, setOpen] = useState(false);
    return (<span style={{ position: 'relative', marginLeft: 8 }}>
      <span onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} style={{
            cursor: 'help', display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            width: 14, height: 14, borderRadius: 99, border: `1px solid ${cream(0.35)}`,
            font: `9px ${mono}`, color: cream(0.55), lineHeight: 1,
        }}>
        ?
      </span>
      {open && (<div style={{
                position: 'absolute', left: 20, top: -6, zIndex: 40, width: 360,
                background: '#171412', border: `1px solid ${cream(0.22)}`, borderRadius: 6,
                padding: '13px 15px', boxShadow: '0 18px 44px rgba(0,0,0,.55)',
            }}>
          {help().map(([title, body]) => (<div key={title} style={{ marginBottom: 10 }}>
              <div style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: AMBER, marginBottom: 3 }}>
                {title!.toUpperCase()}
              </div>
              <div style={{ font: `12px ${sans}`, color: cream(0.72), lineHeight: 1.45 }}>{body}</div>
            </div>))}
        </div>)}
    </span>);
}
function Cell({ value, placeholder, onSave, }: {
    value: string;
    placeholder: string;
    onSave: (next: string) => void;
}) {
    const [draft, setDraft] = useState(value);
    React.useEffect(() => setDraft(value), [value]);
    return (<textarea value={draft} placeholder={placeholder} onChange={(e) => setDraft(e.target.value)} onBlur={() => draft !== value && onSave(draft)} style={{
            width: '100%', boxSizing: 'border-box', minHeight: 94, resize: 'vertical',
            background: 'rgba(255,255,255,.02)', border: `1px solid ${cream(0.12)}`,
            borderRadius: 4, color: CREAM, font: `13.5px/1.5 ${sans}`,
            padding: '9px 11px',
        }}/>);
}
function SlotBar({ panel, card, onOpen, }: {
    panel: Panel;
    card: Card;
    onOpen: () => void;
}) {
    const { filled, legacy } = panelState(card, panel);
    return (<div onClick={onOpen} title={t('soul.open')} style={{
            flex: 1, minWidth: 0, cursor: 'pointer',
            border: `1px solid ${cream(filled === 0 ? 0.3 : 0.18)}`,
            borderStyle: filled === 0 ? 'dashed' : 'solid',
            borderRadius: 5, padding: '11px 14px',
            display: 'flex', alignItems: 'center', gap: 2,
        }}>
      <span style={{ font: `9px ${mono}`, letterSpacing: '.18em', color: cream(0.65) }}>
        {panel.title}
      </span>
      <span onClick={(e) => e.stopPropagation()}><HelpDot /></span>
      <span style={{ flex: 1 }}/>
      <span style={{
            font: `9px ${mono}`, letterSpacing: '.12em',
            color: filled === panel.table.length ? cream(0.5) : AMBER,
        }}>
        {legacy ? t('soul.from_brief') : `${filled}/${panel.table.length}`}
      </span>
      <span style={{ font: `10px ${mono}`, color: cream(0.4), marginLeft: 10 }}>{'▸'}</span>
    </div>);
}
function SlotDialog({ panel, card, onSave, onClose, }: {
    panel: Panel;
    card: Card;
    onSave: (patch: Record<string, unknown>) => void;
    onClose: () => void;
}) {
    useEscapeLayer(true, onClose);
    const { slots, filled, legacy } = panelState(card, panel);
    const generic = new Set(panel.generic);
    const save = (slot: string, state: 'baseline' | 'giving_more', next: string) => {
        const existing = slots[slot];
        const row = {
            baseline: existing?.baseline ?? '',
            giving_more: existing?.giving_more ?? '',
        };
        row[state] = next;
        onSave({ [panel.column]: { ...slots, [slot]: row } });
    };
    return (<div onClick={onClose} style={{
            position: 'fixed', inset: 0, zIndex: 82, background: 'rgba(6,5,4,.82)',
            display: 'grid', placeItems: 'center', padding: 26,
        }}>
      <div onClick={(e) => e.stopPropagation()} style={{
            width: 'min(1180px, 95vw)', maxHeight: 'calc(100vh - 76px)',
            background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.7)',
            display: 'flex', flexDirection: 'column',
        }}>
        <div style={{
            flex: 'none', display: 'flex', alignItems: 'center', gap: 2,
            padding: '18px 24px 14px', borderBottom: `1px solid ${cream(0.12)}`,
        }}>
          <div style={{ display: 'flex', alignItems: 'center' }}>
            <span style={{ font: `600 9px ${mono}`, letterSpacing: '.26em', color: '#D9C9A8' }}>
              {panel.title}
            </span>
            <HelpDot />
          </div>
          <span style={{ font: `italic 500 20px ${serif}`, color: CREAM, marginLeft: 16 }}>
            {card.name}
          </span>
          <span style={{ flex: 1 }}/>
          <span style={{
            font: `9px ${mono}`, letterSpacing: '.12em',
            color: filled === panel.table.length ? cream(0.5) : AMBER,
        }}>
            {legacy ? t('soul.from_brief') : `${filled}/${panel.table.length}`}
          </span>
          <span onClick={onClose} style={{ cursor: 'pointer', font: `14px ${mono}`, color: cream(0.5), padding: '2px 6px', marginLeft: 14 }}>
            ✕
          </span>
        </div>

        <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: '16px 24px 22px' }}>
          {legacy && (<div style={{
                font: `10px ${mono}`, letterSpacing: '.06em', color: cream(0.5),
                border: `1px solid ${cream(0.14)}`, borderRadius: 4,
                padding: '7px 9px', marginBottom: 14,
            }}>{t('soul.still_using_brief')}</div>)}

          <div style={{ display: 'grid', gridTemplateColumns: '132px 1fr 1fr', gap: '12px 18px', alignItems: 'start' }}>
            <div />
            <div style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.42) }}>{t('soul.at_rest')}</div>
            <div style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.42) }}>{t('soul.giving_more')}</div>

            {panel.table.map(([slot, slotLabel, restHint, moreHint]) => {
            const row = slots[slot] ?? { baseline: '', giving_more: '' };
            const isGeneric = generic.has(slot);
            return (<React.Fragment key={slot}>
                  <div style={{
                    font: `9px ${mono}`, letterSpacing: '.12em', paddingTop: 10,
                    color: isGeneric ? AMBER
                        : row.baseline?.trim() ? cream(0.72) : cream(0.4),
                    textTransform: 'uppercase',
                }}>
                    {slotLabel}
                    
                    {isGeneric && (<div style={{
                        font: `8px ${mono}`, letterSpacing: '.1em',
                        color: AMBER, opacity: 0.75, marginTop: 3,
                    }}>
                        {t('soul.generic')}
                      </div>)}
                  </div>
                  <Cell value={row.baseline ?? ''} placeholder={restHint} onSave={(v) => save(slot, 'baseline', v)}/>
                  <Cell value={row.giving_more ?? ''} placeholder={moreHint} onSave={(v) => save(slot, 'giving_more', v)}/>
                </React.Fragment>);
        })}
          </div>
        </div>
      </div>
    </div>);
}
export function SoulEditor({ card, onSave, open, setOpen, }: {
    card: Card;
    onSave: (patch: Record<string, unknown>) => void;
    open: SoulPanelKey | null;
    setOpen: (key: SoulPanelKey | null) => void;
}) {
    const briefIsTheFallback = (card.brief ?? '').trim().length > 0;
    const panel: Panel = {
        column: 'soul', title: t('soul.title'), table: soulSlots(),
        allowBriefFallback: briefIsTheFallback, generic: card.soul_default_slots ?? [],
    };
    return (<>
      <div style={{ display: 'flex', gap: 12, marginTop: 4 }}>
        <SlotBar panel={panel} card={card} onOpen={() => setOpen(panel.column)}/>
      </div>
      {open && (<SlotDialog panel={panel} card={card} onSave={onSave} onClose={() => setOpen(null)}/>)}
    </>);
}
