import React, { useEffect, useState } from 'react';
import { t } from '../i18n';
import { AMBER, CREAM, cream, ghostBtn, mono, sans } from '../ui';
import { BackupSection, StalePlatesSection } from '../ops-panels';
import {
    compactCatalog, fetchDataReport, fetchHealth, fetchPerf, fetchPurgeCards, fetchPurgePlan, pruneJobs,
    pruneOrphans, runPurge, shrinkProvenance,
} from '../dataTab';
import type { DataReport, HealthReport, PerfReport, PurgeCard, PurgeChoice, PurgePlan, PurgeResult, PurgeScope } from '../dataTab';
import type { Vocab } from '../types';

const OK = '#5FBFA0';
const BAD = '#E0857B';
const label: React.CSSProperties = { font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) };
const note: React.CSSProperties = { font: `13px/1.6 ${sans}`, color: cream(0.62), maxWidth: '72ch' };
const num = (n: number | null | undefined) => (n ?? 0).toLocaleString();
const mb = (b: number | null | undefined) => {
    const v = b ?? 0;
    return v >= 1e9 ? `${(v / 1e9).toFixed(2)} GB` : `${(v / 1e6).toFixed(1)} MB`;
};
const ms = (v: number) => (v < 10 ? `${v.toFixed(2)} ms` : `${Math.round(v).toLocaleString()} ms`);
const dur = (v: number) => {
    if (!v)
        return '—';
    if (v < 1000)
        return `${Math.round(v)} ms`;
    if (v < 60000)
        return `${(v / 1000).toFixed(1)} s`;
    return t('data.dur_min', { n: (v / 60000).toFixed(1) });
};
const SCOPES: PurgeScope[] = ['bin', 'card', 'before', 'rerolls', 'pack'];

interface Words {
    noun: string;
    NOUN: string;
    nouns: string;
    wardrobe: string;
    WARDROBE: string;
    theme: string;
}

function themeWords(vocab: Vocab | null, cat: string): Words {
    const noun = vocab?.noun || cat;
    const wardrobe = vocab?.wardrobe_label || '';
    return {
        noun, NOUN: noun.toUpperCase(), nouns: vocab?.noun_plural || noun,
        wardrobe: wardrobe.toLowerCase(), WARDROBE: wardrobe.toUpperCase(), theme: vocab?.label || cat,
    };
}

type Phrase = (w: Words) => string;
const SCOPE_LABEL: Record<PurgeScope, Phrase> = {
    bin: () => t('data.scope_bin'),
    card: (w) => t('data.scope_card', { noun: w.NOUN }),
    before: () => t('data.scope_before'),
    rerolls: () => t('data.scope_rerolls'),
    pack: () => t('data.scope_pack'),
};
const SCOPE_HELP: Record<PurgeScope, Phrase> = {
    bin: (w) => t('data.scope_bin_help', { nouns: w.nouns, wardrobe: w.wardrobe }),
    card: (w) => t('data.scope_card_help', { noun: w.noun, wardrobe: w.wardrobe }),
    before: (w) => t('data.scope_before_help', { nouns: w.nouns, wardrobe: w.wardrobe }),
    rerolls: () => t('data.scope_rerolls_help'),
    pack: (w) => t('data.scope_pack_help', { nouns: w.nouns, wardrobe: w.wardrobe }),
};
const STEP_LABEL: Record<string, Phrase> = {
    card_write: (w) => t('data.step_card_write', { noun: w.noun }),
    card_prompt: (w) => t('data.step_card_prompt', { noun: w.noun }),
    card_looks: (w) => t('data.step_card_looks', { noun: w.noun, wardrobe: w.wardrobe }),
    outfit_write: (w) => t('data.step_outfit_write', { wardrobe: w.WARDROBE }),
    outfit_prompt: (w) => t('data.step_outfit_prompt', { wardrobe: w.WARDROBE }),
    scene_plan: () => t('data.step_scene_plan'),
    scene_direction: () => t('data.step_scene_direction'),
    image_write: () => t('data.step_image_write'),
    image_render: () => t('data.step_image_render'),
    portrait_render: (w) => t('data.step_portrait_render', { noun: w.noun }),
    outfit_render: (w) => t('data.step_outfit_render', { wardrobe: w.WARDROBE }),
};
const sets = (numbers: number[]) => numbers.map((n) => `#${n}`).join(', ');
const BLOCK: Record<string, (b: PurgePlan['blocked'][number], w: Words) => string> = {
    schema: () => t('data.block_schema'),
    busy: (b) => t('data.block_busy', { n: b.n ?? 0 }),
    starred: () => t('data.block_starred'),
    shared: (b) => t('data.block_shared', { n: b.n ?? 0, sets: sets(b.sets ?? []) }),
    house: (_b, w) => t('data.block_house', { noun: w.noun }),
};
const HELD: Record<string, (h: PurgePlan['held'][number]) => string> = {
    in_use: (h) => (h.more ? t('data.held_in_use_more', { sets: sets(h.sets), more: h.more }) : t('data.held_in_use', { sets: sets(h.sets) })),
    house: () => t('data.held_house'),
    working: () => t('data.held_working'),
};

