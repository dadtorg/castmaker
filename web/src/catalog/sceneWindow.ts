import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';
import { t } from './i18n';
import type { Scene } from './types';
export const SCENE_PAGE_SIZE = 200;
interface ScenePage {
    scenes: Scene[];
    total: number;
    next_cursor: string | null;
}
interface WindowState {
    items: Scene[];
    total: number;
    loaded: boolean;
    error: string | null;
}
export function sceneMembershipRevision(scenes: Scene[], filters: {
    cast: string[];
    q: string;
    starred: boolean;
    render_state: string;
}): string {
    return JSON.stringify(scenes.map(scene => [scene.id, scene.set_no,
        filters.starred ? scene.starred : '',
        filters.render_state === 'unstarted' ? scene.rendered_count === 0
            : filters.render_state === 'unfinished' ? scene.rendered_count === 0 || scene.rendered_count < scene.image_count : '',
        filters.cast.length ? scene.cast.map(member => member.card_id) : [],
        filters.q ? [scene.title, scene.direction, scene.brief, scene.notes, scene.style,
            scene.locations.map(location => location.name),
            scene.cast.map(member => [member.card_name, member.outfit_name])] : []]));
}
export function useSceneWindow(filters: {
    category: string;
    cast: string[];
    q: string;
    starred: boolean;
    render_state: string;
}, revision: string) {
    const query = new URLSearchParams({ category: filters.category, cast: filters.cast.join(','),
        q: filters.q, starred: String(filters.starred), render_state: filters.render_state,
        summary: 'true', limit: String(SCENE_PAGE_SIZE) }).toString();
    const [state, setState] = useState<WindowState>({ items: [], total: 0, loaded: false, error: null });
    const generation = useRef(0);
    const controller = useRef<AbortController | undefined>(undefined);
    const previousQuery = useRef(query);
    const visibleCount = useRef(0);
    const current = useRef({ items: [] as Scene[], total: 0, cursor: null as string | null,
        started: false, busy: false, desired: SCENE_PAGE_SIZE, minimum: 0 });
    const ensure = useCallback(async (count: number) => {
        const data = current.current;
        data.desired = Math.max(data.desired, count);
        if (data.busy || (data.started && !data.cursor))
            return;
        const epoch = generation.current;
        data.busy = true;
        try {
            while (data.items.length < data.desired && (!data.started || data.cursor)) {
                const params = new URLSearchParams(query);
                if (data.cursor)
                    params.set('cursor', data.cursor);
                const endpoint = '/api/scenes?' + params.toString();
                const response = await api.get<ScenePage>(endpoint, { signal: controller.current?.signal });
                if (generation.current !== epoch)
                    return;
                const seen = new Set(data.items.map(scene => scene.id));
                data.items.push(...response.scenes.filter(scene => !seen.has(scene.id)));
                data.total = response.total;
                data.cursor = response.next_cursor;
                data.started = true;
                if (!data.cursor || data.items.length >= data.minimum) {
                    visibleCount.current = data.items.length;
                    setState({ items: [...data.items], total: data.cursor ? data.total : data.items.length, loaded: true, error: null });
                }
            }
        }
        catch (error) {
            if (generation.current === epoch)
                setState(prev => ({ ...prev,
                    error: error instanceof Error ? error.message : t('error.could_not_load') }));
        }
        finally {
            data.busy = false;
        }
    }, [query]);
    useEffect(() => {
        generation.current += 1;
        controller.current?.abort();
        controller.current = new AbortController();
        const previous = current.current;
        const changedQuery = previousQuery.current !== query;
        previousQuery.current = query;
        if (changedQuery)
            visibleCount.current = 0;
        current.current = { items: [], total: previous.total, cursor: null, started: false,
            busy: false, desired: changedQuery ? SCENE_PAGE_SIZE : Math.max(previous.desired, visibleCount.current),
            minimum: visibleCount.current };
        setState(prev => changedQuery ? { ...prev, items: [], loaded: false, error: null }
            : { ...prev, error: null });
        const timer = changedQuery ? setTimeout(() => { void ensure(SCENE_PAGE_SIZE); }, 180) : undefined;
        if (!changedQuery)
            void ensure(SCENE_PAGE_SIZE);
        return () => { generation.current += 1; controller.current?.abort(); clearTimeout(timer); };
    }, [query, revision, ensure]);
    return { ...state, ensure };
}
