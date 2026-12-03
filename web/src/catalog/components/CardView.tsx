import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api, thumbUrl } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { useStore } from '../store';
import { castEntry } from '../types';
import type { Card, Outfit, RenderRec, RetiredAxisKey, Scene } from '../types';
import { AMBER, CREAM, INK, cream, ghostBtn, mono, placeholderGrad, sans, serif, } from '../ui';
import { Field, Skeleton } from './bits';
import { contextMenu } from './ContextMenu';
import { DropOutCTA } from './DropIn';
import { EntityAttributes } from './AttributeFields';
import { ArchiveButton, AxisOptions, BriefDialog, Frame, HoverPlate, Lightbox, PlateAction, PromptPeek, useStarting } from './plate';
import { LookPicker, anotherLike, wardrobeRows } from './LookPicker';
import { RecipePicker } from './RecipePicker';
import { SoulEditor, type SoulPanelKey } from './SoulEditor';
import { LookLightbox, cardSlides } from './LookLightbox';
function CardSkeleton() {
    return (<div style={{ display: 'flex', gap: 40, padding: '30px 44px 120px' }}>
      <div style={{ flex: 'none' }}>
        <Skeleton style={{ width: 340, height: 453, borderRadius: 6 }}/>
        <Skeleton style={{ width: 200, height: 12, borderRadius: 99, margin: '18px auto 0' }}/>
      </div>
      <div style={{ flex: 1, maxWidth: 720 }}>
        <Skeleton style={{ width: 300, height: 34, borderRadius: 4 }}/>
        <Skeleton style={{ width: 180, height: 11, borderRadius: 99, marginTop: 14 }}/>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 22, marginTop: 34 }}>
          {Array.from({ length: 8 }, (_, i) => (<div key={i}>
              <Skeleton style={{ width: '45%', height: 8, borderRadius: 99 }}/>
              <Skeleton style={{ width: '100%', height: 22, borderRadius: 3, marginTop: 8 }}/>
            </div>))}
        </div>
      </div>
    </div>);
}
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
const PLATE_WIDTH = 'min(400px, 36vw)';
export function CardView({ cardId }: {
    cardId: string;
}) {
    const { vocab, setOpenCardId, save, action, flash, conflict, setConflict, refresh, jobs, cards, cardFilters, scenes, writer, lookId, setLookId, } = useStore();
    const herSets = useMemo(() => scenes.filter((sc) => sc.cast.some((m) => m.card_id === cardId)), [scenes, cardId]);
    const siblings = useMemo(() => (cardFilters.length
        ? cards.filter((c) => cardFilters.some((tag) => c.tags.includes(tag)))
        : cards), [cards, cardFilters]);
    const here = siblings.findIndex((c) => c.id === cardId);
    const step = useCallback((delta: number) => {
        if (here < 0 || siblings.length < 2)
            return;
        setOpenCardId(siblings[(here + delta + siblings.length) % siblings.length]!.id);
    }, [here, siblings, setOpenCardId]);
    const backToWall = useCallback(() => setOpenCardId(null), [setOpenCardId]);
    useEscapeLayer(true, backToWall);
    const [card, setCard] = useState<Card | null>(null);
    const [revPick, setRevPick] = useState(-1);
    const [briefOpen, setBriefOpen] = useState(false);
    const [zoom, setZoom] = useState(false);
    const lab = false;
    const [soulPanel, setSoulPanel] = useState<SoulPanelKey | null>(null);
    const liveJob = jobs.find((j) => j.target_id === cardId && (j.state === 'queued' || j.state === 'running'));
    const [starting, setStarting] = useStarting(liveJob?.lane ?? null);
    const [recomposing, setRecomposing] = useState<string | null>(null);
    useEffect(() => {
        if (!recomposing)
            return;
        const still = jobs.some((j) => j.id === recomposing && (j.state === 'queued' || j.state === 'running'));
        if (!still)
            setRecomposing(null);
    }, [jobs, recomposing]);
    useEffect(() => {
        if (briefOpen || zoom || lab || soulPanel || writer || lookId)
            return;
        const onKey = (event: KeyboardEvent) => {
            const el = event.target;
            if (el instanceof HTMLElement
                && ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))
                return;
            if (event.key === 'ArrowRight')
                step(1);
            if (event.key === 'ArrowLeft')
                step(-1);
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [step, briefOpen, zoom, lab, soulPanel, writer, lookId]);
    const load = () => api.get<Card>(`/api/cards/${cardId}`).then(setCard);
    useEffect(() => {
        if (!lookId || !card || card.id !== cardId)
            return;
        if (!cardSlides(card).some((s) => s.id === lookId))
            setLookId(null);
    }, [card, cardId, lookId, setLookId]);
    useEffect(() => {
        setRevPick(-1);
        load().catch(() => flash(t('card.not_found')));
    }, [cardId]);
    const jobSignature = jobs.map((j) => `${j.id}:${j.state}`).join(',');
    useEffect(() => {
        load().catch(() => undefined);
    }, [jobSignature]);
    if (!card)
        return <CardSkeleton />;
    if (!vocab)
        return null;
    const renders = card.renders ?? [];
    const revIndex = revPick < 0 ? renders.length - 1 : revPick;
    const currentRender: RenderRec | undefined = renders[revIndex];
    const myConflict = conflict?.kind === 'card' && conflict.id === card.id ? conflict : null;
    const ready = card.age_ok;
    const busyLane = liveJob?.lane ?? null;
    const locked = busyLane === 'writer' || starting;
    const gridAttributes = Object.entries(card.attribute_schema ?? vocab.attributes?.card ?? {})
        .filter(([, def]) => def.type === 'string' && (def.enum?.length ?? 0) > 0)
        .sort((a, b) => (a[1].order ?? 0) - (b[1].order ?? 0));
    const saveField = (fields: Record<string, unknown>) => save(async () => {
        const updated = await api.patch<Card & {
            prompt_job?: {
                id: string;
            };
        }>(`/api/cards/${card.id}`, { base_rev: card.rev, ...fields });
        if (updated.prompt_job?.id)
            setRecomposing(updated.prompt_job.id);
        setCard(updated);
        return updated;
    }, { conflictKind: 'card', conflictId: card.id, mine: fields, merged: true });
    const runBrief = async (brief: string) => {
        setBriefOpen(false);
        setStarting(true);
        const result = await action(() => api.post(`/api/cards/${card.id}/produce`, {
            brief,
            base_rev: card.rev,
            mode: 'fill_empty',
            and_render: true,
        }));
        if (result === null)
            setStarting(false);
        await load().catch(() => undefined);
    };
    const generate = () => ready
        ? action(() => api.post(`/api/cards/${card.id}/write-prompt`, { and_render: true }))
        : Promise.resolve(null);
    const regenerate = () => ready
        ? action(() => api.post(`/api/cards/${card.id}/render-portrait`, {}))
        : Promise.resolve(null);
    return (<div style={{ position: 'relative', minHeight: 'calc(100vh - 58px)', overflow: 'hidden' }}>
      <SetNav card={card} herSets={herSets} siblings={siblings.length} here={here} step={step}/>
      <div style={{ position: 'absolute', inset: -60, background: placeholderGrad(card.id), filter: 'blur(70px) saturate(1.15)', opacity: 0.45 }}/>
      <div style={{ position: 'absolute', inset: 0, background: 'radial-gradient(110% 110% at 45% 30%, transparent 30%, rgba(10,8,6,.82))' }}/>
      <div style={{ position: 'relative', padding: '22px 44px 90px' }}>
        
        {recomposing && (<div style={{ display: 'flex', alignItems: 'center', gap: 10, border: '1px solid rgba(95,191,160,.4)', background: 'rgba(95,191,160,.08)', borderRadius: 6, padding: '9px 13px', marginBottom: 18, maxWidth: 860 }}>
            <span style={{ font: `10px ${mono}`, color: '#5FBFA0', letterSpacing: '.1em' }}>
              {t('card.recomposing')}
            </span>
          </div>)}
        {myConflict && (<div style={{ display: 'flex', alignItems: 'center', gap: 12, border: '1px solid rgba(217,164,65,.45)', background: 'rgba(217,164,65,.1)', borderRadius: 6, padding: '9px 13px', marginBottom: 18, maxWidth: 860 }}>
            <span style={{ font: `10px ${mono}`, color: AMBER, flex: 1 }}>{t('card.newer_version')}</span>
            <span onClick={() => {
                if (myConflict.server)
                    setCard(myConflict.server);
                setConflict(null);
                refresh();
            }} style={{ cursor: 'pointer', font: `600 9px ${mono}`, color: INK, background: AMBER, padding: '5px 11px', borderRadius: 99 }}>{t('card.load_theirs')}</span>
            <span onClick={async () => {
                const serverRev = myConflict.server?.rev;
                setConflict(null);
                if (serverRev != null) {
                    const updated = await api.patch<Card>(`/api/cards/${card.id}`, { base_rev: serverRev, ...myConflict.mine });
                    setCard(updated);
                    refresh();
                }
            }} style={{ cursor: 'pointer', font: `600 9px ${mono}`, color: AMBER, border: '1px solid rgba(217,164,65,.5)', padding: '5px 11px', borderRadius: 99 }}>{t('card.keep_mine')}</span>
          </div>)}

        <div style={{ display: 'flex', gap: 52, alignItems: 'flex-start', flexWrap: 'wrap' }}>
          
          
          <div style={{ flex: 'none', width: `calc(${PLATE_WIDTH} + 28px)` }}>
            <div style={{ background: '#F2EDE4', padding: '14px 14px 0', boxShadow: '0 44px 100px rgba(0,0,0,.68)', transform: 'rotate(-1deg)' }}>
              <div style={{ position: 'relative' }}>
                
                <Frame src={currentRender?.file_path} seed={card.id + card.name} alt={card.name} eager tier="plate" onClick={() => currentRender && setZoom(true)} title={currentRender ? t('image.click_inspect') : undefined} style={{
            width: PLATE_WIDTH,
            aspectRatio: '3 / 4',
            cursor: currentRender ? 'zoom-in' : 'default',
        }}/>
                <PromptPeek prompt={card.prompt} negative={card.negative_prompt} meta={currentRender
            ? t('plate.rev_seed_provider', { rev: currentRender.revision, seed: currentRender.seed, provider: currentRender.provider })
            : t('plate.not_rendered')}/>
              </div>
              <div style={{ padding: '12px 4px 16px', textAlign: 'center' }}>
                <div style={{ font: `italic 500 19px ${serif}`, color: '#2A241E' }}>
                  {card.name}
                  {card.age != null ? `, ${card.age}` : ''}
                </div>
                {renders.length > 0 && (<div style={{ font: `8px ${mono}`, letterSpacing: '.14em', color: '#8A8177', marginTop: 3 }}>
                    REV {revIndex + 1} / {renders.length}
                  </div>)}
              </div>
            </div>
            
            <div style={{
            display: 'flex', gap: 8, alignContent: 'flex-start', marginTop: 16,
            flexWrap: 'wrap', width: '100%', maxHeight: 150, overflowY: 'auto',
        }}>
              
              
              {renders.map((render, i) => (<HoverPlate key={render.id} src={render.file_path} seed={render.id} label={t('card.revision_n', { n: i + 1 })} sub={render.seed ? t('plate.seed_n', { n: render.seed }) : null} width={34} height={42} onClick={() => setRevPick(i)} selected={i === revIndex} dim={i !== renders.length - 1 && i !== revIndex}/>))}
            </div>
          </div>

          
          <div style={{ flex: 1, minWidth: 340, maxWidth: 520, display: 'flex', flexDirection: 'column', gap: 18 }}>
            <BriefButton brief={card.brief} locked={locked} disabled={!ready} onOpen={() => setBriefOpen(true)}/>

            {!ready && card.gate_message && (<div style={{ font: `10.5px/1.6 ${mono}`, color: AMBER, border: '1px solid rgba(217,164,65,.4)', background: 'rgba(217,164,65,.08)', borderRadius: 6, padding: '9px 12px' }}>
                {card.gate_message}
              </div>)}

            <fieldset disabled={locked} key={`${card.id}:${card.rev}`} style={{
            border: 'none', margin: 0, padding: 0, minWidth: 0,
            display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '12px 16px',
            opacity: locked ? 0.45 : 1,
            transition: 'opacity .18s ease',
        }}>
              <div style={{ gridColumn: '1 / 3' }}>
                <Field label={t('card.name')} value={card.name} onSave={(v) => v.trim() && saveField({ name: v })}/>
              </div>
              
              {vocab.age_options.length > 0 && (<div>
                  <div style={labelStyle}>{vocab.age_label}</div>
                  <select value={card.age != null ? String(card.age) : ''} onChange={(e) => saveField({ age: e.target.value === '' ? null : Number(e.target.value) })} style={selectStyle}>
                    <option value="">—</option>
                    {vocab.age_options.map((option) => (<option key={option} value={option}>{option}</option>))}
                    {card.age != null && !vocab.age_options.includes(card.age) && (<option value={card.age}>{card.age}</option>)}
                  </select>
                </div>)}
              {vocab.axes.map((axis) => {
            const value = String(card[axis.key] ?? '');
            return (<div key={axis.key}>
                    <div style={labelStyle}>{axis.label}</div>
                    <select value={value} onChange={(e) => saveField({ [axis.key]: e.target.value })} style={selectStyle}>
                      <option value="">{axis.optional ? t('axis.none') : '—'}</option>
                      <AxisOptions axis={axis} current={value}/>
                    </select>
                  </div>);
        })}
              
              {gridAttributes.map(([key, def]) => {
            const value = String(card.attributes?.[key] ?? '');
            return (<div key={key}>
                    <div style={labelStyle}>{def.label}</div>
                    <select value={value} onChange={(e) => {
                    const next = { ...(card.attributes ?? {}) };
                    if (e.target.value)
                        next[key] = e.target.value;
                    else
                        delete next[key];
                    saveField({ attributes: next });
                }} style={selectStyle}>
                      <option value="">—</option>
                      {(def.enum ?? []).map((option) => <option key={option} value={option}>{option}</option>)}
                      {value && !(def.enum ?? []).includes(value) && <option value={value}>{value}</option>}
                    </select>
                  </div>);
        })}
              
              {(Object.keys(vocab.retired_axes ?? {}) as RetiredAxisKey[]).map((key) => {
            const value = String(card[key] ?? '');
            if (!value)
                return null;
            return (<div key={key}>
                    <div style={labelStyle}>{`${t(`axis.${key}`)} · ${t('axis.retired')}`}</div>
                    <select value={value} onChange={(e) => saveField({ [key]: e.target.value })} style={selectStyle}>
                      <option value="">{t('axis.none')}</option>
                      <option value={value}>{value}</option>
                    </select>
                  </div>);
        })}
              
              {(vocab.detail_fields ?? []).map((detail) => (<div key={detail.key} style={{ gridColumn: '1 / -1' }}>
                  <Field label={`${detail.label} · ${t('card.written_from_brief')}`} value={String(card[detail.key] ?? '')} placeholder={detail.placeholder} title={t('card.rewritten_note')} autoGrow onSave={(v) => saveField({ [detail.key]: v })}/>
                </div>))}
              <div style={{ gridColumn: '1 / -1' }}>
                
                <Field label={t('card.same_every_render')} value={card.anchor} placeholder={t('card.anchor_placeholder')} title={t('card.rewritten_note')} autoGrow onSave={(v) => saveField({ anchor: v })}/>
              </div>
            </fieldset>

            <EntityAttributes entity={card} kind="card" onSave={saveField} onAdopt={setCard} omit={gridAttributes.map(([key]) => key)}/>
            <SoulEditor card={card} onSave={saveField} open={soulPanel} setOpen={setSoulPanel}/>

            
            <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'nowrap' }}>
              <PlateAction plate={card.plate} busyLane={busyLane} disabled={!ready} onGenerate={generate} onRegenerate={regenerate}/>
              <RecipePicker value={card.recipe_id} locked={locked} kind="portrait" title={t('card.applies_to_portrait')} onPick={async (recipeId) => {
            const updated = await action(() => api.put<Card>(`/api/cards/${card.id}/recipe`, { recipe_id: recipeId }));
            if (updated)
                setCard(updated);
        }}/>
            </div>

            <OutfitStrip card={card}/>

            <div style={{ display: 'flex', gap: 16, alignItems: 'center', borderTop: `1px solid ${cream(0.12)}`, paddingTop: 14 }}>
              <div style={{ flex: 1 }}/>
              <ArchiveButton what={card.name || t('plate.this_card')} onConfirm={() => action(() => api.del<{
            cascade: string;
        }>(`/api/cards/${card.id}`)).then((res) => {
            if (!res)
                return;
            flash(res.cascade);
            setOpenCardId(null);
        })}/>
            </div>
          </div>
        </div>
      </div>

      {briefOpen && (<BriefDialog kicker={t('card.brief_title', { subject: vocab.noun.toUpperCase() })} title={card.name} value={card.brief} cacheKey={card.id} busy={locked} onRun={runBrief} onClose={() => setBriefOpen(false)}/>)}
      {lab && <></>}
      {zoom && currentRender && (<Lightbox render={currentRender} caption={card.name} prompt={card.prompt} onClose={() => setZoom(false)}/>)}
      
      {lookId && <LookLightbox slides={cardSlides(card)} lookId={lookId}/>}
    </div>);
}
const CHIP_GAP = 7;
const chipBase: React.CSSProperties = {
    cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 7,
    font: `9px ${mono}`, letterSpacing: '.12em', color: cream(0.7),
    background: 'rgba(10,8,7,.4)', border: `1px solid ${cream(0.16)}`,
    borderRadius: 99, padding: '4px 12px 4px 5px', whiteSpace: 'nowrap',
    flex: 'none',
};
const flatChip: React.CSSProperties = { ...chipBase, padding: '5px 12px' };
function SetChip({ scene, onClick, measuring = false, coverPath = null, }: {
    scene: Scene;
    onClick: () => void;
    coverPath?: string | null;
    measuring?: boolean;
}) {
    const cover = measuring
        ? null
        : scene.cover?.file_path ?? coverPath
            ?? scene.images.find((i) => i.current_render)?.current_render?.file_path ?? null;
    return (<div onClick={onClick} title={scene.title} style={chipBase}>
      {cover ? (<img src={thumbUrl(cover, 'wall')} alt="" loading="lazy" style={{ width: 17, height: 22, objectFit: 'cover', borderRadius: 2, display: 'block', flex: 'none' }}/>) : (<div style={{ width: 17, height: 22, borderRadius: 2, flex: 'none', background: placeholderGrad(scene.id + scene.title) }}/>)}
      <span style={{ maxWidth: 128, overflow: 'hidden', textOverflow: 'ellipsis' }}>
        {scene.title.toUpperCase()}
      </span>
    </div>);
}
function useSetCovers(card: Card, herSets: Scene[]): Map<string, string> {
    const [covers, setCovers] = useState<Map<string, string>>(new Map());
    const key = herSets.map((scene) => `${scene.id}:${scene.latest_render ?? ''}`).join();
    useEffect(() => {
        if (!herSets.length)
            return;
        const controller = new AbortController();
        const query = new URLSearchParams({ category: card.category, cast: card.id,
            summary: 'true', limit: '200', render_state: 'all' }).toString();
        api.get<{
            scenes: Scene[];
        }>(`/api/scenes?${query}`, { priority: 'background', signal: controller.signal })
            .then((page) => setCovers(new Map(page.scenes
            .filter((scene) => scene.cover?.file_path)
            .map((scene) => [scene.id, scene.cover!.file_path]))))
            .catch(() => undefined);
        return () => controller.abort();
    }, [card.id, card.category, key]);
    return covers;
}
function SetNav({ card, herSets, siblings, here, step, }: {
    card: Card;
    herSets: Scene[];
    siblings: number;
    here: number;
    step: (delta: number) => void;
}) {
    const { vocab, setOpenCardId, setSceneDrawerId, navigate, action, requestAttributes } = useStore();
    const covers = useSetCovers(card, herSets);
    const rail = useRef<HTMLDivElement | null>(null);
    const ghost = useRef<HTMLDivElement | null>(null);
    const [fit, setFit] = useState(herSets.length);
    const signature = herSets.map((scene) => scene.id).join();
    useLayoutEffect(() => {
        const railEl = rail.current;
        const ghostEl = ghost.current;
        if (!railEl || !ghostEl)
            return;
        let live = true;
        const measure = () => {
            const chips = Array.from(ghostEl.children) as HTMLElement[];
            if (!live || chips.length === 0)
                return;
            const more = chips[chips.length - 1]!.offsetWidth + CHIP_GAP;
            const sets = chips.slice(0, -1);
            const width = railEl.clientWidth;
            let used = 0;
            let count = 0;
            for (const chip of sets) {
                const next = used + chip.offsetWidth + (count > 0 ? CHIP_GAP : 0);
                const rest = sets.length - count - 1;
                if (next + (rest > 0 ? more : 0) > width)
                    break;
                used = next;
                count++;
            }
            setFit(count);
        };
        measure();
        document.fonts?.ready.then(measure).catch(() => undefined);
        const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
        observer?.observe(railEl);
        return () => {
            live = false;
            observer?.disconnect();
        };
    }, [signature]);
    const label = card.name || t('wall.unnamed');
    const openSet = (scene: Scene) => navigate({ page: 'scenes', openCardId: null, setViewId: scene.id, sceneCast: [card.id] }, label);
    const herBoard = () => navigate({ page: 'scenes', openCardId: null, setViewId: null, sceneCast: [card.id] }, label);
    const newSet = async () => {
        const attributes = await requestAttributes('scene');
        if (!attributes)
            return;
        return action(async () => {
            const created = await api.post<Scene>('/api/scenes', { category: card.category, attributes });
            setSceneDrawerId(created.id);
            return api.put<Scene>(`/api/scenes/${created.id}/cast`, {
                base_rev: created.rev,
                cast: [castEntry(card)],
            });
        });
    };
    const hidden = herSets.length - fit;
    const stepBtn: React.CSSProperties = {
        ...ghostBtn, padding: '5px 10px', font: `12px ${mono}`,
        color: cream(0.6), background: 'rgba(10,8,7,.35)',
    };
    return (<div style={{
            position: 'relative', zIndex: 2,
            display: 'flex', alignItems: 'center', gap: 12,
            padding: '9px 20px', borderBottom: `1px solid ${cream(0.12)}`,
            background: 'rgba(14,11,9,.72)', backdropFilter: 'blur(9px)',
        }}>
      <div onClick={() => setOpenCardId(null)} style={{ ...ghostBtn, padding: '6px 13px', font: `600 9px ${mono}`, letterSpacing: '.16em', color: cream(0.7), flex: 'none' }}>
        ← {vocab?.wall_title.toUpperCase()}
      </div>

      <div ref={rail} style={{ position: 'relative', flex: 1, minWidth: 0, overflow: 'hidden', display: 'flex', alignItems: 'center', gap: CHIP_GAP }}>
        {herSets.slice(0, fit).map((scene) => (<SetChip key={scene.id} scene={scene} coverPath={covers.get(scene.id) ?? null} onClick={() => openSet(scene)}/>))}
        {hidden > 0 && (<div onClick={herBoard} title={t('card.her_sets_hint')} style={flatChip}>
            {t('card.sets_more', { n: hidden })}
          </div>)}
        
        <div ref={ghost} aria-hidden style={{
            position: 'absolute', left: 0, top: 0, width: 'max-content',
            display: 'flex', gap: CHIP_GAP, visibility: 'hidden', pointerEvents: 'none',
        }}>
          {herSets.map((scene) => (<SetChip key={scene.id} scene={scene} measuring onClick={() => undefined}/>))}
          <div style={flatChip}>{t('card.sets_more', { n: herSets.length })}</div>
        </div>
      </div>

      {card.age_ok && (<div onClick={newSet} title={t('card.new_set_hint')} style={{ ...flatChip, borderStyle: 'dashed', borderColor: cream(0.28), color: cream(0.78) }}>
          + {t('card.new_set')}
        </div>)}

      
      <DropOutCTA context={{ kind: 'card', cardId: card.id }} style={{ padding: '5px 12px' }}/>

      
      {siblings > 1 && here >= 0 && (<>
          <div style={{ width: 1, height: 22, background: cream(0.14), flex: 'none' }}/>
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, flex: 'none' }}>
            <div onClick={() => step(-1)} title={t('card.previous')} style={stepBtn}>‹</div>
            <div title={t('card.esc_back')} style={{ font: `8.5px ${mono}`, letterSpacing: '.14em', color: cream(0.4), minWidth: 58, textAlign: 'center' }}>
              {here + 1}/{siblings}
            </div>
            <div onClick={() => step(1)} title={t('card.next')} style={stepBtn}>›</div>
          </div>
        </>)}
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
            borderRadius: 7, padding: '11px 14px',
            display: 'flex', alignItems: 'center', gap: 12,
            opacity: locked || disabled ? 0.5 : 1,
        }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={labelStyle}>{t('card.brief')}</div>
        <div style={{
            font: empty ? `12px ${sans}` : `italic 400 14.5px/1.45 ${serif}`,
            color: empty ? cream(0.4) : CREAM,
            marginTop: 4,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>
          {empty ? t('card.write_brief') : brief}
        </div>
      </div>
      <span style={{ font: `600 8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.55), flex: 'none' }}>
        {empty ? t('action.write') : t('action.edit')}
      </span>
    </button>);
}
function OutfitStrip({ card }: {
    card: Card;
}) {
    const { vocab, setWriter, setLookId, action, requestAttributes, flash, refresh } = useStore();
    const outfits = card.outfits ?? [];
    const [picking, setPicking] = useState(false);
    const addOutfit = async () => {
        const attributes = await requestAttributes('outfit');
        if (!attributes)
            return;
        return action(async () => {
            const created = await api.post<Outfit>(`/api/cards/${card.id}/outfits`, { name: '', attributes });
            setWriter({ cardId: card.id, outfitId: created.id });
            return created;
        });
    };
    return (<div>
      <div style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.5), marginBottom: 12 }}>
        {vocab?.wardrobe_label} — {outfits.length}
      </div>
      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
        {outfits.map((outfit, i) => {
            const latest = outfit.renders?.length
                ? outfit.renders[outfit.renders.length - 1]!.file_path
                : null;
            return (<div key={outfit.id} onClick={() => (outfit.renders?.length
                    ? setLookId(outfit.id)
                    : setWriter({ cardId: card.id, outfitId: outfit.id }))} onContextMenu={(ev) => contextMenu(ev, [
                    { label: t('menu.open'), onClick: () => setWriter({ cardId: card.id, outfitId: outfit.id }) },
                    card.age_ok && { label: t('outfit.new_set'),
                        onClick: () => setWriter({ cardId: card.id, outfitId: outfit.id, newSet: true }) },
                    card.age_ok && { label: t('menu.another'), onClick: () => {
                            void action(() => anotherLike(card, outfit.id)).then((res) => { if (res)
                                flash(t('action.queued')); });
                        } },
                    null,
                    { label: t('action.archive'), confirm: true, onClick: () => {
                            void action(() => api.del<{
                                cascade: string;
                            }>(`/api/outfits/${outfit.id}`)).then((res) => { if (res)
                                flash(res.cascade); });
                        } },
                ])} style={{
                    cursor: 'pointer', background: '#F8F5EE', padding: '7px 7px 0',
                    boxShadow: '0 10px 22px rgba(0,0,0,.5)', transform: `rotate(${[-2, 1.5, -1, 2][i % 4]}deg)`,
                    position: 'relative',
                }}>
              <Frame src={latest} seed={outfit.id + outfit.name} alt={outfit.name} tier="wall" style={{ width: 88, height: 108 }}/>
              {outfit.plate?.stale && outfit.plate.has_prompt && (<div title={t('plate.brief_changed_line')} style={{
                        position: 'absolute', top: 11, right: 11, width: 8, height: 8,
                        borderRadius: 99, background: AMBER, boxShadow: '0 0 0 2px rgba(248,245,238,.9)',
                    }}/>)}
              <div title={outfit.name || undefined} style={{
                    font: `italic 500 11.5px ${serif}`, color: '#2A241E', textAlign: 'center',
                    padding: '6px 0 8px', maxWidth: 88,
                    display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical',
                    overflow: 'hidden', overflowWrap: 'anywhere',
                }}>
                {outfit.name || '—'}
              </div>
            </div>);
        })}
        {picking && (<LookPicker card={card} onClose={() => setPicking(false)} onManual={() => { setPicking(false); void addOutfit(); }}/>)}
        <div onClick={() => setPicking(true)} onContextMenu={(ev) => contextMenu(ev, wardrobeRows(card, vocab, { action, flash, refresh }, () => setPicking(true)))} style={{ cursor: 'pointer', border: `1px dashed ${cream(0.3)}`, width: 88, height: 140, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <span style={{ font: `300 22px ${serif}`, color: cream(0.5) }}>+</span>
        </div>
      </div>
    </div>);
}
