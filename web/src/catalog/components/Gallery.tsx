import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { copyText } from '../clipboard';
import { ApiError, api, collectExport, mediaUrl, prepareExport, thumbUrl } from '../api';
import { t } from '../i18n';
import { useStore, type ViewerOrigin, type ViewerState } from '../store';
import { RANK_LAST, labelRanks, organised, rankOf } from '../organise';
import { changed, diffWords } from '../promptDiff';
import type { CastEntry, GalleryGroup, GalleryItem, JobBrief, Label, RenderRec, Scene, SceneImage, } from '../types';
import { AMBER, CREAM, cream, mono, sans, serif } from '../ui';
import { HoverMenu, HoverMenuItem, Skeleton } from './bits';
import { contextMenu } from './ContextMenu';
import { RemixDialog } from './RemixDialog';
import { CreateFromDialog, type Created } from './CreateFromDialog';
import { CreateStarDialog, type StarFrame } from './CreateStarDialog';
import { FilterBar, TopButton, castOf, matchesQuery, pickCast, scrollParent, scrollViewToTop, useDensity, useWindow, type Density, } from './FilterBar';
import { Frame, preloadMedia, RecoverableImage } from './plate';
const WINDOW_FRAMES: Record<Density, number> = { full: 60, compact: 200, mini: 360 };
const TILE_MIN: Record<Density, number> = { full: 0, compact: 150, mini: 104 };
const EAGER_FIRST: Record<Density, number> = { full: 5, compact: 18, mini: 30 };
const PEEK_DELAY_MS = 90;
const GALLERY_DENSITY_KEY = 'castden.gallery_density';
const GALLERY_GROUP_KEY = 'castden.gallery_group';
const isStarred = (item: GalleryItem) => !!item.current.starred;
export function Gallery() {
    const { gallery, scenes, cards, cat, vocab, galleryLoaded: loaded, mergeIds, setMergeIds, mergeRender, mergeLabel, labels, setLabels, loadLabels, viewer, setViewer, navigate, action, refresh, flash, } = useStore();
    const [merging, setMerging] = useState(() => mergeIds.length > 0);
    const [castFilter, setCastFilter] = useState<string[]>([]);
    const [query, setQuery] = useState('');
    const [collapsed, setCollapsed] = useState(true);
    const [starsOnly, setStarsOnly] = useState(false);
    const [purge, setPurge] = useState<'frame' | 'set' | null>(null);
    const [pickFrames, setPickFrames] = useState<string[]>([]);
    const [pickSets, setPickSets] = useState<string[]>([]);
    const [organizing, setOrganizing] = useState(false);
    const [building, setBuilding] = useState(false);
    const [buildPick, setBuildPick] = useState<StarFrame[]>([]);
    const [buildOpen, setBuildOpen] = useState(false);
    useEffect(() => {
        setBuilding(false);
        setBuildPick([]);
        setBuildOpen(false);
    }, [cat]);
    const [armed, setArmed] = useState<string | null>(null);
    const [tagPick, setTagPick] = useState<string[]>([]);
    const [hoverLabel, setHoverLabel] = useState<string | null>(null);
    const [peek, setPeek] = useState<GalleryItem | null>(null);
    const peekWanted = useRef<GalleryItem | null>(null);
    const peekTimer = useRef<number | null>(null);
    const holdAt = useRef<number | null>(null);
    const holdScroll = () => {
        const el = scrollParent(viewRef.current);
        if (el)
            holdAt.current = el.scrollTop;
    };
    useLayoutEffect(() => {
        const want = holdAt.current;
        if (want === null)
            return;
        holdAt.current = null;
        const el = scrollParent(viewRef.current);
        if (el && Math.abs(el.scrollTop - want) > 1)
            el.scrollTop = want;
    });
    const viewRef = useRef<HTMLDivElement>(null);
    const [density, setDensity] = useDensity(GALLERY_DENSITY_KEY, () => scrollViewToTop(viewRef.current));
    const compact = density !== 'full';
    const [grouping, setGrouping] = useState<'set' | 'cast'>(() => (localStorage.getItem(GALLERY_GROUP_KEY) === 'cast' ? 'cast' : 'set'));
    const pickGrouping = (next: 'set' | 'cast') => {
        localStorage.setItem(GALLERY_GROUP_KEY, next);
        setGrouping(next);
        if (next === 'cast') {
            setMerging(false);
            setMergeIds([]);
        }
        scrollViewToTop(viewRef.current);
    };
    const sceneById = useMemo(() => {
        const map = new Map<string, Scene>();
        for (const scene of scenes)
            map.set(scene.id, scene);
        return map;
    }, [scenes]);
    const orderKey = labels.map((l) => `${l.id}:${l.rank}:${l.name}`).join('|');
    const hasLabels = labels.length > 0;
    const ranks = useMemo(() => {
        return labelRanks(labels);
    }, [orderKey]);
    const nameOf = useMemo(() => {
        const map = new Map<string, string>();
        for (const label of labels)
            map.set(label.id, label.name);
        return map;
    }, [orderKey]);
    const rankFor = useMemo(() => (item: GalleryItem) => rankOf(ranks, item), [ranks]);
    const [roster, sceneCounts, recency] = useMemo(() => {
        const counts = new Map<string, number>();
        const newest = new Map<string, number>();
        for (const group of gallery) {
            const cast = sceneById.get(group.scene_id)?.cast ?? [];
            let latest = 0;
            for (const item of group.items) {
                const at = Date.parse(item.current.created_at || '') || 0;
                if (at > latest)
                    latest = at;
            }
            for (const id of new Set(cast.map((m) => m.card_id))) {
                counts.set(id, (counts.get(id) ?? 0) + 1);
                if (latest > (newest.get(id) ?? 0))
                    newest.set(id, latest);
            }
        }
        return [castOf(cards, new Set(counts.keys())), counts, newest] as const;
    }, [cards, gallery, sceneById]);
    const shown = useMemo(() => gallery.filter((group) => {
        const scene = sceneById.get(group.scene_id);
        const cast = scene?.cast ?? [];
        if (castFilter.length && !cast.some((m) => castFilter.includes(m.card_id)))
            return false;
        return matchesQuery([
            `${group.set_no} #${group.set_no}`,
            group.title, group.style, scene?.direction, scene?.brief,
            ...cast.map((m) => `${m.card_name} ${m.outfit_name ?? ''}`),
            ...group.items.map((item) => item.beat),
        ], query);
    }), [gallery, sceneById, castFilter, query]);
    const starCount = useMemo(() => gallery.reduce((n, g) => n + g.items.filter(isStarred).length, 0), [gallery]);
    const cut = useMemo(() => {
        const base = starsOnly
            ? shown
                .map((group) => ({ ...group, items: group.items.filter(isStarred) }))
                .filter((group) => group.items.length > 0)
            : shown;
        if (!hasLabels)
            return base;
        return base.map((group) => ({ ...group, items: organised(group.items, ranks) }));
    }, [shown, starsOnly, hasLabels, ranks]);
    const selected = useMemo(() => mergeIds.filter((id) => cut.some((group) => group.scene_id === id)), [mergeIds, cut]);
    useEffect(() => {
        if (selected.length !== mergeIds.length)
            setMergeIds(selected);
    }, [selected, mergeIds, setMergeIds]);
    const masterId = merging ? selected[0] ?? null : null;
    const masterRatio = masterId
        ? gallery.find((group) => group.scene_id === masterId)?.aspect_ratio ?? ''
        : '';
    const bands = useMemo(() => {
        if (grouping !== 'cast')
            return [];
        const byCard = new Map<string, GalleryItem[]>();
        for (const group of cut) {
            const cast = sceneById.get(group.scene_id)?.cast ?? [];
            const tagged = group.items.map((item) => ({
                ...item, scene_id: group.scene_id, scene_title: group.title,
            }));
            for (const id of new Set(cast.map((m) => m.card_id))) {
                const list = byCard.get(id);
                if (list)
                    list.push(...tagged);
                else
                    byCard.set(id, [...tagged]);
            }
        }
        return cards
            .map((card) => {
            const items = byCard.get(card.id) ?? [];
            return { card, items, total: items.length };
        })
            .filter((band) => band.items.length > 0)
            .sort((a, b) => (b.items[0]!.current.created_at || '').localeCompare(a.items[0]!.current.created_at || ''));
    }, [grouping, cut, cards, sceneById]);
    const ordered = useMemo(() => !hasLabels
        ? bands
        : bands.map((band) => ({ ...band, items: organised(band.items, ranks) })), [bands, hasLabels, ranks]);
    const totalFrames = grouping === 'cast'
        ? ordered.reduce((n, b) => n + b.items.length, 0)
        : cut.reduce((n, g) => n + g.items.length, 0);
    const { limit, sentinel, more } = useWindow(WINDOW_FRAMES[density], totalFrames, `${grouping}:${starsOnly}:${query}:${castFilter.join(',')}`);
    const shownFrames = Math.min(limit, totalFrames);
    const narrow = (next: () => void) => {
        next();
        scrollViewToTop(viewRef.current);
    };
    const openFrame = (group: GalleryGroup, item: GalleryItem) => {
        const real = gallery.find((g) => g.scene_id === (item.scene_id ?? group.scene_id));
        if (!real)
            return;
        const index = organised(real.items, ranks)
            .findIndex((i) => i.image_id === item.image_id);
        setViewer({ group: real, index: Math.max(0, index), origin: 'gallery' });
    };
    const starFrame = (item: GalleryItem) => toggleStarred(item.current, mergeRender, flash);
    const frameMenu = (ev: React.MouseEvent, group: GalleryGroup, item: GalleryItem) => {
        const sceneId = item.scene_id ?? group.scene_id;
        const cast = sceneId ? castOfSet(sceneById, sceneId) : [];
        contextMenu(ev, [
            { label: t('menu.open'), onClick: () => openFrame(group, item) },
            { label: isStarred(item) ? t('menu.unstar') : t('menu.star'), onClick: () => starFrame(item) },
            null,
            cast.length === 1 && { label: t('gallery.go_to_model', { subject: (vocab?.noun ?? 'card').toUpperCase() }), onClick: () => goToModel(cast[0]!.card_id) },
            !!sceneId && { label: t('gallery.go_to_scene'), onClick: () => goToSet(sceneId) },
            !!sceneId && { label: t('gallery.create_from'), onClick: () => createFrom(sceneId) },
            !!sceneId && { label: t('gallery.export'), onClick: () => void exportSet(sceneId) },
            null,
            { label: t('menu.delete_frame'), confirm: true, onClick: () => {
                    void action(async () => {
                        const result = await api.post<{
                            cascade: string;
                        }>('/api/renders/bulk-delete', { ids: [item.current.id], cascade: 'shot' });
                        flash(result.cascade);
                        return result;
                    });
                } },
            !!sceneId && { label: t('menu.archive_set'), confirm: true, onClick: () => {
                    void action(async () => {
                        const result = await api.post<{
                            cascade: string;
                        }>('/api/scenes/bulk-archive', { ids: [sceneId] });
                        flash(result.cascade);
                        return result;
                    });
                } },
        ]);
    };
    const goToSet = (sceneId: string) => {
        navigate({ page: 'scenes', setViewId: sceneId, sceneDrawerId: null }, t('nav.gallery'));
    };
    const goToModel = (cardId: string) => {
        navigate({ page: 'cards', openCardId: cardId, setViewId: null, sceneDrawerId: null }, t('nav.gallery'));
    };
    const [createFromId, setCreateFromId] = useState<string | null>(null);
    const [starSetOpen, setStarSetOpen] = useState(false);
    const starFrames = useMemo<StarFrame[]>(() => starsOnly
        ? cut.flatMap((group) => group.items.map((item) => ({
            image_id: item.image_id,
            scene_id: group.scene_id,
            file_path: item.current.file_path,
            aspect_ratio: group.aspect_ratio,
        })))
        : [], [starsOnly, cut]);
    const landOnCopy = (created: Created, kind: 'new' | 'duplicate') => {
        setCreateFromId(null);
        if (kind === 'new') {
            flash(t('gallery.duplicated'));
            navigate({ page: 'scenes', setViewId: null, sceneDrawerId: created.id }, t('nav.gallery'));
            return;
        }
        const copied = created.copied ?? 0;
        flash(created.held
            ? t('createfrom.done_held', { n: copied })
            : created.queued
                ? t('createfrom.done_queued', { n: created.queued })
                : t('createfrom.done_idle', { n: copied }));
    };
    const createFrom = (sceneId: string) => {
        if (sceneById.has(sceneId)) {
            setCreateFromId(sceneId);
            return;
        }
        return action(async () => {
            const created = await api.post<Created>(`/api/scenes/${sceneId}/duplicate`, {});
            landOnCopy(created, 'new');
            return created;
        });
    };
    const [exporting, setExporting] = useState<string | null>(null);
    const exportSet = async (sceneId: string) => {
        if (exporting)
            return;
        setExporting(sceneId);
        try {
            const ready = await prepareExport(`/api/scenes/${sceneId}/export`);
            collectExport(ready);
            flash(t('gallery.export_ready', { n: ready.count }));
        }
        catch (error) {
            flash(error instanceof ApiError ? error.message : t('error.action_failed'));
        }
        finally {
            setExporting(null);
        }
    };
    const picked = purge === 'set' ? pickSets : purge === 'frame' ? pickFrames : [];
    const purgeOff = () => {
        setPurge(null);
        setPickFrames([]);
        setPickSets([]);
    };
    const mergeOff = () => {
        setMerging(false);
        setMergeIds([]);
    };
    const buildOff = () => {
        setBuilding(false);
        setBuildPick([]);
        setBuildOpen(false);
        onPeek(null);
    };
    const enterBuild = () => {
        purgeOff();
        mergeOff();
        organizeOff();
        setBuilding(true);
    };
    const buildStep = () => {
        if (!building)
            return enterBuild();
        if (buildPick.length > 0)
            return setBuildOpen(true);
        buildOff();
    };
    const enterOrganize = () => {
        purgeOff();
        mergeOff();
        buildOff();
        setOrganizing(true);
    };
    const organizeOff = () => {
        setOrganizing(false);
        setArmed(null);
        setTagPick([]);
        setHoverLabel(null);
        onPeek(null);
    };
    const onPeek = (item: GalleryItem | null) => {
        peekWanted.current = item;
        if (peekTimer.current !== null) {
            window.clearTimeout(peekTimer.current);
            peekTimer.current = null;
        }
        if (item === null)
            return setPeek(null);
        peekTimer.current = window.setTimeout(() => {
            peekTimer.current = null;
            setPeek(peekWanted.current);
        }, PEEK_DELAY_MS);
    };
    useEffect(() => () => {
        if (peekTimer.current !== null)
            window.clearTimeout(peekTimer.current);
    }, []);
    const applyLabel = (imageIds: string[], labelId: string | null) => {
        if (imageIds.length === 0)
            return;
        holdScroll();
        mergeLabel(imageIds, labelId);
        api.post('/api/labels/assign', { label_id: labelId, image_ids: imageIds })
            .then(() => {
            void loadLabels().catch(() => undefined);
            if (imageIds.length > 1) {
                flash(labelId
                    ? t('gallery.label_tagged', {
                        n: imageIds.length, name: nameOf.get(labelId) ?? '',
                    })
                    : t('gallery.label_untagged', { n: imageIds.length }));
            }
        })
            .catch((error) => {
            flash(error instanceof ApiError ? error.message : t('error.action_failed'));
            void refresh();
            void loadLabels().catch(() => undefined);
        });
    };
    const createLabel = (name: string) => api.post<{
        labels: Label[];
        id: string;
    }>('/api/labels', { category: cat, name })
        .then((res) => {
        setLabels(res.labels);
        setArmed(res.id);
    })
        .catch((error) => flash(error instanceof ApiError ? error.message : t('error.action_failed')));
    const orderLabels = (next: Label[]) => {
        return api.put<{
            labels: Label[];
        }>('/api/labels', {
            category: cat, labels: next.map((label) => ({ id: label.id, name: label.name })),
        })
            .then((res) => {
            holdScroll();
            setLabels(res.labels);
        })
            .catch((error) => flash(error instanceof ApiError ? error.message : t('error.action_failed')));
    };
    const deleteLabel = (labelId: string) => {
        const orphans = gallery.flatMap((group) => group.items.filter((item) => item.label_id === labelId).map((item) => item.image_id));
        return api.del<{
            labels: Label[];
            cascade: string;
        }>(`/api/labels/${labelId}`)
            .then((res) => {
            holdScroll();
            setLabels(res.labels);
            if (orphans.length)
                mergeLabel(orphans, null);
            if (armed === labelId)
                setArmed(null);
            flash(res.cascade);
        })
            .catch((error) => flash(error instanceof ApiError ? error.message : t('error.action_failed')));
    };
    const useLabel = (labelId: string) => {
        if (tagPick.length > 0) {
            applyLabel(tagPick, labelId);
            setTagPick([]);
            return;
        }
        setArmed((current) => (current === labelId ? null : labelId));
    };
    const tagOrPick = (items: GalleryItem[]) => {
        const imageIds = items.map((item) => item.image_id);
        if (armed) {
            const all = items.every((item) => item.label_id === armed);
            return applyLabel(imageIds, all ? null : armed);
        }
        setTagPick((current) => {
            const held = new Set(current);
            if (imageIds.every((id) => held.has(id))) {
                const dropped = new Set(imageIds);
                return current.filter((id) => !dropped.has(id));
            }
            return [...current, ...imageIds.filter((id) => !held.has(id))];
        });
    };
    const enterMerge = () => {
        purgeOff();
        organizeOff();
        buildOff();
        setMerging(true);
        if (grouping !== 'set')
            pickGrouping('set');
    };
    const frameCost = useMemo(() => {
        if (!pickFrames.length)
            return 0;
        const wanted = new Set(pickFrames);
        let n = 0;
        for (const group of gallery) {
            for (const item of group.items) {
                if (wanted.has(item.current.id))
                    n += item.revisions.length;
            }
        }
        return n;
    }, [gallery, pickFrames]);
    const setFrames = useMemo(() => gallery
        .filter((group) => pickSets.includes(group.scene_id))
        .reduce((n, group) => n + group.items.length, 0), [gallery, pickSets]);
    useEffect(() => {
        if (!purge)
            return;
        const liveFrames = new Set<string>();
        const liveSets = new Set<string>();
        for (const group of cut) {
            liveSets.add(group.scene_id);
            for (const item of group.items)
                liveFrames.add(item.current.id);
        }
        setPickFrames((current) => {
            const kept = current.filter((id) => liveFrames.has(id));
            return kept.length === current.length ? current : kept;
        });
        setPickSets((current) => {
            const kept = current.filter((id) => liveSets.has(id));
            return kept.length === current.length ? current : kept;
        });
    }, [purge, cut]);
    useEffect(() => {
        if (!organizing)
            return;
        const live = new Set<string>();
        for (const group of cut)
            for (const item of group.items)
                live.add(item.image_id);
        setTagPick((current) => {
            const kept = current.filter((id) => live.has(id));
            return kept.length === current.length ? current : kept;
        });
    }, [organizing, cut]);
    const runPurge = () => {
        const mode = purge;
        const ids = mode === 'set' ? pickSets : pickFrames;
        if (!mode || ids.length === 0)
            return;
        return action(async () => {
            const result = mode === 'set'
                ? await api.post<{
                    cascade: string;
                }>('/api/scenes/bulk-archive', { ids })
                : await api.post<{
                    cascade: string;
                }>('/api/renders/bulk-delete', { ids, cascade: 'shot' });
            purgeOff();
            flash(result.cascade);
            return result;
        });
    };
    const purgeStep = () => {
        if (!purge) {
            mergeOff();
            organizeOff();
            buildOff();
            return setPurge('frame');
        }
        if (picked.length > 0)
            return runPurge();
        if (purge === 'frame')
            return setPurge('set');
        purgeOff();
    };
    const runFold = () => {
        const [master, ...sources] = selected;
        if (!master || sources.length === 0)
            return;
        return action(async () => {
            const result = await api.post<{
                cascade: string;
            }>(`/api/scenes/${master}/merge`, { source_ids: sources });
            mergeOff();
            flash(result.cascade);
            return result;
        });
    };
    const mergeStep = () => {
        if (!merging)
            return enterMerge();
        if (selected.length >= 2)
            return runFold();
        mergeOff();
    };
    const pickTile = (group: GalleryGroup, item: GalleryItem) => {
        if (building) {
            const id = item.image_id;
            const sceneId = item.scene_id ?? group.scene_id;
            if (!sceneId)
                return;
            return setBuildPick((current) => current.some((frame) => frame.image_id === id)
                ? current.filter((frame) => frame.image_id !== id)
                : [...current, {
                        image_id: id,
                        scene_id: sceneId,
                        file_path: item.current.file_path,
                        aspect_ratio: sceneById.get(sceneId)?.aspect_ratio || group.aspect_ratio,
                    }]);
        }
        if (organizing) {
            if (armed) {
                return applyLabel([item.image_id], item.label_id === armed ? null : armed);
            }
            const id = item.image_id;
            return setTagPick((current) => current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
        }
        if (merging || purge === 'set') {
            const sceneId = item.scene_id ?? group.scene_id;
            if (!sceneId)
                return;
            if (merging)
                return toggleMerge(mergeIds, sceneId, setMergeIds);
            setPickSets((current) => current.includes(sceneId)
                ? current.filter((x) => x !== sceneId)
                : [...current, sceneId]);
            return;
        }
        const id = item.current.id;
        setPickFrames((current) => current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
    };
    const isPicked = (group: GalleryGroup, item: GalleryItem) => purge === 'set'
        ? pickSets.includes(item.scene_id ?? group.scene_id)
        : pickFrames.includes(item.current.id);
    const isTagPicked = (item: GalleryItem) => tagPick.includes(item.image_id);
    const isBuildPicked = (item: GalleryItem) => buildPick.some((frame) => frame.image_id === item.image_id);
    const hovered = organizing && !armed ? hoverLabel : null;
    const isDimmed = (item: GalleryItem) => hovered !== null && item.label_id !== hovered;
    const dividerFor = (items: GalleryItem[]) => {
        if (!organizing)
            return null;
        const at = items.findIndex((item) => rankFor(item) === RANK_LAST);
        if (at < 1)
            return null;
        return at;
    };
    const labelOf = (item: GalleryItem) => (item.label_id ? nameOf.get(item.label_id) : null) ?? null;
    const setTickOn = (group: GalleryGroup) => {
        if (group.items.length === 0)
            return false;
        return armed
            ? group.items.every((item) => item.label_id === armed)
            : group.items.every((item) => tagPick.includes(item.image_id));
    };
    useEffect(() => {
        const onKey = (event: KeyboardEvent) => {
            if (viewer)
                return;
            const typing = event.target instanceof HTMLElement
                && ['INPUT', 'TEXTAREA'].includes(event.target.tagName);
            if (typing)
                return;
            if (buildOpen)
                return;
            if (event.key === 'Escape') {
                if (building)
                    buildOff();
                else if (purge)
                    purgeOff();
                else if (merging)
                    mergeOff();
                else if (organizing)
                    organizeOff();
                return;
            }
            if (event.key === 'Delete' || event.key === 'Backspace') {
                if (organizing || building)
                    return;
                event.preventDefault();
                purgeStep();
                return;
            }
            if (event.key === 'Enter') {
                if (building && buildPick.length > 0) {
                    event.preventDefault();
                    setBuildOpen(true);
                    return;
                }
                if (purge && picked.length > 0) {
                    event.preventDefault();
                    runPurge();
                    return;
                }
                if (merging && selected.length >= 2) {
                    event.preventDefault();
                    runFold();
                }
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [viewer, purge, pickFrames, pickSets, merging, selected, organizing, building, buildPick, buildOpen]);
    const pill = (on: boolean): React.CSSProperties => ({
        cursor: 'pointer', flex: 'none', whiteSpace: 'nowrap',
        font: `600 9px ${mono}`, letterSpacing: '.14em',
        color: on ? '#161311' : cream(0.55),
        background: on ? CREAM : 'transparent',
        border: `1px solid ${on ? CREAM : cream(0.2)}`,
        borderRadius: 99, padding: '6px 12px',
    });
    const mergeToggle = (<div onClick={mergeStep} title={t('scenes.merge_hint')} style={{
            ...pill(merging),
            ...(selected.length >= 2
                ? { background: AMBER, borderColor: AMBER, color: '#161311' }
                : null),
        }}>
      ⧉ {!merging
            ? t('scenes.merge')
            : selected.length === 0
                ? t('scenes.merge_pick_master')
                : selected.length === 1
                    ? t('scenes.merge_pick_more')
                    : t('scenes.merge_do', { n: selected.length - 1 })}
    </div>);
    const buildToggle = gallery.length > 0 && (<div onClick={buildStep} title={t('build.hint')} style={{
            ...pill(building),
            ...(buildPick.length > 0
                ? { background: AMBER, borderColor: AMBER, color: '#161311' }
                : null),
        }}>
      ⊕ {buildPick.length > 0 ? t('build.go', { n: buildPick.length }) : t('build.button')}
    </div>);
    const starToggle = starCount > 0 && (<div onClick={() => narrow(() => setStarsOnly((on) => !on))} title={t('gallery.starred_hint')} style={pill(starsOnly)}>
      {starsOnly ? '★' : '☆'} {t('scenes.starred')} {starCount}
    </div>);
    const NEXT_DENSITY: Record<Density, Density> = { full: 'compact', compact: 'mini', mini: 'full' };
    const DENSITY_LABEL: Record<Density, string> = {
        full: `▤ ${t('scenes.density_full')}`,
        compact: `▦ ${t('scenes.density_compact')}`,
        mini: `▩ ${t('gallery.density_mini')}`,
    };
    const densityToggle = (<div onClick={() => setDensity(NEXT_DENSITY[density])} title={t('gallery.density_hint')} style={pill(compact)}>
      {DENSITY_LABEL[NEXT_DENSITY[density]]}
    </div>);
    const groupToggle = (<div style={{ display: 'flex', gap: 5 }}>
      <div onClick={() => pickGrouping('set')} style={pill(grouping === 'set')}>
        {t('gallery.by_set')}
      </div>
      <div onClick={() => pickGrouping('cast')} title={t('gallery.by_cast_hint')} style={pill(grouping === 'cast')}>
        {vocab?.noun_plural?.toUpperCase()}
      </div>
    </div>);
    return (<div ref={viewRef} style={{ padding: '36px 48px 140px', maxWidth: compact ? 1800 : 1440, margin: '0 auto' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, marginBottom: 20 }}>
        <div style={{ font: `500 30px ${serif}` }}>{t('gallery.title')}<span style={{ fontStyle: 'italic', color: cream(0.5) }}>— {vocab?.noun_plural}</span>
        </div>
        <div style={{ flex: 1 }}/>
        
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          {starFrames.length > 0 && (<div onClick={() => setStarSetOpen(true)} title={t('createstar.hint')} style={pill(starSetOpen)}>
              ★ {t('createstar.button')}
            </div>)}
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.22em', color: cream(0.4) }}>
            {cut.length === gallery.length ? gallery.length : `${cut.length}/${gallery.length}`} SETS
          </div>
          
          {gallery.length > 0 && (<div onClick={purgeStep} title={purge === 'set'
                ? t('gallery.purge_sets_hint', { n: setFrames })
                : purge === 'frame'
                    ? t('gallery.purge_frames_hint')
                    : t('gallery.purge_hint')} style={{
                ...pill(!!purge),
                ...(picked.length > 0
                    ? { background: '#E0574A', borderColor: '#E0574A', color: '#161311' }
                    : null),
            }}>
              🗑 {!purge
                ? t('gallery.purge')
                : purge === 'frame'
                    ? pickFrames.length === 0
                        ? t('gallery.purge_pick_frames')
                        : t('gallery.purge_frames_do', { n: frameCost })
                    : pickSets.length === 0
                        ? t('gallery.purge_pick_sets')
                        : t('gallery.purge_sets_do', { n: pickSets.length })}
            </div>)}
          
          {gallery.length > 0 && (<div onClick={() => (organizing ? organizeOff() : enterOrganize())} title={t('gallery.organize_hint')} style={pill(organizing)}>
              ⠿ {t('gallery.organize')}
              {tagPick.length > 0 ? ` ${tagPick.length}` : ''}
            </div>)}
        </div>
      </div>

      <FilterBar cards={roster} activeIds={castFilter} sceneCounts={sceneCounts} recency={recency} onToggle={(id, additive) => narrow(() => setCastFilter((f) => pickCast(f, id, additive)))} onClear={() => narrow(() => { setCastFilter([]); setStarsOnly(false); })} query={query} onQuery={(q) => narrow(() => setQuery(q))} placeholder={t('filter.search_gallery')} collapsed={collapsed} onCollapsed={setCollapsed} right={<>{groupToggle}{starToggle}{densityToggle}{mergeToggle}{buildToggle}</>}/>

      
      {merging && (<div style={{ font: `italic 400 15px ${serif}`, color: cream(0.55), margin: '0 0 22px' }}>
          {t('scenes.merge_hint')}
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.35), marginLeft: 12 }}>
            {t('scenes.esc_cancels')}
          </span>
        </div>)}

      
      {purge && (<div style={{ font: `italic 400 15px ${serif}`, color: cream(0.55), margin: '0 0 22px' }}>
          {purge === 'frame'
                ? t('gallery.purge_frames_hint')
                : t('gallery.purge_sets_hint', { n: setFrames })}
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.35), marginLeft: 12 }}>
            {t('gallery.purge_keys')}
          </span>
        </div>)}

      {building && (<div style={{ font: `italic 400 15px ${serif}`, color: cream(0.55), margin: '0 0 22px' }}>
          {t('build.pick_hint')}
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.35), marginLeft: 12 }}>
            {t('build.keys')}
          </span>
        </div>)}

      
      {organizing && (<div style={{ font: `italic 400 15px ${serif}`, color: cream(0.55), margin: '0 0 22px' }}>
          {armed
                ? t('gallery.organize_armed', { name: nameOf.get(armed) ?? '' })
                : tagPick.length > 0
                    ? t('gallery.organize_selected', { n: tagPick.length })
                    : t('gallery.organize_pick')}
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.35), marginLeft: 12 }}>
            {t('gallery.organize_keys')}
          </span>
        </div>)}

      
      {!loaded && gallery.length === 0 && (<div style={{ marginBottom: 40 }}>
          <Skeleton style={{ width: 260, height: 20, borderRadius: 3, marginBottom: 18 }}/>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 14 }}>
            {Array.from({ length: 10 }, (_, i) => (<Skeleton key={i} style={{ width: '100%', aspectRatio: '3 / 4', borderRadius: 6 }}/>))}
          </div>
        </div>)}

      {grouping === 'cast' ? (spendWindow(ordered, limit, (band) => band.items.length, (band, room) => ({ ...band, items: band.items.slice(0, room) })).map(({ card, items, total }, bandIndex) => (<div key={card.id} style={{ marginBottom: 40 }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, marginBottom: 14 }}>
              <div style={{ font: `500 22px ${serif}` }}>
                {card.name || t('wall.unnamed')}{card.age != null ? `, ${card.age}` : ''}
              </div>
              
              <div style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.4) }}>
                {t('gallery.n_frames', { n: total })}
              </div>
              <div style={{ flex: 1, height: 1, background: cream(0.1) }}/>
            </div>
            
            <Grid items={items} group={EMPTY_GROUP} density={density} eagerUntil={bandIndex === 0 ? EAGER_FIRST[density] : 0} showSource onOpen={(item) => openFrame(EMPTY_GROUP, item)} onMenu={purge || organizing || building ? undefined : (ev, item) => frameMenu(ev, EMPTY_GROUP, item)} onPick={purge || organizing || building ? (item) => pickTile(EMPTY_GROUP, item) : undefined} picked={building ? isBuildPicked
                : organizing ? isTagPicked : (item) => isPicked(EMPTY_GROUP, item)} tone={building ? 'build' : organizing ? 'tag' : 'purge'} dimOthers={building && buildPick.length > 0} labelOf={labelOf} dim={organizing && !armed ? isDimmed : undefined} dividerAt={dividerFor(items)} onPeek={organizing || building ? onPeek : undefined} onStar={starFrame}/>
          </div>))) : (spendWindow(cut, limit, (group) => group.items.length, (group, room) => ({ ...group, items: group.items.slice(0, room) })).map((group, groupIndex) => {
            const order = merging ? selected.indexOf(group.scene_id) : -1;
            const mismatch = merging && !!masterRatio && group.aspect_ratio !== masterRatio;
            return (<div key={group.scene_id} style={{
                    marginBottom: 40,
                    opacity: merging && order < 0 ? 0.45 : 1,
                }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, marginBottom: 14 }}>
              {merging && (<MergeTick label="" on={order >= 0} onClick={() => toggleMerge(mergeIds, group.scene_id, setMergeIds)}/>)}
              
              {organizing && (<MergeTick label="" on={setTickOn(group)} onClick={() => tagOrPick(group.items)}/>)}
              <div style={{ font: `500 22px ${serif}` }}>{group.title}</div>
              
              <div style={{ font: `9px ${mono}`, letterSpacing: '.14em', color: cream(0.55), flex: 'none' }}>
                #{group.set_no}
              </div>
              
              {order >= 0 && (<div style={{
                        font: `600 8.5px ${mono}`, letterSpacing: '.16em', flex: 'none',
                        color: order === 0 ? '#161311' : CREAM,
                        background: order === 0 ? AMBER : 'transparent',
                        border: `1px solid ${order === 0 ? AMBER : cream(0.35)}`,
                        borderRadius: 99, padding: '3px 9px',
                    }}>
                  {order === 0 ? t('scenes.master') : order}
                </div>)}
              
              {merging && (<div title={mismatch ? t('scenes.format_mismatch') : t('scenes.format_hint')} style={{
                        font: `600 8.5px ${mono}`, letterSpacing: '.12em', flex: 'none',
                        color: mismatch ? AMBER : cream(0.4),
                        border: `1px solid ${mismatch ? AMBER : cream(0.18)}`,
                        borderRadius: 99, padding: '3px 8px',
                    }}>
                  {group.aspect_ratio}
                </div>)}
              <div style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.4) }}>
                {group.style.toUpperCase()} · INT {group.intensity} · {group.rendered_count}/{group.image_count} RENDERED
              </div>
              <div style={{ flex: 1, height: 1, background: cream(0.1) }}/>
              
              {!merging && (<SetActions group={group} cast={castOfSet(sceneById, group.scene_id)} onModel={goToModel} onScene={goToSet} onCreateFrom={createFrom} onExport={exportSet} exporting={exporting === group.scene_id}/>)}
            </div>
            <Grid items={group.items} group={group} density={density} eagerUntil={groupIndex === 0 ? EAGER_FIRST[density] : 0} onOpen={(item) => openFrame(group, item)} onMenu={purge || merging || organizing || building ? undefined : (ev, item) => frameMenu(ev, group, item)} onPick={purge || merging || organizing || building
                    ? (item) => pickTile(group, item)
                    : undefined} picked={building
                    ? isBuildPicked
                    : organizing
                        ? isTagPicked
                        : purge ? (item) => isPicked(group, item) : undefined} tone={building ? 'build' : organizing ? 'tag' : 'purge'} dimOthers={building && buildPick.length > 0} labelOf={labelOf} dim={organizing && !armed ? isDimmed : undefined} dividerAt={dividerFor(group.items)} onPeek={organizing || building ? onPeek : undefined} onStar={starFrame}/>
          </div>);
        }))}

      
      <div ref={sentinel} style={{ height: 1 }}/>
      {more && (<div style={{ textAlign: 'center', padding: '24px 0 0', font: `8.5px ${mono}`,
                letterSpacing: '.2em', color: cream(0.35) }}>
          {t('page.n_of_m', { shown: shownFrames, total: totalFrames })}
        </div>)}
      <TopButton count={shownFrames}/>

      
      {organizing && (<LabelPanel labels={labels} armed={armed} waiting={tagPick.length} onUse={useLabel} onHover={setHoverLabel} onCreate={createLabel} onOrder={orderLabels} onDelete={deleteLabel}/>)}

      
      {(organizing || building) && peek && (<Inspector item={peek} label={labelOf(peek)} bare={building} shownTier={compact ? 'wall' : 'grid'}/>)}

      
      {createFromId && sceneById.has(createFromId) && (<CreateFromDialog key={createFromId} scene={sceneById.get(createFromId)!} onClose={() => setCreateFromId(null)} onCreated={landOnCopy}/>)}

      
      {building && buildPick.length > 0 && !buildOpen && (<div style={{
                position: 'fixed', left: '50%', bottom: 22, transform: 'translateX(-50%)',
                zIndex: 60, display: 'flex', alignItems: 'center', gap: 4,
                background: AMBER, borderRadius: 99, padding: 4,
                boxShadow: '0 14px 40px rgba(0,0,0,.6)',
            }}>
          <div onClick={() => setBuildOpen(true)} style={{
                cursor: 'pointer', font: `700 10px ${mono}`, letterSpacing: '.16em',
                color: '#161311', padding: '9px 18px',
            }}>⊕ {t('build.go', { n: buildPick.length })}</div>
          <div onClick={() => setBuildPick([])} title={t('build.clear')} style={{
                cursor: 'pointer', font: `700 11px ${mono}`, color: '#161311',
                width: 28, height: 28, borderRadius: 99, display: 'grid', placeItems: 'center',
                background: 'rgba(22,19,17,.12)',
            }}>✕</div>
        </div>)}

      {buildOpen && buildPick.length > 0 && (<CreateStarDialog source="build" frames={buildPick} category={cat} onClose={() => setBuildOpen(false)} onCreated={(created) => {
                buildOff();
                landOnCopy(created, 'duplicate');
            }}/>)}

      {starSetOpen && starFrames.length > 0 && (<CreateStarDialog frames={starFrames} category={cat} onClose={() => setStarSetOpen(false)} onCreated={(created) => {
                setStarSetOpen(false);
                landOnCopy(created, 'duplicate');
            }}/>)}

      
      {(cut.length === 0 || (grouping === 'cast' && ordered.length === 0)) && gallery.length > 0 && (<div style={{ textAlign: 'center', padding: '60px 0 20px' }}>
          <div style={{ font: `italic 400 20px ${serif}`, color: cream(0.5) }}>{t('filter.no_match')}</div>
          <div onClick={() => narrow(() => { setCastFilter([]); setQuery(''); setStarsOnly(false); })} style={{
                cursor: 'pointer', display: 'inline-block', marginTop: 12,
                font: `9px ${mono}`, letterSpacing: '.16em', color: '#EFE7DB',
                border: `1px solid ${cream(0.3)}`, padding: '6px 14px', borderRadius: 99,
            }}>{t('wall.clear_filters')}</div>
        </div>)}
    </div>);
}
function toggleMerge(current: string[], id: string, set: (ids: string[]) => void) {
    set(current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
}
function spendWindow<T>(sections: T[], limit: number, size: (section: T) => number, trim: (section: T, room: number) => T): T[] {
    const out: T[] = [];
    let spent = 0;
    for (const section of sections) {
        if (spent >= limit)
            break;
        const whole = size(section);
        const room = limit - spent;
        out.push(room < whole ? trim(section, room) : section);
        spent += whole;
    }
    return out;
}
const EMPTY_GROUP: GalleryGroup = {
    scene_id: '', set_no: 0, title: '', style: '', intensity: 1, aspect_ratio: '',
    rendered_count: 0, image_count: 0, items: [],
};
function toggleStarred(render: RenderRec, mergeRender: (r: RenderRec) => void, flash: (message: string) => void) {
    const next = render.starred ? 0 : 1;
    mergeRender({ ...render, starred: next });
    return api
        .put<RenderRec>(`/api/renders/${render.id}/star`, { starred: !render.starred })
        .then((saved) => mergeRender(saved))
        .catch(() => {
        mergeRender(render);
        flash(t('error.action_failed'));
    });
}
const SET_ACTION: React.CSSProperties = {
    font: `8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.5),
    whiteSpace: 'nowrap',
};
function castOfSet(sceneById: Map<string, Scene>, sceneId: string) {
    const seen = new Set<string>();
    return (sceneById.get(sceneId)?.cast ?? []).filter((member) => {
        if (seen.has(member.card_id))
            return false;
        seen.add(member.card_id);
        return true;
    });
}
function SetActions({ group, cast, onModel, onScene, onCreateFrom, onExport, exporting, }: {
    group: GalleryGroup;
    cast: CastEntry[];
    onModel: (cardId: string) => void;
    onScene: (sceneId: string) => void;
    onCreateFrom: (sceneId: string) => void;
    onExport: (sceneId: string) => void;
    exporting: boolean;
}) {
    const subject = (useStore().vocab?.noun ?? 'card').toUpperCase();
    const rule = (<div style={{ width: 1, height: 11, alignSelf: 'center', flex: 'none', background: cream(0.18) }}/>);
    return (<div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
      
      {cast.length === 1 && (<>
          <div onClick={() => onModel(cast[0]!.card_id)} title={cast[0]!.card_name} style={{ ...SET_ACTION, cursor: 'pointer' }}>↳ {t('gallery.go_to_model', { subject })}</div>
          {rule}
        </>)}
      {cast.length > 1 && (<>
          <HoverMenu label={<div style={SET_ACTION}>↳ {t('gallery.go_to_model', { subject })} ▾</div>} title={t('gallery.go_to_model_hint')}>
            {cast.map((member) => (<HoverMenuItem key={member.card_id} label={member.card_name.toUpperCase()} onClick={() => onModel(member.card_id)}/>))}
          </HoverMenu>
          {rule}
        </>)}
      <div onClick={() => onScene(group.scene_id)} title={t('gallery.go_to_scene_hint')} style={{ ...SET_ACTION, cursor: 'pointer' }}>{t('gallery.go_to_scene')} →</div>
      {rule}
      <div onClick={() => onCreateFrom(group.scene_id)} title={t('gallery.create_from_hint')} style={{ ...SET_ACTION, cursor: 'pointer' }}>⧉ {t('gallery.create_from')}</div>
      {rule}
      <div onClick={() => !exporting && onExport(group.scene_id)} title={t('gallery.export_hint')} style={{
            ...SET_ACTION,
            cursor: exporting ? 'default' : 'pointer',
            ...(exporting ? { color: AMBER, animation: 'catPulse 1.6s infinite' } : null),
        }}>↓ {exporting ? t('gallery.export_working') : t('gallery.export')}</div>
    </div>);
}
function SharperOver({ filePath }: {
    filePath: string;
}) {
    const [ready, setReady] = useState(false);
    return (<img src={thumbUrl(filePath, 'grid')} alt="" decoding="async" draggable={false} ref={(node) => { if (node?.complete && node.naturalWidth > 0 && !ready)
        setReady(true); }} onLoad={() => setReady(true)} style={{
            position: 'absolute', inset: 0, width: '100%', height: '100%', display: 'block',
            objectFit: 'contain', zIndex: 1, opacity: ready ? 1 : 0, transition: 'opacity .15s ease',
        }}/>);
}
function Inspector({ item, label, bare = false, shownTier = 'grid' }: {
    item: GalleryItem;
    label: string | null;
    shownTier?: 'wall' | 'grid';
    bare?: boolean;
}) {
    return (<div style={{
            position: 'fixed',
            ...(bare
                ? { right: 22, bottom: 64 }
                : { left: 22, top: '50%', transform: 'translateY(-50%)' }),
            zIndex: 41, width: bare ? 440 : 380, maxWidth: bare ? '34vw' : '30vw',
            pointerEvents: 'none',
            background: '#15120F', border: `1px solid ${cream(0.22)}`, borderRadius: 10,
            boxShadow: '0 26px 70px rgba(0,0,0,.75)', padding: bare ? 6 : 10,
            display: 'flex', flexDirection: 'column', gap: 8,
        }}>
      <Frame key={item.image_id} src={item.current.file_path} seed={item.image_id} alt={item.beat} fit="contain" eager tier={shownTier} radius={5} style={{
            width: '100%', maxHeight: '62vh',
            aspectRatio: `${item.current.width || 3} / ${item.current.height || 4}`,
            background: '#0C0A08',
        }}>
        {shownTier !== 'grid' && <SharperOver filePath={item.current.file_path}/>}
      </Frame>
      {!bare && (<>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
        <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.45), flex: 'none' }}>
          {t('gallery.img_label', { n: String(item.position + 1).padStart(2, '0') })}
        </span>
        {label && (<span style={{
                    font: `600 8.5px ${mono}`, letterSpacing: '.12em', flex: 'none',
                    color: '#161311', background: CREAM, borderRadius: 99, padding: '3px 8px',
                }}>
            {label.toUpperCase()}
          </span>)}
        {item.scene_title && (<span style={{ font: `8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.35), overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {item.scene_title.toUpperCase()}
          </span>)}
      </div>
      
      {item.beat && (<div style={{ font: `italic 400 14px ${serif}`, color: cream(0.6), lineHeight: 1.35 }}>
          {item.beat}
        </div>)}
      </>)}
    </div>);
}
function LabelPanel({ labels, armed, waiting, onUse, onHover, onCreate, onOrder, onDelete, }: {
    labels: Label[];
    armed: string | null;
    waiting: number;
    onUse: (labelId: string) => void;
    onHover: (labelId: string | null) => void;
    onCreate: (name: string) => void;
    onOrder: (next: Label[]) => void;
    onDelete: (labelId: string) => void;
}) {
    const [name, setName] = useState('');
    const add = () => {
        const typed = name.trim();
        if (!typed)
            return;
        onCreate(typed);
        setName('');
    };
    const move = (index: number, delta: number) => {
        const to = index + delta;
        if (to < 0 || to >= labels.length)
            return;
        const next = [...labels];
        const [row] = next.splice(index, 1);
        next.splice(to, 0, row!);
        onOrder(next);
    };
    const arrow = (glyph: string, live: boolean, title: string, onClick: () => void) => (<span onClick={(e) => {
            e.stopPropagation();
            if (live)
                onClick();
        }} title={title} style={{
            cursor: live ? 'pointer' : 'default', padding: '0 3px',
            font: `11px/1 ${mono}`, color: live ? cream(0.6) : cream(0.18),
        }}>
      {glyph}
    </span>);
    return (<div style={{
            position: 'fixed', right: 22, bottom: 76, zIndex: 41, width: 288,
            maxHeight: '62vh', display: 'flex', flexDirection: 'column',
            background: 'rgba(16,13,11,.96)', border: `1px solid ${cream(0.2)}`,
            borderRadius: 10, boxShadow: '0 14px 40px rgba(0,0,0,.6)',
            backdropFilter: 'blur(6px)',
        }}>
      <div style={{
            display: 'flex', alignItems: 'baseline', gap: 8, padding: '11px 13px 9px',
            borderBottom: `1px solid ${cream(0.12)}`,
        }}>
        <div style={{ font: `600 9px ${mono}`, letterSpacing: '.2em', color: CREAM }}>
          {t('gallery.labels_title')}
        </div>
        <div style={{ flex: 1 }}/>
        <div style={{ font: `8.5px ${mono}`, letterSpacing: '.14em', color: waiting ? AMBER : cream(0.35) }}>
          {waiting > 0 ? t('gallery.organize_waiting', { n: waiting }) : t('gallery.label_count', { n: labels.length })}
        </div>
      </div>

      <div style={{ overflowY: 'auto', padding: '6px 0' }} onMouseLeave={() => onHover(null)}>
        {labels.length === 0 && (<div style={{ font: `italic 400 13px ${serif}`, color: cream(0.45), padding: '10px 13px 14px', lineHeight: 1.45 }}>
            {t('gallery.label_none')}
          </div>)}
        {labels.map((label, index) => {
            const on = armed === label.id;
            return (<div key={label.id} onClick={() => onUse(label.id)} onMouseEnter={() => onHover(label.id)} title={waiting > 0 ? t('gallery.label_tag_hint') : t('gallery.label_arm_hint')} style={{
                    display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer',
                    padding: '6px 10px 6px 13px',
                    background: on ? AMBER : 'transparent',
                    color: on ? '#161311' : CREAM,
                }}>
              <span style={{ font: `600 8.5px ${mono}`, letterSpacing: '.12em', opacity: 0.65, flex: 'none' }}>
                {String(index + 1).padStart(2, '0')}
              </span>
              <span style={{
                    flex: 1, font: `600 10px ${mono}`, letterSpacing: '.1em',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                }}>
                {label.name.toUpperCase()}
              </span>
              <span style={{ font: `8.5px ${mono}`, letterSpacing: '.1em', opacity: 0.6, flex: 'none' }}>
                {label.n}
              </span>
              {arrow('▲', index > 0, t('gallery.label_up'), () => move(index, -1))}
              {arrow('▼', index < labels.length - 1, t('gallery.label_down'), () => move(index, 1))}
              <span onClick={(e) => {
                    e.stopPropagation();
                    onDelete(label.id);
                }} title={t('gallery.label_delete')} style={{ cursor: 'pointer', padding: '0 2px 0 4px', font: `11px/1 ${mono}`, color: on ? '#161311' : cream(0.4) }}>
                ×
              </span>
            </div>);
        })}
      </div>

      <div style={{ display: 'flex', gap: 6, padding: '9px 11px', borderTop: `1px solid ${cream(0.12)}` }}>
        <input value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                e.stopPropagation();
                add();
            }
        }} placeholder={t('gallery.label_new')} maxLength={40} style={{
            flex: 1, minWidth: 0, background: 'transparent', color: CREAM,
            border: `1px solid ${cream(0.2)}`, borderRadius: 99, outline: 'none',
            font: `10px ${mono}`, letterSpacing: '.1em', padding: '6px 11px',
        }}/>
        <div onClick={add} style={{
            cursor: 'pointer', flex: 'none', font: `600 9px ${mono}`, letterSpacing: '.14em',
            color: name.trim() ? '#161311' : cream(0.35),
            background: name.trim() ? CREAM : 'transparent',
            border: `1px solid ${name.trim() ? CREAM : cream(0.2)}`,
            borderRadius: 99, padding: '6px 11px', display: 'flex', alignItems: 'center',
        }}>
          {t('gallery.label_add')}
        </div>
      </div>

      
      <div style={{ font: `8px ${mono}`, letterSpacing: '.1em', color: cream(0.3), padding: '0 13px 10px', lineHeight: 1.6 }}>
        {t('gallery.label_export_note')}
      </div>
    </div>);
}
function MergeTick({ label, on, onClick }: {
    label: string;
    on: boolean;
    onClick: () => void;
}) {
    return (<div onClick={onClick} style={{
            cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 6,
            font: `9px ${mono}`, letterSpacing: '.1em',
            color: on ? '#161311' : cream(0.55),
            background: on ? CREAM : 'transparent',
            border: `1px solid ${on ? CREAM : cream(0.2)}`,
            borderRadius: 99, padding: label ? '4px 11px' : '4px 8px', whiteSpace: 'nowrap',
        }}>
      {on ? '☑' : '☐'}{label ? ` ${label}` : ''}
    </div>);
}
function Grid({ items, group, density, eagerUntil = 0, showSource, picked, tone = 'purge', labelOf, dim, dividerAt = null, onOpen, onPick, onPeek, onStar, onMenu, dimOthers = false, }: {
    onMenu?: (ev: React.MouseEvent, item: GalleryItem) => void;
    items: GalleryItem[];
    group: GalleryGroup;
    density: Density;
    eagerUntil?: number;
    showSource?: boolean;
    picked?: (item: GalleryItem) => boolean;
    onOpen: (item: GalleryItem) => void;
    onPick?: (item: GalleryItem) => void;
    tone?: 'purge' | 'tag' | 'build';
    labelOf?: (item: GalleryItem) => string | null;
    dim?: (item: GalleryItem) => boolean;
    dividerAt?: number | null;
    onPeek?: (item: GalleryItem | null) => void;
    dimOthers?: boolean;
    onStar: (item: GalleryItem) => void;
}) {
    const { flash, scenes } = useStore();
    const setNoByScene = useMemo(() => (showSource ? new Map(scenes.map((s) => [s.id, s.set_no])) : null), [showSource, scenes]);
    const compact = density !== 'full';
    const mini = density === 'mini';
    const picking = !!onPick;
    const tagging = tone === 'tag' || tone === 'build';
    const building = tone === 'build';
    const dimming = !!dim;
    const gap = mini ? 5 : compact ? 8 : 16;
    const gridRef = useRef<HTMLDivElement>(null);
    const [rule, setRule] = useState<{
        x: number;
        y: number;
        h: number;
        vertical: boolean;
    } | null>(null);
    useLayoutEffect(() => {
        const host = gridRef.current;
        if (host === null || dividerAt === null || dividerAt < 1) {
            setRule(null);
            return;
        }
        const place = () => {
            const cell = host.children[dividerAt] as HTMLElement | undefined;
            const before = host.children[dividerAt - 1] as HTMLElement | undefined;
            if (!cell || !before)
                return setRule(null);
            const next = {
                x: cell.offsetLeft,
                y: cell.offsetTop,
                h: cell.offsetHeight,
                vertical: cell.offsetTop === before.offsetTop,
            };
            setRule((current) => current
                && current.x === next.x && current.y === next.y
                && current.h === next.h && current.vertical === next.vertical
                ? current
                : next);
        };
        place();
        const observer = new ResizeObserver(place);
        observer.observe(host);
        return () => observer.disconnect();
    }, [dividerAt, items.length, density]);
    return (<div ref={gridRef} style={{
            display: 'grid', position: 'relative',
            overflowAnchor: 'none',
            gridTemplateColumns: compact
                ? `repeat(auto-fill, minmax(${TILE_MIN[density]}px, 1fr))`
                : 'repeat(5, minmax(0, 1fr))',
            gap,
        }}>
      {items.map((item, index) => {
            const on = picking && !!picked?.(item);
            const awaiting = (item.pending_pick ?? 0) > 1 && item.revisions.length > 1;
            const deciding = !awaiting && !!noteFrames(item);
            const flagged = awaiting
                ? { text: t('gallery.awaiting_pick', { n: item.pending_pick }),
                    hint: t('gallery.awaiting_pick_hint', { n: item.pending_pick }) }
                : deciding
                    ? { text: t('gallery.awaiting_note'), hint: t('gallery.awaiting_note_hint') }
                    : null;
            const label = labelOf?.(item) ?? null;
            return (<div key={`${item.scene_id ?? group.scene_id}:${item.image_id}`} onClick={() => (onPick ? onPick(item) : onOpen(item))} onContextMenu={onMenu ? (ev) => onMenu(ev, item) : undefined} onMouseEnter={onPeek ? () => onPeek(item) : undefined} onMouseLeave={onPeek ? () => onPeek(null) : undefined} style={{
                    cursor: 'pointer', position: 'relative',
                    ...(dimming ? { transition: 'opacity .12s ease' } : null),
                    ...(on && !tagging ? { opacity: 0.3 } : null),
                    ...(on && tagging && !building
                        ? { outline: `2px solid ${AMBER}`, outlineOffset: -2 }
                        : null),
                    ...(on && building ? { outline: `1px solid ${AMBER}`, outlineOffset: 1 } : null),
                    ...(!on && building && dimOthers ? { opacity: 0.4 } : null),
                    ...(dim?.(item) ? { opacity: 0.3 } : null),
                    ...(compact
                        ? { background: 'transparent' }
                        : { background: '#F2EDE4', padding: '7px 7px 0', boxShadow: '0 10px 24px rgba(0,0,0,.5)' }),
                }}>
          
          <Frame src={item.current.file_path} seed={item.image_id} alt={item.beat} eager={index < eagerUntil} tier={compact ? 'wall' : 'grid'} style={{ width: '100%', aspectRatio: `${item.current.width || 3} / ${item.current.height || 4}` }}/>
          
          {on && !tagging && (<span style={{
                        position: 'absolute', inset: 0, zIndex: 1, pointerEvents: 'none',
                        background: 'rgba(224,87,74,.42)',
                    }}/>)}
          
          {flagged && (<span style={{
                        position: 'absolute', inset: 0, zIndex: 1, pointerEvents: 'none',
                        background: 'rgba(10,8,7,.52)', border: `2px solid ${AMBER}`,
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        textAlign: 'center', padding: 4, boxSizing: 'border-box',
                    }} title={flagged.hint}>
              {!mini && (<span style={{
                            font: `600 ${compact ? 8 : 9}px ${mono}`, letterSpacing: '.14em',
                            color: '#161311', background: AMBER, borderRadius: 99,
                            padding: compact ? '4px 8px' : '5px 11px',
                        }}>
                  {flagged.text}
                </span>)}
            </span>)}
          
          <span onClick={(e) => {
                    e.stopPropagation();
                    onStar(item);
                }} title={item.current.starred ? t('gallery.unstar_frame_hint') : t('gallery.star_frame_hint')} style={{
                    position: 'absolute', top: compact ? 3 : 10, left: compact ? 4 : 11,
                    cursor: 'pointer', font: `${mini ? 11 : compact ? 13 : 15}px/1 ${mono}`,
                    padding: '2px 4px', zIndex: 2,
                    pointerEvents: picking ? 'none' : undefined,
                    color: item.current.starred ? AMBER : 'rgba(255,255,255,.6)',
                    textShadow: '0 1px 5px rgba(0,0,0,.9)',
                }}>
            {item.current.starred ? '★' : '☆'}
          </span>
          
          {!mini && label && (<span style={{
                        position: 'absolute', top: compact ? 3 : 10, right: compact ? 4 : 11,
                        zIndex: 2, pointerEvents: 'none', maxWidth: '70%',
                        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                        font: `600 ${compact ? 7.5 : 8.5}px ${mono}`, letterSpacing: '.12em',
                        color: '#161311', background: CREAM, borderRadius: 99,
                        padding: compact ? '3px 6px' : '4px 9px',
                    }}>
              {label.toUpperCase()}
            </span>)}
          
          {!compact && (<div style={{ font: `8px ${mono}`, letterSpacing: '.12em', color: '#8A8177', textAlign: 'center', padding: '6px 0 8px' }}>
              
              <span role="button" title={t('gallery.copy_ref')} onClick={(event) => {
                        event.stopPropagation();
                        copyFrameRef(item, item.scene_title ?? group.title, flash, setNoByScene && item.scene_id ? setNoByScene.get(item.scene_id) : group.set_no);
                    }} style={{ cursor: 'copy', borderBottom: '1px dotted #A79E93' }}>
                {imgCaption(setNoByScene && item.scene_id ? setNoByScene.get(item.scene_id) : group.set_no, item.position)}
              </span>
              {item.revisions.length > 1 ? ` · ${t('gallery.n_revs', { n: item.revisions.length })}` : ''}
              
              {showSource && item.scene_title && (<div style={{ color: '#A79E93', letterSpacing: '.1em', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {item.scene_title.toUpperCase()}
                </div>)}
            </div>)}
        </div>);
        })}
      
      {rule && (<span aria-hidden style={{
                position: 'absolute', pointerEvents: 'none', zIndex: 3,
                background: AMBER,
                boxShadow: `0 0 6px ${AMBER}, 0 0 16px rgba(217,164,65,.55)`,
                borderRadius: 2,
                ...(rule.vertical
                    ? { left: rule.x - gap / 2 - 1, top: rule.y, width: 2, height: rule.h }
                    : { left: 0, right: 0, top: rule.y - gap / 2 - 1, height: 2 }),
            }}/>)}
    </div>);
}
const MIN_ZOOM = 1;
const MAX_ZOOM = 8;
const WHEEL_RATE = 0.0014;
const PINCH_RATE = 0.01;
const WHEEL_STEP_MAX = 0.35;
const VIEWER_CHAIN_KEY = 'castden.viewer_chain';
const VIEWER_STARS_KEY = 'castden.viewer_stars_only';
const DOUBLE_SPACE_MS = 280;
export function FullscreenViewer() {
    const { viewer, setViewer, gallery, scenes, jobs, labels, vocab, action, save, mergeScene, mergeRender, dropFrames, flash } = useStore();
    const [zoom, setZoom] = useState(1);
    const [pan, setPan] = useState({ x: 0, y: 0 });
    const [dragging, setDragging] = useState(false);
    const [armed, setArmed] = useState<'frame' | 'set' | null>(null);
    const [noteOpen, setNoteOpen] = useState(false);
    const [remixOpen, setRemixOpen] = useState(false);
    const [moreOpen, setMoreOpen] = useState(false);
    const [chain, setChain] = useState(() => localStorage.getItem(VIEWER_CHAIN_KEY) === '1');
    const toggleChain = () => {
        setChain((on) => {
            localStorage.setItem(VIEWER_CHAIN_KEY, on ? '0' : '1');
            return !on;
        });
    };
    const [starsOnly, setStarsOnly] = useState(() => localStorage.getItem(VIEWER_STARS_KEY) === '1');
    const toggleStarsOnly = () => {
        setStarsOnly((on) => {
            localStorage.setItem(VIEWER_STARS_KEY, on ? '0' : '1');
            return !on;
        });
    };
    const spaceTimer = useRef<number | undefined>(undefined);
    const spaceHeld = useRef<(() => void) | null>(null);
    const stageRef = useRef<HTMLDivElement>(null);
    const imgRef = useRef<HTMLImageElement>(null);
    const activeThumbRef = useRef<HTMLImageElement>(null);
    const armTimer = useRef<number>(undefined);
    const zoomRef = useRef(zoom);
    const panRef = useRef(pan);
    zoomRef.current = zoom;
    panRef.current = pan;
    const reset = () => {
        setZoom(1);
        setPan({ x: 0, y: 0 });
    };
    const group: GalleryGroup | null = useMemo(() => gallery.find((g) => g.scene_id === viewer?.group.scene_id) ?? null, [gallery, viewer]);
    const ranks = useMemo(() => labelRanks(labels), [labels]);
    const items = useMemo(() => organised(group?.items ?? [], ranks), [group, ranks]);
    const index = Math.min(viewer?.index ?? 0, Math.max(0, items.length - 1));
    const origin = viewer?.origin ?? 'gallery';
    const scene = useMemo(() => {
        const sceneId = items[index]?.scene_id ?? group?.scene_id;
        return scenes.find((s) => s.id === sceneId) ?? null;
    }, [scenes, items, index, group?.scene_id]);
    useEffect(() => {
        if (viewer && items.length === 0)
            setViewer(null);
    }, [viewer, items.length, setViewer]);
    useEffect(() => {
        if (viewer)
            return;
        window.clearTimeout(spaceTimer.current);
        spaceHeld.current = null;
    }, [viewer]);
    useEffect(() => {
        setNoteOpen(false);
        setArmed(null);
        window.clearTimeout(armTimer.current);
    }, [index, group?.scene_id]);
    useEffect(() => {
        const stage = stageRef.current;
        if (!stage)
            return;
        const onWheel = (e: WheelEvent) => {
            e.preventDefault();
            const current = zoomRef.current;
            const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? stage.clientHeight : 1;
            const rate = e.ctrlKey ? PINCH_RATE : WHEEL_RATE;
            const step = Math.max(-WHEEL_STEP_MAX, Math.min(WHEEL_STEP_MAX, e.deltaY * unit * rate));
            const next = Math.min(Math.max(MAX_ZOOM, oneToOne()), Math.max(MIN_ZOOM, current * Math.exp(-step)));
            if (next === current)
                return;
            if (next === MIN_ZOOM) {
                setZoom(MIN_ZOOM);
                setPan({ x: 0, y: 0 });
                return;
            }
            const rect = stage.getBoundingClientRect();
            const cx = e.clientX - rect.left - rect.width / 2;
            const cy = e.clientY - rect.top - rect.height / 2;
            const ratio = next / current;
            const p = panRef.current;
            setZoom(next);
            setPan({ x: cx - (cx - p.x) * ratio, y: cy - (cy - p.y) * ratio });
        };
        stage.addEventListener('wheel', onWheel, { passive: false });
        return () => stage.removeEventListener('wheel', onWheel);
    }, []);
    const oneToOne = () => {
        const img = imgRef.current;
        if (!img || !img.naturalWidth || !img.offsetWidth)
            return 1;
        return img.naturalWidth / img.offsetWidth;
    };
    const toggleActual = (clientX: number, clientY: number) => {
        const stage = stageRef.current;
        if (!stage)
            return;
        if (zoomRef.current > MIN_ZOOM) {
            reset();
            return;
        }
        const next = oneToOne();
        if (next <= 1.001)
            return;
        const rect = stage.getBoundingClientRect();
        const cx = clientX - rect.left - rect.width / 2;
        const cy = clientY - rect.top - rect.height / 2;
        const p = panRef.current;
        setZoom(next);
        setPan({ x: cx - (cx - p.x) * next, y: cy - (cy - p.y) * next });
    };
    const onPointerDown = (e: React.PointerEvent) => {
        if (e.target !== stageRef.current && e.target !== imgRef.current)
            return;
        if (e.button !== 0)
            return;
        const panning = zoomRef.current > MIN_ZOOM;
        if (panning)
            e.preventDefault();
        const start = { x: e.clientX, y: e.clientY };
        const origin = { ...panRef.current };
        let moved = false;
        if (panning)
            setDragging(true);
        const onMove = (ev: PointerEvent) => {
            if (Math.abs(ev.clientX - start.x) + Math.abs(ev.clientY - start.y) > 4)
                moved = true;
            if (panning) {
                setPan({ x: origin.x + (ev.clientX - start.x), y: origin.y + (ev.clientY - start.y) });
            }
        };
        const detach = () => {
            setDragging(false);
            window.removeEventListener('pointermove', onMove);
            window.removeEventListener('pointerup', onUp);
            window.removeEventListener('pointercancel', onCancel);
        };
        const onUp = (ev: PointerEvent) => {
            detach();
            if (!moved)
                toggleActual(ev.clientX, ev.clientY);
        };
        const onCancel = () => detach();
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', onUp);
        window.addEventListener('pointercancel', onCancel);
    };
    useEffect(() => {
        activeThumbRef.current?.scrollIntoView({ block: 'nearest' });
    }, [viewer?.index, viewer?.group.scene_id]);
    useEffect(() => {
        if (items.length < 2)
            return;
        const at = (d: number) => items[(index + d + items.length) % items.length];
        preloadMedia([at(1)?.current.file_path, at(-1)?.current.file_path]);
        return () => preloadMedia([]);
    }, [items, index]);
    const item: GalleryItem | undefined = items[index];
    const itemRef = useRef<GalleryItem | undefined>(undefined);
    itemRef.current = item;
    const pendingCount = item?.pending_pick ?? 0;
    const picking = pendingCount > 1 && (item?.revisions.length ?? 0) > 1;
    const candidates = picking && item ? item.revisions.slice(-pendingCount) : [];
    const decision = item && !picking ? noteFrames(item) : null;
    const pick = (renderId: string | null) => {
        if (!item)
            return;
        action(async () => {
            await api.post(`/api/images/${item.image_id}/pick`, { render_id: renderId });
            flash(renderId
                ? t('gallery.picked', { n: String(item.position + 1).padStart(2, '0') })
                : t('gallery.picked_none'));
        });
    };
    const decide = (keep: 'edit' | 'original') => {
        if (!item)
            return;
        const n = String(item.position + 1).padStart(2, '0');
        action(async () => {
            await api.post(`/api/images/${item.image_id}/note-decision`, { keep });
            flash(t(keep === 'edit' ? 'gallery.note_kept_edit' : 'gallery.note_kept_original', { n }));
        });
    };
    const remove = () => {
        const doomed = itemRef.current;
        if (!doomed)
            return;
        setNoteOpen(false);
        dropFrames([{ image_id: doomed.image_id, render_id: doomed.current.id }]);
    };
    const arm = (which: 'frame' | 'set', run: () => void) => {
        window.clearTimeout(armTimer.current);
        if (armed === which) {
            setArmed(null);
            run();
            return;
        }
        setArmed(which);
        armTimer.current = window.setTimeout(() => setArmed(null), 4000);
    };
    const starThis = () => {
        if (!item)
            return;
        toggleStarred(item.current, mergeRender, flash);
    };
    const toggleStar = () => {
        if (!scene)
            return;
        save(async () => {
            const updated = await api.put<Scene>(`/api/scenes/${scene.id}/star`, { starred: !scene.starred });
            mergeScene(updated);
            flash(updated.starred ? `★ ${t('gallery.set')}` : `☆ ${t('gallery.set')}`);
            return updated;
        }, { merged: true });
    };
    const stepStarred = (d: number) => {
        if (!group || !items.length)
            return;
        const n = items.length;
        for (let i = index + d; i >= 0 && i < n; i += d) {
            const item = items[i];
            if (item && isStarred(item)) {
                setViewer({ group, index: i, origin });
                return;
            }
        }
        if (chain) {
            const at = gallery.findIndex((g) => g.scene_id === group.scene_id);
            for (let s = 1; at >= 0 && s < gallery.length; s++) {
                const to = gallery[(((at + d * s) % gallery.length) + gallery.length) % gallery.length];
                if (!to)
                    continue;
                const list = organised(to.items, ranks);
                let hit = -1;
                for (let k = 0; k < list.length; k++) {
                    const i = d > 0 ? k : list.length - 1 - k;
                    const candidate = list[i];
                    if (candidate && isStarred(candidate)) {
                        hit = i;
                        break;
                    }
                }
                if (hit >= 0) {
                    setViewer({ group: to, index: hit, origin });
                    return;
                }
            }
        }
        for (let k = 0; k < n; k++) {
            const i = d > 0 ? k : n - 1 - k;
            const item = items[i];
            if (item && isStarred(item)) {
                if (i !== index)
                    setViewer({ group, index: i, origin });
                return;
            }
        }
        flash(t('gallery.no_starred_frames'));
    };
    const step = (d: number) => {
        if (!group || !items.length)
            return;
        if (starsOnly) {
            stepStarred(d);
            return;
        }
        const next = index + d;
        if (next >= 0 && next < items.length) {
            setViewer({ group, index: next, origin });
            return;
        }
        const wrap = () => setViewer({ group, index: (next + items.length) % items.length, origin });
        if (!chain) {
            wrap();
            return;
        }
        const at = gallery.findIndex((g) => g.scene_id === group.scene_id);
        const to = at < 0 ? null : gallery[(at + d + gallery.length) % gallery.length];
        if (!to || !to.items.length || to.scene_id === group.scene_id) {
            wrap();
            return;
        }
        setViewer({ group: to, index: d > 0 ? 0 : to.items.length - 1, origin });
    };
    useEffect(() => {
        if (!viewer)
            return;
        const onKey = (e: KeyboardEvent) => {
            const typing = e.target instanceof HTMLElement
                && ['INPUT', 'TEXTAREA'].includes(e.target.tagName);
            if (remixOpen)
                return;
            if (spaceHeld.current) {
                window.clearTimeout(spaceTimer.current);
                const held = spaceHeld.current;
                spaceHeld.current = null;
                if (e.key === ' ') {
                    e.preventDefault();
                    toggleStar();
                    return;
                }
                held();
            }
            if (e.key === 'Escape') {
                if (noteOpen)
                    setNoteOpen(false);
                else
                    setViewer(null);
                return;
            }
            if (typing)
                return;
            if ((e.key === 's' || e.key === 'S') && !e.metaKey && !e.ctrlKey && !e.altKey) {
                e.preventDefault();
                toggleStarsOnly();
            }
            if (e.key === 'ArrowRight')
                step(1);
            if (e.key === 'ArrowLeft')
                step(-1);
            if (e.key === ' ') {
                e.preventDefault();
                spaceHeld.current = starThis;
                spaceTimer.current = window.setTimeout(() => {
                    spaceHeld.current = null;
                    starThis();
                    step(1);
                }, DOUBLE_SPACE_MS);
            }
            if (e.key === 'Delete' || e.key === 'Backspace') {
                e.preventDefault();
                arm('frame', remove);
            }
            if (e.key === 'Enter') {
                e.preventDefault();
                toggleChain();
            }
            if (picking) {
                const slot = Number(e.key);
                if (Number.isInteger(slot) && slot >= 1 && slot <= candidates.length) {
                    e.preventDefault();
                    pick(candidates[slot - 1]!.id);
                }
                if (e.key === '0') {
                    e.preventDefault();
                    pick(null);
                }
            }
            if (decision) {
                if (e.key === '1') {
                    e.preventDefault();
                    decide('original');
                }
                if (e.key === '2') {
                    e.preventDefault();
                    decide('edit');
                }
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [viewer, setViewer, group, index, items.length, noteOpen, remixOpen, origin, chain, starsOnly, gallery, armed, scene]);
    if (!viewer || !group || !items.length || !item)
        return null;
    const working = jobs.some((job) => job.target_id === item.image_id && ['queued', 'running'].includes(job.state));
    const writeAndRender = (keepNote = false) => action(async () => {
        await api.post(`/api/images/${item.image_id}/write`, { and_render: true, keep_note: keepNote });
        const n = String(item.position + 1).padStart(2, '0');
        flash(t(keepNote ? 'gallery.write_kept_queued' : 'gallery.write_queued', { n }));
    });
    const rerender = (count = 1) => action(async () => {
        await api.post(`/api/images/${item.image_id}/render`, count > 1 ? { count } : {});
        const n = String(item.position + 1).padStart(2, '0');
        flash(count > 1 ? t('gallery.batch_queued', { n, count }) : t('gallery.rerender_queued', { n }));
    });
    const unanswered = (i: GalleryItem) => (i.pending_pick ?? 0) > 1 || !!noteFrames(i);
    const pendingShots = gallery.reduce((n, g) => n + g.items.filter(unanswered).length, 0);
    const nextPending = () => {
        const flat = gallery.flatMap((g) => g.items.map((i, at) => ({ g, i, at })));
        const here = flat.findIndex((e) => e.g.scene_id === group.scene_id && e.i.image_id === item.image_id);
        for (let step = 1; step <= flat.length; step++) {
            const entry = flat[(Math.max(0, here) + step) % flat.length]!;
            if (unanswered(entry.i)) {
                setViewer({ group: entry.g, index: entry.at, origin });
                return;
            }
        }
        flash(t('gallery.no_pending_picks'));
    };
    const removeSet = () => {
        if (!scene)
            return;
        const title = scene.title;
        setViewer(null);
        action(async () => {
            const result = await api.del<{
                cascade: string;
            }>(`/api/scenes/${scene.id}`);
            flash(result.cascade || title);
        });
    };
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 60, background: 'rgba(8,6,5,.97)', display: 'flex', flexDirection: 'column' }}>
      <div style={{ flex: 'none', display: 'flex', alignItems: 'center', gap: 12, padding: '10px 22px' }}>
        
        <button type="button" title={t('gallery.copy_ref')} onClick={() => copyFrameRef(item, item.scene_title ?? group.title, flash, scene?.set_no ?? group?.set_no)} style={{ display: 'flex', alignItems: 'center', gap: 12, background: 'none', border: 'none', padding: 0, cursor: 'copy' }}>
          <span style={{ font: `600 9px ${mono}`, letterSpacing: '.2em', color: '#D9C9A8' }}>
            
            {(item.scene_title ?? group.title).toUpperCase()}
          </span>
          <span style={{ font: `8px ${mono}`, letterSpacing: '.12em', color: '#161311', background: CREAM, padding: '3px 8px', borderRadius: 99 }}>
            REV {item.current.revision} — CURRENT
          </span>
          <span style={{ font: `600 8px ${mono}`, color: cream(0.75), borderBottom: `1px dotted ${cream(0.4)}` }}>
            {imgCaption(scene?.set_no ?? group?.set_no, item.position)}
          </span>
          {item.current.recipe_id && (<span style={{ font: `600 8px ${mono}`, letterSpacing: '.1em', color: AMBER, border: `1px solid ${cream(0.25)}`, padding: '2px 7px', borderRadius: 99 }}>
              {item.current.recipe_id}
            </span>)}
          <ModeratedTag record={item.current.moderation}/>
        </button>
        <span style={{ font: `8px ${mono}`, color: cream(0.4) }}>
          {index + 1}/{items.length} · ←→ STEP · SPACE ★ · SPACE×2 ★ SET · S ★ ONLY · DEL ✕2 · ↵ MODE · CLICK = 100% · ESC CLOSES
        </span>
        <div style={{ flex: 1 }}/>
        
        {working && (<span style={{ font: `8px ${mono}`, letterSpacing: '.14em', color: AMBER }}>{t('action.queued')}</span>)}
        
        
        
        <span onClick={toggleChain} title={t('gallery.chain_hint')} style={{
            cursor: 'pointer', font: `8px ${mono}`, letterSpacing: '.14em',
            color: chain ? '#D9C9A8' : cream(0.35), whiteSpace: 'nowrap',
        }}>
          ↵ {chain ? t('gallery.chain_next') : t('gallery.chain_loop')}
        </span>
        <span onClick={toggleStarsOnly} title={t('gallery.stars_only_hint')} style={{
            cursor: 'pointer', font: `8px ${mono}`, letterSpacing: '.14em',
            color: starsOnly ? AMBER : cream(0.35), whiteSpace: 'nowrap',
        }}>
          S {starsOnly ? `★ ${t('gallery.stars_only')}` : `☆ ${t('gallery.stars_all')}`}
        </span>
        {scene && (<ViewerAction label={scene.starred ? `★ ${t('gallery.set')}` : `☆ ${t('gallery.set')}`} title={scene.starred ? t('scenes.unstar_hint') : t('scenes.star_hint')} active={!!scene.starred} onClick={toggleStar}/>)}
        
        {pendingShots > 0 && (<ViewerAction label={`⊞ ${t('gallery.pending_n', { n: pendingShots })}`} title={t('gallery.sweep_hint')} active onClick={nextPending}/>)}
        
        <ViewerAction label={`↻×3`} title={working ? t('gallery.render_in_flight') : t('gallery.three_seeds_hint')} disabled={working} onClick={() => rerender(3)}/>
        <ViewerAction label={`✎ ${t('gallery.note')}`} title={t('gallery.say_what_to_change')} active={noteOpen} onClick={() => setNoteOpen((open) => !open)}/>
        
        <ViewerMenu open={moreOpen} setOpen={setMoreOpen} label={t('gallery.more')}>
          
          <MenuItem glyph="⤳" label={t('remix.eyebrow')} note={t('remix.question')} onClick={() => { setMoreOpen(false); setRemixOpen(true); }}/>
          <MenuItem glyph="✍" label={t('gallery.write_render')} note={t('gallery.write_render_note')} disabled={working} onClick={() => { setMoreOpen(false); writeAndRender(false); }}/>
          
          <MenuItem glyph="✎" label={t('gallery.write_keep_note')} note={t('gallery.write_keep_note_note')} disabled={working} onClick={() => { setMoreOpen(false); writeAndRender(true); }}/>
          
          <MenuItem glyph="↻" label={t('gallery.re_render')} note={working ? t('gallery.render_in_flight') : t('gallery.same_prompt_new_seed')} disabled={working} onClick={() => { setMoreOpen(false); rerender(1); }}/>
          {vocab?.capabilities?.motion !== false && <></>}
          
          <MenuItem glyph="🗑" danger label={armed === 'frame'
            ? t('gallery.delete_frame_shot')
            : t('gallery.delete_render_shot')} note={armed === 'frame'
            ? t('gallery.click_again_delete_shot', { n: item.revisions.length })
            : t('gallery.n_revs', { n: item.revisions.length })} onClick={() => arm('frame', () => { setMoreOpen(false); remove(); })}/>
          
          {origin === 'scenes' && scene && (<>
              <div style={{ height: 1, background: cream(0.12), margin: '3px 0' }}/>
              <MenuItem glyph="🗑" danger label={armed === 'set'
                ? t('gallery.delete_set')
                : `${t('gallery.delete_set')} · ${t('gallery.set')}`} note={armed === 'set'
                ? t('gallery.click_again_delete_set', { n: group.items.length })
                : t('gallery.n_frames', { n: group.items.length })} onClick={() => arm('set', () => { setMoreOpen(false); removeSet(); })}/>
            </>)}
        </ViewerMenu>
        <div onClick={() => setViewer(null)} style={{ cursor: 'pointer', font: `15px ${mono}`, color: cream(0.6), padding: '4px 8px' }}>✕</div>
      </div>
      <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
        
        <div style={{
            flex: 'none', width: 116, overflowY: 'auto', overflowX: 'hidden',
            display: 'flex', flexDirection: 'column', gap: 8,
            padding: '12px 12px 16px', borderRight: `1px solid ${cream(0.12)}`,
        }}>
          
          
          {items.map((thumb, i) => (<div key={thumb.image_id} style={{ position: 'relative', flex: 'none' }}>
              <RecoverableImage ref={i === index ? activeThumbRef : undefined} src={thumbUrl(thumb.current.file_path, 'wall')} onClick={() => setViewer({ group, index: i, origin })} loading="lazy" decoding="async" style={{
                cursor: 'pointer', width: '100%', display: 'block',
                aspectRatio: `${thumb.current.width || 3} / ${thumb.current.height || 4}`,
                objectFit: 'cover',
                background: '#241F1B',
                outline: `2px solid ${i === index ? CREAM : 'transparent'}`,
                outlineOffset: -2,
                opacity: i === index ? 1 : 0.45,
            }} alt=""/>
              {!!thumb.current.starred && (<span style={{
                    position: 'absolute', top: 2, left: 3, pointerEvents: 'none',
                    font: `12px/1 ${mono}`, color: AMBER,
                    textShadow: '0 1px 5px rgba(0,0,0,.9)',
                }}>★</span>)}
            </div>))}
        </div>
        
        <div ref={stageRef} onPointerDown={onPointerDown} style={{
            flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center',
            position: 'relative', overflow: 'hidden', touchAction: 'none',
            cursor: zoom > 1
                ? dragging ? 'grabbing' : 'grab'
                : 'zoom-in',
        }}>
          <div onClick={(e) => { e.stopPropagation(); step(-1); }} style={{ cursor: 'pointer', position: 'absolute', left: 18, font: `26px ${serif}`, color: cream(0.5), padding: 20, zIndex: 2 }}>‹</div>
          {picking ? (<PickGrid frames={candidates} width={item.current.width || 3} height={item.current.height || 4} onPick={pick}/>) : decision ? (<NoteDecision imageId={item.image_id} historyId={item.pending_note} before={decision.before} after={decision.after} width={item.current.width || 3} height={item.current.height || 4} onDecide={decide}/>) : (<RecoverableImage ref={imgRef} src={mediaUrl(item.current.file_path)} draggable={false} style={{
                maxHeight: '100%', maxWidth: '100%', objectFit: 'contain',
                boxShadow: '0 30px 80px rgba(0,0,0,.7)',
                transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                transformOrigin: 'center center',
                transition: dragging ? 'none' : 'transform .08s linear',
                userSelect: 'none',
            }} alt={item.beat}/>)}
          <div onClick={(e) => { e.stopPropagation(); step(1); }} style={{ cursor: 'pointer', position: 'absolute', right: 18, font: `26px ${serif}`, color: cream(0.5), padding: 20, zIndex: 2 }}>›</div>
          {zoom !== 1 && (<div onClick={(e) => { e.stopPropagation(); reset(); }} style={{
                position: 'absolute', right: 18, bottom: 14, zIndex: 3, cursor: 'pointer',
                font: `9px ${mono}`, letterSpacing: '.14em', color: CREAM,
                background: 'rgba(12,10,8,.75)', border: `1px solid ${cream(0.25)}`,
                borderRadius: 99, padding: '5px 11px',
            }}>
              {zoom.toFixed(1)}× · {Math.abs(zoom - oneToOne()) < 0.02 ? '100%' : t('action.reset')}
            </div>)}
          {noteOpen && (<NotePanel imageId={item.image_id} renderId={item.current.id} onClose={() => setNoteOpen(false)} onSent={() => {
                setNoteOpen(false);
                flash(t('gallery.revising', { n: String(item.position + 1).padStart(2, '0') }));
            }}/>)}
        </div>
        
        {remixOpen && (<RemixDialog imageId={item.image_id} onClose={() => setRemixOpen(false)} onRemixed={(_remixed, target) => {
                setRemixOpen(false);
                flash(t('remix.queued', { title: target.title }));
            }}/>)}
      </div>
    </div>);
}
const PICK_GAP = 10;
type Tile = {
    w: number;
    h: number;
    cols: number;
};
function useTileGrid(count: number, ratio: number) {
    const box = useRef<HTMLDivElement | null>(null);
    const [tile, setTile] = useState<Tile | null>(null);
    useLayoutEffect(() => {
        const el = box.current;
        if (!el)
            return;
        const measure = () => {
            const w = el.clientWidth;
            const h = el.clientHeight;
            if (!w || !h)
                return;
            let best = { w: 0, h: 0, cols: 1 };
            for (let cols = 1; cols <= count; cols++) {
                const rows = Math.ceil(count / cols);
                const cellW = (w - PICK_GAP * (cols - 1)) / cols;
                const cellH = (h - PICK_GAP * (rows - 1)) / rows;
                const drawn = Math.min(cellW, cellH * ratio);
                if (drawn > best.w)
                    best = { w: drawn, h: drawn / ratio, cols };
            }
            setTile(best.w > 0 ? best : null);
        };
        measure();
        const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
        observer?.observe(el);
        return () => observer?.disconnect();
    }, [count, ratio]);
    return { box, tile };
}
function tileGridStyle(tile: Tile | null): React.CSSProperties {
    return tile
        ? {
            gridTemplateColumns: `repeat(${tile.cols}, ${tile.w}px)`,
            gridAutoRows: `${tile.h}px`,
        }
        : { gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', placeItems: 'center' };
}
function PickGrid({ frames, width, height, onPick, }: {
    frames: RenderRec[];
    width: number;
    height: number;
    onPick: (renderId: string | null) => void;
}) {
    const { box, tile } = useTileGrid(frames.length, width / height);
    return (<div onPointerDown={(e) => e.stopPropagation()} style={{
            position: 'absolute', inset: 0, zIndex: 4, display: 'flex',
            flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
            gap: 12, padding: '14px 60px 12px',
        }}>
      <div style={{ font: `600 9px ${mono}`, letterSpacing: '.22em', color: AMBER }}>
        {t('gallery.pick_one')} · {t('gallery.pick_keys')}
      </div>
      
      <div ref={box} style={{
            flex: 1, minHeight: 0, minWidth: 0, alignSelf: 'stretch',
            display: 'grid', gap: PICK_GAP,
            justifyContent: 'center', alignContent: 'center',
            ...tileGridStyle(tile),
        }}>
        {frames.map((frame, i) => (<div key={frame.id} onClick={() => onPick(frame.id)} style={{
                position: 'relative', cursor: 'pointer', minWidth: 0, minHeight: 0,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
            <RecoverableImage src={mediaUrl(frame.file_path)} draggable={false} style={{
                maxHeight: '100%', maxWidth: '100%', aspectRatio: `${width} / ${height}`,
                ...(tile ? { width: '100%', height: '100%' } : null),
                objectFit: 'contain', userSelect: 'none', display: 'block',
                boxShadow: '0 18px 50px rgba(0,0,0,.6)',
                border: `1px solid ${cream(0.18)}`,
            }} alt=""/>
            
            <span style={{
                position: 'absolute', top: 6, left: 8, pointerEvents: 'none',
                font: `600 10px ${mono}`, letterSpacing: '.1em', color: CREAM,
                background: 'rgba(12,10,8,.8)', borderRadius: 99,
                padding: '3px 9px',
            }}>
              {i + 1} · {t('plate.seed_n', { n: frame.seed })}
            </span>
          </div>))}
      </div>
      <div onClick={() => onPick(null)} style={{
            cursor: 'pointer', font: `600 8.5px ${mono}`, letterSpacing: '.14em',
            color: cream(0.55), border: `1px solid ${cream(0.2)}`,
            borderRadius: 99, padding: '5px 12px',
        }} title={t('gallery.pick_none_hint')}>
        {t('gallery.pick_none')}
      </div>
    </div>);
}
function noteFrames(item: GalleryItem): {
    before: RenderRec;
    after: RenderRec;
} | null {
    if (!item.pending_note)
        return null;
    const before = item.revisions.find((r) => r.id === item.pending_note_render);
    const after = item.revisions[item.revisions.length - 1];
    if (!before || !after || after.id === before.id)
        return null;
    return { before, after };
}
function NoteDecision({ imageId, historyId, before, after, width, height, onDecide, }: {
    imageId: string;
    historyId: string;
    before: RenderRec;
    after: RenderRec;
    width: number;
    height: number;
    onDecide: (keep: 'edit' | 'original') => void;
}) {
    const { box, tile } = useTileGrid(2, width / height);
    const [image, setImage] = useState<SceneImage | null>(null);
    useEffect(() => {
        let alive = true;
        api.get<SceneImage>(`/api/images/${imageId}`)
            .then((fresh) => alive && setImage(fresh))
            .catch(() => undefined);
        return () => {
            alive = false;
        };
    }, [imageId]);
    const ops = useMemo(() => {
        if (!image)
            return [];
        const was = image.history?.find((h) => h.id === historyId)?.prompt ?? '';
        return diffWords(was, image.prompt ?? '');
    }, [image, historyId]);
    const moved = useMemo(() => changed(ops), [ops]);
    const frames: {
        frame: RenderRec;
        keep: 'original' | 'edit';
        label: string;
    }[] = [
        { frame: before, keep: 'original', label: t('gallery.note_before') },
        { frame: after, keep: 'edit', label: t('gallery.note_after') },
    ];
    return (<div onPointerDown={(e) => e.stopPropagation()} style={{
            position: 'absolute', inset: 0, zIndex: 4, display: 'flex',
            flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
            gap: 10, padding: '14px 60px 12px',
        }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
        <span style={{ font: `600 9px ${mono}`, letterSpacing: '.22em', color: AMBER }}>
          {t('gallery.note_decide')} · {t('gallery.note_keys')}
        </span>
        
        {!!image && (<span style={{ font: `italic 400 12px ${serif}`, color: cream(0.5) }}>
            {t('gallery.note_words_changed', { n: moved })}
          </span>)}
      </div>
      <div ref={box} style={{
            flex: 1, minHeight: 0, minWidth: 0, alignSelf: 'stretch',
            display: 'grid', gap: PICK_GAP,
            justifyContent: 'center', alignContent: 'center',
            ...tileGridStyle(tile),
        }}>
        {frames.map(({ frame, keep, label }, i) => (<div key={frame.id} onClick={() => onDecide(keep)} style={{
                position: 'relative', cursor: 'pointer', minWidth: 0, minHeight: 0,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
            <RecoverableImage src={mediaUrl(frame.file_path)} draggable={false} style={{
                maxHeight: '100%', maxWidth: '100%', aspectRatio: `${width} / ${height}`,
                ...(tile ? { width: '100%', height: '100%' } : null),
                objectFit: 'contain', userSelect: 'none', display: 'block',
                boxShadow: '0 18px 50px rgba(0,0,0,.6)',
                border: `1px solid ${keep === 'edit' ? cream(0.4) : cream(0.18)}`,
            }} alt=""/>
            
            <span style={{
                position: 'absolute', top: 6, left: 8, pointerEvents: 'none',
                font: `600 10px ${mono}`, letterSpacing: '.1em', color: CREAM,
                background: 'rgba(12,10,8,.8)', borderRadius: 99,
                padding: '3px 9px',
            }}>
              {i + 1} · {label} · {t('plate.seed_n', { n: frame.seed })}
            </span>
          </div>))}
      </div>
      
      {!!image && (<div style={{
                alignSelf: 'stretch', font: `9.5px/1.7 ${mono}`, color: cream(0.42),
                maxHeight: 92, overflowY: 'auto', border: `1px solid ${cream(0.1)}`,
                borderRadius: 5, padding: '8px 11px', background: 'rgba(12,10,8,.85)',
                whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', userSelect: 'text',
            }}>
          {ops.map((op, i) => (<span key={i} style={op.state === 'del'
                    ? { color: cream(0.3), textDecoration: 'line-through' }
                    : op.state === 'add'
                        ? { color: '#161311', background: AMBER, borderRadius: 2 }
                        : undefined}>
              {op.text}
            </span>))}
        </div>)}
      <div style={{ display: 'flex', gap: 10 }}>
        <div onClick={() => onDecide('original')} style={{
            cursor: 'pointer', font: `600 8.5px ${mono}`, letterSpacing: '.14em',
            color: cream(0.7), border: `1px solid ${cream(0.28)}`,
            borderRadius: 99, padding: '7px 14px',
        }} title={t('gallery.keep_original_hint')}>
          {t('gallery.keep_original')}
        </div>
        <div onClick={() => onDecide('edit')} style={{
            cursor: 'pointer', font: `600 8.5px ${mono}`, letterSpacing: '.14em',
            color: '#161311', background: CREAM,
            borderRadius: 99, padding: '7px 14px',
        }} title={t('gallery.keep_edit_hint')}>
          {t('gallery.keep_edit')}
        </div>
      </div>
    </div>);
}
export function openShotInViewer(gallery: GalleryGroup[], labels: Label[], setViewer: (viewer: ViewerState | null) => void, sceneId: string, imageId: string, origin: ViewerOrigin): boolean {
    const group = gallery.find((g) => g.scene_id === sceneId);
    if (!group)
        return false;
    const index = organised(group.items, labelRanks(labels))
        .findIndex((i) => i.image_id === imageId);
    if (index < 0)
        return false;
    setViewer({ group, index, origin });
    return true;
}
function ModeratedTag({ record }: {
    record?: string;
}) {
    let parsed: {
        mode?: string;
        fired?: string[];
        changes?: string[];
        llm?: string;
    } = {};
    try {
        parsed = record ? JSON.parse(record) : {};
    }
    catch {
        parsed = {};
    }
    if (!parsed.fired?.length)
        return null;
    const mode = parsed.mode === 'llm' ? t('settings.moderation_llm') : t('settings.moderation_code');
    const detail = [...(parsed.changes ?? []),
        ...(parsed.llm ? [`${t('settings.moderation_llm')}: ${parsed.llm}`] : [])].join('\n');
    return (<span title={detail} style={{ font: `600 8px ${mono}`, letterSpacing: '.1em', color: '#8FD3C1', border: '1px solid rgba(143,211,193,.4)', padding: '2px 7px', borderRadius: 99 }}>
      {t('gallery.moderated', { mode })}
    </span>);
}
export function imgCaption(setNo: number | null | undefined, position: number): string {
    const img = t('gallery.img_label', { n: String(position + 1).padStart(2, '0') });
    return setNo ? `#${setNo} · ${img}` : img;
}
export function frameRef(item: GalleryItem, title: string, setNo?: number | null): string {
    return [title, imgCaption(setNo, item.position), item.current.recipe_id, item.image_id, item.current.id]
        .filter(Boolean).join(' · ');
}
export function copyFrameRef(item: GalleryItem, title: string, flash: (message: string) => void, setNo?: number | null) {
    const ref = frameRef(item, title, setNo);
    copyText(ref)
        .then(() => flash(t('gallery.ref_copied', { ref })))
        .catch(() => flash(t('error.copy_unavailable')));
}
export function ViewerAction({ label, title, onClick, active, danger, disabled, }: {
    label: string;
    title: string;
    onClick: () => void;
    active?: boolean;
    danger?: boolean;
    disabled?: boolean;
}) {
    const tone = danger ? '#E0574A' : active ? CREAM : cream(0.55);
    return (<div onClick={disabled ? undefined : onClick} title={title} style={{
            cursor: disabled ? 'default' : 'pointer', font: `600 8.5px ${mono}`,
            letterSpacing: '.14em',
            color: danger || active ? '#161311' : tone,
            background: danger ? '#E0574A' : active ? CREAM : 'transparent',
            border: `1px solid ${danger ? '#E0574A' : active ? CREAM : cream(0.2)}`,
            borderRadius: 99, padding: '5px 11px', whiteSpace: 'nowrap',
            opacity: disabled ? 0.3 : 1,
        }}>
      {label}
    </div>);
}
function ViewerMenu({ open, setOpen, label, children, }: {
    open: boolean;
    setOpen: (open: boolean) => void;
    label: string;
    children: React.ReactNode;
}) {
    return (<div onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} style={{ position: 'relative' }}>
      <div onClick={() => setOpen(!open)} style={{
            cursor: 'pointer', font: `600 8.5px ${mono}`, letterSpacing: '.14em',
            color: open ? '#161311' : cream(0.55),
            background: open ? CREAM : 'transparent',
            border: `1px solid ${open ? CREAM : cream(0.2)}`,
            borderRadius: 99, padding: '5px 11px', whiteSpace: 'nowrap',
        }}>
        {label} ▾
      </div>
      {open && (<div style={{
                position: 'absolute', top: '100%', right: 0, paddingTop: 4,
                minWidth: 230, zIndex: 30,
            }}>
          <div style={{
                background: '#221E1A', border: `1px solid ${cream(0.18)}`,
                borderRadius: 8, boxShadow: '0 18px 44px rgba(0,0,0,.6)',
                padding: 4, display: 'flex', flexDirection: 'column',
            }}>
            {children}
          </div>
        </div>)}
    </div>);
}
function MenuItem({ glyph, label, note, onClick, danger, disabled, }: {
    glyph: string;
    label: string;
    note?: string;
    onClick: () => void;
    danger?: boolean;
    disabled?: boolean;
}) {
    const [hover, setHover] = useState(false);
    const tone = danger ? '#E0574A' : CREAM;
    return (<div onClick={disabled ? undefined : onClick} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)} style={{
            cursor: disabled ? 'default' : 'pointer',
            background: hover && !disabled ? cream(0.08) : 'transparent',
            borderRadius: 5, padding: '7px 9px',
            display: 'flex', gap: 9, alignItems: 'flex-start',
            opacity: disabled ? 0.35 : 1,
        }}>
      <span style={{ font: `11px ${mono}`, color: tone, marginTop: 1 }}>{glyph}</span>
      <span style={{ minWidth: 0 }}>
        <span style={{
            display: 'block', font: `600 8.5px ${mono}`, letterSpacing: '.14em',
            color: tone,
        }}>
          {label}
        </span>
        {note && (<span style={{
                display: 'block', font: `11px/1.4 ${sans}`, color: cream(0.45),
                marginTop: 2,
            }}>
            {note}
          </span>)}
      </span>
    </div>);
}
export function NotePanel({ imageId, renderId, onClose, onSent, }: {
    imageId: string;
    renderId: string;
    onClose: () => void;
    onSent: () => void;
}) {
    const { action, jobs } = useStore();
    const [note, setNote] = useState('');
    const [image, setImage] = useState<SceneImage | null>(null);
    const [sending, setSending] = useState(false);
    const [waiting, setWaiting] = useState<string | null>(null);
    const [failed, setFailed] = useState('');
    const boxRef = useRef<HTMLTextAreaElement>(null);
    useEffect(() => {
        let alive = true;
        api.get<SceneImage>(`/api/images/${imageId}`)
            .then((fresh) => alive && setImage(fresh))
            .catch(() => undefined);
        boxRef.current?.focus();
        return () => {
            alive = false;
        };
    }, [imageId]);
    useEffect(() => {
        if (!waiting)
            return;
        const mine = jobs.find(job => job.id === waiting);
        if (mine?.state === 'error') {
            setFailed(mine.error || t('gallery.revise_failed'));
            setWaiting(null);
        }
        else if (mine?.state === 'done') {
            setWaiting(null);
            onSent();
        }
    }, [waiting, jobs, onSent]);
    const shown = image?.renders?.find((r) => r.id === renderId)?.prompt_snapshot
        || image?.current_render?.prompt_snapshot
        || image?.prompt;
    const send = async () => {
        if (note.trim().length < 2 || sending || waiting)
            return;
        setSending(true);
        setFailed('');
        const result = await action(() => api.post<{
            job: JobBrief;
        }>(`/api/images/${imageId}/revise`, {
            note: note.trim(), and_render: true, render_id: renderId,
        }));
        setSending(false);
        if (result)
            setWaiting(result.job.id);
    };
    return (<div onPointerDown={(e) => e.stopPropagation()} style={{
            position: 'absolute', left: 0, right: 0, bottom: 0, zIndex: 4,
            background: 'rgba(10,8,7,.96)', borderTop: `1px solid ${cream(0.16)}`,
            padding: '14px 20px 16px', display: 'flex', flexDirection: 'column', gap: 9,
            cursor: 'default',
        }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
        <span style={{ font: `8.5px ${mono}`, letterSpacing: '.22em', color: '#D9C9A8' }}>{t('action.change_one_thing')}</span>
        <span style={{ font: `italic 400 13px ${serif}`, color: cream(0.5) }}>{t('gallery.note_goes_to_writer')}</span>
        <div style={{ flex: 1 }}/>
        <div onClick={onClose} style={{ cursor: 'pointer', font: `12px ${mono}`, color: cream(0.45) }}>✕</div>
      </div>
      {image && (<div style={{
                font: `9.5px/1.65 ${mono}`, color: cream(0.4), maxHeight: 58,
                overflowY: 'auto', border: `1px solid ${cream(0.1)}`, borderRadius: 5,
                padding: '7px 10px', background: '#161311',
            }}>
          {shown || t('gallery.no_prompt')}
        </div>)}
      <div style={{ display: 'flex', gap: 10, alignItems: 'flex-end' }}>
        <textarea ref={boxRef} value={note} onChange={(e) => setNote(e.target.value)} onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey))
                send();
        }} maxLength={600} placeholder={t('gallery.revise_example')} style={{
            flex: 1, boxSizing: 'border-box', minHeight: 52, resize: 'vertical',
            background: '#161311', border: `1px solid ${cream(0.18)}`, borderRadius: 6,
            color: CREAM, font: `italic 400 14px/1.5 ${serif}`, padding: '9px 12px',
        }}/>
        <div onClick={send} style={{
            cursor: note.trim().length < 2 || sending || waiting ? 'default' : 'pointer',
            font: `600 9px ${mono}`, letterSpacing: '.14em',
            color: note.trim().length < 2 || sending || waiting ? cream(0.3) : '#161311',
            background: note.trim().length < 2 || sending || waiting ? cream(0.08) : CREAM,
            borderRadius: 99, padding: '10px 16px', whiteSpace: 'nowrap',
        }}>
          {sending || waiting ? t('gallery.sending') : t('gallery.revise_and_render')}
        </div>
      </div>
      
      {failed && (<div style={{
                font: `11px/1.55 ${mono}`, color: '#E0A868',
                border: '1px solid rgba(224,168,104,.32)', borderRadius: 5,
                background: 'rgba(224,168,104,.07)', padding: '8px 11px',
                whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', userSelect: 'text',
            }}>
          {failed}
        </div>)}
      <div style={{ font: `7.5px ${mono}`, letterSpacing: '.16em', color: cream(0.28) }}>
        ⌘↵ SENDS · ESC CLOSES THE NOTE · {600 - note.length} LEFT
      </div>
    </div>);
}
