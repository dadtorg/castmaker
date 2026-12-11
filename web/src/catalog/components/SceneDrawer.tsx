import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { castableCards, useSceneDetail, useStore } from '../store';
import { castEntry, locationIsAuthored, sceneHasTypedSetting, sceneHiddenOffDefault } from '../types';
import type { Card, Location, Outfit, Scene } from '../types';
import { AMBER, CREAM, cream, disabledBtn, drawerShell, ghostBtn, mono, primaryBtn, sans, serif, } from '../ui';
import { ActionBtn, DrawerHeader, Field } from './bits';
import { DropOutCTA } from './DropIn';
import { EntityAttributes } from './AttributeFields';
import { ArchiveButton, BriefDialog, HoverPlate, rememberBrief, rememberedBrief, useStarting } from './plate';
import { RungHint } from './OutfitDrawer';
import { SetupPicker } from './SetupPicker';
import { PromoteLocationPill } from './LocationsWall';
import { PlatePicker, RoomPicker, SetRefHeader, roomOptions } from './CreateFromDialog';
import { findSetRef, matchesQuery } from '../setRef';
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
const dialSelect: React.CSSProperties = {
    ...selectStyle,
    minWidth: 0,
    padding: '6px 4px',
    font: `10.5px ${mono}`,
};
const MORE_KEY = 'castden.scene_more_options';
function readMore(): boolean {
    try {
        return localStorage.getItem(MORE_KEY) === '1';
    }
    catch {
        return false;
    }
}
const labelStyle: React.CSSProperties = {
    font: `8px ${mono}`,
    letterSpacing: '.22em',
    color: cream(0.35),
};
export function SceneDrawer({ sceneId }: {
    sceneId: string;
}) {
    const { scenes, cards, vocab, meta, cat, jobs, setSceneDrawerId, save, action, flash, mergeScene } = useStore();
    const [briefOpen, setBriefOpen] = useState(false);
    const [showEveryone, setShowEveryone] = useState(false);
    const [castSort, setCastSort] = useState<'recent' | 'name' | 'sets'>('recent');
    const [castQuery, setCastQuery] = useState('');
    const [more, setMore] = useState<boolean>(readMore);
    const scene = useSceneDetail(sceneId);
    const hiddenOff = sceneHiddenOffDefault(scene, vocab?.attributes?.scene);
    useEffect(() => {
        if (hiddenOff)
            setMore(true);
    }, [scene?.id, hiddenOff]);
    const writing = jobs.some((j) => j.target_id === sceneId && j.kind === 'scene_direction' &&
        (j.state === 'queued' || j.state === 'running'));
    const [starting, setStarting] = useStarting(writing ? 'writer' : null);
    if (!scene || !vocab)
        return null;
    if (scene.summary)
        return <div style={drawerShell}>{t('app.loading')}</div>;
    const close = () => setSceneDrawerId(null);
    const ready = !scene.gate && scene.cast.length > 0;
    const busy = writing || starting;
    const setStale = scene.set_state?.stale ?? false;
    const rebuild = setStale || scene.set_state?.action === 'regenerate';
    const castable = castableCards(cards, scene, vocab.condition_required !== false);
    const rungs = meta?.intensity_rungs?.[cat] ?? [];
    const hasAttributes = Object.keys(scene.attribute_schema ?? vocab.attributes?.scene ?? {}).length > 0
        || scene.package_status?.compatible === false;
    const toggleMore = () => {
        const next = !more;
        setMore(next);
        try {
            localStorage.setItem(MORE_KEY, next ? '1' : '0');
        }
        catch { }
    };
    const isCast = (card: Card) => scene.cast.some((m) => m.card_id === card.id);
    const dressed = castable.filter((c) => vocab.condition_required === false || c.outfit_count > 0 || isCast(c));
    const setCounts = new Map<string, number>();
    for (const s of scenes) {
        for (const id of new Set(s.cast.map((m) => m.card_id))) {
            setCounts.set(id, (setCounts.get(id) ?? 0) + 1);
        }
    }
    const sortedRest = dressed.filter((card) => !isCast(card));
    if (castSort === 'name') {
        sortedRest.sort((a, b) => (a.name || '\uffff').localeCompare(b.name || '\uffff'));
    }
    else if (castSort === 'sets') {
        sortedRest.sort((a, b) => (setCounts.get(b.id) ?? 0) - (setCounts.get(a.id) ?? 0)
            || (b.created_at || '').localeCompare(a.created_at || ''));
    }
    else {
        sortedRest.sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''));
    }
    const cast = dressed.filter(isCast);
    const folded = !showEveryone;
    const foldedRows = folded ? [...cast, ...sortedRest.slice(0, 3)] : [...cast, ...sortedRest];
    const castRef = findSetRef(castQuery, scenes);
    const searching = castQuery.trim() !== '';
    const castRows = !searching
        ? foldedRows
        : castRef
            ? [...cast, ...sortedRest].filter((card) => castRef.cast.some((m) => m.card_id === card.id && !m.card_archived))
            : [...cast, ...sortedRest].filter((card) => matchesQuery(castQuery, card.name));
    const runBrief = async (brief: string, rewrite: boolean) => {
        setBriefOpen(false);
        setStarting(true);
        const result = await action(() => api.post(`/api/scenes/${scene.id}/write-direction`, {
            brief, base_rev: scene.rev, mode: rewrite ? 'rewrite' : 'fill_empty',
        }));
        if (result === null)
            setStarting(false);
        else
            rememberBrief(cat, brief.trim());
    };
    const sendPatch = async (rev: number, fields: Record<string, unknown>) => {
        const updated = await api.patch<Scene>(`/api/scenes/${scene.id}`, {
            base_rev: rev, ...fields,
        });
        mergeScene(updated);
        return updated;
    };
    const patch = (fields: Record<string, unknown>) => save(() => sendPatch(scene.rev, fields), {
        conflictKind: 'scene', conflictId: scene.id, mine: fields, merged: true,
        retry: (server: Scene) => sendPatch(server.rev, fields),
    });
    const putCast = (cast: {
        card_id: string;
        outfit_id: string | null;
    }[]) => action(() => api.put(`/api/scenes/${scene.id}/cast`, { base_rev: scene.rev, cast }));
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 40 }}>
      <div onClick={close} style={{ position: 'absolute', inset: 0, background: 'rgba(8,6,5,.55)' }}/>
      <div style={{ ...drawerShell, width: 440 }}>
        <DrawerHeader kicker={`${t('scenes.new')} — ${vocab.label}`} title={scene.title} onClose={close}/>

        
        <div key={scene.id} style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 16 }}>
          
          <div style={labelStyle}>{t('scene.settings_you_decide')}</div>
          <div style={{ display: 'grid', gridTemplateColumns: '1.3fr 1.7fr .7fr .7fr', gap: '12px 10px' }}>
            <div style={{ minWidth: 0 }}>
              <div style={labelStyle}>{t('scene.style')}</div>
              <select value={scene.style} title={scene.style} onChange={(e) => patch({ style: e.target.value })} style={dialSelect}>
                {vocab.styles.map((option) => (<option key={option} value={option}>{option}</option>))}
                {scene.style && !vocab.styles.includes(scene.style) && <option value={scene.style}>{scene.style}</option>}
              </select>
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={labelStyle}>{vocab.ladder_words?.name || t('scene.intensity')}</div>
              <select value={scene.intensity} onChange={(e) => patch({ intensity: Number(e.target.value) })} style={dialSelect}>
                {[1, 2, 3, 4].map((n) => {
            const rung = rungs.find((r) => r.level === n);
            return <option key={n} value={n}>{rung ? `${n} ${rung.label}` : n}</option>;
        })}
              </select>
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={labelStyle}>{t('scene.frame')}</div>
              <select value={scene.aspect_ratio} onChange={(e) => patch({ aspect_ratio: e.target.value })} style={dialSelect}>
                {vocab.aspect_ratios.map((option) => (<option key={option} value={option}>{option}</option>))}
                {scene.aspect_ratio && !vocab.aspect_ratios.includes(scene.aspect_ratio) && (<option value={scene.aspect_ratio}>{scene.aspect_ratio}</option>)}
              </select>
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={labelStyle}>{t('scene.images')}</div>
              <select value={scene.target_count} onChange={(e) => patch({ target_count: Number(e.target.value) })} style={dialSelect}>
                {Array.from({ length: 12 }, (_, i) => i + 1).map((n) => (<option key={n} value={n}>{n}</option>))}
                {!Array.from({ length: 12 }, (_, i) => i + 1).includes(scene.target_count) && (<option value={scene.target_count}>{scene.target_count}</option>)}
              </select>
            </div>
          </div>


          <RungHint words={vocab.ladder_words} level={scene.intensity}/>
          <div>
            <div style={{ ...labelStyle, marginBottom: 8 }}>{t('scene.cast')}</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {castable.length > 0 && (<input value={castQuery} onChange={(e) => setCastQuery(e.target.value)} onKeyDown={(e) => {
                if (e.key === 'Escape' && castQuery) {
                    e.stopPropagation();
                    setCastQuery('');
                }
            }} placeholder={t('picker.search_set')} style={{
                padding: '7px 10px', boxSizing: 'border-box', width: '100%',
                background: '#161311', color: CREAM, border: `1px solid ${cream(0.18)}`,
                borderRadius: 5, font: `12px 'Archivo', sans-serif`, outline: 'none',
            }}/>)}
              {castRef && (<div style={{ border: `1px solid ${cream(0.12)}`, borderRadius: 6 }}>
                  <SetRefHeader scene={castRef} empty={castRows.length === 0 ? t('picker.set_no_model', { no: castRef.set_no }) : null}/>
                </div>)}
              {castRows.map((card) => (<CastRow key={card.id} card={card} scene={scene} onPut={putCast} via={castRef ?? undefined} noSets={(setCounts.get(card.id) ?? 0) === 0}/>))}
              {searching && !castRef && castRows.length === 0 && (<div style={{ padding: '6px 2px', font: `12px 'Archivo', sans-serif`, color: cream(0.45) }}>{t('picker.no_match')}</div>)}
              
              {!searching && showEveryone && sortedRest.length > 1 && (<div style={{ display: 'flex', gap: 5, paddingTop: 2 }}>
                  {(['recent', 'name', 'sets'] as const).map((k) => (<div key={k} onClick={() => setCastSort(k)} style={{
                    cursor: 'pointer', flex: 1, textAlign: 'center',
                    border: `1px solid ${cream(castSort === k ? 0.4 : 0.15)}`,
                    borderRadius: 99, padding: '5px 0',
                    font: `600 8px ${mono}`, letterSpacing: '.14em',
                    color: cream(castSort === k ? 0.85 : 0.4),
                }}>
                      {t(k === 'recent' ? 'wall.sort_recent' : k === 'name' ? 'wall.sort_name' : 'wall.sort_sets')}
                    </div>))}
                </div>)}
              
              {!searching && (sortedRest.length > 3 || showEveryone) && (<div onClick={() => setShowEveryone(!showEveryone)} style={{
                cursor: 'pointer', border: `1px dashed ${cream(0.22)}`,
                borderRadius: 6, padding: '9px 12px', textAlign: 'center',
                font: `600 8.5px ${mono}`, letterSpacing: '.16em',
                color: cream(0.5),
            }}>
                  {folded
                ? t('scene.cast_show_all', { n: sortedRest.length })
                : t('scene.cast_fold')}
                </div>)}
              {castable.length === 0 && (<div style={{ border: `1px dashed ${cream(0.2)}`, borderRadius: 6, padding: '10px 12px', font: `italic 13px ${serif}`, color: cream(0.4) }}>{t('shot.no_cast_available')}</div>)}
            </div>
          </div>

          
          <div style={{ borderTop: `1px solid ${cream(0.12)}`, paddingTop: 14 }}>
            <BriefButton brief={scene.brief} busy={busy} onOpen={() => setBriefOpen(true)}/>
          </div>

          
          {(scene.plan_faults ?? '').trim() !== '' && (<div style={{ border: `1px solid ${cream(0.18)}`, borderRadius: 6, padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div style={{ font: `600 9px ${mono}`, letterSpacing: '.16em', color: cream(0.55) }}>{t('scene.plan_faults')}</div>
              <div style={{ font: `10.5px/1.5 ${mono}`, color: cream(0.45) }}>{t('scene.plan_faults_hint')}</div>
              {(scene.plan_faults ?? '').split('\n').filter((line) => line.trim() !== '').map((line, i) => (<div key={i} style={{ font: `11px/1.55 ${mono}`, color: CREAM }}>{line}</div>))}
            </div>)}

          
          {(scene.cast_issues?.length ?? 0) > 0 && (<div style={{ border: '1px solid rgba(180,70,60,.5)', background: 'rgba(180,70,60,.12)', borderRadius: 6, padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ font: `600 9px ${mono}`, letterSpacing: '.16em', color: '#E0857B' }}>{t('scene.cast_gap')}</div>
              {scene.cast_issues.map((issue) => (<div key={issue.card_id + issue.kind} style={{ font: `11.5px/1.55 ${mono}`, color: CREAM }}>
                  {issue.message}
                </div>))}
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <ActionBtn onRun={() => action(() => api.post(`/api/scenes/${scene.id}/prune-cast`))} style={{ ...ghostBtn, borderColor: 'rgba(224,133,123,.5)', color: '#E0857B' }}>{t('scene.remove_from_cast')}</ActionBtn>
                <span style={{ font: `9px ${mono}`, color: cream(0.4) }}>
                  {t('scene.then_regenerate')}
                </span>
              </div>
            </div>)}

          {setStale && (<div style={{ border: '1px solid rgba(217,164,65,.4)', background: 'rgba(217,164,65,.1)', borderRadius: 6, padding: '9px 12px', font: `10.5px/1.6 ${mono}`, color: '#D9A441' }}>
              The brief or a setting changed since this set was planned.
              {scene.set_state.rendered_count > 0
                ? ` ${t('scene.regenerating_replaces', { count: scene.set_state.image_count })}`
                : ` ${t('scene.regenerating_replaces', { count: scene.set_state.image_count })}`}
            </div>)}

          
          <div role="button" tabIndex={0} aria-expanded={more} onClick={toggleMore} onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                toggleMore();
            }
        }} title={hiddenOff ? t('scene.more_options_off_default') : undefined} style={{
            cursor: 'pointer', border: `1px dashed ${cream(0.22)}`,
            borderRadius: 6, padding: '9px 12px', textAlign: 'center',
            font: `600 8.5px ${mono}`, letterSpacing: '.16em',
            color: cream(0.5),
        }}>
            {more ? '▾' : '▸'} {more ? t('scene.fewer_options') : t('scene.more_options')}
            {hiddenOff && <span style={{ color: AMBER }}> ●</span>}
          </div>

          {more && (<div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              
              <Field label={t('scene.set_name')} value={scene.title} placeholder={t('scene.name_this_set')} inputStyle={{ font: `500 17px ${serif}` }} onSave={(v) => v.trim() && patch({ title: v.trim() })}/>
              
              <div>
                <div style={{ ...labelStyle, marginBottom: 6 }}>{t('scene.rulebook')}</div>
                <textarea key={scene.rulebook} defaultValue={scene.rulebook} onBlur={(e) => {
                const next = e.target.value.trim();
                if (next !== (scene.rulebook || '').trim())
                    patch({ rulebook: next });
            }} placeholder={t('scene.rulebook_hint')} rows={2} style={{
                width: '100%', resize: 'vertical', background: 'transparent',
                color: CREAM, border: `1px solid ${cream(0.18)}`, borderRadius: 4,
                padding: '8px 10px', font: `11.5px/1.6 ${mono}`,
            }}/>
              </div>
              
              <Locations scene={scene}/>
              <div style={labelStyle}>{t('scene.written_from_brief')}</div>
              <Field label={t('scene.direction')} multiline value={scene.direction} onSave={(v) => patch({ direction: v })}/>
              <Field label={t('scene.progression')} value={scene.progression} onSave={(v) => patch({ progression: v })}/>
              {hasAttributes && (<EntityAttributes entity={scene} kind="scene" onSave={patch} onAdopt={mergeScene}/>)}
              
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <SetupPicker writer={scene.writer_model} recipe={scene.recipe_id} inherited={(() => {
                const lead = [...scene.cast].sort((a, b) => a.position - b.position)
                    .find((m) => m.card_recipe_id);
                return lead ? { id: lead.card_recipe_id as string, from: lead.card_name } : undefined;
            })()} locked={busy} onPickWriter={(id) => patch({ writer_model: id })} onPickRecipe={(recipeId) => action(() => api.put(`/api/scenes/${scene.id}/recipe`, { recipe_id: recipeId }))}/>
                <span style={{ font: `9px ${mono}`, color: cream(0.4) }}>{t('scene.setup_hint')}</span>
              </div>
              
              {(scene.set_variant_options ?? []).length > 0 && (<div style={{ minWidth: 0 }}>
                  <div style={labelStyle}>{t('scene.set_variant')}</div>
                  <select value={scene.set_variant ?? ''} disabled={busy} onChange={(e) => patch({ set_variant: e.target.value })} style={dialSelect}>
                    <option value="">{t('scene.set_variant_none')}</option>
                    {(scene.set_variant_options ?? []).map((o) => (<option key={o.name} value={o.name}>{o.label}</option>))}
                    {scene.set_variant && !(scene.set_variant_options ?? []).some((o) => o.name === scene.set_variant) && (<option value={scene.set_variant}>{scene.set_variant}</option>)}
                  </select>
                </div>)}
              
              {scene.pace_read?.climb && scene.pace_read.climb.length > 0 && (<div style={{ minWidth: 0 }}>
                  <div style={labelStyle}>{t('scene.pace_read')}</div>
                  <div style={{ font: `12.5px/1.5 ${sans}`, color: cream(0.75) }}>
                    {scene.pace_read.words ? `“${scene.pace_read.words}”` : t('scene.pace_chosen')}
                    {' · '}{scene.pace_read.climb.join(' · ')}
                  </div>
                </div>)}
              <div style={{ display: 'flex' }}>
                <DropOutCTA context={{ kind: 'scene', sceneId: scene.id }}/>
              </div>
            </div>)}

          <div style={{ display: 'flex', gap: 8, alignItems: 'center', borderTop: `1px solid ${cream(0.12)}`, paddingTop: 14 }}>
            <ActionBtn disabled={!ready || busy} busyLabel={t('action.starting')} style={ready && !busy ? primaryBtn : disabledBtn} onRun={async () => {
            const path = rebuild ? 'regenerate' : 'produce';
            const queued = await action(() => api.post(`/api/scenes/${scene.id}/${path}`));
            if (queued)
                close();
        }}>
              {busy ? t('action.writing') : rebuild ? t('scene.regenerate_set') : t('scene.generate_set')}
            </ActionBtn>
            
            {(scene.set_state?.pending_count ?? 0) > 0 && (<ActionBtn style={{ ...ghostBtn, borderColor: 'rgba(224,133,123,.5)', color: '#E0857B' }} onRun={async () => {
                const out = await action(() => api.post<{
                    cancelled: number;
                    cascade: string;
                }>(`/api/scenes/${scene.id}/stop`));
                if (out)
                    flash(out.cascade);
                return out;
            }}>
                {t('scenes.stop', { n: scene.set_state.pending_count })}
              </ActionBtn>)}
            <div style={{ flex: 1 }}/>
            
            <ArchiveButton what={vocab.scene_word} onConfirm={async () => {
            const done = await action(() => api.del<{
                cascade: string;
            }>(`/api/scenes/${scene.id}`));
            if (!done)
                return;
            flash(done.cascade);
            close();
        }}/>
          </div>
        </div>
      </div>

      {briefOpen && (<BriefDialog kicker={t('card.brief_title', { subject: vocab.scene_word.toUpperCase() })} title={scene.title} value={scene.brief} cacheKey={scene.id} busy={busy} offersRewrite={sceneHasTypedSetting(scene)} remembered={rememberedBrief(cat)} lines={vocab.brief_lines} briefContext={{
                intensity: scene.intensity,
                frames: scene.target_count,
                otype: scene.cast[0]?.outfit_otype,
                attributes: cards.find((c) => c.id === scene.cast[0]?.card_id)?.attributes,
                place: (scene.locations ?? []).some(locationIsAuthored),
                opening: vocab.set_form?.freedom?.dice === 'opening' && !!scene.set_variant
                    && scene.set_variant === vocab.set_form.freedom.variant,
                aspect: scene.aspect_ratio,
            }} onRun={runBrief} onClose={() => setBriefOpen(false)}/>)}
    </div>);
}
function Locations({ scene }: {
    scene: Scene;
}) {
    const { jobs, action, save, scenes } = useStore();
    const elsewhere = useMemo(() => roomOptions(scenes, scene.id), [scenes, scene.id]);
    const takeRoom = (location: Location | null, room: {
        name: string;
        description: string;
    }) => location
        ? patch(location, { name: room.name, description: room.description })
        : action(() => api.post(`/api/scenes/${scene.id}/locations`, room));
    const roomPicker = (location: Location | null) => (<div>
      <RoomPicker room={{
            from_location_id: location?.id ?? '', name: location?.name ?? '',
            description: location?.description ?? '', changed: false, source: 'keep',
        }} elsewhere={elsewhere} busy={false} fixed={false} keepLabel={t('scene.location_from_set')} selfMessage={(no) => t('picker.set_is_this_set', { no })} onPick={(id) => {
            const source = elsewhere.find((option) => option.id === id);
            if (source)
                takeRoom(location, { name: source.name, description: source.description });
        }} onSaved={(place) => takeRoom(location, place)}/>
    </div>);
    const describing = (locationId: string) => jobs.some((j) => j.target_id === locationId && j.kind === 'location_description' &&
        (j.state === 'queued' || j.state === 'running'));
    const send = (id: string, rev: number, fields: Record<string, unknown>) => api.patch<Location>(`/api/locations/${id}`, { base_rev: rev, ...fields });
    const patch = (location: Location, fields: Record<string, unknown>) => save(() => send(location.id, location.rev, fields), {
        conflictKind: 'location', conflictId: location.id, mine: fields,
        retry: (server: Location) => send(location.id, server.rev, fields),
    });
    return (<div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <div style={labelStyle}>{t('scene.location')}</div>
        <div style={{ flex: 1 }}/>
        <span onClick={() => action(() => api.post(`/api/scenes/${scene.id}/locations`, {
            name: '', description: '',
        }))} style={{
            cursor: 'pointer', font: `600 8px ${mono}`, letterSpacing: '.16em',
            color: cream(0.5), border: `1px solid ${cream(0.2)}`,
            borderRadius: 99, padding: '4px 9px',
        }}>+ {t('scene.location_add')}</span>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {scene.locations.map((location) => {
            const named = location.name.trim() !== '';
            const pending = describing(location.id);
            return (<div key={location.id} style={{
                    border: `1px solid ${cream(0.12)}`, borderRadius: 6,
                    padding: '10px 12px', display: 'flex', flexDirection: 'column',
                    gap: 8,
                }}>
              {roomPicker(location)}
              <Field label={t('scene.location_name')} value={location.name} placeholder={t('scene.location_name_hint')} onSave={(v) => patch(location, { name: v.trim() })}/>
              <Field label={t('scene.location_seen')} autoGrow value={location.description} placeholder={t('scene.location_seen_hint')} onSave={(v) => patch(location, { description: v.trim() })}/>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <ActionBtn disabled={!named || pending} busyLabel={t('scene.location_describing')} title={named ? undefined : t('scene.location_name_first')} style={{
                    ...ghostBtn,
                    ...(named && !pending ? null : { color: cream(0.3) }),
                }} onRun={() => action(() => api.post(`/api/locations/${location.id}/write`))}>
                  {pending ? t('scene.location_describing') : t('scene.location_describe')}
                </ActionBtn>
                <div style={{ flex: 1 }}/>
                <PromoteLocationPill location={location}/>
                
                <span onClick={() => action(() => api.del(`/api/locations/${location.id}`))} title={t('scene.location_remove')} style={{
                    cursor: 'pointer', font: `600 9px ${mono}`,
                    color: cream(0.35), padding: '4px 6px',
                }}>×</span>
              </div>
            </div>);
        })}

        {scene.locations.length === 0 && (<div style={{ border: `1px dashed ${cream(0.2)}`, borderRadius: 6, padding: '10px 12px', font: `italic 13px ${serif}`, color: cream(0.4) }}>
            {t('scene.location_none')}
          </div>)}
        {scene.locations.length === 0 && roomPicker(null)}
      </div>

      <div style={{ font: `11px/1.5 'Archivo', sans-serif`, color: cream(0.38), marginTop: 7 }}>
        {t('scene.location_is_yours')}
      </div>
    </div>);
}
function BriefButton({ brief, busy, onOpen, }: {
    brief: string;
    busy: boolean;
    onOpen: () => void;
}) {
    const empty = !brief.trim();
    return (<button type="button" disabled={busy} onClick={onOpen} style={{
            textAlign: 'left', width: '100%', cursor: busy ? 'not-allowed' : 'pointer',
            background: cream(0.04), border: `1px solid ${cream(empty ? 0.28 : 0.14)}`,
            borderStyle: empty ? 'dashed' : 'solid', borderRadius: 7, padding: '10px 13px',
            display: 'flex', alignItems: 'center', gap: 12, opacity: busy ? 0.5 : 1,
        }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={labelStyle}>{t('card.brief')}</div>
        <div style={{
            font: empty ? `12px 'Archivo', sans-serif` : `italic 400 13.5px/1.45 ${serif}`,
            color: empty ? cream(0.4) : CREAM, marginTop: 4,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>
          {empty ? t('scene.write_brief') : brief}
        </div>
      </div>
      <span style={{ font: `600 8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.55), flex: 'none' }}>
        {busy ? t('action.writing') : empty ? t('action.write') : t('action.edit')}
      </span>
    </button>);
}
function CastRow({ card, scene, onPut, noSets, via, }: {
    card: Card;
    scene: Scene;
    onPut: (cast: {
        card_id: string;
        outfit_id: string | null;
    }[]) => void;
    via?: Scene;
    noSets?: boolean;
}) {
    const member = scene.cast.find((m) => m.card_id === card.id);
    const currentCast = scene.cast.map((m) => ({ card_id: m.card_id, outfit_id: m.outfit_id }));
    const toggle = () => {
        if (member)
            onPut(currentCast.filter((m) => m.card_id !== card.id));
        else {
            const worn = via?.cast.find((m) => m.card_id === card.id);
            if (worn?.outfit_id && !worn.outfit_archived)
                onPut([...currentCast, { card_id: card.id, outfit_id: worn.outfit_id }]);
            else
                onPut([...currentCast, castEntry(card)]);
        }
    };
    const headshot = member?.card_render ?? card.current_render?.file_path ?? null;
    return (<div style={{
            display: 'flex', alignItems: 'center', gap: 10, border: `1px solid ${cream(0.1)}`,
            borderRadius: 6, padding: '8px 12px', background: member ? cream(0.04) : 'transparent',
            opacity: noSets && !member ? 0.5 : 1,
        }}>
      <div onClick={toggle} style={{ cursor: 'pointer', width: 14, height: 14, borderRadius: 99, border: `1px solid ${cream(0.4)}`, background: member ? CREAM : 'transparent', flex: 'none' }}/>
      <HoverPlate src={headshot} seed={card.id + card.name} label={card.name} sub="portrait"/>
      <div style={{ flex: 1, minWidth: 0, font: `500 12.5px 'Archivo', sans-serif`, color: CREAM }}>{card.name}</div>
      {member && (<>
          
          <OutfitPicker cardId={card.id} value={member.outfit_id} valueName={member.outfit_name} valueRender={member.outfit_render} onPick={(outfitId) => onPut(currentCast.map((m) => (m.card_id === card.id ? { ...m, outfit_id: outfitId } : m)))}/>
        </>)}
    </div>);
}
function OutfitPicker({ cardId, value, valueName, valueRender, onPick, }: {
    cardId: string;
    value: string | null;
    valueName: string | null;
    valueRender: string | null;
    onPick: (id: string | null) => void;
}) {
    const [options, setOptions] = useState<Outfit[]>([]);
    React.useEffect(() => {
        let alive = true;
        api.get<Card>(`/api/cards/${cardId}`)
            .then((card) => {
            if (alive)
                setOptions(card.outfits ?? []);
        })
            .catch(() => undefined);
        return () => { alive = false; };
    }, [cardId]);
    const chosen = options.find((o) => o.id === value);
    return (<div style={{ width: 170, flex: 'none', marginTop: -5 }}>
      <PlatePicker busy={false} peek={420} selectedName={chosen?.name || valueName || t('createfrom.no_outfit')} selectedRender={chosen?.current_render?.file_path ?? valueRender} selectedSeed={value ?? cardId} allowNone noneLabel={t('createfrom.no_outfit')} options={options.map((outfit) => ({
            id: outfit.id,
            name: outfit.name,
            render: outfit.current_render?.file_path ?? null,
            sub: outfit.otype || null,
        }))} value={value} fromSet={(set) => set.cast
            .filter((m) => m.card_id === cardId && m.outfit_id && !m.outfit_archived)
            .map((m) => m.outfit_id as string)} emptyFromSet={(set) => t('picker.set_no_cloth', { no: set.set_no })} onPick={(id) => onPick(id)}/>
    </div>);
}
