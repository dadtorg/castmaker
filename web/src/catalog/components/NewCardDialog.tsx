import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { OTHER, UNSET, buildDraft, draftSeed, buildFlow, customBrief, headline, rosterStats, signature, withPillText, withPills, variationDraft, variationAxes, redraft, VARIATION_KINDS, type VariationKind, type Draft, type DraftKind, type FlowNode, type Locks, type Offered, type RosterStats, type Slot, } from '../rosterStats';
import { useStore } from '../store';
import type { AccentPill, AttributeValue, Axis, Card, CardAxisKey, Vocab } from '../types';
import type { MenuRow } from './ContextMenu';
import { AttributeFields } from './AttributeFields';
import { AMBER, CREAM, INK, cream, ghostBtn, mono, pillOff, pillOn, primaryBtn, sans, serif } from '../ui';
function kindTitle(kind: DraftKind): string {
    if (kind === 'similar')
        return t('newcard.similar');
    if (kind === 'unique')
        return t('newcard.unique');
    return t('newcard.opposite');
}
const PICKER_ROW = 36;
const RECALL = 3;
const label = (size = 8, alpha = 0.38): React.CSSProperties => ({
    font: `${size}px ${mono}`, letterSpacing: '.22em', color: cream(alpha),
});
interface ChipState {
    value: string;
    count: number;
    tint: string | null;
    x: number;
    y: number;
}
function useChip() {
    const box = useRef<HTMLDivElement | null>(null);
    const [chip, setChip] = useState<ChipState | null>(null);
    const show = (event: React.MouseEvent, slot: Slot, tint: string | null = null) => {
        const host = box.current;
        if (!host)
            return;
        const mark = (event.currentTarget as HTMLElement).getBoundingClientRect();
        const frame = host.getBoundingClientRect();
        setChip({
            value: slot.value,
            count: slot.count,
            tint,
            x: mark.left - frame.left + mark.width / 2,
            y: mark.bottom - frame.top + 7,
        });
    };
    return { box, chip, show, hide: () => setChip(null) };
}
function Chip({ chip }: {
    chip: ChipState | null;
}) {
    if (!chip)
        return null;
    return (<div style={{
            position: 'absolute', left: chip.x, top: chip.y, transform: 'translateX(-50%)',
            pointerEvents: 'none', zIndex: 5, whiteSpace: 'nowrap',
            background: '#100D0B', border: `1px solid ${cream(0.22)}`, borderRadius: 6,
            boxShadow: '0 10px 26px rgba(0,0,0,.6)', padding: '6px 10px',
            display: 'flex', alignItems: 'center', gap: 8,
        }}>
      {chip.tint && (<span style={{
                width: 11, height: 11, borderRadius: 99, flex: 'none',
                background: chip.tint, boxShadow: '0 0 0 1px rgba(239,231,219,.28)',
            }}/>)}
      <span style={{ font: `13px ${serif}`, color: CREAM }}>{chip.value}</span>
      <span style={{ font: `8px ${mono}`, letterSpacing: '.16em', color: cream(chip.count ? 0.5 : 0.32) }}>
        {t('newcard.chip_count', { n: chip.count })}
      </span>
    </div>);
}
async function produceOrRemove(cardId: string, body: {
    mode: string;
    and_render: boolean;
}) {
    try {
        await api.post(`/api/cards/${cardId}/produce`, body);
    }
    catch (error) {
        await api.del(`/api/cards/${cardId}`).catch(() => undefined);
        throw error;
    }
}
async function makeVariation(card: Card, draft: Draft): Promise<Card> {
    const created = await api.post<Card>('/api/cards', {
        category: card.category, attributes: {}, name: '', age: card.age, brief: draft.brief, ...draft.fields,
    });
    if (draft.brief.trim() || Object.values(draft.fields).some(Boolean)) {
        await produceOrRemove(created.id, { mode: 'fill_empty', and_render: true });
    }
    return created;
}
export function variationRows(card: Card, vocab: Vocab | null, open: (which: VariationKind) => void): MenuRow[] {
    const config = vocab?.authoring?.roster;
    if (!vocab || !config || !card.age_ok)
        return [];
    return [{ heading: t('menu.variation') },
        ...VARIATION_KINDS.flatMap((which) => {
            const label = variationLabel(which, vocab, config);
            return label ? [{ label, onClick: () => open(which) }] : [];
        })];
}
function variationLabel(which: VariationKind, vocab: Vocab, config: NonNullable<NonNullable<Vocab['authoring']>['roster']>): string {
    if (which === 'lead') {
        const lead = vocab.axes.find((a) => a.key === config.lead_axis);
        return lead ? t('menu.variation_new', { what: lead.label }) : '';
    }
    if (which === 'accessories')
        return (vocab.casting?.accent_pills ?? []).some((p) => !p.axis)
            ? t('menu.variation_accessories') : '';
    return which === 'hair' ? t('menu.variation_hair') : t('menu.variation_face');
}
export function VariationDialog({ card, which, onClose }: {
    card: Card;
    which: VariationKind;
    onClose: () => void;
}) {
    const { cards, vocab, action, flash, refresh } = useStore();
    const config = vocab?.authoring?.roster;
    const [kind, setKind] = useState<VariationKind>(which);
    const [roll, setRoll] = useState(0);
    const [fields, setFields] = useState<Partial<Record<CardAxisKey, string>> | null>(null);
    const [on, setOn] = useState<string[]>([]);
    const [busy, setBusy] = useState(false);
    useEscapeLayer(!busy, onClose);
    const roster = useMemo(() => cards.filter((c) => c.category === card.category), [cards, card.category]);
    const accessories = useMemo(() => (vocab?.casting?.accent_pills ?? []).filter((p) => !p.axis), [vocab]);
    const herPills = useMemo(() => accessories.filter((pill) => pill.text && (card.brief ?? '').includes(pill.text)), [accessories, card.brief]);
    const proposal = useMemo(() => (vocab && config
        ? variationDraft(card, roster, vocab.axes, config, vocab.casting, kind) : null), [card.id, kind, roll, vocab, config]);
    useEffect(() => {
        if (!proposal || !config) {
            setFields(null);
            setOn([]);
            return;
        }
        const own: Partial<Record<CardAxisKey, string>> = {};
        if (roll === 0)
            for (const key of variationAxes(config, kind))
                own[key] = String(card[key] ?? '');
        setFields({ ...proposal.fields, ...own });
        setOn(herPills.map((pill) => pill.key));
    }, [proposal]);
    if (!vocab || !config || !proposal || !fields)
        return null;
    const varied = variationAxes(config, kind);
    const kept = vocab.axes.filter((a) => !varied.includes(a.key) && card[a.key]);
    const optionsFor = (axis: Axis): string[] => {
        const length = fields[config.hair_order.find((k) => k.endsWith('length')) ?? 'hair_length'] ?? '';
        const allowed = axis.key === config.hair_worn_axis ? vocab.casting?.worn_allowed_by_length?.[length]
            : axis.key === 'hair_texture' ? vocab.casting?.texture_allowed_by_length?.[length] : undefined;
        const list = allowed ? axis.options.filter((o) => allowed.includes(o)) : axis.options;
        const now = fields[axis.key];
        return now && !list.includes(now) ? [now, ...list] : list;
    };
    const draft = withPills(redraft(proposal, fields, vocab.axes, vocab.casting), on, accessories, vocab.axes, vocab.casting);
    const create = async () => {
        if (busy)
            return;
        setBusy(true);
        const made = await action(() => makeVariation(card, draft));
        setBusy(false);
        if (made) {
            flash(t('action.queued'));
            void refresh();
            onClose();
        }
    };
    const tab = (k: VariationKind) => {
        const label = variationLabel(k, vocab, config);
        return label ? (<button key={k} type="button" disabled={busy} onClick={() => { setKind(k); setRoll(0); }} style={k === kind ? pillOn : pillOff}>{label}</button>) : null;
    };
    const head: React.CSSProperties = { font: `8.5px ${mono}`, letterSpacing: '.2em', color: cream(0.5) };
    const select: React.CSSProperties = { width: '100%', background: INK, color: CREAM,
        border: `1px solid ${cream(0.2)}`, borderRadius: 6, padding: '7px 8px', font: `13px ${sans}` };
    return createPortal(<div role="dialog" aria-modal="true" aria-label={t('menu.variation')} style={{ position: 'fixed', inset: 0, zIndex: 80, background: 'rgba(0,0,0,.65)',
            display: 'grid', placeItems: 'center' }}>
      <div style={{ width: 'min(560px, 92vw)', background: '#1D1916', padding: 24, borderRadius: 10,
            display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div style={{ font: `italic 500 20px ${serif}`, color: CREAM }}>
          {t('menu.variation')} — {card.name}
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{VARIATION_KINDS.map(tab)}</div>

        {varied.length > 0 && (<div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            {varied.map((key) => vocab.axes.find((a) => a.key === key)).filter(Boolean).map((axis) => (<label key={axis!.key} style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                <span style={head}>{axis!.label}</span>
                <select value={fields[axis!.key] ?? ''} disabled={busy} style={select} onChange={(e) => setFields({ ...fields, [axis!.key]: e.target.value })}>
                  {(axis!.optional || !fields[axis!.key]) && <option value="">—</option>}
                  {optionsFor(axis!).map((o) => <option key={o} value={o}>{o}</option>)}
                </select>
              </label>))}
          </div>)}

        {kind === 'face' && (<div style={{ font: `italic 400 15px ${serif}`, color: cream(0.8) }}>{t('variation.face_note')}</div>)}

        {kind === 'accessories' && (<div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {accessories.map((pill) => (<button key={pill.key} type="button" disabled={busy} onClick={() => setOn(on.includes(pill.key) ? on.filter((k) => k !== pill.key) : [...on, pill.key])} style={on.includes(pill.key) ? pillOn : pillOff}>{pill.label}</button>))}
          </div>)}

        {(kept.length > 0 || (kind !== 'accessories' && herPills.length > 0)) && (<div>
            <div style={head}>{t('variation.kept')}</div>
            <div style={{ font: `13px ${sans}`, color: cream(0.7), marginTop: 5, lineHeight: 1.5 }}>
              {[...kept.map((a) => `${a.label.toLowerCase()} ${String(card[a.key])}`),
                ...(kind === 'accessories' ? [] : herPills.map((pill) => pill.label.toLowerCase()))].join(' · ')}
            </div>
          </div>)}

        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          {varied.length > 0 && (<button type="button" style={ghostBtn} disabled={busy} onClick={() => setRoll((n) => n + 1)}>{t('newcard.reroll')}</button>)}
          <div style={{ flex: 1 }}/>
          <button type="button" style={ghostBtn} disabled={busy} onClick={onClose}>{t('action.cancel')}</button>
          <button type="button" style={primaryBtn} disabled={busy || (kind === 'accessories' && !on.length)} onClick={create}>{t('action.create')}</button>
        </div>
      </div>
    </div>, document.body);
}
export function NewCardDialog(props: {
    onClose: () => void;
    onLaunched: (cardId: string) => void;
}) {
    const { vocab } = useStore();
    return vocab?.authoring?.roster ? <RosterCardDialog {...props}/> : <BriefCardDialog {...props}/>;
}
function BriefCardDialog({ onClose, onLaunched }: {
    onClose: () => void;
    onLaunched: (id: string) => void;
}) {
    const { vocab, cat, action } = useStore();
    const [name, setName] = useState('');
    const [brief, setBrief] = useState('');
    const [age, setAge] = useState<number | null>(null);
    const [attributes, setAttributes] = useState<Record<string, AttributeValue>>({});
    const [busy, setBusy] = useState(false);
    useEscapeLayer(!busy, onClose);
    if (!vocab)
        return null;
    const create = async () => {
        if (busy)
            return;
        setBusy(true);
        const result = await action(async () => {
            const card = await api.post<Card>('/api/cards', { category: cat, name, age, brief, attributes });
            if (brief.trim() && vocab.capabilities?.writer_kinds?.includes('card_fields'))
                await produceOrRemove(card.id, { mode: 'fill_empty', and_render: false });
            return card;
        });
        setBusy(false);
        if (result) {
            onLaunched(result.id);
            onClose();
        }
    };
    return <div role="dialog" aria-modal="true" aria-label={vocab.noun} style={{ position: 'fixed', inset: 0,
            zIndex: 80, background: 'rgba(0,0,0,.65)', display: 'grid', placeItems: 'center' }}>
    <div style={{ width: 'min(480px, 90vw)', background: '#1D1916', padding: 24, borderRadius: 10 }}>
      <label>{t('card.name')}<input value={name} onChange={event => setName(event.target.value)}/></label>
      {vocab.age_options.length > 0 && <label>{vocab.age_label}<select value={age ?? ''} onChange={event => setAge(event.target.value === '' ? null : Number(event.target.value))}>
        <option value="">—</option>{vocab.age_options.map(value => <option key={value} value={value}>{value}</option>)}
      </select></label>}
      <label>{t('card.brief')}<textarea value={brief} onChange={event => setBrief(event.target.value)} style={{ width: '100%', minHeight: 100 }}/></label>
      <AttributeFields schema={vocab.attributes?.card} values={attributes} onChange={setAttributes}/>
      <button onClick={onClose} disabled={busy}>{t('action.cancel')}</button>{' '}
      <button style={primaryBtn} onClick={create} disabled={busy}>{t('action.create')}</button>
    </div>
  </div>;
}
function RosterCardDialog({ onClose, onLaunched, }: {
    onClose: () => void;
    onLaunched: (cardId: string) => void;
}) {
    const { cards, vocab, cat, action } = useStore();
    const [brief, setBrief] = useState('');
    const [attributes, setAttributes] = useState<Record<string, AttributeValue>>({});
    const [busy, setBusy] = useState(false);
    const [chosenAge, setChosenAge] = useState<number | null>(null);
    const span = vocab?.casting?.new_age_range;
    const spanKey = `${cat}:${span?.join('-') ?? ''}:${vocab?.age_options.join(',') ?? ''}`;
    const rolledAge = useMemo(() => {
        const pool = span ? (vocab?.age_options ?? []).filter((a) => a >= span[0] && a <= span[1]) : [];
        return pool.length ? pool[Math.floor(Math.random() * pool.length)] : null;
    }, [spanKey]);
    const [rolls, setRolls] = useState<Record<DraftKind, number>>({ similar: 0, unique: 0, opposite: 0 });
    const [pillsOn, setPillsOn] = useState<Record<string, string[]>>({});
    const [attrPicks, setAttrPicks] = useState<Record<string, Record<string, string>>>({});
    const pickAttr = (slot: string, key: string, option: string) => setAttrPicks((now) => ({ ...now, [slot]: { ...(now[slot] ?? {}), [key]: option } }));
    const togglePill = (slot: string, key: string) => setPillsOn((now) => {
        const held = now[slot] ?? [];
        return { ...now, [slot]: held.includes(key) ? held.filter((k) => k !== key) : [...held, key] };
    });
    const [picked, setPicked] = useState<CardAxisKey[] | null>(null);
    const [locks, setLocks] = useState<Locks>(() => readLocks(cat));
    useEffect(() => { writeLocks(cat, locks); }, [cat, locks]);
    const [selected, setSelected] = useState<string | null>(null);
    useEscapeLayer(true, onClose);
    const axes = vocab?.axes ?? [];
    const stats = useMemo(() => rosterStats(cards, axes), [cards, axes]);
    const taken = useMemo(() => new Set(cards.map((card) => signature(card, axes))), [cards, axes]);
    const columns: CardAxisKey[] = picked ?? (() => {
        const want: CardAxisKey[] = ['look', 'hair_color', 'bust'];
        const have = want.filter((key) => axes.some((axis) => axis.key === key));
        return have.length === 3 ? have : axes.slice(0, 3).map((axis) => axis.key);
    })();
    const offered = useRef<Record<DraftKind, Offered>>({ similar: [], unique: [], opposite: [] });
    const remember = (draft: Draft) => {
        offered.current[draft.kind] =
            [draft.fields, ...offered.current[draft.kind]].slice(0, RECALL);
    };
    const print = `${stats.total}:${stats.combinations}:${axes.length}:${JSON.stringify(vocab?.authoring?.roster)}:${JSON.stringify(vocab?.casting)}`;
    const pins = JSON.stringify(locks);
    const similar = useMemo(() => buildDraft('similar', stats, axes, taken, locks, offered.current.similar, vocab?.authoring?.roster, vocab?.casting, draftSeed(print, pins, 'similar', rolls.similar)), [print, pins, rolls.similar]);
    const unique = useMemo(() => buildDraft('unique', stats, axes, taken, locks, offered.current.unique, vocab?.authoring?.roster, vocab?.casting, draftSeed(print, pins, 'unique', rolls.unique)), [print, pins, rolls.unique]);
    const opposite = useMemo(() => buildDraft('opposite', stats, axes, taken, locks, offered.current.opposite, vocab?.authoring?.roster, vocab?.casting, draftSeed(print, pins, 'opposite', rolls.opposite)), [print, pins, rolls.opposite]);
    const drafts = [similar, unique, opposite];
    useEffect(() => { remember(similar); }, [similar]);
    useEffect(() => { remember(unique); }, [unique]);
    useEffect(() => { remember(opposite); }, [opposite]);
    if (!vocab)
        return null;
    const ageOptions = vocab.age_options;
    const age = chosenAge !== null && ageOptions.includes(chosenAge) ? chosenAge
        : rolledAge != null && ageOptions.includes(rolledAge) ? rolledAge : ageOptions[0] ?? null;
    const create = (fields: Partial<Record<CardAxisKey, string>>, text: string, slot?: string) => {
        if (busy)
            return;
        setBusy(true);
        void action(async () => {
            const created = await api.post<Card>('/api/cards', {
                category: cat,
                attributes: { ...attributes, ...(slot ? resolvePicks(attrPicks[slot] ?? {}, pillSchema) : {}) },
                name: '',
                age,
                brief: text,
                ...fields,
            });
            if (text.trim() || Object.values(fields).some(Boolean)) {
                await produceOrRemove(created.id, {
                    mode: 'fill_empty',
                    and_render: true,
                });
            }
            onLaunched(created.id);
            onClose();
            return created;
        }).finally(() => setBusy(false));
    };
    const looks = vocab.casting?.looks;
    const looksNote = looks && looks.count > 0 ? looks.note ?? '' : '';
    const pills: AccentPill[] = vocab.casting?.accent_pills ?? [];
    const cardSchema = vocab.attributes?.card ?? {};
    const pillSchema = Object.fromEntries(Object.entries(cardSchema)
        .filter(([, d]) => d.writer_fills && d.enum?.length));
    const fieldSchema = Object.fromEntries(Object.entries(cardSchema)
        .filter(([key]) => !(key in pillSchema)));
    const slotPills = (slot: string, on: string[] = []) => <>
    <PillMenus pills={pills} on={on} busy={busy} onToggle={(key) => togglePill(slot, key)}/>
    <AttributePills schema={pillSchema} picks={attrPicks[slot] ?? {}} busy={busy} onPick={(key, option) => pickAttr(slot, key, option)}/>
  </>;
    return (<div style={{
            position: 'fixed', inset: 0, zIndex: 80, background: 'rgba(6,5,4,.8)',
            display: 'grid', placeItems: 'center', padding: '2vh 20px',
        }}>
      <div style={{
            width: 'min(1460px, 97vw)', height: '96vh', overflow: 'hidden',
            background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.72)',
            display: 'flex', flexDirection: 'column',
        }}>
        
        
        {Object.keys(fieldSchema).length > 0 &&
            <div style={{ padding: '0 24px' }}><AttributeFields schema={fieldSchema} values={attributes} onChange={setAttributes}/></div>}
        <div style={{ padding: '16px 24px 20px', display: 'flex', gap: 22, alignItems: 'stretch',
            flex: 1, minHeight: 0 }}>
          <div style={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 13, marginBottom: 9 }}>
              <div style={{ font: `600 9px ${mono}`, letterSpacing: '.26em', color: AMBER }}>
                {t('newcard.roster')}
              </div>
              <div style={{ font: `300 21px ${serif}`, color: CREAM }}>{stats.total}</div>
              <div style={label(7.5, 0.4)}>{vocab.noun_plural.toUpperCase()}</div>
              <div style={{ font: `300 21px ${serif}`, color: CREAM }}>{stats.combinations}</div>
              <div style={label(7.5, 0.4)}>{t('newcard.stat_combos')}</div>
              <div style={{ flex: 1 }}/>
              <div style={{ ...label(7.5, 0.34), letterSpacing: '.13em' }}>{t('newcard.flow_hint')}</div>
            </div>
            {stats.total === 0 ? (<div style={{ padding: '80px 0', textAlign: 'center', font: `italic 400 17px ${serif}`, color: cream(0.45) }}>
                {t('newcard.empty_roster')}
              </div>) : (<FlowBoard cards={cards} axes={axes} picked={columns} setPicked={setPicked} locks={locks} setLocks={setLocks}/>)}
          </div>

          <div style={{ flex: '0 0 330px', display: 'flex', flexDirection: 'column', gap: 10,
            minHeight: 0, overflowY: 'auto', scrollbarWidth: 'thin' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 11, height: PICKER_ROW - 10 }}>
              <div style={{ font: `600 9px ${mono}`, letterSpacing: '.26em', color: AMBER }}>
                {t('newcard.generate')}
              </div>
              <div style={{ flex: 1 }}/>
              <LockRow locks={locks} axes={axes} onClear={() => setLocks({})}/>
              <div onClick={onClose} style={{
            cursor: 'pointer', flex: 'none',
            font: `600 8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.45),
            border: `1px solid ${cream(0.16)}`, borderRadius: 99, padding: '5px 11px',
        }}>{t('action.close')}</div>
            </div>
            
            {looksNote && <div style={label(8, 0.5)}>{looksNote}</div>}
            {ageOptions.length > 0 && (<label style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span style={label(8, 0.5)}>{vocab.age_label}</span>
                <select value={age ?? ''} disabled={busy} onChange={(e) => setChosenAge(Number(e.target.value))} style={{
                background: cream(0.06), border: `1px solid ${cream(0.18)}`, borderRadius: 6,
                color: CREAM, font: `500 11px ${mono}`, padding: '5px 8px',
            }}>
                  {ageOptions.map((option) => (<option key={option} value={option}>{option}</option>))}
                </select>
              </label>)}
            {drafts.map((draft) => {
            const on = pillsOn[draft.kind] ?? [];
            const made = withPills(draft, on, pills, axes, vocab?.casting);
            return (<DraftCard key={draft.kind} draft={made} age={age} axes={axes} busy={busy} picked={selected === draft.kind} onPick={() => setSelected(draft.kind)} onRoll={() => {
                    setRolls((r) => ({ ...r, [draft.kind]: r[draft.kind] + 1 }));
                    setPillsOn((now) => ({ ...now, [draft.kind]: [] }));
                    setAttrPicks((now) => ({ ...now, [draft.kind]: {} }));
                }} onMake={() => create(made.fields, made.brief, draft.kind)} pills={selected === draft.kind ? slotPills(draft.kind, on) : null}/>);
        })}
            <CustomCard brief={brief} setBrief={setBrief} busy={busy} onRun={() => create(lockedFields(stats, locks), withPillText(customBrief(brief, vocab?.authoring?.roster, vocab?.casting), pillsOn.custom ?? [], pills), 'custom')} onSheet={() => create(lockedFields(stats, locks), '', 'custom')} onPick={() => setSelected('custom')} pills={selected === 'custom' ? slotPills('custom', pillsOn.custom ?? []) : null}/>
          </div>
        </div>
      </div>
    </div>);
}
const NODE_W = 10;
const NODE_GAP = 7;
const PAD = 150;
const MAX_NODES = 6;
const MIN_COLS = 2;
const MAX_COLS = 4;
function band(x0: number, y0: number, x1: number, y1: number, h: number) {
    const mid = (x0 + x1) / 2;
    return `M${x0},${y0} C${mid},${y0} ${mid},${y1} ${x1},${y1} `
        + `L${x1},${y1 + h} C${mid},${y1 + h} ${mid},${y0 + h} ${x0},${y0 + h} Z`;
}
function FlowBoard({ cards, axes, picked, setPicked, locks, setLocks, }: {
    cards: Card[];
    axes: Axis[];
    picked: CardAxisKey[];
    setPicked: (next: CardAxisKey[]) => void;
    locks: Locks;
    setLocks: (next: Locks) => void;
}) {
    const plot = useRef<HTMLDivElement | null>(null);
    const [size, setSize] = useState({ w: 880, h: 330 });
    useLayoutEffect(() => {
        const host = plot.current;
        if (!host || typeof ResizeObserver === 'undefined')
            return;
        const measure = () => setSize({ w: host.clientWidth, h: host.clientHeight });
        measure();
        const observer = new ResizeObserver(measure);
        observer.observe(host);
        return () => observer.disconnect();
    }, []);
    const FLOW_H = Math.max(180, size.h);
    const FLOW_W = Math.max(420, size.w);
    const { box, chip, show, hide } = useChip();
    const [litLink, setLitLink] = useState<string | null>(null);
    const flow = useMemo(() => {
        const chosen = picked
            .map((key) => axes.find((axis) => axis.key === key))
            .filter((axis): axis is Axis => !!axis);
        return buildFlow(cards, chosen, MAX_NODES);
    }, [cards, axes, picked]);
    const nodeLabel = (node: FlowNode) => node.id === OTHER ? t('newcard.flow_other')
        : node.id === UNSET ? t('newcard.flow_unset')
            : node.label;
    const cols = flow.columns.length;
    const widest = Math.max(...flow.columns.map((column) => column.nodes.length), 1);
    const unit = Math.max(0.2, (FLOW_H - NODE_GAP * (widest - 1)) / Math.max(1, flow.total));
    const colX = (i: number) => PAD + (i * (FLOW_W - PAD * 2 - NODE_W)) / Math.max(1, cols - 1);
    const layout = flow.columns.map((column) => {
        const stack = column.nodes.reduce((sum, node) => sum + Math.max(3, node.count * unit), 0)
            + NODE_GAP * (column.nodes.length - 1);
        let y = (FLOW_H - stack) / 2;
        return column.nodes.map((node) => {
            const h = Math.max(3, node.count * unit);
            const at = { node, y, h };
            y += h + NODE_GAP;
            return at;
        });
    });
    const find = (ci: number, id: string) => layout[ci]!.find((slot) => slot.node.id === id);
    const toggle = (key: CardAxisKey, bucket: string) => {
        const next = { ...locks };
        if (next[key] === bucket)
            delete next[key];
        else
            next[key] = bucket;
        setLocks(next);
    };
    const onPath = (ci: number, id: string) => {
        const lock = locks[flow.columns[ci]!.key];
        return lock === undefined || lock === id;
    };
    const anyLock = Object.keys(locks).length > 0;
    const used = new Set(picked);
    return (<div ref={box} style={{ position: 'relative', minWidth: 0, minHeight: 0, flex: 1, display: 'flex', flexDirection: 'column' }}>
      
      <div style={{ position: 'relative', height: 30, marginBottom: 6 }}>
        {flow.columns.map((column, i) => (<div key={`${column.key}:${i}`} style={{
                position: 'absolute', left: `${((colX(i) + NODE_W / 2) / FLOW_W) * 100}%`,
                transform: 'translateX(-50%)', display: 'flex', alignItems: 'center', gap: 4,
            }}>
            <select value={column.key} onChange={(event) => {
                const next = [...picked];
                next[i] = event.target.value as CardAxisKey;
                setPicked(next);
            }} style={{
                background: '#161311', border: `1px solid ${cream(0.2)}`, borderRadius: 5,
                color: CREAM, font: `9.5px ${mono}`, letterSpacing: '.1em',
                padding: '5px 7px', maxWidth: 150,
            }}>
              {axes.map((axis) => (<option key={axis.key} value={axis.key} disabled={used.has(axis.key) && axis.key !== column.key}>
                  {axis.label}
                </option>))}
            </select>
            {cols > MIN_COLS && (<div onClick={() => setPicked(picked.filter((_, j) => j !== i))} title={t('newcard.drop_axis')} style={{
                    cursor: 'pointer', font: `10px ${mono}`, color: cream(0.4),
                    border: `1px solid ${cream(0.16)}`, borderRadius: 99,
                    width: 18, height: 18, display: 'grid', placeItems: 'center',
                }}>×</div>)}
          </div>))}
        {cols < MAX_COLS && (<div onClick={() => {
                const spare = axes.find((axis) => !used.has(axis.key));
                if (spare)
                    setPicked([...picked, spare.key]);
            }} title={t('newcard.add_axis')} style={{
                position: 'absolute', right: 0, top: 3, cursor: 'pointer',
                font: `600 8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.5),
                border: `1px dashed ${cream(0.24)}`, borderRadius: 99, padding: '5px 11px',
            }}>{t('newcard.add_axis')}</div>)}
      </div>

      <div ref={plot} style={{ flex: 1, minHeight: 180, overflow: 'hidden' }}>
      <svg width={FLOW_W} height={FLOW_H} style={{ display: 'block' }}>
        
        {flow.links.map((set, li) => {
            const a = li;
            const b = li + 1;
            const sOrder = flow.columns[a]!.nodes.map((node) => node.id);
            const tOrder = flow.columns[b]!.nodes.map((node) => node.id);
            const sOff: Record<string, number> = {};
            const tOff: Record<string, number> = {};
            for (const slot of layout[a]!)
                sOff[slot.node.id]! = slot.y;
            for (const slot of layout[b]!)
                tOff[slot.node.id]! = slot.y;
            const ordered = [...set].sort((x, y) => sOrder.indexOf(x.source) - sOrder.indexOf(y.source)
                || tOrder.indexOf(x.target) - tOrder.indexOf(y.target));
            return ordered.map((link) => {
                const from = find(a, link.source);
                const to = find(b, link.target);
                if (!from || !to)
                    return null;
                const h = Math.max(1.2, link.count * unit);
                const id = `${li}:${link.source}:${link.target}`;
                const y0 = sOff[link.source]!;
                const y1 = tOff[link.target]!;
                sOff[link.source]! += h;
                tOff[link.target]! += h;
                return (<path key={id} d={band(colX(a) + NODE_W, y0, colX(b), y1, h)} fill={AMBER} fillOpacity={onPath(a, link.source) && onPath(b, link.target)
                        ? (litLink === id ? 0.62 : (anyLock ? 0.34 : 0.13))
                        : 0.04} onClick={() => {
                        const next = { ...locks };
                        next[flow.columns[a]!.key] = link.source;
                        next[flow.columns[b]!.key] = link.target;
                        setLocks(next);
                    }} onMouseEnter={(event) => {
                        setLitLink(id);
                        show(event, {
                            value: `${nodeLabel(from.node)} → ${nodeLabel(to.node)}`,
                            count: link.count, group: null,
                        });
                    }} onMouseLeave={() => { setLitLink(null); hide(); }} style={{ cursor: 'pointer', transition: 'fill-opacity .12s ease' }}/>);
            });
        })}

        {flow.columns.map((column, ci) => (<g key={`${column.key}:${ci}`}>
            {layout[ci]!.map(({ node, y, h }) => {
                const last = ci === cols - 1;
                const lx = last ? colX(ci) + NODE_W + 9 : (ci === 0 ? colX(ci) - 9 : colX(ci) + NODE_W + 9);
                const anchor = ci === 0 ? 'end' : 'start';
                const faint = node.id === OTHER || node.id === UNSET;
                const pinned = locks[column.key] === node.id;
                const dim = anyLock && !onPath(ci, node.id);
                return (<g key={node.id}>
                  <rect x={colX(ci) - (pinned ? 2 : 0)} y={y - (pinned ? 2 : 0)} width={NODE_W + (pinned ? 4 : 0)} height={h + (pinned ? 4 : 0)} rx={2} fill={pinned ? AMBER : cream(faint ? 0.22 : (dim ? 0.18 : 0.55))} onClick={() => toggle(column.key, node.id)} onMouseEnter={(event) => show(event, { value: nodeLabel(node), count: node.count, group: null })} onMouseLeave={hide} style={{ cursor: 'pointer' }}/>
                  <text x={lx} y={y + h / 2 + 3} textAnchor={anchor} style={{ font: `11px ${sans}`,
                        fill: pinned ? AMBER : cream(dim ? 0.28 : (faint ? 0.38 : 0.72)) }}>{nodeLabel(node)}</text>
                  {h > 24 && (<text x={lx} y={y + h / 2 + 15} textAnchor={anchor} style={{ font: `9px ${mono}`, fill: cream(0.36) }}>{node.count}</text>)}
                </g>);
            })}
          </g>))}
      </svg>
      </div>
      <Chip chip={chip}/>
    </div>);
}
function DraftCard({ draft, age, axes, busy, onRoll, onMake, pills, picked, onPick, }: {
    draft: Draft;
    age: number | null;
    axes: Axis[];
    busy: boolean;
    onRoll: () => void;
    onMake: () => void;
    pills?: React.ReactNode;
    picked?: boolean;
    onPick?: () => void;
}) {
    const [lit, setLit] = useState(false);
    const bits = headline(draft, age, axes);
    return (<div onClick={busy ? undefined : onPick} onMouseEnter={() => setLit(true)} onMouseLeave={() => setLit(false)} style={{
            position: 'relative', cursor: busy ? 'not-allowed' : 'pointer',
            border: `1px solid ${picked ? AMBER : lit && !busy ? 'rgba(217,164,65,.55)' : cream(0.14)}`,
            borderRadius: 9, padding: '12px 16px 13px',
            background: lit && !busy
                ? 'linear-gradient(155deg, rgba(217,164,65,.17), rgba(239,231,219,.04) 55%)'
                : 'linear-gradient(155deg, rgba(217,164,65,.08), rgba(239,231,219,.02) 55%)',
            transition: 'border-color .15s ease, background .15s ease',
            display: 'flex', flexDirection: 'column', opacity: busy ? 0.55 : 1,
        }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
        <div style={{ font: `600 9px ${mono}`, letterSpacing: '.2em', color: AMBER }}>
          {kindTitle(draft.kind)}
        </div>
        
        {busy && (<div style={{ font: `8px ${mono}`, letterSpacing: '.18em', color: cream(0.55),
                animation: 'catPulse 1.4s infinite' }}>
            {t('action.queued')}
          </div>)}
      </div>

      <div style={{ font: `400 20px/1.26 ${serif}`, color: CREAM, marginTop: 8 }}>
        {bits.map((bit, i) => (<span key={i} style={bit.accent
                ? { fontStyle: 'italic', color: AMBER }
                : undefined}>{bit.text}</span>))}
      </div>

      <div style={{ flex: 1, minHeight: 6 }}/>

      {pills}

      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 9, marginTop: 9 }}>
        <div style={{ ...label(7.5, 0.42), letterSpacing: '.14em', flex: 1 }}>
          {draft.heldGroup
            ? t('newcard.holds_group', { group: draft.heldGroup })
            : draft.swapped
                ? t('newcard.the_difference')
                : draft.novel ? t('newcard.never_held') : t('newcard.closest_free')}
        </div>
        {picked && (<button type="button" disabled={busy} onClick={(event) => {
                event.stopPropagation();
                if (!busy)
                    onMake();
            }} style={{
                ...primaryBtn, font: `600 9px ${mono}`, padding: '7px 13px',
                opacity: busy ? 0.4 : 1, cursor: busy ? 'not-allowed' : 'pointer',
            }}>{t('newcard.render')}</button>)}
      </div>

      
      <div onClick={(event) => {
            event.stopPropagation();
            if (!busy)
                onRoll();
        }} title={t('newcard.reroll')} style={{
            position: 'absolute', top: 10, right: 12, width: 26, height: 26,
            display: 'grid', placeItems: 'center', borderRadius: 99,
            border: `1px solid ${cream(0.18)}`, color: cream(0.45),
            font: `12px ${mono}`, userSelect: 'none',
            cursor: busy ? 'not-allowed' : 'pointer',
        }}>↻</div>
    </div>);
}
function lockedFields(stats: RosterStats, locks: Locks): Partial<Record<CardAxisKey, string>> {
    const out: Partial<Record<CardAxisKey, string>> = {};
    for (const tally of stats.axes) {
        const bucket = locks[tally.key];
        if (bucket === undefined)
            continue;
        if (bucket === UNSET) {
            out[tally.key] = '';
            continue;
        }
        const inside = tally.slots
            .filter((slot) => slot.group === bucket || slot.value === bucket)
            .sort((a, b) => b.count - a.count);
        if (inside.length)
            out[tally.key] = inside[0]!.value;
    }
    return out;
}
function LockRow({ locks, axes, onClear }: {
    locks: Locks;
    axes: Axis[];
    onClear: () => void;
}) {
    const pins = axes
        .filter((axis) => locks[axis.key] !== undefined)
        .map((axis) => {
        const bucket = locks[axis.key]!;
        return bucket === UNSET ? t('newcard.flow_unset') : bucket === OTHER ? t('newcard.flow_other') : bucket;
    });
    if (!pins.length)
        return null;
    return (<div onClick={onClear} title={t('newcard.clear_pins')} style={{
            cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 7,
            border: `1px solid rgba(217,164,65,.5)`, background: 'rgba(217,164,65,.12)',
            borderRadius: 99, padding: '4px 10px', maxWidth: 210,
        }}>
      <span style={{ font: `10px ${sans}`, color: AMBER, overflow: 'hidden',
            textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {pins.join(' · ')}
      </span>
      <span style={{ font: `10px ${mono}`, color: AMBER, flex: 'none' }}>×</span>
    </div>);
}
function CustomCard({ brief, setBrief, busy, onRun, onSheet, pills, onPick, }: {
    brief: string;
    setBrief: (next: string) => void;
    busy: boolean;
    onRun: () => void;
    onSheet: () => void;
    pills?: React.ReactNode;
    onPick?: () => void;
}) {
    return (<div onClick={onPick} style={{
            border: `1px solid ${cream(0.14)}`, borderRadius: 9, padding: '15px 17px 16px',
            background: 'linear-gradient(155deg, rgba(239,231,219,.05), rgba(239,231,219,.02) 55%)',
            display: 'flex', flexDirection: 'column', gap: 10,
        }}>
      <div style={{ font: `600 9px ${mono}`, letterSpacing: '.2em', color: cream(0.7) }}>
        {t('newcard.custom')}
      </div>
      <textarea disabled={busy} value={brief} onChange={(e) => setBrief(e.target.value)} placeholder={t('plate.brief_example')} style={{
            width: '100%', boxSizing: 'border-box', minHeight: 74,
            background: cream(0.05), border: `1px solid ${cream(0.16)}`, borderRadius: 7,
            color: busy ? cream(0.4) : CREAM, font: `italic 400 15px/1.5 ${serif}`,
            padding: '10px 12px', resize: 'vertical',
        }}/>
      {pills}
      <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
        <button type="button" disabled={busy || !brief.trim()} onClick={onRun} style={{
            ...primaryBtn, font: `600 9px ${mono}`, padding: '8px 14px',
            opacity: busy || !brief.trim() ? 0.4 : 1,
            cursor: busy || !brief.trim() ? 'not-allowed' : 'pointer',
        }}>{t('action.write_and_render')}</button>
        <button type="button" disabled={busy} onClick={onSheet} title={t('newcard.advanced_hint')} style={{
            cursor: busy ? 'not-allowed' : 'pointer', background: 'transparent',
            border: `1px solid ${cream(0.2)}`, borderRadius: 99, color: cream(0.55),
            font: `600 8.5px ${mono}`, letterSpacing: '.14em', padding: '8px 12px',
        }}>{t('newcard.advanced')}</button>
      </div>
    </div>);
}
export const RANDOM_PICK = '__random__';
export const WRITER_PICK = '__writer__';
type PillSchema = Record<string, {
    label: string;
    enum?: string[];
    order?: number;
}>;
type PillPicks = Record<string, string>;
interface AttributePillsProps {
    schema: PillSchema;
    picks: PillPicks;
    busy: boolean;
    onPick: (key: string, option: string) => void;
}
export function AttributePills({ schema, picks, busy, onPick }: AttributePillsProps) {
    const rows = Object.entries(schema).sort((a, b) => (a[1].order ?? 0) - (b[1].order ?? 0));
    if (!rows.length)
        return null;
    return (<div onClick={(event) => event.stopPropagation()} style={{ marginTop: 8, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
      {rows.map(([key, def]) => {
            const value = picks[key] ?? WRITER_PICK;
            const chosen = value !== WRITER_PICK;
            return (<label key={key} style={{ flex: '1 1 0', minWidth: 120, display: 'grid', gap: 3 }}>
          <span style={{ font: `600 7px ${mono}`, letterSpacing: '.18em', color: cream(0.4),
                    textTransform: 'uppercase' }}>{def.label}</span>
          <select value={value} disabled={busy} onChange={(event) => onPick(key, event.target.value)} style={{
                    background: cream(0.06), border: `1px solid ${chosen ? AMBER : cream(0.18)}`,
                    borderRadius: 6, color: chosen ? AMBER : CREAM, font: `500 10.5px ${mono}`,
                    padding: '5px 6px', width: '100%',
                }}>
            <option value={WRITER_PICK}>{t('newcard.attr_writer')}</option>
            <option value={RANDOM_PICK}>{t('newcard.attr_random')}</option>
            <option disabled value="—">──────────</option>
            {(def.enum ?? []).map((option) => <option key={option} value={option}>{option}</option>)}
          </select>
        </label>);
        })}
    </div>);
}
export function resolvePicks(picks: PillPicks, schema: PillSchema): PillPicks {
    return Object.fromEntries(Object.keys(schema).map((key) => {
        const value = picks[key] ?? WRITER_PICK;
        const options = schema[key]?.enum ?? [];
        return [key, value === RANDOM_PICK && options.length
                ? options[Math.floor(Math.random() * options.length)] : value];
    }).filter(([, value]) => value && value !== RANDOM_PICK && value !== WRITER_PICK));
}
const PILL_KINDS = ['identity', 'styling'] as const;
export function PillMenus({ pills, on, busy, onToggle }: {
    pills: AccentPill[];
    on: string[];
    busy: boolean;
    onToggle: (key: string) => void;
}) {
    const groups = PILL_KINDS
        .map((kind) => [kind, pills.filter((pill) => pill.kind === kind)] as const)
        .filter(([, list]) => list.length);
    if (!groups.length)
        return null;
    return (<div onClick={(event) => event.stopPropagation()} style={{ marginTop: 8, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
      {groups.map(([kind, list]) => (<PillMenu key={kind} pills={list} on={on} busy={busy} onToggle={onToggle} label={kind === 'identity' ? t('newcard.pills_identity') : t('newcard.pills_styling')}/>))}
    </div>);
}
type MenuBox = {
    left: number;
    width: number;
    top?: number;
    bottom?: number;
    maxHeight: number;
};
function PillMenu({ label, pills, on, busy, onToggle }: {
    label: string;
    pills: AccentPill[];
    on: string[];
    busy: boolean;
    onToggle: (key: string) => void;
}) {
    const button = useRef<HTMLButtonElement>(null);
    const list = useRef<HTMLDivElement>(null);
    const [box, setBox] = useState<MenuBox | null>(null);
    const open = box !== null;
    const close = useCallback(() => setBox(null), []);
    useEscapeLayer(open, close);
    const place = useCallback(() => {
        const rect = button.current?.getBoundingClientRect();
        if (!rect)
            return;
        const below = window.innerHeight - rect.bottom - 12;
        const above = rect.top - 12;
        const down = below >= Math.min(pills.length * 27 + 10, 320) || below >= above;
        setBox({
            left: rect.left, width: Math.max(rect.width, 190),
            ...(down ? { top: rect.bottom + 4 } : { bottom: window.innerHeight - rect.top + 4 }),
            maxHeight: Math.max(120, down ? below : above),
        });
    }, [pills.length]);
    useEffect(() => {
        if (!open)
            return;
        const onDown = (event: MouseEvent) => {
            const target = event.target as Node;
            if (button.current?.contains(target) || list.current?.contains(target))
                return;
            setBox(null);
        };
        const onMove = (event: Event) => {
            if (!list.current?.contains(event.target as Node))
                place();
        };
        document.addEventListener('mousedown', onDown);
        window.addEventListener('scroll', onMove, true);
        window.addEventListener('resize', onMove);
        return () => {
            document.removeEventListener('mousedown', onDown);
            window.removeEventListener('scroll', onMove, true);
            window.removeEventListener('resize', onMove);
        };
    }, [open, place]);
    useEffect(() => {
        if (busy)
            setBox(null);
    }, [busy]);
    const lit = pills.filter((pill) => on.includes(pill.key));
    return (<div style={{ flex: '1 1 0', minWidth: 120, display: 'grid', gap: 3 }}>
      <span style={{ font: `600 7px ${mono}`, letterSpacing: '.18em', color: cream(0.4),
            textTransform: 'uppercase' }}>{label}</span>
      <button ref={button} type="button" disabled={busy} aria-haspopup="true" aria-expanded={open} onClick={() => (open ? close() : place())} title={lit.map((pill) => pill.label).join(', ')} style={{
            background: cream(0.06), border: `1px solid ${lit.length || open ? AMBER : cream(0.18)}`,
            borderRadius: 6, color: lit.length ? AMBER : CREAM, font: `500 10.5px ${mono}`,
            padding: '5px 6px', width: '100%', display: 'flex', alignItems: 'center', gap: 6,
            textAlign: 'left', cursor: busy ? 'not-allowed' : 'pointer',
        }}>
        <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis',
            whiteSpace: 'nowrap' }}>
          {lit.length ? lit.map((pill) => pill.label).join(', ') : t('axis.none')}
        </span>
        <span style={{ color: cream(0.45), fontSize: 9 }}>▾</span>
      </button>
      {box && createPortal(<div ref={list} role="menu" style={{
                position: 'fixed', zIndex: 120, left: box.left, width: box.width,
                top: box.top, bottom: box.bottom, maxHeight: box.maxHeight, overflowY: 'auto',
                background: '#15120F', border: `1px solid ${cream(0.22)}`, borderRadius: 8,
                boxShadow: '0 26px 70px rgba(0,0,0,.75)', padding: 4,
                display: 'flex', flexDirection: 'column', gap: 1,
            }}>
          {pills.map((pill) => {
                const picked = on.includes(pill.key);
                return (<button key={pill.key} type="button" role="menuitemcheckbox" aria-checked={picked} title={pill.text} onClick={() => onToggle(pill.key)} style={{
                        display: 'flex', alignItems: 'center', gap: 8, padding: '5px 8px',
                        borderRadius: 5, border: 'none', textAlign: 'left', cursor: 'pointer',
                        background: picked ? 'rgba(217,164,65,.14)' : 'transparent',
                        color: picked ? AMBER : cream(0.75), font: `500 10.5px ${mono}`,
                    }}>
                <span style={{
                        width: 12, height: 12, flex: 'none', borderRadius: 3, display: 'grid',
                        placeItems: 'center', font: `700 9px ${mono}`, color: '#15120F',
                        border: `1px solid ${picked ? AMBER : cream(0.35)}`,
                        background: picked ? AMBER : 'transparent',
                    }}>{picked ? '✓' : ''}</span>
                {pill.label}
              </button>);
            })}
        </div>, document.body)}
    </div>);
}
const LOCKS_KEY = 'castden.newcard_locks';
function readLocks(cat: string): Locks {
    try {
        const raw = localStorage.getItem(`${LOCKS_KEY}.${cat}`);
        const parsed = raw ? JSON.parse(raw) : {};
        return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed as Locks : {};
    }
    catch {
        return {};
    }
}
function writeLocks(cat: string, locks: Locks): void {
    try {
        if (Object.keys(locks).length)
            localStorage.setItem(`${LOCKS_KEY}.${cat}`, JSON.stringify(locks));
        else
            localStorage.removeItem(`${LOCKS_KEY}.${cat}`);
    }
    catch {
    }
}