export function DataPanel({ cat, vocab }: {
    cat: string;
    vocab: Vocab | null;
}) {
    const [d, setD] = useState<DataReport | null>(null);
    const [failed, setFailed] = useState(false);
    const load = () => {
        setFailed(false);
        fetchDataReport().then(setD).catch(() => setFailed(true));
    };
    useEffect(load, []);
    if (!d) {
        return <div style={{ font: `italic 14px ${sans}`, color: failed ? BAD : cream(0.4) }}>
        {failed ? t('ops.data.unavailable') : t('settings.loading')}
      </div>;
    }
    const w = themeWords(vocab, cat);
    return (<div style={{ display: 'flex', flexDirection: 'column', gap: 30, maxWidth: 940 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 12 }}>
        <Stat k={t('data.db_size')} v={mb(d.database.bytes)}/>
        <Stat k={t('data.wal_size')} v={mb(d.database.wal_bytes)}/>
        <Stat k={t('data.frames')} v={num(d.frames.rows)}/>
        <Stat k={t('data.frames_bytes')} v={mb(d.frames.bytes)}/>
      </div>

      {d.frames.missing_on_this_machine > 0 && (<div style={{ font: `11.5px ${mono}`, color: cream(0.5) }}>
          {t('data.missing_here', { n: num(d.frames.missing_on_this_machine) })}
        </div>)}

      <Purge cat={cat} w={w} onDone={load}/>
      <Upkeep d={d} onDone={load}/>
      <StalePlatesSection/>
      <BackupSection/>
      <Speed cat={cat} w={w}/>
      <Tables tables={d.database.tables}/>
    </div>);
}

