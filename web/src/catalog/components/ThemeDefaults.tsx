import React, { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { AMBER, CREAM, cream, ghostBtn, mono, sans } from '../ui';
interface RenderDefaultRow {
    genre: string;
    pack_default: string;
    chosen: string;
    choices: string[];
    labels?: Record<string, string>;
}
interface DatasetRow {
    genre: string;
    modes: string[];
    default_mode: string;
    mode: string;
}
interface ModerationRow {
    genre: string;
    declared: boolean;
    modes: string[];
    default_mode: string;
    chosen: string;
    rewrite_model: string;
    explicit: boolean;
}
const OFF_RED = '#E0735C';
const label: React.CSSProperties = { font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) };
const select: React.CSSProperties = {
    background: '#161311', border: `1px solid ${cream(0.18)}`, borderRadius: 5,
    font: `10.5px ${mono}`, padding: '6px 6px', cursor: 'pointer', width: '100%', minWidth: 0,
};
const cellNone: React.CSSProperties = { font: `11px ${mono}`, color: cream(0.4) };
const datasetText = (mode: string) => mode === 'vision' ? t('settings.dataset_vision') : t('settings.dataset_brief');
const modeText = (mode: string) => mode === 'off' ? t('settings.moderation_off')
    : mode === 'llm' ? t('settings.moderation_llm') : t('settings.moderation_code');
