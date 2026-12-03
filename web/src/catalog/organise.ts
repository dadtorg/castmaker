import type { GalleryGroup, GalleryItem, Label } from './types';
export const RANK_LAST = Number.MAX_SAFE_INTEGER;
export function labelRanks(labels: Label[]): Map<string, number> {
    const map = new Map<string, number>();
    for (const label of labels)
        map.set(label.id, label.rank);
    return map;
}
export function rankOf(ranks: Map<string, number>, item: GalleryItem): number {
    return (item.label_id ? ranks.get(item.label_id) : null) ?? RANK_LAST;
}
export function organised(items: GalleryItem[], ranks: Map<string, number>): GalleryItem[] {
    if (ranks.size === 0)
        return items;
    return [...items].sort((a, b) => rankOf(ranks, a) - rankOf(ranks, b));
}
export function newestSetFirst(groups: GalleryGroup[]): GalleryGroup[] {
    const newest = new Map<string, string>();
    for (const group of groups) {
        let latest = '';
        for (const item of group.items)
            for (const render of item.revisions)
                if (render.created_at > latest)
                    latest = render.created_at;
        newest.set(group.scene_id, latest);
    }
    return [...groups].sort((a, b) => (newest.get(b.scene_id) ?? '').localeCompare(newest.get(a.scene_id) ?? ''));
}
