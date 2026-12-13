import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ApiError, mediaUrl } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { useEscapeLayer } from '../escapeLayers';
import { AMBER, CREAM, INK, cream, fieldInput, ghostBtn, mono, primaryBtn, sans, serif } from '../ui';
import { MATRIX_MAX, SITE, applyChange, changeOf, changeSummary, columnStats, isEmpty, matrixOf, parseValues, settingDefault, settingId, settingName, shortName, timeLine, withSetting, workshopApi, type Cell, type CellRef, type Change, type Column, type Files, type FileRow, type Grid, type GridRow, type MatrixAxis, type MatrixSetting, type Refusal, type SetOption, type Stack, type GridKind, type MintedRecipe, type OfficialRecipe, type RememberedColumn, type Subject } from '../workshop';
import { Frame } from './plate';
import { OPEN_POD_LORAS } from './PodLoras';
const STAR = '#E0B25B';
const smallBtn: React.CSSProperties = { ...ghostBtn, padding: '5px 11px', font: `600 8.5px ${mono}` };
const BAD = '#E0857B';
const OK = '#5FBFA0';
const rowLabel = (row: GridRow) => row.label || t('workshop.img', { n: String(row.position + 1).padStart(2, '0') });
export async function deleteGrid(grid: {
    id: string;
    title: string;
}): Promise<boolean> {
    if (!window.confirm(t('workshop.delete_grid_confirm', { title: grid.title })))
        return false;
    await workshopApi.archiveGrid(grid.id);
    return true;
}
export function WorkshopGrid({ gridId, onBack, onOpen }: {
    gridId: string;
    onBack: () => void;
    onOpen?: (id: string) => void;
}) {
    const { flash } = useStore();
    const [grid, setGrid] = useState<Grid | null>(null);
    const [files, setFiles] = useState<Files | null>(null);
    const [editing, setEditing] = useState<{
        column: Column | null;
        copy?: boolean;
    } | null>(null);
    const [minting, setMinting] = useState<Column | null>(null);
    const [matrixing, setMatrixing] = useState(false);
    const [historyOpen, setHistoryOpen] = useState(false);
    const [duplicating, setDuplicating] = useState(false);
    const [more, setMore] = useState(false);
    const [hover, setHover] = useState<{
        ref: CellRef;
        x: number;
        src: string | null;
    } | null>(null);
    const [viewing, setViewing] = useState<{
        row: number;
        col: number;
    } | null>(null);
    const [busy, setBusy] = useState(false);
    const [adding, setAdding] = useState<string | null>(null);
    const [refused, setRefused] = useState<Refusal[]>([]);
    const [width, setWidth] = useState(1000);
    const boxRef = useRef<HTMLDivElement | null>(null);
    const backRef = useRef(onBack);
    backRef.current = onBack;
    const load = useCallback(async () => {
        try {
            setGrid(await workshopApi.grid(gridId));
        }
        catch (e) {
            if (e instanceof ApiError && e.status === 404)
                backRef.current();
            else
                flash(String((e as Error)?.message ?? e));
        }
    }, [gridId, flash]);
    const loadFiles = useCallback(async (genre: string) => {
        try {
            setFiles(await workshopApi.files(genre));
        }
        catch {
            setFiles(null);
        }
    }, []);
    useEffect(() => { void load(); }, [load]);
    useEffect(() => {
        if (grid?.genre)
            void loadFiles(grid.genre);
    }, [grid?.genre, loadFiles]);
    const waiting = grid?.cells.some((c) => c.state === 'queued' || c.state === 'running') ?? false;
    useEffect(() => {
        if (!waiting)
            return;
        const timer = window.setInterval(() => { void load(); }, 4000);
        return () => window.clearInterval(timer);
    }, [waiting, load]);
    useEffect(() => {
        const box = boxRef.current;
        if (!box)
            return;
        const observer = new ResizeObserver(() => setWidth(Math.max(480, box.clientWidth)));
        observer.observe(box);
        return () => observer.disconnect();
    }, []);
    const cellOf = useCallback((imageId: string, key: string) => grid?.cells.find((c) => c.image_id === imageId && c.column_key === key) ?? null, [grid]);
    const columnsOf = useCallback((g: Grid): (Column | null)[] => [null, ...g.columns], []);
    const refAt = useCallback((at: {
        row: number;
        col: number;
    }): CellRef | null => {
        if (!grid)
            return null;
        const row = grid.rows[at.row];
        const column = columnsOf(grid)[at.col];
        if (!row || column === undefined)
            return null;
        return { grid, row, column, key: column ? column.key : SITE };
    }, [grid, columnsOf]);
    const srcOf = useCallback((ref: CellRef) => {
        if (!ref.column)
            return ref.row.file_path;
        const cell = cellOf(ref.row.image_id, ref.key);
        return cell?.state === 'done' ? cell.file_path : null;
    }, [cellOf]);
    const patch = async (body: Record<string, unknown>): Promise<Grid | null> => {
        if (!grid)
            return null;
        try {
            const next = await workshopApi.patchGrid(grid.id, body);
            setGrid(next);
            return next;
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
            return null;
        }
    };
    const mark = useCallback(async (ref: CellRef, body: {
        starred?: boolean;
        discarded?: boolean;
    }) => {
        try {
            const cell = await workshopApi.mark(ref.grid.id, { image_id: ref.row.image_id, column_key: ref.key, ...body });
            setGrid((old) => old && ({
                ...old,
                cells: [...old.cells.filter((c) => !(c.image_id === cell.image_id && c.column_key === cell.column_key)), cell],
            }));
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    }, [flash]);
    const act = useCallback((ref: CellRef, key: string): boolean => {
        const cell = cellOf(ref.row.image_id, ref.key);
        const exists = ref.key === SITE || cell?.state === 'done';
        if (key === ' ') {
            if (exists)
                void mark(ref, { starred: !cell?.starred });
            return true;
        }
        if (key === 'Delete' || key === 'Backspace') {
            if (exists)
                void mark(ref, { discarded: !cell?.discarded });
            return true;
        }
        return false;
    }, [cellOf, mark]);
    const openAlone = (ref: CellRef) => {
        const src = srcOf(ref);
        if (src)
            window.open(mediaUrl(src), undefined, 'noopener');
    };
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (editing || minting || historyOpen || !grid)
                return;
            const target = e.target as HTMLElement | null;
            if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable))
                return;
            if (viewing) {
                const ref = refAt(viewing);
                if (!ref)
                    return;
                const cols = grid.columns.length + 1;
                const moves: Record<string, [
                    number,
                    number
                ]> = {
                    ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0],
                };
                const move = moves[e.key];
                if (move) {
                    e.preventDefault();
                    setViewing({
                        row: Math.min(grid.rows.length - 1, Math.max(0, viewing.row + move[0])),
                        col: Math.min(cols - 1, Math.max(0, viewing.col + move[1])),
                    });
                }
                else if (e.key === 'e' || e.key === 'E') {
                    e.preventDefault();
                    setViewing(null);
                    setEditing({ column: ref.column });
                }
                else if (e.key === 'o' || e.key === 'O') {
                    e.preventDefault();
                    openAlone(ref);
                }
                else if (act(ref, e.key)) {
                    e.preventDefault();
                }
                return;
            }
            if (hover && act(hover.ref, e.key))
                e.preventDefault();
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    });
    useEscapeLayer(Boolean(viewing), useCallback(() => setViewing(null), []));
    const pending = useCallback((g: Grid) => {
        let n = 0;
        for (const column of g.columns) {
            for (const row of g.rows) {
                if (!row.frozen || !row.current)
                    continue;
                const cell = g.cells.find((c) => c.image_id === row.image_id && c.column_key === column.key);
                if (!cell || cell.state === 'empty' || cell.state === 'error' || cell.obsolete)
                    n += 1;
            }
        }
        return n;
    }, []);
    const toQueue = grid ? pending(grid) : 0;
    const render = async (g: Grid | null = grid) => {
        if (!g || !pending(g))
            return;
        setBusy(true);
        try {
            const out = await workshopApi.render(g.id);
            setGrid(out.grid);
            setRefused(out.refused);
            flash(t('workshop.queued', { count: out.queued }));
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setBusy(false);
        }
    };
    const saveColumn = async (column: Column | null, label: string, change: Change, opts: {
        asNew: boolean;
        render: boolean;
    }) => {
        if (!grid)
            return;
        const defs = grid.columns.map((c) => ({ key: c.key, label: c.label, change: c.change }));
        if (column && !opts.asNew) {
            const i = defs.findIndex((c) => c.key === column.key);
            const current = defs[i];
            if (current)
                defs[i] = { ...current, label, change };
        }
        else {
            const at = column ? defs.findIndex((c) => c.key === column.key) + 1 : defs.length;
            const name = column && label === column.label ? t('workshop.copy_of', { label: column.label || column.key }) : label;
            defs.splice(at, 0, { key: grid.next_key, label: name, change });
        }
        const next = await patch({ column_defs: defs });
        if (!next)
            return;
        setEditing(null);
        if (opts.render)
            await render(next);
    };
    const renderedChange = (key: string): Change | null => {
        const seen = new Map<string, {
            change: Change;
            n: number;
        }>();
        for (const c of grid?.cells ?? []) {
            if (c.column_key !== key || !c.obsolete || !c.rendered_change)
                continue;
            const id = JSON.stringify(c.rendered_change);
            const entry = seen.get(id) ?? { change: c.rendered_change, n: 0 };
            entry.n += 1;
            seen.set(id, entry);
        }
        return [...seen.values()].sort((a, b) => b.n - a.n)[0]?.change ?? null;
    };
    const revertOf = (column: Column) => {
        const back = renderedChange(column.key);
        return back ? () => void saveColumn(column, column.label, back, { asNew: false, render: false }) : undefined;
    };
    const removeColumn = (column: Column) => {
        if (!grid)
            return;
        if (!window.confirm(t('workshop.remove_column_confirm', { label: column.label || column.key })))
            return;
        void patch({ column_defs: grid.columns.filter((c) => c.key !== column.key)
                .map((c) => ({ key: c.key, label: c.label, change: c.change })) });
    };
    const addPrompts = async () => {
        if (!grid || !adding)
            return;
        setBusy(true);
        try {
            const next = await workshopApi.addPrompts(grid.id, adding);
            setGrid(next);
            setRefused(next.refused ?? []);
            setAdding(null);
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setBusy(false);
        }
    };
    const dropRow = (row: GridRow) => {
        if (!grid || grid.rows.length < 2)
            return;
        void patch({ row_ids: grid.rows.filter((r) => r.image_id !== row.image_id).map((r) => r.image_id) });
    };
    const restoreRow = (row: GridRow) => {
        if (!grid)
            return;
        const order = [...grid.rows, row].sort((a, b) => a.position - b.position).map((r) => r.image_id);
        void patch({ row_ids: order });
    };
    const hide = async (names: string[], hidden: boolean) => {
        if (!grid || !names.length)
            return;
        try {
            setFiles(await workshopApi.hideFiles(grid.genre, names, hidden));
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    };
    const remove = async () => {
        if (!grid)
            return;
        try {
            if (await deleteGrid(grid))
                onBack();
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    };
    if (!grid)
        return <div style={{ font: `11px ${mono}`, color: cream(0.4), padding: 16 }}>{t('workshop.loading')}</div>;
    const columns = columnsOf(grid);
    const labelWidth = grid.kind === 'set' && !grid.rows.some((r) => r.row_kind === 'prompt') ? 56 : 110;
    const cellWidth = Math.max(180, Math.floor((width - labelWidth - 6 * columns.length) / columns.length));
    const aspect = (row: GridRow) => (row.width && row.height ? row.height / row.width : 1.5);
    const tile = (row: GridRow, rowIndex: number, column: Column | null, colIndex: number, size: number) => {
        const key = column ? column.key : SITE;
        const cell = cellOf(row.image_id, key);
        const ref: CellRef = { grid, row, column, key };
        const src = srcOf(ref);
        const dim = Boolean(cell?.discarded || cell?.obsolete);
        const h = Math.round(size * aspect(row));
        return (<div key={key} onMouseEnter={(e) => setHover({ ref, x: e.clientX, src })} onMouseMove={(e) => setHover({ ref, x: e.clientX, src })} onMouseLeave={() => setHover((old) => (old?.ref.row.image_id === row.image_id && old.ref.key === key ? null : old))} onClick={() => {
                if (src)
                    setViewing({ row: rowIndex, col: colIndex });
                else if (column)
                    setEditing({ column });
            }} style={{ position: 'relative', width: size, height: h, borderRadius: 3, overflow: 'hidden',
                background: '#0e0c0b', opacity: dim ? 0.25 : 1, cursor: src ? 'zoom-in' : column ? 'pointer' : 'default',
                outline: cell?.starred ? `3px solid ${STAR}` : 'none',
                outlineOffset: -3 }}>
                {src
                ? <Frame src={src} seed={`${row.image_id}${key}`} tier="tile" fit="contain" style={{ width: '100%', height: '100%' }}/>
                : !column && row.row_kind === 'prompt' ? <TypedPrompt row={row}/>
                    : <CellState cell={cell} frozen={row.frozen && row.current}/>}
                {(cell?.starred || cell?.obsolete) && (<div style={{ position: 'absolute', top: 6, left: 6, right: 6, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {cell?.obsolete && <Badge colour={AMBER} text={t('workshop.obsolete')}/>}
                    {cell?.starred && <Badge colour={STAR} text={t('workshop.starred')}/>}
                  </div>)}
              </div>);
    };
    const matrix = matrixOf(grid);
    const single = grid.rows.length === 1 ? grid.rows[0] : null;
    const axisValue = (axis: MatrixAxis, v: number | string) => v === 0 && !['steps', 'CFG'].includes(axis.name) ? t('workshop.matrix_off') : String(v);
    const head = (column: Column | null) => column
        ? <ColumnHead base={grid.base} column={column} left={leftStack(grid, column)} rows={grid.rows} stats={stats(column.key)} onTweak={() => setEditing({ column })} onCopy={() => setEditing({ column, copy: true })} onMint={() => setMinting(column)} onRevert={revertOf(column)} onRemove={() => removeColumn(column)}/>
        : <ColumnHead base={grid.base} column={null} rows={grid.rows} stats={stats(SITE)} onCopy={() => setEditing({ column: null, copy: true })}/>;
    const rendered = (key: string) => grid.cells.some((c) => c.column_key === key && c.state !== 'site' && c.state !== 'empty');
    const stats = (key: string) => columnStats(grid, key);
    const keysHint = [t('workshop.keys'), t('workshop.lightbox_keys')].join('\n');
    const shown = viewing ? refAt(viewing) : null;
    return (<div ref={boxRef} style={{ position: 'relative' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
        <button type="button" onClick={onBack} style={smallBtn}>{t('workshop.back')}</button>
        <div style={{ font: `500 17px ${serif}`, color: CREAM }}>{grid.title}</div>
        {grid.kind === 'set' && (<div style={{ font: `9px ${mono}`, color: cream(0.42), letterSpacing: '.1em' }}>
          {grid.title === grid.set_title
                ? t('workshop.set_no', { no: String(grid.set_no ?? '—') })
                : t('workshop.grid_of', { title: grid.set_title, no: String(grid.set_no ?? '—') })}
        </div>)}
        <span title={keysHint} style={{ font: `600 9px ${mono}`, color: cream(0.45), border: `1px solid ${cream(0.2)}`,
            borderRadius: 99, padding: '1px 6px', cursor: 'help' }}>?</span>
        <button type="button" onClick={() => void remove()} style={smallBtn}>{t('workshop.delete_grid')}</button>
        <div style={{ flex: 1 }}/>
        {onOpen && grid.base && (<div style={{ position: 'relative' }}>
            <button type="button" onClick={() => setMore(!more)} style={smallBtn}>{t('workshop.more')}</button>
            {more && (<>
                <div onClick={() => setMore(false)} style={{ position: 'fixed', inset: 0, zIndex: 40 }}/>
                <div style={{ position: 'absolute', right: 0, top: 'calc(100% + 4px)', zIndex: 41, minWidth: 190,
                    background: '#161311', border: `1px solid ${cream(0.25)}`, borderRadius: 6, padding: 4,
                    boxShadow: '0 16px 48px rgba(0,0,0,.55)', display: 'grid' }}>
                  {([['workshop.more_matrix', () => setMatrixing(true)],
                    ['workshop.more_duplicate', () => setDuplicating(true)]] as const).map(([key, run]) => (<button key={key} type="button" onClick={() => { setMore(false); run(); }} style={{ textAlign: 'left', cursor: 'pointer', background: 'transparent', border: 'none',
                        color: CREAM, padding: '8px 10px', borderRadius: 4, font: `600 9px ${mono}`, letterSpacing: '.14em' }} onMouseEnter={(e) => { e.currentTarget.style.background = cream(0.08); }} onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}>
                      {t(key)}
                    </button>))}
                </div>
              </>)}
          </div>)}
        <button type="button" onClick={() => setEditing({ column: null })} style={smallBtn}>
          {t('workshop.add_column')}
        </button>
        <button type="button" onClick={() => setHistoryOpen(true)} style={smallBtn}>
          {t('workshop.from_history')}
        </button>
        <button type="button" disabled={!toQueue || busy} onClick={() => void render()} style={{ ...primaryBtn, padding: '6px 13px', font: `600 8.5px ${mono}`,
            opacity: !toQueue || busy ? 0.4 : 1, cursor: !toQueue || busy ? 'not-allowed' : 'pointer' }}>
          {toQueue ? t('workshop.render_count', { count: toQueue }) : t('workshop.render_none')}
        </button>
      </div>

      {refused.length > 0 && (<div style={{ border: `1px solid rgba(224,133,123,.45)`, background: 'rgba(224,133,123,.08)', borderRadius: 6,
                padding: '8px 12px', marginBottom: 12, font: `10px/1.6 ${mono}`, color: BAD }}>
          <div style={{ marginBottom: 4 }}>{t('workshop.refused', { count: refused.length })}</div>
          {refused.slice(0, 12).map((r, i) => {
                const row = grid.rows.find((x) => x.image_id === r.image_id);
                const column = grid.columns.find((c) => c.key === r.column_key);
                return (<div key={i} style={{ color: cream(0.7) }}>
                {row ? rowLabel(row) : '—'}{column ? ` · ${column.label || column.key}` : ''} — {r.reason}
              </div>);
            })}
        </div>)}

      {grid.removed_rows.length > 0 && (<div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', marginBottom: 10 }}>
          <span style={{ font: `9px ${mono}`, letterSpacing: '.12em', color: cream(0.42) }}>
            {t('workshop.removed_rows', { count: grid.removed_rows.length })}
          </span>
          {grid.removed_rows.map((row) => (<button key={row.image_id} type="button" onClick={() => restoreRow(row)} style={{ ...smallBtn, padding: '3px 9px' }}>
              {t('workshop.restore_row', { name: rowLabel(row) })}
            </button>))}
        </div>)}

      {single && matrix ? (() => {
            const axisWidth = 92;
            const size = Math.max(150, Math.floor((width - axisWidth - 8 * matrix.x.values.length) / matrix.x.values.length));
            const axisLabel = { font: `600 9px ${mono}`, letterSpacing: '.12em', color: cream(0.55) };
            return (<div style={{ overflowX: 'auto' }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start', marginBottom: 14 }}>
              <div style={{ display: 'grid', gap: 6, width: Math.min(size, 220) }}>
                {head(null)}
                {tile(single, 0, null, 0, Math.min(size, 220))}
              </div>
              <div style={{ ...axisLabel, alignSelf: 'center' }}>{rowLabel(single)}</div>
            </div>
            <div style={{ display: 'grid', gap: 8, alignItems: 'start',
                    gridTemplateColumns: `${axisWidth}px repeat(${matrix.x.values.length}, ${size}px)` }}>
              <div style={{ ...axisLabel, alignSelf: 'end' }}>{matrix.y.name} ↓<br />{matrix.x.name} →</div>
              {matrix.x.values.map((v) => (<div key={String(v)} style={{ ...axisLabel, color: CREAM, textAlign: 'center', alignSelf: 'end' }}>
                  {axisValue(matrix.x, v)}
                </div>))}
              {matrix.y.values.map((yv, yi) => (<React.Fragment key={String(yv)}>
                  <div style={{ ...axisLabel, color: CREAM, alignSelf: 'center' }}>{axisValue(matrix.y, yv)}</div>
                  {(matrix.at[yi] ?? []).map((column, xi) => (<div key={column?.key ?? `empty${xi}`} style={{ display: 'grid', gap: 6 }}>
                      {column ? <>{head(column)}{tile(single, 0, column, columns.indexOf(column), size)}</> : null}
                    </div>))}
                </React.Fragment>))}
            </div>
          </div>);
        })() : single ? (() => {
            const per = Math.max(1, Math.min(columns.length, Math.floor((width + 8) / (220 + 8))));
            const size = Math.floor((width - 8 * (per - 1)) / per);
            return (<div style={{ display: 'grid', gap: 8, alignItems: 'start', gridTemplateColumns: `repeat(${per}, ${size}px)` }}>
            {columns.map((column, colIndex) => (<div key={column?.key ?? SITE} style={{ display: 'grid', gap: 6 }}>
                {head(column)}
                {tile(single, 0, column, colIndex, size)}
              </div>))}
          </div>);
        })() : (<div style={{ overflowX: 'auto' }}>
        <div style={{ display: 'grid', gap: 6, alignItems: 'start',
                gridTemplateColumns: `repeat(1, ${labelWidth}px) repeat(${columns.length}, ${cellWidth}px)` }}>
          <div />
          <ColumnHead base={grid.base} column={null} rows={grid.rows} stats={stats(SITE)} onCopy={() => setEditing({ column: null, copy: true })}/>
          {grid.columns.map((column) => (<ColumnHead key={column.key} base={grid.base} column={column} left={leftStack(grid, column)} rows={grid.rows} stats={stats(column.key)} onTweak={() => setEditing({ column })} onCopy={() => setEditing({ column, copy: true })} onMint={() => setMinting(column)} onRevert={revertOf(column)} onRemove={() => removeColumn(column)}/>))}

          {grid.rows.map((row, rowIndex) => (<React.Fragment key={row.image_id}>
              <div style={{ display: 'grid', gap: 4, alignContent: 'start', paddingTop: 2 }}>
                <span style={{ font: `600 9.5px ${mono}`, letterSpacing: '.1em', color: cream(0.7) }}>{rowLabel(row)}</span>
                {grid.rows.length > 1 && (<button type="button" title={t('workshop.drop_row')} onClick={() => dropRow(row)} style={{ ...ghostBtn, padding: '1px 6px', font: `600 8px ${mono}`, width: 'fit-content' }}>✕</button>)}
                {!row.frozen && (<span title={t('workshop.not_frozen')} style={{ font: `9px ${mono}`, color: BAD }}>!</span>)}
                {row.frozen && !row.current && (<span title={t('workshop.not_current')} style={{ font: `9px ${mono}`, color: AMBER }}>!</span>)}
              </div>
              {columns.map((column, colIndex) => tile(row, rowIndex, column, colIndex, cellWidth))}
            </React.Fragment>))}
        </div>
      </div>)}

      {adding !== null ? (<div style={{ border: `1px solid ${cream(0.2)}`, borderRadius: 8, padding: '12px 14px', marginTop: 12,
                display: 'grid', gap: 12, maxWidth: 760 }}>
          <PromptRowsForm text={adding} onText={setAdding}/>
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
            <button type="button" onClick={() => setAdding(null)} style={smallBtn}>{t('workshop.cancel')}</button>
            <button type="button" disabled={busy || !adding.trim()} onClick={() => void addPrompts()} style={{ ...primaryBtn, padding: '6px 13px', font: `600 8.5px ${mono}`,
                opacity: busy || !adding.trim() ? 0.4 : 1 }}>
              {t('workshop.add_image_create')}
            </button>
          </div>
        </div>) : (<button type="button" style={{ ...smallBtn, marginTop: 12 }} onClick={() => setAdding('')}>
          {t('workshop.add_image')}
        </button>)}

      {hover?.src && !editing && !minting && !viewing && (<div style={{
                position: 'fixed', top: 88, [hover.x > window.innerWidth / 2 ? 'left' : 'right']: 40,
                maxWidth: '44vw', zIndex: 60, pointerEvents: 'none',
                display: 'flex', flexDirection: 'column', maxHeight: 'calc(100vh - 100px)',
                boxShadow: '0 12px 48px rgba(0,0,0,.6)', background: '#0e0c0b', border: `1px solid ${cream(0.2)}`,
            } as React.CSSProperties}>
          <img src={mediaUrl(hover.src)} alt="" style={{ display: 'block', maxWidth: '44vw', maxHeight: 'calc(100vh - 150px)', objectFit: 'contain',
                flex: '0 1 auto', minHeight: 0, alignSelf: 'center' }}/>
          <div style={{ flex: 'none', font: `10px ${mono}`, color: CREAM, padding: '5px 10px', letterSpacing: '.06em' }}>
            {cellCaption(hover.ref, cellOf(hover.ref.row.image_id, hover.ref.key))}
          </div>
          {(() => {
                const st = frameStack(hover.ref);
                return st && (<div style={{ flex: 'none', padding: '0 10px 7px' }}>
                <StackLines stack={st} base={hover.ref.column ? grid.base : null} left={leftStack(grid, hover.ref.column)} compact/>
              </div>);
            })()}
        </div>)}

      {shown && viewing && (<Lightbox cellRef={shown} cell={cellOf(shown.row.image_id, shown.key)} src={srcOf(shown)} canLeft={viewing.col > 0} canRight={viewing.col < columns.length - 1} canUp={viewing.row > 0} canDown={viewing.row < grid.rows.length - 1} onMove={(dRow, dCol) => setViewing({ row: viewing.row + dRow, col: viewing.col + dCol })} onTweak={() => { setViewing(null); setEditing({ column: shown.column }); }} onOpenAlone={() => openAlone(shown)} onClose={() => setViewing(null)} keys={[t('workshop.keys'), t('workshop.lightbox_keys')].join(' · ')}/>)}

      {editing && grid.base && (<ColumnEditor genre={grid.genre} base={grid.base} column={editing.column} copy={!!editing.copy} hasFrames={editing.column ? rendered(editing.column.key) : false} files={files} onHide={hide} onCancel={() => setEditing(null)} onSave={(label, change, opts) => void saveColumn(editing.column, label, change, opts)}/>)}
      {historyOpen && (<HistoryDialog genre={grid.genre} base={grid.base} onCancel={() => setHistoryOpen(false)} onAdd={(label, change) => {
                setHistoryOpen(false);
                void saveColumn(null, label, change, { asNew: true, render: false });
            }}/>)}
      {duplicating && onOpen && (<div onClick={() => setDuplicating(false)} style={{ position: 'fixed', inset: 0, zIndex: 70,
                background: 'rgba(8,6,5,.66)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: 'min(760px, 94vw)', maxHeight: '90vh', overflow: 'auto',
                background: '#110f0d', borderRadius: 10 }}>
            <NewGrid genre={grid.genre} copyFrom={grid} onCancel={() => setDuplicating(false)} onCreated={(id) => { setDuplicating(false); onOpen(id); }}/>
          </div>
        </div>)}
      {matrixing && grid.base && onOpen && (<MatrixDialog grid={grid} base={grid.base} files={files} onCancel={() => setMatrixing(false)} onCreated={(id) => { setMatrixing(false); onOpen(id); }}/>)}
      {minting && (<MintDialog column={minting} base={grid.base} onCancel={() => setMinting(null)} onMinted={(next) => { setGrid(next); setMinting(null); }} gridId={grid.id}/>)}
    </div>);
}
function MatrixDialog({ grid, base, files, onCancel, onCreated }: {
    grid: Grid;
    base: Stack;
    files: Files | null;
    onCancel: () => void;
    onCreated: (id: string) => void;
}) {
    const { flash } = useStore();
    useEscapeLayer(true, onCancel);
    const [rowId, setRowId] = useState(grid.rows[0]?.image_id ?? '');
    const [fromKey, setFromKey] = useState(SITE);
    const from = grid.columns.find((c) => c.key === fromKey);
    const start = useMemo(() => applyChange(base, from?.change ?? {}), [base, from]);
    const settings: MatrixSetting[] = useMemo(() => {
        const inStack = start.loras.map(([n]) => n);
        const others = (files?.loras ?? []).filter((f) => !f.hidden && !inStack.includes(f.file)).map((f) => f.file);
        return [...inStack, ...others].map((file): MatrixSetting => ({ kind: 'lora', file }))
            .concat([{ kind: 'steps' }, { kind: 'cfg' }, { kind: 'sampler' }]);
    }, [start, files]);
    const [xId, setXId] = useState(() => settingId(settings[0] ?? { kind: 'steps' }));
    const [yId, setYId] = useState(() => settingId(settings[1] ?? { kind: 'cfg' }));
    const x = settings.find((m) => settingId(m) === xId) ?? settings[0];
    const y = settings.find((m) => settingId(m) === yId) ?? settings[1];
    const [xText, setXText] = useState(() => (x ? settingDefault(x, start) : ''));
    const [yText, setYText] = useState(() => (y ? settingDefault(y, start) : ''));
    const [render, setRender] = useState(true);
    const [busy, setBusy] = useState(false);
    const xs = x ? parseValues(x, xText) : null;
    const ys = y ? parseValues(y, yText) : null;
    const count = (xs?.length ?? 0) * (ys?.length ?? 0);
    const row = grid.rows.find((r) => r.image_id === rowId);
    const problem = !x || !y || xId === yId ? t('workshop.matrix_same')
        : !xs || !ys || xs.length < 2 || ys.length < 2 ? t('workshop.matrix_values_bad')
            : count > MATRIX_MAX ? t('workshop.matrix_too_many', { max: String(MATRIX_MAX) })
                : !row ? t('workshop.matrix_same') : '';
    const create = async () => {
        if (problem || !x || !y || !xs || !ys || !row)
            return;
        setBusy(true);
        try {
            const defs = ys.flatMap((yv, yi) => xs.map((xv, xi) => ({
                key: `c${yi * xs.length + xi + 1}`,
                label: `${settingName(x)} ${xv} × ${settingName(y)} ${yv}`.slice(0, 60),
                change: changeOf(base, withSetting(withSetting(start, x, xv), y, yv)),
            })));
            const title = t('workshop.matrix_grid_title', { title: grid.title, img: rowLabel(row) }).slice(0, 120);
            const typed = row.row_kind === 'prompt';
            const made = typed
                ? await workshopApi.createPromptGrid(grid.genre, row.typed ?? '', title)
                : grid.kind === 'set'
                    ? await workshopApi.createGrid(grid.genre, grid.scene_id ?? '', title)
                    : await workshopApi.createSubjectGrid(grid.genre, grid.kind, [row.image_id], title);
            if (!typed && grid.kind === 'set')
                await workshopApi.patchGrid(made.id, { row_ids: [row.image_id] });
            await workshopApi.patchGrid(made.id, { column_defs: defs });
            if (render)
                await workshopApi.render(made.id, {});
            onCreated(made.id);
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
            setBusy(false);
        }
    };
    const caption: React.CSSProperties = { font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) };
    const select: React.CSSProperties = { ...fieldInput, cursor: 'pointer' };
    const axis = (title: string, id: string, setId: (v: string) => void, text: string, setText: (v: string) => void) => (<div style={{ display: 'grid', gap: 6 }}>
      <span style={caption}>{title}</span>
      <select value={id} style={select} onChange={(e) => {
            const next = settings.find((m) => settingId(m) === e.target.value);
            setId(e.target.value);
            if (next)
                setText(settingDefault(next, start));
        }}>
        {settings.map((m) => <option key={settingId(m)} value={settingId(m)}>{settingName(m)}</option>)}
      </select>
      <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t('workshop.matrix_values')} style={fieldInput}/>
    </div>);
    return (<div onClick={onCancel} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(8,6,5,.66)',
            display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div onClick={(e) => e.stopPropagation()} style={{ width: 'min(640px, 94vw)', maxHeight: '90vh', overflow: 'auto',
            background: '#161311', border: `1px solid ${cream(0.25)}`, borderRadius: 8, padding: '20px 22px', display: 'grid', gap: 16 }}>
        <div style={{ font: `500 22px ${serif}`, color: CREAM }}>{t('workshop.matrix_title')}</div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <label style={{ display: 'grid', gap: 6 }}>
            <span style={caption}>{t('workshop.matrix_frame')}</span>
            <select value={rowId} onChange={(e) => setRowId(e.target.value)} style={select}>
              {grid.rows.map((r) => <option key={r.image_id} value={r.image_id}>{rowLabel(r)}</option>)}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 6 }}>
            <span style={caption}>{t('workshop.matrix_from')}</span>
            <select value={fromKey} onChange={(e) => setFromKey(e.target.value)} style={select}>
              <option value={SITE}>{t('workshop.site_column')}</option>
              {grid.columns.map((c) => <option key={c.key} value={c.key}>{c.label || c.key}</option>)}
            </select>
          </label>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          {axis(t('workshop.matrix_across'), xId, setXId, xText, setXText)}
          {axis(t('workshop.matrix_down'), yId, setYId, yText, setYText)}
        </div>
        <div style={{ font: `10px/1.6 ${mono}`, color: problem ? BAD : cream(0.55) }}>
          {problem || t('workshop.matrix_count', { count })}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, font: `10px ${mono}`, color: cream(0.6), cursor: 'pointer' }}>
            <input type="checkbox" checked={render} onChange={(e) => setRender(e.target.checked)}/>
            {t('workshop.matrix_render')}
          </label>
          <div style={{ flex: 1 }}/>
          <button type="button" onClick={onCancel} style={smallBtn}>{t('workshop.cancel')}</button>
          <button type="button" disabled={Boolean(problem) || busy} onClick={() => void create()} style={{ ...primaryBtn, padding: '6px 13px', font: `600 8.5px ${mono}`,
            opacity: problem || busy ? 0.4 : 1, cursor: problem || busy ? 'not-allowed' : 'pointer' }}>
            {t('workshop.matrix_create')}
          </button>
        </div>
      </div>
    </div>);
}
function cellCaption(ref: CellRef, cell: Cell | null): string {
    const name = ref.column ? (ref.column.label || t('workshop.column_n', { n: ref.column.key.slice(1) })) : t('workshop.site_column');
    const time = timeLine(ref.column ? cell?.timing : ref.row.timing);
    return [rowLabel(ref.row), name, time].filter(Boolean).join(' · ');
}
function Lightbox({ cellRef, cell, src, canLeft, canRight, canUp, canDown, onMove, onTweak, onOpenAlone, onClose, keys }: {
    cellRef: CellRef;
    cell: Cell | null;
    src: string | null;
    canLeft: boolean;
    canRight: boolean;
    canUp: boolean;
    canDown: boolean;
    onMove: (dRow: number, dCol: number) => void;
    onTweak: () => void;
    onOpenAlone: () => void;
    onClose: () => void;
    keys: string;
}) {
    const summary = cellRef.column ? changeSummary(cellRef.grid.base, cellRef.column.change).join(' · ') : '';
    const arrow = (on: boolean, text: string, move: () => void, place: React.CSSProperties) => (<button type="button" disabled={!on} onClick={move} style={{ position: 'absolute', ...place, background: 'transparent', border: 'none', color: cream(on ? 0.7 : 0.15),
            font: `300 44px ${serif}`, cursor: on ? 'pointer' : 'default', padding: 12 }}>{text}</button>);
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 75, background: 'rgba(8,6,5,.96)', display: 'grid',
            gridTemplateRows: 'repeat(1, auto) minmax(0, 1fr) repeat(1, auto)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '12px 20px', flexWrap: 'wrap' }}>
        <span style={{ font: `600 10px ${mono}`, letterSpacing: '.12em', color: CREAM }}>{cellCaption(cellRef, cell)}</span>
        {summary && <span style={{ font: `10px ${mono}`, color: cream(0.55) }}>{summary}</span>}
        {cell?.obsolete && <Badge colour={AMBER} text={t('workshop.obsolete')}/>}
        {cell?.starred && <Badge colour={STAR} text={t('workshop.starred')}/>}
        <div style={{ flex: 1 }}/>
        {cellRef.column && <button type="button" onClick={onTweak} style={smallBtn}>{t('workshop.tweak')}</button>}
        {src && <button type="button" onClick={onOpenAlone} style={smallBtn}>{t('workshop.open_alone')}</button>}
        <button type="button" onClick={onClose} style={smallBtn}>✕</button>
      </div>
      <div style={{ position: 'relative', display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: 0 }}>
        {src
            ? <img src={mediaUrl(src)} alt="" style={{ maxWidth: 'calc(100vw - 140px)', maxHeight: '100%', objectFit: 'contain',
                    opacity: cell?.discarded || cell?.obsolete ? 0.35 : 1 }}/>
            : <div style={{ width: 360, height: 240, position: 'relative' }}><CellState cell={cell} frozen={cellRef.row.frozen && cellRef.row.current}/></div>}
        {arrow(canLeft, '‹', () => onMove(0, -1), { left: 12, top: '50%', transform: 'translateY(-50%)' })}
        {arrow(canRight, '›', () => onMove(0, 1), { right: 12, top: '50%', transform: 'translateY(-50%)' })}
        {arrow(canUp, '˄', () => onMove(-1, 0), { top: 0, left: '50%', transform: 'translateX(-50%)' })}
        {arrow(canDown, '˅', () => onMove(1, 0), { bottom: 0, left: '50%', transform: 'translateX(-50%)' })}
      </div>
      <div style={{ font: `9px ${mono}`, letterSpacing: '.12em', color: cream(0.4), padding: '10px 20px', textAlign: 'center' }}>
        {keys}
      </div>
    </div>);
}
function Badge({ colour, text }: {
    colour: string;
    text: string;
}) {
    return (<span style={{ padding: '3px 7px', borderRadius: 3, background: colour, color: INK, font: `600 10px ${mono}`,
            letterSpacing: '.08em', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
      {text}
    </span>);
}
function TypedPrompt({ row }: {
    row: GridRow;
}) {
    const notes = row.repair_notes ?? [];
    const repaired = notes.length ? t('workshop.prompt_repairs', { notes: notes.join('; ') }) : '';
    return (<div title={[row.typed, repaired].filter(Boolean).join('\n\n')} style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', gap: 6, padding: 12,
            border: `1px dashed ${cream(0.14)}`, borderRadius: 3, overflow: 'hidden' }}>
      <span style={{ font: `600 9px ${mono}`, letterSpacing: '.16em', color: cream(0.45) }}>{t('workshop.prompt_typed')}</span>
      <span style={{ font: `12px/1.5 ${sans}`, color: cream(0.8), overflow: 'hidden' }}>{row.typed}</span>
      {repaired && <span style={{ font: `9.5px/1.4 ${mono}`, color: AMBER }}>{repaired}</span>}
    </div>);
}
function CellState({ cell, frozen }: {
    cell: Cell | null;
    frozen: boolean;
}) {
    const state = cell?.state ?? 'empty';
    const text = !frozen ? t('workshop.cell_unavailable')
        : state === 'queued' ? t('workshop.cell_queued')
            : state === 'running' ? t('workshop.cell_running')
                : state === 'error' ? t('workshop.cell_error')
                    : t('workshop.cell_empty');
    return (<div title={state === 'error' ? cell?.error ?? undefined : undefined} style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center',
            justifyContent: 'center', gap: 6, padding: 12, textAlign: 'center',
            border: `1px dashed ${cream(state === 'error' ? 0.3 : 0.14)}`, borderRadius: 3 }}>
      <span style={{ font: `600 10px ${mono}`, letterSpacing: '.16em',
            color: state === 'error' ? BAD : state === 'running' ? AMBER : cream(0.45) }}>{text}</span>
      {state === 'error' && cell?.error && (<span style={{ font: `9.5px/1.4 ${mono}`, color: cream(0.5), maxHeight: '60%', overflow: 'hidden' }}>{cell.error}</span>)}
    </div>);
}
function frameStack(ref: CellRef): Stack | null {
    if (!ref.column)
        return ref.row.stack;
    return ref.grid.base ? applyChange(ref.grid.base, ref.column.change) : null;
}
function leftStack(grid: Grid, column: Column | null): Stack | null {
    if (!column || !grid.base)
        return null;
    const i = grid.columns.indexOf(column);
    return i > 0 ? applyChange(grid.base, grid.columns[i - 1]!.change) : null;
}
function weightDigits(w: number): React.ReactNode {
    const decimals = Math.max(2, (String(w).split('.')[1] ?? '').length);
    const m = /^(-?)(\d+)\.(\d+)$/.exec(w.toFixed(decimals));
    if (!m)
        return String(w);
    const [, sign, whole, fraction] = m;
    return (<>
      {sign}
      <span style={whole === '0' && w !== 0 ? { color: cream(0.3) } : undefined}>{whole}.</span>
      {fraction}
    </>);
}
function useOnScreen(anchor: {
    x: number;
    y: number;
} | null) {
    const ref = useRef<HTMLDivElement>(null);
    const [at, setAt] = useState<{
        left: number;
        top: number;
    } | null>(null);
    useLayoutEffect(() => {
        const el = ref.current;
        if (!anchor || !el) {
            setAt(null);
            return;
        }
        const { clientWidth: vw, clientHeight: vh } = document.documentElement;
        const { width, height } = el.getBoundingClientRect();
        setAt({ left: Math.max(8, Math.min(anchor.x, vw - width - 8)),
            top: Math.max(8, Math.min(anchor.y, vh - height - 8)) });
    }, [anchor]);
    return [ref, at] as const;
}
function StackLines({ stack, base, left, compact }: {
    stack: Stack;
    base: Stack | null;
    left?: Stack | null;
    compact?: boolean;
}) {
    const diff = (a: unknown, b: unknown) => base != null && a !== b;
    const line = (label: string, value: string, changed: boolean, full?: string) => (<div key={label} style={{ display: 'grid', gridTemplateColumns: '78px minmax(0,1fr)', gap: 8 }}>
      <span style={{ color: cream(0.42), letterSpacing: '.12em' }}>{label}</span>
      <span title={full} style={{ color: changed ? AMBER : CREAM, overflowWrap: 'anywhere' }}>{value}</span>
    </div>);
    const weightIn = (s: Stack | null | undefined, name: string) => s?.loras.find(([n]) => n === name)?.[1];
    const before = left ?? base;
    const names = [...new Set([stack, left, base].flatMap((s) => s?.loras.map(([n]) => n) ?? []))];
    const weight = (w: number | undefined, style: React.CSSProperties) => (<span style={{ textAlign: 'right', whiteSpace: 'nowrap', ...style }}>{w == null ? '—' : weightDigits(w)}</span>);
    return (<div style={{ display: 'grid', gap: 2, font: `${compact ? 9.5 : 10.5}px/1.45 ${mono}` }}>
      {line(t('workshop.card_recipe'), stack.base_recipe_id, false, stack.recipe_id)}
      {line(t('workshop.model'), compact ? shortName(stack.model || '—') : stack.model || '—', diff(stack.model, base?.model), stack.model)}
      {line(t('workshop.card_engine'), stack.engine, false)}
      {line(t('workshop.steps'), String(stack.steps), diff(stack.steps, base?.steps))}
      {line(t('workshop.cfg'), String(stack.cfg), diff(stack.cfg, base?.cfg))}
      {stack.engine === 'ksampler' ? (<>
          {line(t('workshop.sampler'), stack.sampler || '—', diff(stack.sampler, base?.sampler))}
          {line(t('workshop.scheduler'), stack.scheduler || '—', diff(stack.scheduler, base?.scheduler))}
        </>) : line(t('workshop.sampler'), t('workshop.card_per_pass'), false)}
      {line(t('workshop.loras'), names.length ? '' : t('workshop.no_loras'), false)}
      {names.length > 0 && (<div style={{ display: 'grid', columnGap: 8, rowGap: compact ? 4 : 7, alignItems: 'start', marginTop: 2,
                gridTemplateColumns: `78px minmax(0,1fr)${base ? ' auto' : ''}${left ? ' auto' : ''} auto` }}>
          {names.map((n) => {
                const w = weightIn(stack, n);
                const moved = before != null && w !== weightIn(before, n);
                return (<React.Fragment key={n}>
                <span />
                <span title={n} style={{ color: moved ? AMBER : w == null ? cream(0.45) : CREAM, overflowWrap: 'anywhere',
                        fontWeight: moved ? 700 : 400,
                        textDecoration: w == null ? 'line-through' : 'none' }}>
                  {compact ? shortName(n) : n}
                </span>
                {base && weight(weightIn(base, n), { color: cream(0.5), background: '#000', padding: '0 5px', borderRadius: 2 })}
                {left && weight(weightIn(left, n), { color: cream(0.72) })}
                {weight(w, { color: moved ? AMBER : CREAM, fontWeight: moved ? 700 : 400 })}
              </React.Fragment>);
            })}
        </div>)}
    </div>);
}
function sameStack(a: Stack, b: Stack): boolean {
    return a.recipe_id === b.recipe_id && a.model === b.model && a.steps === b.steps && a.cfg === b.cfg
        && a.sampler === b.sampler && a.scheduler === b.scheduler && a.engine === b.engine
        && JSON.stringify(a.loras) === JSON.stringify(b.loras);
}
function ColumnHead({ base, column, left, rows, stats, onTweak, onCopy, onMint, onRevert, onRemove }: {
    base: Stack | null;
    column: Column | null;
    left?: Stack | null;
    rows: GridRow[];
    stats: {
        seconds: number | null;
        cost: number | null;
        wall: boolean;
    };
    onTweak?: () => void;
    onCopy?: () => void;
    onMint?: () => void;
    onRevert?: () => void;
    onRemove?: () => void;
}) {
    const summary = column
        ? (changeSummary(base, column.change).join(' · ') || t('workshop.no_change'))
        : base
            ? [t('workshop.stack_line', { recipe: base.base_recipe_id, steps: String(base.steps), cfg: String(base.cfg) }),
                t('workshop.lora_count', { count: base.loras.length })].join(' · ')
            : '';
    const stack = column ? (base ? applyChange(base, column.change) : null) : base;
    const others = !column && base ? rows.filter((r) => r.stack && !sameStack(r.stack, base)).length : 0;
    const [card, setCard] = useState<{
        x: number;
        y: number;
    } | null>(null);
    const [cardRef, cardAt] = useOnScreen(card);
    const time = stats.seconds == null ? ''
        : stats.wall ? t('workshop.time_wall', { seconds: stats.seconds.toFixed(1) })
            : stats.cost != null ? t('workshop.column_time', { seconds: stats.seconds.toFixed(1), cost: stats.cost.toFixed(4) })
                : t('workshop.column_time_plain', { seconds: stats.seconds.toFixed(1) });
    const icon: React.CSSProperties = { ...ghostBtn, padding: '1px 6px', font: `600 9px ${mono}` };
    return (<div style={{ display: 'grid', gap: 2, alignContent: 'start', padding: '5px 7px',
            border: `1px solid ${cream(column ? 0.12 : 0.24)}`, borderRadius: 5, background: column ? 'transparent' : cream(0.04) }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 4, minWidth: 0 }}>
        <span onClick={onTweak} title={column ? t('workshop.tweak_tip') : undefined} style={{ font: `600 9px ${mono}`, letterSpacing: '.12em', color: CREAM, flex: 1, minWidth: 0,
            whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', cursor: column ? 'pointer' : 'default' }}>
          {column ? (column.label || t('workshop.column_n', { n: column.key.slice(1) })) : t('workshop.site_column')}
        </span>
        {column?.minted && (<span title={t('workshop.minted_as', { label: column.minted.label })} style={{ color: OK, font: `10px ${mono}` }}>✦</span>)}
        {column && (<button type="button" title={t('workshop.tweak_tip')} onClick={onTweak} style={icon}>✎</button>)}
        {onCopy && stack && (<button type="button" title={t('workshop.copy_tip')} onClick={onCopy} style={icon}>⧉</button>)}
        {column && (<>
            {onRevert && (<button type="button" title={t('workshop.revert_tip')} onClick={onRevert} style={{ ...icon, color: AMBER, border: `1px solid ${AMBER}` }}>↶</button>)}
            {!column.minted && !isEmpty(column.change) && (<button type="button" title={t('workshop.mint_tip')} onClick={onMint} style={{ ...icon, color: OK }}>✦</button>)}
            <button type="button" title={t('workshop.remove_column')} onClick={onRemove} style={icon}>✕</button>
          </>)}
      </div>
      <div onMouseEnter={(e) => setCard({ x: e.clientX - 40, y: e.currentTarget.getBoundingClientRect().bottom + 6 })} onMouseLeave={() => setCard(null)} style={{ font: `9px ${mono}`, color: cream(column ? 0.6 : 0.48), whiteSpace: 'nowrap',
            overflow: 'hidden', textOverflow: 'ellipsis', cursor: stack ? 'help' : 'default' }}>
        {summary}
      </div>
      {time && <div style={{ font: `9px ${mono}`, color: cream(0.42), whiteSpace: 'nowrap' }}>{time}</div>}
      {card && stack && (<div ref={cardRef} style={{ position: 'fixed', zIndex: 65, pointerEvents: 'none',
                left: cardAt?.left ?? card.x, top: cardAt?.top ?? card.y, visibility: cardAt ? 'visible' : 'hidden',
                width: 440, maxWidth: 'calc(100vw - 16px)', maxHeight: 'calc(100vh - 16px)', overflow: 'hidden',
                background: '#0e0c0b', border: `1px solid ${cream(0.25)}`, borderRadius: 6, padding: '10px 12px',
                boxShadow: '0 12px 40px rgba(0,0,0,.6)', display: 'grid', gap: 8 }}>
          <StackLines stack={stack} base={column ? base : null} left={column ? left : null}/>
          {others > 0 && (<div style={{ font: `9.5px/1.5 ${mono}`, color: AMBER }}>{t('workshop.card_others', { count: others })}</div>)}
          {onCopy && <div style={{ font: `9.5px ${mono}`, color: cream(0.45) }}>{t('workshop.card_copy_hint')}</div>}
        </div>)}
    </div>);
}
function ColumnEditor({ genre, base, column, copy, hasFrames, files, onHide, onCancel, onSave }: {
    genre: string;
    base: Stack;
    column: Column | null;
    copy: boolean;
    hasFrames: boolean;
    files: Files | null;
    onHide: (names: string[], hidden: boolean) => void;
    onCancel: () => void;
    onSave: (label: string, change: Change, opts: {
        asNew: boolean;
        render: boolean;
    }) => void;
}) {
    const start = useMemo(() => applyChange(base, column?.change ?? {}), [base, column]);
    const [label, setLabel] = useState(copy
        ? t('workshop.copy_of', { label: column ? column.label || t('workshop.column_n', { n: column.key.slice(1) }) : t('workshop.site_column') })
        : column ? column.label : '');
    const [stack, setStack] = useState<Stack>(start);
    const [picking, setPicking] = useState<'loras' | 'models' | null>(null);
    useEscapeLayer(true, useCallback(() => (picking ? setPicking(null) : onCancel()), [picking, onCancel]));
    const { flash } = useStore();
    const [official, setOfficial] = useState<OfficialRecipe[]>([]);
    const [fromRecipe, setFromRecipe] = useState('');
    useEffect(() => {
        if (column)
            return;
        let live = true;
        workshopApi.official(genre)
            .then((r) => {
            if (live)
                setOfficial(r.recipes);
        })
            .catch((e) => flash(String((e as Error)?.message ?? e)));
        return () => { live = false; };
    }, [column, genre, flash]);
    const startFrom = (id: string) => {
        setFromRecipe(id);
        const picked = official.find((r) => r.id === id);
        const found = picked?.stack;
        setStack(found ? {
            ...start, steps: found.steps, cfg: found.cfg, model: found.model, loras: found.loras,
            ...(base.engine === 'ksampler' && found.engine === 'ksampler'
                ? { sampler: found.sampler, scheduler: found.scheduler } : {}),
        } : start);
        if (!label.trim() || official.some((r) => r.label === label.trim()))
            setLabel(picked?.label ?? '');
    };
    const change = column && sameStack(stack, start) ? column.change : changeOf(base, stack);
    const setWeight = (name: string, value: number) => setStack((s) => ({ ...s, loras: s.loras.map(([n, w]) => (n === name ? [n, value] : [n, w])) }));
    const removeLora = (name: string) => setStack((s) => ({ ...s, loras: s.loras.filter(([n]) => n !== name) }));
    const addLora = (name: string) => {
        setStack((s) => (s.loras.some(([n]) => n === name) ? s : { ...s, loras: [...s.loras, [name, 0.6]] }));
        setPicking(null);
    };
    const picker = (kind: 'loras' | 'models') => (<FilePicker kind={kind} files={files} taken={kind === 'loras' ? new Set(stack.loras.map(([n]) => n)) : new Set([stack.model])} onPick={(name) => {
            if (kind === 'loras')
                addLora(name);
            else {
                setStack((s) => ({ ...s, model: name }));
                setPicking(null);
            }
        }} onHide={onHide} onClose={() => setPicking(null)}/>);
    const number = (value: string, fallback: number) => {
        const n = Number(value);
        return Number.isFinite(n) && value.trim() !== '' ? n : fallback;
    };
    return (<div onClick={onCancel} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(8,6,5,.66)',
            display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div onClick={(e) => e.stopPropagation()} style={{ width: 'min(720px, 94vw)', maxHeight: '90vh', overflow: 'auto',
            background: '#161311', border: `1px solid ${cream(0.25)}`, borderRadius: 8, padding: '20px 22px', display: 'grid', gap: 16 }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
          <div style={{ font: `500 22px ${serif}`, color: CREAM }}>
            {copy ? t('workshop.copy_title') : column ? t('workshop.edit_title') : t('workshop.new_title')}
          </div>
          <div style={{ font: `10px ${mono}`, color: cream(0.45), letterSpacing: '.1em' }}>
            {t('workshop.over_base', { recipe: base.base_recipe_id })}
          </div>
        </div>

        <label style={{ display: 'grid', gap: 2 }}>
          <span style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.label')}</span>
          <input value={label} maxLength={60} placeholder={t('workshop.label_placeholder')} onChange={(e) => setLabel(e.target.value)} style={fieldInput}/>
        </label>

        {!column && official.length > 0 && (<label style={{ display: 'grid', gap: 2 }}>
            <span style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.from_recipe')}</span>
            <select value={fromRecipe} onChange={(e) => startFrom(e.target.value)} style={{ ...fieldInput, background: '#161311', color: fromRecipe ? AMBER : CREAM, font: `12px ${mono}`,
                cursor: 'pointer' }}>
              <option value="">{t('workshop.from_recipe_none')}</option>
              {official.map((r) => (<option key={r.id} value={r.id}>
                  {r.id === base.base_recipe_id ? t('workshop.from_recipe_same', { recipe: r.label }) : r.label}
                </option>))}
            </select>
            <span style={{ font: `10px/1.6 ${mono}`, color: cream(0.5) }}>{t('workshop.from_recipe_hint')}</span>
          </label>)}

        {hasFrames && !copy && (<div style={{ font: `10px/1.6 ${mono}`, color: AMBER }}>{t('workshop.tweak_note')}</div>)}

        <section style={{ display: 'grid', gap: 8 }}>
          <div style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.loras')}</div>
          {stack.loras.length === 0 && (<div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.no_loras')}</div>)}
          {stack.loras.map(([name, weight]) => {
            const before = base.loras.find(([n]) => n === name);
            const changed = !before || before[1] !== weight;
            return (<div key={name} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 180px 64px 30px', gap: 10, alignItems: 'center' }}>
                <span title={name} style={{ font: `12px ${mono}`, color: changed ? AMBER : CREAM, overflow: 'hidden',
                    textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {shortName(name)}{!before && ` · ${t('workshop.added')}`}
                </span>
                <input type="range" min={-1} max={2} step={0.05} value={weight} onChange={(e) => setWeight(name, Number(e.target.value))}/>
                <input type="number" step={0.05} min={-4} max={4} value={weight} onChange={(e) => setWeight(name, number(e.target.value, weight))} style={{ ...fieldInput, marginTop: 0, font: `12px ${mono}` }}/>
                <button type="button" title={t('workshop.remove_lora')} onClick={() => removeLora(name)} style={{ ...ghostBtn, padding: '3px 8px' }}>✕</button>
              </div>);
        })}
          {base.loras.filter(([n]) => !stack.loras.some(([m]) => m === n)).map(([name]) => (<div key={name} style={{ font: `11px ${mono}`, color: BAD, display: 'flex', gap: 10, alignItems: 'center' }}>
              <span style={{ textDecoration: 'line-through' }}>{shortName(name)}</span>
              <button type="button" onClick={() => setStack((s) => ({ ...s, loras: [...s.loras, base.loras.find(([n]) => n === name)!] }))} style={{ ...ghostBtn, padding: '3px 8px' }}>{t('workshop.put_back')}</button>
            </div>))}
          <div>
            <button type="button" onClick={() => setPicking(picking === 'loras' ? null : 'loras')} style={ghostBtn}>
              {t('workshop.add_lora')}
            </button>
          </div>
          {picking === 'loras' && picker('loras')}
        </section>

        <section style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 18 }}>
          <label style={{ display: 'grid', gap: 2 }}>
            <span style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.steps')}</span>
            <input type="number" min={1} max={150} step={1} value={stack.steps} onChange={(e) => setStack((s) => ({ ...s, steps: Math.round(number(e.target.value, base.steps)) }))} style={{ ...fieldInput, color: stack.steps !== base.steps ? AMBER : CREAM }}/>
          </label>
          <label style={{ display: 'grid', gap: 2 }}>
            <span style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.cfg')}</span>
            <input type="number" min={0} max={30} step={0.1} value={stack.cfg} onChange={(e) => setStack((s) => ({ ...s, cfg: number(e.target.value, base.cfg) }))} style={{ ...fieldInput, color: stack.cfg !== base.cfg ? AMBER : CREAM }}/>
          </label>
          {stack.cfg > 1 && (<div style={{ gridColumn: '1 / -1', font: `10.5px/1.6 ${mono}`, color: AMBER }}>{t('workshop.cfg_hint')}</div>)}
          {base.engine === 'ksampler' ? (<>
              <NameSelect label={t('workshop.sampler')} value={stack.sampler} base={base.sampler} options={files?.samplers ?? []} onPick={(v) => setStack((s) => ({ ...s, sampler: v }))}/>
              <NameSelect label={t('workshop.scheduler')} value={stack.scheduler} base={base.scheduler} options={files?.schedulers ?? []} onPick={(v) => setStack((s) => ({ ...s, scheduler: v }))}/>
            </>) : (<div style={{ gridColumn: '1 / -1', font: `10.5px/1.6 ${mono}`, color: cream(0.5) }}>{t('workshop.sampler_engine')}</div>)}
        </section>

        <section style={{ display: 'grid', gap: 8 }}>
          <div style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.model')}</div>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <span title={stack.model} style={{ font: `12px ${mono}`, color: stack.model !== base.model ? AMBER : CREAM }}>
              {shortName(stack.model || '—')}
            </span>
            <button type="button" onClick={() => setPicking(picking === 'models' ? null : 'models')} style={{ ...ghostBtn, padding: '5px 10px' }}>
              {t('workshop.change_model')}
            </button>
            {stack.model !== base.model && (<button type="button" onClick={() => setStack((s) => ({ ...s, model: base.model }))} style={{ ...ghostBtn, padding: '5px 10px' }}>{t('workshop.model_back')}</button>)}
          </div>
          {picking === 'models' && picker('models')}
        </section>

        <div style={{ display: 'flex', gap: 10, alignItems: 'center', borderTop: `1px solid ${cream(0.12)}`, paddingTop: 14 }}>
          <div style={{ font: `10px/1.5 ${mono}`, color: cream(0.5), flex: 1 }}>
            {isEmpty(change) ? t('workshop.no_change') : changeSummary(base, change).join(' · ')}
          </div>
          <button type="button" onClick={onCancel} style={ghostBtn}>{t('workshop.cancel')}</button>
          
          {copy ? (<button type="button" onClick={() => onSave(label.trim(), change, { asNew: true, render: false })} style={primaryBtn}>
              {t('workshop.save_new')}
            </button>) : (<>
              {column && (<button type="button" onClick={() => onSave(label.trim(), change, { asNew: true, render: false })} style={ghostBtn}>
                  {t('workshop.save_new')}
                </button>)}
              <button type="button" onClick={() => onSave(label.trim(), change, { asNew: false, render: false })} style={primaryBtn}>
                {t('workshop.save')}
              </button>
            </>)}
        </div>

      </div>
    </div>);
}
function HistoryDialog({ genre, base, onCancel, onAdd }: {
    genre: string;
    base: Stack | null;
    onCancel: () => void;
    onAdd: (label: string, change: Change) => void;
}) {
    const { flash } = useStore();
    const [q, setQ] = useState('');
    const [history, setHistory] = useState<RememberedColumn[] | null>(null);
    const [recipes, setRecipes] = useState<MintedRecipe[]>([]);
    useEscapeLayer(true, onCancel);
    const load = useCallback(async () => {
        try {
            const [h, m] = await Promise.all([workshopApi.history(genre, q), workshopApi.recipes(genre)]);
            setHistory(h.history);
            setRecipes(m.recipes);
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    }, [genre, q, flash]);
    useEffect(() => { void load(); }, [load]);
    const forget = async (entry: RememberedColumn) => {
        if (!window.confirm(t('workshop.history_forget_confirm', { label: entry.label || t('workshop.history_unnamed') })))
            return;
        try {
            await workshopApi.forgetHistory(entry.id);
            await load();
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    };
    const needle = q.trim().toLowerCase();
    const shownRecipes = recipes.filter((r) => !needle
        || r.label.toLowerCase().includes(needle) || JSON.stringify(r.change).toLowerCase().includes(needle));
    const line = (key: string, label: string, change: Change, recipe: string, onForget?: () => void) => (<div key={key} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto auto', gap: 10, alignItems: 'center',
            padding: '8px 0', borderTop: `1px solid ${cream(0.1)}` }}>
      <div style={{ minWidth: 0 }}>
        <div style={{ font: `13px ${sans}`, color: CREAM }}>{label || t('workshop.history_unnamed')}</div>
        <div style={{ font: `10px/1.5 ${mono}`, color: cream(0.5) }}>{changeSummary(base, change).join(' · ')}</div>
        {recipe && (<div style={{ font: `10px/1.5 ${mono}`, color: recipe === base?.base_recipe_id ? cream(0.35) : AMBER }}>
            {t('workshop.history_tried_on', { recipe })}
          </div>)}
      </div>
      <button type="button" onClick={() => onAdd(label, change)} style={{ ...ghostBtn, padding: '5px 10px' }}>
        {t('workshop.history_add')}
      </button>
      {onForget ? (<button type="button" title={t('workshop.history_forget')} onClick={onForget} style={{ ...ghostBtn, padding: '3px 8px' }}>✕</button>) : <span />}
    </div>);
    return (<div onClick={onCancel} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(8,6,5,.66)',
            display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div onClick={(e) => e.stopPropagation()} style={{ width: 'min(720px, 94vw)', maxHeight: '90vh', overflow: 'auto',
            background: '#161311', border: `1px solid ${cream(0.25)}`, borderRadius: 8, padding: '20px 22px', display: 'grid', gap: 14 }}>
        <div style={{ font: `500 22px ${serif}`, color: CREAM }}>{t('workshop.history_title')}</div>
        <div style={{ font: `12px/1.6 ${sans}`, color: cream(0.55) }}>{t('workshop.history_hint')}</div>
        <input value={q} placeholder={t('workshop.history_filter')} onChange={(e) => setQ(e.target.value)} style={fieldInput}/>
        {shownRecipes.length > 0 && (<section>
            <div style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42), marginBottom: 6 }}>{t('workshop.history_recipes')}</div>
            {shownRecipes.map((r) => line(r.id, r.label, r.change, r.base_recipe_id))}
          </section>)}
        <section>
          <div style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42), marginBottom: 6 }}>{t('workshop.history_columns')}</div>
          {history !== null && history.length === 0 && (<div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.history_empty')}</div>)}
          {(history ?? []).map((h) => line(h.id, h.label, h.change, h.base_recipe_id, () => void forget(h)))}
        </section>
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <button type="button" onClick={onCancel} style={ghostBtn}>{t('workshop.cancel')}</button>
        </div>
      </div>
    </div>);
}
function NameSelect({ label, value, base, options, onPick }: {
    label: string;
    value: string;
    base: string;
    options: string[];
    onPick: (value: string) => void;
}) {
    const names = [base, ...options.filter((o) => o !== base)];
    return (<label style={{ display: 'grid', gap: 2 }}>
      <span style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{label}</span>
      <select value={value} onChange={(e) => onPick(e.target.value)} style={{ ...fieldInput, background: '#161311', color: value !== base ? AMBER : CREAM, font: `12px ${mono}`,
            cursor: 'pointer' }}>
        {names.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
    </label>);
}
function FilePicker({ kind, files, taken, onPick, onHide, onClose }: {
    kind: 'loras' | 'models';
    files: Files | null;
    taken: Set<string>;
    onPick: (name: string) => void;
    onHide: (names: string[], hidden: boolean) => void;
    onClose: () => void;
}) {
    const [query, setQuery] = useState('');
    const [mode, setMode] = useState<'add' | 'manage'>('add');
    const all = files?.[kind] ?? [];
    const q = query.trim().toLowerCase();
    const match = (row: FileRow) => !q || row.file.toLowerCase().includes(q);
    const matching = all.filter(match);
    const addable = matching.filter((r) => !r.hidden && !taken.has(r.file));
    const shown = all.filter((r) => !r.hidden).length;
    const tab = (key: 'add' | 'manage', text: string) => (<button type="button" onClick={() => setMode(key)} style={{ ...ghostBtn, padding: '4px 11px', font: `600 8.5px ${mono}`,
            ...(mode === key ? { background: CREAM, color: INK, borderColor: CREAM } : {}) }}>{text}</button>);
    const nameCell = (row: FileRow, alpha: number) => (<span title={row.file} style={{ font: `12px ${mono}`, color: cream(alpha), overflow: 'hidden',
            textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{shortName(row.file)}</span>);
    return (<div style={{ border: `1px solid ${cream(0.22)}`, borderRadius: 6, padding: 12, display: 'grid', gap: 9, background: '#120f0d' }}>
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        {tab('add', kind === 'loras' ? t('workshop.mode_add') : t('workshop.pick_model'))}
        {tab('manage', t('workshop.mode_manage'))}
        <div style={{ flex: 1 }}/>
        <button type="button" onClick={onClose} style={{ ...ghostBtn, padding: '3px 8px' }}>✕</button>
      </div>
      {!files?.reported ? (<div style={{ font: `10.5px/1.6 ${mono}`, color: AMBER }}>{t('workshop.not_reported')}</div>) : (<>
          <input autoFocus value={query} placeholder={t('workshop.search_files')} onChange={(e) => setQuery(e.target.value)} style={{ ...fieldInput, marginTop: 0, font: `12px ${mono}` }}/>
          {mode === 'add' ? (<div style={{ display: 'grid', gap: 2, maxHeight: 280, overflow: 'auto' }}>
              {addable.length === 0 && <div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.no_files')}</div>}
              {kind === 'loras' && (<button type="button" onClick={() => window.dispatchEvent(new Event(OPEN_POD_LORAS))} style={{ ...ghostBtn, order: 1, justifySelf: 'start', marginTop: 6, padding: '3px 9px', font: `600 8.5px ${mono}` }}>
                  {t('workshop.more_loras')}
                </button>)}
              {addable.map((row) => (<button key={row.file} type="button" onClick={() => onPick(row.file)} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: 8, alignItems: 'center',
                        textAlign: 'left', cursor: 'pointer', background: 'transparent', border: 'none',
                        borderBottom: `1px solid ${cream(0.06)}`, padding: '6px 2px', color: CREAM }}>
                  {nameCell(row, 0.9)}
                  <span style={{ font: `600 8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.5) }}>
                    {kind === 'loras' ? t('workshop.add') : t('workshop.use')}
                  </span>
                </button>))}
            </div>) : (<>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <span style={{ font: `10px ${mono}`, color: cream(0.55), flex: 1 }}>
                  {t('workshop.manage_counts', { shown, hidden: all.length - shown })}
                </span>
                <button type="button" onClick={() => onHide(matching.filter((r) => r.hidden).map((r) => r.file), false)} style={{ ...ghostBtn, padding: '3px 9px', font: `600 8px ${mono}` }}>{t('workshop.show_all')}</button>
                <button type="button" onClick={() => onHide(matching.filter((r) => !r.hidden).map((r) => r.file), true)} style={{ ...ghostBtn, padding: '3px 9px', font: `600 8px ${mono}` }}>{t('workshop.hide_all')}</button>
              </div>
              <div style={{ font: `9.5px/1.5 ${mono}`, color: cream(0.4) }}>{t('workshop.manage_hint')}</div>
              <div style={{ display: 'grid', gap: 2, maxHeight: 320, overflow: 'auto' }}>
                {matching.length === 0 && <div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.no_files')}</div>}
                {matching.map((row) => (<label key={row.file} style={{ display: 'grid', gridTemplateColumns: 'repeat(1, auto) minmax(0, 1fr)', gap: 9,
                        alignItems: 'center', cursor: 'pointer', padding: '5px 2px', borderBottom: `1px solid ${cream(0.06)}` }}>
                    <input type="checkbox" checked={!row.hidden} onChange={() => onHide([row.file], !row.hidden)}/>
                    {nameCell(row, row.hidden ? 0.4 : 0.9)}
                  </label>))}
              </div>
            </>)}
          <div style={{ font: `9px ${mono}`, color: cream(0.35) }}>
            {t('workshop.reported', { when: files.reported_at ? new Date(files.reported_at).toLocaleString() : '—' })}
          </div>
        </>)}
    </div>);
}
function MintDialog({ column, base, gridId, onCancel, onMinted }: {
    column: Column;
    base: Stack | null;
    gridId: string;
    onCancel: () => void;
    onMinted: (grid: Grid) => void;
}) {
    const { flash, reloadMeta } = useStore();
    const [label, setLabel] = useState(column.label);
    const [busy, setBusy] = useState(false);
    useEscapeLayer(true, onCancel);
    const mint = async () => {
        if (!label.trim())
            return;
        setBusy(true);
        try {
            const out = await workshopApi.mint(gridId, column.key, label.trim());
            reloadMeta();
            flash(t('workshop.minted', { label: out.recipe.label }));
            onMinted(out.grid);
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setBusy(false);
        }
    };
    return (<div onClick={onCancel} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(8,6,5,.66)',
            display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div onClick={(e) => e.stopPropagation()} style={{ width: 'min(560px, 92vw)', background: '#161311',
            border: `1px solid ${cream(0.25)}`, borderRadius: 8, padding: '20px 22px', display: 'grid', gap: 14 }}>
        <div style={{ font: `500 22px ${serif}`, color: CREAM }}>{t('workshop.mint_title')}</div>
        <div style={{ font: `12px/1.6 ${sans}`, color: cream(0.62) }}>
          {t('workshop.mint_hint', { recipe: base?.base_recipe_id ?? '—' })}
        </div>
        <div style={{ font: `10.5px/1.5 ${mono}`, color: AMBER }}>{changeSummary(base, column.change).join(' · ')}</div>
        <input autoFocus value={label} maxLength={80} placeholder={t('workshop.mint_placeholder')} onChange={(e) => setLabel(e.target.value)} onKeyDown={(e) => {
            if (e.key === 'Enter' && !busy)
                void mint();
        }} style={fieldInput}/>
        <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
          <button type="button" onClick={onCancel} style={ghostBtn}>{t('workshop.cancel')}</button>
          <button type="button" disabled={busy || !label.trim()} onClick={() => void mint()} style={{ ...primaryBtn, opacity: busy || !label.trim() ? 0.4 : 1 }}>{t('workshop.mint')}</button>
        </div>
      </div>
    </div>);
}
export const KINDS: GridKind[] = ['set', 'card', 'outfit', 'prompt'];
export const kindName = (kind: GridKind, vocab: {
    noun_plural: string;
    outfit_noun: string;
} | null) => (kind === 'set' ? t('workshop.kind_set') : kind === 'prompt' ? t('workshop.kind_prompt')
    : kind === 'card' ? vocab?.noun_plural ?? '' : vocab?.outfit_noun ?? '').toUpperCase();
function randomOf<T>(items: T[], count: number): T[] {
    const pool = [...items];
    for (let i = pool.length - 1; i > 0; i -= 1) {
        const j = Math.floor(Math.random() * (i + 1));
        [pool[i], pool[j]] = [pool[j]!, pool[i]!];
    }
    return pool.slice(0, Math.max(0, count));
}
const MAX_ROWS = 100;
export function NewGrid({ genre, kind: first = 'set', copyFrom, onCancel, onCreated }: {
    genre: string;
    kind?: GridKind;
    copyFrom?: Grid;
    onCancel: () => void;
    onCreated: (id: string) => void;
}) {
    const { vocab } = useStore();
    const [kind, setKind] = useState<GridKind>(first);
    const tabs = (<div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
      {KINDS.map((k) => (<button key={k} type="button" onClick={() => setKind(k)} style={{ ...ghostBtn, padding: '5px 11px', font: `600 8.5px ${mono}`,
                ...(k === kind ? { background: cream(0.12), color: CREAM } : {}) }}>
          {kindName(k, vocab)}
        </button>))}
    </div>);
    if (kind === 'prompt') {
        return <PromptPicker tabs={tabs} genre={genre} copyFrom={copyFrom} onCancel={onCancel} onCreated={onCreated}/>;
    }
    return kind === 'set'
        ? <SetPicker tabs={tabs} genre={genre} copyFrom={copyFrom} onCancel={onCancel} onCreated={onCreated}/>
        : <SubjectPicker key={kind} tabs={tabs} genre={genre} kind={kind} copyFrom={copyFrom} onCancel={onCancel} onCreated={onCreated}/>;
}
const promptLines = (text: string) => text.split('\n').map((l) => l.trim()).filter(Boolean);
export function PromptRowsForm({ text, onText }: {
    text: string;
    onText: (text: string) => void;
}) {
    const caption = { font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) };
    const count = promptLines(text).length;
    return (<div style={{ display: 'grid', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
        <span style={caption}>{t('workshop.prompt_lines')}</span>
        <div style={{ flex: 1 }}/>
        <span style={{ font: `10px ${mono}`, color: count > MAX_ROWS ? '#E0857B' : cream(0.6) }}>
          {t('workshop.prompt_count', { count })}
        </span>
      </div>
      <textarea value={text} onChange={(e) => onText(e.target.value)} rows={8} spellCheck placeholder={t('workshop.prompt_placeholder')} style={{ ...fieldInput, marginTop: 0, font: `13px/1.55 ${sans}`, resize: 'vertical', minHeight: 140 }}/>
    </div>);
}
function PromptPicker({ tabs, genre, copyFrom, onCancel, onCreated }: {
    tabs: React.ReactNode;
    genre: string;
    copyFrom?: Grid;
    onCancel: () => void;
    onCreated: (id: string) => void;
}) {
    const { flash } = useStore();
    const [text, setText] = useState('');
    const [busy, setBusy] = useState(false);
    useEscapeLayer(true, onCancel);
    const count = promptLines(text).length;
    const blocked = !count || count > MAX_ROWS || busy;
    const create = async () => {
        if (blocked)
            return;
        setBusy(true);
        try {
            const title = copyFrom ? t('workshop.duplicate_title', { title: copyFrom.title, set: t('workshop.kind_prompt') }).slice(0, 120) : undefined;
            const grid = await workshopApi.createPromptGrid(genre, text, title);
            if (copyFrom) {
                await workshopApi.patchGrid(grid.id, {
                    column_defs: copyFrom.columns.map((c) => ({ key: c.key, label: c.label, change: c.change })),
                });
            }
            if (grid.refused?.length)
                flash(grid.refused.map((r) => r.reason).join(' · '));
            onCreated(grid.id);
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setBusy(false);
        }
    };
    return (<div style={{ border: `1px solid ${cream(0.2)}`, borderRadius: 10, padding: '16px 18px', display: 'grid', gap: 14 }}>
      {tabs}
      <div style={{ font: `12px/1.6 ${sans}`, color: cream(0.6) }}>
        {t('workshop.kind_hint_prompt')}
      </div>
      <PromptRowsForm text={text} onText={setText}/>
      <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
        <button type="button" onClick={onCancel} style={ghostBtn}>{t('workshop.cancel')}</button>
        <button type="button" disabled={blocked} onClick={() => void create()} style={{ ...primaryBtn, opacity: blocked ? 0.4 : 1, cursor: blocked ? 'not-allowed' : 'pointer' }}>
          {copyFrom ? t('workshop.duplicate_create') : t('workshop.create_grid')}
        </button>
      </div>
    </div>);
}
function SubjectPicker({ tabs, genre, kind, copyFrom, onCancel, onCreated }: {
    tabs: React.ReactNode;
    genre: string;
    kind: 'card' | 'outfit';
    copyFrom?: Grid;
    onCancel: () => void;
    onCreated: (id: string) => void;
}) {
    const { flash, vocab } = useStore();
    const [subjects, setSubjects] = useState<Subject[] | null>(null);
    const [failed, setFailed] = useState('');
    const [picked, setPicked] = useState<Set<string>>(new Set());
    const [count, setCount] = useState('5');
    const [groups, setGroups] = useState('2');
    const [busy, setBusy] = useState(false);
    useEscapeLayer(true, onCancel);
    useEffect(() => {
        workshopApi.subjects(genre, kind)
            .then((r) => setSubjects(r.subjects))
            .catch((e) => { setSubjects([]); setFailed(String((e as Error)?.message ?? e)); });
    }, [genre, kind]);
    const grouped = useMemo(() => {
        const out = new Map<string, Subject[]>();
        for (const s of subjects ?? [])
            out.set(s.card_id, [...(out.get(s.card_id) ?? []), s]);
        return [...out.entries()];
    }, [subjects]);
    const toggle = (ids: string[]) => setPicked((old) => {
        const next = new Set(old);
        const on = ids.every((id) => next.has(id));
        for (const id of ids) {
            if (on)
                next.delete(id);
            else
                next.add(id);
        }
        return next;
    });
    const howMany = (text: string) => Math.max(0, Math.min(MAX_ROWS, parseInt(text, 10) || 0));
    const pickRandom = () => setPicked(new Set(randomOf(subjects ?? [], howMany(count)).map((s) => s.id)));
    const pickGroups = () => setPicked(new Set(randomOf(grouped, howMany(groups)).flatMap(([, items]) => items.map((s) => s.id)).slice(0, MAX_ROWS)));
    const rowIds = (subjects ?? []).filter((s) => picked.has(s.id)).map((s) => s.id);
    const blocked = !rowIds.length || rowIds.length > MAX_ROWS || busy;
    const create = async () => {
        if (blocked)
            return;
        setBusy(true);
        try {
            const noun = kindName(kind, vocab);
            const title = copyFrom
                ? t('workshop.duplicate_title', { title: copyFrom.title, set: noun })
                : t('workshop.subject_grid_title', { noun, count: rowIds.length });
            const grid = await workshopApi.createSubjectGrid(genre, kind, rowIds, title.slice(0, 120));
            if (copyFrom) {
                await workshopApi.patchGrid(grid.id, {
                    column_defs: copyFrom.columns.map((c) => ({ key: c.key, label: c.label, change: c.change })),
                });
            }
            onCreated(grid.id);
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setBusy(false);
        }
    };
    const countInput = (value: string, set: (v: string) => void) => (<input value={value} inputMode="numeric" aria-label={t('workshop.random_count')} onChange={(e) => set(e.target.value)} style={{ ...fieldInput, marginTop: 0, width: 56, font: `12px ${mono}`, textAlign: 'center' }}/>);
    const small = { ...ghostBtn, padding: '5px 11px', font: `600 8.5px ${mono}` };
    const tile = (s: Subject) => {
        const on = picked.has(s.id);
        const ratio = s.width && s.height ? s.width / s.height : 2 / 3;
        return (<button key={s.id} type="button" title={s.name} aria-pressed={on} onClick={() => toggle([s.id])} style={{ padding: 0, cursor: 'pointer', background: 'transparent', borderRadius: 3, overflow: 'hidden', flex: 'none',
                border: 'none', outline: on ? `2px solid ${CREAM}` : `1px solid ${cream(0.12)}`, outlineOffset: on ? -2 : -1,
                opacity: on || !picked.size ? 1 : 0.55 }}>
        <Frame src={s.file_path} seed={s.id} tier="wall" fit="cover" style={{ height: 120, width: Math.round(120 * ratio) }}/>
      </button>);
    };
    return (<div style={{ border: `1px solid ${cream(0.2)}`, borderRadius: 10, padding: '16px 18px', display: 'grid', gap: 14 }}>
      {tabs}
      <div style={{ font: `12px/1.6 ${sans}`, color: cream(0.6) }}>
        {t(kind === 'card' ? 'workshop.kind_hint_card' : 'workshop.kind_hint_outfit', kind === 'card' ? { noun: vocab?.noun_plural ?? '' } : { noun: vocab?.noun_plural ?? '', outfit: vocab?.outfit_noun ?? '' })}
      </div>

      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        {countInput(count, setCount)}
        <button type="button" onClick={pickRandom} style={small}>{t('workshop.random_pick')}</button>
        {kind === 'outfit' && (<>
            <span style={{ width: 12 }}/>
            {countInput(groups, setGroups)}
            <button type="button" onClick={pickGroups} style={small}>
              {t('workshop.random_groups', { noun: (vocab?.noun_plural ?? '').toUpperCase(), outfit: (vocab?.outfit_noun ?? '').toUpperCase() })}
            </button>
          </>)}
        <div style={{ flex: 1 }}/>
        <span style={{ font: `10px ${mono}`, color: rowIds.length > MAX_ROWS ? '#E0857B' : cream(0.6) }}>
          {t('workshop.rows_selected', { count: rowIds.length })}
        </span>
        <button type="button" disabled={!picked.size} onClick={() => setPicked(new Set())} style={{ ...small, opacity: picked.size ? 1 : 0.4 }}>{t('workshop.clear_selection')}</button>
      </div>

      <div style={{ maxHeight: '52vh', overflow: 'auto', display: 'grid', gap: 12 }}>
        {subjects === null && <div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.loading')}</div>}
        {failed && <div style={{ font: `11px ${mono}`, color: '#E0857B' }}>{t('workshop.subjects_failed', { reason: failed })}</div>}
        {!failed && subjects?.length === 0 && <div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.no_subjects')}</div>}
        {kind === 'card'
            ? <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>{(subjects ?? []).map(tile)}</div>
            : grouped.map(([cardId, items]) => (<div key={cardId} style={{ display: 'grid', gap: 6 }}>
              <button type="button" onClick={() => toggle(items.map((s) => s.id))} style={{ textAlign: 'left', cursor: 'pointer', background: 'transparent', border: 'none', padding: 0,
                    color: CREAM, font: `500 15px ${serif}`, width: 'fit-content' }}>
                {items[0]?.card_name}
              </button>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>{items.map(tile)}</div>
            </div>))}
      </div>

      <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
        <button type="button" onClick={onCancel} style={ghostBtn}>{t('workshop.cancel')}</button>
        <button type="button" disabled={blocked} onClick={() => void create()} style={{ ...primaryBtn, opacity: blocked ? 0.4 : 1, cursor: blocked ? 'not-allowed' : 'pointer' }}>
          {copyFrom ? t('workshop.duplicate_create') : t('workshop.create_grid')}
        </button>
      </div>
    </div>);
}
function SetPicker({ tabs, genre, copyFrom, onCancel, onCreated }: {
    tabs: React.ReactNode;
    genre: string;
    copyFrom?: Grid;
    onCancel: () => void;
    onCreated: (id: string) => void;
}) {
    const { flash } = useStore();
    const [query, setQuery] = useState('');
    const [sets, setSets] = useState<SetOption[] | null>(null);
    const [picked, setPicked] = useState<SetOption | null>(null);
    const inline = Boolean(copyFrom);
    const [listOpen, setListOpen] = useState(inline);
    const [busy, setBusy] = useState(false);
    const timer = useRef<number | null>(null);
    useEscapeLayer(true, useCallback(() => (listOpen ? setListOpen(false) : onCancel()), [listOpen, onCancel]));
    useEffect(() => {
        if (timer.current)
            window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => {
            workshopApi.sets(genre, query)
                .then((r) => setSets(r.sets)).catch(() => setSets([]));
        }, 180);
        return () => {
            if (timer.current)
                window.clearTimeout(timer.current);
        };
    }, [genre, query]);
    const create = async () => {
        if (!picked)
            return;
        setBusy(true);
        try {
            const grid = await workshopApi.createGrid(genre, picked.id, copyFrom ? t('workshop.duplicate_title', { title: copyFrom.title, set: picked.title || '—' }).slice(0, 120) : undefined);
            if (copyFrom) {
                await workshopApi.patchGrid(grid.id, {
                    column_defs: copyFrom.columns.map((c) => ({ key: c.key, label: c.label, change: c.change })),
                });
            }
            onCreated(grid.id);
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
        finally {
            setBusy(false);
        }
    };
    const setName = (s: SetOption) => t('workshop.set_option', { title: s.title, no: String(s.set_no ?? '—') });
    return (<div style={{ border: `1px solid ${cream(0.2)}`, borderRadius: 10, padding: '16px 18px', display: 'grid', gap: 14 }}>
      {tabs}
      <div style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>
        {copyFrom ? t('workshop.duplicate_pick', { count: copyFrom.columns.length }) : t('workshop.pick_set')}
      </div>

      <div style={{ position: 'relative' }}>
        <button type="button" onClick={() => setListOpen(!listOpen)} style={{ width: '100%', textAlign: 'left', cursor: 'pointer', background: '#161311', color: CREAM,
            border: `1px solid ${cream(0.22)}`, borderRadius: 6, padding: '10px 12px', font: `13px ${mono}`,
            display: 'flex', gap: 10, alignItems: 'center' }}>
          <span style={{ flex: 1 }}>{picked ? setName(picked) : t('workshop.choose_set')}</span>
          <span style={{ color: cream(0.5) }}>▾</span>
        </button>
        {listOpen && (<div style={{ ...(inline ? { marginTop: 4 } : { position: 'absolute', left: 0, right: 0, top: 'calc(100% + 4px)' }), zIndex: 30,
                background: '#161311', border: `1px solid ${cream(0.25)}`, borderRadius: 6,
                boxShadow: '0 16px 48px rgba(0,0,0,.55)', padding: 10, display: 'grid', gap: 8 }}>
            <input autoFocus value={query} placeholder={t('workshop.search_sets')} onChange={(e) => setQuery(e.target.value)} style={{ ...fieldInput, marginTop: 0, font: `12px ${mono}` }}/>
            <div style={{ maxHeight: inline ? '46vh' : 420, overflow: 'auto', display: 'grid', gap: 4 }}>
              {sets === null && <div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.loading')}</div>}
              {sets?.length === 0 && <div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.no_sets')}</div>}
              {sets?.map((s) => (<button key={s.id} type="button" onClick={() => { setPicked(s); setListOpen(false); }} style={{ textAlign: 'left', cursor: 'pointer', color: CREAM, padding: '8px 10px', borderRadius: 5,
                    background: picked?.id === s.id ? cream(0.08) : 'transparent', border: `1px solid ${cream(0.08)}`,
                    display: 'grid', gap: 6 }}>
                  <div style={{ display: 'flex', gap: 10, alignItems: 'baseline' }}>
                    <span style={{ font: `500 16px ${serif}` }}>{s.title || '—'}</span>
                    <span style={{ font: `10px ${mono}`, color: cream(0.5) }}>
                      {t('workshop.set_meta', { no: String(s.set_no ?? '—'), shots: s.shots })}
                    </span>
                  </div>
                  <Strip strip={s.strip} seed={s.id} height={54}/>
                </button>))}
            </div>
          </div>)}
      </div>

      {picked && (<div style={{ display: 'grid', gap: 8 }}>
          <Strip strip={picked.strip} seed={picked.id} height={150}/>
          <div style={{ font: `10.5px ${mono}`, color: cream(0.55) }}>
            {copyFrom ? t('workshop.duplicate_hint', { shots: picked.shots, count: copyFrom.columns.length })
                : t('workshop.picked_hint', { shots: picked.shots })}
          </div>
        </div>)}

      <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
        <button type="button" onClick={onCancel} style={ghostBtn}>{t('workshop.cancel')}</button>
        <button type="button" disabled={!picked || busy} onClick={() => void create()} style={{ ...primaryBtn, opacity: !picked || busy ? 0.4 : 1, cursor: !picked || busy ? 'not-allowed' : 'pointer' }}>
          {copyFrom ? t('workshop.duplicate_create') : t('workshop.create_grid')}
        </button>
      </div>
    </div>);
}
function Strip({ strip, seed, height }: {
    strip: SetOption['strip'];
    seed: string;
    height: number;
}) {
    if (!strip.length) {
        return <div style={{ font: `10px ${mono}`, color: cream(0.35) }}>{t('workshop.no_frames')}</div>;
    }
    return (<div style={{ display: 'flex', gap: 4, overflow: 'hidden' }}>
      {strip.map((f, i) => {
            const ratio = f.width && f.height ? f.width / f.height : 2 / 3;
            return (<Frame key={i} src={f.file_path} seed={`${seed}${i}`} tier={height > 100 ? 'tile' : 'wall'} fit="cover" radius={2} style={{ height, width: Math.round(height * ratio), flex: 'none' }}/>);
        })}
    </div>);
}
