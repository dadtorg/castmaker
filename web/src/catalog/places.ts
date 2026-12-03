import { useCallback, useEffect, useState } from 'react';
import { ApiError, api } from './api';
import { t } from './i18n';
import { useStore } from './store';
export interface Place {
    id: string;
    category: string;
    name: string;
    description: string;
    source_scene_id: string | null;
    created_at: string;
    updated_at: string;
    rev: number;
}
const EVENT = 'castden-places-changed';
const cache = new Map<string, Place[]>();
export const placeText = (text: string) => text.split(/\s+/).filter(Boolean).join(' ');
export function usePlaces() {
    const { cat, flash } = useStore();
    const [places, setPlaces] = useState<Place[]>(() => cache.get(cat) ?? []);
    const [loaded, setLoaded] = useState(cache.has(cat));
    const load = useCallback(async () => {
        if (!cat)
            return;
        try {
            const got = await api.get<{
                places: Place[];
            }>(`/api/places?category=${encodeURIComponent(cat)}`);
            cache.set(cat, got.places);
            setPlaces(got.places);
        }
        catch {
            setPlaces([]);
        }
        finally {
            setLoaded(true);
        }
    }, [cat]);
    useEffect(() => {
        setPlaces(cache.get(cat) ?? []);
        setLoaded(cache.has(cat));
        void load();
        const on = () => void load();
        window.addEventListener(EVENT, on);
        return () => window.removeEventListener(EVENT, on);
    }, [cat, load]);
    const changed = () => window.dispatchEvent(new Event(EVENT));
    const run = async <T,>(call: () => Promise<T>) => {
        try {
            const out = await call();
            changed();
            return out;
        }
        catch (error) {
            flash(error instanceof ApiError ? error.message : t('error.action_failed'));
            return null;
        }
    };
    const find = (description: string) => {
        const k = placeText(description);
        return places.find((p) => p.description === k) ?? null;
    };
    const promote = (fields: {
        from_location_id?: string;
        name?: string;
        description?: string;
    }) => run(() => api.post<Place>('/api/places', { category: cat, ...fields }));
    const retype = (place: Place, fields: {
        name?: string;
        description?: string;
    }) => run(() => api.patch<Place>(`/api/places/${place.id}`, { base_rev: place.rev, ...fields }));
    const archive = (place: Place) => run(() => api.del(`/api/places/${place.id}`));
    return { places, loaded, find, promote, retype, archive };
}
const covers = new Map<string, Record<string, string>>();
export function useSetCovers() {
    const { cat } = useStore();
    const [map, setMap] = useState<Record<string, string>>(() => covers.get(cat) ?? {});
    useEffect(() => {
        let live = true;
        setMap(covers.get(cat) ?? {});
        if (!cat)
            return;
        api.get<{
            covers: Record<string, string>;
        }>(`/api/places/covers?category=${encodeURIComponent(cat)}`)
            .then((got) => { covers.set(cat, got.covers); if (live)
            setMap(got.covers); })
            .catch(() => { });
        return () => { live = false; };
    }, [cat]);
    return map;
}
