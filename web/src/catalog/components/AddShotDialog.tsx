import React, { useEffect, useState } from 'react';
import { api } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { castableCards, useStore } from '../store';
import type { Card, Scene, SceneImage } from '../types';
import { CREAM, cream, mono, pillOff, pillOn, primaryBtn, sans, serif } from '../ui';
const CROPS = [
    'tight face',
    'head-and-shoulders',
    'waist-up',
    'hips-to-upper-thigh',
    'hands-and-fabric',
    'back detail',
    'feet-and-residual',
    'full length',
];
const ANGLES = [
    'straight-on at eye level',
    'slightly below eye level',
    'high angle looking down',
    'low angle looking up',
    'three-quarter oblique',
    'from directly behind',
    'over-the-shoulder',
    'profile',
];
const labelStyle: React.CSSProperties = {
    font: `8px ${mono}`,
    letterSpacing: '.22em',
    color: cream(0.35),
};
const selectStyle: React.CSSProperties = {
    width: '100%',
    marginTop: 5,
    background: '#161311',
    border: `1px solid ${cream(0.18)}`,
    borderRadius: 5,
    color: CREAM,
    font: `11px ${mono}`,
    padding: '6px 8px',
    boxSizing: 'border-box',
};
interface Member {
    card_id: string;
    outfit_id: string | null;
}
export function AddShotDialog({ scene, onClose, onAdded, }: {
    scene: Scene;
    onClose: () => void;
    onAdded: (image: SceneImage) => void;
}) {
    const { cards, action, vocab } = useStore();
    const crops = vocab?.capabilities?.extended_framing === true
        ? CROPS : CROPS.filter(c => c !== 'hips-to-upper-thigh');
    const [ask, setAsk] = useState('');
    const [camera, setCamera] = useState('');
    const [locationId, setLocationId] = useState(scene.locations[0]?.id ?? '');
    const [useSceneCast, setUseSceneCast] = useState(true);
    const [override, setOverride] = useState<Member[]>(() => scene.cast.map((m) => ({ card_id: m.card_id, outfit_id: m.outfit_id })));
    const [busy, setBusy] = useState(false);
    useEscapeLayer(!busy, onClose);
    const castable = castableCards(cards, scene, vocab?.condition_required !== false);
    const castReady = useSceneCast ? scene.cast.length > 0 : override.length > 0;
    const canRun = !busy && ask.trim() !== '' && !scene.gate && castReady;
    const add = async (andRender: boolean) => {
        if (!canRun)
            return;
        setBusy(true);
        const image = await action(() => api.post<SceneImage>(`/api/scenes/${scene.id}/images`, {
            brief: ask.trim(),
            camera: camera.trim(),
            location_id: locationId || null,
            use_scene_cast: useSceneCast,
            cast_override: useSceneCast ? null : override,
            and_write: true,
            and_render: andRender,
        }));
        setBusy(false);
        if (image)
            onAdded(image);
    };
    const appendCamera = (phrase: string) => setCamera((current) => {
        const parts = current.split(',').map((p) => p.trim()).filter(Boolean);
        if (parts.includes(phrase))
            return parts.filter((p) => p !== phrase).join(', ');
        return [...parts, phrase].join(', ');
    });
    const chosen = camera.split(',').map((p) => p.trim());
    return (<div onClick={() => !busy && onClose()} style={{
            position: 'fixed', inset: 0, zIndex: 80, background: 'rgba(6,5,4,.78)',
            display: 'grid', placeItems: 'center', padding: 24,
        }}>
      <div onClick={(e) => e.stopPropagation()} style={{
            width: 'min(680px, 94vw)', maxHeight: 'calc(100vh - 48px)', overflowY: 'auto',
            background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.7)', padding: '22px 24px 20px',
            display: 'flex', flexDirection: 'column', gap: 15, boxSizing: 'border-box',
        }}>
        <div>
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.4) }}>
            ADD ONE SHOT — {scene.title.toUpperCase()}
          </div>
          <div style={{ font: `italic 500 24px ${serif}`, color: CREAM, marginTop: 4 }}>{t('shot.ask_exactly')}</div>
        </div>

        <p style={{ margin: 0, font: `12.5px/1.6 ${sans}`, color: cream(0.5), maxWidth: '58ch' }}>
          {t('image.ask_placeholder_note')}{' '}The
          crop, angle and details you name here are not negotiable — they survive
          into the prompt. This shot is added to the set without replanning it,
          and a later rebuild keeps it.
        </p>

        <div>
          <div style={labelStyle}>{t('shot.the_ask')}</div>
          <textarea autoFocus disabled={busy} value={ask} onChange={(e) => setAsk(e.target.value)} placeholder={t('shot.ask_example')} style={{
            width: '100%', boxSizing: 'border-box', minHeight: 108, marginTop: 5,
            background: cream(0.05), border: `1px solid ${cream(0.16)}`, borderRadius: 7,
            color: busy ? cream(0.4) : CREAM, font: `italic 400 15.5px/1.6 ${serif}`,
            padding: '12px 14px', resize: 'vertical',
        }}/>
        </div>

        <div>
          <div style={labelStyle}>{t('shot.crop')}</div>
          <ChipRow options={crops} chosen={chosen} busy={busy} onPick={appendCamera}/>
          <div style={{ ...labelStyle, marginTop: 12 }}>{t('shot.angle')}</div>
          <ChipRow options={ANGLES} chosen={chosen} busy={busy} onPick={appendCamera}/>
        </div>

        <div style={{ display: 'flex', gap: 14 }}>
          <div style={{ flex: 2 }}>
            <div style={labelStyle}>{t('shot.camera')}</div>
            <input disabled={busy} value={camera} onChange={(e) => setCamera(e.target.value)} placeholder={`${t('shot.or_type_it')} — 85mm`} style={{
            width: '100%', boxSizing: 'border-box', marginTop: 5,
            background: 'transparent', border: 'none',
            borderBottom: `1px solid ${cream(0.16)}`, color: CREAM,
            font: `11.5px ${mono}`, padding: '5px 0',
        }}/>
          </div>
          <div style={{ flex: 1 }}>
            <div style={labelStyle}>{t('scene.location')}</div>
            <select disabled={busy} value={locationId} onChange={(e) => setLocationId(e.target.value)} style={selectStyle}>
              <option value="">—</option>
              {scene.locations.map((location) => (<option key={location.id} value={location.id}>{location.name || '—'}</option>))}
            </select>
            
            {!scene.locations.some((location) => location.description) && (<div style={{ font: `9.5px/1.5 ${sans}`, color: cream(0.35), marginTop: 6 }}>
                {t('shot.location_from_set')}
              </div>)}
          </div>
        </div>

        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={labelStyle}>{t('shot.who_is_in_it')}</span>
            <div style={{ flex: 1 }}/>
            <span onClick={() => !busy && setUseSceneCast(true)} style={useSceneCast ? pillOn : pillOff}>{t('shot.scene_cast')}</span>
            <span onClick={() => !busy && setUseSceneCast(false)} style={useSceneCast ? pillOff : pillOn}>{t('shot.just_for_this_shot')}</span>
          </div>

          {useSceneCast ? (<div style={{ font: `12px/1.6 ${sans}`, color: cream(0.55), marginTop: 8 }}>
              {scene.cast.length === 0
                ? t('shot.no_cast_yet')
                : scene.cast
                    .map((m) => m.card_name + (m.outfit_name ? ` — ${m.outfit_name}` : ''))
                    .join(' · ')}
            </div>) : (<div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
              {castable.map((card) => (<OverrideRow key={card.id} card={card} member={override.find((m) => m.card_id === card.id) ?? null} busy={busy} onToggle={() => setOverride((current) => current.some((m) => m.card_id === card.id)
                    ? current.filter((m) => m.card_id !== card.id)
                    : [...current, { card_id: card.id, outfit_id: null }])} onOutfit={(outfitId) => setOverride((current) => current.map((m) => m.card_id === card.id ? { ...m, outfit_id: outfitId } : m))}/>))}
              {castable.length === 0 && (<div style={{ font: `12px ${sans}`, color: cream(0.45) }}>{t('shot.no_cast_available')}</div>)}
            </div>)}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, borderTop: `1px solid ${cream(0.12)}`, paddingTop: 14 }}>
          <button type="button" disabled={!canRun} onClick={() => add(true)} style={{ ...primaryBtn, opacity: canRun ? 1 : 0.45, cursor: canRun ? 'pointer' : 'not-allowed' }}>
            {busy ? t('shot.queueing') : t('shot.write_and_render')}
          </button>
          <button type="button" disabled={!canRun} onClick={() => add(false)} style={{
            cursor: canRun ? 'pointer' : 'not-allowed', background: 'transparent',
            border: `1px solid ${cream(0.28)}`, color: cream(0.8),
            font: `600 9px ${mono}`, letterSpacing: '.12em', padding: '9px 15px',
            borderRadius: 99, opacity: canRun ? 1 : 0.45,
        }}>{t('shot.write_prompt_only')}</button>
          <button type="button" disabled={busy} onClick={onClose} style={{
            cursor: busy ? 'not-allowed' : 'pointer', background: 'transparent',
            border: 'none', color: cream(0.45), font: `600 9px ${mono}`,
            letterSpacing: '.14em', padding: '9px 6px',
        }}>{t('action.cancel')}</button>
          <div style={{ flex: 1 }}/>
          {scene.gate && (<span style={{ font: `8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.35) }}>{t('shot.set_is_held')}</span>)}
        </div>
      </div>
    </div>);
}
function ChipRow({ options, chosen, busy, onPick, }: {
    options: string[];
    chosen: string[];
    busy: boolean;
    onPick: (phrase: string) => void;
}) {
    return (<div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 6 }}>
      {options.map((option) => {
            const on = chosen.includes(option);
            return (<button key={option} type="button" disabled={busy} onClick={() => onPick(option)} style={{
                    cursor: busy ? 'not-allowed' : 'pointer', borderRadius: 99,
                    font: `8.5px ${mono}`, letterSpacing: '.06em', padding: '5px 10px',
                    color: on ? '#161311' : cream(0.6),
                    background: on ? CREAM : 'transparent',
                    border: `1px solid ${on ? CREAM : cream(0.18)}`,
                }}>
            {option}
          </button>);
        })}
    </div>);
}
function OverrideRow({ card, member, busy, onToggle, onOutfit, }: {
    card: Card;
    member: Member | null;
    busy: boolean;
    onToggle: () => void;
    onOutfit: (outfitId: string | null) => void;
}) {
    const [outfits, setOutfits] = useState<{
        id: string;
        name: string;
    }[]>([]);
    const inShot = member !== null;
    useEffect(() => {
        if (!inShot)
            return;
        let alive = true;
        api
            .get<Card>(`/api/cards/${card.id}`)
            .then((full) => {
            if (alive)
                setOutfits((full.outfits ?? []).map((o) => ({ id: o.id, name: o.name })));
        })
            .catch(() => undefined);
        return () => {
            alive = false;
        };
    }, [inShot, card.id]);
    return (<div style={{
            display: 'flex', alignItems: 'center', gap: 10,
            border: `1px solid ${cream(0.1)}`, borderRadius: 6, padding: '7px 11px',
            background: member ? cream(0.04) : 'transparent',
        }}>
      <div onClick={() => !busy && onToggle()} style={{
            cursor: busy ? 'not-allowed' : 'pointer', width: 13, height: 13,
            borderRadius: 99, border: `1px solid ${cream(0.4)}`,
            background: member ? CREAM : 'transparent', flex: 'none',
        }}/>
      <div style={{ flex: 1, minWidth: 0, font: `500 12.5px ${sans}`, color: CREAM }}>
        {card.name}
      </div>
      {member && (<select disabled={busy} value={member.outfit_id ?? ''} onChange={(e) => onOutfit(e.target.value || null)} style={{
                background: '#161311', border: `1px solid ${cream(0.2)}`, borderRadius: 5,
                color: CREAM, font: `10px ${mono}`, padding: '4px 6px', maxWidth: 150,
            }}>
          <option value="">—</option>
          {outfits.map((outfit) => (<option key={outfit.id} value={outfit.id}>{outfit.name || '—'}</option>))}
        </select>)}
    </div>);
}