function Purge({ cat, w, onDone }: {
    cat: string;
    w: Words;
    onDone: () => void;
}) {
    const [scope, setScope] = useState<PurgeScope>('bin');
    const [before, setBefore] = useState('');
    const [cardId, setCardId] = useState('');
    const [withCards, setWithCards] = useState(false);
    const [includeStarred, setIncludeStarred] = useState(false);
    const [cards, setCards] = useState<PurgeCard[]>([]);
    const [plan, setPlan] = useState<PurgePlan | null>(null);
    const [done, setDone] = useState<PurgeResult | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    useEffect(() => {
        if (scope !== 'card')
            return;
        fetchPurgeCards(cat).then((r) => setCards(r.cards || [])).catch(() => setCards([]));
    }, [scope, cat, done]);
    useEffect(() => {
        setPlan(null);
        setError('');
    }, [scope, before, cardId, withCards, includeStarred, cat]);
    const choice = (): PurgeChoice => ({ category: cat, scope, before, cardId, withCards, includeStarred });
    const preview = async () => {
        setBusy(true);
        setError('');
        setDone(null);
        try {
            setPlan(await fetchPurgePlan(choice()));
        }
        catch (e) {
            setError((e as Error)?.message || t('ops.data.unavailable'));
        }
        finally {
            setBusy(false);
        }
    };
    const remove = async () => {
        if (!plan)
            return;
        const c = plan.counts;
        if (scope === 'pack' || plan.covers_pack) {
            const typed = (window.prompt(t('data.purge_type_pack', { theme: w.theme })) || '').trim().toLowerCase();
            if (typed !== w.theme.toLowerCase() && typed !== cat.toLowerCase())
                return;
        }
        else if (!window.confirm(t('data.purge_confirm', {
            scenes: num(c.scenes), cards: num(c.cards), outfits: num(c.outfits), frames: num(c.frames),
            size: mb(plan.frame_bytes), nouns: w.nouns, wardrobe: w.wardrobe,
        })))
            return;
        setBusy(true);
        setError('');
        try {
            const result = await runPurge(choice(), plan.token);
            setDone(result);
            setPlan(null);
            onDone();
        }
        catch (e) {
            setError((e as Error)?.message || '');
        }
        finally {
            setBusy(false);
        }
    };
    const c = plan?.counts;
    return (<section style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={label}>{t('data.purge_title', { theme: w.theme })}</div>
      <div style={note}>{t('data.purge_intro')}</div>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {SCOPES.map((s) => (<button key={s} type="button" onClick={() => setScope(s)} style={chip(scope === s)}>
            {SCOPE_LABEL[s](w)}
          </button>))}
      </div>
      <div style={note}>{SCOPE_HELP[scope](w)}</div>

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center' }}>
        {(scope === 'bin' || scope === 'before') && (<label style={field}>
            <span style={label}>{scope === 'bin' ? t('data.deleted_before') : t('data.made_before')}</span>
            <input type="date" value={before} onChange={(e) => setBefore(e.target.value)} style={input}/>
          </label>)}
        {scope === 'card' && (<label style={field}>
            <span style={label}>{t('data.which_card', { noun: w.NOUN })}</span>
            <select value={cardId} onChange={(e) => setCardId(e.target.value)} style={input}>
              <option value="">—</option>
              {cards.map((x) => (<option key={x.id} value={x.id}>
                  {t('data.card_option', { name: x.name || x.id, scenes: x.scenes, outfits: x.outfits, wardrobe: w.wardrobe })}
                  {x.archived ? ` · ${t('data.deleted')}` : ''}
                </option>))}
            </select>
          </label>)}
        {scope === 'before' && (<Tick on={withCards} set={setWithCards} text={t('data.with_cards', { nouns: w.nouns, wardrobe: w.wardrobe })}/>)}
        {scope !== 'rerolls' && (<Tick on={includeStarred} set={setIncludeStarred} text={t('data.include_starred')}/>)}
        <button type="button" disabled={busy || (scope === 'card' && !cardId) || (scope === 'before' && !before)} onClick={preview} style={ghostBtn}>
          {busy && !plan ? t('data.working') : t('data.preview')}
        </button>
      </div>

      {plan && c && (<div style={box(plan.blocked.length ? AMBER : cream(0.2))}>
          {plan.empty ? (<div style={note}>{t('data.purge_nothing')}</div>) : (<div style={{ font: `13.5px/1.6 ${sans}`, color: CREAM }}>
              {t('data.purge_would', {
                    scenes: num(c.scenes), images: num(c.images), frames: num(c.frames), size: mb(plan.frame_bytes),
                    cards: num(c.cards), outfits: num(c.outfits), nouns: w.nouns, wardrobe: w.wardrobe,
                })}
            </div>)}
          {plan.held.length > 0 && (<div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
              <div style={note}>{t('data.purge_held', { n: plan.held.length })}</div>
              {plan.held.slice(0, 12).map((h) => (<div key={`${h.kind}:${h.id}`} style={{ font: `11.5px ${mono}`, color: cream(0.5) }}>
                  {h.name || h.id} · {(HELD[h.why] || (() => h.why))(h)}
                </div>))}
            </div>)}
          {(plan.starred.frames + plan.starred.scenes) > 0 && (<div style={note}>
              {t('data.purge_starred', { frames: plan.starred.frames, scenes: plan.starred.scenes })}
            </div>)}
          {plan.blocked.map((b) => (<div key={b.code} style={{ font: `12px ${mono}`, color: AMBER }}>
              {(BLOCK[b.code] || (() => b.code))(b, w)}
            </div>))}
          {!plan.empty && plan.blocked.length === 0 && (<div>
              <button type="button" disabled={busy} onClick={remove} style={dangerBtn}>
                {busy ? t('data.working') : t('data.remove_for_good')}
              </button>
            </div>)}
        </div>)}
      {done && (<div style={{ font: `12px ${mono}`, color: OK }}>
          {t('data.purged', {
                scenes: num(done.removed.scenes), cards: num(done.removed.cards), frames: num(done.removed.frames),
                files: num(done.files_removed), size: mb(done.bytes_freed), nouns: w.nouns,
            })}
        </div>)}
      {error && <div style={{ font: `12px ${mono}`, color: BAD }}>{error}</div>}
    </section>);
}

