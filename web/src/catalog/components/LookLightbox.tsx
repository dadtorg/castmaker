import { useEffect } from 'react';
import { api, mediaUrl, thumbUrl } from '../api';
import { useEscapeLayer } from '../escapeLayers';
import { t } from '../i18n';
import { useStore } from '../store';
import type { Card, Outfit } from '../types';
import { CREAM, cream, mono, serif } from '../ui';
import { contextMenu } from './ContextMenu';
export interface LookSlide {
    id: string;
    cardId: string;
    owner: string;
    name: string;
    file: string;
    ready: boolean;
}
export function cardSlides(card: Card): LookSlide[] {
    return (card.outfits ?? []).flatMap((o: Outfit) => {
        const last = o.renders?.length ? o.renders[o.renders.length - 1] : null;
        return last ? [{ id: o.id, cardId: card.id, owner: card.name, name: o.name,
                file: last.file_path, ready: !!card.age_ok }] : [];
    });
}
export function LookLightbox({ slides, lookId }: {
    slides: LookSlide[];
    lookId: string;
}) {
    const { setLookId, setWriter, action, flash } = useStore();
    const at = slides.findIndex((s) => s.id === lookId);
    const slide = at >= 0 ? slides[at] : null;
    const prev = at > 0 ? slides[at - 1] : null;
    const next = at >= 0 && at < slides.length - 1 ? slides[at + 1] : null;
    const close = () => setLookId(null);
    useEscapeLayer(!!slide, close);
    useEffect(() => {
        if (!slide)
            return;
        const onKey = (event: KeyboardEvent) => {
            const el = event.target;
            if (el instanceof HTMLElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))
                return;
            const to = event.key === 'ArrowLeft' ? prev : event.key === 'ArrowRight' ? next : null;
            if (!to)
                return;
            event.preventDefault();
            setLookId(to.id);
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [slide, prev, next, setLookId]);
    if (!slide)
        return null;
    const open = (newSet: boolean) => {
        setLookId(null);
        setWriter({ cardId: slide.cardId, outfitId: slide.id, newSet });
    };
    const archive = () => {
        const after = next ?? prev;
        void action(() => api.del<{
            cascade: string;
        }>(`/api/outfits/${slide.id}`)).then((res) => {
            if (!res)
                return;
            flash(res.cascade);
            setLookId(after ? after.id : null);
        });
    };
    const menu = (ev: React.MouseEvent) => contextMenu(ev, [
        slide.ready && { label: t('outfit.new_set'), onClick: () => open(true) },
        null,
        { label: t('action.archive'), confirm: true, onClick: archive },
    ]);
    const pill: React.CSSProperties = {
        cursor: 'pointer', border: `1px solid ${cream(0.4)}`, background: 'transparent',
        color: cream(0.9), font: `600 9px ${mono}`, letterSpacing: '.14em',
        padding: '7px 16px', borderRadius: 99,
    };
    const side = (s: LookSlide | null, where: 'left' | 'right') => s && (<img src={thumbUrl(s.file, 'wall')} alt={s.name} onClick={(e) => { e.stopPropagation(); setLookId(s.id); }} style={{
            position: 'absolute', top: '50%', [where]: '2vw', transform: 'translateY(-50%)',
            height: '46vh', maxWidth: '16vw', objectFit: 'cover', borderRadius: 4,
            opacity: 0.28, cursor: 'pointer', transition: 'opacity .15s',
        }} onMouseEnter={(e) => { e.currentTarget.style.opacity = '0.55'; }} onMouseLeave={(e) => { e.currentTarget.style.opacity = '0.28'; }}/>);
    return (<div onClick={close} style={{
            position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(6,5,4,.94)',
            display: 'flex', flexDirection: 'column', alignItems: 'center',
            justifyContent: 'center', gap: 16, padding: '24px 20vw', cursor: 'zoom-out',
        }}>
      {side(prev ?? null, 'left')}
      {side(next ?? null, 'right')}
      <img key={slide.id} src={mediaUrl(slide.file)} alt={slide.name} onClick={(e) => e.stopPropagation()} onContextMenu={menu} style={{
            maxWidth: '100%', maxHeight: 'calc(100vh - 130px)', objectFit: 'contain',
            boxShadow: '0 40px 120px rgba(0,0,0,.8)', cursor: 'default',
        }}/>
      <div onClick={(e) => e.stopPropagation()} style={{ display: 'flex', alignItems: 'center', gap: 14, cursor: 'default' }}>
        <span style={{ font: `italic 500 15px ${serif}`, color: CREAM }}>
          {slide.owner} — {slide.name || t('plate.untitled')}
        </span>
        <span style={{ font: `8.5px ${mono}`, letterSpacing: '.14em', color: cream(0.4) }}>
          {at + 1} / {slides.length}
        </span>
        <button type="button" style={pill} onClick={() => open(false)}>{t('action.edit')}</button>
        <button type="button" style={{ ...pill, opacity: slide.ready ? 1 : 0.4 }} disabled={!slide.ready} onClick={() => open(true)}>+ {t('outfit.new_set')}</button>
      </div>
    </div>);
}
