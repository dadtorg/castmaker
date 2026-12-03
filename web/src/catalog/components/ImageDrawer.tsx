import React, { useEffect, useState } from 'react';
import { api } from '../api';
import { t } from '../i18n';
import { useStore } from '../store';
import type { Scene, SceneImageFull } from '../types';
import { AMBER, CREAM, cream, disabledBtn, drawerShell, ghostBtn, mono, primaryBtn, serif } from '../ui';
import { ActionBtn, StateChip } from './bits';
import { Frame, Lightbox, PromptPeek } from './plate';
const labelStyle: React.CSSProperties = {
    font: `8px ${mono}`,
    letterSpacing: '.16em',
    color: cream(0.35),
};
export function ImageDrawer({ imageId }: {
    imageId: string;
}) {
    const { scenes, setImageDrawerId, save, action } = useStore();
    const [image, setImage] = useState<SceneImageFull | null>(null);
    const [revPick, setRevPick] = useState(-1);
    const [zoom, setZoom] = useState(false);
    const lab = false;
    const scene: Scene | undefined = scenes.find((s) => s.id === image?.scene_id);
    const load = async () => {
        const fresh = await api.get<SceneImageFull>(`/api/images/${imageId}`);
        setImage(fresh);
        return fresh;
    };
    useEffect(() => {
        setRevPick(-1);
        load().catch(() => setImageDrawerId(null));
    }, [imageId]);
    useEffect(() => {
        if (!image)
            return;
        const fromStore = scenes.flatMap((s) => s.images).find((i) => i.id === imageId);
        if (fromStore && (fromStore.rev !== image.rev || fromStore.render_count !== image.render_count || fromStore.state !== image.state)) {
            load().catch(() => undefined);
        }
    }, [scenes]);
    if (!image || !scene)
        return null;
    const close = () => setImageDrawerId(null);
    const ready = !scene.gate;
    const renders = image.renders ?? [];
    const revIndex = revPick < 0 ? renders.length - 1 : revPick;
    const currentRender = renders[revIndex];
    const canRender = ready && image.prompt.trim() !== '';
    const patch = (fields: Record<string, unknown>) => save(async () => {
        await api.patch(`/api/images/${image.id}`, { base_rev: image.rev, ...fields });
        await load();
    }, { conflictKind: 'image', conflictId: image.id, mine: fields, merged: true });
    const writeAndRender = () => action(() => api.post(`/api/images/${image.id}/write`, { and_render: true }));
    const render = () => {
        if (!canRender)
            return;
        action(() => api.post(`/api/images/${image.id}/render`, {}));
    };
    const busy = image.state === 'writing' || image.state === 'rendering' || image.state === 'queued';
    const stateTone = image.state === 'error' ? 'amber' : busy ? 'active' : 'idle';
    return (<div style={{ position: 'fixed', inset: 0, zIndex: 40 }}>
      <div onClick={close} style={{ position: 'absolute', inset: 0, background: 'rgba(8,6,5,.55)' }}/>
      <div style={{ ...drawerShell, width: 480 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ font: `600 9px ${mono}`, letterSpacing: '.22em', color: '#D9C9A8' }}>
              IMAGE {String(image.position + 1).padStart(2, '0')} — {scene.title}
            </span>
            <StateChip label={image.state.replace('_', ' ').toUpperCase()} tone={stateTone} pulse={busy}/>
          </div>
          <div onClick={close} style={{ cursor: 'pointer', font: `14px ${mono}`, color: cream(0.5), padding: '2px 6px' }}>✕</div>
        </div>

        
        {currentRender ? (<div style={{ display: 'flex', gap: 14, alignItems: 'flex-start', marginBottom: 18 }}>
            <div style={{ background: '#F2EDE4', padding: '8px 8px 0', boxShadow: '0 10px 24px rgba(0,0,0,.5)', flex: 'none' }}>
              <div style={{ position: 'relative' }}>
                <Frame src={currentRender.file_path} seed={currentRender.id} eager tier="plate" onClick={() => setZoom(true)} title={t('image.click_inspect')} style={{
                width: 200,
                aspectRatio: `${currentRender.width || 3} / ${currentRender.height || 4}`,
                cursor: 'zoom-in',
            }}/>
                <PromptPeek prompt={image.prompt} negative={image.negative_prompt} meta={t('plate.rev_seed_provider', { rev: currentRender.revision, seed: currentRender.seed, provider: currentRender.provider })}/>
              </div>
              <div style={{ font: `8px ${mono}`, letterSpacing: '.1em', color: '#8A8177', textAlign: 'center', padding: '6px 0 8px' }}>
                REV {currentRender.revision} / {renders.length}
              </div>
            </div>
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                {renders.map((render, i) => (<Frame key={render.id} src={render.file_path} seed={render.id} onClick={() => setRevPick(i)} tier="wall" style={{ cursor: 'pointer', width: 30, height: 38, flex: 'none', border: `2px solid ${i === revIndex ? CREAM : 'transparent'}`, opacity: i === renders.length - 1 ? 1 : 0.55 }}/>))}
              </div>
              <div style={{ font: `9px/1.8 ${mono}`, color: cream(0.5) }}>
                {currentRender.provider.toUpperCase()} · SEED {currentRender.seed}
              </div>
              <div onClick={render} style={canRender ? { ...ghostBtn, alignSelf: 'flex-start' } : { ...ghostBtn, alignSelf: 'flex-start', cursor: 'default', color: cream(0.25) }}>
                ↻ {t('gallery.re_render')}
              </div>
            </div>
          </div>) : (<div style={{ border: `1px dashed ${cream(0.2)}`, borderRadius: 6, padding: 26, textAlign: 'center', font: `italic 400 14px ${serif}`, color: cream(0.45), marginBottom: 18 }}>
            {busy ? t('image.working') : t('image.no_image_yet')}
          </div>)}

        
        <div key={image.id + ':' + image.rev} style={{ border: `1px solid ${cream(0.12)}`, borderRadius: 6, padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 10 }}>
          <ShotFields image={image} scene={scene} onPatch={patch}/>
        </div>

        
        <div style={{ margin: '14px 0 0' }}>
          <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginBottom: 6 }}>
            <span style={{ font: `8.5px ${mono}`, letterSpacing: '.24em', color: cream(0.45) }}>{t('image.prompt')}</span>
          </div>
          <PromptEditor key={'p' + image.id + ':' + image.rev} image={image} onPatch={patch}/>
        </div>

        
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 14 }}>
          <ActionBtn disabled={!ready || busy} busyLabel={t('action.writing')} style={ready && !busy ? primaryBtn : disabledBtn} onRun={() => writeAndRender()}>
            {busy ? t('action.working') : t('image.write_and_render')}
          </ActionBtn>
          <div style={{ flex: 1 }}/>
          
          <div onClick={() => action(() => api.del<{
            cascade: string;
        }>(`/api/images/${image.id}`))
            .then((r) => r && close())} title={t('image.remove_shot_note')} style={{ cursor: 'pointer', font: `8.5px ${mono}`, letterSpacing: '.14em', color: cream(0.4) }}>{t('image.delete_shot')}</div>
        </div>

        
        
        <></>

        {(image.history ?? []).length > 0 && (<>
            <div style={{ font: `8px ${mono}`, letterSpacing: '.2em', color: cream(0.35), margin: '16px 0 6px' }}>{t('image.history')}</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
              {(image.history ?? []).map((entry) => (<div key={entry.id} style={{ display: 'flex', gap: 10, alignItems: 'baseline', border: `1px solid ${cream(0.08)}`, borderRadius: 5, padding: '7px 10px' }}>
                  <span style={{ font: `7.5px ${mono}`, color: cream(0.35), flex: 'none', width: 90 }}>
                    {new Date(entry.created_at).toLocaleString()}
                  </span>
                  <span style={{ font: `9.5px ${mono}`, color: cream(0.55), flex: 1, minWidth: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {entry.prompt}
                  </span>
                  <span onClick={() => action(async () => {
                    await api.post(`/api/images/${image.id}/restore/${entry.id}`);
                    await load();
                })} style={{ cursor: 'pointer', font: `600 7.5px ${mono}`, letterSpacing: '.1em', color: '#D9C9A8', flex: 'none' }}>{t('action.restore')}</span>
                </div>))}
            </div>
          </>)}
      </div>

      {lab && <></>}
      {zoom && currentRender && (<Lightbox render={currentRender} caption={image.beat || t('image.shot_n', { n: image.position + 1 })} prompt={image.prompt} onClose={() => setZoom(false)}/>)}
    </div>);
}
function ShotFields({ image, scene, onPatch, }: {
    image: SceneImageFull;
    scene: Scene;
    onPatch: (fields: Record<string, unknown>) => void;
}) {
    const [beat, setBeat] = useState(image.beat);
    const [camera, setCamera] = useState(image.camera);
    const [ask, setAsk] = useState(image.brief);
    return (<>
      
      <div>
        <span style={{ ...labelStyle, color: '#D9C9A8' }}>
          {t('image.your_ask')} {image.brief.trim() ? '' : `— ${t('image.optional')}`}
        </span>
        <textarea value={ask} onChange={(e) => setAsk(e.target.value)} onBlur={() => ask !== image.brief && onPatch({ brief: ask })} placeholder={t('image.ask_placeholder_note')} style={{
            width: '100%', boxSizing: 'border-box', minHeight: 40, marginTop: 4,
            background: cream(0.05), border: `1px solid ${cream(image.brief.trim() ? 0.2 : 0.1)}`,
            borderRadius: 6, color: CREAM, font: `italic 400 14px/1.55 ${serif}`,
            padding: '9px 11px', resize: 'vertical',
        }}/>
      </div>
      
      <FreedomToggle on={image.freedom} onChange={(v) => onPatch({ freedom: v })}/>

      <div style={{ opacity: image.freedom ? 0.35 : 1, transition: 'opacity .15s' }}>
        <span style={labelStyle}>{t('image.beat')}</span>
        <textarea value={beat} onChange={(e) => setBeat(e.target.value)} onBlur={() => beat !== image.beat && onPatch({ beat })} style={{ width: '100%', boxSizing: 'border-box', minHeight: 44, marginTop: 4, background: 'transparent', border: 'none', color: CREAM, font: `italic 400 15px/1.5 ${serif}`, padding: 0 }}/>
      </div>
      <div style={{ display: 'flex', gap: 14, opacity: image.freedom ? 0.35 : 1, transition: 'opacity .15s' }}>
        <div style={{ flex: 1 }}>
          <span style={labelStyle}>{t('shot.camera')}</span>
          <input value={camera} onChange={(e) => setCamera(e.target.value)} onBlur={() => camera !== image.camera && onPatch({ camera })} style={{ width: '100%', boxSizing: 'border-box', marginTop: 4, background: 'transparent', border: 'none', borderBottom: `1px solid ${cream(0.14)}`, color: cream(0.85), font: `11px ${mono}`, padding: '3px 0' }}/>
        </div>
        <div style={{ flex: 1 }}>
          <span style={labelStyle}>{t('scene.location')}</span>
          <select value={image.location_id ?? ''} onChange={(e) => onPatch({ location_id: e.target.value || null })} style={{ width: '100%', marginTop: 4, background: '#161311', border: `1px solid ${cream(0.2)}`, borderRadius: 5, color: CREAM, font: `10px ${mono}`, padding: '5px 6px' }}>
            <option value="">—</option>
            {scene.locations.map((location) => (<option key={location.id} value={location.id}>{location.name}</option>))}
          </select>
        </div>
      </div>
    </>);
}
function FreedomToggle({ on, onChange }: {
    on: boolean;
    onChange: (v: boolean) => void;
}) {
    return (<div onClick={() => onChange(!on)} style={{
            cursor: 'pointer', display: 'flex', alignItems: 'flex-start', gap: 10,
            padding: '10px 12px', borderRadius: 7,
            border: `1px solid ${on ? AMBER : cream(0.14)}`,
            background: on ? 'rgba(196,138,58,.09)' : 'transparent',
            transition: 'background .15s, border-color .15s',
        }}>
      <div style={{
            flex: '0 0 auto', width: 30, height: 17, borderRadius: 99, marginTop: 1,
            background: on ? AMBER : cream(0.18), position: 'relative',
            transition: 'background .15s',
        }}>
        <div style={{
            position: 'absolute', top: 2, left: on ? 15 : 2, width: 13, height: 13,
            borderRadius: '50%', background: on ? '#12100E' : cream(0.55),
            transition: 'left .15s',
        }}/>
      </div>
      <div>
        <div style={{ font: `9px ${mono}`, letterSpacing: '.2em', color: on ? AMBER : cream(0.6) }}>{t('image.freedom')}</div>
        <div style={{ font: `italic 400 12.5px/1.5 ${serif}`, color: cream(0.55), marginTop: 3 }}>
          {on
            ? t('image.writer_note')
            : t('image.built_from_scene')}
        </div>
      </div>
    </div>);
}
function PromptEditor({ image, onPatch }: {
    image: SceneImageFull;
    onPatch: (fields: Record<string, unknown>) => void;
}) {
    const [prompt, setPrompt] = useState(image.prompt);
    const [negative, setNegative] = useState(image.negative_prompt);
    return (<>
      <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} onBlur={() => prompt !== image.prompt && onPatch({ prompt })} style={{ width: '100%', boxSizing: 'border-box', minHeight: 110, background: '#161311', border: `1px solid ${cream(0.14)}`, borderRadius: 6, color: cream(0.9), font: `11px/1.7 ${mono}`, padding: '12px 14px' }}/>
      <textarea value={negative} onChange={(e) => setNegative(e.target.value)} onBlur={() => negative !== image.negative_prompt && onPatch({ negative_prompt: negative })} style={{ width: '100%', boxSizing: 'border-box', minHeight: 30, marginTop: 6, background: '#161311', border: `1px solid ${cream(0.1)}`, borderRadius: 6, color: cream(0.55), font: `10px/1.6 ${mono}`, padding: '9px 14px' }}/>
    </>);
}
