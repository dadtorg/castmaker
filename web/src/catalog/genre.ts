import { useStore } from './store';
import type { Vocab } from './types';
export interface Genre extends Vocab {
    id: string;
}
export function useGenre(): Genre {
    const { cat, vocab } = useStore();
    if (!vocab)
        throw new Error('genre read before /api/meta returned');
    return { ...vocab, id: cat };
}
export function useGenres(): {
    id: string;
    label: string;
}[] {
    const { meta } = useStore();
    if (!meta)
        return [];
    return Object.entries(meta.categories).map(([id, pack]) => ({
        id,
        label: pack.label,
    }));
}
