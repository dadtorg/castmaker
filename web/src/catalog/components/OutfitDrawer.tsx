import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { useStore } from '../store';
import type { BriefLines, Card, KeyArtSheet, LadderWords, Outfit, OutfitPiece, Scene, SetForm } from '../types';
import { AMBER, CREAM, briefArea, cream, drawerShell, ghostBtn, mono, pillOff, pillOn, primaryBtn, sans, serif } from '../ui';
import { ActionBtn, DrawerHeader, Field } from './bits';
import { DropOutCTA } from './DropIn';
import { EntityAttributes } from './AttributeFields';
import { ArchiveButton, AxisOptions, BriefDialog, BriefDice, SET_SPEC_KEY, Frame, HoverPlate, Lightbox, PlateAction, PromptPeek, useStarting } from './plate';
import { RoomPicker, roomOptions, type Room } from './CreateFromDialog';
const selectStyle: React.CSSProperties = {
    width: '100%',
    marginTop: 5,
    background: '#161311',
    border: `1px solid ${cream(0.18)}`,
    borderRadius: 5,
    color: CREAM,
    font: `11px ${mono}`,
    padding: '6px 8px',
    boxSizing: 'border-box',
};
const labelStyle: React.CSSProperties = {
    font: `8px ${mono}`,
    letterSpacing: '.22em',
    color: cream(0.35),
};
const SPEC_KEY = SET_SPEC_KEY;
interface SetSpec {
    aspect: string;
    count: number;
    intensity: number;
    brief: string;
    freedom: boolean;
}
const DEFAULT_TARGET_COUNT = 10;
const COUNT_CHOICES = Array.from({ length: 12 }, (_, i) => i + 1);
const INTENSITY_CHOICES = [1, 2, 3, 4];
const DEFAULT_INTENSITY = 4;
function readSpec(category: string): Partial<SetSpec> {
    try {
        const raw = localStorage.getItem(`${SPEC_KEY}.${category}`);
        const parsed = raw ? JSON.parse(raw) : null;
        return parsed && typeof parsed === 'object' ? parsed : {};
    }
    catch {
        return {};
    }
}
function writeSpec(category: string, spec: SetSpec): void {
    try {
        localStorage.setItem(`${SPEC_KEY}.${category}`, JSON.stringify(spec));
    }
    catch {
    }
}
type KeyArtEdit = Record<string, string | Record<string, string>>;
function KeyArtPanel({ sheet, disabled, onSave }: {
    sheet: KeyArtSheet;
    disabled: boolean;
    onSave: (fields: KeyArtEdit) => void;
}) {
    const kit = sheet.kit?.full ?? [];
    return (<fieldset disabled={disabled} style={{ border: 0, padding: 0, margin: '18px 0 0' }}>
      <div style={{ font: `10px ${mono}`, letterSpacing: '.12em', color: cream(0.7), marginBottom: 4 }}>
        {t('outfit.key_art')}
      </div>
      <div style={{ font: `11px ${sans}`, color: cream(0.55), marginBottom: 10 }}>
        {t('outfit.key_art_hint')}
      </div>
      <div style={{ font: `10px ${mono}`, letterSpacing: '.08em', color: cream(0.6) }}>
        {t('outfit.key_art_kit')}
      </div>
      <ul style={{ margin: '4px 0 12px', paddingLeft: 16, font: `12px ${sans}`, color: CREAM }}>
        {kit.map((piece, i) => <li key={i}>{piece}</li>)}
      </ul>
      <Field label={t('outfit.key_art_weapon')} value={sheet.weapon ?? ''} onSave={(v) => onSave({ weapon: v })}/>
      <Field label={t('outfit.key_art_stare')} value={sheet.stare ?? ''} onSave={(v) => onSave({ stare: v })}/>
      <Field label={t('outfit.key_art_mouth')} value={sheet.mouth ?? ''} onSave={(v) => onSave({ mouth: v })}/>
      <Field label={t('outfit.key_art_element')} value={sheet.element?.substance ?? ''} onSave={(v) => onSave({ element: { substance: v } })}/>
      <Field label={t('outfit.key_art_motion')} value={sheet.element?.motion ?? ''} autoGrow onSave={(v) => onSave({ element: { motion: v } })}/>
      <Field label={t('outfit.key_art_motion_near')} value={sheet.element?.motion_near ?? ''} onSave={(v) => onSave({ element: { motion_near: v } })}/>
      <Field label={t('outfit.key_art_field')} value={sheet.palette?.field ?? ''} onSave={(v) => onSave({ palette: { field: v } })}/>
      <Field label={t('outfit.key_art_accent')} value={sheet.palette?.accent ?? ''} onSave={(v) => onSave({ palette: { accent: v } })}/>
      <Field label={t('outfit.key_art_atmosphere')} value={sheet.atmosphere ?? ''} onSave={(v) => onSave({ atmosphere: v })}/>
      <Field label={t('outfit.key_art_world')} value={sheet.world ?? ''} onSave={(v) => onSave({ world: v })}/>
    </fieldset>);
}
export function lookColourPatch(value: string, pieces: OutfitPiece[], pieceColors: string[], copiesGarments: boolean): Record<string, unknown> {
    if (!copiesGarments || !pieces.length || !value || !pieceColors.includes(value)) {
        return { color: value };
    }
    return { color: value, pieces: pieces.map((piece) => ({ ...piece, color: value })) };
}
export function lookColourShown(value: string, pieces: OutfitPiece[], pieceColors: string[], copiesGarments: boolean): string {
    if (!copiesGarments || !pieces.length || !value || !pieceColors.includes(value))
        return value;
    return pieces.some((piece) => (piece.color ?? '') !== value) ? '' : value;
}
export function lookColourSetsPieces(value: string, pieces: OutfitPiece[], pieceColors: string[], copiesGarments: boolean): boolean {
    return copiesGarments && pieces.length > 0 && (value === '' || pieceColors.includes(value));
}
export function OutfitDrawer() {
    const { requestAttributes } = useStore();
    const { writer, setWriter, vocab, save, action, flash, jobs, setSceneDrawerId } = useStore();
    const [card, setCard] = useState<Card | null>(null);
    const [briefOpen, setBriefOpen] = useState(false);
    const [newSetOpen, setNewSetOpen] = useState(false);
    const [zoom, setZoom] = useState(false);
    const lab = false;
    const cardId = writer?.cardId;
    const outfitId = writer?.outfitId ?? null;
    const liveJob = jobs.find((j) => j.target_id === outfitId && (j.state === 'queued' || j.state === 'running'));
    const activeLane = liveJob?.lane ?? null;
    const [starting, setStarting] = useStarting(activeLane);
    const lastSeen = useRef<{
        id: string;
        outfit: Outfit;
    } | null>(null);
    const load = () => (cardId ? api.get<Card>(`/api/cards/${cardId}`).then(setCard) : Promise.resolve());
    useEffect(() => {
        load().catch(() => setWriter(null));
    }, [cardId, outfitId]);
    const jobSignature = jobs.map((j) => `${j.id}:${j.state}`).join(',');
    useEffect(() => {
        load().catch(() => undefined);
    }, [jobSignature]);
    useEffect(() => {
        if (writer?.newSet)
            setNewSetOpen(true);
    }, [writer?.newSet, outfitId]);
    const lookIds = (card?.outfits ?? []).map((o) => o.id).join(',');
    useEffect(() => {
        if (!cardId || !outfitId || briefOpen || newSetOpen || zoom || lab)
            return;
        const ids = lookIds ? lookIds.split(',') : [];
        const onKey = (event: KeyboardEvent) => {
            const el = event.target;
            if (el instanceof HTMLElement
                && (['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName) || el.isContentEditable))
                return;
            const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
            const next = ids[ids.indexOf(outfitId) + step];
            if (!step || !next)
                return;
            event.preventDefault();
            setWriter({ cardId, outfitId: next });
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [cardId, outfitId, lookIds, briefOpen, newSetOpen, zoom, lab, setWriter]);
    if (!writer || !card || !vocab || !outfitId)
        return null;
    const live: Outfit | undefined = card.outfits?.find((o) => o.id === outfitId);
    if (live)
        lastSeen.current = { id: outfitId, outfit: live };
    const remembered = lastSeen.current?.id === outfitId ? lastSeen.current.outfit : undefined;
    const outfit: Outfit | undefined = live ?? remembered;
    if (!outfit)
        return null;
    const archived = !live;
    const close = () => setWriter(null);
    const ready = card.age_ok && !archived;
    const renders = outfit.renders ?? [];
    const current = renders[renders.length - 1];
    const busyLane = activeLane ?? outfit.active_job?.lane ?? null;
    const locked = busyLane === 'writer' || starting || archived;
    const patch = (fields: Record<string, unknown>) => save(async () => {
        await api.patch(`/api/outfits/${outfit.id}`, { base_rev: outfit.rev, ...fields });
        await load();
    }, { merged: true });
    const runBrief = async (brief: string) => {
        setBriefOpen(false);
        setStarting(true);
        const result = await action(() => api.post(`/api/outfits/${outfit.id}/produce`, {
            brief,
            base_rev: outfit.rev,
            mode: 'rewrite',
            and_render: true,
        }));
        if (result === null)
            setStarting(false);
        else
            flash(t('outfit.brief_queued'));
        await load().catch(() => undefined);
    };
    const generate = () => ready
        ? action(() => api.post(`/api/outfits/${outfit.id}/write-prompt`, { and_render: true }))
        : Promise.resolve(null);
    const regenerate = () => ready
        ? action(() => api.post(`/api/outfits/${outfit.id}/render-plate`, {}))
        : Promise.resolve(null);
    const openAdvanced = async (spec: SetSpec, extra?: SetExtra) => {
        const attributes = await requestAttributes('scene');
        if (!attributes)
            return;
        const created = await action(async () => {
            const made = await api.post<Scene>('/api/scenes', {
                category: card.category,
                attributes,
                brief: spec.brief,
                aspect_ratio: spec.aspect,
                target_count: spec.count,
                intensity: spec.intensity,
            });
            const casted = await api.put<Scene>(`/api/scenes/${made.id}/cast`, {
                base_rev: made.rev,
                cast: [{ card_id: card.id, outfit_id: outfit.id }],
            });
            if (extra?.variant) {
                await api.patch<Scene>(`/api/scenes/${made.id}`, { base_rev: casted.rev, set_variant: extra.variant });
            }
            return made;
        });
        if (!created)
            return;
        writeSpec(card.category, spec);
        setNewSetOpen(false);
        setWriter(null);
        setSceneDrawerId(created.id);
    };
    const queueSet = async (spec: SetSpec, extra?: SetExtra) => {
        const attributes = await requestAttributes('scene');
        if (!attributes)
            return;
        const queued = await action(async () => {
            const created = await api.post<Scene>('/api/scenes', {
                category: card.category,
                attributes,
                brief: extra?.brief ?? spec.brief,
                aspect_ratio: spec.aspect,
                target_count: spec.count,
                intensity: spec.intensity,
            });
            const casted = await api.put<Scene>(`/api/scenes/${created.id}/cast`, {
                base_rev: created.rev,
                cast: extra?.cast ?? [{ card_id: card.id, outfit_id: outfit.id }],
            });
            if (extra?.variant) {
                await api.patch<Scene>(`/api/scenes/${created.id}`, { base_rev: casted.rev, set_variant: extra.variant });
            }
            if (extra?.room) {
                await api.post(`/api/scenes/${created.id}/locations`, extra.room);
            }
            return api.post(`/api/scenes/${created.id}/write-direction`, {});
        });
        if (!queued)
            return;
        writeSpec(card.category, spec);
        setNewSetOpen(false);
        flash(t('outfit.set_queued'));
    };
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 40 }}>
      <div onClick={close} style={{ position: 'absolute', inset: 0, background: 'rgba(8,6,5,.55)' }}/>
      <div style={{ ...drawerShell, width: 440 }}>
        
        <DrawerHeader kicker={`${vocab.wardrobe_label} — ${card.name.toUpperCase()}`} title={outfit.name || t('outfit.new_piece')} clipTitle onClose={close} actions={<DropOutCTA context={{ kind: 'card', cardId: card.id, outfitId: outfit.id }}/>}/>

        
        {archived && (<div style={{
                font: `10px ${mono}`, letterSpacing: '.12em',
                color: AMBER, border: `1px solid ${AMBER}44`,
                borderRadius: 5, padding: '7px 9px', marginTop: 12,
            }}>
            {t('outfit.archived_banner')}
          </div>)}

        <div style={{ display: 'flex', gap: 16, margin: '18px 0', alignItems: 'flex-start' }}>
          <div style={{ background: '#F8F5EE', padding: '8px 8px 0', boxShadow: '0 10px 24px rgba(0,0,0,.5)', flex: 'none' }}>
            <div style={{ position: 'relative' }}>
              <Frame src={current?.file_path} seed={outfit.id + outfit.name} alt={outfit.name} eager tier="plate" onClick={() => current && setZoom(true)} title={current ? t('image.click_inspect') : undefined} style={{
            width: 140, height: 172,
            cursor: current ? 'zoom-in' : 'default',
        }}/>
              <PromptPeek prompt={outfit.prompt} negative={outfit.negative_prompt} meta={current ? t('plate.rev_seed_provider', { rev: current.revision, seed: current.seed, provider: current.provider }) : t('plate.not_rendered')}/>
            </div>
            <div style={{ font: `8px ${mono}`, letterSpacing: '.1em', color: '#8A8177', textAlign: 'center', padding: '6px 0 8px' }}>
              {renders.length ? t('plate.rev_n', { n: renders.length }) : '—'}
            </div>
          </div>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
              
              {renders.map((render, i) => (<HoverPlate key={render.id} src={render.file_path} seed={render.id} label={outfit.name || t('plate.wardrobe_plate')} sub={`${t('plate.rev_n', { n: render.revision })}${render.seed ? ` · ${t('plate.seed_n', { n: render.seed })}` : ''}`} width={26} height={32} peek={560} selected={i === renders.length - 1} dim={i !== renders.length - 1}/>))}
            </div>
            <PlateAction plate={outfit.plate} busyLane={busyLane} disabled={!ready} onGenerate={generate} onRegenerate={regenerate}/>
            
            <button type="button" disabled={!ready} title={t('outfit.new_set_hint')} onClick={() => setNewSetOpen(true)} style={{
            ...ghostBtn, alignSelf: 'flex-start',
            borderStyle: 'dashed', borderColor: cream(0.28), color: cream(0.78),
            opacity: ready ? 1 : 0.5, cursor: ready ? 'pointer' : 'not-allowed',
        }}>+ {t('outfit.new_set')}</button>
          </div>
        </div>

        <BriefButton brief={outfit.brief} locked={locked} disabled={!ready} onOpen={() => setBriefOpen(true)}/>

        <fieldset disabled={locked} key={`${outfit.id}:${outfit.rev}`} style={{
            border: 'none', margin: '14px 0 0', padding: 0, minWidth: 0,
            display: 'flex', flexDirection: 'column', gap: 12,
            opacity: locked ? 0.45 : 1, transition: 'opacity .18s ease',
        }}>
          <EntityAttributes entity={outfit} kind="outfit" onSave={patch} onAdopt={() => load()}/>
          <Field label={t('card.name')} value={outfit.name} onSave={(v) => patch({ name: v })}/>

          
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px 16px' }}>
            {(vocab.outfit_axes ?? []).map((axis) => {
            const value = String(outfit[axis.key] ?? '');
            const colourAll = axis.key === 'color' && lookColourSetsPieces(value, outfit.pieces ?? [], vocab.piece_colors ?? [], vocab.plate_copies_garments === true);
            const shown = axis.key === 'color'
                ? lookColourShown(value, outfit.pieces ?? [], vocab.piece_colors ?? [], vocab.plate_copies_garments === true)
                : value;
            return (<div key={axis.key}>
                  <div style={labelStyle}>
                    {colourAll ? t('outfit.colour_all_pieces', { label: axis.label }) : axis.label}
                  </div>
                  <select value={shown} onChange={(e) => patch(axis.key === 'color'
                    ? lookColourPatch(e.target.value, outfit.pieces ?? [], vocab.piece_colors ?? [], vocab.plate_copies_garments === true)
                    : { [axis.key]: e.target.value })} style={selectStyle}>
                    <option value="">—</option>
                    <AxisOptions axis={axis} current={value}/>
                  </select>
                </div>);
        })}
          </div>

          
          {outfit.feet && !outfit.feet.in_prompt && (<div style={{
                font: `10px ${mono}`, letterSpacing: '.08em',
                color: AMBER, border: `1px solid ${AMBER}44`,
                borderRadius: 5, padding: '7px 9px', marginTop: -4,
            }}>
              {t('outfit.feet_not_in_frame')} — {outfit.feet.phrase.toUpperCase()}
            </div>)}

          
          {outfit.plate?.has_prompt && (outfit.garment_status?.missing.length ?? 0) > 0 && (<div style={{
                font: `10px ${mono}`, letterSpacing: '.08em',
                color: AMBER, border: `1px solid ${AMBER}44`,
                borderRadius: 5, padding: '7px 9px', marginTop: -4,
            }}>
              {t('outfit.garments_not_in_prompt')} — {(outfit.garment_status?.missing ?? []).join(', ').toUpperCase()}
            </div>)}

          <PiecesEditor pieces={outfit.pieces ?? []} colors={vocab.piece_colors ?? []} materials={vocab.piece_materials ?? []} materialLabel={vocab.outfit_axes.find((a) => a.key === 'material')?.label ?? ''} lookMaterial={outfit.material} onSave={(pieces) => patch({ pieces })}/>

          <Field label={t('outfit.garment_detail')} multiline value={outfit.garments} placeholder={t('outfit.garment_placeholder')} onSave={(v) => patch({ garments: v })}/>
          <Field label={t('outfit.other_accessories')} value={outfit.accessories} placeholder={t('outfit.accessories_placeholder')} onSave={(v) => patch({ accessories: v })}/>
        </fieldset>

        {outfit.key_art?.kit?.full?.length ? (<KeyArtPanel sheet={outfit.key_art} disabled={locked} onSave={(fields) => save(async () => {
                await api.patch(`/api/outfits/${outfit.id}/key_art`, {
                    base: outfit.key_art_raw ?? '{}', ...fields
                });
                await load();
            }, { merged: true })}/>) : null}

        <div style={{ display: 'flex', gap: 16, alignItems: 'center', marginTop: 20, borderTop: `1px solid ${cream(0.12)}`, paddingTop: 14 }}>
          <div style={{ flex: 1 }}/>
          <ArchiveButton what={outfit.name || t('plate.this_piece')} onConfirm={() => action(() => api.del<{
            cascade: string;
        }>(`/api/outfits/${outfit.id}`)).then((res) => {
            if (!res)
                return;
            flash(res.cascade);
        })}/>
        </div>
      </div>

      {lab && <></>}
      {newSetOpen && (<NewSetDialog cardName={card.name} outfitName={outfit.name || t('outfit.new_piece')} category={card.category} ratios={vocab.aspect_ratios} defaultAspect={vocab.default_aspect_ratio} lines={vocab.brief_lines} setForm={vocab.set_form} otype={outfit.otype} attributes={card.attributes} onQueue={queueSet} onAdvanced={openAdvanced} onClose={() => setNewSetOpen(false)}/>)}
      {briefOpen && (<BriefDialog kicker={`${t('card.brief_title', { subject: vocab.outfit_noun.toUpperCase() })} — ${card.name.toUpperCase()}`} title={outfit.name || t('outfit.new_piece')} value={outfit.brief} cacheKey={outfit.id} busy={locked} onRun={runBrief} onClose={() => setBriefOpen(false)}/>)}
      {zoom && current && (<Lightbox render={current} caption={`${card.name} — ${outfit.name || t('plate.untitled')}`} prompt={outfit.prompt} onClose={() => setZoom(false)}/>)}
    </div>);
}
type SetExtra = {
    brief?: string;
    cast?: {
        card_id: string;
        outfit_id: string | null;
    }[];
    variant?: string;
    room?: {
        name: string;
        description: string;
    };
};
const NEW_ROOM: Room = { from_location_id: '', name: '', description: '', changed: false, source: 'keep' };
function NewSetDialog({ cardName, setForm, outfitName, category, ratios, defaultAspect, lines, otype, attributes, onQueue, onAdvanced, onClose, }: {
    cardName: string;
    setForm?: SetForm;
    outfitName: string;
    category: string;
    ratios: string[];
    defaultAspect: string;
    lines?: BriefLines;
    otype: string;
    attributes?: Record<string, unknown>;
    onQueue: (spec: SetSpec, extra?: SetExtra) => Promise<void>;
    onAdvanced: (spec: SetSpec, extra?: SetExtra) => Promise<void>;
    onClose: () => void;
}) {
    const { meta } = useStore();
    const rungs = meta?.intensity_rungs?.[category] ?? [];
    const ladder = meta?.categories?.[category]?.ladder_words;
    const [spec, setSpec] = useState<SetSpec>(() => {
        const cached = readSpec(category);
        return {
            aspect: typeof cached.aspect === 'string' && ratios.includes(cached.aspect)
                ? cached.aspect
                : defaultAspect,
            count: typeof cached.count === 'number' && COUNT_CHOICES.includes(cached.count)
                ? cached.count
                : DEFAULT_TARGET_COUNT,
            intensity: typeof cached.intensity === 'number' && INTENSITY_CHOICES.includes(cached.intensity)
                ? cached.intensity
                : DEFAULT_INTENSITY,
            brief: typeof cached.brief === 'string' ? cached.brief : '',
            freedom: cached.freedom === true,
        };
    });
    const free = setForm?.freedom;
    const freedom = spec.freedom;
    const setFreedom = (on: boolean) => {
        const wanted = free?.aspect && ratios.includes(free.aspect) ? free.aspect : null;
        const aspect = !wanted ? spec.aspect : on ? wanted : spec.aspect === wanted ? defaultAspect : spec.aspect;
        setSpec({ ...spec, freedom: on, aspect });
    };
    const freeExtra = (extra?: SetExtra): SetExtra | undefined => (freedom && free
        ? { ...(extra ?? {}), variant: free.variant }
        : extra);
    const { scenes } = useStore();
    const elsewhere = useMemo(() => roomOptions(scenes), [scenes]);
    const [room, setRoom] = useState<Room>(NEW_ROOM);
    const pickRoom = (value: string) => {
        const source = elsewhere.find((option) => option.id === value);
        setRoom(source ? { ...NEW_ROOM, changed: true, source: value, name: source.name, description: source.description } : NEW_ROOM);
    };
    const roomExtra = (extra?: SetExtra): SetExtra | undefined => (room.changed && room.description.trim()
        ? { ...(extra ?? {}), room: { name: room.name, description: room.description } }
        : extra);
    useEscapeLayer(true, onClose);
    const empty = !spec.brief.trim();
    const dialsBlock = (<>
        
        <div style={{ display: 'grid', gridTemplateColumns: '84px 64px 64px minmax(0, 1fr)', gap: '12px 14px', alignItems: 'end' }}>
          <div>
            <div style={labelStyle}>{t('scene.frame')}</div>
            <select value={spec.aspect} onChange={(e) => setSpec({ ...spec, aspect: e.target.value })} style={selectStyle}>
              {ratios.map((option) => (<option key={option} value={option}>{option}</option>))}
              {!ratios.includes(spec.aspect) && (<option value={spec.aspect}>{spec.aspect}</option>)}
            </select>
          </div>
          <div>
            <div style={labelStyle}>{t('scene.images')}</div>
            <select value={spec.count} onChange={(e) => setSpec({ ...spec, count: Number(e.target.value) })} style={selectStyle}>
              {COUNT_CHOICES.map((n) => (<option key={n} value={n}>{n}</option>))}
            </select>
          </div>
          <div>
            <div style={labelStyle}>{ladder?.name || t('scene.intensity')}</div>
            <select value={spec.intensity} onChange={(e) => setSpec({ ...spec, intensity: Number(e.target.value) })} style={selectStyle}>
              {INTENSITY_CHOICES.map((n) => {
            const rung = rungs.find((r) => r.level === n);
            return <option key={n} value={n}>{rung ? `${n} ${rung.label}` : n}</option>;
        })}
            </select>
          </div>
          <div style={{ minWidth: 0 }}>
            <div style={labelStyle}>{t('scene.location')}</div>
            <RoomPicker room={room} elsewhere={elsewhere} busy={false} own={false} keepLabel={t('set.location_new')} onPick={pickRoom} onSaved={(saved) => setRoom({ ...NEW_ROOM, changed: true, source: 'own', name: saved.name, description: saved.description })}/>
          </div>
        </div>
        <RungHint words={ladder} level={spec.intensity}/>
        {free && (<div>
            <button type="button" title={t('set.freedom_hint')} onClick={() => setFreedom(!freedom)} style={{ ...(freedom ? pillOn : pillOff), cursor: 'pointer' }}>
              {t('set.freedom')}
            </button>
          </div>)}
    </>);
    const briefBlock = (<div>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginBottom: 6 }}>
            <div style={labelStyle}>{t('card.brief')}</div>
            <BriefDice lines={lines} context={{ intensity: spec.intensity, frames: spec.count, otype, attributes, place: room.changed && room.description.trim() !== '', opening: freedom && free?.dice === 'opening', aspect: spec.aspect }} current={spec.brief} onRoll={(brief) => setSpec({ ...spec, brief })}/>
          </div>
          <textarea autoFocus value={spec.brief} onChange={(e) => setSpec({ ...spec, brief: e.target.value })} placeholder={t('plate.brief_example')} style={{ ...briefArea, minHeight: 118 }}/>
          
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.34), marginTop: 7 }}>
            {t('outfit.new_set_remembered')}
          </div>
        </div>);
    return (<div style={{
            position: 'fixed', inset: 0, zIndex: 80, background: 'rgba(6,5,4,.78)',
            display: 'grid', placeItems: 'center', padding: 24,
        }}>
      <div style={{
            width: 'min(560px, 94vw)',
            background: '#1D1916', position: 'relative',
            border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.7)', padding: '22px 24px 20px',
            display: 'flex', flexDirection: 'column', gap: 14,
        }}>
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.4) }}>
            <span>{`${t('outfit.new_set')} — ${cardName.toUpperCase()}`}</span>
          </div>
          <div style={{ font: `italic 500 24px ${serif}`, color: CREAM, marginTop: 4 }}>
            {outfitName}
          </div>
        </div>

        <p style={{ margin: 0, font: `12.5px/1.6 ${sans}`, color: cream(0.5), maxWidth: '54ch' }}>
          {t('scene.write_brief')}
        </p>
        {dialsBlock}
        {briefBlock}

        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <ActionBtn disabled={empty} busyLabel={t('action.starting')} style={{ ...primaryBtn, opacity: empty ? 0.45 : 1 }} onRun={() => onQueue({ ...spec, brief: spec.brief.trim() }, roomExtra(freeExtra()))}>{t('outfit.queue_set')}</ActionBtn>
          <ActionBtn busyLabel={t('action.starting')} title={t('newset.advanced_hint')} style={{
            cursor: 'pointer', background: 'transparent', border: `1px solid ${cream(0.2)}`, borderRadius: 99, color: cream(0.55),
            font: `600 8.5px ${mono}`, letterSpacing: '.14em', padding: '8px 12px',
        }} onRun={() => onAdvanced({ ...spec, brief: spec.brief.trim() }, roomExtra(freeExtra()))}>{t('newcard.advanced')}</ActionBtn>
          <button type="button" onClick={onClose} style={{
            cursor: 'pointer', background: 'transparent',
            border: 'none', color: cream(0.45), font: `600 9px ${mono}`,
            letterSpacing: '.14em', padding: '9px 6px',
        }}>{t('action.cancel')}</button>
          <div style={{ flex: 1 }}/>
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.3) }}>
            {t('outfit.brief_hands_off')}
          </span>
        </div>
      </div>
    </div>);
}
export function PiecesEditor({ pieces, colors, materials, materialLabel, lookMaterial, onSave, }: {
    pieces: OutfitPiece[];
    colors: string[];
    materials: string[];
    materialLabel: string;
    lookMaterial: string;
    onSave: (pieces: OutfitPiece[]) => void;
}) {
    const [draft, setDraft] = useState<OutfitPiece[]>(pieces);
    const commit = (next: OutfitPiece[]) => {
        setDraft(next);
        onSave(next.filter((p) => p.garment.trim()));
    };
    const set = (i: number, field: keyof OutfitPiece, value: string) => setDraft(draft.map((p, n) => (n === i ? { ...p, [field]: value } : p)));
    const setMaterial = (i: number, value: string) => {
        commit(draft.map((p, n) => {
            if (n !== i)
                return p;
            const { material: _dropped, ...rest } = p;
            return value ? { ...rest, material: value } : rest;
        }));
    };
    return (<div>
      <div style={{ ...labelStyle, marginBottom: draft.length ? 7 : 5 }}>{t('outfit.pieces_colour_each')}</div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {draft.map((piece, i) => (<div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <input value={piece.garment} placeholder="crop top" onChange={(e) => set(i, 'garment', e.target.value)} onBlur={() => commit(draft)} style={{ ...selectStyle, marginTop: 0, flex: 1, minWidth: 0 }}/>
              <select value={piece.color} onChange={(e) => {
                const next = draft.map((p, n) => n === i ? { ...p, color: e.target.value } : p);
                commit(next);
            }} style={{ ...selectStyle, marginTop: 0, width: 128, flex: 'none' }}>
                <option value="">—</option>
                {colors.map((c) => (<option key={c} value={c}>{c}</option>))}
                {piece.color && !colors.includes(piece.color) && (<option value={piece.color}>{piece.color}</option>)}
              </select>
              <button type="button" title={t('outfit.remove_piece')} onClick={() => commit(draft.filter((_, n) => n !== i))} style={{
                flex: 'none', width: 24, height: 28, cursor: 'pointer',
                background: 'transparent', border: `1px solid ${cream(0.16)}`,
                borderRadius: 5, color: cream(0.45), font: `12px ${mono}`,
            }}>
                ×
              </button>
            </div>
            {materials.length > 0 && (<select value={piece.material ?? ''} aria-label={materialLabel} onChange={(e) => setMaterial(i, e.target.value)} style={{ ...selectStyle, marginTop: 0, width: '100%' }}>
                <option value="">
                  {t('outfit.piece_material_look', { material: lookMaterial || materialLabel || '—' })}
                </option>
                {materials.map((m) => (<option key={m} value={m}>{m}</option>))}
                {piece.material && !materials.includes(piece.material) && (<option value={piece.material}>{piece.material}</option>)}
              </select>)}
          </div>))}
        <button type="button" onClick={() => setDraft([...draft, { garment: '', color: '' }])} style={{
            cursor: 'pointer', textAlign: 'left', padding: '6px 9px',
            background: 'transparent', border: `1px dashed ${cream(0.2)}`,
            borderRadius: 5, color: cream(0.42),
            font: `9px ${mono}`, letterSpacing: '.14em',
        }}>
          + {t('outfit.piece')}
        </button>
      </div>
    </div>);
}
function BriefButton({ brief, locked, disabled, onOpen, }: {
    brief: string;
    locked: boolean;
    disabled: boolean;
    onOpen: () => void;
}) {
    const empty = !brief.trim();
    return (<button type="button" disabled={locked || disabled} onClick={onOpen} style={{
            textAlign: 'left', width: '100%', cursor: locked || disabled ? 'not-allowed' : 'pointer',
            background: cream(0.04), border: `1px solid ${cream(empty ? 0.28 : 0.14)}`,
            borderStyle: empty ? 'dashed' : 'solid',
            borderRadius: 7, padding: '10px 13px',
            display: 'flex', alignItems: 'center', gap: 12,
            opacity: locked || disabled ? 0.5 : 1,
        }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={labelStyle}>{t('card.brief')}</div>
        <div style={{
            font: empty ? `12px ${sans}` : `italic 400 13.5px/1.45 ${serif}`,
            color: empty ? cream(0.4) : CREAM,
            marginTop: 4,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>
          {empty ? t('outfit.write_brief') : brief}
        </div>
      </div>
      <span style={{ font: `600 8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.55), flex: 'none' }}>
        {empty ? t('action.write') : t('action.edit')}
      </span>
    </button>);
}
export function RungHint({ words, level }: {
    words?: LadderWords;
    level: number;
}) {
    const line = words?.hints?.[String(level)];
    if (!line)
        return null;
    return (<div className="rung-hint" style={{ font: `12px/1.5 ${sans}`, color: cream(0.72), marginTop: -4 }}>
      <span style={{ fontWeight: 700, color: CREAM }}>{level}</span> · {line}
    </div>);
}
