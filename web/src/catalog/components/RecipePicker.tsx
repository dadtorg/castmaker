import { t } from '../i18n';
import { useStore } from '../store';
import { CREAM, cream, mono } from '../ui';
const ENGINE_NAMES: Record<string, string> = {
    replicate: 'Replicate · Qwen',
    comfy: 'ComfyUI · Krea',
};
function engineLabel(engine: string, engines?: {
    replicate: boolean;
    comfy: boolean;
}): string {
    if (!engine)
        return t('recipe.recipes');
    const name = ENGINE_NAMES[engine] ?? engine;
    const configured = engines?.[engine as 'replicate' | 'comfy'];
    return engines && !configured ? `${name} — ${t('recipe.not_configured')}` : name;
}
export function RecipePicker({ value, locked, title, kind, inherited, maxWidth = 128, onPick, }: {
    value: string;
    locked: boolean;
    title: string;
    maxWidth?: number;
    kind?: 'portrait' | 'outfit' | 'scene';
    inherited?: {
        id: string;
        from: string;
    };
    onPick: (recipeId: string) => void | Promise<unknown>;
}) {
    const { meta, vocab } = useStore();
    const all = meta?.recipes?.items ?? [];
    const allowed = vocab?.recipes;
    const items = allowed?.length ? all.filter((r) => allowed.includes(r.id)) : all;
    if (items.length === 0)
        return null;
    const kindDefault = kind ? vocab?.default_recipe_by_kind?.[kind] : undefined;
    const resolvedDefault = kindDefault ?? meta?.recipes.default_id;
    const defaultLabel = items.find((r) => r.id === resolvedDefault)?.id ?? resolvedDefault ?? 'default';
    const byEngine = new Map<string, typeof items>();
    for (const r of items) {
        const key = r.provider ?? '';
        byEngine.set(key, [...(byEngine.get(key) ?? []), r]);
    }
    return (<label style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
      <span style={{ font: `8px ${mono}`, letterSpacing: '.2em', color: cream(0.35) }}>{t('recipe.label')}</span>
      <select value={value} disabled={locked} title={title} onChange={(e) => onPick(e.target.value)} style={{
            background: '#161311', border: `1px solid ${cream(0.18)}`, borderRadius: 5,
            color: locked ? cream(0.35) : CREAM, font: `10px ${mono}`,
            padding: '5px 7px', maxWidth, cursor: locked ? 'not-allowed' : 'pointer',
        }}>
        <option value="">{inherited ? t('recipe.model_option', { name: inherited.from, id: inherited.id }) : t('recipe.default_option', { id: defaultLabel })}</option>
        
        {value && !items.some((r) => r.id === value) && (<option value={value}>{t('recipe.unlisted_option', { id: value })}</option>)}
        {[...byEngine.entries()].map(([engine, choices]) => {
            const runnable = !engine || meta?.recipes.engines?.[engine as 'replicate' | 'comfy'] !== false;
            return (<optgroup key={engine} label={engineLabel(engine, meta?.recipes.engines)}>
              {choices.map((r) => (<option key={r.id} value={r.id} disabled={!runnable} title={runnable ? r.label : `${r.label} — ${t('recipe.not_configured')}`}>
                  
                  {r.minted ? r.label : r.id}
                </option>))}
            </optgroup>);
        })}
      </select>
    </label>);
}
