import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { useStore } from '../store';
import type { Card, Outfit, Scene } from '../types';
import { AMBER, CREAM, cream, disabledBtn, mono, primaryBtn, sans, serif, } from '../ui';
import { HoverPlate } from './plate';
import { OfficialRoomChoices } from './LocationsWall';
import { FloatPanel, PickerSearch } from './floatPanel';
import { findSetRef, matchesQuery } from '../setRef';
import { placeText, useSetCovers } from '../places';
export interface RoomOption {
    id: string;
    name: string;
    description: string;
    set: string;
    scene_id: string;
    set_no: number;
    starred: boolean;
}
export function roomOptions(scenes: Scene[], exclude?: string): RoomOption[] {
    return scenes
        .filter((other) => other.id !== exclude && !other.archived)
        .sort((a, b) => (b.starred - a.starred) || (b.set_no - a.set_no))
        .flatMap((other) => other.locations
        .filter((location) => location.description.trim())
        .map((location) => ({
        id: location.id,
        name: location.name || t('createfrom.room_unnamed'),
        description: location.description,
        set: other.title || t('createfrom.set_untitled'),
        scene_id: other.id,
        set_no: other.set_no,
        starred: !!other.starred,
    })));
}
export function SetRefHeader({ scene, empty }: {
    scene: Scene;
    empty?: string | null;
}) {
    return (<div style={{ padding: '4px 10px 6px', flex: 'none' }}>
      <div style={{ font: `600 9px ${mono}`, letterSpacing: '.14em', color: AMBER }}>
        {t('picker.from_set', { no: scene.set_no, title: scene.title || t('createfrom.set_untitled') })}
      </div>
      {empty && <div style={{ font: `12px ${sans}`, color: cream(0.5), marginTop: 6 }}>{empty}</div>}
    </div>);
}
export interface Swap {
    from_card_id: string;
    card_id: string;
    outfit_id: string | null;
}
export interface Room {
    from_location_id: string;
    name: string;
    description: string;
    changed: boolean;
    source: string;
}
const label: React.CSSProperties = {
    font: `8px ${mono}`, letterSpacing: '.22em', color: cream(0.35),
};
export interface Created {
    id: string;
    copied?: number;
    queued?: number;
    held?: string;
}
export function CreateFromDialog({ scene, onClose, onCreated, initialMode = 'ask', seat = null, foreign = [], submit, }: {
    scene: Scene;
    initialMode?: 'ask' | 'duplicate';
    seat?: {
        cardId: string;
        outfitId: string | null;
    } | null;
    foreign?: string[];
    submit?: (body: Record<string, unknown>, swaps: Swap[]) => Promise<Created>;
    onClose: () => void;
    onCreated: (created: Created, kind: 'new' | 'duplicate') => void;
}) {
    const { cards, scenes, vocab, action } = useStore();
    const [mode, setMode] = useState<'ask' | 'duplicate'>(initialMode);
    const [busy, setBusy] = useState(false);
    const [aspect, setAspect] = useState(scene.aspect_ratio);
    const [swaps, setSwaps] = useState<Swap[]>(() => {
        const seated = seat
            && cards.some((card) => card.id === seat.cardId)
            && !scene.cast.slice(1).some((member) => member.card_id === seat.cardId);
        return scene.cast.map((member, i) => (seated && i === 0
            ? {
                from_card_id: member.card_id,
                card_id: seat.cardId,
                outfit_id: seat.outfitId
                    ?? (seat.cardId === member.card_id ? member.outfit_id : null),
            }
            : {
                from_card_id: member.card_id,
                card_id: member.card_id.startsWith('part:') ? '' : member.card_id,
                outfit_id: member.outfit_id,
            }));
    });
    useEscapeLayer(!busy, onClose);
    const recast = useMemo(() => swaps.filter((swap) => {
        const source = scene.cast.find((m) => m.card_id === swap.from_card_id);
        return !source
            || foreign.includes(swap.from_card_id)
            || source.card_id !== swap.card_id
            || (source.outfit_id ?? null) !== (swap.outfit_id ?? null);
    }), [swaps, scene.cast, foreign]);
    const [rooms, setRooms] = useState<Room[]>(() => {
        const inFrame = scene.locations.filter((l) => l.description.trim());
        return (inFrame.length ? inFrame : scene.locations).map((location) => ({
            from_location_id: location.id,
            name: location.name,
            description: location.description,
            changed: false,
            source: 'keep',
        }));
    });
    const relocate = useMemo(() => rooms.filter((room) => room.changed && room.description.trim()), [rooms]);
    const [originals] = useState<Room[]>(() => rooms);
    const [allRoom, setAllRoom] = useState<Room>(() => ({
        from_location_id: '*', name: t('createstar.room_each'), description: '', changed: false, source: 'keep',
    }));
    const setEveryRoom = (next: Room) => {
        if (next.source === 'keep') {
            setAllRoom({ ...next, name: t('createstar.room_each') });
            setRooms(originals);
            return;
        }
        setAllRoom(next);
        setRooms(originals.map((r) => ({ ...next, from_location_id: r.from_location_id })));
    };
    const elsewhere = useMemo(() => roomOptions(scenes, scene.id), [scenes, scene.id]);
    const rewrite = recast.length > 0 || relocate.length > 0;
    const [keepNotes, setKeepNotes] = useState(false);
    const run = (body: Record<string, unknown>, kind: 'new' | 'duplicate') => {
        if (busy)
            return;
        setBusy(true);
        return action(async () => {
            const created = submit
                ? await submit(body, swaps)
                : await api.post<Created>(`/api/scenes/${scene.id}/duplicate`, body);
            onCreated(created, kind);
            return created;
        }).finally(() => setBusy(false));
    };
    const newSet = () => run({}, 'new');
    const duplicate = () => run({
        mode: 'shots',
        recast,
        relocate: relocate.map(({ from_location_id, name, description }) => ({
            from_location_id, name, description,
        })),
        aspect_ratio: aspect,
        rewrite,
        keep_notes: keepNotes,
    }, 'duplicate');
    const shots = scene.image_count;
    const unseated = swaps.some((swap) => !swap.card_id);
    return (<div onClick={() => !busy && onClose()} style={{
            position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(6,5,4,.8)',
            display: 'grid', placeItems: 'center', padding: 24,
        }}>
      <div onClick={(e) => e.stopPropagation()} style={{
            width: 'min(720px, 94vw)', maxHeight: 'calc(100vh - 48px)', overflowY: 'auto',
            background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.7)', padding: '22px 24px 20px',
            display: 'flex', flexDirection: 'column', gap: 16, boxSizing: 'border-box',
        }}>
        <div>
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.4) }}>
            {t('createfrom.eyebrow')} — {scene.title.toUpperCase()}
          </div>
          <div style={{ font: `italic 500 24px ${serif}`, color: CREAM, marginTop: 4 }}>
            {t('createfrom.question')}
          </div>
        </div>

        
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <Choice title={t('createfrom.new_set')} body={t('createfrom.new_set_body')} glyph="✳" on={false} busy={busy} onClick={newSet}/>
          <Choice title={t('createfrom.duplicate')} body={t('createfrom.duplicate_body', { n: shots })} glyph="⧉" on={mode === 'duplicate'} busy={busy || shots === 0} note={shots === 0 ? t('createfrom.no_shots') : null} onClick={() => setMode('duplicate')}/>
        </div>

        {mode === 'duplicate' && (<>
            <div style={{ height: 1, background: cream(0.1) }}/>

            <div>
              <div style={label}>{t('createfrom.who')}</div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 8 }}>
                {scene.cast.length === 0 && (<div style={{ font: `12px ${sans}`, color: cream(0.4) }}>
                    {t('createfrom.no_cast')}
                  </div>)}
                {scene.cast.map((member) => (<CastRow key={member.card_id} fromName={member.card_name} fromOutfit={member.outfit_name} fromOutfitRender={member.outfit_render} cards={cards.filter((card) => card.age_ok && card.category === scene.category)} swap={swaps.find((s) => s.from_card_id === member.card_id)!} busy={busy} onChange={(next) => setSwaps((current) => current.map((s) => (s.from_card_id === member.card_id ? next : s)))}/>))}
              </div>
            </div>

            {rooms.length > 0 && (<div>
                <div style={label}>{t('createfrom.where')}</div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 8 }}>
                  {rooms.length > 1 ? (<RoomRow room={allRoom} elsewhere={elsewhere} busy={busy} keepLabel={t('createstar.room_keep')} onChange={setEveryRoom}/>) : rooms.map((room) => (<RoomRow key={room.from_location_id} room={room} elsewhere={elsewhere} busy={busy} onChange={(next) => setRooms((current) => current.map((r) => (r.from_location_id === room.from_location_id ? next : r)))}/>))}
                </div>
              </div>)}

            <div>
              <div style={label}>{t('createfrom.orientation')}</div>
              <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
                
                {Array.from(new Set([...(vocab?.aspect_ratios ?? []), scene.aspect_ratio]))
                .filter(Boolean)
                .map((option) => (<Ratio key={option} value={option} on={aspect === option} busy={busy} onClick={() => setAspect(option)}/>))}
              </div>
            </div>

            
            {rewrite && (<label style={{ display: 'flex', alignItems: 'flex-start', gap: 9, cursor: busy ? 'default' : 'pointer' }}>
                  <input type="checkbox" disabled={busy} checked={keepNotes} onChange={(e) => setKeepNotes(e.target.checked)} style={{ marginTop: 2, accentColor: AMBER }}/>
                  <span style={{ font: `12.5px/1.55 ${sans}`, color: CREAM }}>
                    {t('createfrom.keep_notes')}
                    <span style={{ display: 'block', color: cream(0.45), marginTop: 3 }}>
                      {t('createfrom.keep_notes_note')}
                    </span>
                  </span>
                </label>)}

            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div style={{ flex: 1, font: `11px ${mono}`, letterSpacing: '.08em', color: cream(0.4) }}>
                {t('createfrom.summary', { n: shots })}
              </div>
              <button onClick={() => !busy && onClose()} style={{
                background: 'transparent', border: `1px solid ${cream(0.2)}`,
                borderRadius: 99, color: cream(0.6), font: `9px ${mono}`,
                letterSpacing: '.16em', padding: '9px 16px', cursor: 'pointer',
            }}>{t('action.cancel')}</button>
              <button onClick={duplicate} disabled={busy || unseated} style={busy || unseated ? disabledBtn : primaryBtn}>{busy ? t('createfrom.working') : t('createfrom.duplicate_go')}</button>
            </div>
          </>)}
      </div>
    </div>);
}
export function Choice({ title, body, glyph, on, busy, note, onClick, }: {
    title: string;
    body: string;
    glyph: string;
    on: boolean;
    busy: boolean;
    note?: string | null;
    onClick: () => void;
}) {
    return (<div onClick={() => !busy && onClick()} style={{
            flex: '1 1 260px', minWidth: 240, cursor: busy ? 'default' : 'pointer',
            opacity: busy ? 0.45 : 1,
            background: on ? cream(0.07) : 'transparent',
            border: `1px solid ${on ? CREAM : cream(0.18)}`,
            borderRadius: 8, padding: '14px 16px',
            display: 'flex', flexDirection: 'column', gap: 6,
        }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 9 }}>
        <span style={{ font: `13px ${mono}`, color: on ? CREAM : cream(0.5) }}>{glyph}</span>
        <span style={{ font: `600 10px ${mono}`, letterSpacing: '.18em', color: CREAM }}>
          {title}
        </span>
      </div>
      <div style={{ font: `12.5px/1.55 ${sans}`, color: cream(0.5) }}>{body}</div>
      {note && (<div style={{ font: `10px ${mono}`, letterSpacing: '.08em', color: AMBER }}>{note}</div>)}
    </div>);
}
export function CastRow({ fromName, fromOutfit, fromOutfitRender, cards, swap, busy, onChange, }: {
    fromName: string;
    fromOutfit: string | null;
    fromOutfitRender: string | null;
    cards: Card[];
    swap: Swap;
    busy: boolean;
    onChange: (next: Swap) => void;
}) {
    const [outfits, setOutfits] = useState<Outfit[]>([]);
    const [loading, setLoading] = useState(true);
    const empty = !swap.card_id;
    const fromFile = swap.card_id.startsWith('file:');
    useEffect(() => {
        if (empty || fromFile) {
            setOutfits([]);
            setLoading(false);
            return;
        }
        let alive = true;
        setLoading(true);
        api.get<Card>(`/api/cards/${swap.card_id}`)
            .then((card) => {
            if (alive)
                setOutfits(card.outfits ?? []);
        })
            .catch(() => undefined)
            .finally(() => {
            if (alive)
                setLoading(false);
        });
        return () => { alive = false; };
    }, [swap.card_id]);
    const chosenCard = cards.find((card) => card.id === swap.card_id);
    const chosenOutfit = outfits.find((outfit) => outfit.id === swap.outfit_id);
    const outfitPending = !!swap.outfit_id && !chosenOutfit && loading;
    const outfitName = fromFile
        ? (fromOutfit ?? t('createfrom.no_outfit'))
        : chosenOutfit?.name ?? (outfitPending ? (fromOutfit ?? '—') : t('createfrom.no_outfit'));
    return (<div style={{ display: 'flex', gap: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
      <div style={{ flex: '1 1 200px', minWidth: 170 }}>
        <div style={label}>{t('createfrom.model')}</div>
        <PlatePicker busy={busy} selectedName={empty ? t('dropin.plays', { name: fromName }) : chosenCard?.name ?? fromName} selectedRender={chosenCard?.current_render?.file_path ?? null} selectedSeed={swap.card_id} peek={300} options={cards.map((card) => ({
            id: card.id,
            name: card.name,
            render: card.current_render?.file_path ?? null,
            sub: card.outfit_count > 0 ? t('createfrom.n_outfits', { n: card.outfit_count }) : null,
        }))} value={swap.card_id} fromSet={(set) => set.cast.filter((m) => !m.card_archived).map((m) => m.card_id)} emptyFromSet={(set) => t('picker.set_no_model', { no: set.set_no })} onPick={(id, via) => {
            const worn = via?.cast.find((m) => m.card_id === id);
            onChange({
                ...swap, card_id: id!,
                outfit_id: worn && !worn.outfit_archived ? worn.outfit_id : null,
            });
        }}/>
      </div>
      <div style={{ flex: '1 1 200px', minWidth: 170 }}>
        <div style={label}>{t('createfrom.cloth')}</div>
        <PlatePicker busy={busy} peek={420} selectedName={outfitName} selectedRender={chosenOutfit?.current_render?.file_path
            ?? (outfitPending ? fromOutfitRender : null)} selectedSeed={swap.outfit_id ?? swap.card_id} allowNone noneLabel={t('createfrom.no_outfit')} options={outfits.map((outfit) => ({
            id: outfit.id,
            name: outfit.name,
            render: outfit.current_render?.file_path ?? null,
            sub: outfit.otype || null,
        }))} value={swap.outfit_id} fromSet={(set) => set.cast
            .filter((m) => m.card_id === swap.card_id && m.outfit_id && !m.outfit_archived)
            .map((m) => m.outfit_id as string)} emptyFromSet={(set) => t('picker.set_no_cloth', { no: set.set_no })} onPick={(id) => onChange({ ...swap, outfit_id: id })}/>
      </div>
    </div>);
}
export function RoomRow({ room, elsewhere, busy, onChange, keepLabel, }: {
    room: Room;
    elsewhere: RoomOption[];
    busy: boolean;
    onChange: (next: Room) => void;
    keepLabel?: string;
}) {
    const pick = (value: string) => {
        if (value === 'keep') {
            onChange({ ...room, changed: false, source: 'keep' });
            return;
        }
        if (value === 'own') {
            onChange({ ...room, changed: true, source: 'own', description: '' });
            return;
        }
        const source = elsewhere.find((option) => option.id === value);
        if (source) {
            onChange({
                ...room, changed: true, source: value,
                name: source.name, description: source.description,
            });
        }
    };
    return (<div style={{
            border: `1px solid ${room.changed ? cream(0.22) : cream(0.12)}`,
            borderRadius: 6, padding: '10px 12px',
            display: 'flex', flexDirection: 'column', gap: 8,
        }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 150px', minWidth: 130 }}>
          <div style={label}>{t('createfrom.room')}</div>
          <div style={{ font: `12.5px ${sans}`, color: CREAM, marginTop: 3 }}>
            {room.name || t('createfrom.room_unnamed')}
          </div>
        </div>
        <RoomPicker room={room} elsewhere={elsewhere} busy={busy} keepLabel={keepLabel ?? t('createfrom.room_keep')} onPick={pick} onSaved={(saved) => onChange({
            ...room, changed: true, source: 'own',
            name: saved.name, description: saved.description,
        })}/>
      </div>
      
      {room.changed && (<div>
          <div style={label}>{t('createfrom.room_description')}</div>
          <textarea disabled={busy} value={room.description} onChange={(e) => onChange({ ...room, description: e.target.value })} rows={2} placeholder={t('createfrom.room_placeholder')} style={{
                width: '100%', boxSizing: 'border-box', marginTop: 5, resize: 'vertical',
                background: '#161311', color: CREAM,
                border: `1px solid ${cream(0.18)}`, borderRadius: 5,
                font: `12px/1.5 ${sans}`, padding: '7px 9px',
            }}/>
        </div>)}
    </div>);
}
export function RoomPicker({ room, elsewhere, busy, keepLabel, onPick, onSaved, fixed = true, own = true, selfMessage, }: {
    room: Room;
    elsewhere: RoomOption[];
    busy: boolean;
    keepLabel: string;
    onPick: (value: string) => void;
    onSaved: (saved: {
        name: string;
        description: string;
    }) => void;
    fixed?: boolean;
    own?: boolean;
    selfMessage?: (no: number) => string;
}) {
    const [open, setOpen] = useState(false);
    const [query, setQuery] = useState('');
    const anchor = useRef<HTMLDivElement>(null);
    const { scenes } = useStore();
    const covers = useSetCovers();
    const shut = useCallback(() => { setOpen(false); setQuery(''); }, []);
    useEscapeLayer(open, shut);
    const setRef = useMemo(() => findSetRef(query, scenes), [query, scenes]);
    const shown = useMemo(() => {
        const list = setRef
            ? elsewhere.filter((option) => option.scene_id === setRef.id)
            : elsewhere.filter((option) => matchesQuery(query, option.set, option.set_no, option.name, option.description));
        const folded = new Map<string, {
            option: RoomOption;
            also: number;
        }>();
        for (const option of list) {
            const key = placeText(option.description);
            const hit = folded.get(key);
            if (hit)
                hit.also += 1;
            else
                folded.set(key, { option, also: 0 });
        }
        return [...folded.values()];
    }, [elsewhere, query, setRef]);
    const from = elsewhere.find((option) => option.id === room.source);
    const current = room.source === 'keep'
        ? keepLabel
        : room.source === 'own'
            ? (room.name || t('createfrom.room_own'))
            : from ? `#${from.set_no} · ${from.set} — ${from.name}` : room.name;
    const choose = (value: string) => { onPick(value); shut(); };
    const line = (on: boolean): React.CSSProperties => ({
        cursor: 'pointer', padding: '8px 10px', borderRadius: 4,
        font: `13px ${sans}`, color: CREAM,
        background: on ? cream(0.1) : 'transparent',
    });
    const ellipsis: React.CSSProperties = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' };
    return (<div ref={anchor} style={{ position: 'relative', flex: '1 1 200px', minWidth: 180 }}>
      <div onClick={() => !busy && (open ? shut() : setOpen(true))} style={{
            display: 'flex', alignItems: 'center', gap: 9,
            background: '#161311', border: `1px solid ${cream(open ? 0.35 : 0.18)}`,
            borderRadius: 5, padding: '8px 10px', cursor: busy ? 'default' : 'pointer',
            opacity: busy ? 0.5 : 1,
        }}>
        <span style={{ flex: 1, minWidth: 0, font: `12.5px ${sans}`, color: CREAM, ...ellipsis }}>{current}</span>
        <span style={{ font: `9px ${mono}`, color: cream(0.4) }}>▾</span>
      </div>
      <FloatPanel anchor={anchor} open={open} onClose={shut} minWidth={560} maxWidth={760} idealHeight={620}>
        <PickerSearch value={query} onChange={setQuery} placeholder={t('picker.search_room')}/>
        <div style={{ overflowY: 'auto', padding: '0 6px 6px', minHeight: 0 }}>
          {fixed && !query && (<>
              <div onClick={() => choose('keep')} style={line(room.source === 'keep')}>{keepLabel}</div>
              {own && <div onClick={() => choose('own')} style={line(room.source === 'own')}>{t('createfrom.room_own')}</div>}
              <div style={{ height: 1, background: cream(0.1), margin: '5px 3px 8px' }}/>
            </>)}
          <OfficialRoomChoices current={room.changed ? room.description : ''} busy={busy} query={setRef ? '' : query} only={setRef ? setRef.locations.map((l) => l.description) : undefined} inPicker onPick={(place) => { onSaved(place); shut(); }}/>
          {setRef && (<SetRefHeader scene={setRef} empty={shown.length === 0
                ? (!setRef.locations.some((l) => l.description.trim())
                    ? t('picker.set_no_room', { no: setRef.set_no })
                    : selfMessage ? selfMessage(setRef.set_no) : t('picker.set_is_this_one', { no: setRef.set_no }))
                : null}/>)}
          {shown.map(({ option, also }) => {
            const cover = covers[option.scene_id] ?? null;
            const on = room.source === option.id;
            return (<div key={option.id} onClick={() => choose(option.id)} style={{
                    display: 'flex', alignItems: 'center', gap: 11, cursor: 'pointer',
                    padding: '6px 8px', borderRadius: 5,
                    background: on ? cream(0.1) : 'transparent',
                }} onMouseEnter={(e) => {
                    if (!on)
                        e.currentTarget.style.background = cream(0.05);
                }} onMouseLeave={(e) => {
                    if (!on)
                        e.currentTarget.style.background = 'transparent';
                }}>
                <HoverPlate src={cover} seed={option.scene_id} label={`#${option.set_no} · ${option.set}`} width={66} height={44} peek={460} dim={!cover}/>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ font: `13.5px ${sans}`, color: CREAM, ...ellipsis }}>
                    {option.starred && <span style={{ color: AMBER }}>★ </span>}{option.name}
                  </div>
                  <div style={{ font: `11.5px ${sans}`, color: cream(0.5), marginTop: 2, ...ellipsis }}>
                    {option.description}
                  </div>
                </div>
                <div style={{ flex: 'none', maxWidth: 190, textAlign: 'right' }}>
                  <div style={{ font: `10px ${mono}`, letterSpacing: '.06em', color: cream(0.7) }}>#{option.set_no}</div>
                  <div style={{ font: `11px ${sans}`, color: cream(0.45), marginTop: 2, ...ellipsis }}>{option.set}</div>
                  {also > 0 && (<div style={{ font: `9px ${mono}`, color: cream(0.35), marginTop: 2 }}>
                      {t('picker.also_in', { n: also })}
                    </div>)}
                </div>
              </div>);
        })}
          {!setRef && query && shown.length === 0 && (<div style={{ padding: '10px', font: `12px ${sans}`, color: cream(0.45) }}>{t('picker.no_match')}</div>)}
        </div>
      </FloatPanel>
    </div>);
}
interface PlateOption {
    id: string;
    name: string;
    render: string | null;
    sub?: string | null;
}
export function PlatePicker({ busy, selectedName, selectedRender, selectedSeed, options, value, onPick, allowNone = false, noneLabel = '—', peek = 300, fromSet, emptyFromSet, }: {
    busy: boolean;
    selectedName: string;
    selectedRender: string | null;
    selectedSeed: string;
    options: PlateOption[];
    value: string | null;
    onPick: (id: string | null, via?: Scene) => void;
    allowNone?: boolean;
    noneLabel?: string;
    peek?: number;
    fromSet?: (scene: Scene) => string[];
    emptyFromSet?: (scene: Scene) => string;
}) {
    const [open, setOpen] = useState(false);
    const [query, setQuery] = useState('');
    const anchor = useRef<HTMLDivElement>(null);
    const chosen = useRef<HTMLDivElement>(null);
    const { scenes } = useStore();
    const scrollList = useCallback((box: HTMLDivElement | null) => {
        const row = chosen.current;
        if (!box || !row)
            return;
        box.scrollTop = Math.max(0, row.offsetTop - box.offsetTop - (box.clientHeight - row.offsetHeight) / 2);
    }, []);
    const shut = useCallback(() => { setOpen(false); setQuery(''); }, []);
    useEscapeLayer(open, shut);
    const setRef = useMemo(() => (fromSet ? findSetRef(query, scenes) : null), [fromSet, query, scenes]);
    const shown = useMemo(() => {
        if (setRef && fromSet) {
            const ids = fromSet(setRef);
            return options.filter((option) => ids.includes(option.id));
        }
        return options.filter((option) => matchesQuery(query, option.name, option.sub));
    }, [options, query, setRef, fromSet]);
    const pick = (id: string | null) => { onPick(id, setRef ?? undefined); shut(); };
    return (<div ref={anchor} style={{ position: 'relative', marginTop: 5 }}>
      <div onClick={() => !busy && (open ? shut() : setOpen(true))} style={{
            display: 'flex', alignItems: 'center', gap: 9,
            background: '#161311', border: `1px solid ${cream(open ? 0.35 : 0.18)}`,
            borderRadius: 5, padding: '6px 9px', cursor: busy ? 'default' : 'pointer',
            opacity: busy ? 0.5 : 1,
        }}>
        <HoverPlate src={selectedRender} seed={selectedSeed} label={selectedName} width={26} height={33} peek={peek} dim={!selectedRender}/>
        <span style={{
            flex: 1, minWidth: 0, font: `11px ${mono}`, color: CREAM,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>{selectedName || '—'}</span>
        <span style={{ font: `9px ${mono}`, color: cream(0.4) }}>▾</span>
      </div>

      <FloatPanel anchor={anchor} open={open} onClose={shut} minWidth={280} maxWidth={420} idealHeight={440}>
        <PickerSearch value={query} onChange={setQuery} placeholder={fromSet ? t('picker.search_set') : t('picker.search')}/>
        {setRef && (<SetRefHeader scene={setRef} empty={shown.length === 0 && emptyFromSet ? emptyFromSet(setRef) : null}/>)}
        <div ref={scrollList} style={{ overflowY: 'auto', padding: '0 4px 4px', minHeight: 0 }}>
          {allowNone && !query && (<Row name={noneLabel} render={null} on={value === null} innerRef={value === null ? chosen : undefined} peek={peek} seed="none" onClick={() => pick(null)}/>)}
          {shown.map((option) => (<Row key={option.id} name={option.name || '—'} sub={option.sub} render={option.render} seed={option.id} peek={peek} on={value === option.id} innerRef={value === option.id ? chosen : undefined} onClick={() => pick(option.id)}/>))}
          {options.length === 0 && (<div style={{ padding: '10px 8px', font: `11px ${mono}`, color: cream(0.4) }}>
              {t('createfrom.no_wardrobe')}
            </div>)}
          {options.length > 0 && !setRef && query && shown.length === 0 && (<div style={{ padding: '10px 8px', font: `12px ${sans}`, color: cream(0.45) }}>{t('picker.no_match')}</div>)}
        </div>
      </FloatPanel>
    </div>);
}
function Row({ name, sub, render, seed, on, peek, innerRef, onClick, }: {
    name: string;
    sub?: string | null;
    render: string | null;
    seed: string;
    on: boolean;
    peek: number;
    innerRef?: React.Ref<HTMLDivElement>;
    onClick: () => void;
}) {
    return (<div ref={innerRef} onClick={onClick} style={{
            display: 'flex', alignItems: 'center', gap: 9, cursor: 'pointer',
            padding: '4px 6px', borderRadius: 4,
            background: on ? cream(0.1) : 'transparent',
        }}>
      <HoverPlate src={render} seed={seed} label={name} width={26} height={33} peek={peek} dim={!render}/>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{
            font: `11px ${mono}`, color: on ? CREAM : cream(0.75),
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>{name}</div>
        {sub && (<div style={{ font: `8px ${mono}`, letterSpacing: '.14em', color: cream(0.35) }}>
            {sub.toUpperCase()}
          </div>)}
      </div>
      {on && <span style={{ font: `9px ${mono}`, color: CREAM }}>✓</span>}
    </div>);
}
export function Ratio({ value, on, busy, onClick, }: {
    value: string;
    on: boolean;
    busy: boolean;
    onClick: () => void;
}) {
    const [w = 1, h = 1] = value.split(':').map(Number);
    const wide = w > h;
    return (<div onClick={() => !busy && onClick()} style={{
            cursor: busy ? 'default' : 'pointer', display: 'inline-flex',
            alignItems: 'center', gap: 8, padding: '7px 13px', borderRadius: 99,
            border: `1px solid ${on ? CREAM : cream(0.2)}`,
            background: on ? cream(0.08) : 'transparent',
            font: `9.5px ${mono}`, letterSpacing: '.12em',
            color: on ? CREAM : cream(0.55),
        }}>
      <span style={{
            display: 'inline-block', flex: 'none',
            width: wide ? 16 : 10, height: wide ? 10 : 16,
            border: `1px solid ${on ? CREAM : cream(0.4)}`, borderRadius: 2,
        }}/>
      {value}
    </div>);
}