function Upkeep({ d, onDone }: {
    d: DataReport;
    onDone: () => void;
}) {
    const [busy, setBusy] = useState('');
    const [msg, setMsg] = useState<Record<string, string>>({});
    const [health, setHealth] = useState<HealthReport | null>(null);
    const prune = d.prune;
    const jobs = prune.categories.find((x) => x.id === 'jobs')?.count ?? 0;
    const shrink = d.shrink;
    const act = async (key: string, run: () => Promise<string>) => {
        setBusy(key);
        setMsg((m) => ({ ...m, [key]: '' }));
        try {
            const text = await run();
            setMsg((m) => ({ ...m, [key]: text }));
            onDone();
        }
        catch (e) {
            setMsg((m) => ({ ...m, [key]: (e as Error)?.message || t('ops.data.unavailable') }));
        }
        finally {
            setBusy('');
        }
    };
    const retireJobs = () => act('jobs', async () => {
        if (!window.confirm(t('data.jobs_confirm', { n: num(jobs) })))
            return '';
        const r = await pruneJobs(jobs, prune.keep_days);
        return r.refused || t('data.jobs_done', { n: num(r.removed) });
    });
    const orphans = (files: boolean) => act('orphans', async () => {
        const n = prune.orphan_removable;
        const ask = files ? t('data.confirm_files', { n, size: mb(prune.orphan_bytes) }) : t('data.confirm_rows', { n });
        if (!window.confirm(ask))
            return '';
        const r = await pruneOrphans(n, files);
        return r.refused || t('data.pruned', { rows: r.removed_rows ?? 0, files: r.removed_files ?? 0, size: mb(r.bytes_freed) });
    });
    const shrinkIt = () => act('shrink', async () => {
        if (!shrink || !window.confirm(t('data.shrink_confirm', { n: num(shrink.rows) })))
            return '';
        const r = await shrinkProvenance();
        if (!r.compact)
            return `${t('data.shrink_rows_done', { n: num(r.compacted), kept: num(r.kept_full) })} ${r.compact_refused}`;
        return t('data.shrink_done', {
            n: num(r.compacted), before: mb(r.compact.bytes_before), after: mb(r.compact.bytes_after), kept: num(r.kept_full),
        });
    });
    const compact = () => act('compact', async () => {
        const r = await compactCatalog();
        return t('data.compact_done', { before: mb(r.bytes_before), after: mb(r.bytes_after), took: dur(r.ms) });
    });
    const check = () => act('check', async () => {
        setHealth(await fetchHealth());
        return '';
    });
    return (<section style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={label}>{t('data.upkeep_title')}</div>

      <Row title={t('data.jobs_title')} text={t('data.jobs_text', { n: num(jobs) })} msg={msg.jobs}>
        <button type="button" disabled={!!busy || !jobs} onClick={retireJobs} style={ghostBtn}>
          {busy === 'jobs' ? t('data.working') : t('data.jobs_button')}
        </button>
      </Row>

      <Row title={t('data.orphans_title')} text={t('data.orphans_text', { n: num(prune.orphan_removable), size: mb(prune.orphan_bytes), kept: num(prune.orphan_starred_kept) })} msg={msg.orphans}>
        <button type="button" disabled={!!busy || !prune.orphan_removable} onClick={() => orphans(false)} style={ghostBtn}>
          {t('data.prune_rows_only')}
        </button>
        <button type="button" disabled={!!busy || !prune.orphan_removable} onClick={() => orphans(true)} style={ghostBtn}>
          {t('data.prune_with_files', { size: mb(prune.orphan_bytes) })}
        </button>
      </Row>

      {shrink && (<Row title={t('data.shrink_title')} text={shrink.rows ? t('data.shrink_text', { n: num(shrink.rows), size: mb(shrink.bytes) }) : t('data.shrink_none')} msg={msg.shrink}>
          <button type="button" disabled={!!busy || !shrink.rows} onClick={shrinkIt} style={ghostBtn}>
            {busy === 'shrink' ? t('data.working') : t('data.shrink_button')}
          </button>
        </Row>)}

      <Row title={t('data.health_title')} text={t('data.health_text')} msg={msg.compact || msg.check}>
        <button type="button" disabled={!!busy} onClick={check} style={ghostBtn}>
          {busy === 'check' ? t('data.working') : t('data.check_button')}
        </button>
        <button type="button" disabled={!!busy} onClick={compact} style={ghostBtn}>
          {busy === 'compact' ? t('data.working') : t('data.compact_button')}
        </button>
      </Row>
      {health && (<div style={box(health.ok ? 'rgba(95,191,160,.45)' : 'rgba(224,133,123,.5)')}>
          <div style={{ font: `13px ${mono}`, color: health.ok ? OK : BAD }}>
            {health.ok ? t('data.health_ok') : t('data.health_bad')}
          </div>
          {!health.ok && health.integrity.filter((x) => x !== 'ok').slice(0, 6).map((x) => (<div key={x} style={{ font: `11.5px ${mono}`, color: cream(0.55) }}>{x}</div>))}
          <div style={note}>
            {t('data.health_detail', {
                links: num(health.broken_links.length), free: mb(health.free_bytes), wal: mb(health.wal_bytes),
                missing: num(health.frames_missing), loose: num(health.files_without_row),
                loose_size: mb(health.files_without_row_bytes), took: dur(health.ms),
            })}
          </div>
        </div>)}
    </section>);
}

