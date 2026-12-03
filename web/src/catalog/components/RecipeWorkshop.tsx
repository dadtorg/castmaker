import { useCallback, useEffect, useState } from 'react';
import { t } from '../i18n';
import { useStore } from '../store';
import { CREAM, cream, ghostBtn, mono, primaryBtn, sans, serif } from '../ui';
import { changeSummary, workshopApi, type GridKind, type GridSummary, type MintedRecipe } from '../workshop';
import { Frame } from './plate';
import { KINDS, NewGrid, WorkshopGrid, deleteGrid, kindName } from './WorkshopGrid';
const OPEN_KEY = 'castden.workshop.open_grid';
function readOpen(cat: string): string | null {
    try {
        return (JSON.parse(localStorage.getItem(OPEN_KEY) || '{}') as Record<string, string>)[cat] ?? null;
    }
    catch {
        return null;
    }
}
function writeOpen(cat: string, id: string | null): void {
    try {
        const all = JSON.parse(localStorage.getItem(OPEN_KEY) || '{}') as Record<string, string>;
        if (id)
            all[cat] = id;
        else
            delete all[cat];
        localStorage.setItem(OPEN_KEY, JSON.stringify(all));
    }
    catch {
    }
}
export function RecipeWorkshop() {
    const { cat, flash, vocab } = useStore();
    const [open, setOpen] = useState<string | null>(() => readOpen(cat));
    const [grids, setGrids] = useState<GridSummary[] | null>(null);
    const [minted, setMinted] = useState<MintedRecipe[]>([]);
    const [creating, setCreating] = useState<GridKind | null>(null);
    const [menu, setMenu] = useState(false);
    const load = useCallback(async () => {
        try {
            const [g, m] = await Promise.all([workshopApi.grids(cat), workshopApi.recipes(cat)]);
            setGrids(g.grids);
            setMinted(m.recipes);
        }
        catch (e) {
            setGrids([]);
            flash(String((e as Error)?.message ?? e));
        }
    }, [cat, flash]);
    useEffect(() => { setOpen(readOpen(cat)); }, [cat]);
    useEffect(() => {
        if (!open)
            void load();
    }, [open, load]);
    const openGrid = (id: string | null) => {
        writeOpen(cat, id);
        setOpen(id);
    };
    const remove = async (grid: GridSummary) => {
        try {
            if (await deleteGrid(grid))
                void load();
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    };
    if (open)
        return <WorkshopGrid gridId={open} onBack={() => openGrid(null)} onOpen={openGrid}/>;
    return (<div style={{ display: 'grid', gap: 26 }}>
      <div style={{ display: 'flex', gap: 18, alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div style={{ flex: 1, minWidth: 280 }}>
          <div style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.title')}</div>
          <div style={{ font: `12px/1.6 ${sans}`, color: cream(0.6), marginTop: 6, maxWidth: 680 }}>{t('workshop.intro')}</div>
        </div>
        <div style={{ position: 'relative' }} onMouseEnter={() => setMenu(true)} onMouseLeave={() => setMenu(false)}>
          <button type="button" onClick={() => setMenu(!menu)} style={primaryBtn}>{t('workshop.new_grid')}</button>
          {menu && (<div style={{ position: 'absolute', right: 0, top: '100%', paddingTop: 4, zIndex: 41, minWidth: 190 }}>
              <div style={{ background: '#161311', border: `1px solid ${cream(0.25)}`, borderRadius: 6, padding: 4,
                boxShadow: '0 16px 48px rgba(0,0,0,.55)', display: 'grid' }}>
                {KINDS.map((kind) => (<button key={kind} type="button" onClick={() => { setMenu(false); setCreating(kind); }} style={{ textAlign: 'left', cursor: 'pointer', background: 'transparent', border: 'none',
                    color: CREAM, padding: '8px 10px', borderRadius: 4, font: `600 9px ${mono}`, letterSpacing: '.14em' }} onMouseEnter={(e) => { e.currentTarget.style.background = cream(0.08); }} onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}>
                    {kindName(kind, vocab)}
                  </button>))}
              </div>
            </div>)}
        </div>
      </div>

      {creating && (<NewGrid key={creating} genre={cat} kind={creating} onCancel={() => setCreating(null)} onCreated={(id) => { setCreating(null); openGrid(id); }}/>)}

      {grids === null && <div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.loading')}</div>}
      {grids?.length === 0 && !creating && (<div style={{ font: `11px ${mono}`, color: cream(0.4) }}>{t('workshop.no_grids')}</div>)}
      {grids && grids.length > 0 && (<div style={{ display: 'grid', gap: 14, gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))' }}>
          {grids.map((g) => (<div key={g.id} style={{ position: 'relative' }}>
              <button type="button" onClick={() => openGrid(g.id)} style={{ textAlign: 'left', cursor: 'pointer', background: 'transparent', padding: 0, width: '100%', height: '100%',
                    border: `1px solid ${cream(0.14)}`, borderRadius: 8, overflow: 'hidden', color: CREAM }}>
                <div style={{ height: 180, background: '#0e0c0b' }}>
                  <Frame src={g.cover} seed={g.id} tier="tile" fit="cover" style={{ width: '100%', height: '100%' }}/>
                </div>
                <div style={{ padding: '10px 12px 12px', display: 'grid', gap: 4 }}>
                  <div style={{ font: `500 18px ${serif}` }}>{g.title}</div>
                  <div style={{ font: `10px ${mono}`, color: cream(0.5), letterSpacing: '.06em' }}>
                    {g.kind === 'set'
                    ? t('workshop.card_line', { no: String(g.set_no ?? '—'), rows: g.rows, columns: g.columns })
                    : t('workshop.card_line_rows', { rows: g.rows, columns: g.columns })}
                  </div>
                  <div style={{ font: `10px ${mono}`, color: cream(0.62), letterSpacing: '.06em' }}>
                    {t('workshop.card_counts', {
                    done: g.counts.done, waiting: g.counts.queued + g.counts.running,
                    starred: g.counts.starred, failed: g.counts.error,
                })}
                  </div>
                </div>
              </button>
              <button type="button" onClick={() => void remove(g)} title={t('workshop.delete_grid')} aria-label={t('workshop.delete_grid')} style={{ ...ghostBtn, position: 'absolute', top: 8, right: 8, padding: '2px 7px', font: `600 9px ${mono}`,
                    background: 'rgba(14,12,11,.82)' }}>✕</button>
            </div>))}
        </div>)}

      <MintedList recipes={minted} onChanged={load}/>
    </div>);
}
function MintedList({ recipes, onChanged }: {
    recipes: MintedRecipe[];
    onChanged: () => void;
}) {
    const { flash, reloadMeta } = useStore();
    if (!recipes.length)
        return null;
    const archive = async (recipe: MintedRecipe) => {
        if (!window.confirm(t('workshop.archive_recipe_confirm', { label: recipe.label })))
            return;
        try {
            await workshopApi.archiveRecipe(recipe.id);
            reloadMeta();
            onChanged();
        }
        catch (e) {
            flash(String((e as Error)?.message ?? e));
        }
    };
    return (<section style={{ display: 'grid', gap: 10 }}>
      <div style={{ font: `10px ${mono}`, letterSpacing: '.2em', color: cream(0.42) }}>{t('workshop.minted_title')}</div>
      <div style={{ font: `12px/1.6 ${sans}`, color: cream(0.55) }}>{t('workshop.minted_hint')}</div>
      {recipes.map((r) => (<div key={r.id} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: 12, alignItems: 'center',
                padding: '10px 12px', border: `1px solid ${cream(0.12)}`, borderRadius: 6 }}>
          <div style={{ display: 'grid', gap: 3 }}>
            <div style={{ font: `500 17px ${serif}`, color: CREAM }}>{r.label}</div>
            <div style={{ font: `10px/1.5 ${mono}`, color: cream(0.55) }}>
              {t('workshop.minted_line', { base: r.base_recipe_id, id: r.id })}
            </div>
            <div style={{ font: `10px/1.5 ${mono}`, color: cream(0.7) }}>{changeSummary(null, r.change).join(' · ')}</div>
          </div>
          <button type="button" onClick={() => void archive(r)} style={ghostBtn}>{t('workshop.archive')}</button>
        </div>))}
    </section>);
}
