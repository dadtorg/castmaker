import type { CardAxisKey } from './types';
export interface RosterAuthoring {
    swatches: Record<string, string>;
    swatch_words: [
        string,
        string
    ][];
    pinned: CardAxisKey[];
    clauses: Partial<Record<CardAxisKey, string>>;
    hair_order: CardAxisKey[];
    openers: Record<'similar' | 'unique' | 'opposite', string>;
    closer: string;
    too_short: string[];
    needs_length: string[];
    group_axis: CardAxisKey;
    lead_axis: CardAxisKey;
    secondary_axis: CardAxisKey;
    excluded_axes: CardAxisKey[];
    hair_worn_axis: CardAxisKey;
    hair_template: string;
    hair_worn_template: string;
    hook: string;
    headline_age: string;
    headline_prefix: string;
    headline_segments: {
        keys: CardAxisKey[];
        prefix?: string;
        suffix?: string;
        lower?: boolean;
    }[];
    headline_omit: CardAxisKey[];
    compatibility: {
        left_axis: CardAxisKey;
        right_axis: CardAxisKey;
    };
}
export interface EditorialAuthoring {
    compiler: string;
    forbidden_positive: string[];
    number_words: string[];
    audit: {
        labels: Record<string, string>;
        details: Record<string, string>;
        register_prefix: string;
        adult_pattern: string;
        light_pattern: string;
        camera_patterns: string[];
        count_pattern: string;
        age_pattern: string;
        minimum_words: number;
        maximum_words: number;
    };
}
export interface PackageAuthoring {
    schema_version: number;
    roster?: RosterAuthoring;
    local_draft?: EditorialAuthoring;
}
export function authoringText(template: string, values: Record<string, string | number>): string {
    return template.replace(/\{\{([^{}]*)\}\}|\{([a-z_][a-z0-9_]*)\}/gi, (original, escaped: string | undefined, key: string | undefined) => escaped !== undefined ? `{${escaped}}` : key && key in values ? String(values[key]) : original);
}