export function ThemeDefaults() {
    const { meta, flash, reloadMeta } = useStore();
    const [stacks, setStacks] = useState<RenderDefaultRow[] | null>(null);
    const [moderation, setModeration] = useState<ModerationRow[] | null>(null);
    const [savingStack, setSavingStack] = useState('');
    const [savingMode, setSavingMode] = useState('');
    const [confirmOff, setConfirmOff] = useState('');
    const [tagging, setTagging] = useState<DatasetRow[] | null>(null);
    const [savingTags, setSavingTags] = useState('');
    useEffect(() => {
        api.get<{
            items: RenderDefaultRow[];
        }>('/api/render-defaults')
            .then((r) => setStacks(r.items)).catch(() => setStacks([]));
        api.get<{
            items: ModerationRow[];
        }>('/api/moderation')
            .then((r) => setModeration(r.items)).catch(() => setModeration([]));
        api.get<{
            items: DatasetRow[];
        }>('/api/dataset/tagging')
            .then((r) => setTagging(r.items)).catch(() => setTagging([]));
    }, []);
    const themes = Object.keys(meta?.categories ?? {});
    if (!stacks || !moderation || !tagging || themes.length === 0)
        return null;
    const name = (genre: string) => meta?.categories?.[genre]?.label ?? genre;
    const pickStack = async (genre: string, recipeId: string) => {
        setSavingStack(genre);
        try {
            const r = await api.put<{
                items: RenderDefaultRow[];
            }>('/api/render-defaults', { genre, recipe_id: recipeId });
            setStacks(r.items);
            reloadMeta();
            flash(t('settings.render_default_saved'));
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setSavingStack('');
        }
    };
    const saveMode = async (genre: string, mode: string) => {
        setSavingMode(genre);
        try {
            const r = await api.put<{
                items: ModerationRow[];
            }>('/api/moderation', { genre, mode });
            setModeration(r.items);
            flash(t('settings.moderation_saved'));
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setSavingMode('');
        }
    };
    const saveTagging = async (genre: string, mode: string) => {
        setSavingTags(genre);
        try {
            const r = await api.put<{
                items: DatasetRow[];
            }>('/api/dataset/tagging', { genre, mode });
            setTagging(r.items);
            flash(t('settings.dataset_saved'));
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setSavingTags('');
        }
    };
    const pickMode = (row: ModerationRow, mode: string) => {
        if (mode === row.chosen || savingMode)
            return;
        if (mode === 'off')
            setConfirmOff(row.genre);
        else
            saveMode(row.genre, mode);
    };
    return (<div>
      <div style={{ ...label, color: cream(0.6), marginBottom: 12 }} title={t('settings.render_default_hint')}>
        {t('settings.render_default_title')}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) minmax(0,1fr) minmax(0,1fr)', gap: '0 10px', alignItems: 'center' }}>
        <span style={label}>{t('settings.defaults_engine')}</span>
        <span style={label} title={t('settings.moderation_hint')}>{t('settings.defaults_moderation')}</span>
        <span style={label} title={t('settings.dataset_hint')}>{t('settings.defaults_dataset')}</span>

        {themes.map((genre) => {
            const stack = stacks.find((r) => r.genre === genre);
            const mod = moderation.find((r) => r.genre === genre);
            const tags = tagging.find((r) => r.genre === genre);
            const rowLine: React.CSSProperties = { padding: '0 0 12px', minWidth: 0 };
            return (<React.Fragment key={genre}>
              <span style={{
                    gridColumn: '1 / -1', borderTop: `1px solid ${cream(0.08)}`, padding: '10px 0 6px',
                    font: `600 11px ${mono}`, letterSpacing: '.12em', color: CREAM,
                }}>
                {name(genre)}
              </span>

              <span style={rowLine}>
                {stack && stack.choices.length > 0 ? (<select value={stack.chosen} disabled={savingStack === genre} onChange={(e) => pickStack(genre, e.target.value)} style={{ ...select, color: stack.chosen ? AMBER : CREAM }}>
                    <option value="">{t('settings.render_default_pack', { id: stack.pack_default })}</option>
                    {stack.choices.map((id) => <option key={id} value={id}>{stack.labels?.[id] ?? id}</option>)}
                  </select>) : (<span style={cellNone}>{t('settings.defaults_no_choice')}</span>)}
              </span>

              <span style={rowLine}>
                {mod && mod.declared && mod.modes.length > 1 ? (<select value={mod.chosen} disabled={savingMode === genre} onChange={(e) => pickMode(mod, e.target.value)} title={mod.chosen === 'llm' ? mod.rewrite_model : undefined} style={{
                        ...select,
                        color: mod.chosen === 'off' ? OFF_RED : mod.chosen === mod.default_mode ? CREAM : AMBER,
                        borderColor: mod.chosen === 'off' ? OFF_RED : cream(0.18),
                    }}>
                    {mod.modes.map((mode) => (<option key={mode} value={mode}>
                        {modeText(mode)}
                        {mode === mod.default_mode ? ` · ${t('settings.moderation_default_mark')}` : ''}
                      </option>))}
                  </select>) : (<span style={{ ...cellNone, color: mod?.explicit ? OFF_RED : cellNone.color }}>
                    {t('settings.moderation_none')}
                  </span>)}
              </span>

              <span style={rowLine}>
                {tags ? (<select value={tags.mode} disabled={savingTags === genre} onChange={(e) => saveTagging(genre, e.target.value)} title={t('settings.dataset_hint')} style={{ ...select, color: tags.mode === tags.default_mode ? CREAM : AMBER, fontWeight: tags.mode === tags.default_mode ? 400 : 700 }}>
                    {tags.modes.map((mode) => <option key={mode} value={mode}>{datasetText(mode)}</option>)}
                  </select>) : (<span style={cellNone}>{t('settings.defaults_no_choice')}</span>)}
              </span>
            </React.Fragment>);
        })}
      </div>

      {confirmOff && (<div onClick={() => setConfirmOff('')} style={{
                position: 'fixed', inset: 0, zIndex: 80, background: 'rgba(8,6,5,.78)',
                display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
            }}>
          <div role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()} style={{
                maxWidth: 460, width: '100%', padding: '20px 22px', borderRadius: 10,
                background: '#161311', border: `1px solid ${OFF_RED}`,
            }}>
            <div style={{ font: `600 13px ${mono}`, letterSpacing: '.08em', color: OFF_RED }}>
              {t('settings.moderation_confirm_title', { setting: name(confirmOff) })}
            </div>
            <div style={{ font: `13px/1.6 ${sans}`, color: cream(0.75), margin: '10px 0 18px' }}>
              {t('settings.moderation_confirm_body', { setting: name(confirmOff) })}
            </div>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <button type="button" style={ghostBtn} onClick={() => setConfirmOff('')}>
                {t('action.cancel')}
              </button>
              <button type="button" onClick={() => {
                const g = confirmOff;
                setConfirmOff('');
                saveMode(g, 'off');
            }} style={{
                font: `600 10px ${mono}`, letterSpacing: '.16em', padding: '9px 16px', borderRadius: 99,
                border: `1px solid ${OFF_RED}`, background: 'rgba(224,115,92,.16)', color: OFF_RED, cursor: 'pointer',
            }}>
                {t('settings.moderation_confirm_yes')}
              </button>
            </div>
          </div>
        </div>)}
    </div>);
}
