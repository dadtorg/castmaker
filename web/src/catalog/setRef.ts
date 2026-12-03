import type { Scene } from './types';
const ID_RE = /\b((?:sc|scene)_[0-9a-f]{6,})\b/i;
const NO_RE = /(?:^|[^0-9])#?(\d{6})(?![0-9])/;
export function findSetRef(query: string, scenes: ReadonlyArray<Scene>): Scene | null {
    const q = query.trim();
    if (!q)
        return null;
    const id = q.match(ID_RE)?.[1];
    if (id) {
        const hit = scenes.find((s) => s.id.toLowerCase() === id.toLowerCase());
        if (hit)
            return hit;
    }
    const no = q.match(NO_RE)?.[1];
    if (no)
        return scenes.find((s) => String(s.set_no) === no) ?? null;
    return null;
}
const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
export function matchesQuery(query: string, ...fields: (string | number | null | undefined)[]) {
    const words = fold(query).split(/\s+/).filter(Boolean);
    if (words.length === 0)
        return true;
    const hay = fold(fields.filter((f) => f !== null && f !== undefined).join(' '));
    return words.every((w) => hay.includes(w));
}
