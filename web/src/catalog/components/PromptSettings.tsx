import React, { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import type { Category } from '../types';
import { AMBER, CREAM, cream, ghostBtn, mono, primaryBtn, sans, serif } from '../ui';
interface PromptRow {
    kind: string;
    chars: number;
    compiled_chars: number;
    default_chars: number;
    overridden: boolean;
    updated_at: string | null;
    note: string;
    group: string;
    group_label: string;
    ordinal: number;
}
interface GroupRow {
    id: string;
    label: string;
    blurb: string;
    kinds: string[];
}
interface Block {
    label: string;
    chars: number;
    text: string;
    editable: boolean;
}
interface HistoryRow {
    id: number;
    action: 'save' | 'restore';
    note: string;
    created_at: string;
    chars: number;
}
interface PromptDetail {
    kind: string;
    genre: Category;
    body: string;
    default_body: string;
    overridden: boolean;
    note: string;
    updated_at: string | null;
    resolved: string;
    resolved_error: string;
    appended_chars: number;
    blocks: Block[];
    sample: {
        system: string;
        user: string;
        captured_at: string;
    } | null;
    history: HistoryRow[];
}
const label: React.CSSProperties = {
    font: `8px ${mono}`, letterSpacing: '.22em', color: cream(0.35),
};
const num = (n: number) => n.toLocaleString();
export function PromptSettings() {
    const { cat, meta, flash } = useStore();
    const [rows, setRows] = useState<PromptRow[]>([]);
    const [groups, setGroups] = useState<GroupRow[]>([]);
    const [totals, setTotals] = useState({ total_chars: 0, total_compiled_chars: 0, edited_count: 0 });
    const [open, setOpen] = useState<string | null>(null);
    const [genre, setGenre] = useState<Category>(cat);
    useEffect(() => {
        if (!genre && cat)
            setGenre(cat);
    }, [cat, genre]);
    const genres = Object.keys(meta?.categories ?? {});
    const load = () => {
        if (!genre)
            return Promise.resolve();
        const query = new URLSearchParams({ genre }).toString();
        return api.get<{
            prompts: PromptRow[];
            groups: GroupRow[];
            total_chars: number;
            total_compiled_chars: number;
            edited_count: number;
        }>(`/api/prompts?${query}`)
            .then((r) => {
            setRows(r.prompts);
            setGroups(r.groups);
            setTotals({
                total_chars: r.total_chars,
                total_compiled_chars: r.total_compiled_chars,
                edited_count: r.edited_count,
            });
        });
    };
    useEffect(() => { load().catch(() => flash(t('prompts.load_failed'))); }, [genre]);
    const restoreAll = async () => {
        if (!window.confirm(t('prompts.confirm_restore_all')))
            return;
        await api.post('/api/prompts/restore-all', { note: 'restore all' });
        await load();
        flash(t('prompts.restored_all'));
    };
    return (<div style={{ padding: '36px 48px 120px', maxWidth: 1180, margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: 12 }}>
        <div style={{ font: `500 30px ${serif}` }}>{t('prompts.title')}</div>
        <div style={{ font: `8.5px ${mono}`, letterSpacing: '.2em', color: cream(0.4) }}>
          {t('prompts.summary', { count: rows.length, chars: num(totals.total_chars), edited: totals.edited_count })}
        </div>
      </div>

      <div style={{ font: `13.5px/1.65 ${sans}`, color: cream(0.6), marginTop: 12, maxWidth: '66ch' }}>
        {t('prompts.intro')}
      </div>

      
      <div style={{ display: 'flex', gap: 10, margin: '20px 0 26px', alignItems: 'center', flexWrap: 'wrap' }}>
        <span style={label}>{t('prompts.compiled_for')}</span>
        {genres.map((id) => (<button key={id} type="button" onClick={() => setGenre(id)} style={{
                cursor: 'pointer', font: `600 9px ${mono}`, letterSpacing: '.14em',
                padding: '6px 13px', borderRadius: 99, textTransform: 'uppercase',
                color: genre === id ? '#161311' : cream(0.55),
                background: genre === id ? CREAM : 'transparent',
                border: `1px solid ${genre === id ? CREAM : cream(0.18)}`,
            }}>
            {meta?.categories[id]?.label ?? id}
          </button>))}
        <span style={{ flex: 1 }}/>
        <button type="button" onClick={restoreAll} disabled={totals.edited_count === 0} style={{ ...ghostBtn, opacity: totals.edited_count === 0 ? 0.4 : 1 }}>
          {t('prompts.restore_all')}
        </button>
      </div>

      
      <div style={{ display: 'flex', flexDirection: 'column', gap: 30 }}>
        {[...groups, { id: '', label: t('prompts.ungrouped'), blurb: '', kinds: [] }].map((g) => {
            const mine = rows.filter((r) => r.group === g.id);
            if (mine.length === 0)
                return null;
            const widest = Math.max(...rows.map((r) => r.compiled_chars || r.chars), 1);
            return (<section key={g.id || 'ungrouped'} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ font: `600 9px ${mono}`, letterSpacing: '.22em', color: AMBER,
                    textTransform: 'uppercase', borderBottom: `1px solid ${cream(0.14)}`,
                    paddingBottom: 7 }}>
                {g.label}
              </div>
              {g.blurb && (<div style={{ font: `13px/1.6 ${sans}`, color: cream(0.5), maxWidth: '72ch' }}>{g.blurb}</div>)}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 2 }}>
                {mine.map((row) => (<div key={row.kind}>
                    <div onClick={() => setOpen(open === row.kind ? null : row.kind)} style={{
                        cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 14,
                        border: `1px solid ${cream(open === row.kind ? 0.3 : 0.12)}`,
                        background: open === row.kind ? cream(0.05) : 'transparent',
                        borderRadius: 6, padding: '11px 14px',
                    }}>
                      <span style={{ font: `11px ${mono}`, color: cream(0.35), flex: '0 0 20px',
                        fontVariantNumeric: 'tabular-nums' }}>
                        {String(row.ordinal).padStart(2, '0')}
                      </span>
                      <span style={{ font: `600 12px ${mono}`, color: CREAM, flex: '0 0 186px' }}>{row.kind}</span>
                      <SizeBar body={row.chars} compiled={row.compiled_chars} widest={widest}/>
                      <span style={{ font: `11px ${mono}`, color: cream(0.5), flex: '0 0 148px',
                        textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                        {t('prompts.body_vs_sent', {
                        body: num(row.chars),
                        sent: num(row.compiled_chars || row.chars),
                    })}
                      </span>
                      {row.overridden && (<span style={{ font: `600 8px ${mono}`, letterSpacing: '.14em', color: AMBER,
                            border: `1px solid rgba(217,164,65,.45)`, borderRadius: 3, padding: '2px 7px' }}>
                          {t('prompts.modified')}
                        </span>)}
                      <span style={{ font: `9px ${mono}`, color: cream(0.35) }}>{open === row.kind ? '−' : '+'}</span>
                    </div>
                    {open === row.kind && (<PromptEditor kind={row.kind} genre={genre} onChanged={load}/>)}
                  </div>))}
              </div>
            </section>);
        })}
      </div>
    </div>);
}
function SizeBar({ body, compiled, widest }: {
    body: number;
    compiled: number;
    widest: number;
}) {
    const total = compiled || body;
    const pct = (n: number) => `${(n / widest) * 100}%`;
    return (<span style={{ flex: 1, display: 'flex', height: 9, minWidth: 60,
            background: cream(0.05), borderRadius: 2, overflow: 'hidden' }}>
      <span style={{ width: pct(Math.min(body, total)), background: cream(0.55) }}/>
      <span style={{ width: pct(Math.max(0, total - body)), background: cream(0.16) }}/>
    </span>);
}
function PromptEditor({ kind, genre, onChanged }: {
    kind: string;
    genre: Category;
    onChanged: () => Promise<void>;
}) {
    const { flash } = useStore();
    const [detail, setDetail] = useState<PromptDetail | null>(null);
    const [draft, setDraft] = useState('');
    const [tab, setTab] = useState<'edit' | 'laws' | 'resolved' | 'sample' | 'history'>('edit');
    const [busy, setBusy] = useState(false);
    const query = new URLSearchParams({ genre }).toString();
    const load = (keepDraft = false) => api.get<PromptDetail>(`/api/prompts/${kind}?${query}`)
        .then((d) => {
        setDetail(d);
        if (!keepDraft)
            setDraft(d.body);
    });
    useEffect(() => { load().catch(() => flash(t('prompts.load_failed'))); }, [kind]);
    useEffect(() => { load(true).catch(() => flash(t('prompts.load_failed'))); }, [genre]);
    if (!detail)
        return null;
    const dirty = draft !== detail.body;
    const save = async () => {
        setBusy(true);
        try {
            const d = await api.put<PromptDetail>(`/api/prompts/${kind}?${query}`, { body: draft, note: '' });
            setDetail(d);
            setDraft(d.body);
            await onChanged();
            flash(t('prompts.saved'));
        }
        catch {
            flash(t('prompts.save_failed'));
        }
        finally {
            setBusy(false);
        }
    };
    const restore = async () => {
        if (!window.confirm(t('prompts.confirm_restore', { kind })))
            return;
        setBusy(true);
        try {
            const d = await api.del<PromptDetail>(`/api/prompts/${kind}?${query}`);
            setDetail(d);
            setDraft(d.body);
            await onChanged();
            flash(t('prompts.restored'));
        }
        catch {
            flash(t('prompts.restore_failed'));
        }
        finally {
            setBusy(false);
        }
    };
    const tabs: {
        key: typeof tab;
        text: string;
    }[] = [
        { key: 'edit', text: t('prompts.tab_edit') },
        { key: 'laws', text: t('prompts.tab_laws') },
        { key: 'resolved', text: t('prompts.tab_resolved') },
        { key: 'sample', text: t('prompts.tab_sample') },
        { key: 'history', text: t('prompts.tab_history') },
    ];
    return (<div style={{ border: `1px solid ${cream(0.14)}`, borderTop: 'none', borderRadius: '0 0 6px 6px', padding: '16px 16px 18px', background: cream(0.025) }}>
      <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap' }}>
        {tabs.map((x) => (<button key={x.key} type="button" onClick={() => setTab(x.key)} style={{
                cursor: 'pointer', font: `600 9px ${mono}`, letterSpacing: '.14em',
                padding: '5px 12px', borderRadius: 99,
                color: tab === x.key ? '#161311' : cream(0.55),
                background: tab === x.key ? CREAM : 'transparent',
                border: `1px solid ${tab === x.key ? CREAM : cream(0.18)}`,
            }}>
            {x.text}
          </button>))}
        <span style={{ flex: 1 }}/>
        <span style={{ font: `9px ${mono}`, color: cream(0.4), alignSelf: 'center' }}>
          {t('prompts.appended_note', { chars: num(detail.appended_chars) })}
        </span>
      </div>

      {tab === 'edit' && (<>
          <div style={label}>{t('prompts.editable_body')}</div>
          <textarea value={draft} onChange={(e) => setDraft(e.target.value)} spellCheck={false} style={{
                width: '100%', minHeight: 340, marginTop: 6, boxSizing: 'border-box',
                background: '#131110', border: `1px solid ${cream(dirty ? 0.4 : 0.16)}`,
                borderRadius: 5, color: CREAM, font: `12px/1.6 ${mono}`, padding: 12, resize: 'vertical',
            }}/>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 12, flexWrap: 'wrap' }}>
            <button type="button" onClick={save} disabled={!dirty || busy} style={dirty && !busy ? primaryBtn : { ...ghostBtn, opacity: 0.4 }}>
              {busy ? t('prompts.saving') : t('prompts.save')}
            </button>
            <button type="button" onClick={restore} disabled={!detail.overridden || busy} style={{ ...ghostBtn, opacity: detail.overridden ? 1 : 0.4 }}>
              {t('prompts.restore')}
            </button>
            <span style={{ flex: 1 }}/>
            <span style={{ font: `9px ${mono}`, color: cream(0.4), fontVariantNumeric: 'tabular-nums' }}>
              {t('prompts.chars_vs_default', { chars: num(draft.length), def: num(detail.default_body.length) })}
            </span>
          </div>
        </>)}

      {tab === 'laws' && <LawBlocks blocks={detail.blocks}/>}

      {tab === 'resolved' && (<>
          <div style={label}>{t('prompts.resolved_label')}</div>
          {detail.resolved_error
                ? <div style={{ font: `11px ${mono}`, color: AMBER, marginTop: 8 }}>{detail.resolved_error}</div>
                : <Readonly text={detail.resolved}/>}
        </>)}

      {tab === 'sample' && (detail.sample ? (<>
            <div style={label}>{t('prompts.sample_system')}</div>
            <Readonly text={detail.sample.system} max={220}/>
            <div style={{ ...label, marginTop: 14 }}>{t('prompts.sample_user')}</div>
            <Readonly text={detail.sample.user} max={340}/>
          </>) : (<div style={{ font: `12px ${sans}`, color: cream(0.45) }}>{t('prompts.no_sample')}</div>))}

      {tab === 'history' && (detail.history.length === 0
            ? <div style={{ font: `12px ${sans}`, color: cream(0.45) }}>{t('prompts.no_history')}</div>
            : (<div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {detail.history.map((h) => (<div key={h.id} style={{ display: 'flex', gap: 14, font: `11px ${mono}`, color: cream(0.6), padding: '6px 0', borderBottom: `1px solid ${cream(0.07)}` }}>
                  <span style={{ color: h.action === 'restore' ? AMBER : cream(0.75), flex: '0 0 70px' }}>{h.action}</span>
                  <span style={{ flex: '0 0 160px' }}>{h.created_at}</span>
                  <span style={{ fontVariantNumeric: 'tabular-nums' }}>{num(h.chars)}</span>
                  <span style={{ color: cream(0.4) }}>{h.note}</span>
                </div>))}
            </div>))}
    </div>);
}
function LawBlocks({ blocks }: {
    blocks: Block[];
}) {
    const [shown, setShown] = useState<string | null>(null);
    if (blocks.length === 0) {
        return <div style={{ font: `12px ${sans}`, color: cream(0.45) }}>{t('prompts.no_blocks')}</div>;
    }
    const total = blocks.reduce((n, b) => n + b.chars, 0);
    const appended = blocks.filter((b) => !b.editable).reduce((n, b) => n + b.chars, 0);
    return (<>
      <div style={label}>
        {t('prompts.laws_note', {
            blocks: blocks.length - 1,
            chars: num(appended),
            pct: Math.round((appended / Math.max(total, 1)) * 100),
        })}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 3, marginTop: 8 }}>
        {blocks.map((b) => (<div key={b.label}>
            <div onClick={() => setShown(shown === b.label ? null : b.label)} style={{
                cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 12,
                padding: '8px 11px', borderRadius: 4,
                border: `1px solid ${cream(shown === b.label ? 0.26 : 0.1)}`,
                background: b.editable ? 'rgba(217,164,65,.07)' : cream(0.02),
            }}>
              <span style={{ font: `600 10px ${mono}`, letterSpacing: '.12em',
                color: b.editable ? AMBER : cream(0.72), flex: '0 0 168px' }}>
                {b.label}
              </span>
              <span style={{ flex: 1, display: 'flex', height: 7, background: cream(0.05),
                borderRadius: 2, overflow: 'hidden', minWidth: 50 }}>
                <span style={{ width: `${(b.chars / Math.max(total, 1)) * 100}%`,
                background: b.editable ? AMBER : cream(0.4) }}/>
              </span>
              <span style={{ font: `10.5px ${mono}`, color: cream(0.45), flex: '0 0 96px',
                textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                {t('prompts.block_size', {
                chars: num(b.chars),
                pct: Math.round((b.chars / Math.max(total, 1)) * 100),
            })}
              </span>
              <span style={{ font: `9px ${mono}`, color: cream(0.3) }}>{shown === b.label ? '−' : '+'}</span>
            </div>
            {shown === b.label && <Readonly text={b.text} max={300}/>}
          </div>))}
      </div>
    </>);
}
function Readonly({ text, max = 420 }: {
    text: string;
    max?: number;
}) {
    return (<pre style={{
            marginTop: 6, maxHeight: max, overflow: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-word',
            background: '#131110', border: `1px solid ${cream(0.12)}`, borderRadius: 5,
            color: cream(0.72), font: `11.5px/1.6 ${mono}`, padding: 12,
        }}>{text}</pre>);
}