function Speed({ cat, w }: {
    cat: string;
    w: Words;
}) {
    const [hours, setHours] = useState(24);
    const [p, setP] = useState<PerfReport | null>(null);
    const [failed, setFailed] = useState(false);
    const [all, setAll] = useState(false);
    const load = () => {
        setFailed(false);
        fetchPerf(hours, cat).then(setP).catch(() => {
            setP(null);
            setFailed(true);
        });
    };
    useEffect(load, [hours, cat]);
    const dbr = p?.db;
    const since = dbr?.since ? new Date(dbr.since * 1000).toLocaleString() : '—';
    const cap = all ? 200 : 10;
    return (<section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={label}>{t('data.speed_title')}</div>
        {[24, 168].map((h) => (<button key={h} type="button" onClick={() => setHours(h)} style={chip(hours === h)}>
            {h === 24 ? t('data.last_day') : t('data.last_week')}
          </button>))}
        <button type="button" onClick={load} style={ghostBtn}>{t('data.refresh')}</button>
      </div>
      {failed && <div style={note}>{t('ops.data.unavailable')}</div>}
      {dbr && (<>
          <div style={{ font: `12.5px ${mono}`, color: cream(0.7) }}>
            {t('data.db_summary', {
                n: num(dbr.statements), since, p50: ms(dbr.p50_ms), p95: ms(dbr.p95_ms),
                slow: num(dbr.slow), slow_ms: ms(dbr.slow_ms),
            })}
          </div>
          <Table title={t('data.db_by_page')} head={[t('data.col_page'), t('data.col_calls'), t('data.col_total'), t('data.col_slow'), t('data.col_worst')]} rows={(dbr.origins ?? []).slice(0, cap).map((o) => [o.origin, num(o.calls), ms(o.total_ms), ms(o.p95_ms), ms(o.max_ms)])}/>
          <Table title={t('data.db_by_query')} head={[t('data.col_query'), t('data.col_calls'), t('data.col_typical'), t('data.col_slow'), t('data.col_worst'), t('data.col_total')]} rows={(dbr.shapes ?? []).slice(0, cap).map((s) => [
                <span key="q" title={s.sql} style={{ wordBreak: 'break-all' }}>{s.sql.slice(0, 110)}</span>,
                num(s.calls), ms(s.p50_ms), ms(s.p95_ms), ms(s.max_ms), ms(s.total_ms),
            ])}/>
        </>)}
      {p?.steps && (<Table title={t('data.steps_title', { theme: w.theme })} head={[t('data.col_step'), t('data.col_jobs'), t('data.col_failed'), t('data.col_wait'), t('data.col_typical'), t('data.col_slow'), t('data.col_worst')]} rows={(p.steps.steps ?? []).map((s) => [
                STEP_LABEL[s.kind] ? STEP_LABEL[s.kind]!(w) : s.kind.replace(/_/g, ' '),
                num(s.jobs), num(s.failed), dur(s.wait_p50_ms), dur(s.run_p50_ms), dur(s.run_p95_ms), dur(s.run_max_ms),
            ])} empty={t('data.steps_none')}/>)}
      {p?.writer && (<Table title={t('data.writer_title')} head={[t('data.col_model'), t('data.col_calls'), t('data.col_failed'), t('data.col_typical'), t('data.col_slow'), t('data.col_tokens'), t('data.col_cached')]} rows={(p.writer.models ?? []).map((m) => [
                m.model, num(m.calls), num(m.failed), dur(m.p50_ms), dur(m.p95_ms),
                `${num(m.prompt_tokens_avg)} / ${num(m.completion_tokens_avg)}`, `${Math.round(m.cached_share * 100)}%`,
            ])} empty={t('data.writer_none')}/>)}
      {dbr && ((dbr.origins ?? []).length > 10 || (dbr.shapes ?? []).length > 10) && (<div>
          <button type="button" onClick={() => setAll(!all)} style={ghostBtn}>
            {all ? t('data.show_less') : t('data.show_all')}
          </button>
        </div>)}
    </section>);
}

