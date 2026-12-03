import React, { useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore, type AttributeRequest } from '../store';
import { useEscapeLayer } from '../escapeLayers';
import type { AttributeSchema, AttributeValues, AttributeValue, PackageEntity } from '../types';
import { cream, mono, primaryBtn } from '../ui';
export function AttributeFields({ schema = {}, values = {}, onChange }: {
    schema?: AttributeSchema;
    values?: AttributeValues;
    onChange: (values: Record<string, AttributeValue>) => void;
}) {
    const fields = Object.entries(schema).sort((a, b) => (a[1].order ?? 0) - (b[1].order ?? 0));
    const set = (key: string, value: AttributeValue | undefined) => {
        const next = { ...values };
        if (value === undefined)
            delete next[key];
        else
            next[key] = value;
        onChange(next);
    };
    const style: React.CSSProperties = { width: '100%', padding: '7px 9px', color: cream(.9),
        background: '#161311', border: `1px solid ${cream(.2)}`, borderRadius: 5, boxSizing: 'border-box' };
    return <>{fields.map(([key, field]) => {
            const value = values[key] ?? field.default;
            return <label key={key} style={{ display: 'block', margin: '10px 0', font: `10px ${mono}`, color: cream(.65) }}>
      {field.label}{field.required ? ' *' : ''}
      {field.type === 'boolean'
                    ? <input type="checkbox" checked={values[key] === true} onChange={e => set(key, e.target.checked)}/>
                    : field.enum && field.type === 'string'
                        ? <select style={style} value={String(value ?? '')} onChange={e => set(key, e.target.value || undefined)}>
              <option value="">—</option>
              {field.enum.map(option => <option key={option} value={option}>{option}</option>)}
              {value != null && !field.enum.includes(String(value)) && <option value={String(value)}>{String(value)}</option>}
            </select>
                        : <input key={`${key}:${JSON.stringify(value)}`} style={style} type={field.type === 'integer' || field.type === 'number' ? 'number' : 'text'} step={field.type === 'integer' ? 1 : 'any'} min={field.minimum} max={field.maximum} maxLength={field.max_length} defaultValue={Array.isArray(value) ? value.join(', ') : String(value ?? '')} onBlur={e => {
                                const text = e.target.value;
                                const next = text === '' ? undefined : field.type.endsWith('[]')
                                    ? text.split(',').map(item => item.trim()).filter(Boolean)
                                    : field.type === 'integer' || field.type === 'number' ? Number(text) : text;
                                if (JSON.stringify(next) !== JSON.stringify(value))
                                    set(key, next);
                            }}/>}
    </label>;
        })}</>;
}
export function EntityAttributes({ entity, kind, onSave, onAdopt, omit = [] }: {
    entity: PackageEntity & {
        id: string;
        rev: number;
    };
    kind: 'card' | 'outfit' | 'scene';
    onSave: (fields: Record<string, unknown>) => unknown;
    onAdopt: (entity: any) => unknown;
    omit?: string[];
}) {
    const { vocab, action } = useStore();
    const [reviewing, setReviewing] = useState(false);
    const [draft, setDraft] = useState<Record<string, AttributeValue>>({});
    const active = vocab?.attributes?.[kind] ?? {};
    const collection = { card: 'cards', outfit: 'outfits', scene: 'scenes' }[kind];
    const changed = entity.package_status?.compatible === false;
    return <div>
    <AttributeFields schema={Object.fromEntries(Object.entries(entity.attribute_schema ?? active)
            .filter(([key]) => !omit.includes(key)))} values={entity.attributes} onChange={attributes => onSave({ attributes: { ...(entity.attributes ?? {}), ...attributes } })}/>
    {changed && <div style={{ color: cream(.65), font: `11px ${mono}`, padding: '10px 0' }}>
      {t('package.updated')}
      {!reviewing && <button style={{ ...primaryBtn, marginTop: 8 }} onClick={() => {
                    setDraft({ ...entity.attributes });
                    setReviewing(true);
                }}>{t('package.review')}</button>}
      {reviewing && <>
        <AttributeFields schema={active} values={draft} onChange={setDraft}/>
        {Object.keys(draft).filter(key => !active[key]).map(key => <div key={key}>
          {key}: {JSON.stringify(draft[key])}{' '}
          <button onClick={() => setDraft(prev => { const next = { ...prev }; delete next[key]; return next; })}>{t('package.remove_retired')}</button>
        </div>)}
        <button style={primaryBtn} onClick={async () => {
                    const result = await action(() => api.post(`/api/${collection}/${entity.id}/adopt-package`, {
                        base_rev: entity.rev, attributes: draft,
                    }));
                    if (result) {
                        onAdopt(result);
                        setReviewing(false);
                    }
                }}>{t('package.adopt')}</button>
      </>}
    </div>}
  </div>;
}
export function AttributeCreateDialog({ request }: {
    request: AttributeRequest;
}) {
    const [values, setValues] = useState<AttributeValues>(() => {
        const seed: AttributeValues = {};
        for (const [key, field] of Object.entries(request.schema)) {
            if (field.type === 'boolean' && field.default === true)
                seed[key] = true;
        }
        return seed;
    });
    const close = () => request.resolve(null);
    useEscapeLayer(true, close);
    const complete = Object.entries(request.schema).every(([key, field]) => !field.required || (values[key] ?? field.default) !== undefined);
    return <div role="dialog" aria-modal="true" aria-label={request.title} style={{ position: 'fixed', inset: 0, zIndex: 100, background: 'rgba(0,0,0,.65)',
            display: 'grid', placeItems: 'center' }}>
    <div style={{ background: '#1D1916', width: 'min(440px, 90vw)', padding: 24, borderRadius: 10 }}>
      <div style={{ font: `13px ${mono}`, color: cream(.8) }}>{request.title}</div>
      <AttributeFields schema={request.schema} values={values} onChange={setValues}/>
      <button onClick={close}>{t('action.cancel')}</button>{' '}
      <button disabled={!complete} style={primaryBtn} onClick={() => request.resolve(values)}>{t('action.create')}</button>
    </div>
  </div>;
}
