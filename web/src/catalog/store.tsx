import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, } from 'react';
import { api, ApiError, pollAfterCompletion } from './api';
import { setStrings, t } from './i18n';
import { PAGES, formatHash, historyWrite, isSetNumberSegment, isShotNumber, readHash, resolveSetSegment, type UrlView } from './urlState';
import { affectedSceneIds } from './jobScope';
import { newestSetFirst } from './organise';
import type { AttributeSchema, AttributeValues, Card, Category, GalleryGroup, Job, Label, Meta, RenderRec, Scene, SceneImage, Vocab } from './types';
export type Page = 'cards' | 'scenes' | 'gallery' | 'dataset' | 'settings';
type ScenePatch = {
    kind: 'fresh';
    scene: Scene;
} | {
    kind: 'gone';
} | {
    kind: 'unanswered';
};
export interface NavPoint {
    page: Page;
    openCardId: string | null;
    setViewId: string | null;
    sceneDrawerId: string | null;
    sceneCast: string[];
    label: string;
}
export type SaveState = 'saved' | 'saving' | 'conflict' | 'error';
export type ViewerOrigin = 'scenes' | 'gallery';
export interface ViewerState {
    group: GalleryGroup;
    index: number;
    origin: ViewerOrigin;
}
export interface Conflict {
    kind: 'card' | 'scene' | 'image' | 'location';
    id: string;
    server: any;
    mine: Record<string, any>;
}
export interface AttributeRequest {
    schema: AttributeSchema;
    title: string;
    resolve: (values: AttributeValues | null) => void;
}
interface Store {
    attributeRequest: AttributeRequest | null;
    requestAttributes: (kind: 'card' | 'outfit' | 'scene') => Promise<AttributeValues | null>;
    meta: Meta | null;
    vocab: Vocab | null;
    locale: string;
    cat: Category;
    page: Page;
    cards: Card[];
    scenes: Scene[];
    gallery: GalleryGroup[];
    jobs: Job[];
    saveState: SaveState;
    loaded: boolean;
    galleryLoaded: boolean;
    working: boolean;
    toast: string | null;
    conflict: Conflict | null;
    openCardId: string | null;
    setViewId: string | null;
    writer: {
        cardId: string;
        outfitId: string | null;
        newSet?: boolean;
    } | null;
    sceneDrawerId: string | null;
    imageDrawerId: string | null;
    viewShot: string | null;
    lookId: string | null;
    setLookId: (id: string | null) => void;
    linkSet: string | null;
    viewer: ViewerState | null;
    cardFilters: string[];
    sceneCast: string[];
    backStack: NavPoint[];
    mergeIds: string[];
    labels: Label[];
    setLabels: (labels: Label[]) => void;
    loadLabels: () => Promise<void>;
    setCat: (cat: Category) => void;
    setLocale: (locale: string) => void;
    reloadMeta: () => void;
    setPage: (page: Page) => void;
    setOpenCardId: (id: string | null) => void;
    setSetViewId: (id: string | null) => void;
    setWriter: (w: {
        cardId: string;
        outfitId: string | null;
        newSet?: boolean;
    } | null) => void;
    setSceneDrawerId: (id: string | null) => void;
    setImageDrawerId: (id: string | null) => void;
    setViewShot: (shot: string | null) => void;
    setViewer: (v: ViewerState | null) => void;
    setMergeIds: (ids: string[]) => void;
    setCardFilters: (tags: string[]) => void;
    mergeScene: (scene: Scene) => void;
    mergeCard: (card: Card) => void;
    mergeRender: (render: RenderRec) => void;
    mergeLabel: (imageIds: string[], labelId: string | null) => void;
    dropFrames: (frames: {
        image_id: string;
        render_id: string;
    }[]) => void;
    setSceneCast: (ids: string[]) => void;
    navigate: (to: Partial<NavPoint>, fromLabel: string) => void;
    goBack: () => void;
    setConflict: (c: Conflict | null) => void;
    refresh: () => Promise<void>;
    flash: (message: string) => void;
    save: <T>(fn: () => Promise<T>, opts?: {
        conflictKind?: Conflict['kind'];
        conflictId?: string;
        mine?: Record<string, any>;
        merged?: boolean;
        retry?: (server: any) => Promise<T>;
    }) => Promise<T | null>;
    action: <T>(fn: () => Promise<T>) => Promise<T | null>;
    goToJobTarget: (job: Job) => void;
}
const Ctx = createContext<Store | null>(null);
const NO_TAGS = Object.freeze([] as string[]) as string[];
export const useStore = () => {
    const store = useContext(Ctx);
    if (!store)
        throw new Error('store missing');
    return store;
};
export function StoreProvider({ children, initialMeta }: {
    children: React.ReactNode;
    initialMeta?: Meta;
}) {
    const [meta, setMeta] = useState<Meta | null>(initialMeta ?? null);
    const [metaRev, setMetaRev] = useState(0);
    const reloadMeta = useCallback(() => setMetaRev((n) => n + 1), []);
    const [boot] = useState<UrlView>(readHash);
    const [cat, setCatRaw] = useState<Category>(() => {
        const requested = boot.cat || localStorage.getItem('castden.cat') || '';
        const available = Object.keys(initialMeta?.categories ?? {});
        return available.length ? available.includes(requested) ? requested : available[0]! : requested;
    });
    const [locale, setLocaleRaw] = useState<string>(() => localStorage.getItem('castden.locale') || 'en');
    const [pages, setPages] = useState<Record<Category, Page>>(() => {
        let saved: Record<Category, Page> = {};
        try {
            saved = Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem('castden.pages') || '{}') as Record<Category, Page>).filter(([, page]) => PAGES.includes(page))) as Record<Category, Page>;
        }
        catch {
            saved = {};
        }
        return boot.cat && boot.page ? { ...saved, [boot.cat]: boot.page } : saved;
    });
    const [cards, setCards] = useState<Card[]>([]);
    const [scenes, setScenes] = useState<Scene[]>([]);
    const mutationGeneration = useRef(0);
    const [gallery, setGallery] = useState<GalleryGroup[]>([]);
    const [galleryHydrated, setGalleryHydrated] = useState<Record<string, boolean>>({});
    const [jobs, setJobs] = useState<Job[]>([]);
    const [saveState, setSaveState] = useState<SaveState>('saved');
    const [toast, setToast] = useState<string | null>(null);
    const [conflict, setConflict] = useState<Conflict | null>(null);
    function seed<T>(value: T | null): Record<Category, T> {
        return boot.cat && value ? ({ [boot.cat]: value } as Record<Category, T>) : {};
    }
    const [openCards, setOpenCards] = useState<Record<Category, string | null>>(() => seed(boot.openCardId));
    const [setViews, setSetViews] = useState<Record<Category, string | null>>(() => seed(boot.setViewId));
    const [writer, setWriter] = useState<{
        cardId: string;
        outfitId: string | null;
        newSet?: boolean;
    } | null>(null);
    const [sceneDrawerId, setSceneDrawerId] = useState<string | null>(boot.sceneDrawerId);
    const [imageDrawerId, setImageDrawerId] = useState<string | null>(boot.imageDrawerId);
    const [viewShot, setViewShot] = useState<string | null>(boot.viewShot);
    const [lookId, setLookId] = useState<string | null>(boot.lookId);
    const [linkSet, setLinkSet] = useState<string | null>(boot.setViewId);
    const [viewer, setViewer] = useState<ViewerState | null>(null);
    const [mergeIds, setMergeIds] = useState<string[]>([]);
    const [labels, setLabels] = useState<Label[]>([]);
    const [cardFiltersByCat, setCardFiltersByCat] = useState<Record<Category, string[]>>(() => seed(boot.cardFilters.length ? boot.cardFilters : null));
    const [sceneCastByCat, setSceneCastByCat] = useState<Record<Category, string[]>>(() => seed(boot.sceneCast.length ? boot.sceneCast : null));
    const [backStack, setBackStack] = useState<NavPoint[]>([]);
    const [hydrated, setHydrated] = useState<Record<Category, boolean>>({});
    const [busy, setBusy] = useState(0);
    const [attributeRequest, setAttributeRequest] = useState<AttributeRequest | null>(null);
    const attributeRequestRef = useRef<AttributeRequest | null>(null);
    const toastTimer = useRef<number>(undefined);
    const jobsFingerprint = useRef('');
    const jobsViewPrint = useRef('');
    const catRef = useRef(cat);
    catRef.current = cat;
    const scenesRef = useRef(scenes);
    scenesRef.current = scenes;
    const openCardId = openCards[cat] ?? null;
    const setViewId = setViews[cat] ?? null;
    const cardFilters = cardFiltersByCat[cat] ?? NO_TAGS;
    const sceneCast = sceneCastByCat[cat] ?? NO_TAGS;
    const setOpenCardId = useCallback((id: string | null) => {
        setOpenCards((prev) => ({ ...prev, [catRef.current]: id }));
    }, []);
    const setSetViewId = useCallback((id: string | null) => {
        setSetViews((prev) => ({ ...prev, [catRef.current]: id }));
    }, []);
    const setCardFilters = useCallback((tags: string[]) => {
        setCardFiltersByCat((prev) => ({ ...prev, [catRef.current]: tags }));
    }, []);
    const mergeScene = useCallback((scene: Scene) => {
        mutationGeneration.current += 1;
        setScenes((prev) => prev.some((s) => s.id === scene.id)
            ? prev.map((s) => (s.id === scene.id ? { ...s, ...scene } : s)) : [scene, ...prev]);
    }, []);
    const mergeCard = useCallback((card: Card) => {
        mutationGeneration.current += 1;
        setCards((prev) => prev.some((c) => c.id === card.id)
            ? prev.map((c) => (c.id === card.id ? card : c)) : [card, ...prev]);
    }, []);
    const mergeRender = useCallback((render: RenderRec) => {
        setGallery((prev) => prev.map((group) => {
            if (!group.items.some((item) => item.revisions.some((r) => r.id === render.id))) {
                return group;
            }
            return {
                ...group,
                items: group.items.map((item) => item.revisions.some((r) => r.id === render.id)
                    ? {
                        ...item,
                        current: item.current.id === render.id ? render : item.current,
                        revisions: item.revisions.map((r) => (r.id === render.id ? render : r)),
                    }
                    : item),
            };
        }));
    }, []);
    const mergeLabel = useCallback((imageIds: string[], labelId: string | null) => {
        const wanted = new Set(imageIds);
        setGallery((prev) => prev.map((group) => {
            if (!group.items.some((item) => wanted.has(item.image_id)))
                return group;
            return {
                ...group,
                items: group.items.map((item) => wanted.has(item.image_id) ? { ...item, label_id: labelId } : item),
            };
        }));
    }, []);
    const setSceneCast = useCallback((ids: string[]) => {
        setSceneCastByCat((prev) => ({ ...prev, [catRef.current]: ids }));
    }, []);
    const viewRef = useRef<NavPoint>({
        page: 'cards', openCardId: null, setViewId: null, sceneDrawerId: null,
        sceneCast: [], label: '',
    });
    viewRef.current = {
        page: pages[cat] ?? 'cards',
        openCardId: openCards[cat] ?? null,
        setViewId: setViews[cat] ?? null,
        sceneDrawerId,
        sceneCast: sceneCastByCat[cat] ?? [],
        label: '',
    };
    const setPage = useCallback((page: Page) => {
        setPages((prev) => {
            const next = { ...prev, [catRef.current]: page };
            localStorage.setItem('castden.pages', JSON.stringify(next));
            return next;
        });
    }, []);
    const applyPoint = useCallback((to: Partial<NavPoint>) => {
        const c = catRef.current;
        if (to.page !== undefined)
            setPage(to.page as Page);
        if (to.openCardId !== undefined)
            setOpenCards((p) => ({ ...p, [c]: to.openCardId ?? null }));
        if (to.setViewId !== undefined)
            setSetViews((p) => ({ ...p, [c]: to.setViewId ?? null }));
        if (to.sceneDrawerId !== undefined)
            setSceneDrawerId(to.sceneDrawerId ?? null);
        if (to.sceneCast !== undefined)
            setSceneCastByCat((p) => ({ ...p, [c]: to.sceneCast ?? [] }));
    }, [setPage]);
    const backRef = useRef<NavPoint[]>([]);
    const navigate = useCallback((to: Partial<NavPoint>, fromLabel: string) => {
        const next = [...backRef.current.slice(-9), { ...viewRef.current, label: fromLabel }];
        backRef.current = next;
        setBackStack(next);
        applyPoint(to);
    }, [applyPoint]);
    const goBack = useCallback(() => {
        const last = backRef.current[backRef.current.length - 1];
        if (!last)
            return;
        backRef.current = backRef.current.slice(0, -1);
        setBackStack(backRef.current);
        applyPoint(last);
    }, [applyPoint]);
    const flash = useCallback((message: string) => {
        setToast(message);
        window.clearTimeout(toastTimer.current);
        toastTimer.current = window.setTimeout(() => setToast(null), 2800);
    }, []);
    const deleted = useRef<Set<string>>(new Set());
    const liveGroups = useCallback((groups: GalleryGroup[]): GalleryGroup[] => {
        if (deleted.current.size === 0)
            return groups;
        const out: GalleryGroup[] = [];
        for (const group of groups) {
            if (!group.items.some((item) => deleted.current.has(item.image_id))) {
                out.push(group);
                continue;
            }
            const items = group.items.filter((item) => !deleted.current.has(item.image_id));
            const gone = group.items.length - items.length;
            if (!items.length)
                continue;
            out.push({
                ...group,
                items,
                rendered_count: Math.max(0, group.rendered_count - gone),
                image_count: Math.max(0, group.image_count - gone),
            });
        }
        return out;
    }, []);
    const inFlight = useRef<Promise<void> | null>(null);
    const again = useRef(false);
    const refreshCategory = useRef('');
    const refreshController = useRef<AbortController>(undefined);
    const refreshActive = useRef(true);
    useEffect(() => {
        refreshActive.current = true;
        return () => {
            refreshActive.current = false;
            refreshController.current?.abort();
        };
    }, []);
    const patchScenes = useCallback(async (ids: string[]): Promise<void> => {
        const current = catRef.current;
        const beganAt = mutationGeneration.current;
        ids = [...new Set(ids)];
        const fetched = await Promise.all(ids.map((id): Promise<ScenePatch> => api.get<Scene>(`/api/scenes/${id}`, { priority: 'background' }).then((scene): ScenePatch => ({ kind: 'fresh', scene }), (error): ScenePatch => (error instanceof ApiError && error.status === 404
            ? { kind: 'gone' }
            : { kind: 'unanswered' }))));
        if (catRef.current !== current)
            return;
        const byId = new Map<string, ScenePatch>();
        ids.forEach((id, i) => byId.set(id, fetched[i]!));
        setScenes((prev) => {
            let changed = false;
            const next: Scene[] = [];
            for (const scene of prev) {
                const patch = byId.get(scene.id);
                if (!patch || patch.kind === 'unanswered') {
                    next.push(scene);
                    continue;
                }
                changed = true;
                if (patch.kind === 'fresh')
                    next.push(scene.rev > patch.scene.rev ? scene : patch.scene);
            }
            for (const [id, patch] of byId) {
                if (patch.kind === 'fresh' && patch.scene.category === current && !prev.some(scene => scene.id === id)) {
                    changed = true;
                    next.push(patch.scene);
                }
            }
            return changed ? next : prev;
        });
        for (let offset = 0; offset < ids.length; offset += 32) {
            const batch = ids.slice(offset, offset + 32);
            const params = new URLSearchParams({ category: current, scene_ids: batch.join(',') });
            const response = await api.get<{
                groups: GalleryGroup[];
            }>(`/api/gallery?${params}`, { priority: 'background' });
            if (catRef.current !== current)
                return;
            if (mutationGeneration.current !== beganAt)
                throw new Error('A newer edit requires another reconciliation');
            const fresh = new Map(liveGroups(response.groups).map(group => [group.scene_id, group]));
            setGallery(prev => {
                const next = prev.flatMap(group => !batch.includes(group.scene_id) ? [group]
                    : fresh.has(group.scene_id) ? [fresh.get(group.scene_id)!] : []);
                const have = new Set(next.map(group => group.scene_id));
                return newestSetFirst([...next, ...fresh.values()].filter((group, index) => index < next.length || !have.has(group.scene_id)));
            });
        }
        if (fetched.some(patch => patch.kind === 'unanswered'))
            throw new Error('Scene refresh was interrupted');
    }, [liveGroups]);
    const refresh = useCallback(async (background = false): Promise<void> => {
        if (!refreshActive.current || !catRef.current)
            return;
        if (inFlight.current) {
            if (refreshCategory.current !== catRef.current || refreshController.current?.signal.aborted) {
                refreshController.current?.abort();
                await inFlight.current.catch(() => undefined);
                return refresh(background);
            }
            again.current = true;
            return inFlight.current;
        }
        refreshCategory.current = catRef.current;
        const controller = new AbortController();
        refreshController.current = controller;
        const pass = async () => {
            const current = catRef.current;
            if (!current)
                return;
            const beganAt = mutationGeneration.current;
            const galleryTask = api.get<{
                groups: GalleryGroup[];
            }>(`/api/gallery?category=${current}`, { priority: 'background', signal: controller.signal })
                .then(galleryRes => {
                if (controller.signal.aborted || catRef.current !== current)
                    return;
                if (mutationGeneration.current !== beganAt) {
                    again.current = true;
                    return;
                }
                setGallery(liveGroups(galleryRes.groups));
                setGalleryHydrated(prev => prev[current] ? prev : { ...prev, [current]: true });
            });
            const coreTask = (async () => {
                const [cardsRes, scenesRes] = await Promise.all([
                    api.get<{
                        cards: Card[];
                    }>(`/api/cards?category=${current}`, { priority: background ? 'background' : 'foreground', signal: controller.signal }),
                    api.get<{
                        scenes: Scene[];
                    }>(`/api/scenes?category=${current}&index=true`, { priority: background ? 'background' : 'foreground', signal: controller.signal }),
                ]);
                if (controller.signal.aborted || catRef.current !== current)
                    return;
                setCards(prev => {
                    const oldById = new Map(prev.map(card => [card.id, card]));
                    const fresh = cardsRes.cards.map(card => {
                        const old = oldById.get(card.id);
                        return old && old.rev > card.rev ? old : card;
                    });
                    const freshIds = new Set(fresh.map(card => card.id));
                    return mutationGeneration.current === beganAt ? fresh
                        : [...prev.filter(item => !freshIds.has(item.id)), ...fresh];
                });
                setScenes(prev => {
                    const oldById = new Map(prev.map(scene => [scene.id, scene]));
                    const fresh = scenesRes.scenes.map(scene => {
                        const old = oldById.get(scene.id);
                        if (old && old.rev > scene.rev)
                            return old;
                        return old && !old.summary && old.rev === scene.rev
                            ? { ...old, ...scene, images: old.images, summary: false } : scene;
                    });
                    const freshIds = new Set(fresh.map(scene => scene.id));
                    return mutationGeneration.current === beganAt ? fresh
                        : [...prev.filter(item => !freshIds.has(item.id)), ...fresh];
                });
                setHydrated((prev) => (prev[current] ? prev : { ...prev, [current]: true }));
            })();
            await Promise.all([coreTask, galleryTask]);
        };
        const run = (async () => {
            try {
                do {
                    again.current = false;
                    await pass();
                } while (again.current);
            }
            catch (error) {
                if (!controller.signal.aborted)
                    throw error;
            }
            finally {
                inFlight.current = null;
                again.current = false;
            }
        })();
        inFlight.current = run;
        return run;
    }, [liveGroups]);
    useEffect(() => {
        api
            .get<Meta>(`/api/meta?locale=${encodeURIComponent(locale)}`)
            .then((next) => {
            setStrings(next.strings, next.locale);
            document.documentElement.lang = next.locale;
            document.documentElement.dir = next.dir;
            setMeta(next);
            const ids = Object.keys(next.categories);
            setCatRaw((current) => (current && ids.includes(current) ? current : ids[0] ?? ''));
        })
            .catch(() => flash(t('error.api_unreachable')));
    }, [flash, locale, metaRev]);
    useEffect(() => {
        if (!cat)
            return;
        refresh().catch(() => flash(t('error.could_not_load')));
    }, [cat, refresh, flash]);
    const loadLabels = useCallback(async (): Promise<void> => {
        const current = catRef.current;
        if (!current)
            return;
        const res = await api.get<{
            labels: Label[];
        }>(`/api/labels?category=${current}`);
        if (catRef.current !== current)
            return;
        setLabels(res.labels);
    }, []);
    useEffect(() => {
        if (!cat)
            return;
        loadLabels().catch(() => undefined);
    }, [cat, loadLabels]);
    useEffect(() => {
        let alive = true;
        const tick = async () => {
            try {
                const res = await api.get<{
                    jobs: Job[];
                }>('/api/jobs?active=1', { priority: 'background' });
                if (!alive)
                    return;
                const fingerprint = res.jobs.map((j) => `${j.id}:${j.state}`).join('|');
                const bucket = res.jobs.some((j) => j.state === 'queued')
                    ? Math.floor(Date.now() / 30000)
                    : 0;
                const viewPrint = `${fingerprint}#${bucket}`;
                if (viewPrint !== jobsViewPrint.current) {
                    jobsViewPrint.current = viewPrint;
                    setJobs(res.jobs);
                }
                if (fingerprint !== jobsFingerprint.current) {
                    const previous = jobsFingerprint.current;
                    const scenesToPatch = affectedSceneIds(res.jobs, previous, scenesRef.current);
                    if (scenesToPatch === null)
                        await refresh(true);
                    else if (scenesToPatch.length)
                        await patchScenes(scenesToPatch);
                    if (alive)
                        jobsFingerprint.current = fingerprint;
                }
            }
            catch {
            }
        };
        const stop = pollAfterCompletion(tick, 1500);
        return () => {
            alive = false;
            stop();
        };
    }, [refresh, patchScenes]);
    const loaded = hydrated[cat] ?? false;
    const galleryLoaded = galleryHydrated[cat] ?? false;
    useEffect(() => {
        if (!loaded || busy > 0)
            return;
        const cardGone = (id: string | null) => !!id && !cards.some((c) => c.id === id);
        const sceneGone = (id: string | null) => !!id && !scenes.some((s) => s.id === id);
        if (cardGone(openCardId))
            setOpenCardId(null);
        if (lookId && (pages[cat] ?? 'cards') !== 'cards')
            setLookId(null);
        if (setViewId && isSetNumberSegment(setViewId) && sceneGone(setViewId)) {
            setSetViewId(resolveSetSegment(setViewId, scenes));
        }
        else if (sceneGone(setViewId))
            setSetViewId(null);
        if (sceneGone(sceneDrawerId))
            setSceneDrawerId(null);
        if ((pages[cat] ?? 'cards') !== 'scenes' || !setViewId) {
            if (viewShot)
                setViewShot(null);
            if (imageDrawerId && isShotNumber(imageDrawerId))
                setImageDrawerId(null);
        }
        const liveCast = sceneCast.filter((id) => !cardGone(id));
        if (liveCast.length !== sceneCast.length)
            setSceneCast(liveCast);
        const alive = backRef.current.filter((point) => !cardGone(point.openCardId) && !sceneGone(point.setViewId)
            && !sceneGone(point.sceneDrawerId));
        if (alive.length !== backRef.current.length) {
            backRef.current = alive;
            setBackStack(alive);
        }
    }, [
        loaded, busy, cards, scenes, openCardId, setViewId, sceneDrawerId, imageDrawerId,
        sceneCast, setOpenCardId, setSetViewId, setSceneCast, viewShot, pages, cat, lookId,
    ]);
    const firstWrite = useRef(true);
    const view: UrlView = {
        cat,
        page: pages[cat] ?? 'cards',
        openCardId: openCards[cat] ?? null,
        setViewId: setViews[cat] ?? null,
        sceneDrawerId,
        imageDrawerId,
        viewShot,
        lookId,
        sceneCast: sceneCastByCat[cat] ?? [],
        cardFilters: cardFiltersByCat[cat] ?? [],
    };
    const nextHash = formatHash(view);
    useEffect(() => {
        if (!nextHash)
            return;
        const wasFirst = firstWrite.current;
        firstWrite.current = false;
        if (nextHash === window.location.hash)
            return;
        const replace = historyWrite(readHash(), view, wasFirst) === 'replace';
        if (replace)
            window.history.replaceState(null, '', nextHash);
        else
            window.history.pushState(null, '', nextHash);
    }, [nextHash]);
    useEffect(() => {
        const apply = () => {
            const next = readHash();
            if (!next.cat || !next.page)
                return;
            const key = next.cat;
            setCatRaw(key);
            localStorage.setItem('castden.cat', key);
            setPages((prev) => {
                const merged = { ...prev, [key]: next.page as Page };
                localStorage.setItem('castden.pages', JSON.stringify(merged));
                return merged;
            });
            setOpenCards((prev) => ({ ...prev, [key]: next.openCardId }));
            setSetViews((prev) => ({ ...prev, [key]: next.setViewId }));
            setSceneDrawerId(next.sceneDrawerId);
            setImageDrawerId(next.imageDrawerId);
            setViewShot(next.viewShot);
            setLookId(next.lookId);
            setLinkSet(next.setViewId);
            setViewer(null);
            setSceneCastByCat((prev) => ({ ...prev, [key]: next.sceneCast }));
            setCardFiltersByCat((prev) => ({ ...prev, [key]: next.cardFilters }));
        };
        window.addEventListener('popstate', apply);
        window.addEventListener('hashchange', apply);
        return () => {
            window.removeEventListener('popstate', apply);
            window.removeEventListener('hashchange', apply);
        };
    }, []);
    const setLocale = useCallback((next: string) => {
        localStorage.setItem('castden.locale', next);
        setLocaleRaw(next);
    }, []);
    const setCat = useCallback((next: Category) => {
        setCatRaw(next);
        localStorage.setItem('castden.cat', next);
        setWriter(null);
        setSceneDrawerId(null);
        setImageDrawerId(null);
        setViewShot(null);
        setLookId(null);
        setViewer(null);
        setMergeIds([]);
        setConflict(null);
        backRef.current = [];
        setBackStack([]);
    }, []);
    const save = useCallback(async <T,>(fn: () => Promise<T>, opts?: {
        conflictKind?: Conflict['kind'];
        conflictId?: string;
        mine?: Record<string, any>;
        merged?: boolean;
        retry?: (server: any) => Promise<T>;
    }): Promise<T | null> => {
        setSaveState('saving');
        setBusy((n) => n + 1);
        try {
            const result = await fn();
            setSaveState('saved');
            if (opts?.merged) {
                void refresh();
            }
            else {
                await refresh();
            }
            return result;
        }
        catch (error: any) {
            if (error instanceof ApiError && error.code === 'conflict' && opts?.retry && error.detail?.server) {
                try {
                    const server = error.detail.server;
                    if (opts.conflictKind === 'scene')
                        mergeScene(server);
                    else if (opts.conflictKind === 'card')
                        mergeCard(server);
                    const result = await opts.retry(server);
                    setSaveState('saved');
                    void refresh();
                    return result;
                }
                catch (again) {
                    error = again as any;
                }
            }
            if (error instanceof ApiError && error.code === 'conflict' && opts?.conflictKind && opts.conflictId) {
                setSaveState('conflict');
                setConflict({
                    kind: opts.conflictKind,
                    id: opts.conflictId,
                    server: error.detail?.server ?? null,
                    mine: opts.mine ?? {},
                });
                flash(t('error.newer_version'));
                return null;
            }
            setSaveState('error');
            flash(error instanceof ApiError ? error.message : t('error.save_failed'));
            return null;
        }
        finally {
            setBusy((n) => n - 1);
        }
    }, [refresh, flash, mergeScene, mergeCard]);
    const action = useCallback(async <T,>(fn: () => Promise<T>): Promise<T | null> => {
        setBusy((n) => n + 1);
        try {
            const result = await fn();
            mutationGeneration.current += 1;
            const answer = result as Record<string, any> | null;
            if (answer && typeof answer === 'object') {
                if (answer.scene?.id)
                    mergeScene(answer.scene);
                if (answer.card?.id)
                    mergeCard(answer.card);
                if (answer.id && answer.category && Array.isArray(answer.cast))
                    mergeScene(answer as Scene);
                else if (answer.id && answer.category && 'age_ok' in answer)
                    mergeCard(answer as Card);
            }
            void refresh().catch(() => undefined);
            return result;
        }
        catch (error) {
            if (error instanceof ApiError && error.code === 'age_gate')
                return null;
            flash(error instanceof ApiError ? error.message : t('error.action_failed'));
            return null;
        }
        finally {
            setBusy((n) => n - 1);
        }
    }, [refresh, flash, mergeScene, mergeCard]);
    const trash = useRef<{
        image_id: string;
        render_id: string;
    }[]>([]);
    const draining = useRef(false);
    const drainTrash = useCallback(async (): Promise<void> => {
        if (draining.current)
            return;
        draining.current = true;
        let last = '';
        try {
            while (trash.current.length) {
                const next = trash.current.shift()!;
                try {
                    const res = await api.del<{
                        cascade: string;
                    }>(`/api/renders/${next.render_id}?cascade=shot`);
                    last = res.cascade || last;
                }
                catch (error) {
                    deleted.current.delete(next.image_id);
                    if (!(error instanceof ApiError && error.code === 'age_gate')) {
                        flash(error instanceof ApiError ? error.message : t('error.action_failed'));
                    }
                }
            }
        }
        finally {
            draining.current = false;
        }
        await refresh();
        if (last)
            flash(last);
    }, [refresh, flash]);
    const dropFrames = useCallback((frames: {
        image_id: string;
        render_id: string;
    }[]) => {
        const fresh = frames.filter((f) => !deleted.current.has(f.image_id));
        if (!fresh.length)
            return;
        for (const f of fresh)
            deleted.current.add(f.image_id);
        setGallery((prev) => liveGroups(prev));
        trash.current.push(...fresh);
        void drainTrash();
    }, [liveGroups, drainTrash]);
    const goToJobTarget = useCallback((job: Job) => {
        setViewer(null);
        if (job.target_type === 'card') {
            setPage('cards');
            setOpenCardId(job.target_id);
        }
        else if (job.target_type === 'outfit' && job.card_id) {
            setPage('cards');
            setOpenCardId(job.card_id);
        }
        else if (job.target_type === 'image') {
            setPage('scenes');
            setSetViewId(null);
            setImageDrawerId(job.target_id);
        }
        else if (job.target_type === 'scene') {
            setPage('scenes');
            setSetViewId(null);
            setSceneDrawerId(job.target_id);
        }
    }, [setPage, setOpenCardId, setSetViewId]);
    const requestAttributes = useCallback((kind: 'card' | 'outfit' | 'scene'): Promise<AttributeValues | null> => {
        const vocab = meta?.categories[catRef.current];
        const schema = vocab?.attributes?.[kind] ?? {};
        const required = Object.values(schema).some(field => field.required && field.default === undefined);
        const preset: AttributeValues = {};
        for (const [key, field] of Object.entries(schema)) {
            if (field.type === 'boolean' && field.default === true)
                preset[key] = true;
        }
        if (!required)
            return Promise.resolve(preset);
        return new Promise(resolve => {
            attributeRequestRef.current?.resolve(null);
            const next: AttributeRequest = {
                schema, title: kind === 'scene' ? t('scenes.new') : kind === 'outfit' ? (vocab?.outfit_noun ?? '') : (vocab?.noun ?? ''),
                resolve: values => {
                    if (attributeRequestRef.current === next) {
                        attributeRequestRef.current = null;
                        setAttributeRequest(null);
                    }
                    resolve(values);
                },
            };
            attributeRequestRef.current = next;
            setAttributeRequest(next);
        });
    }, [meta]);
    const store: Store = useMemo(() => ({
        attributeRequest, requestAttributes,
        meta,
        vocab: meta && cat ? meta.categories[cat] ?? null : null,
        cat,
        locale,
        page: pages[cat] ?? 'cards',
        cards,
        scenes,
        gallery,
        jobs,
        saveState,
        loaded,
        galleryLoaded,
        working: busy > 0,
        toast,
        conflict,
        openCardId,
        setViewId,
        writer,
        sceneDrawerId,
        imageDrawerId,
        viewShot,
        lookId,
        setLookId,
        linkSet,
        viewer,
        mergeIds,
        labels,
        setLabels,
        loadLabels,
        cardFilters,
        sceneCast,
        backStack,
        setCat,
        setLocale,
        reloadMeta,
        setPage,
        setOpenCardId,
        setSetViewId,
        setWriter,
        setSceneDrawerId,
        setImageDrawerId,
        setViewShot,
        setViewer,
        setMergeIds,
        setCardFilters,
        mergeScene,
        mergeCard,
        mergeRender,
        mergeLabel,
        dropFrames,
        setSceneCast,
        navigate,
        goBack,
        setConflict,
        refresh,
        flash,
        save,
        action,
        goToJobTarget,
    }), [
        attributeRequest, requestAttributes,
        meta, cat, locale, pages, cards, scenes, gallery, jobs, saveState, loaded, galleryLoaded, busy, toast, conflict,
        openCardId, setViewId, writer, sceneDrawerId, imageDrawerId, viewShot, lookId, linkSet, viewer, mergeIds,
        labels, loadLabels,
        cardFilters, setCardFilters, mergeScene, mergeCard, mergeRender,
        mergeLabel, dropFrames,
        sceneCast, setSceneCast, backStack, navigate, goBack,
        setCat, setLocale, reloadMeta, setPage, setOpenCardId, setSetViewId, refresh, flash, save, action, goToJobTarget,
    ]);
    return <Ctx.Provider value={store}>{children}</Ctx.Provider>;
}
export function castableCards(cards: Card[], scene: Scene, conditionRequired = true): Card[] {
    return cards.filter((card) => card.age_ok &&
        (!conditionRequired || card.outfit_count > 0 || scene.cast.some((m) => m.card_id === card.id)));
}
export function findImage(scenes: Scene[], imageId: string): {
    scene: Scene;
    image: SceneImage;
} | null {
    for (const scene of scenes) {
        const image = scene.images.find((i) => i.id === imageId);
        if (image)
            return { scene, image };
    }
    return null;
}
export function useSceneDetail(sceneId: string | null): Scene | undefined {
    const { scenes, mergeScene } = useStore();
    const scene = scenes.find(item => item.id === sceneId);
    useEffect(() => {
        if (!sceneId || isSetNumberSegment(sceneId) || (scene && !scene.summary))
            return;
        let cancelled = false;
        const controller = new AbortController();
        api.get<Scene>(`/api/scenes/${sceneId}`, { signal: controller.signal }).then(value => {
            if (!cancelled)
                mergeScene(value);
        }).catch(() => undefined);
        return () => { cancelled = true; controller.abort(); };
    }, [sceneId, scene?.summary, mergeScene]);
    return scene;
}