function Tables({ tables }: {
    tables: {
        table: string;
        rows: number;
    }[];
}) {
    const [open, setOpen] = useState(false);
    return (<section>
      <button type="button" onClick={() => setOpen(!open)} style={ghostBtn}>
        {open ? t('data.hide_tables') : t('data.show_tables')}
      </button>
      {open && (<div style={{ marginTop: 12 }}>
          <Table head={[t('data.col_table'), t('data.col_rows')]} rows={tables.map((tb) => [tb.table, num(tb.rows)])}/>
        </div>)}
    </section>);
}

type Cell = React.ReactNode;

function Table({ title, head, rows, empty }: {
    title?: string;
    head: string[];
    rows: Cell[][];
    empty?: string;
}) {
    return (<div>
      {title && <div style={{ ...label, marginBottom: 8 }}>{title}</div>}
      {rows.length === 0 && empty ? <div style={note}>{empty}</div> : (<div style={{ overflowX: 'auto' }}>
          <table style={{ borderCollapse: 'collapse', width: '100%', font: `12.5px ${mono}` }}>
            <thead>
              <tr>
                {head.map((h, i) => (<th key={h} style={{
                textAlign: i ? 'right' : 'left', font: `600 10px ${mono}`, letterSpacing: '.16em',
                color: cream(0.4), padding: '0 12px 8px 0', borderBottom: `1px solid ${cream(0.16)}`,
            }}>{h}</th>))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, n) => (<tr key={n}>
                  {r.map((cell, i) => (<td key={i} style={{
                    color: i ? CREAM : cream(0.72), textAlign: i ? 'right' : 'left',
                    fontVariantNumeric: 'tabular-nums', padding: '7px 12px 7px 0',
                    borderBottom: `1px solid ${cream(0.06)}`, verticalAlign: 'top',
                }}>{cell}</td>))}
                </tr>))}
            </tbody>
          </table>
        </div>)}
    </div>);
}

