
import { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useSceneDetail, useStore } from '../store';
import { AMBER, cream, disabledBtn, ghostBtn, mono, placeholderGrad, primaryBtn, serif } from '../ui';
import { AddShotDialog } from './AddShotDialog';
import { ActionBtn, Skeleton } from './bits';
import { DropOutCTA } from './DropIn';
import { imgCaption, openShotInViewer } from './Gallery';
import { Frame } from './plate';
import { isShotNumber } from '../urlState';
function SetSkeleton({ portrait }: {
    portrait: boolean;
}) {
    return (<div style={{ padding: '22px 36px 130px' }}>
      <Skeleton style={{ width: 150, height: 26, borderRadius: 99 }}/>
      <div style={{ margin: '26px 0 30px' }}>
        <Skeleton style={{ width: 240, height: 10, borderRadius: 99 }}/>
        <Skeleton style={{ width: 520, height: 46, borderRadius: 4, marginTop: 12 }}/>
        <Skeleton style={{ width: 380, height: 16, borderRadius: 4, marginTop: 12 }}/>
      </div>
      <div style={{ display: 'flex', gap: 26, flexWrap: 'wrap' }}>
        {Array.from({ length: 4 }, (_, i) => (<Skeleton key={i} style={{ width: portrait ? 340 : 540, height: portrait ? 453 : 304, borderRadius: 8 }}/>))}
      </div>
    </div>);
}
export function SetView({ sceneId }: {
    sceneId: string;
}) {
    const { vocab, loaded, gallery, galleryLoaded, labels, setViewer, setSetViewId, setSceneDrawerId, imageDrawerId, setImageDrawerId, viewShot, setViewShot, linkSet, setOpenCardId, setPage, action, flash } = useStore();
    const [adding, setAdding] = useState(false);
    const scene = useSceneDetail(sceneId);
    useEffect(() => {
        if (!scene || scene.summary || !scene.images)
            return;
        const pendingNumber = !!imageDrawerId && isShotNumber(imageDrawerId);
        if (!pendingNumber && !viewShot)
            return;
        if (linkSet && linkSet !== scene.id && linkSet !== String(scene.set_no)) {
            if (viewShot)
                setViewShot(null);
            if (pendingNumber)
                setImageDrawerId(null);
            return;
        }
        const shot = (n: string) => scene.images.find((image) => image.position === Number(n) - 1)
            ?? scene.images.find((image) => image.id === n);
        if (imageDrawerId && isShotNumber(imageDrawerId))
            setImageDrawerId(shot(imageDrawerId)?.id ?? null);
        if (!viewShot)
            return;
        const hit = shot(viewShot);
        if (!hit) {
            setViewShot(null);
            return;
        }
        if (openShotInViewer(gallery, labels, setViewer, scene.id, hit.id, 'scenes')) {
            setViewShot(null);
            return;
        }
        if (galleryLoaded) {
            setViewShot(null);
            setImageDrawerId(hit.id);
        }
    }, [scene, imageDrawerId, viewShot, linkSet, gallery, galleryLoaded, labels, setImageDrawerId, setViewShot, setViewer]);
    if ((!scene && !loaded) || scene?.summary)
        return <SetSkeleton portrait={vocab?.orientation !== 'landscape'}/>;
    if (!scene || !vocab)
        return null;
    const portrait = vocab.orientation === 'portrait';
    const generate = () => {
        if (scene.gate)
            return;
        return action(() => api.post<{
            queued: number;
        }>(`/api/scenes/${scene.id}/produce`));
    };
    return (<div style={{ position: 'relative', minHeight: 'calc(100vh - 58px)', overflow: 'hidden' }}>
      <div style={{ position: 'absolute', inset: -60, background: placeholderGrad(scene.id + scene.title), filter: 'blur(90px) saturate(1.15)', opacity: 0.6 }}/>
      <div style={{ position: 'absolute', inset: 0, background: 'radial-gradient(120% 120% at 50% 25%, transparent 30%, rgba(10,8,6,.82))' }}/>
      <div style={{ position: 'relative', padding: '22px 36px 130px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <div onClick={() => setSetViewId(null)} style={{ ...ghostBtn, background: 'rgba(10,8,7,.35)' }}>
            ← {t('set.back_to_scene_sets')}
          </div>
          <div style={{ flex: 1 }}/>
          
          <div onClick={() => !scene.gate && setAdding(true)} title={t('set.add_one_image_say')} style={{
            ...ghostBtn,
            background: 'rgba(10,8,7,.35)',
            ...(scene.gate ? { cursor: 'default', color: cream(0.25) } : null),
        }}>
            + {t('set.add_shot')}
          </div>
          <div onClick={() => setSceneDrawerId(scene.id)} style={{ ...ghostBtn, background: 'rgba(10,8,7,.35)' }}>
            ✎ {t('set.edit_set')}
          </div>
          
          <DropOutCTA context={{ kind: 'scene', sceneId: scene.id }} style={{ background: 'rgba(10,8,7,.35)' }}/>
          <ActionBtn disabled={!!scene.gate} busyLabel={t('action.queued')} style={scene.gate ? disabledBtn : primaryBtn} onRun={generate}>{t('action.generate')}</ActionBtn>
        </div>

        <div style={{ margin: '26px 0 30px', maxWidth: 780 }}>
          
          <div style={{ font: `500 16px ${mono}`, letterSpacing: '.14em', color: '#F5EFE6' }}>
            #{scene.set_no}
          </div>
          <div style={{ font: `500 8.5px ${mono}`, letterSpacing: '.26em', color: 'rgba(245,238,230,.55)', marginTop: 8 }}>
            LOCATION — {scene.locations.map((l) => l.name).join(' · ').toUpperCase() || '—'}
          </div>
          <div style={{ font: `500 54px/1 ${serif}`, color: '#F5EFE6', marginTop: 10, textShadow: '0 2px 30px rgba(0,0,0,.5)' }}>
            {scene.title}
          </div>
          <div style={{ font: `italic 400 16px ${serif}`, color: 'rgba(245,238,230,.75)', marginTop: 8 }}>
            {scene.direction}
          </div>
          <div style={{ display: 'flex', gap: 6, marginTop: 14, flexWrap: 'wrap', alignItems: 'center' }}>
            {scene.cast.map((member) => (<span key={member.card_id} onClick={() => {
                setSetViewId(null);
                setPage('cards');
                setOpenCardId(member.card_id);
            }} style={{
                cursor: 'pointer', font: `8.5px ${mono}`, color: 'rgba(255,255,255,.9)',
                background: 'rgba(10,8,7,.45)', border: '1px solid rgba(255,255,255,.16)',
                padding: '4px 10px', borderRadius: 99,
            }}>
                {member.card_name.split(' ')[0]}
                {member.outfit_name ? ` — ${member.outfit_name}` : ''}
              </span>))}
            <span style={{ font: `8.5px ${mono}`, letterSpacing: '.12em', color: cream(0.45), marginLeft: 6 }}>
              {scene.style.toUpperCase()} · INT {scene.intensity} · {scene.aspect_ratio} · {scene.rendered_count}/{scene.image_count} RENDERED
            </span>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 26, flexWrap: 'wrap', alignItems: 'flex-start' }}>
          {scene.images.map((image) => {
            const has = !!image.current_render;
            let stateLabel: string = image.state.replace('_', ' ').toUpperCase();
            if (image.state === 'writing')
                stateLabel = t('action.writing');
            if (image.state === 'rendering')
                stateLabel = t('action.rendering');
            const awaiting = (image.pending_pick ?? 0) > 1 && image.render_count > 1;
            return (<div key={image.id} onClick={() => {
                    if (awaiting
                        && openShotInViewer(gallery, labels, setViewer, scene.id, image.id, 'scenes'))
                        return;
                    setImageDrawerId(image.id);
                }} style={{ cursor: 'pointer' }}>
                <Frame src={has ? image.current_render!.file_path : null} seed={image.id} alt={image.beat || ''} radius={8} tier="plate" style={{
                    width: portrait ? 340 : 540, height: portrait ? 453 : 304,
                    border: has ? `1px solid ${cream(0.12)}` : `1px dashed ${cream(0.28)}`,
                    boxShadow: '0 26px 54px rgba(0,0,0,.55)',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    padding: 22, boxSizing: 'border-box',
                    ...(has ? null : { background: 'rgba(12,10,8,.55)' }),
                }}>
                  
                  {!has && (<span style={{ font: `italic 400 15px/1.6 ${serif}`, color: cream(0.6), textAlign: 'center' }}>
                      “{image.beat || image.brief || t('set.unwritten_beat')}”
                    </span>)}
                  
                  {awaiting && (<span style={{
                        position: 'absolute', inset: 0, pointerEvents: 'none',
                        background: 'rgba(10,8,7,.52)', border: `2px solid ${AMBER}`,
                        borderRadius: 8, boxSizing: 'border-box',
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                    }}>
                      <span style={{
                        font: `600 10px ${mono}`, letterSpacing: '.16em',
                        color: '#161311', background: AMBER, borderRadius: 99,
                        padding: '7px 15px',
                    }}>
                        {t('gallery.awaiting_pick', { n: image.pending_pick })}
                      </span>
                    </span>)}
                </Frame>
                <div style={{ font: `8px ${mono}`, letterSpacing: '.16em', color: cream(0.45), marginTop: 8, textAlign: 'center' }}>
                  {imgCaption(scene.set_no, image.position)} — {stateLabel}
                </div>
              </div>);
        })}

          
          <div onClick={() => !scene.gate && setAdding(true)} title={t('set.add_one_image_say')} style={{
            cursor: scene.gate ? 'default' : 'pointer',
            width: portrait ? 340 : 540, height: portrait ? 453 : 304,
            borderRadius: 8, border: `1px dashed ${cream(0.2)}`,
            background: 'rgba(12,10,8,.4)', boxSizing: 'border-box',
            display: 'flex', flexDirection: 'column', alignItems: 'center',
            justifyContent: 'center', gap: 8, padding: 22,
        }}>
            <span style={{ font: `300 34px ${serif}`, color: cream(0.4) }}>+</span>
            <span style={{ font: `8.5px ${mono}`, letterSpacing: '.2em', color: cream(0.45) }}>{t('set.add_one_shot')}</span>
            <span style={{ font: `italic 400 13.5px/1.5 ${serif}`, color: cream(0.35), textAlign: 'center', maxWidth: 240 }}>{t('set.say_exactly')}</span>
          </div>
        </div>
      </div>

      {adding && (<AddShotDialog scene={scene} onClose={() => setAdding(false)} onAdded={(image) => {
                setAdding(false);
                setImageDrawerId(image.id);
                flash(t('set.shot_added'));
            }}/>)}
    </div>);
}
