import React, { useMemo, useState } from 'react';
import { api } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { useStore } from '../store';
import { CREAM, cream, disabledBtn, mono, primaryBtn, serif } from '../ui';
import { CastRow, Choice, Ratio, RoomRow, roomOptions, type Created, type Room, type Swap, } from './CreateFromDialog';
import { Frame } from './plate';
export interface StarFrame {
    image_id: string;
    scene_id: string;
    file_path: string;
    aspect_ratio: string;
}
const label: React.CSSProperties = {
    font: `8px ${mono}`, letterSpacing: '.22em', color: cream(0.35),
};
export function CreateStarDialog({ frames, category, onClose, onCreated, source = 'star', }: {
    frames: StarFrame[];
    category: string;
    onClose: () => void;
    onCreated: (created: Created) => void;
    source?: 'star' | 'build';
}) {
    const { cards, scenes, vocab, action } = useStore();
    const building = source === 'build';
    const [step, setStep] = useState<'pick' | 'setup'>(building ? 'setup' : 'pick');
    const noun = (vocab?.noun ?? '').toUpperCase();
    const outfitNoun = vocab?.outfit_noun ?? '';
    const [busy, setBusy] = useState(false);
    const [dropped, setDropped] = useState<Set<string>>(() => new Set());
    useEscapeLayer(!busy, onClose);
    const kept = useMemo(() => frames.filter((frame) => !dropped.has(frame.image_id)), [frames, dropped]);
    const toggle = (imageId: string) => setDropped((current) => {
        const next = new Set(current);
        if (next.has(imageId))
            next.delete(imageId);
        else
            next.add(imageId);
        return next;
    });
    const baseAspect = useMemo(() => {
        const counts = new Map<string, number>();
        for (const frame of kept)
            counts.set(frame.scene_id, (counts.get(frame.scene_id) ?? 0) + 1);
        let best: StarFrame | undefined;
        for (const frame of kept) {
            if (!best || (counts.get(frame.scene_id) ?? 0) > (counts.get(best.scene_id) ?? 0))
                best = frame;
        }
        return best?.aspect_ratio ?? '';
    }, [kept]);
    const ratios = useMemo(() => Array.from(new Set([...(vocab?.aspect_ratios ?? []), baseAspect])).filter(Boolean), [vocab, baseAspect]);
    const usualAspect = useMemo(() => {
        const counts = new Map<string, number>();
        for (const frame of kept)
            counts.set(frame.aspect_ratio, (counts.get(frame.aspect_ratio) ?? 0) + 1);
        const top = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
        return top && ratios.includes(top) ? top : baseAspect;
    }, [kept, ratios, baseAspect]);
    const [aspect, setAspect] = useState<string | null>(null);
    const shape = aspect ?? usualAspect;
    const castable = useMemo(() => cards.filter((card) => card.age_ok && card.category === category), [cards, category]);
    const [oneModel, setOneModel] = useState(false);
    const [swap, setSwap] = useState<Swap>(() => {
        const first = scenes.find((scene) => scene.id === frames[0]?.scene_id)?.cast[0];
        return {
            from_card_id: '',
            card_id: first?.card_id ?? castable[0]?.id ?? '',
            outfit_id: first?.outfit_id ?? null,
        };
    });
    const [room, setRoom] = useState<Room>(() => ({
        from_location_id: '',
        name: t('createstar.room_each'),
        description: '',
        changed: false,
        source: 'keep',
    }));
    const elsewhere = useMemo(() => roomOptions(scenes), [scenes]);
    const relocated = room.changed && !!room.description.trim();
    const recast = oneModel && !!swap.card_id;
    const create = () => {
        if (busy || kept.length === 0)
            return;
        setBusy(true);
        return action(async () => {
            const created = await api.post<Created>('/api/scenes/from-frames', {
                image_ids: kept.map((frame) => frame.image_id),
                card_id: recast ? swap.card_id : null,
                outfit_id: recast ? swap.outfit_id : null,
                room: relocated
                    ? { name: room.source === 'own' ? '' : room.name, description: room.description }
                    : null,
                aspect_ratio: shape,
                title: t(building ? 'build.title_default' : 'createstar.title_default'),
            });
            onCreated(created);
            return created;
        }).finally(() => setBusy(false));
    };
    return (<div onClick={() => !busy && onClose()} style={{
            position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(6,5,4,.8)',
            display: 'grid', placeItems: 'center', padding: 24,
        }}>
      <div onClick={(e) => e.stopPropagation()} style={{
            width: step === 'pick' ? 'min(1180px, 96vw)' : 'min(720px, 94vw)',
            maxHeight: 'calc(100vh - 48px)', overflowY: 'auto',
            background: '#1D1916', border: `1px solid ${cream(0.16)}`, borderRadius: 10,
            boxShadow: '0 40px 110px rgba(0,0,0,.7)', padding: '22px 24px 20px',
            display: 'flex', flexDirection: 'column', gap: 16, boxSizing: 'border-box',
        }}>
        <div>
          <div style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.4) }}>
            {building
            ? `⊕ ${t('build.eyebrow', { n: kept.length })}`
            : `★ ${t('createstar.eyebrow')} — ${t('createstar.kept', { n: kept.length, total: frames.length })}`}
          </div>
          <div style={{ font: `italic 500 24px ${serif}`, color: CREAM, marginTop: 4 }}>
            {step === 'pick' ? t('createstar.pick_question') : t('createstar.setup_question')}
          </div>
        </div>

        {step === 'pick' && (<div style={{
                display: 'grid', gap: 8,
                gridTemplateColumns: 'repeat(auto-fill, minmax(112px, 1fr))',
            }}>
            {frames.map((frame) => {
                const out = dropped.has(frame.image_id);
                return (<div key={frame.image_id} onClick={() => toggle(frame.image_id)} title={out ? t('createstar.restore_hint') : t('createstar.drop_hint')} style={{
                        position: 'relative', cursor: 'pointer', aspectRatio: '2 / 3',
                        borderRadius: 5, overflow: 'hidden',
                        outline: out ? `1px solid ${cream(0.12)}` : `1px solid ${cream(0.3)}`,
                    }}>
                  <Frame src={frame.file_path} seed={frame.image_id} tier="grid" style={{ width: '100%', height: '100%', opacity: out ? 0.22 : 1 }}/>
                  {out && (<div style={{
                            position: 'absolute', inset: 0, display: 'grid', placeItems: 'center',
                            font: `22px ${mono}`, color: '#E0574A', pointerEvents: 'none',
                        }}>✕</div>)}
                </div>);
            })}
          </div>)}

        {step === 'setup' && (<>
            <div>
              <div style={label}>{t('createfrom.who')}</div>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 8 }}>
                <Choice title={t('createstar.model_each', { noun })} body={t('createstar.model_each_body', { noun: vocab?.noun ?? '', outfit: outfitNoun })} glyph="◎" on={!oneModel} busy={busy} onClick={() => setOneModel(false)}/>
                <Choice title={t('createstar.model_one', { noun })} body={t('createstar.model_one_body', { noun: vocab?.noun ?? '', outfit: outfitNoun })} glyph="●" on={oneModel} busy={busy || castable.length === 0} onClick={() => setOneModel(true)}/>
              </div>
              {oneModel && (<div style={{ marginTop: 12 }}>
                  <CastRow fromName="" fromOutfit={null} fromOutfitRender={null} cards={castable} swap={swap} busy={busy} onChange={setSwap}/>
                </div>)}
            </div>

            <div>
              <div style={label}>{t('createfrom.where')}</div>
              <div style={{ marginTop: 8 }}>
                <RoomRow room={room} elsewhere={elsewhere} busy={busy} keepLabel={t('createstar.room_keep')} onChange={(next) => setRoom(next.source === 'keep' ? { ...next, name: t('createstar.room_each') } : next)}/>
              </div>
            </div>

            <div>
              <div style={label}>{t('createfrom.orientation')}</div>
              <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
                {ratios.map((option) => (<Ratio key={option} value={option} on={shape === option} busy={busy} onClick={() => setAspect(option)}/>))}
              </div>
            </div>

          </>)}

        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ flex: 1, font: `11px ${mono}`, letterSpacing: '.08em', color: cream(0.4) }}>
            {building
            ? t('build.count', { n: kept.length })
            : t('createstar.kept', { n: kept.length, total: frames.length })}
          </div>
          <button onClick={() => {
            if (busy)
                return;
            if (step === 'setup' && !building)
                setStep('pick');
            else
                onClose();
        }} style={{
            background: 'transparent', border: `1px solid ${cream(0.2)}`,
            borderRadius: 99, color: cream(0.6), font: `9px ${mono}`,
            letterSpacing: '.16em', padding: '9px 16px', cursor: 'pointer',
        }}>{step === 'setup' ? t('createstar.back') : t('action.cancel')}</button>
          {step === 'pick' ? (<button onClick={() => kept.length > 0 && setStep('setup')} disabled={kept.length === 0} style={kept.length === 0 ? disabledBtn : primaryBtn}>{t('createstar.next')}</button>) : (<button onClick={create} disabled={busy || kept.length === 0} style={busy ? disabledBtn : primaryBtn}>{busy ? t('createfrom.working') : t('createstar.go', { n: kept.length })}</button>)}
        </div>
      </div>
    </div>);
}
