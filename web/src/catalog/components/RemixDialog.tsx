import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { findImage, useStore } from '../store';
import type { Scene, SceneImage } from '../types';
import { AMBER, CREAM, cream, disabledBtn, mono, primaryBtn, sans, serif, } from '../ui';
import { HoverPlate } from './plate';
const SORT_KEY = 'castden.remix_sort';
const GROUP_KEY = 'castden.remix_group';
const LAST_SET_KEY = 'castden.remix_last_set';
const RECENT = 5;
type Sort = 'updated' | 'created' | 'title';
const label: React.CSSProperties = {
    font: `8px ${mono}`, letterSpacing: '.22em', color: cream(0.35),
};
const activityOf = (scene: Scene) => (scene.latest_render || '') > scene.updated_at
    ? (scene.latest_render as string)
    : scene.updated_at;
export interface Remixed {
    id: string;
    scene_id: string;
    position: number;
    job?: {
        id: string;
    } | null;
}
export function RemixDialog({ imageId, onClose, onRemixed, }: {
    imageId: string;
    onClose: () => void;
    onRemixed: (remixed: Remixed, target: Scene) => void;
}) {
    const { scenes, action } = useStore();
    const [busy, setBusy] = useState(false);
    const [query, setQuery] = useState('');
    const [modelId, setModelId] = useState<string | null>(null);
    const [targetId, setTargetId] = useState<string | null>(() => localStorage.getItem(LAST_SET_KEY));
    const [expanded, setExpanded] = useState(false);
    const [locationId, setLocationId] = useState<string | null>(null);
    const [sort, setSort] = useState<Sort>(() => (localStorage.getItem(SORT_KEY) as Sort) || 'updated');
    const [grouped, setGrouped] = useState(() => localStorage.getItem(GROUP_KEY) === '1');
    useEscapeLayer(!busy, onClose);
    const pickSort = (next: Sort) => {
        localStorage.setItem(SORT_KEY, next);
        setSort(next);
    };
    const toggleGrouped = () => {
        setExpanded(true);
        setGrouped((on) => {
            localStorage.setItem(GROUP_KEY, on ? '0' : '1');
            return !on;
        });
    };
    const [sourceDetail, setSourceDetail] = useState<{
        scene: Scene;
        image: SceneImage;
    } | null>(null);
    useEffect(() => {
        let cancelled = false;
        api.get<SceneImage>(`/api/images/${imageId}`).then(async (image) => {
            const scene = await api.get<Scene>(`/api/scenes/${image.scene_id}`);
            if (!cancelled)
                setSourceDetail({ scene, image });
        }).catch(() => undefined);
        return () => { cancelled = true; };
    }, [imageId]);
    const found = useMemo(() => findImage(scenes, imageId) ?? sourceDetail, [scenes, imageId, sourceDetail]);
    const source: SceneImage | null = found?.image ?? null;
    const sourceScene: Scene | null = found?.scene ?? null;
    const castable = useMemo(() => scenes.filter((scene) => scene.cast.length > 0 && !scene.gate), [scenes]);
    const models = useMemo(() => {
        const seen = new Map<string, {
            id: string;
            name: string;
            render: string | null;
            n: number;
        }>();
        for (const scene of castable) {
            for (const member of scene.cast) {
                const row = seen.get(member.card_id);
                if (row)
                    row.n += 1;
                else
                    seen.set(member.card_id, {
                        id: member.card_id, name: member.card_name,
                        render: member.card_render, n: 1,
                    });
            }
        }
        return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
    }, [castable]);
    const sorted = useMemo(() => {
        const needle = query.trim().toLowerCase();
        const cut = castable
            .filter((scene) => !modelId || scene.cast.some((m) => m.card_id === modelId))
            .filter((scene) => {
            if (!needle)
                return true;
            return (scene.title.toLowerCase().includes(needle)
                || String(scene.set_no).includes(needle)
                || scene.cast.some((m) => m.card_name.toLowerCase().includes(needle)));
        });
        return [...cut].sort((a, b) => {
            if (sort === 'title')
                return a.title.localeCompare(b.title);
            if (sort === 'created')
                return b.created_at.localeCompare(a.created_at);
            return activityOf(b).localeCompare(activityOf(a));
        });
    }, [castable, modelId, query, sort]);
    const shortlist = useMemo(() => {
        const byActivity = [...sorted].sort((a, b) => activityOf(b).localeCompare(activityOf(a)));
        const byCreated = [...sorted].sort((a, b) => b.created_at.localeCompare(a.created_at));
        const picked: Scene[] = [];
        const seen = new Set<string>();
        const add = (scene: Scene | undefined) => {
            if (!scene || seen.has(scene.id))
                return;
            seen.add(scene.id);
            picked.push(scene);
        };
        add(sorted.find((scene) => scene.id === targetId));
        byActivity.slice(0, RECENT).forEach(add);
        byCreated.slice(0, RECENT).forEach(add);
        return picked;
    }, [sorted, targetId]);
    const visible = expanded ? sorted : shortlist;
    const hiddenCount = sorted.length - visible.length;
    const bands = useMemo(() => {
        if (!grouped)
            return null;
        const out = new Map<string, {
            id: string;
            name: string;
            render: string | null;
            scenes: Scene[];
        }>();
        for (const scene of sorted) {
            for (const member of scene.cast) {
                if (modelId && member.card_id !== modelId)
                    continue;
                const band = out.get(member.card_id);
                if (band)
                    band.scenes.push(scene);
                else
                    out.set(member.card_id, {
                        id: member.card_id, name: member.card_name,
                        render: member.card_render, scenes: [scene],
                    });
            }
        }
        return [...out.values()].sort((a, b) => sort === 'title'
            ? a.name.localeCompare(b.name)
            : (b.scenes[0] ? sortKey(b.scenes[0], sort) : '')
                .localeCompare(a.scenes[0] ? sortKey(a.scenes[0], sort) : ''));
    }, [sorted, grouped, modelId, sort]);
    const target = castable.find((scene) => scene.id === targetId) ?? null;
    const locations = target?.locations ?? [];
    const pick = (scene: Scene) => {
        setTargetId(scene.id);
        localStorage.setItem(LAST_SET_KEY, scene.id);
        setLocationId(null);
    };
    const go = () => {
        if (busy || !target)
            return;
        setBusy(true);
        return action(async () => {
            const remixed = await api.post<Remixed>(`/api/images/${imageId}/remix`, {
                scene_id: target.id,
                location_id: locationId,
            });
            onRemixed(remixed, target);
            return remixed;
        }).finally(() => setBusy(false));
    };
    return (<div onClick={() => !busy && onClose()} style={{
            position: 'fixed', inset: 0, zIndex: 95, background: 'rgba(6,5,4,.82)',
            display: 'grid', placeItems: 'center', padding: 24,
        }}>
      <div onClick={(e) => e.stopPropagation()} style={{
            width: 'min(780px, 94vw)', maxHeight: 'calc(100vh - 48px)', overflowY: 'auto',
            background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.7)', padding: '20px 22px 18px',
            display: 'flex', flexDirection: 'column', gap: 13, boxSizing: 'border-box',
        }}>
        <div>
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.4) }}>
            {t('remix.eyebrow')}
            {source && sourceScene
            ? ` — ${t('remix.img_n', { n: source.position + 1 })} · ${sourceScene.title.toUpperCase()}`
            : ''}
          </div>
          <div style={{ font: `italic 500 22px ${serif}`, color: CREAM, marginTop: 3 }}>
            {t('remix.question')}
          </div>
        </div>

        
        <div style={{
            border: `1px solid ${cream(0.12)}`, borderLeft: `2px solid ${CREAM}`,
            borderRadius: 6, padding: '9px 12px',
            display: 'flex', flexDirection: 'column', gap: 5,
        }}>
          <div style={label}>{t('remix.moves')}</div>
          {source?.camera && (<div style={{ font: `10.5px ${mono}`, color: cream(0.62) }}>{source.camera}</div>)}
          <div style={{ font: `12.5px/1.5 ${sans}`, color: CREAM }}>
            {source?.beat?.trim() || t('remix.no_beat')}
          </div>
        </div>

        
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input value={query} onChange={(e) => { setQuery(e.target.value); setExpanded(true); }} placeholder={t('remix.search')} disabled={busy} style={{
            flex: '1 1 180px', minWidth: 150, background: '#161311',
            border: `1px solid ${cream(0.18)}`, borderRadius: 5, color: CREAM,
            font: `11px ${mono}`, padding: '6px 9px', boxSizing: 'border-box',
        }}/>
          <select value={modelId ?? ''} onChange={(e) => { setModelId(e.target.value || null); setExpanded(true); }} disabled={busy} style={{
            flex: '0 1 200px', background: '#161311',
            border: `1px solid ${modelId ? CREAM : cream(0.18)}`, borderRadius: 5,
            color: modelId ? CREAM : cream(0.6), font: `11px ${mono}`,
            padding: '6px 8px', boxSizing: 'border-box',
        }}>
            <option value="">{t('remix.all_models')}</option>
            {models.map((model) => (<option key={model.id} value={model.id}>
                {model.name} · {model.n}
              </option>))}
          </select>
        </div>

        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          <Pill on={sort === 'updated'} busy={busy} onClick={() => pickSort('updated')}>
            {t('remix.sort_updated')}
          </Pill>
          <Pill on={sort === 'created'} busy={busy} onClick={() => pickSort('created')}>
            {t('remix.sort_created')}
          </Pill>
          <Pill on={sort === 'title'} busy={busy} onClick={() => pickSort('title')}>
            {t('remix.sort_az')}
          </Pill>
          <div style={{ width: 1, height: 16, background: cream(0.14), margin: '0 3px' }}/>
          <Pill on={grouped} busy={busy} onClick={toggleGrouped}>
            {t('remix.group_model')}
          </Pill>
          <div style={{ marginLeft: 'auto', font: `9px ${mono}`, letterSpacing: '.12em', color: cream(0.35) }}>
            {expanded || bands
            ? t('remix.n_sets', { n: sorted.length })
            : t('remix.n_of', { n: visible.length, total: sorted.length })}
          </div>
        </div>

        <div onScroll={(e) => {
            if (expanded)
                return;
            const el = e.currentTarget;
            if (el.scrollTop + el.clientHeight >= el.scrollHeight - 40)
                setExpanded(true);
        }} style={{
            maxHeight: 320, overflowY: 'auto',
            border: `1px solid ${cream(0.1)}`, borderRadius: 6,
            display: 'flex', flexDirection: 'column',
        }}>
          {sorted.length === 0 && (<div style={{ font: `12px ${sans}`, color: cream(0.4), padding: '14px 13px' }}>
              {t('remix.no_sets')}
            </div>)}
          {bands
            ? bands.map((band) => (<div key={band.id}>
                <div style={{
                    position: 'sticky', top: 0, zIndex: 1, background: '#221E1A',
                    borderBottom: `1px solid ${cream(0.1)}`,
                    padding: '6px 11px', display: 'flex', alignItems: 'center', gap: 8,
                }}>
                  <HoverPlate src={band.render} seed={band.id} label={band.name} width={20} height={25}/>
                  <span style={{ font: `600 9px ${mono}`, letterSpacing: '.16em', color: CREAM }}>
                    {band.name.toUpperCase()}
                  </span>
                  <span style={{ font: `9px ${mono}`, color: cream(0.32) }}>
                    {t('remix.n_sets', { n: band.scenes.length })}
                  </span>
                </div>
                {band.scenes.map((scene) => (<SetRow key={scene.id} scene={scene} on={scene.id === targetId} busy={busy} onClick={() => pick(scene)}/>))}
              </div>))
            : visible.map((scene) => (<SetRow key={scene.id} scene={scene} on={scene.id === targetId} busy={busy} onClick={() => pick(scene)}/>))}
          
          {!bands && hiddenCount > 0 && (<div onClick={() => setExpanded(true)} style={{
                cursor: 'pointer', padding: '9px 11px', textAlign: 'center',
                font: `500 9px ${mono}`, letterSpacing: '.14em', color: cream(0.45),
                background: cream(0.03),
            }}>
              {t('remix.show_all', { n: hiddenCount })}
            </div>)}
        </div>

        
        {target && locations.length > 1 && (<div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <div style={label}>{t('remix.where')}</div>
            {locations.map((loc) => (<Pill key={loc.id} on={locationId === loc.id} busy={busy} onClick={() => setLocationId(loc.id)}>
                {loc.name.toUpperCase()}
              </Pill>))}
          </div>)}

        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ flex: 1, font: `11px ${sans}`, color: target ? cream(0.5) : cream(0.32) }}>
            {target ? t('remix.chain', { title: target.title }) : t('remix.pick_a_set')}
          </div>
          <button onClick={() => !busy && onClose()} style={{
            background: 'transparent', border: `1px solid ${cream(0.2)}`,
            borderRadius: 99, color: cream(0.6), font: `9px ${mono}`,
            letterSpacing: '.16em', padding: '9px 16px', cursor: 'pointer',
        }}>{t('action.cancel')}</button>
          <button onClick={go} disabled={busy || !target} style={busy || !target ? disabledBtn : primaryBtn}>{busy ? t('remix.working') : t('remix.go')}</button>
        </div>
      </div>
    </div>);
}
function sortKey(scene: Scene, sort: Sort): string {
    if (sort === 'title')
        return scene.title;
    if (sort === 'created')
        return scene.created_at;
    return activityOf(scene);
}
function Pill({ on, busy, onClick, children, }: {
    on: boolean;
    busy: boolean;
    onClick: () => void;
    children: React.ReactNode;
}) {
    return (<div onClick={() => !busy && onClick()} style={{
            cursor: busy ? 'default' : 'pointer', font: `600 8.5px ${mono}`,
            letterSpacing: '.14em', whiteSpace: 'nowrap',
            color: on ? '#161311' : cream(0.55),
            background: on ? CREAM : 'transparent',
            border: `1px solid ${on ? CREAM : cream(0.2)}`,
            borderRadius: 99, padding: '5px 11px',
            opacity: busy ? 0.4 : 1,
        }}>
      {children}
    </div>);
}
function SetRow({ scene, on, busy, onClick, }: {
    scene: Scene;
    on: boolean;
    busy: boolean;
    onClick: () => void;
}) {
    return (<div onClick={() => !busy && onClick()} style={{
            cursor: busy ? 'default' : 'pointer',
            background: on ? cream(0.08) : 'transparent',
            borderLeft: `2px solid ${on ? AMBER : 'transparent'}`,
            borderBottom: `1px solid ${cream(0.07)}`,
            padding: '8px 11px', display: 'flex', alignItems: 'center', gap: 10,
        }}>
      <div style={{ display: 'flex', gap: 4 }}>
        {scene.cast.map((member) => (<React.Fragment key={member.card_id}>
            <HoverPlate src={member.card_render} seed={member.card_id} label={member.card_name} width={24} height={30}/>
            {member.outfit_id && (<HoverPlate src={member.outfit_render} seed={member.outfit_id} label={member.outfit_name ?? ''} width={24} height={30} peek={420}/>)}
          </React.Fragment>))}
      </div>
      <div style={{ minWidth: 0, flex: 1 }}>
        <div style={{
            font: `12.5px ${sans}`, color: on ? CREAM : cream(0.8),
            whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
        }}>
          {scene.title}
        </div>
        <div style={{
            font: `9px ${mono}`, letterSpacing: '.07em', color: cream(0.36),
            marginTop: 2, whiteSpace: 'nowrap', overflow: 'hidden',
            textOverflow: 'ellipsis',
        }}>
          {String(scene.set_no).padStart(6, '0')}
          {' · '}
          {scene.cast.map((m) => m.card_name).join(', ')}
          {scene.locations.length > 0 && ` · ${scene.locations[0]!.name}`}
        </div>
      </div>
      <div style={{ font: `9px ${mono}`, letterSpacing: '.12em', color: cream(0.35) }}>
        {t('remix.n_shots', { n: scene.image_count })}
      </div>
    </div>);
}
