import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, api, collectExport, prepareExport } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import { castLookId, type Card, type WardrobeTile } from '../types';
import type { VariationKind } from '../rosterStats';
import { AMBER, CREAM, INK, PAPER, cream, mono, pillOff, pillOn, serif } from '../ui';
import { SkeletonGrid } from './bits';
import { contextMenu } from './ContextMenu';
import { LookLightbox, type LookSlide } from './LookLightbox';
import { pickCast } from './FilterBar';
import { NewCardDialog, VariationDialog, variationRows } from './NewCardDialog';
import { LookPicker, wardrobeRows } from './LookPicker';
import { Frame } from './plate';
import { LocationsWall, WALL_MODE_KEY } from './LocationsWall';
const WALL_VIEW_KEY = 'castden.wall_view';
type WallView = {
    sort: 'recent' | 'name' | 'cloth';
    clothDesc: boolean;
    windows: Record<string, number>;
};
let wallView: WallView | null = null;
function readWallView(): WallView {
    if (wallView)
        return wallView;
    try {
        const raw = JSON.parse(sessionStorage.getItem(WALL_VIEW_KEY) || 'null') as Partial<WallView> | null;
        wallView = {
            sort: raw?.sort === 'name' || raw?.sort === 'cloth' ? raw.sort : 'recent',
            clothDesc: raw?.clothDesc !== false,
            windows: raw?.windows && typeof raw.windows === 'object' ? raw.windows : {},
        };
    }
    catch {
        wallView = { sort: 'recent', clothDesc: true, windows: {} };
    }
    return wallView;
}
function writeWallView(next: WallView): void {
    wallView = next;
    try {
        sessionStorage.setItem(WALL_VIEW_KEY, JSON.stringify(next));
    }
    catch { }
}
const OFFICIAL = 'official';
const ROSTER = 'roster';
export function CardWall() {
    const { cards, vocab, cat, loaded, cardFilters, setCardFilters, setOpenCardId, mergeCard, flash } = useStore();
    const filters = cardFilters;
    const setFilters = (next: string[] | ((prev: string[]) => string[])) => setCardFilters(typeof next === 'function' ? next(cardFilters) : next);
    const w = 216;
    const h = 284;
    const allTags = useMemo(() => [...new Set(cards.flatMap((c) => c.tags))], [cards]);
    const [openTags, setOpenTags] = useState(false);
    const [primaryTags, foldedTags] = useMemo(() => [
        allTags.filter((tag) => tag === OFFICIAL || tag === ROSTER),
        allTags.filter((tag) => tag !== OFFICIAL && tag !== ROSTER),
    ], [allTags]);
    const [tagging, setTagging] = useState(false);
    const toggleOfficial = (card: Card) => {
        const official = card.tags.includes(OFFICIAL);
        const tags = [
            ...card.tags.filter((tag) => tag !== OFFICIAL && tag !== ROSTER),
            official ? ROSTER : OFFICIAL,
        ];
        mergeCard({ ...card, tags });
        api.patch<Card>(`/api/cards/${card.id}`, { base_rev: card.rev, tags })
            .then((saved) => mergeCard(saved))
            .catch(() => {
            mergeCard(card);
            flash(t('error.action_failed'));
        });
    };
    const [sort, setSort] = useState<'recent' | 'name' | 'cloth'>(() => readWallView().sort);
    const [clothDesc, setClothDesc] = useState(() => readWallView().clothDesc);
    const pickCloth = () => {
        if (sort === 'cloth')
            setClothDesc((d) => !d);
        else
            setSort('cloth');
    };
    const [mode, setMode] = useState<'cards' | 'wardrobe' | 'locations'>(() => {
        const kept = localStorage.getItem(WALL_MODE_KEY);
        if (kept === 'wardrobe')
            return 'wardrobe';
        if (kept === 'locations')
            return 'locations';
        return 'cards';
    });
    const [placeQuery, setPlaceQuery] = useState('');
    const pickMode = (next: 'cards' | 'wardrobe' | 'locations') => {
        localStorage.setItem(WALL_MODE_KEY, next);
        setMode(next);
    };
    const shown = useMemo(() => {
        const picked = filters.length
            ? cards.filter((c) => filters.some((t) => c.tags.includes(t)))
            : cards;
        const out = [...picked];
        const newest = (a: Card, b: Card) => (b.created_at || '').localeCompare(a.created_at || '');
        if (sort === 'name') {
            out.sort((a, b) => (a.name || '\uffff').localeCompare(b.name || '\uffff'));
        }
        else if (sort === 'cloth') {
            out.sort((a, b) => {
                const delta = (a.outfit_count || 0) - (b.outfit_count || 0);
                return (clothDesc ? -delta : delta) || newest(a, b);
            });
        }
        else {
            out.sort(newest);
        }
        return out;
    }, [cards, filters, sort, clothDesc]);
    const PAGE = 48;
    const sentinel = useRef<HTMLDivElement | null>(null);
    const filterKey = filters.join(',');
    const viewKey = `${cat}|${filterKey}|${sort}|${clothDesc ? 'desc' : 'asc'}`;
    const [limit, setLimit] = useState(() => Math.max(PAGE, readWallView().windows[viewKey] || PAGE));
    const lastView = useRef(viewKey);
    useEffect(() => {
        if (lastView.current === viewKey)
            return;
        lastView.current = viewKey;
        setLimit(Math.max(PAGE, readWallView().windows[viewKey] || PAGE));
    }, [viewKey]);
    useEffect(() => {
        const view = readWallView();
        writeWallView({ sort, clothDesc, windows: { ...view.windows, [viewKey]: limit } });
    }, [viewKey, sort, clothDesc, limit]);
    useEffect(() => {
        const el = sentinel.current;
        if (!el || limit >= shown.length)
            return;
        const io = new IntersectionObserver((entries) => {
            if (entries.some((e) => e.isIntersecting))
                setLimit((n) => n + PAGE);
        }, { rootMargin: '600px' });
        io.observe(el);
        return () => io.disconnect();
    }, [shown.length, limit]);
    const windowed = shown.slice(0, limit);
    const [newOpen, setNewOpen] = useState(false);
    const closeNew = useCallback(() => setNewOpen(false), []);
    const [madeId, setMadeId] = useState<string | null>(null);
    const made = madeId ? cards.find((card) => card.id === madeId) ?? null : null;
    const madeJob = made?.active_job && made.active_job.state !== 'error' ? made.active_job : null;
    useEffect(() => {
        if (madeId && made && !madeJob)
            setMadeId(null);
    }, [madeId, made, madeJob]);
    const newCard = () => {
        if (madeJob) {
            setOpenCardId(madeId);
            return;
        }
        setNewOpen(true);
    };
    const laneWord = madeJob
        ? (madeJob.lane === 'writer' ? t('action.writing') : t('action.rendering'))
        : null;
    const [exporting, setExporting] = useState(false);
    const exportWall = async () => {
        if (exporting)
            return;
        setExporting(true);
        try {
            const ready = await prepareExport('/api/cards/export', {
                category: cat,
                ids: shown.map((card) => card.id),
            });
            collectExport(ready);
            flash(t('wall.export_ready', { n: ready.count }));
        }
        catch (error) {
            flash(error instanceof ApiError ? error.message : t('error.action_failed'));
        }
        finally {
            setExporting(false);
        }
    };
    return (<div style={{ padding: '36px 48px 120px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <div style={{ font: `500 30px ${serif}` }}>
          {vocab?.wall_title}{' '}
          <span style={{ fontStyle: 'italic', color: cream(0.5) }}>— {vocab?.noun_plural}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          
          
          <div style={{ display: 'flex', gap: 5 }}>
            <div onClick={() => pickMode('cards')} style={mode === 'cards' ? pillOn : pillOff}>
              {vocab?.page_label}
            </div>
            <div onClick={() => pickMode('wardrobe')} style={mode === 'wardrobe' ? pillOn : pillOff}>
              {vocab?.wardrobe_label}
            </div>
            <div onClick={() => pickMode('locations')} style={mode === 'locations' ? pillOn : pillOff}>
              {t('places.wall')}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 5 }}>
            <div onClick={() => setSort('recent')} style={sort === 'recent' ? pillOn : pillOff}>
              {t('wall.sort_recent')}
            </div>
            <div onClick={() => setSort('name')} style={sort === 'name' ? pillOn : pillOff}>
              {t('wall.sort_name')}
            </div>
            
            <div onClick={pickCloth} title={t('wall.sort_wardrobe_hint')} style={sort === 'cloth' ? pillOn : pillOff}>
              {`${vocab?.outfit_noun.toUpperCase() ?? ''}S`} {sort === 'cloth' && !clothDesc ? '↑' : '↓'}
            </div>
          </div>
          
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.22em', color: cream(0.4) }}>
            {shown.length} {vocab?.page_label}
          </div>
          {mode === 'cards' && shown.length > 0 && (<div onClick={exportWall} title={t('wall.export_hint')} style={exporting
                ? { ...pillOff, color: AMBER, borderColor: 'rgba(217,164,65,.55)',
                    cursor: 'default', animation: 'catPulse 1.6s infinite' }
                : pillOff}>
              ↓ {exporting ? t('wall.export_working') : t('wall.export')}
            </div>)}
          <div onClick={newCard} title={laneWord ? t('newcard.open_launched') : undefined} style={{
            cursor: 'pointer', font: `8.5px ${mono}`, letterSpacing: '.2em',
            color: laneWord ? AMBER : INK,
            background: laneWord ? 'transparent' : AMBER,
            border: `1px solid ${laneWord ? 'rgba(217,164,65,.55)' : AMBER}`,
            padding: '6px 15px', borderRadius: 99, whiteSpace: 'nowrap',
            animation: laneWord ? 'catPulse 1.6s infinite' : undefined,
        }}>
            {laneWord ?? t('wall.new_cta', { subject: vocab?.noun.toUpperCase() ?? '' })}
          </div>
        </div>
      </div>

      {mode === 'locations' ? (<div style={{ display: 'flex', gap: 6, margin: '16px 0 30px', alignItems: 'center' }}>
        <input value={placeQuery} onChange={(e) => setPlaceQuery(e.target.value)} placeholder={t('places.search')} style={{
                width: 320, maxWidth: '100%', boxSizing: 'border-box', background: 'transparent',
                color: CREAM, border: `1px solid ${cream(0.2)}`, borderRadius: 99,
                font: `13px ${mono}`, padding: '6px 14px',
            }}/>
      </div>) : (<div style={{ display: 'flex', gap: 6, margin: '16px 0 30px', flexWrap: 'wrap', alignItems: 'center' }}>
        <div onClick={() => setFilters([])} style={filters.length === 0 ? pillOn : pillOff}>{t('wall.all')}</div>
        {(openTags ? [...primaryTags, ...foldedTags] : primaryTags).map((tag) => (<div key={tag} onClick={(event) => setFilters((f) => pickCast(f, tag, event.shiftKey))} style={filters.includes(tag) ? pillOn : pillOff}>
            {tag.toUpperCase()}
          </div>))}
        {foldedTags.length > 0 && (<div onClick={() => setOpenTags((open) => !open)} title={t('wall.more_tags_hint')} style={{ ...pillOff, color: cream(0.35) }}>
            {openTags ? '−' : `+${foldedTags.length}`}
          </div>)}

        
        <div style={{ width: 1, height: 15, background: cream(0.16), margin: '0 5px' }}/>
        <div onClick={() => setTagging((on) => !on)} title={t('wall.tag_hint')} style={tagging ? pillOn : pillOff}>
          ⌗ {tagging ? t('wall.tag_done') : t('wall.tag_official')}
        </div>
      </div>)}

      
      {tagging && (<div style={{ font: `italic 400 15px ${serif}`, color: cream(0.55), margin: '-16px 0 26px' }}>
          {t('wall.tag_mode_hint')}
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.16em', color: cream(0.35), marginLeft: 12 }}>
            {t('wall.tag_counts', {
                official: cards.filter((c) => c.tags.includes(OFFICIAL)).length,
            })}
          </span>
        </div>)}

      
      {!loaded && cards.length === 0 ? (<SkeletonGrid count={12} w={w} h={h} caption={1}/>) : mode === 'locations' ? (<LocationsWall query={placeQuery}/>) : mode === 'wardrobe' ? (<WardrobeWall shown={shown}/>) : (<div style={{ display: 'flex', flexWrap: 'wrap', gap: 28, alignItems: 'flex-start' }}>
        {windowed.map((card, i) => (<CardPrint key={card.id} card={card} w={w} h={h} lift={i % 2 ? 14 : 0} index={i} onPick={tagging ? () => toggleOfficial(card) : undefined}/>))}
        <div onClick={newCard} style={{
                cursor: 'pointer', border: `1px dashed ${cream(0.25)}`, width: w, height: h + 62,
                display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 7,
            }}>
          <span style={{ font: `300 30px ${serif}`, color: cream(laneWord ? 0.3 : 0.5) }}>+</span>
          <span style={{ font: `8.5px ${mono}`, letterSpacing: '.2em',
                color: laneWord ? AMBER : cream(0.4),
                animation: laneWord ? 'catPulse 1.6s infinite' : undefined }}>
            {laneWord ?? t('wall.new_tile', { subject: vocab?.noun.toUpperCase() ?? '' })}
          </span>
        </div>
      </div>)}

      
      <div ref={sentinel} style={{ height: 1 }}/>
      {mode === 'cards' && limit < shown.length && (<div style={{ textAlign: 'center', padding: '24px 0 0', font: `8.5px ${mono}`,
                letterSpacing: '.2em', color: cream(0.35) }}>
          {windowed.length} OF {shown.length}
        </div>)}

      {newOpen && <NewCardDialog onClose={closeNew} onLaunched={setMadeId}/>}

      {shown.length === 0 && cards.length > 0 && (<div style={{ textAlign: 'center', padding: '60px 0 20px' }}>
          <div style={{ font: `italic 400 20px ${serif}`, color: cream(0.5) }}>{t('wall.no_match')}</div>
          <div onClick={() => setFilters([])} style={{
                cursor: 'pointer', display: 'inline-block', marginTop: 12,
                font: `9px ${mono}`, letterSpacing: '.16em', color: '#EFE7DB',
                border: `1px solid ${cream(0.3)}`, padding: '6px 14px', borderRadius: 99,
            }}>{t('wall.clear_filters')}</div>
        </div>)}
    </div>);
}
const WARDROBE_TILE = 158;
const WARDROBE_TILE_MAX = 214;
const WARDROBE_GAP = 12;
const WARDROBE_MAX_COLS = 5;
const WARDROBE_RETRIES = 5;
const WARDROBE_RETRY_MAX_MS = 8000;
function bandCols(n: number) {
    const rows = Math.ceil(n / WARDROBE_MAX_COLS);
    return Math.ceil(n / rows);
}
export function WardrobeWall({ shown }: {
    shown: Card[];
}) {
    const { cat, vocab, setWriter, setOpenCardId, lookId, setLookId, action, flash, refresh } = useStore();
    const [loaded, setLoaded] = useState<{
        cat: string;
        outfits: WardrobeTile[];
    } | null>(null);
    const [failed, setFailed] = useState<string | null>(null);
    const outfits = loaded && loaded.cat === cat ? loaded.outfits : null;
    const loadedRef = useRef(loaded);
    loadedRef.current = loaded;
    const { cards } = useStore();
    useEffect(() => {
        let alive = true;
        let timer: ReturnType<typeof setTimeout> | undefined;
        const ask = (attempt: number) => {
            api
                .get<{
                outfits: WardrobeTile[];
            }>(`/api/wardrobe?category=${encodeURIComponent(cat)}`)
                .then((res) => {
                if (!alive)
                    return;
                setLoaded({ cat, outfits: res.outfits });
                setFailed(null);
            })
                .catch((error: unknown) => {
                if (!alive || loadedRef.current?.cat === cat)
                    return;
                if (error instanceof ApiError && error.status === 503 && attempt < WARDROBE_RETRIES) {
                    const wait = (error.retryAfter ?? 1) * 1000 * 2 ** attempt;
                    timer = setTimeout(() => ask(attempt + 1), Math.min(WARDROBE_RETRY_MAX_MS, wait));
                    return;
                }
                setFailed(cat);
            });
        };
        ask(0);
        return () => { alive = false; clearTimeout(timer); };
    }, [cat, cards]);
    const bands = useMemo(() => {
        if (!outfits)
            return [];
        const byCard = new Map<string, WardrobeTile[]>();
        for (const outfit of outfits) {
            const list = byCard.get(outfit.card_id);
            if (list)
                list.push(outfit);
            else
                byCard.set(outfit.card_id, [outfit]);
        }
        return shown
            .map((card) => ({ card, items: byCard.get(card.id) ?? [] }))
            .filter((band) => band.items.length > 0);
    }, [outfits, shown]);
    const slides: LookSlide[] = useMemo(() => bands.flatMap(({ card, items }) => items.flatMap((o) => o.current_render ? [{ id: o.id, cardId: card.id, owner: card.name, name: o.name,
            file: o.current_render.file_path, ready: !!card.age_ok }] : [])), [bands]);
    useEffect(() => {
        if (lookId && outfits && !slides.some((s) => s.id === lookId))
            setLookId(null);
    }, [lookId, outfits, slides, setLookId]);
    const tileMenu = (ev: React.MouseEvent, cardId: string, outfit: WardrobeTile, ready: boolean) => contextMenu(ev, [
        { label: t('menu.open'), onClick: () => setWriter({ cardId, outfitId: outfit.id }) },
        ready && { label: t('outfit.new_set'), onClick: () => setWriter({ cardId, outfitId: outfit.id, newSet: true }) },
        null,
        { label: t('action.archive'), confirm: true, onClick: () => {
                void action(() => api.del<{
                    cascade: string;
                }>(`/api/outfits/${outfit.id}`))
                    .then((res) => { if (res)
                    flash(res.cascade); });
            } },
    ]);
    const outfitNoun = (vocab?.outfit_noun ?? '').toUpperCase();
    if (!outfits) {
        if (failed === cat) {
            return (<div role="alert" style={{ textAlign: 'center', padding: '60px 0 20px', font: `italic 400 20px ${serif}`, color: AMBER }}>
          {t('error.could_not_load')}
        </div>);
        }
        return <SkeletonGrid count={18} w={WARDROBE_TILE} h={Math.round(WARDROBE_TILE * 1.33)} gap={WARDROBE_GAP} caption={1}/>;
    }
    if (bands.length === 0) {
        return (<div style={{ textAlign: 'center', padding: '60px 0 20px', font: `italic 400 20px ${serif}`, color: cream(0.5) }}>
        {t('wall.no_wardrobe')}
      </div>);
    }
    return (<div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', gap: '34px 26px' }}>
      {bands.map(({ card, items }) => {
            const cols = bandCols(items.length);
            const basis = cols * WARDROBE_TILE + (cols - 1) * WARDROBE_GAP;
            return (<section key={card.id} style={{
                    flex: `${cols} 1 ${basis}px`,
                    maxWidth: cols * WARDROBE_TILE_MAX + (cols - 1) * WARDROBE_GAP,
                    minWidth: 0,
                }}>
            
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, marginBottom: 9 }}>
              <div onClick={() => setOpenCardId(card.id)} onContextMenu={(ev) => contextMenu(ev, [
                    { label: t('menu.open'), onClick: () => setOpenCardId(card.id) },
                    null, ...wardrobeRows(card, vocab, { action, flash, refresh }),
                ])} title={card.name || undefined} style={{
                    cursor: 'pointer', font: `500 15px ${serif}`, color: CREAM,
                    whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                }}>
                {card.name || t('wall.unnamed')}
                {card.age != null ? `, ${card.age}` : ''}
              </div>
              {items.length > 1 && (<div style={{ marginLeft: 'auto', whiteSpace: 'nowrap',
                        font: `8px ${mono}`, letterSpacing: '.18em', color: cream(0.38) }}>
                  {items.length} {outfitNoun}S
                </div>)}
            </div>
            <div style={{ height: 1, background: cream(0.1), marginBottom: 13 }}/>
            <div style={{
                    display: 'grid',
                    gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
                    gap: WARDROBE_GAP,
                }}>
              {items.map((outfit) => (<OutfitPlate key={outfit.id} outfit={outfit} onOpen={() => (outfit.current_render
                        ? setLookId(outfit.id)
                        : setWriter({ cardId: card.id, outfitId: outfit.id }))} onMenu={(ev) => tileMenu(ev, card.id, outfit, !!card.age_ok)}/>))}
            </div>
          </section>);
        })}
      {lookId && <LookLightbox slides={slides} lookId={lookId}/>}
    </div>);
}
function OutfitPlate({ outfit, onOpen, onMenu, }: {
    outfit: WardrobeTile;
    onOpen: () => void;
    onMenu: (ev: React.MouseEvent) => void;
}) {
    const busy = outfit.active_job && outfit.active_job.state !== 'error' ? outfit.active_job : null;
    const tint = outfit.pieces?.length ? outfit.pieces.map((p) => p.color).filter(Boolean).join(' · ') : outfit.color;
    return (<div onClick={onOpen} onContextMenu={onMenu} style={{ cursor: 'pointer', minWidth: 0 }}>
      <Frame src={outfit.current_render?.file_path} seed={outfit.id + outfit.name} alt={outfit.name} tier="wall" radius={6} style={{ width: '100%', aspectRatio: '3 / 4', border: `1px solid ${cream(0.12)}` }}>
        {busy && (<span style={{
                position: 'absolute', bottom: 7, left: 7, font: `8px ${mono}`, letterSpacing: '.1em',
                color: 'rgba(255,255,255,.9)', background: 'rgba(10,8,7,.5)',
                border: '1px solid rgba(255,255,255,.2)', padding: '3px 7px', borderRadius: 99,
                animation: 'catPulse 1.6s infinite',
            }}>
            {busy.lane === 'writer' ? t('action.writing') : t('action.rendering')}
          </span>)}
      </Frame>
      
      <div title={outfit.name || undefined} style={{
            font: `12.5px ${serif}`, color: CREAM, marginTop: 9,
            display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical',
            overflow: 'hidden', overflowWrap: 'anywhere',
        }}>
        {outfit.name || t('wall.unnamed')}
      </div>
      {tint && (<div style={{ font: `8px ${mono}`, letterSpacing: '.14em', color: cream(0.38), marginTop: 3 }}>
          {tint.toUpperCase()}
        </div>)}
    </div>);
}
function CardPrint({ card, w, h, lift, index, onPick }: {
    card: Card;
    w: number;
    h: number;
    lift: number;
    index: number;
    onPick?: () => void;
}) {
    const outfitNoun = (useStore().vocab?.outfit_noun ?? '').toUpperCase();
    const { setOpenCardId, setWriter, action, flash, refresh, vocab } = useStore();
    const [picking, setPicking] = useState(false);
    const [varying, setVarying] = useState<VariationKind | null>(null);
    const busy = card.active_job && card.active_job.state !== 'error' ? card.active_job : null;
    const official = card.tags.includes(OFFICIAL);
    const run = { action, flash, refresh };
    const look = castLookId(card);
    const wardrobe = wardrobeRows(card, vocab, run, () => setPicking(true));
    const variation = variationRows(card, vocab, setVarying);
    return (<>
    {varying && <VariationDialog card={card} which={varying} onClose={() => setVarying(null)}/>}
    {picking && <LookPicker card={card} onClose={() => setPicking(false)} onManual={() => { setPicking(false); setOpenCardId(card.id); }}/>}
    <div onClick={() => (onPick ? onPick() : setOpenCardId(card.id))} onContextMenu={onPick ? undefined : (ev) => contextMenu(ev, [
            { label: t('menu.open'), onClick: () => setOpenCardId(card.id) },
            !!card.age_ok && !!look && { label: t('outfit.new_set'),
                onClick: () => setWriter({ cardId: card.id, outfitId: look!, newSet: true }) },
            ...(wardrobe.length ? [null, ...wardrobe] : []),
            ...(variation.length ? [null, ...variation] : []),
            null,
            { label: t('action.archive'), confirm: true, onClick: () => {
                    void action(() => api.del<{
                        cascade: string;
                    }>(`/api/cards/${card.id}`)).then((res) => { if (res)
                        flash(res.cascade); });
                } },
        ])} style={{
            cursor: 'pointer', background: PAPER, padding: '12px 12px 0',
            boxShadow: '0 14px 30px rgba(0,0,0,.5)', position: 'relative', top: lift,
            transform: `rotate(${[-1.4, 0.8, -0.6, 1.2][Math.abs(card.id.charCodeAt(5) || 0) % 4]}deg)`,
            ...(onPick && !official ? { opacity: 0.42 } : null),
            ...(onPick && official ? { outline: `3px solid ${AMBER}`, outlineOffset: 3 } : null),
        }}>
      <Frame src={card.current_render?.file_path} seed={card.id + card.name} alt={card.name} eager={index < 5} tier="tile" style={{ width: w, height: h }}>
        {busy && (<span style={{
                position: 'absolute', bottom: 8, left: 8, font: `8px ${mono}`, letterSpacing: '.1em',
                color: 'rgba(255,255,255,.9)', background: 'rgba(10,8,7,.5)',
                border: '1px solid rgba(255,255,255,.2)', padding: '3px 7px', borderRadius: 99,
                animation: 'catPulse 1.6s infinite',
            }}>
            {busy.lane === 'writer' ? t('action.writing') : t('action.rendering')}
          </span>)}
      </Frame>
      <div style={{ padding: '11px 4px 15px', textAlign: 'center' }}>
        <div style={{ font: `italic 500 15px ${serif}`, color: '#2A241E' }}>
          {card.name || <span style={{ color: '#8A8177' }}>{t('wall.unnamed')}</span>}
        </div>
        
        <div style={{ font: `8.5px ${mono}`, letterSpacing: '.14em', color: '#8A8177', marginTop: 4 }}>
          {card.look || '—'}
        </div>
        <div style={{ font: `8.5px ${mono}`, letterSpacing: '.14em', color: '#A9A096', marginTop: 3 }}>
          {card.outfit_count} {outfitNoun}
          {card.outfit_count === 1 ? '' : 'S'}
        </div>
      </div>
    </div>
    </>);
}
