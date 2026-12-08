import type { Page } from './store';
export const PAGES: Page[] = ['cards', 'scenes', 'gallery', 'dataset', 'settings'];
export const isPage = (value: string): value is Page => (PAGES as string[]).includes(value);
export const isSetNumberSegment = (value: string): boolean => /^\d{6}$/.test(value);
export function resolveSetSegment(segment: string, scenes: ReadonlyArray<{
    id: string;
    set_no: number;
}>): string | null {
    if (!isSetNumberSegment(segment))
        return segment;
    if (scenes.some((s) => s.id === segment))
        return segment;
    const hit = scenes.find((s) => String(s.set_no) === segment);
    return hit ? hit.id : null;
}
export const isShotNumber = (value: string): boolean => /^\d{1,3}$/.test(value);
export function historyWrite(bar: UrlView, view: UrlView, wasFirst: boolean): 'replace' | 'push' {
    const setNumber = !!bar.setViewId && isSetNumberSegment(bar.setViewId);
    const shotNumber = !!bar.imageDrawerId && isShotNumber(bar.imageDrawerId);
    const viewConsumed = !!bar.viewShot && !view.viewShot;
    const healing = (setNumber || shotNumber || viewConsumed) && samePlace({
        ...bar,
        setViewId: setNumber ? view.setViewId : bar.setViewId,
        imageDrawerId: shotNumber || viewConsumed ? view.imageDrawerId : bar.imageDrawerId,
    }, view);
    return wasFirst || healing || samePlace(bar, view) ? 'replace' : 'push';
}
export function parseSetNumber(typed: string): number | null {
    const m = /^#?(\d+)$/.exec(typed.trim());
    return m ? Number(m[1]) : null;
}
export interface UrlView {
    cat: string;
    page: Page | null;
    openCardId: string | null;
    setViewId: string | null;
    sceneDrawerId: string | null;
    imageDrawerId: string | null;
    viewShot: string | null;
    lookId: string | null;
    sceneCast: string[];
    cardFilters: string[];
}
const EMPTY: UrlView = {
    cat: '',
    page: null,
    openCardId: null,
    setViewId: null,
    sceneDrawerId: null,
    imageDrawerId: null,
    viewShot: null,
    lookId: null,
    sceneCast: [],
    cardFilters: [],
};
function decode(raw: string): string {
    try {
        return decodeURIComponent(raw);
    }
    catch {
        return raw;
    }
}
function rawParams(query: string): Record<string, string> {
    const out: Record<string, string> = {};
    for (const pair of query.split('&')) {
        if (!pair)
            continue;
        const eq = pair.indexOf('=');
        out[decode(eq === -1 ? pair : pair.slice(0, eq))] = eq === -1 ? '' : pair.slice(eq + 1);
    }
    return out;
}
const one = (raw: string | undefined): string | null => (raw ? decode(raw) || null : null);
const list = (raw: string | undefined): string[] => (raw ?? '').split(',').map((s) => decode(s).trim()).filter(Boolean);
export function readHash(hash: string = window.location.hash): UrlView {
    const raw = hash.startsWith('#') ? hash.slice(1) : hash;
    if (!raw || raw === '/')
        return EMPTY;
    let path = raw;
    let query = '';
    const mark = raw.indexOf('?');
    if (mark !== -1) {
        path = raw.slice(0, mark);
        query = raw.slice(mark + 1);
    }
    const params = rawParams(query);
    const segments = path.split('/').map(decode).filter(Boolean);
    const [cat = '', pageName = '', entity = ''] = segments;
    const page = isPage(pageName) ? pageName : null;
    return {
        cat,
        page,
        openCardId: page === 'cards' ? entity || null : null,
        setViewId: page === 'scenes' ? entity || null : null,
        sceneDrawerId: one(params.set),
        imageDrawerId: one(params.img),
        viewShot: page === 'scenes' && entity ? one(params.view) : null,
        lookId: page === 'cards' ? one(params.look) : null,
        sceneCast: list(params.cast),
        cardFilters: list(params.tags),
    };
}
export function formatHash(view: UrlView): string {
    if (!view.cat || !view.page)
        return '';
    const segments = [view.cat, view.page as string];
    const entity = view.page === 'cards' ? view.openCardId
        : view.page === 'scenes' ? view.setViewId
            : null;
    if (entity)
        segments.push(entity);
    const pairs: string[] = [];
    const add = (key: string, value: string[]) => {
        if (value.length)
            pairs.push(key + '=' + value.map(encodeURIComponent).join(','));
    };
    if (view.sceneDrawerId)
        add('set', [view.sceneDrawerId]);
    if (view.imageDrawerId)
        add('img', [view.imageDrawerId]);
    if (view.viewShot && view.page === 'scenes' && view.setViewId)
        add('view', [view.viewShot]);
    if (view.lookId && view.page === 'cards')
        add('look', [view.lookId]);
    add('cast', view.sceneCast);
    add('tags', view.cardFilters);
    const query = pairs.join('&');
    return '#/' + segments.map(encodeURIComponent).join('/') + (query ? '?' + query : '');
}
export function samePlace(a: UrlView, b: UrlView): boolean {
    return (a.cat === b.cat &&
        a.page === b.page &&
        a.openCardId === b.openCardId &&
        a.setViewId === b.setViewId &&
        a.sceneDrawerId === b.sceneDrawerId &&
        a.imageDrawerId === b.imageDrawerId &&
        (a.lookId ?? null) === (b.lookId ?? null));
}
