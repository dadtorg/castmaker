import { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import type { WriterModel } from '../types';
import { AMBER, cream, mono, pillOff } from '../ui';
import { RecipePicker } from './RecipePicker';
export function SetupPicker({ writer, recipe, inherited, locked, onPickWriter, onPickRecipe, }: {
    writer: string;
    recipe: string;
    inherited?: {
        id: string;
        from: string;
    };
    locked?: boolean;
    onPickWriter: (id: string) => void;
    onPickRecipe: (recipeId: string) => void | Promise<unknown>;
}) {
    const [models, setModels] = useState<WriterModel[]>([]);
    const [open, setOpen] = useState(false);
    useEffect(() => {
        if (!open || models.length)
            return;
        api.get<{
            items: WriterModel[];
        }>('/api/writer-models')
            .then((r) => setModels(r.items || []))
            .catch(() => setModels([]));
    }, [open, models.length]);
    const live = models.find((m) => m.production);
    const chosen = models.find((m) => m.id === writer);
    const custom = writer !== '' || recipe !== '';
    return (<div style={{ position: 'relative', flex: 'none' }}>
      <div onClick={() => !locked && setOpen((o) => !o)} title={t('scene.setup_hint')} style={{
            ...pillOff,
            borderColor: custom ? AMBER : cream(0.18),
            color: custom ? AMBER : cream(0.55),
            cursor: locked ? 'default' : 'pointer',
            opacity: locked ? 0.5 : 1,
            padding: '5px 10px',
        }}>
        ⚙{custom ? ' ●' : ''}
      </div>

      {open && (<>
          
          <div onClick={() => setOpen(false)} style={{ position: 'fixed', inset: 0, zIndex: 55 }}/>
          <div style={{
                position: 'absolute', bottom: '100%', left: 0, marginBottom: 6,
                zIndex: 60, minWidth: 280, padding: 10, borderRadius: 8,
                background: 'rgba(16,13,11,.98)', border: `1px solid ${cream(0.2)}`,
                boxShadow: '0 12px 34px rgba(0,0,0,.6)',
                display: 'flex', flexDirection: 'column', gap: 10,
            }}>
            <RecipePicker value={recipe} locked={!!locked} kind="scene" inherited={inherited} maxWidth={210} title={t('scene.applies_every_shot')} onPick={onPickRecipe}/>

            <div style={{ borderTop: `1px solid ${cream(0.12)}`, paddingTop: 8 }}>
              <div style={{ font: `8px ${mono}`, letterSpacing: '.2em', color: cream(0.35), marginBottom: 4 }}>
                {t('scene.writer_label')}
              </div>
              <Row label={`${t('scene.writer_default')}${live ? ` · ${live.model.split('/').pop()}` : ''}`} on={!writer} onPick={() => { onPickWriter(''); setOpen(false); }}/>
              {models.filter((m) => !m.production).map((m) => (<Row key={m.id} label={m.model.split('/').pop() || m.id} why={m.runnable ? '' : m.why} on={m.id === writer} onPick={() => {
                    if (m.runnable) {
                        onPickWriter(m.id);
                        setOpen(false);
                    }
                }}/>))}
              {models.length === 0 && (<div style={{ font: `9px ${mono}`, color: cream(0.5), padding: '8px 10px' }}>
                  {t('scene.writer_none')}
                </div>)}
              
              {writer !== '' && models.length > 0 && !chosen && (<Row label={writer} on onPick={() => undefined}/>)}
            </div>
          </div>
        </>)}
    </div>);
}
function Row({ label, on, why, onPick, }: {
    label: string;
    on: boolean;
    why?: string;
    onPick: () => void;
}) {
    return (<div onClick={why ? undefined : onPick} style={{
            cursor: why ? 'default' : 'pointer', padding: '7px 10px', borderRadius: 5,
            font: `9.5px ${mono}`, letterSpacing: '.06em',
            color: why ? cream(0.3) : on ? '#161311' : cream(0.8),
            background: on ? '#EFE7DB' : 'transparent',
        }}>
      {on ? '✓ ' : ''}{label}
      {why && <div style={{ font: `8px ${mono}`, marginTop: 3 }}>{why}</div>}
    </div>);
}
