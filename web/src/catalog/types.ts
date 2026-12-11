import type { PackageAuthoring } from './packageAuthoring';
export type Category = string;
export type Lane = 'writer' | 'render' | 'lab' | 'pod' | (string & {});
export interface JobBrief {
    id: string;
    lane: Lane;
    kind: string;
    state: 'queued' | 'running' | 'done' | 'error';
    label: string;
    error: string | null;
}
export interface Job extends JobBrief {
    scene_id?: string | null;
    target_type: string;
    target_id: string;
    card_id: string | null;
    created_at: string;
    finished_at: string | null;
}
export interface RenderRec {
    id: string;
    revision: number;
    provider: string;
    recipe?: string;
    recipe_id?: string;
    moderation?: string;
    seed: number;
    width: number;
    height: number;
    file_path: string;
    starred: number;
    starred_at: string;
    prompt_snapshot: string;
    composed_prompt: string;
    negative_snapshot: string;
    created_at: string;
}
export interface PlateState {
    status: 'absent' | 'stale' | 'ready';
    action: 'generate' | 'regenerate';
    stale: boolean;
    has_prompt: boolean;
    has_render: boolean;
}
export interface OutfitPiece {
    garment: string;
    color: string;
    material?: string;
}
export type AttributeValue = string | number | boolean | string[];
export type AttributeValues = Record<string, AttributeValue>;
export type AttributeSchema = Record<string, AttributeDefinition>;
export interface AttributeDefinition {
    label: string;
    type: 'string' | 'number' | 'integer' | 'boolean' | 'string[]';
    enum?: string[];
    required?: boolean;
    default?: AttributeValue;
    minimum?: number;
    maximum?: number;
    max_length?: number;
    order?: number;
    writer_fills?: boolean;
}
export interface PackageEntity {
    attributes?: Record<string, AttributeValue>;
    attribute_schema?: Record<string, AttributeDefinition>;
    package_provenance?: {
        identity: {
            id?: string;
            version?: string | null;
            digest?: string;
            schema_version?: number;
        };
    };
    package_status?: {
        state: 'legacy' | 'current' | 'changed' | 'unavailable';
        compatible: boolean;
    };
}
export interface KeyArtSheet {
    kit?: {
        full?: string[];
        upper?: string[];
        close?: string[];
    };
    weapon?: string;
    stare?: string;
    mouth?: string;
    element?: {
        substance?: string;
        motion?: string;
        motion_near?: string;
    };
    palette?: {
        field?: string;
        accent?: string;
    };
    atmosphere?: string;
    world?: string;
}
export interface Outfit extends PackageEntity {
    id: string;
    card_id: string;
    name: string;
    otype: string;
    color: string;
    pieces: OutfitPiece[];
    material: string;
    pattern: string;
    neckwear: string;
    legwear: string;
    legwear_color: string;
    footwear: string;
    footwear_heel: string;
    footwear_upper: string;
    footwear_color: string;
    garments: string;
    accessories: string;
    brief: string;
    position: number;
    archived: number;
    rev: number;
    prompt: string;
    negative_prompt: string;
    prompt_hash: string;
    plate: PlateState;
    feet?: {
        phrase: string;
        in_prompt: boolean;
    } | null;
    garment_status?: {
        entries: string[];
        missing: string[];
        in_prompt: boolean;
    };
    key_art?: KeyArtSheet;
    key_art_raw?: string;
    active_job?: JobBrief | null;
    current_render?: RenderRec | null;
    renders?: RenderRec[];
}
export type WardrobeTile = Pick<Outfit, 'id' | 'card_id' | 'name' | 'color' | 'pieces' | 'position' | 'active_job'> & {
    current_render: Pick<RenderRec, 'id' | 'revision' | 'provider' | 'seed' | 'width' | 'height' | 'file_path' | 'starred' | 'starred_at' | 'created_at'> | null;
};
export interface Card extends PackageEntity {
    id: string;
    category: Category;
    name: string;
    age: number | null;
    look: string;
    heritage: string;
    hair: string;
    hair_color: string;
    hair_length: string;
    hair_texture: string;
    hair_worn: string;
    hair_cut: string;
    hair_fringe: string;
    build: string;
    bust: string;
    char_class: string;
    gender: string;
    anchor: string;
    brief: string;
    soul: Record<string, {
        baseline: string;
        giving_more: string;
    }>;
    casting?: {
        lane?: string;
        face_hand?: Record<string, string>;
        mark?: string;
        brief_sha?: string;
        looks_hand?: {
            outfit?: string;
            kind?: string;
            design?: string;
            custom?: string;
            layered?: boolean;
        }[];
    };
    default_look_id?: string | null;
    soul_default_slots?: string[];
    tags: string[];
    archived: number;
    created_at: string;
    updated_at: string;
    rev: number;
    age_ok: boolean;
    gate_message: string | null;
    outfit_count: number;
    recipe_id: string;
    prompt: string;
    negative_prompt: string;
    prompt_hash: string;
    plate: PlateState;
    active_job: JobBrief | null;
    current_render: RenderRec | null;
    renders?: RenderRec[];
    outfits?: Outfit[];
    history?: PlateHistoryEntry[];
}
export interface PlateHistoryEntry {
    id: string;
    subject_type: 'card' | 'outfit';
    subject_id: string;
    prompt: string;
    negative_prompt: string;
    source: 'writer' | 'manual' | 'restore';
    created_at: string;
}
export interface CastEntry {
    card_id: string;
    card_name: string;
    age_ok: boolean;
    card_render: string | null;
    outfit_id: string | null;
    outfit_name: string | null;
    outfit_otype?: string;
    outfit_render: string | null;
    card_archived: boolean;
    outfit_archived: boolean;
    position: number;
    card_recipe_id?: string;
}
export interface BriefLines {
    axes: {
        key: string;
        source: string;
        groups: Record<string, string[]>;
    }[];
    lines: {
        id: string;
        text: string;
        fits: Record<string, (string | number)[]> & {
            intensity: number[];
            frames?: number[];
        };
        pool?: {
            moments: string[];
            close: string[];
            end: string[];
        };
        placeless?: boolean;
        free?: {
            text: string;
            climb: string[];
        };
    }[];
    moments_ratios?: string[];
}
export interface CastIssue {
    kind: 'card_archived' | 'outfit_archived';
    card_id: string;
    card_name: string;
    outfit_name: string | null;
    message: string;
}
export interface Location {
    id: string;
    scene_id: string;
    name: string;
    description: string;
    position: number;
    rev: number;
}
export type ImageState = 'queued' | 'writing' | 'rendering' | 'error' | 'rendered' | 'prompt_ready' | 'beat_only';
export interface SceneImage {
    id: string;
    scene_id: string;
    position: number;
    beat: string;
    camera: string;
    brief: string;
    freedom: boolean;
    location_id: string | null;
    use_scene_cast: boolean;
    cast_override: {
        card_id: string;
        outfit_id?: string | null;
    }[] | null;
    prompt?: string;
    negative_prompt?: string;
    prompt_hash: string;
    plate?: PlateState;
    rev: number;
    render_count: number;
    pending_pick: number;
    pending_note: string;
    pending_note_render: string;
    current_render: RenderRec | null;
    state: ImageState;
    active_job: JobBrief | null;
    renders?: RenderRec[];
    history?: PromptHistoryEntry[];
}
export interface SceneImageFull extends SceneImage {
    prompt: string;
    negative_prompt: string;
}
export interface PromptHistoryEntry {
    id: string;
    image_id: string;
    prompt: string;
    negative_prompt: string;
    source: 'writer' | 'manual' | 'restore';
    created_at: string;
}
export interface Scene extends PackageEntity {
    id: string;
    category: Category;
    writer_model: string;
    set_variant?: string;
    set_variant_options?: {
        name: string;
        label: string;
    }[];
    pace_read?: {
        words?: string;
        from?: number;
        to?: number;
        climb?: number[];
    };
    set_no: number;
    title: string;
    brief: string;
    direction: string;
    style: string;
    intensity: number;
    aspect_ratio: string;
    rulebook: string;
    progression: string;
    notes: string;
    target_count: number;
    plan_faults?: string;
    recipe_id: string;
    archived: number;
    starred: number;
    rev: number;
    locations: Location[];
    cast: CastEntry[];
    cast_issues: CastIssue[];
    gate: boolean;
    gate_message: string | null;
    created_at: string;
    updated_at: string;
    latest_render?: string | null;
    images: SceneImage[];
    summary?: boolean;
    cover?: RenderRec | null;
    cover_image?: SceneImage | null;
    work?: {
        writing: number;
        generating: number;
        pending: number;
    };
    image_count: number;
    prompt_ready_count: number;
    rendered_count: number;
    set_state: {
        status: 'absent' | 'stale' | 'ready';
        action: 'generate' | 'regenerate';
        stale: boolean;
        image_count: number;
        rendered_count: number;
        pending_count: number;
    };
}
export interface Layer {
    label: string;
    source: 'scene' | 'location' | 'card' | 'outfit' | 'image';
    source_id: string;
    text: string;
}
export type CardAxisKey = 'look' | 'heritage' | 'gender' | 'hair_color' | 'hair_length' | 'hair_texture' | 'hair_worn' | 'build' | 'bust' | 'char_class';
export type RetiredAxisKey = 'hair_cut' | 'hair_fringe';
export type OutfitAxisKey = 'otype' | 'color' | 'material' | 'pattern' | 'neckwear' | 'legwear' | 'legwear_color' | 'footwear' | 'footwear_heel' | 'footwear_upper' | 'footwear_color';
export interface AxisGroup {
    label: string;
    options: string[];
}
export interface Axis {
    key: CardAxisKey;
    column?: CardAxisKey;
    label: string;
    options: string[];
    groups?: AxisGroup[];
    optional?: boolean;
}
export interface OutfitAxis {
    key: OutfitAxisKey;
    column?: OutfitAxisKey;
    label: string;
    options: string[];
    groups?: AxisGroup[];
}
export interface DetailField {
    key: 'hair';
    label: string;
    placeholder?: string;
}
export interface CastingLooks {
    count: number;
    note?: string;
    look_themes?: {
        slot: string;
        theme: string;
        group: string;
    }[];
    look_slots?: {
        key: string;
        label: string;
    }[];
    bundles?: {
        label: string;
        looks: string[];
    }[];
    designer?: DesignerView;
}
export interface DesignerTheme {
    theme: string;
    title: string;
    group: string;
    otypes: string[];
    palettes: string[][];
    hands: Record<string, string[]>;
}
export interface DesignerSlot {
    key: string;
    label: string;
    otypes: string[];
    palettes: string[][];
    hands: Record<string, string[]>;
    themes: DesignerTheme[];
}
export interface DesignerView {
    dress_label: string;
    groups: {
        key: string;
        label: string;
    }[];
    slots: DesignerSlot[];
}
export interface AccentPill {
    key: string;
    label: string;
    text: string;
    kind: 'identity' | 'styling';
    axis?: CardAxisKey;
    options?: string[];
    look_slots?: string[];
    themes?: string[];
}
export interface CastingRules {
    looks?: CastingLooks;
    custom_closer?: boolean;
    new_age_range?: [
        number,
        number
    ];
    brief_facts_only?: boolean;
    accent_pills?: AccentPill[];
    never_deal?: Partial<Record<CardAxisKey, string[]>>;
    worn_allowed_by_length?: Record<string, string[]>;
    texture_allowed_by_length?: Record<string, string[]>;
}
export interface SetForm {
    advanced: boolean;
    figures?: {
        when?: {
            axis: string;
            in: string[];
        };
        figure: string;
    }[];
    freedom?: {
        variant: string;
        aspect?: string;
        dice?: 'opening';
    };
}
export interface DatasetValue {
    key: string;
    label: string;
    swatch?: string;
}
export interface DatasetTag {
    label: string;
    kind: 'card' | 'outfit' | 'frame' | 'list';
    values: DatasetValue[];
}
export type DatasetSection = {
    label: string;
    widget: 'ribbons' | 'swatches';
    tags: string[];
} | {
    label: string;
    widget: 'cards';
    tags: string[];
    size?: 'big' | 'small' | 'tall';
} | {
    label: string;
    widget: 'camera';
    side: string;
    distance: string;
    height: string;
    aim: string;
};
export interface DatasetSchema {
    tabs: {
        id: string;
        label: string;
        all: boolean;
        sections: DatasetSection[];
        tags: string[];
    }[];
    tags: Record<string, DatasetTag>;
    figure: string | null;
}
export interface DatasetFrame {
    render_id: string;
    image_id: string;
    scene_id: string;
    set_no: number | null;
    title: string;
    position: number;
    file_path: string;
    width: number;
    height: number;
    starred: number;
    created_at: string;
    tags: Record<string, string>;
    source: 'brief' | 'vision';
}
export interface Vocab {
    dataset?: DatasetSchema | null;
    authoring?: PackageAuthoring;
    casting?: CastingRules;
    condition_required?: boolean;
    subject_class?: string;
    attributes?: {
        schema_version: number;
        card?: Record<string, AttributeDefinition>;
        outfit?: Record<string, AttributeDefinition>;
        scene?: Record<string, AttributeDefinition>;
    };
    capabilities?: {
        local_draft?: boolean;
        motion?: boolean;
        planning?: boolean;
        images?: boolean;
        conditions?: boolean;
        extended_framing?: boolean;
        writer_kinds?: string[];
    };
    label: string;
    noun: string;
    noun_plural: string;
    wall_title: string;
    page_label: string;
    orientation: 'portrait' | 'landscape';
    styles: string[];
    aspect_ratios: string[];
    recipes?: string[];
    default_recipe_by_kind?: Partial<Record<'portrait' | 'outfit' | 'scene', string>>;
    default_aspect_ratio: string;
    default_style: string;
    wardrobe_label: string;
    ladder_words?: LadderWords;
    set_versions?: {
        key: string;
        label: string;
    }[];
    outfit_noun: string;
    scene_word: string;
    brief_lines?: BriefLines;
    set_form?: SetForm;
    default_rulebook: string;
    age_label: string;
    look_label: string;
    age_options: number[];
    has_benchmarks?: boolean;
    has_local_draft?: boolean;
    casting_garment?: string;
    axes: Axis[];
    retired_axes?: Partial<Record<RetiredAxisKey, string[]>>;
    detail_fields: DetailField[];
    color_swatches?: Record<string, string>;
    outfit_axes: OutfitAxis[];
    piece_colors: string[];
    piece_materials?: string[];
    plate_copies_garments?: boolean;
    outfit_types: string[];
}
export interface RecipeChoice {
    id: string;
    label: string;
    enabled: boolean;
    provider?: 'replicate' | 'comfy';
    minted?: boolean;
    genre?: string;
    base_recipe_id?: string;
}
export interface Meta {
    categories: Record<Category, Vocab>;
    locale: string;
    dir: 'ltr' | 'rtl';
    locales: {
        code: string;
        name: string;
        dir: 'ltr' | 'rtl';
    }[];
    strings: Record<string, string>;
    lanes: Record<string, number>;
    render_lane_owner?: 'farm' | 'app';
    providers: {
        writer: string;
        renderer: string;
    };
    recipes: {
        default_id: string;
        items: RecipeChoice[];
        bank?: string;
        engines?: {
            replicate: boolean;
            comfy: boolean;
        };
        engines_missing?: {
            replicate?: string[];
            comfy?: string[];
        };
        error?: string;
    };
    intensity_rungs?: Record<string, IntensityRung[]>;
    crop_face_states: Record<string, 'subject' | 'incidental' | 'absent'>;
}
export interface LadderWords {
    name: string;
    hints: Record<string, string>;
}
export interface IntensityRung {
    level: number;
    label: string;
    wardrobe: string;
    hands: string;
    presence_face: string;
    presence_body: string;
    camera: string;
    light: string;
}
export interface LabCandidate extends RecipeChoice {
    runnable: boolean;
}
export interface LabResult {
    id: string;
    run_id: string;
    recipe_id: string;
    engine: string;
    state: 'queued' | 'running' | 'done' | 'error';
    provider: string;
    seed: number | null;
    width: number | null;
    height: number | null;
    file_path: string | null;
    error: string | null;
    is_master: boolean;
}
export interface LabRun {
    id: string;
    source_type: 'card' | 'outfit' | 'image';
    source_id: string;
    source_label: string;
    prompt: string;
    negative_prompt: string;
    aspect_ratio: string;
    seed: number;
    master_recipe: string;
    master: {
        recipe_id: string;
        file_path: string | null;
        seed: number | null;
        provider: string;
        same_prompt: boolean;
    };
    created_at: string;
    results: LabResult[];
    done_count: number;
    pending_count: number;
    error_count: number;
}
export interface GalleryItem {
    image_id: string;
    position: number;
    beat: string;
    current: RenderRec;
    revisions: RenderRec[];
    pending_pick: number;
    pending_note: string;
    pending_note_render: string;
    scene_id?: string;
    scene_title?: string;
    label_id: string | null;
}
export interface Label {
    id: string;
    name: string;
    rank: number;
    n: number;
}
export interface GalleryGroup {
    scene_id: string;
    set_no: number;
    title: string;
    style: string;
    intensity: number;
    aspect_ratio: string;
    rendered_count: number;
    image_count: number;
    items: GalleryItem[];
}
export interface DropInRepair {
    where: string;
    was: string | number | boolean | null;
    now: string | number | boolean | null;
    why: string;
    text: string;
}
export interface DropInPreview {
    usable: boolean;
    kind: string;
    shape: string;
    category: Category;
    damaged: boolean;
    refusal: string | null;
    blocked: string | null;
    ready: boolean;
    calls_writer: boolean;
    summary: string;
    notes: string[];
    repairs: DropInRepair[];
    creates: {
        model?: {
            name: string;
            age: number | null;
            brief: string;
            has_prompt: boolean;
            held: boolean;
        };
        cloth?: {
            name: string;
            otype: string;
            has_prompt: boolean;
        }[];
        scene?: {
            title: string;
            brief: string;
            intensity: number;
            target_count: number;
            aspect_ratio: string;
            locations: number;
            shots_in_file?: number;
            shots?: number;
            labels_created?: string[];
            cast?: {
                position: number;
                name: string;
                carried: boolean;
            }[];
        };
        wearer?: {
            id: string;
            name: string;
        };
        wearers?: {
            id: string;
            name: string;
            age_ok: boolean;
        }[];
        looks_total?: number;
    };
    wearers?: {
        id: string;
        name: string;
        age_ok: boolean;
    }[];
    only_cloth?: {
        on: boolean;
        model: string;
    };
    players?: {
        id: string;
        name: string;
        age_ok: boolean;
    }[];
    next?: 'duplicate' | null;
    render?: {
        code: 'set_needs_cast' | 'set_ready' | 'held' | 'no_prompt' | 'nothing_to_be_of' | 'starts';
        offer: boolean;
        will_render: boolean;
        why: string | null;
    };
}
export interface DropInExport {
    doc: Record<string, unknown>;
    line: string;
    filename: string;
    shape: string;
}
export type WriterModel = {
    id: string;
    provider: string;
    model: string;
    runnable: boolean;
    why: string;
    production: boolean;
};
export type WriterShot = {
    id: string;
    position: number;
    camera: string;
    beat: string;
    scene_id: string;
    title: string;
    category: string;
    set_number: number | null;
    cards: string[];
    outfits: string[];
    thumb: string;
    thumb_is_own: boolean;
};
export type WriterFacet = {
    id: string;
    name: string;
    n: number;
    thumb: string;
};
export type WriterSceneFacet = {
    id: string;
    title: string;
    set_number: number | null;
    category: string;
    n: number;
};
export type WriterArmReport = {
    words: number;
    negations: string[];
    banned: string[];
    has_age: boolean;
    out_of_crop: string[];
    missing: string[];
};
export type WriterFarmHint = {
    ok: boolean;
    reason: 'ready' | 'no_pod' | 'farm_down' | 'no_status';
    detail?: string;
    age_seconds?: number;
    pods?: number;
};
export type FarmWork = {
    kind: 'scene' | 'card' | 'outfit' | 'workshop' | 'lab' | 'other_setting' | 'other';
    title?: string;
    owner?: string;
    position?: number;
};
export type WriterArm = {
    id: string;
    run_id: string;
    position: number;
    provider: string;
    model: string;
    state: 'queued' | 'writing' | 'written' | 'rendering' | 'done' | 'error' | 'canceled';
    prompt: string;
    negative_prompt: string;
    actions: string[];
    report: WriterArmReport | null;
    writer_ms: number | null;
    provider_ms: number | null;
    attempts: number | null;
    prompt_tokens: number | null;
    completion_tokens: number | null;
    cached_tokens: number | null;
    render_ms: number | null;
    cost_usd: number | null;
    orphaned: boolean;
    render_provider: string;
    seed: number | null;
    width: number | null;
    height: number | null;
    file_path: string | null;
    error: string | null;
    created_at: string;
    finished_at: string | null;
};
export type WriterRun = {
    id: string;
    image_id: string;
    label: string;
    brief: string;
    camera: string;
    aspect_ratio: string;
    recipe_id: string;
    seed: number;
    stale_cast: string[];
    created_at: string;
    arms: WriterArm[];
    done_count: number;
    error_count: number;
    pending_count: number;
    canceled_count: number;
    orphaned_count: number;
};
export const PLACEHOLDER_LOCATION_NAME = 'New location';
export function locationIsAuthored(location: Pick<Location, 'name' | 'description'>): boolean {
    const name = (location.name ?? '').trim();
    return (name !== '' && name !== PLACEHOLDER_LOCATION_NAME)
        || (location.description ?? '').trim() !== '';
}
export function sceneHasTypedSetting(scene: Pick<Scene, 'locations' | 'direction' | 'progression'>): boolean {
    return (scene.locations ?? []).some(locationIsAuthored)
        || (scene.direction ?? '').trim() !== ''
        || (scene.progression ?? '').trim() !== '';
}
export function sceneHiddenOffDefault(scene: (Pick<Scene, 'writer_model' | 'recipe_id' | 'style' | 'set_variant'> & PackageEntity) | null | undefined, schema: AttributeSchema = {}): boolean {
    if (!scene)
        return false;
    if ((scene.writer_model ?? '') !== '' || (scene.recipe_id ?? '') !== '')
        return true;
    if ((scene.set_variant ?? '') !== '')
        return true;
    if (scene.style === 'Custom')
        return true;
    if (scene.package_status?.compatible === false)
        return true;
    const own = scene.attribute_schema ?? schema;
    const values = scene.attributes ?? {};
    return Object.entries(values).some(([key, value]) => {
        const fallback = own[key]?.default;
        return fallback === undefined
            ? !(value === false || value === null || value === '' ||
                (Array.isArray(value) && value.length === 0))
            : JSON.stringify(value) !== JSON.stringify(fallback);
    });
}
export function castLookId(card: Pick<Card, 'default_look_id'> | null | undefined): string | null {
    return card?.default_look_id ?? null;
}
export function castEntry(card: Pick<Card, 'id' | 'default_look_id'>): {
    card_id: string;
    outfit_id: string | null;
} {
    return { card_id: card.id, outfit_id: castLookId(card) };
}
