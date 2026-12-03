import type { Card, Outfit } from './types';
import { authoringText, type EditorialAuthoring } from './packageAuthoring';
export interface EditorialSubject {
    card: Card;
    outfit: Outfit | null;
}
export interface PromptCheck {
    id: 'length' | 'register' | 'ages' | 'adult' | 'subject_count' | 'affirmative' | 'light' | 'camera';
    label: string;
    ok: boolean;
    detail: string;
}
export interface EditorialShot {
    stage: number;
    stageLabel: string;
    garmentGuidance: string;
    beat: string;
    camera: string;
    prompt: string;
    negativePrompt: string;
    checks: PromptCheck[];
}
export interface EditorialPlan {
    direction: string;
    progression: string;
    rulebook: string;
    locationName: string;
    locationDescription: string;
    shots: EditorialShot[];
}
export function promptWordCount(value: string): number {
    return value.trim().split(/\s+/).filter(Boolean).length;
}
export function auditEditorialPrompt(prompt: string, ages: number[], config?: EditorialAuthoring): PromptCheck[] {
    if (!config)
        return [];
    const a = config.audit;
    const count = promptWordCount(prompt);
    const text = (key: string, values: Record<string, string | number> = {}) => authoringText(a.details[key]!, values);
    const forbidden = config.forbidden_positive.filter(term => new RegExp(`\\b${term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(prompt));
    const missing = ages.filter(age => !new RegExp(authoringText(a.age_pattern, { age })).test(prompt));
    const expected = config.number_words[ages.length] ?? String(ages.length);
    const exact = ages.length <= 1 || new RegExp(authoringText(a.count_pattern, { word: expected, number: ages.length }), 'i').test(prompt);
    const check = (id: PromptCheck['id'], ok: boolean, detail: string): PromptCheck => ({ id, label: a.labels[id]!, ok, detail });
    return [
        check('length', count >= a.minimum_words && count <= a.maximum_words, text('length', { count })),
        check('register', prompt.toLowerCase().startsWith(a.register_prefix), text('register')),
        check('ages', !missing.length, missing.length ? text('ages_missing', { values: missing.join(', ') }) : text('ages_all')),
        check('adult', new RegExp(a.adult_pattern, 'i').test(prompt), text('adult')),
        check('subject_count', exact, ages.length > 1
            ? text(exact ? 'count_ok' : 'count_missing', { count: expected }) : text('count_solo')),
        check('affirmative', !forbidden.length, forbidden.length
            ? text('affirmative_missing', { values: forbidden.join(', ') }) : text('affirmative_ok')),
        check('light', new RegExp(a.light_pattern, 'i').test(prompt), text('light')),
        check('camera', a.camera_patterns.some(pattern => new RegExp(pattern, 'i').test(prompt)), text('camera')),
    ];
}
