import { useEffect, useMemo, useState, type CSSProperties, type JSX } from 'react';
import { t } from '../i18n';
import { usePlaces, useSetCovers, placeText, type Place } from '../places';
import { matchesQuery } from '../setRef';
import { useEscapeLayer } from '../escapeLayers';
import { Frame } from './plate';
import { useStore } from '../store';
import type { Location, Scene } from '../types';
import { AMBER, CREAM, INK, cream, mono, sans, serif } from '../ui';
export const WALL_MODE_KEY = 'castden.wall_mode';
const label: CSSProperties = { font: `13px ${mono}`, letterSpacing: '.08em', color: cream(0.55) };
const pill = (on: boolean): CSSProperties => ({
    cursor: 'pointer', whiteSpace: 'nowrap', font: `600 9px ${mono}`, letterSpacing: '.14em',
    color: on ? INK : cream(0.6), background: on ? CREAM : 'transparent',
    border: `1px solid ${on ? CREAM : cream(0.22)}`, borderRadius: 99, padding: '6px 12px',
});
const field: CSSProperties = {
    width: '100%', boxSizing: 'border-box', background: '#161311', color: CREAM,
    border: `1px solid ${cream(0.18)}`, borderRadius: 5, padding: '7px 9px',
};
type Version = {
    description: string;
    scenes: Scene[];
    locationId: string;
};
type Group = {
    name: string;
    versions: Version[];
};
function groupLocations(scenes: Scene[]): Group[] {
    const byText = new Map<string, {
        names: Map<string, number>;
        version: Version;
    }>();
    const ordered = [...scenes].filter((s) => !s.archived)
        .sort((a, b) => (b.set_no ?? 0) - (a.set_no ?? 0));
    for (const scene of ordered) {
        for (const location of scene.locations) {
            const text = placeText(location.description);
            if (!text)
                continue;
            const entry = byText.get(text) ?? {
                names: new Map<string, number>(),
                version: { description: text, scenes: [] as Scene[], locationId: location.id },
            };
            const name = location.name.trim();
            if (name)
                entry.names.set(name, (entry.names.get(name) ?? 0) + 1);
            if (!entry.version.scenes.includes(scene))
                entry.version.scenes.push(scene);
            byText.set(text, entry);
        }
    }
    const groups = new Map<string, Group>();
    for (const { names, version } of byText.values()) {
        const name = [...names.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? t('places.unnamed');
        const group = groups.get(name.toLowerCase()) ?? { name, versions: [] };
        group.versions.push(version);
        groups.set(name.toLowerCase(), group);
    }
    return [...groups.values()];
}
function Thumb({ src, seed, width }: {
    src: string | null;
    seed: string;
    width?: number;
}) {
    return (<Frame src={src} seed={seed} tier="wall" radius={4} style={{
            width: width ?? '100%', flex: width ? 'none' : undefined,
            aspectRatio: '3 / 2', background: '#0C0A08',
        }}/>);
}
function OfficialCard({ place, uses, cover, onRetype, onArchive }: {
    place: Place;
    uses: number;
    cover: string | null;
    onRetype: (fields: {
        name: string;
        description: string;
    }) => void;
    onArchive: () => void;
}) {
    const [editing, setEditing] = useState(false);
    const [name, setName] = useState(place.name);
    const [text, setText] = useState(place.description);
    useEffect(() => { setName(place.name); setText(place.description); }, [place.name, place.description]);
    const stop = () => { setName(place.name); setText(place.description); setEditing(false); };
    return (<div>
      <Thumb src={cover} seed={place.id}/>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, marginTop: 9 }}>
        {editing ? (<input value={name} onChange={(e) => setName(e.target.value)} style={{ ...field, font: `500 20px ${serif}` }}/>) : (<div onClick={() => setEditing(true)} style={{ cursor: 'text', font: `500 22px ${serif}`, flex: 1 }}>
            {place.name || t('places.unnamed')}
          </div>)}
        <span onClick={onArchive} title={t('places.unstar_hint')} style={{ cursor: 'pointer', color: AMBER, fontSize: 20 }}>★</span>
      </div>
      <div style={{ color: cream(0.55), fontSize: 14, marginTop: 2 }}>
        {t('places.sets', { n: uses })}
      </div>
      {editing ? (<>
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={5} style={{ ...field, font: `14px/1.5 ${sans}`, marginTop: 6, resize: 'vertical' }}/>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <span onClick={() => {
                onRetype({ name: name.trim(), description: text.trim() || place.description });
                setEditing(false);
            }} style={pill(true)}>{t('places.save_edit')}</span>
            <span onClick={stop} style={pill(false)}>{t('action.cancel')}</span>
          </div>
        </>) : (<div onClick={() => setEditing(true)} style={{
                cursor: 'text', color: cream(0.7), fontSize: 14, lineHeight: 1.5, marginTop: 6,
                display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden',
            }}>
          {place.description}
        </div>)}
    </div>);
}
function VersionsLightbox({ group, coverOf, star, onClose }: {
    group: Group;
    coverOf: (v: Version) => string | null;
    star: (v: Version) => JSX.Element;
    onClose: () => void;
}) {
    useEscapeLayer(true, onClose);
    return (<div onClick={onClose} style={{
            position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(6,5,4,.82)',
            display: 'grid', placeItems: 'center', padding: 24,
        }}>
      <div onClick={(e) => e.stopPropagation()} style={{
            width: 'min(1240px, 96vw)', maxHeight: 'calc(100vh - 48px)', overflowY: 'auto',
            background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            padding: '20px 22px 24px', boxSizing: 'border-box',
        }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, marginBottom: 16 }}>
          <div style={{ font: `500 28px ${serif}`, color: CREAM, flex: 1 }}>{group.name}</div>
          <div style={{ color: cream(0.5), fontSize: 14 }}>{t('places.versions', { n: group.versions.length })}</div>
          <span onClick={onClose} style={{ cursor: 'pointer', color: cream(0.6), fontSize: 20 }}>✕</span>
        </div>
        <div style={{
            display: 'grid', gap: 20,
            gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))',
        }}>
          {group.versions.map((v) => (<div key={v.description}>
              <Thumb src={coverOf(v)} seed={v.locationId}/>
              <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                {star(v)}
                <div style={{ color: cream(0.75), fontSize: 14, lineHeight: 1.5 }}>{v.description}</div>
              </div>
              <div style={{ color: cream(0.45), fontSize: 13, margin: '4px 0 0 27px' }}>
                {v.scenes.slice(0, 3).map((sc) => `#${sc.set_no}`).join(' · ')}
                {v.scenes.length > 3 ? ` · +${v.scenes.length - 3}` : ''}
              </div>
            </div>))}
        </div>
      </div>
    </div>);
}
export function LocationsWall({ query = '' }: {
    query?: string;
}) {
    const { scenes } = useStore();
    const { places, find, promote, retype, archive } = usePlaces();
    const covers = useSetCovers();
    const [open, setOpen] = useState<string | null>(null);
    const groups = useMemo(() => groupLocations(scenes), [scenes]);
    const byText = useMemo(() => {
        const out = new Map<string, Version>();
        for (const g of groups)
            for (const v of g.versions)
                out.set(v.description, v);
        return out;
    }, [groups]);
    const coverOf = (v: Version | undefined) => v?.scenes.map((sc) => covers[sc.id]).find(Boolean) ?? null;
    const q = query.trim().toLowerCase();
    const matches = (name: string, description: string) => !q || name.toLowerCase().includes(q) || description.toLowerCase().includes(q);
    const shownGroups = groups
        .map((g) => ({ ...g, versions: g.versions.filter((v) => matches(g.name, v.description)) }))
        .filter((g) => g.versions.length > 0);
    const official = places.filter((p) => matches(p.name, p.description));
    const toggle = (name: string, version: Version) => {
        const held = find(version.description);
        if (held)
            void archive(held);
        else
            void promote({ from_location_id: version.locationId, name: name === t('places.unnamed') ? '' : name });
    };
    const star = (name: string) => (v: Version) => {
        const on = !!find(v.description);
        return (<span onClick={(e) => { e.stopPropagation(); toggle(name, v); }} title={on ? t('places.unstar_hint') : t('places.promote_hint')} style={{ cursor: 'pointer', fontSize: 19, lineHeight: 1, color: on ? AMBER : cream(0.4) }}>
        {on ? '★' : '☆'}
      </span>);
    };
    const openGroup = shownGroups.find((g) => g.name === open) ?? null;
    return (<div style={{ font: `14px ${sans}`, color: CREAM }}>
      {official.length > 0 && (<div style={{
                display: 'grid', gap: 24, marginBottom: 36,
                gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))',
            }}>
          {official.map((place) => {
                const v = byText.get(place.description);
                return (<OfficialCard key={place.id} place={place} uses={v?.scenes.length ?? 0} cover={coverOf(v)} onRetype={(fields) => void retype(place, fields)} onArchive={() => void archive(place)}/>);
            })}
        </div>)}

      <div style={{ display: 'flex', alignItems: 'center', gap: 12, margin: '0 0 14px' }}>
        <div style={label}>{t('places.from_sets', { n: shownGroups.length })}</div>
        <div style={{ flex: 1, height: 1, background: cream(0.1) }}/>
      </div>
      <div style={{
            display: 'grid', gap: '14px 22px',
            gridTemplateColumns: 'repeat(auto-fill, minmax(360px, 1fr))',
        }}>
        {shownGroups.map((g) => {
            const single = g.versions.length === 1 ? g.versions[0] : null;
            const sets = g.versions.reduce((n, v) => n + v.scenes.length, 0);
            const cover = g.versions.map((v) => coverOf(v)).find(Boolean) ?? null;
            return (<div key={g.name} onClick={single ? undefined : () => setOpen(g.name)} style={{ display: 'flex', gap: 12, cursor: single ? 'default' : 'pointer' }}>
              <Thumb src={cover} seed={g.name} width={112}/>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
                  {single && star(g.name)(single)}
                  <span style={{
                    font: `500 19px ${serif}`, flex: 1, minWidth: 0,
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                }}>{g.name}</span>
                </div>
                <div style={{ color: cream(0.5), fontSize: 13, marginTop: 1 }}>
                  {g.versions.length > 1 ? `${t('places.versions', { n: g.versions.length })} · ` : ''}
                  {t('places.sets', { n: sets })}
                </div>
                {single && (<div style={{
                        color: cream(0.6), fontSize: 13, lineHeight: 1.45, marginTop: 3,
                        display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden',
                    }}>{single.description}</div>)}
              </div>
            </div>);
        })}
      </div>

      {openGroup && (<VersionsLightbox group={openGroup} coverOf={(v) => coverOf(v)} star={star(openGroup.name)} onClose={() => setOpen(null)}/>)}
    </div>);
}
export function PromoteLocationPill({ location }: {
    location: Location;
}) {
    const { find, promote, archive } = usePlaces();
    if (!placeText(location.description))
        return null;
    const held = find(location.description);
    return (<span onClick={() => void (held ? archive(held) : promote({ from_location_id: location.id }))} title={held ? t('places.unstar_hint') : t('places.promote_hint')} style={{
            cursor: 'pointer', whiteSpace: 'nowrap', font: `600 9px ${mono}`, letterSpacing: '.14em',
            color: held ? INK : AMBER, background: held ? AMBER : 'transparent',
            border: `1px solid ${AMBER}`, borderRadius: 99, padding: '5px 11px',
        }}>{held ? t('places.official') : t('places.promote')}</span>);
}
export function OfficialRoomChoices({ current, busy, onPick, query = '', only, inPicker = false, }: {
    current: string;
    busy: boolean;
    onPick: (place: Place) => void;
    query?: string;
    only?: string[];
    inPicker?: boolean;
}) {
    const { places: all, loaded } = usePlaces();
    const keep = only ? new Set(only.map(placeText)) : null;
    const places = all.filter((p) => (keep ? keep.has(p.description) : matchesQuery(query, p.name, p.description)));
    const { navigate, scenes } = useStore();
    const covers = useSetCovers();
    const coverFor = (place: Place) => {
        for (const scene of scenes) {
            if (!covers[scene.id])
                continue;
            if (scene.locations.some((l) => placeText(l.description) === place.description))
                return covers[scene.id];
        }
        return null;
    };
    if (!loaded)
        return null;
    if (places.length === 0 && (inPicker || all.length > 0))
        return null;
    if (places.length === 0) {
        return (<div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '8px 9px 10px' }}>
        <span style={{ font: `13px ${sans}`, color: cream(0.6), flex: 1 }}>{t('places.none')}</span>
        <span onClick={() => {
                try {
                    localStorage.setItem(WALL_MODE_KEY, 'locations');
                }
                catch { }
                navigate({ page: 'cards', openCardId: null, setViewId: null, sceneDrawerId: null }, t('places.wall'));
            }} style={pill(false)}>{t('places.open')}</span>
      </div>);
    }
    const now = placeText(current);
    return (<div style={{
            display: 'grid', gap: 8, marginBottom: 8,
            gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))',
        }}>
      {places.map((place) => {
            const on = now !== '' && now === place.description;
            return (<div key={place.id} onClick={() => !busy && onPick(place)} title={place.description} style={{
                    cursor: busy ? 'default' : 'pointer', borderRadius: 6, padding: 5,
                    outline: on ? `2px solid ${AMBER}` : `1px solid ${cream(0.12)}`,
                }}>
            <Thumb src={coverFor(place) ?? null} seed={place.id}/>
            <div style={{ font: `14px ${sans}`, color: CREAM, marginTop: 5 }}>
              <span style={{ color: AMBER }}>★</span> {place.name || t('places.unnamed')}
            </div>
          </div>);
        })}
    </div>);
}
