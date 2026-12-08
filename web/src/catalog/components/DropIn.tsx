import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { copyText } from '../clipboard';
import { ApiError, api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { AMBER, CREAM, cream, ghostBtn, mono, primaryBtn, sans, serif } from '../ui';
import { ActionBtn, SectionLabel } from './bits';
import { Frame } from './plate';
import { CreateFromDialog, type Created, type Swap } from './CreateFromDialog';
import type { Card, DropInExport, DropInPreview, Scene } from '../types';
import { isThemeZip, takeThemeZip } from './ThemesPanel';
const OVERLAY: React.CSSProperties = {
    position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(6,5,4,.78)',
    display: 'grid', placeItems: 'center', padding: 24,
};
const SHEET: React.CSSProperties = {
    width: 'min(720px, 94vw)', maxHeight: 'calc(100vh - 48px)', overflowY: 'auto',
    background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
    boxShadow: '0 40px 110px rgba(0,0,0,.7)', padding: '22px 24px 20px',
    display: 'flex', flexDirection: 'column', gap: 15, boxSizing: 'border-box',
};
function Header({ kicker, title, onClose }: {
    kicker: string;
    title: string;
    onClose: () => void;
}) {
    return (<div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
      <div>
        <div style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.4) }}>{kicker}</div>
        <div style={{ font: `500 22px ${serif}`, marginTop: 6, color: CREAM }}>{title}</div>
      </div>
      <div onClick={onClose} style={{ cursor: 'pointer', font: `14px ${mono}`, color: cream(0.5), padding: '2px 6px' }}>
        ✕
      </div>
    </div>);
}
function Line({ label, value }: {
    label: string;
    value: React.ReactNode;
}) {
    return (<div style={{ display: 'flex', gap: 12, alignItems: 'baseline' }}>
      <div style={{ font: `8px ${mono}`, letterSpacing: '.2em', color: cream(0.35), minWidth: 92 }}>
        {label}
      </div>
      <div style={{ font: `13px ${sans}`, color: CREAM }}>{value}</div>
    </div>);
}
function WearerGrid({ wearers, chosen, onChange, }: {
    wearers: {
        id: string;
        name: string;
        age_ok: boolean;
    }[];
    chosen: string[];
    onChange: (ids: string[]) => void;
}) {
    const { cards } = useStore();
    const faces = useMemo(() => new Map(cards.map((c) => [c.id, c.current_render?.file_path ?? null])), [cards]);
    const all = wearers.length > 0 && wearers.every((w) => chosen.includes(w.id));
    const toggle = (id: string) => onChange(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id]);
    const [peek, setPeek] = useState<{
        id: string;
        x: number;
        y: number;
    } | null>(null);
    const PW = 300;
    const PH = 400;
    const peekSrc = peek ? faces.get(peek.id) : null;
    const peekName = peek ? wearers.find((w) => w.id === peek.id)?.name ?? '' : '';
    return (<div>
      {peek && createPortal(<div style={{
                position: 'fixed', zIndex: 10000, pointerEvents: 'none',
                left: peek.x + 24 + PW > window.innerWidth ? peek.x - 24 - PW : peek.x + 24,
                top: Math.max(12, Math.min(peek.y - PH / 2, window.innerHeight - PH - 40)),
                width: PW, background: '#1D1916', borderRadius: 8, padding: 6,
                boxShadow: '0 24px 70px rgba(0,0,0,.7)', border: `1px solid ${cream(0.2)}`,
            }}>
          <Frame src={peekSrc} seed={peek.id + peekName} alt={peekName} tier="tile" radius={5} eager style={{ width: '100%', height: PH }}/>
          <div style={{ font: `600 13px ${sans}`, color: CREAM, padding: '7px 4px 2px' }}>{peekName}</div>
        </div>, document.body)}
      <div onClick={() => onChange(all ? [] : [...chosen, ...wearers.map((w) => w.id).filter((id) => !chosen.includes(id))])} style={{
            display: 'inline-block', cursor: 'pointer', marginBottom: 10, padding: '5px 12px', borderRadius: 99,
            border: `1px solid ${all ? CREAM : cream(0.3)}`, background: all ? CREAM : 'transparent',
            color: all ? '#161311' : CREAM, font: `600 12px ${sans}`,
        }}>
        {all ? '✓ ' : ''}{t('dropin.wearer_all', { count: wearers.length })}
      </div>
      <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(96px, 1fr))', gap: 10,
            maxHeight: 420, overflowY: 'auto', paddingRight: 4,
        }}>
        {wearers.map((w) => {
            const on = chosen.includes(w.id);
            return (<div key={w.id} onClick={() => toggle(w.id)} onMouseMove={(e) => setPeek({ id: w.id, x: e.clientX, y: e.clientY })} onMouseLeave={() => setPeek(null)} style={{ cursor: 'pointer', opacity: on ? 1 : 0.3, transition: 'opacity .12s' }}>
              <Frame src={faces.get(w.id)} seed={w.id + w.name} alt={w.name} tier="wall" radius={6} style={{ width: '100%', aspectRatio: '3 / 4' }}/>
              <div style={{
                    font: `${on ? 600 : 400} 12px/1.3 ${sans}`, color: CREAM, marginTop: 5,
                    whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                }}>
                {w.name || t('wall.unnamed')}
              </div>
              {!w.age_ok && <div style={{ font: `700 10px ${sans}`, color: AMBER }}>{t('dropin.held')}</div>}
            </div>);
        })}
      </div>
    </div>);
}
function Tick({ on, label, note, onToggle, disabled = false, }: {
    on: boolean;
    label: string;
    note?: string;
    onToggle: () => void;
    disabled?: boolean;
}) {
    return (<div onClick={disabled ? undefined : onToggle} style={{
            display: 'flex', gap: 10, alignItems: 'flex-start',
            cursor: disabled ? 'not-allowed' : 'pointer', opacity: disabled ? 0.4 : 1,
            padding: '7px 0',
        }}>
      <div style={{
            width: 13, height: 13, flex: 'none', marginTop: 2, borderRadius: 3,
            border: `1px solid ${on ? CREAM : cream(0.3)}`,
            background: on ? CREAM : 'transparent',
            color: '#161311', font: `9px ${mono}`, textAlign: 'center', lineHeight: '12px',
        }}>
        {on ? '✓' : ''}
      </div>
      <div>
        <div style={{ font: `600 9.5px ${mono}`, letterSpacing: '.14em', color: on ? CREAM : cream(0.55) }}>
          {label}
        </div>
        {note && (<div style={{ font: `11px ${sans}`, color: cream(0.4), marginTop: 3 }}>{note}</div>)}
      </div>
    </div>);
}
type Applied = {
    cascade: string;
    destination?: {
        kind: string;
        id: string;
    } | null;
    created?: {
        card_id: string | null;
        outfit_ids: string[];
        scene_id: string | null;
    };
    next?: 'duplicate' | null;
};
function deriveDestination(created: Applied['created'], preview: DropInPreview | null): {
    kind: string;
    id: string;
} | null {
    if (!created)
        return null;
    if (created.scene_id)
        return { kind: 'scene', id: created.scene_id };
    if (created.card_id)
        return { kind: 'card', id: created.card_id };
    const wearer = preview?.creates.wearer;
    if (created.outfit_ids.length && wearer)
        return { kind: 'card', id: wearer.id };
    return null;
}
const RENDER_NOTE: Record<string, string> = {
    duplicate_next: 'dropin.duplicate_next',
    set_needs_cast: 'dropin.set_needs_cast',
    set_ready: 'dropin.set_ready',
    held: 'dropin.render_held',
    no_prompt: 'dropin.render_no_prompt',
    nothing_to_be_of: 'dropin.render_nothing_to_be_of',
    starts: 'dropin.render_starts',
};
function renderNote(preview: DropInPreview): string {
    const key = RENDER_NOTE[preview.render?.code ?? ''];
    return key ? t(key) : '';
}
type Seat = {
    cardId: string;
    outfitId: string | null;
};
function usePageSubject(): Seat | null {
    const { page, openCardId, writer } = useStore();
    if (writer?.outfitId)
        return { cardId: writer.cardId, outfitId: writer.outfitId };
    if (page === 'cards' && openCardId)
        return { cardId: openCardId, outfitId: null };
    return null;
}
type Pending = {
    text: string;
    category: string;
    preview: DropInPreview;
};
function pendingScene(pending: Pending): Scene {
    const scene = pending.preview.creates.scene!;
    const cloth = pending.preview.creates.cloth?.[0]?.name ?? null;
    return {
        id: '', title: scene.title, category: pending.category, aspect_ratio: scene.aspect_ratio,
        archived: false, image_count: scene.shots ?? scene.shots_in_file ?? 0, locations: [],
        cast: (scene.cast ?? []).map((member) => ({
            card_id: `${member.carried ? 'file' : 'part'}:${member.position}`,
            card_name: member.name,
            outfit_id: null,
            outfit_name: member.carried ? cloth : null,
            outfit_render: null,
        })),
    } as unknown as Scene;
}
async function importAndDuplicate(pending: Pending, body: Record<string, unknown>, swaps: Swap[]): Promise<Created> {
    const picks: Record<string, string> = {};
    for (const swap of swaps) {
        if (swap.from_card_id.startsWith('part:'))
            picks[swap.from_card_id.slice(5)] = swap.card_id;
    }
    const applied = await api.post<Applied>('/api/dropins/apply', {
        text: pending.text.trim(), category: pending.category, wearer_id: null, and_render: false,
        cast_picks: picks, bring_shots: true, only_cloth: false,
    });
    const sceneId = applied.created?.scene_id;
    if (!sceneId)
        throw new Error(applied.cascade || t('dropin.nothing'));
    const carried = applied.created?.card_id ?? null;
    const recast: Swap[] = [];
    for (const swap of swaps) {
        if (swap.from_card_id.startsWith('part:')) {
            recast.push({ from_card_id: swap.card_id, card_id: swap.card_id, outfit_id: swap.outfit_id });
        }
        else if (carried && !swap.card_id.startsWith('file:')) {
            recast.push({ from_card_id: carried, card_id: swap.card_id, outfit_id: swap.outfit_id });
        }
    }
    const created = await api.post<Created>(`/api/scenes/${sceneId}/duplicate`, {
        ...body, recast, rewrite: Boolean(recast.length) || Boolean(body.rewrite),
    });
    await api.del(`/api/scenes/${sceneId}`);
    return created;
}
const carriesFile = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files');
export function DropInButton() {
    const { flash, navigate, action, setPage } = useStore();
    const [duplicateOf, setDuplicateOf] = useState<Scene | null>(null);
    const here = usePageSubject();
    const [seat, setSeat] = useState<Seat | null>(null);
    const [carried, setCarried] = useState<string | null>(null);
    const [pending, setPending] = useState<Pending | null>(null);
    const openDuplicate = useCallback(async (sceneId: string, carriedCardId: string | null) => {
        setSeat(here);
        setCarried(carriedCardId);
        const scene = await action(() => api.get<Scene>(`/api/scenes/${sceneId}`));
        if (scene)
            setDuplicateOf(scene);
    }, [action, here]);
    const [open, setOpen] = useState(false);
    const [dropped, setDropped] = useState({ text: '', n: 0 });
    const [dragging, setDragging] = useState(false);
    useEffect(() => {
        let depth = 0;
        const enter = (e: DragEvent) => {
            if (!carriesFile(e))
                return;
            depth += 1;
            setDragging(true);
        };
        const leave = (e: DragEvent) => {
            if (!carriesFile(e))
                return;
            depth = Math.max(0, depth - 1);
            if (depth === 0)
                setDragging(false);
        };
        const over = (e: DragEvent) => {
            if (!carriesFile(e) || e.defaultPrevented)
                return;
            e.preventDefault();
            if (e.dataTransfer)
                e.dataTransfer.dropEffect = 'copy';
        };
        const drop = (e: DragEvent) => {
            if (!carriesFile(e))
                return;
            depth = 0;
            setDragging(false);
            if (e.defaultPrevented)
                return;
            e.preventDefault();
            const file = e.dataTransfer?.files?.[0];
            if (!file)
                return;
            if (isThemeZip(file)) {
                setPage('settings');
                takeThemeZip(file);
                return;
            }
            if (!/\.(json|txt)$/i.test(file.name)) {
                flash(t('dropin.nothing'));
                return;
            }
            void file.text().then((text) => {
                setDropped((current) => ({ text, n: current.n + 1 }));
                setOpen(true);
            });
        };
        window.addEventListener('dragenter', enter);
        window.addEventListener('dragleave', leave);
        window.addEventListener('dragover', over);
        window.addEventListener('drop', drop);
        return () => {
            window.removeEventListener('dragenter', enter);
            window.removeEventListener('dragleave', leave);
            window.removeEventListener('dragover', over);
            window.removeEventListener('drop', drop);
        };
    }, [flash, setPage]);
    return (<>
      {dragging && !open && (<div style={{
                position: 'fixed', inset: 0, zIndex: 95, pointerEvents: 'none',
                background: 'rgba(8,6,5,.72)', display: 'grid', placeItems: 'center',
            }}>
          <div style={{
                border: `1px dashed ${CREAM}`, borderRadius: 12, padding: '30px 44px',
                textAlign: 'center', background: 'rgba(29,25,22,.9)',
            }}>
            <div style={{ font: `600 9px ${mono}`, letterSpacing: '.26em', color: '#D9C9A8' }}>
              {t('dropin.kicker')}
            </div>
            <div style={{ font: `500 22px ${serif}`, color: CREAM, marginTop: 6 }}>
              {t('dropin.title')}
            </div>
          </div>
        </div>)}
      <div onClick={() => setOpen(true)} title={t('dropin.button_title')} style={{
            cursor: 'pointer', font: `600 9px ${mono}`, letterSpacing: '.18em',
            color: cream(0.62), border: `1px solid ${cream(0.22)}`, borderRadius: 99,
            padding: '5px 13px', marginRight: 14, whiteSpace: 'nowrap',
        }}>
        {t('dropin.drop')}
      </div>
      {pending && (<CreateFromDialog scene={pendingScene(pending)} initialMode="duplicate" submit={(body, swaps) => importAndDuplicate(pending, body, swaps)} onClose={() => setPending(null)} onCreated={(created: Created) => {
                setPending(null);
                flash(created.held
                    ? t('createfrom.done_held', { n: created.copied ?? 0 })
                    : created.queued
                        ? t('createfrom.done_queued', { n: created.queued })
                        : t('createfrom.done_idle', { n: created.copied ?? 0 }));
                navigate({ page: 'scenes', openCardId: null, setViewId: created.id, sceneDrawerId: null }, t('dropin.title'));
            }}/>)}
      {duplicateOf && (<CreateFromDialog scene={duplicateOf} initialMode="duplicate" seat={seat} foreign={duplicateOf.cast.map((m) => m.card_id).filter((id) => id !== carried)} onClose={() => {
                const source = duplicateOf;
                setDuplicateOf(null);
                navigate({ page: 'scenes', openCardId: null, setViewId: source.id, sceneDrawerId: null }, t('dropin.title'));
            }} onCreated={(created: Created, kind) => {
                const source = duplicateOf;
                setDuplicateOf(null);
                void action(() => api.del(`/api/scenes/${source.id}`));
                const copied = created.copied ?? 0;
                flash(kind === 'new'
                    ? t('gallery.duplicated')
                    : created.held
                        ? t('createfrom.done_held', { n: copied })
                        : created.queued
                            ? t('createfrom.done_queued', { n: created.queued })
                            : t('createfrom.done_idle', { n: copied }));
                navigate(kind === 'new'
                    ? { page: 'scenes', openCardId: null, setViewId: null, sceneDrawerId: created.id }
                    : { page: 'scenes', openCardId: null, setViewId: created.id, sceneDrawerId: null }, t('dropin.title'));
            }}/>)}
      {open && <DropInPanel key={dropped.n} initialText={dropped.text} onDuplicate={(sceneId, carriedCardId) => void openDuplicate(sceneId, carriedCardId)} onPending={setPending} onClose={() => {
                setOpen(false);
                setDropped((current) => ({ text: '', n: current.n }));
            }}/>}
    </>);
}
function DropInPanel({ onClose, onDuplicate, onPending, initialText = '', }: {
    onClose: () => void;
    onDuplicate: (sceneId: string, carriedCardId: string | null) => void;
    onPending: (pending: Pending) => void;
    initialText?: string;
}) {
    const store = useStore();
    const [text, setText] = useState(initialText);
    const [picks, setPicks] = useState<Record<string, string>>({});
    const [bringShots, setBringShots] = useState(true);
    const [onlyCloth, setOnlyCloth] = useState(false);
    const [preview, setPreview] = useState<DropInPreview | null>(null);
    const [reading, setReading] = useState(false);
    const [wearerIds, setWearerIds] = useState<string[]>([]);
    const [andRender, setAndRender] = useState(false);
    const [over, setOver] = useState(false);
    const seq = useRef(0);
    useEffect(() => {
        const body = text.trim();
        if (!body) {
            setPreview(null);
            return;
        }
        const mine = ++seq.current;
        setReading(true);
        const timer = window.setTimeout(() => {
            api
                .post<DropInPreview>('/api/dropins/read', {
                text: body, category: store.cat, wearer_id: wearerIds[0] ?? null, wearer_ids: wearerIds,
                cast_picks: picks, bring_shots: bringShots, only_cloth: onlyCloth,
            })
                .then((answer) => {
                if (seq.current === mine)
                    setPreview(answer);
            })
                .catch(() => {
                if (seq.current === mine)
                    setPreview(null);
            })
                .finally(() => {
                if (seq.current === mine)
                    setReading(false);
            });
        }, 180);
        return () => window.clearTimeout(timer);
    }, [text, store.cat, wearerIds, picks, bringShots, onlyCloth]);
    const offered = useRef(false);
    const offeredOnly = useRef(false);
    useEffect(() => {
        offered.current = false;
        offeredOnly.current = false;
    }, [text]);
    const here = usePageSubject();
    const offeredCast = useRef(false);
    useEffect(() => {
        offeredCast.current = false;
    }, [text]);
    useEffect(() => {
        if (offeredCast.current || !bringShots)
            return;
        const cast = preview?.creates.scene?.cast;
        if (!cast)
            return;
        offeredCast.current = true;
        if (!here || !(preview?.players ?? []).some((p) => p.id === here.cardId))
            return;
        const open = cast.find((m) => !m.carried && !picks[String(m.position)]);
        if (!open)
            return;
        setPicks((current) => ({ ...current, [String(open.position)]: here.cardId }));
    }, [preview, bringShots, here, picks]);
    useEffect(() => {
        if (offeredOnly.current || !preview?.only_cloth)
            return;
        offeredOnly.current = true;
        if (store.openCardId)
            setOnlyCloth(true);
    }, [preview, store.openCardId]);
    useEffect(() => {
        if (offered.current || wearerIds.length)
            return;
        const wearers = preview?.wearers;
        if (!wearers)
            return;
        offered.current = true;
        const open = store.openCardId;
        if (!open)
            return;
        if (!wearers.some((w) => w.id === open))
            return;
        setWearerIds([open]);
    }, [preview, wearerIds, store.openCardId]);
    const takeFile = useCallback(async (file: File) => {
        setText(await file.text());
    }, []);
    const land = (result: Applied) => {
        const to = result.destination !== undefined
            ? result.destination
            : deriveDestination(result.created, preview);
        if (!to)
            return;
        if (to.kind === 'scene') {
            store.navigate({ page: 'scenes', openCardId: null, setViewId: to.id, sceneDrawerId: null }, t('dropin.title'));
        }
        else if (to.kind === 'card') {
            store.navigate({ page: 'cards', openCardId: to.id, setViewId: null, sceneDrawerId: null }, t('dropin.title'));
        }
    };
    const apply = async () => {
        const result = await store.action(() => api.post<Applied>('/api/dropins/apply', {
            text: text.trim(), category: store.cat,
            wearer_id: wearerIds[0] ?? null, wearer_ids: wearerIds, and_render: andRender,
            cast_picks: picks, bring_shots: bringShots, only_cloth: onlyCloth,
        }));
        if (result?.next === 'duplicate' && result.created?.scene_id) {
            onClose();
            onDuplicate(result.created.scene_id, result.created.card_id);
            return;
        }
        if (result) {
            store.flash(result.cascade);
            onClose();
            land(result);
        }
    };
    const continued = useRef(false);
    useEffect(() => {
        continued.current = false;
    }, [text]);
    useEffect(() => {
        if (continued.current || reading || !preview?.ready || preview.next !== 'duplicate')
            return;
        continued.current = true;
        void apply();
    }, [preview, reading]);
    useEffect(() => {
        if (continued.current || reading || !preview?.usable || preview.refusal || !bringShots)
            return;
        const cast = preview.creates.scene?.cast ?? [];
        if (!preview.players || !cast.some((m) => !m.carried && !picks[String(m.position)]))
            return;
        if (here && preview.players.some((p) => p.id === here.cardId))
            return;
        continued.current = true;
        onClose();
        onPending({ text, category: store.cat, preview });
    }, [preview, reading]);
    const creates = preview?.creates;
    const ready = Boolean(preview?.ready);
    return (<div style={OVERLAY} onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            const file = e.dataTransfer.files?.[0];
            if (file)
                void takeFile(file);
        }} style={{ ...SHEET, borderColor: over ? CREAM : cream(0.16) }}>
        <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: -8 }}>
          <div onClick={onClose} style={{ cursor: 'pointer', font: `14px ${mono}`, color: cream(0.5), padding: '2px 6px' }}>
            ✕
          </div>
        </div>

        <textarea autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={t('dropin.paste_placeholder')} spellCheck={false} style={{
            width: '100%', boxSizing: 'border-box', minHeight: 96,
            background: over ? cream(0.09) : cream(0.04),
            border: `1px dashed ${over ? CREAM : cream(0.22)}`,
            borderRadius: 6, color: CREAM, font: `11px/1.5 ${mono}`,
            padding: '12px 14px', resize: 'vertical',
        }}/>

        {reading && !preview && (<div style={{ font: `9px ${mono}`, letterSpacing: '.16em', color: cream(0.4) }}>
            {t('dropin.reading')}
          </div>)}

        {preview && !preview.usable && (<div style={{ font: `12px ${sans}`, color: AMBER }}>{t('dropin.nothing')}</div>)}

        {preview?.usable && (<>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
              {creates?.model && (<Line label={t('dropin.model')} value={<>
                      {creates.model.name || t('wall.unnamed')}
                      {creates.model.age !== null && <> · {creates.model.age}</>}
                      {creates.model.has_prompt && <> · {t('dropin.carries_prompt')}</>}
                      {creates.model.held && (<span style={{ color: AMBER }}> · {t('dropin.held')}</span>)}
                    </>}/>)}
              {creates?.cloth && (<Line label={t('dropin.cloth')} value={creates.cloth.map((c) => c.name || t('wall.unnamed')).join(' · ')}/>)}
              {creates?.wearer && <Line label={t('dropin.worn_by')} value={creates.wearer.name}/>}
              {creates?.scene && (<Line label={t('dropin.scene')} value={<>
                      {creates.scene.title} · {t('dropin.beats', { count: creates.scene.target_count })}
                      {' · '}
                      {creates.scene.aspect_ratio}
                    </>}/>)}
            </div>

            
            <div style={{
                font: `11.5px/1.6 ${sans}`,
                color: preview.calls_writer ? AMBER : cream(0.55),
                borderLeft: `2px solid ${preview.calls_writer ? AMBER : cream(0.2)}`,
                paddingLeft: 11,
            }}>
              {preview.notes.map((note, i) => (<div key={i}>{note}</div>))}
            </div>

            {preview.damaged && (<div style={{ font: `11.5px ${sans}`, color: AMBER }}>{t('dropin.damaged')}</div>)}

            {creates?.scene?.shots_in_file ? (<div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <Line label={t('dropin.shots_label')} value={creates.scene.shots
                    ? t('dropin.shots_arrive', { count: creates.scene.shots })
                    : t('dropin.shots_left', { count: creates.scene.shots_in_file })}/>
                <Tick on={bringShots} label={t('dropin.bring_shots')} note={t('dropin.bring_shots_note')} onToggle={() => setBringShots((v) => !v)}/>
                {bringShots && (creates.scene.cast ?? []).length > 0 && (<div>
                    <SectionLabel>{t('dropin.cast_label')}</SectionLabel>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {(creates.scene.cast ?? []).map((member) => member.carried ? (<Line key={member.position} label={member.name || t('wall.unnamed')} value={t('dropin.carried')}/>) : (<div key={member.position}>
                          <div style={{ font: `11px ${sans}`, color: cream(0.6), marginBottom: 4 }}>
                            {t('dropin.plays', { name: member.name || t('wall.unnamed') })}
                          </div>
                          <select value={picks[String(member.position)] ?? ''} onChange={(e) => {
                            const chosen = e.target.value;
                            setPicks((current) => {
                                const next = { ...current };
                                if (chosen)
                                    next[String(member.position)] = chosen;
                                else
                                    delete next[String(member.position)];
                                return next;
                            });
                        }} style={{
                            width: '100%', boxSizing: 'border-box', background: cream(0.05),
                            border: `1px solid ${cream(0.18)}`, borderRadius: 5, color: CREAM,
                            font: `12px ${sans}`, padding: '8px 10px',
                        }}>
                            <option value="" style={{ background: '#1D1916' }}>
                              {t('dropin.player_pick')}
                            </option>
                            {(preview.players ?? []).map((player) => (<option key={player.id} value={player.id} style={{ background: '#1D1916' }}>
                                {player.name || t('wall.unnamed')}
                              </option>))}
                          </select>
                        </div>))}
                    </div>
                  </div>)}
                {bringShots && (creates.scene.labels_created ?? []).length > 0 && (<div style={{ font: `11px/1.6 ${sans}`, color: cream(0.5) }}>
                    {t('dropin.labels_created', { names: (creates.scene.labels_created ?? []).join(', ') })}
                  </div>)}
              </div>) : null}

            {preview.only_cloth && (<Tick on={onlyCloth} label={t('dropin.only_cloth', { name: preview.only_cloth.model || t('wall.unnamed') })} note={t('dropin.only_cloth_note')} onToggle={() => setOnlyCloth((v) => !v)}/>)}

            {preview.wearers && (<div>
                <SectionLabel>{t('dropin.wearer')}</SectionLabel>
                <WearerGrid wearers={preview.wearers} chosen={wearerIds} onChange={setWearerIds}/>
                {creates?.looks_total ? (<div style={{ font: `11px/1.6 ${sans}`, color: AMBER, fontWeight: 600, marginTop: 6 }}>
                    {t('dropin.looks_total', { count: creates.looks_total })}
                  </div>) : null}
              </div>)}

            
            {ready && (<div>
                
                {preview.calls_writer && preview.render?.offer && (<Tick on={andRender} label={t('dropin.and_render')} note={t('dropin.and_render_note')} onToggle={() => setAndRender((v) => !v)}/>)}
                <div style={{ font: `11px/1.6 ${sans}`, color: cream(0.4) }}>
                  {renderNote(preview)}
                </div>
              </div>)}

            
            {(preview.refusal || (preview.blocked && !(preview.wearers && wearerIds.length === 0))) && (<div style={{
                    border: `1px solid rgba(217,164,65,.45)`, background: 'rgba(217,164,65,.1)',
                    borderRadius: 6, padding: '11px 14px', font: `11.5px/1.6 ${sans}`, color: AMBER,
                }}>
                {preview.refusal || preview.blocked}
              </div>)}
          </>)}

        <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 4 }}>
          <button type="button" onClick={onClose} style={ghostBtn}>
            {t('action.cancel')}
          </button>
          <ActionBtn onRun={apply} disabled={!ready} style={{ ...primaryBtn, ...(ready ? null : { background: cream(0.08), color: cream(0.3) }) }}>
            {t('dropin.confirm')}
          </ActionBtn>
        </div>
      </div>
    </div>);
}
export type OutContext = {
    kind: 'card';
    cardId: string;
    outfitId?: string;
} | {
    kind: 'scene';
    sceneId: string;
};
export function DropOutCTA({ context, style }: {
    context: OutContext;
    style?: React.CSSProperties;
}) {
    const [open, setOpen] = useState(false);
    return (<>
      <div onClick={() => setOpen(true)} title={t('dropin.out_button_title')} style={{
            ...ghostBtn, flex: 'none', whiteSpace: 'nowrap', textTransform: 'uppercase',
            display: 'inline-flex', alignItems: 'center', gap: 6, ...style,
        }}>
        ⇱ {t('dropin.out_title')}
      </div>
      
      {open && createPortal(<DropOutPanel context={context} onClose={() => setOpen(false)}/>, document.body)}
    </>);
}
function DropOutPanel({ context, onClose }: {
    context: OutContext;
    onClose: () => void;
}) {
    const store = useStore();
    const [card, setCard] = useState<Card | null>(null);
    const [scene, setScene] = useState<Scene | null>(null);
    const [withModel, setWithModel] = useState(context.kind === 'card');
    const [outfitIds, setOutfitIds] = useState<string[]>(context.kind === 'card' && context.outfitId ? [context.outfitId] : []);
    const [castId, setCastId] = useState('');
    const [result, setResult] = useState<DropInExport | null>(null);
    const [refused, setRefused] = useState<string | null>(null);
    const [copied, setCopied] = useState(false);
    useEffect(() => {
        if (context.kind === 'card') {
            api.get<Card>(`/api/cards/${context.cardId}`).then(setCard).catch(() => setCard(null));
        }
        else {
            api.get<Scene>(`/api/scenes/${context.sceneId}`).then(setScene).catch(() => setScene(null));
        }
    }, [context]);
    useEffect(() => {
        if (context.kind !== 'scene')
            return;
        setOutfitIds([]);
        if (!castId) {
            setCard(null);
            return;
        }
        api.get<Card>(`/api/cards/${castId}`).then(setCard).catch(() => setCard(null));
    }, [castId, context.kind]);
    const outfits = card?.outfits ?? [];
    const takingModel = context.kind === 'card' ? withModel : Boolean(castId);
    const body = useMemo(() => ({
        card_id: takingModel && card ? card.id : null,
        outfit_ids: outfitIds,
        scene_id: context.kind === 'scene' ? context.sceneId : null,
    }), [takingModel, card, outfitIds, context]);
    const somethingTicked = Boolean(body.card_id || body.outfit_ids.length || body.scene_id);
    useEffect(() => {
        setCopied(false);
        setRefused(null);
        if (!somethingTicked) {
            setResult(null);
            return;
        }
        let alive = true;
        api
            .post<DropInExport>('/api/dropins/export', body)
            .then((answer) => {
            if (alive)
                setResult(answer);
        })
            .catch((error) => {
            if (!alive)
                return;
            setResult(null);
            setRefused(error instanceof ApiError ? error.message : t('dropin.out_empty'));
        });
        return () => { alive = false; };
    }, [body, somethingTicked]);
    const download = () => {
        if (!result)
            return;
        const blob = new Blob([JSON.stringify(result.doc)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = result.filename;
        anchor.click();
        URL.revokeObjectURL(url);
    };
    const copy = async () => {
        if (!result)
            return;
        await copyText(result.line);
        setCopied(true);
        store.flash(t('dropin.copied'));
    };
    const toggleOutfit = (id: string) => setOutfitIds((current) => current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
    return (<div style={OVERLAY} onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} style={SHEET}>
        <Header kicker={t('dropin.out_kicker')} title={t('dropin.out_title')} onClose={onClose}/>
        <div style={{ font: `11.5px/1.6 ${sans}`, color: cream(0.5) }}>{t('dropin.out_hint')}</div>

        {context.kind === 'card' && card && (<Tick on={withModel} label={t('dropin.include_model')} note={card.name || t('wall.unnamed')} onToggle={() => setWithModel((v) => !v)}/>)}

        {context.kind === 'scene' && scene && (<>
            <Tick on label={t('dropin.include_scene')} note={scene.title} onToggle={() => undefined} disabled/>
            <div style={{ font: `11px/1.6 ${sans}`, color: cream(0.4) }}>{t('dropin.shots_stay')}</div>
            <div>
              <SectionLabel>{t('dropin.include_cast')}</SectionLabel>
              <select value={castId} onChange={(e) => setCastId(e.target.value)} style={{
                width: '100%', boxSizing: 'border-box', background: cream(0.05),
                border: `1px solid ${cream(0.18)}`, borderRadius: 5, color: CREAM,
                font: `12px ${sans}`, padding: '8px 10px',
            }}>
                <option value="" style={{ background: '#1D1916' }}>{t('dropin.cast_none')}</option>
                {scene.cast.map((member) => (<option key={member.card_id} value={member.card_id} style={{ background: '#1D1916' }}>
                    {member.card_name}
                  </option>))}
              </select>
              {scene.cast.length > 1 && (<div style={{ font: `11px/1.6 ${sans}`, color: cream(0.4), marginTop: 7 }}>
                  {t('dropin.one_person')}
                </div>)}
            </div>
          </>)}

        {outfits.length > 0 && (<div>
            <SectionLabel>{t('dropin.include_outfits')}</SectionLabel>
            {outfits.map((o) => (<Tick key={o.id} on={outfitIds.includes(o.id)} label={o.name || t('wall.unnamed')} note={o.otype} onToggle={() => toggleOutfit(o.id)}/>))}
          </div>)}

        {(!somethingTicked || refused) && (<div style={{
                border: `1px solid rgba(217,164,65,.45)`, background: 'rgba(217,164,65,.1)',
                borderRadius: 6, padding: '11px 14px', font: `11.5px/1.6 ${sans}`, color: AMBER,
            }}>
            {refused ?? t('dropin.out_empty')}
          </div>)}

        {result && (<>
            <Line label={t('dropin.shape')} value={result.shape}/>
            <textarea readOnly value={result.line} onFocus={(e) => e.currentTarget.select()} spellCheck={false} style={{
                width: '100%', boxSizing: 'border-box', height: 108,
                background: cream(0.04), border: `1px solid ${cream(0.14)}`, borderRadius: 6,
                color: cream(0.75), font: `10.5px/1.5 ${mono}`, padding: '11px 13px',
                resize: 'vertical',
            }}/>
          </>)}

        <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 4 }}>
          <button type="button" onClick={onClose} style={ghostBtn}>
            {t('action.close')}
          </button>
          <ActionBtn onRun={download} disabled={!result} style={ghostBtn}>
            {t('dropin.download')}
          </ActionBtn>
          <ActionBtn onRun={copy} disabled={!result} style={primaryBtn}>
            {copied ? t('dropin.copied') : t('dropin.copy')}
          </ActionBtn>
        </div>
      </div>
    </div>);
}
