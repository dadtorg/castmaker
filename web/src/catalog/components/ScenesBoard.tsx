import React from 'react';
import { api, thumbUrl } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { useSceneDetail, useStore } from '../store';
import { sceneMembershipRevision, useSceneWindow } from '../sceneWindow';
import { labelRanks, organised } from '../organise';
import { parseSetNumber } from '../urlState';
import { castEntry } from '../types';
import type { GalleryGroup, Scene, SceneImage } from '../types';
import { AMBER, CREAM, cream, ghostBtn, mono, pillOff, pillOn, primaryBtn, serif } from '../ui';
import { Skeleton } from './bits';
import { FilterBar, Pager, TopButton, castOf, pickCast, scrollViewToTop, useDensity, usePaged, useSessionPage, } from './FilterBar';
import { Frame, RecoverableImage, useViewportActivation } from './plate';
import { contextMenu } from './ContextMenu';
import { CreateFromDialog } from './CreateFromDialog';
const DENSITY_KEY = 'castden.board_density';
const PAGE_KEY = 'castden.board_page';
const FULL_PER_PAGE = 10;
const COMPACT_MIN = 150;
const chipStyle: React.CSSProperties = {
    font: `500 8.5px ${mono}`, letterSpacing: '.12em', color: 'rgba(255,255,255,.85)',
    background: 'rgba(10,8,7,.45)', border: '1px solid rgba(255,255,255,.14)',
    padding: '4px 9px', borderRadius: 99,
};
export function tileBorder(image: SceneImage): string {
    switch (image.state) {
        case 'writing':
        case 'rendering':
            return '1px solid #EFE7DB';
        case 'queued':
            return `1px dashed ${cream(0.35)}`;
        case 'error':
            return `1px solid ${AMBER}`;
        case 'rendered':
            return `1px solid ${cream(0.14)}`;
        case 'prompt_ready':
            return `1px dashed ${cream(0.35)}`;
        default:
            return `1px dashed ${cream(0.2)}`;
    }
}
export type RenderStage = 'unstarted' | 'partial' | 'done';
export function renderStage(scene: Scene): RenderStage {
    if (scene.rendered_count === 0)
        return 'unstarted';
    return scene.rendered_count >= scene.image_count ? 'done' : 'partial';
}
export type RenderFilter = 'all' | 'unfinished' | 'unstarted';
const NEXT_FILTER: Record<RenderFilter, RenderFilter> = {
    all: 'unfinished',
    unfinished: 'unstarted',
    unstarted: 'all',
};
export function matchesRenderFilter(scene: Scene, filter: RenderFilter): boolean {
    if (filter === 'all')
        return true;
    const stage = renderStage(scene);
    return filter === 'unstarted' ? stage === 'unstarted' : stage !== 'done';
}
interface SceneWork {
    writing: number;
    generating: number;
    pending: number;
}
export function sceneWork(scene: Scene): SceneWork {
    if (scene.summary && scene.work)
        return scene.work;
    let writing = 0;
    let generating = 0;
    let pending = 0;
    for (const image of scene.images) {
        const job = image.active_job;
        if (job) {
            if (job.lane === 'writer')
                writing += 1;
            else
                generating += 1;
        }
        else if (image.state === 'prompt_ready') {
            pending += 1;
        }
    }
    writing += Math.max(0, (scene.set_state?.pending_count ?? 0) - writing - generating);
    return { writing, generating, pending };
}
function WorkChip({ scene, work, compact, busy, onGenerate, onStop, }: {
    scene: Scene;
    work: SceneWork;
    compact: boolean;
    busy: boolean;
    onGenerate: () => void;
    onStop: () => void;
}) {
    const style: React.CSSProperties = compact
        ? {
            font: `600 7px ${mono}`, letterSpacing: '.12em', borderRadius: 99,
            padding: '2px 6px', background: 'rgba(10,8,7,.72)',
            border: '1px solid rgba(255,255,255,.24)', color: 'rgba(255,255,255,.92)',
            whiteSpace: 'nowrap',
        }
        : { ...chipStyle, fontWeight: 600, background: 'rgba(10,8,7,.5)', border: '1px solid rgba(255,255,255,.2)' };
    if (work.writing || work.generating) {
        const writing = work.writing > 0;
        const inFlight = work.writing + work.generating;
        return (<>
        <span title={writing ? t('scenes.writing_hint') : t('scenes.generating_hint')} style={{
                ...style, color: AMBER, borderColor: 'rgba(217,164,65,.45)',
                animation: 'catPulse 1.4s infinite',
            }}>
          {writing
                ? t('scenes.writing', { n: work.writing })
                : t('scenes.generating', { n: work.generating })}
        </span>
        
        <span onClick={(e) => {
                e.stopPropagation();
                if (!busy)
                    onStop();
            }} title={t('scenes.stop_hint', { n: inFlight })} style={{
                ...style,
                cursor: busy ? 'default' : 'pointer',
                opacity: busy ? 0.5 : 1,
                color: '#E0857B',
                borderColor: 'rgba(224,133,123,.5)',
            }}>
          {compact ? '✕' : t('scenes.stop', { n: inFlight })}
        </span>
      </>);
    }
    if (!work.pending)
        return null;
    if (scene.gate) {
        return (<span title={scene.gate_message ?? undefined} style={{ ...style, color: cream(0.45) }}>
        {t('scenes.held')}
      </span>);
    }
    return (<span onClick={(e) => {
            e.stopPropagation();
            if (!busy)
                onGenerate();
        }} title={t('scenes.generate_hint', { n: work.pending })} style={{ ...style, cursor: busy ? 'default' : 'pointer', opacity: busy ? 0.5 : 1 }}>
      {t('scenes.generate', { n: work.pending })}
    </span>);
}
export function ScenesBoard() {
    const { scenes, cards, gallery, labels, vocab, cat, loaded: _loaded, setSetViewId, setSceneDrawerId, setImageDrawerId, setViewer, action, save, mergeScene, flash, sceneCast, setSceneCast, requestAttributes } = useStore();
    const [createFromId, setCreateFromId] = React.useState<string | null>(null);
    const [versioning, setVersioning] = React.useState<{
        scene: Scene;
        kind: {
            key: string;
            label: string;
        };
    } | null>(null);
    const ranks = React.useMemo(() => labelRanks(labels), [labels]);
    const portrait = vocab?.orientation !== 'landscape';
    const castFilter = sceneCast;
    const setCastFilter = (next: string[] | ((prev: string[]) => string[])) => setSceneCast(typeof next === 'function' ? next(sceneCast) : next);
    const [query, setQuery] = React.useState('');
    const [starredOnly, setStarredOnly] = React.useState(false);
    const [renderFilter, setRenderFilter] = React.useState<RenderFilter>('all');
    const [page, setPage] = useSessionPage(`${PAGE_KEY}.${cat}`);
    const [density, setDensity] = useDensity(DENSITY_KEY, () => {
        setPage(1);
        scrollViewToTop(boardRef.current);
    });
    const compact = density === 'compact';
    const boardRef = React.useRef<HTMLDivElement>(null);
    const [roster, sceneCounts, recency] = React.useMemo(() => {
        const counts = new Map<string, number>();
        const rank = new Map<string, number>();
        scenes.forEach((scene, index) => {
            const score = scenes.length - index;
            for (const id of new Set(scene.cast.map((m) => m.card_id))) {
                counts.set(id, (counts.get(id) ?? 0) + 1);
                if (score > (rank.get(id) ?? 0))
                    rank.set(id, score);
            }
        });
        return [castOf(cards, new Set(counts.keys())), counts, rank] as const;
    }, [cards, scenes]);
    const groupBySceneId = React.useMemo(() => {
        const map = new Map<string, GalleryGroup>();
        for (const group of gallery)
            map.set(group.scene_id, group);
        return map;
    }, [gallery]);
    const catalogueRevision = React.useMemo(() => sceneMembershipRevision(scenes, { starred: starredOnly, render_state: renderFilter, q: query, cast: castFilter }), [scenes, starredOnly, renderFilter, query, castFilter]);
    const windowed = useSceneWindow({ category: cat, cast: castFilter, q: query,
        starred: starredOnly, render_state: renderFilter }, catalogueRevision);
    const shown = React.useMemo(() => {
        const existing = new Map(scenes.map(scene => [scene.id, scene]));
        return Array.from({ length: windowed.total }, (_, index): Scene | null => {
            const item = windowed.items[index];
            if (!item)
                return null;
            const fresh = existing.get(item.id);
            if (!fresh || fresh.rev < item.rev)
                return item;
            return fresh.summary ? { ...item, ...fresh, images: item.images,
                cover: fresh.cover ?? item.cover,
                cover_image: fresh.cover_image ?? item.cover_image } : fresh;
        });
    }, [windowed.items, windowed.total, scenes]);
    const starCount = React.useMemo(() => scenes.reduce((n, scene) => n + (scene.starred ? 1 : 0), 0), [scenes]);
    const stageCounts = React.useMemo(() => {
        let unfinished = 0;
        let unstarted = 0;
        for (const scene of scenes) {
            const stage = renderStage(scene);
            if (stage !== 'done')
                unfinished += 1;
            if (stage === 'unstarted')
                unstarted += 1;
        }
        return { unfinished, unstarted };
    }, [scenes]);
    const star = (scene: Scene) => save(async () => {
        const updated = await api.put<Scene>(`/api/scenes/${scene.id}/star`, { starred: !scene.starred });
        mergeScene(updated);
        return updated;
    }, { merged: true });
    const [generating, setGenerating] = React.useState<string[]>([]);
    const generate = (scene: Scene) => {
        if (generating.includes(scene.id))
            return;
        setGenerating((prev) => [...prev, scene.id]);
        return action(async () => {
            const out = await api.post<{
                queued: number;
                message: string;
            }>(`/api/scenes/${scene.id}/generate-missing`);
            flash(out.queued
                ? t('scenes.generate_queued', { n: out.queued })
                : t('scenes.generate_nothing'));
            return out;
        }).finally(() => setGenerating((prev) => prev.filter((id) => id !== scene.id)));
    };
    const stop = (scene: Scene) => action(async () => {
        const out = await api.post<{
            cancelled: number;
            cascade: string;
        }>(`/api/scenes/${scene.id}/stop`);
        flash(out.cascade);
        return out;
    });
    const paged = usePaged(shown, FULL_PER_PAGE, page);
    const tiles = compact ? shown : paged.slice;
    const newScene = async () => {
        const attributes = await requestAttributes('scene');
        if (!attributes)
            return;
        return action(async () => {
            const created = await api.post<Scene>('/api/scenes', { category: cat, attributes });
            const prefill = castFilter.filter((id) => cards.some((card) => card.id === id && card.age_ok));
            setSceneDrawerId(created.id);
            if (prefill.length === 0)
                return created;
            return api.put<Scene>(`/api/scenes/${created.id}/cast`, {
                base_rev: created.rev,
                cast: prefill.map((card_id) => {
                    const card = cards.find((c) => c.id === card_id);
                    return card ? castEntry(card) : { card_id, outfit_id: null };
                }),
            });
        });
    };
    type Mode = 'merge' | 'delete';
    const [mode, setModeState] = React.useState<Mode | null>(null);
    const [pick, setPick] = React.useState<string[]>([]);
    const [armed, setArmed] = React.useState(false);
    const setMode = (next: Mode | null) => {
        setModeState(next);
        setPick([]);
        setArmed(false);
    };
    const toggle = (id: string) => {
        setArmed(false);
        setPick((current) => current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
    };
    const leaveMode = React.useCallback(() => setMode(null), []);
    useEscapeLayer(!!mode, leaveMode);
    const openBySetNumber = (typed: string) => {
        if (mode)
            return;
        const no = parseSetNumber(typed);
        if (no === null)
            return;
        const hit = scenes.find((scene) => scene.set_no === no);
        if (hit)
            setSetViewId(hit.id);
    };
    React.useEffect(() => {
        setPick((current) => {
            const visible = current.filter((id) => shown.some((s) => s?.id === id));
            return visible.length === current.length ? current : visible;
        });
    }, [shown]);
    const masterRatio = mode === 'merge' && pick.length > 0
        ? scenes.find((s) => s.id === pick[0])?.aspect_ratio ?? ''
        : '';
    const runMerge = () => action(async () => {
        const [master, ...sources] = pick;
        const result = await api.post<Scene & {
            cascade: string;
        }>(`/api/scenes/${master}/merge`, { source_ids: sources });
        setMode(null);
        flash(result.cascade);
        return result;
    });
    const runDelete = () => action(async () => {
        const result = await api.post<{
            cascade: string;
        }>('/api/scenes/bulk-archive', { ids: pick });
        setMode(null);
        flash(result.cascade);
        return result;
    });
    const narrow = (next: () => void) => {
        next();
        setPage(1);
        if (compact)
            scrollViewToTop(boardRef.current);
    };
    const densityToggle = (<div onClick={() => setDensity(compact ? 'full' : 'compact')} title={t('scenes.density_hint')} style={{ ...(compact ? pillOn : pillOff), flex: 'none', whiteSpace: 'nowrap' }}>
      {compact ? `▤ ${t('scenes.density_full')}` : `▦ ${t('scenes.density_compact')}`}
    </div>);
    const starToggle = starCount > 0 && (<div onClick={() => narrow(() => setStarredOnly((on) => !on))} title={t('scenes.starred_hint')} style={{ ...(starredOnly ? pillOn : pillOff), flex: 'none', whiteSpace: 'nowrap' }}>
      {starredOnly ? '★' : '☆'} {t('scenes.starred')} {starCount}
    </div>);
    return (<div ref={boardRef} style={{ padding: '26px 26px 130px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '0 10px 20px', gap: 14 }}>
        <div style={{ font: `500 30px ${serif}` }}>{t('scenes.title')}<span style={{ fontStyle: 'italic', color: cream(0.5) }}>— {vocab?.noun_plural}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.22em', color: cream(0.4) }}>
            {shown.length === scenes.length ? scenes.length : `${shown.length}/${scenes.length}`} SETS
          </div>
          
          {scenes.length > 0 && (<>
              <div onClick={() => {
                if (mode !== 'merge')
                    return setMode('merge');
                if (pick.length >= 2)
                    return runMerge();
                setMode(null);
            }} title={t('scenes.merge_hint')} style={{
                ...(mode === 'merge' ? pillOn : pillOff),
                flex: 'none', whiteSpace: 'nowrap',
            }}>
                ⧉ {mode !== 'merge'
                ? t('scenes.merge')
                : pick.length === 0
                    ? t('scenes.merge_pick_master')
                    : pick.length === 1
                        ? t('scenes.merge_pick_more')
                        : t('scenes.merge_do', { n: pick.length - 1 })}
              </div>
              <div onClick={() => {
                if (mode !== 'delete')
                    return setMode('delete');
                if (pick.length === 0)
                    return setMode(null);
                if (!armed) {
                    setArmed(true);
                    window.setTimeout(() => setArmed(false), 4000);
                    return;
                }
                runDelete();
            }} title={t('scenes.bulk_delete_hint')} style={{
                ...(mode === 'delete' ? pillOn : pillOff),
                flex: 'none', whiteSpace: 'nowrap',
                ...(armed
                    ? { background: '#E0574A', borderColor: '#E0574A', color: '#161311' }
                    : null),
            }}>
                🗑 {mode !== 'delete'
                ? t('scenes.bulk_delete')
                : pick.length === 0
                    ? t('scenes.bulk_delete_pick')
                    : armed
                        ? t('scenes.bulk_delete_confirm', { n: pick.length })
                        : t('scenes.bulk_delete_do', { n: pick.length })}
              </div>
            </>)}
          
          <div onClick={newScene} title={t('scenes.new_hint')} style={{ ...pillOff, flex: 'none', whiteSpace: 'nowrap' }}>
            + {t('scenes.new')}
          </div>
        </div>
      </div>

      <div style={{ margin: '0 10px' }}>
        <FilterBar cards={roster} activeIds={castFilter} sceneCounts={sceneCounts} recency={recency} onToggle={(id, additive) => narrow(() => setCastFilter((f) => pickCast(f, id, additive)))} onClear={() => narrow(() => { setCastFilter([]); setStarredOnly(false); setRenderFilter('all'); })} query={query} onQuery={(q) => narrow(() => setQuery(q))} onEnter={openBySetNumber} placeholder={t('filter.search_scenes')} right={<>{starToggle}{densityToggle}</>}/>
      </div>

      
      {mode && (<div style={{ font: `italic 400 15px ${serif}`, color: cream(0.55), margin: '0 10px 18px' }}>
          {mode === 'merge' ? t('scenes.merge_hint') : t('scenes.bulk_delete_hint')}
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.35), marginLeft: 12 }}>
            {t('scenes.esc_cancels')}
          </span>
        </div>)}

      <div style={{
            display: 'grid',
            gridTemplateColumns: compact
                ? `repeat(auto-fill, minmax(${COMPACT_MIN}px, 1fr))`
                : 'repeat(auto-fill, minmax(340px, 1fr))',
            gap: compact ? 12 : 16,
        }}>
        
        {!windowed.loaded && shown.length === 0 && Array.from({ length: compact ? 30 : 6 }, (_, i) => (<Skeleton key={i} style={{ width: '100%', aspectRatio: portrait ? '3 / 4' : '4 / 3', borderRadius: 8 }}/>))}
        {tiles.map((scene, index) => {
            if (!scene)
                return <ScenePlaceholder key={`p:${index}`} portrait={portrait} compact={compact} onVisible={() => { void windowed.ensure((compact ? index : (paged.page - 1) * FULL_PER_PAGE + index) + 1); }}/>;
            const group = groupBySceneId.get(scene.id);
            const select = mode
                ? {
                    order: pick.indexOf(scene.id),
                    master: mode === 'merge' && pick[0] === scene.id,
                    mismatch: !!masterRatio && scene.aspect_ratio !== masterRatio,
                }
                : undefined;
            const review = group
                ? () => setViewer({ group, index: 0, origin: 'scenes' })
                : undefined;
            const menu = (ev: React.MouseEvent) => contextMenu(ev, [
                { label: t('menu.open'), onClick: () => setSetViewId(scene.id) },
                { label: t('action.edit'), onClick: () => setSceneDrawerId(scene.id) },
                { label: t('gallery.create_from'), onClick: () => setCreateFromId(scene.id) },
                { label: scene.starred ? t('menu.unstar') : t('menu.star'), onClick: () => { void star(scene); } },
                ...((vocab?.set_versions ?? []).length ? [null, { heading: t('menu.version') },
                    ...(vocab?.set_versions ?? []).map((kind) => ({ label: kind.label, onClick: () => setVersioning({ scene, kind }) }))] : []),
                null,
                { label: t('menu.archive_set'), confirm: true, onClick: () => {
                        void action(async () => {
                            const result = await api.post<{
                                cascade: string;
                            }>('/api/scenes/bulk-archive', { ids: [scene.id] });
                            flash(result.cascade);
                            return result;
                        });
                    } },
            ]);
            return <div key={scene.id} style={{ display: 'contents' }} onContextMenu={mode ? undefined : menu}>{compact ? (<SceneCompactCard key={scene.id} scene={scene} portrait={portrait} index={index} select={select} onOpen={() => (mode ? toggle(scene.id) : setSetViewId(scene.id))} onReview={review} onStar={() => star(scene)} busy={generating.includes(scene.id)} onGenerate={() => generate(scene)} onStop={() => stop(scene)}/>) : (<SceneBoardCard key={scene.id} scene={scene} portrait={portrait} select={select} onOpen={() => (mode ? toggle(scene.id) : setSetViewId(scene.id))} onEdit={() => setSceneDrawerId(scene.id)} onReview={review} onStar={() => star(scene)} onOpenImage={(image) => {
                        const awaiting = (image.pending_pick ?? 0) > 1 && image.render_count > 1;
                        const at = awaiting && group
                            ? organised(group.items, ranks)
                                .findIndex((i) => i.image_id === image.id)
                            : -1;
                        if (group && at >= 0)
                            setViewer({ group, index: at, origin: 'scenes' });
                        else
                            setImageDrawerId(image.id);
                    }} busy={generating.includes(scene.id)} onGenerate={() => generate(scene)} onStop={() => stop(scene)}/>)}</div>;
        })}
        {versioning && (<VersionDialog scene={versioning.scene} kind={versioning.kind} onClose={() => setVersioning(null)} onMade={(id) => { setVersioning(null); flash(t('version.made')); setSetViewId(id); }}/>)}
        {createFromId && scenes.some((x) => x.id === createFromId) && (<CreateFromDialog key={createFromId} scene={scenes.find((x) => x.id === createFromId)!} onClose={() => setCreateFromId(null)} onCreated={(created, kind) => {
                setCreateFromId(null);
                if (kind === 'new') {
                    flash(t('gallery.duplicated'));
                    setSceneDrawerId(created.id);
                    return;
                }
                const copied = created.copied ?? 0;
                flash(created.held ? t('createfrom.done_held', { n: copied })
                    : created.queued ? t('createfrom.done_queued', { n: created.queued })
                        : t('createfrom.done_idle', { n: copied }));
            }}/>)}
        
        {(compact || paged.page === paged.pageCount) && (shown.length > 0 || scenes.length === 0) && (<div onClick={newScene} style={{
                cursor: 'pointer', border: `1px dashed ${cream(0.25)}`,
                borderRadius: compact ? 6 : 12,
                ...(compact
                    ? { aspectRatio: portrait ? '3 / 4' : '16 / 9' }
                    : { height: '72vh', minHeight: 460 }),
                display: 'flex', flexDirection: 'column',
                alignItems: 'center', justifyContent: 'center', gap: 10,
            }}>
            <span style={{ font: `300 ${compact ? 28 : 42}px ${serif}`, color: cream(0.5) }}>+</span>
            <span style={{ font: `${compact ? 7.5 : 8.5}px ${mono}`, letterSpacing: '.22em', color: cream(0.4), textAlign: 'center' }}>{t('scenes.new')}</span>
          </div>)}
      </div>

      
      {stageCounts.unfinished > 0 && (<div onClick={() => narrow(() => setRenderFilter((f) => {
                const next = NEXT_FILTER[f];
                return next === 'unstarted' && stageCounts.unstarted === 0 ? 'all' : next;
            }))} title={renderFilter === 'all'
                ? t('scenes.unfinished_hint')
                : renderFilter === 'unfinished' && stageCounts.unstarted > 0
                    ? t('scenes.unstarted_hint')
                    : t('scenes.render_filter_clear_hint')} style={{
                position: 'fixed', right: 22, bottom: 68, zIndex: 40,
                ...(renderFilter === 'all' ? pillOff : pillOn),
                whiteSpace: 'nowrap',
                ...(renderFilter === 'all' ? { background: 'rgba(16,13,11,.92)' } : null),
                boxShadow: '0 10px 28px rgba(0,0,0,.55)',
                backdropFilter: 'blur(6px)',
            }}>
          {renderFilter === 'unstarted'
                ? `◌ ${t('scenes.unstarted')} ${stageCounts.unstarted}`
                : `◐ ${t('scenes.unfinished')} ${stageCounts.unfinished}`}
        </div>)}

      {windowed.error && <div role="alert" style={{ padding: 16, color: AMBER }}>
        {windowed.error} <button onClick={() => { void windowed.ensure(windowed.items.length + 200); }}>{t('package.retry')}</button>
      </div>}
      
      {compact ? <TopButton count={shown.length}/> : <Pager {...paged} onPage={setPage}/>}

      {windowed.loaded && shown.length === 0 && scenes.length > 0 && (<div style={{ textAlign: 'center', padding: '60px 0 20px' }}>
          <div style={{ font: `italic 400 20px ${serif}`, color: cream(0.5) }}>{t('filter.no_match')}</div>
          <div onClick={() => narrow(() => { setCastFilter([]); setQuery(''); setStarredOnly(false); setRenderFilter('all'); })} style={{
                cursor: 'pointer', display: 'inline-block', marginTop: 12,
                font: `9px ${mono}`, letterSpacing: '.16em', color: '#EFE7DB',
                border: `1px solid ${cream(0.3)}`, padding: '6px 14px', borderRadius: 99,
            }}>{t('wall.clear_filters')}</div>
        </div>)}
    </div>);
}
export interface Selection {
    order: number;
    master: boolean;
    mismatch: boolean;
}
function selectionRing(select: Selection | undefined): React.CSSProperties {
    if (!select || select.order < 0) {
        return {};
    }
    return {
        outline: `2px solid ${select.master ? AMBER : CREAM}`,
        outlineOffset: 2,
    };
}
function SelectionBadge({ select, compact }: {
    select: Selection;
    compact: boolean;
}) {
    if (select.order < 0)
        return null;
    return (<span style={{
            position: 'absolute', top: compact ? 5 : 14, left: '50%',
            transform: 'translateX(-50%)', zIndex: 3,
            font: `600 ${compact ? 7 : 8.5}px ${mono}`, letterSpacing: '.16em',
            color: '#161311', background: select.master ? AMBER : CREAM,
            borderRadius: 99, padding: compact ? '2px 7px' : '4px 11px',
            whiteSpace: 'nowrap', boxShadow: '0 4px 14px rgba(0,0,0,.5)',
        }}>
      {select.master ? t('scenes.master') : select.order}
    </span>);
}
function SceneCompactCard({ scene, portrait, index, select, onOpen, onReview, onStar, busy, onGenerate, onStop, }: {
    scene: Scene;
    portrait: boolean;
    index: number;
    select?: Selection;
    onOpen: () => void;
    onReview?: () => void;
    onStar: () => void;
    busy: boolean;
    onGenerate: () => void;
    onStop: () => void;
}) {
    const cover = scene.cover ?? scene.images.find((i) => i.current_render)?.current_render;
    const picking = select !== undefined;
    const work = sceneWork(scene);
    return (<Frame src={cover?.file_path} seed={scene.id + scene.title} alt={scene.title} eager={index < 18} tier="wall" radius={6} onClick={onOpen} style={{
            cursor: 'pointer', width: '100%',
            aspectRatio: portrait ? '3 / 4' : '16 / 9',
            border: `1px solid ${cream(0.12)}`,
            boxShadow: '0 10px 22px rgba(0,0,0,.45)',
            opacity: picking && select.order < 0 ? 0.42 : 1,
            ...selectionRing(select),
        }}>
      <div style={{ position: 'absolute', inset: 0, background: 'linear-gradient(to top, rgba(0,0,0,.8) 24%, transparent 60%)' }}/>
      {select && <SelectionBadge select={select} compact/>}
      
      {!picking && (<span onClick={(e) => {
                e.stopPropagation();
                onStar();
            }} title={scene.starred ? t('scenes.unstar_hint') : t('scenes.star_hint')} style={{
                position: 'absolute', top: 4, left: 5, cursor: 'pointer',
                font: `14px/1 ${mono}`, padding: '3px 4px',
                color: scene.starred ? AMBER : 'rgba(255,255,255,.5)',
                textShadow: '0 1px 4px rgba(0,0,0,.85)',
            }}>
          {scene.starred ? '★' : '☆'}
        </span>)}
      
      <span onClick={(e) => {
            if (picking || !onReview)
                return;
            e.stopPropagation();
            onReview();
        }} title={select?.mismatch
            ? t('scenes.format_mismatch')
            : onReview && !picking ? t('scenes.review_hint') : t('scenes.format_hint')} style={{
            position: 'absolute', top: 6, right: 6,
            cursor: onReview && !picking ? 'pointer' : 'default',
            font: `600 7.5px ${mono}`, letterSpacing: '.1em',
            color: select?.mismatch ? AMBER : 'rgba(255,255,255,.92)',
            background: 'rgba(10,8,7,.62)',
            border: `1px solid ${select?.mismatch ? AMBER : 'rgba(255,255,255,.24)'}`,
            borderRadius: 99, padding: '3px 7px',
        }}>
        {scene.aspect_ratio}{onReview && !picking ? ` ${t('scenes.review')}` : ''}
      </span>
      <div style={{ position: 'absolute', left: 8, right: 8, bottom: 7 }}>
        <div style={{
            font: `500 13px/1.16 ${serif}`, color: '#F5EEE6',
            display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical',
            overflow: 'hidden',
        }}>
          {scene.title}
        </div>
        
        <div style={{ display: 'flex', alignItems: 'center', gap: 5, marginTop: 3 }}>
          
          <div style={{ font: `7.5px ${mono}`, letterSpacing: '.14em', color: 'rgba(245,238,230,.82)' }}>
            #{scene.set_no}
          </div>
          <div style={{ font: `7.5px ${mono}`, letterSpacing: '.14em', color: 'rgba(245,238,230,.6)' }}>
            {scene.rendered_count}/{scene.image_count}
          </div>
          <div style={{ flex: 1 }}/>
          {!picking && (<WorkChip scene={scene} work={work} compact busy={busy} onGenerate={onGenerate} onStop={onStop}/>)}
        </div>
      </div>
    </Frame>);
}
function SceneBoardCard({ scene, portrait, select, onOpen, onEdit, onReview, onStar, onOpenImage, busy, onGenerate, onStop, }: {
    scene: Scene;
    portrait: boolean;
    select?: Selection;
    onOpen: () => void;
    onEdit: () => void;
    onReview?: () => void;
    onStar: () => void;
    onOpenImage: (image: SceneImage) => void;
    busy: boolean;
    onGenerate: () => void;
    onStop: () => void;
}) {
    const picking = select !== undefined;
    const work = sceneWork(scene);
    const activation = useViewportActivation();
    const detailed = useSceneDetail(activation.active ? scene.id : null);
    scene = detailed ?? scene;
    const heroImage = scene.cover_image ?? scene.images.find((i) => i.current_render);
    const [previewUrl, setPreviewUrl] = React.useState<string | null>(null);
    const [previewOn, setPreviewOn] = React.useState(false);
    return (<Frame frameRef={activation.ref} src={activation.active ? heroImage?.current_render?.file_path : null} seed={scene.id + scene.title} alt={scene.title} eager radius={12} tier="plate" onClick={onOpen} style={{
            cursor: 'pointer', height: '72vh', minHeight: 460,
            boxShadow: '0 24px 50px rgba(0,0,0,.5)',
            opacity: picking && select.order < 0 ? 0.42 : 1,
            ...selectionRing(select),
        }}>
      {previewUrl && (<div style={{
                position: 'absolute', inset: 0,
                backgroundImage: `url(${previewUrl})`, backgroundSize: 'cover', backgroundPosition: 'center',
                opacity: previewOn ? 1 : 0, transition: 'opacity .22s ease',
            }}/>)}
      <div style={{ position: 'absolute', inset: 0, background: 'radial-gradient(130% 130% at 50% 35%, transparent 42%, rgba(0,0,0,.62))' }}/>
      {select && <SelectionBadge select={select} compact={false}/>}
      <div style={{ position: 'absolute', top: 14, left: 14, right: 14, display: 'flex', gap: 6, alignItems: 'center' }}>
        <span onClick={(e) => {
            if (picking)
                return;
            e.stopPropagation();
            onStar();
        }} title={scene.starred ? t('scenes.unstar_hint') : t('scenes.star_hint')} style={{
            ...chipStyle, cursor: 'pointer', font: `13px/1 ${mono}`,
            padding: '3px 8px',
            color: scene.starred ? AMBER : 'rgba(255,255,255,.55)',
            borderColor: scene.starred ? 'rgba(217,164,65,.5)' : 'rgba(255,255,255,.14)',
        }}>
          {scene.starred ? '★' : '☆'}
        </span>
        <span style={chipStyle}>{scene.style.toUpperCase()}</span>
        
        
        <span title={select?.mismatch ? t('scenes.format_mismatch') : t('scenes.format_hint')} style={{
            ...chipStyle,
            color: select?.mismatch ? AMBER : 'rgba(255,255,255,.6)',
            borderColor: select?.mismatch ? AMBER : 'rgba(255,255,255,.14)',
        }}>{scene.aspect_ratio}</span>
        <div style={{ flex: 1 }}/>
        
        {!picking && (<WorkChip scene={scene} work={work} compact={false} busy={busy} onGenerate={onGenerate} onStop={onStop}/>)}
        
        {onReview && !picking && (<span onClick={(e) => {
                e.stopPropagation();
                onReview();
            }} title={t('scenes.review_hint')} style={{ ...chipStyle, cursor: 'pointer', fontWeight: 600, background: 'rgba(10,8,7,.5)', border: '1px solid rgba(255,255,255,.2)' }}>
            ⛶ {t('scenes.review')}
          </span>)}
        {!picking && (<span onClick={(e) => {
                e.stopPropagation();
                onEdit();
            }} style={{ ...chipStyle, cursor: 'pointer', fontWeight: 600, background: 'rgba(10,8,7,.5)', border: '1px solid rgba(255,255,255,.2)' }}>
            ✎ {t('action.edit')}
          </span>)}
      </div>
      <div style={{ position: 'absolute', left: 18, right: 18, bottom: 16 }}>
        <div style={{ font: `500 8.5px ${mono}`, letterSpacing: '.24em', color: 'rgba(245,238,230,.6)' }}>
          <span style={{ color: 'rgba(245,238,230,.92)' }}>#{scene.set_no}</span>
          {' · '}
          LOCATION — {scene.locations.map((l) => l.name).join(' · ').toUpperCase() || '—'}
        </div>
        <div style={{ font: `500 34px/1.04 ${serif}`, color: '#F5EEE6', marginTop: 6 }}>{scene.title}</div>
        <div style={{ font: `italic 400 13px ${serif}`, color: 'rgba(245,238,230,.7)', marginTop: 5 }}>
          {scene.direction}
        </div>
        <div style={{ display: 'flex', gap: 6, marginTop: 10, flexWrap: 'wrap' }}>
          {scene.cast.map((member) => (<span key={member.card_id} style={{ ...chipStyle, fontSize: 8 }}>
              {member.card_name.split(' ')[0]}
              {member.outfit_name ? ` — ${member.outfit_name}` : ''}
            </span>))}
        </div>
        <div style={{ display: 'flex', gap: 5, marginTop: 12, alignItems: 'center' }}>
          {scene.images.map((image) => {
            const awaiting = (image.pending_pick ?? 0) > 1 && image.render_count > 1;
            return (<div key={image.id} onClick={(e) => {
                    if (picking)
                        return;
                    e.stopPropagation();
                    onOpenImage(image);
                }} onMouseEnter={() => {
                    if (picking || !image.current_render)
                        return;
                    setPreviewUrl(thumbUrl(image.current_render.file_path, 'plate'));
                    setPreviewOn(true);
                }} onMouseLeave={() => setPreviewOn(false)} title={awaiting
                    ? t('gallery.awaiting_pick_hint', { n: image.pending_pick })
                    : `${t('gallery.img_label', { n: String(image.position + 1).padStart(2, '0') })} — ${image.state.toUpperCase()}`} style={{
                    cursor: 'pointer', width: portrait ? 34 : 56, height: portrait ? 45 : 32,
                    borderRadius: 4,
                    border: awaiting ? `2px solid ${AMBER}` : tileBorder(image),
                    animation: image.state === 'writing' || image.state === 'rendering' ? 'catPulse 1.4s infinite' : 'none',
                    background: image.current_render ? undefined : 'rgba(10,8,7,.5)',
                    overflow: 'hidden', position: 'relative',
                }}>
              {image.current_render && (<RecoverableImage src={thumbUrl(image.current_render.file_path, 'wall')} alt="" loading="lazy" decoding="async" style={{ width: '100%', height: '100%', display: 'block', objectFit: 'cover' }}/>)}
              {awaiting && (<span style={{
                        position: 'absolute', inset: 0, pointerEvents: 'none',
                        background: 'rgba(10,8,7,.52)',
                    }}/>)}
            </div>);
        })}
          <span style={{ font: `8px ${mono}`, letterSpacing: '.12em', color: 'rgba(255,255,255,.55)', marginLeft: 6 }}>
            {scene.prompt_ready_count}/{scene.image_count} READY · {scene.rendered_count} RENDERED
          </span>
        </div>
      </div>
    </Frame>);
}
function ScenePlaceholder({ portrait, compact, onVisible }: {
    portrait: boolean;
    compact: boolean;
    onVisible: () => void;
}) {
    const node = React.useRef<HTMLDivElement>(null);
    const callback = React.useRef(onVisible);
    callback.current = onVisible;
    React.useEffect(() => {
        if (!node.current)
            return;
        const observer = new IntersectionObserver(entries => {
            if (entries.some(entry => entry.isIntersecting))
                callback.current();
        }, { rootMargin: '1000px' });
        observer.observe(node.current);
        return () => observer.disconnect();
    }, []);
    return <div ref={node}><Skeleton style={compact
            ? { width: '100%', aspectRatio: portrait ? '3 / 4' : '16 / 9', borderRadius: 8 }
            : { width: '100%', height: '72vh', minHeight: 460, borderRadius: 8 }}/></div>;
}
function VersionDialog({ scene, kind, onClose, onMade }: {
    scene: Scene;
    kind: {
        key: string;
        label: string;
    };
    onClose: () => void;
    onMade: (id: string) => void;
}) {
    const { action } = useStore();
    const [note, setNote] = React.useState('');
    const [busy, setBusy] = React.useState(false);
    useEscapeLayer(!busy, onClose);
    const make = () => {
        if (busy)
            return;
        setBusy(true);
        void action(() => api.post<Scene>(`/api/scenes/${scene.id}/version`, { kind: kind.key, note: note.trim() }))
            .then((made) => { setBusy(false); if (made)
            onMade(made.id); });
    };
    return (<div role="dialog" aria-modal="true" aria-label={kind.label} onClick={() => !busy && onClose()} style={{ position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(6,5,4,.8)', display: 'grid', placeItems: 'center' }}>
      <div onClick={(ev) => ev.stopPropagation()} style={{ width: 'min(520px, 92vw)', background: '#1D1916', border: `1px solid ${cream(0.18)}`, borderRadius: 10, padding: 22 }}>
        <div style={{ font: `600 9px ${mono}`, letterSpacing: '.22em', color: AMBER, textTransform: 'uppercase' }}>{kind.label}</div>
        <div style={{ font: `500 20px ${serif}`, color: CREAM, margin: '6px 0 14px' }}>{scene.title}</div>
        <textarea autoFocus value={note} maxLength={600} rows={4} placeholder={t('version.note_placeholder')} onChange={(ev) => setNote(ev.target.value)} onKeyDown={(ev) => { if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey))
        make(); }} style={{ width: '100%', boxSizing: 'border-box', background: cream(0.04), color: CREAM,
            border: `1px solid ${cream(0.18)}`, borderRadius: 6, padding: 10, font: `400 14px ${serif}`, resize: 'vertical' }}/>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 14 }}>
          <button onClick={onClose} disabled={busy} style={ghostBtn}>{t('action.cancel')}</button>
          <button onClick={make} disabled={busy} style={primaryBtn}>{t('version.make')}</button>
        </div>
      </div>
    </div>);
}