function Row({ title, text, msg, children }: {
    title: string;
    text: string;
    msg?: string;
    children: React.ReactNode;
}) {
    return (<div style={{
            border: `1px solid ${cream(0.12)}`, borderRadius: 7, padding: '12px 15px',
            display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap',
        }}>
      <div style={{ flex: 1, minWidth: 260 }}>
        <div style={{ font: `600 11px ${mono}`, letterSpacing: '.14em', color: CREAM }}>{title}</div>
        <div style={{ ...note, marginTop: 4 }}>{text}</div>
        {msg && <div style={{ font: `11.5px ${mono}`, color: OK, marginTop: 6 }}>{msg}</div>}
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{children}</div>
    </div>);
}

function Tick({ on, set, text }: {
    on: boolean;
    set: (v: boolean) => void;
    text: string;
}) {
    return (<label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer', font: `13px ${sans}`, color: cream(0.75) }}>
      <input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)}/>
      {text}
    </label>);
}

function Stat({ k, v }: {
    k: string;
    v: React.ReactNode;
}) {
    return (<div style={{ border: `1px solid ${cream(0.12)}`, borderRadius: 6, padding: '11px 13px' }}>
      <div style={label}>{k}</div>
      <div style={{ font: `600 27px ${mono}`, color: CREAM, marginTop: 8, fontVariantNumeric: 'tabular-nums', wordBreak: 'break-all' }}>{v}</div>
    </div>);
}

const chip = (on: boolean): React.CSSProperties => ({
    cursor: 'pointer', font: `600 10.5px ${mono}`, letterSpacing: '.14em', padding: '8px 15px', borderRadius: 99,
    color: on ? '#161311' : cream(0.6), background: on ? CREAM : 'transparent',
    border: `1px solid ${on ? CREAM : cream(0.16)}`,
});
const box = (edge: string): React.CSSProperties => ({
    border: `1px solid ${edge}`, borderRadius: 7, padding: '13px 16px',
    display: 'flex', flexDirection: 'column', gap: 10,
});
const field: React.CSSProperties = { display: 'flex', flexDirection: 'column', gap: 6 };
const input: React.CSSProperties = {
    font: `13px ${mono}`, color: CREAM, background: 'transparent', border: `1px solid ${cream(0.2)}`,
    borderRadius: 6, padding: '7px 10px', colorScheme: 'dark',
};
const dangerBtn: React.CSSProperties = {
    ...ghostBtn, borderColor: 'rgba(224,133,123,.6)', color: BAD, font: `600 11px ${mono}`,
    letterSpacing: '.16em', padding: '10px 18px',
};
