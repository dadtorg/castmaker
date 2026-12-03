import { useEffect, useState } from 'react';
import { useStore } from '../store';
import { t } from '../i18n';
import { CREAM, INK, cream, ghostBtn, mono, primaryBtn, serif } from '../ui';
import { ACCEPTED_EVENT, accepted as noticeAccepted } from './FirstUseNotice';
const KEY = 'castden.first_steps';
type Saved = {
    status: 'active' | 'done' | 'closed';
    opened: boolean;
    gallery: boolean;
    folded: boolean;
};
function load(): Saved | null {
    try {
        const raw = window.localStorage.getItem(KEY);
        return raw ? JSON.parse(raw) as Saved : null;
    }
    catch {
        return null;
    }
}
function save(state: Saved) {
    try {
        window.localStorage.setItem(KEY, JSON.stringify(state));
    }
    catch { }
}
const fresh: Saved = { status: 'active', opened: false, gallery: false, folded: false };
function restartRequested(): boolean {
    try {
        return new URLSearchParams(window.location.search).get('tour') === '1';
    }
    catch {
        return false;
    }
}
const GREEN = '#8FBF8A';
export function FirstSteps() {
    const { vocab, cards, scenes, gallery, page, openCardId, loaded } = useStore();
    const [state, setState] = useState<Saved | null>(() => (restartRequested() ? fresh : load()));
    const [notice, setNotice] = useState(noticeAccepted);
    const [why, setWhy] = useState(false);
    useEffect(() => {
        const on = () => setNotice(true);
        window.addEventListener(ACCEPTED_EVENT, on);
        return () => window.removeEventListener(ACCEPTED_EVENT, on);
    }, []);
    const update = (next: Saved | null) => {
        setState(next);
        if (next)
            save(next);
    };
    useEffect(() => {
        if (!notice || !loaded || state)
            return;
        update(cards.length === 0 ? fresh : { ...fresh, status: 'closed' });
    }, [notice, loaded, state, cards.length]);
    const made = cards.length > 0;
    const started = scenes.some((s) => s.image_count > 0 || s.rendered_count > 0
        || (s.set_state?.pending_count ?? 0) > 0 || (s.work?.pending ?? 0) > 0);
    const landed = gallery.reduce((sum, g) => sum + (g.rendered_count ?? 0), 0);
    useEffect(() => {
        if (!state || state.status !== 'active')
            return;
        if (made && openCardId && !state.opened)
            update({ ...state, opened: true });
        else if (started && page === 'gallery' && !state.gallery)
            update({ ...state, gallery: true });
    }, [state, made, openCardId, started, page]);
    if (!notice || !vocab || !state || state.status !== 'active')
        return null;
    const noun = vocab.noun.toLowerCase();
    const steps = [
        { done: made, title: t('steps.make_title', { noun }),
            hint: t('steps.make_hint', { noun, button: t('wall.new_cta', { subject: vocab.noun.toUpperCase() }) }) },
        { done: made && state.opened, title: t('steps.open_title'),
            hint: t('steps.open_hint', { noun, wardrobe: vocab.wardrobe_label.toLowerCase() }) },
        { done: started, title: t('steps.set_title'),
            hint: t('steps.set_hint', { new_set: t('card.new_set'), create: t('action.create'), generate: t('scene.generate_set') }) },
        { done: started && state.gallery, title: t('steps.gallery_title'),
            hint: t('steps.gallery_hint', { gallery: t('nav.gallery') }) },
    ];
    const current = steps.findIndex((s) => !s.done);
    const all = current === -1;
    const doneCount = steps.filter((s) => s.done).length;
    if (state.folded) {
        return <div onClick={() => update({ ...state, folded: false })} style={{
                position: 'fixed', left: 16, bottom: 16, zIndex: 34, cursor: 'pointer',
                font: `600 9px ${mono}`, letterSpacing: '.16em', color: INK, background: CREAM,
                padding: '8px 14px', borderRadius: 99, boxShadow: '0 10px 30px rgba(0,0,0,.5)'
            }}>
      {t('steps.head')} · {doneCount}/{steps.length}
    </div>;
    }
    return <div role="complementary" aria-label={t('steps.head')} style={{
            position: 'fixed', left: 16, bottom: 16, zIndex: 34, width: 'min(360px, calc(100vw - 32px))',
            maxHeight: 'calc(100vh - 90px)', overflowY: 'auto',
            background: INK, color: CREAM, border: `1px solid ${cream(0.2)}`, borderRadius: 12,
            boxShadow: '0 18px 50px rgba(0,0,0,.6)', padding: '16px 18px 14px'
        }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{ font: `600 9.5px ${mono}`, letterSpacing: '.16em', color: cream(0.6), flex: 1 }}>
        {t('steps.head')} · {doneCount}/{steps.length}
      </div>
      <span title={t('steps.fold')} onClick={() => update({ ...state, folded: true })} style={{ cursor: 'pointer', font: `12px ${mono}`, color: cream(0.5), padding: '0 4px' }}>–</span>
      <span title={t('steps.close')} onClick={() => update({ ...state, status: 'closed' })} style={{ cursor: 'pointer', font: `12px ${mono}`, color: cream(0.5), padding: '0 4px' }}>×</span>
    </div>

    {all
            ? <div style={{ margin: '12px 0 4px' }}>
          <div style={{ font: `500 20px ${serif}` }}>{t('steps.all_title')}</div>
          <p style={{ font: `400 14px/1.5 ${serif}`, color: cream(0.75), margin: '6px 0 14px' }}>
            {t('steps.all_body', { count: landed })}
          </p>
          <button style={primaryBtn} onClick={() => update({ ...state, status: 'done' })}>{t('steps.finish')}</button>
        </div>
            : <ol style={{ listStyle: 'none', padding: 0, margin: '12px 0 0' }}>
          {steps.map((s, i) => {
                    const now = i === current;
                    return <li key={i} style={{ display: 'flex', gap: 10, padding: '7px 0',
                            opacity: s.done || now ? 1 : 0.45 }}>
              <span style={{ flex: 'none', width: 20, height: 20, borderRadius: 99, display: 'grid',
                            placeItems: 'center', font: `600 10px ${mono}`,
                            color: s.done ? INK : now ? INK : cream(0.6),
                            background: s.done ? GREEN : now ? CREAM : 'transparent',
                            border: `1px solid ${s.done ? GREEN : now ? CREAM : cream(0.3)}` }}>
                {s.done ? '✓' : i + 1}
              </span>
              <div style={{ minWidth: 0 }}>
                <div style={{ font: `500 16px ${serif}`,
                            textDecoration: s.done ? 'line-through' : 'none', color: s.done ? cream(0.55) : CREAM }}>
                  {s.title}
                </div>
                {now && <div style={{ font: `400 13.5px/1.45 ${serif}`, color: cream(0.75), marginTop: 3 }}>
                  {s.hint}
                  {i === 3 && <div style={{ font: `10px ${mono}`, color: GREEN, marginTop: 6 }}>
                    {t('steps.landed', { count: landed })}
                  </div>}
                </div>}
              </div>
            </li>;
                })}
        </ol>}

    
    {!all && <div style={{ borderTop: `1px solid ${cream(0.12)}`, marginTop: 8, paddingTop: 10 }}>
      <div onClick={() => setWhy(!why)} style={{ cursor: 'pointer', font: `600 9px ${mono}`,
                letterSpacing: '.14em', color: '#D9A441' }}>
        {why || current === 0 || current === 3 ? '▾' : '▸'} {t('steps.wait_head')}
      </div>
      {(why || current === 0 || current === 3) && <div style={{ font: `400 13px/1.5 ${serif}`, color: cream(0.72) }}>
        <p style={{ margin: '6px 0 0' }}>{t('steps.wait_pod')}</p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 6, margin: '8px 0' }}>
          {([['steps.wait_half', 'steps.wait_half_val'], ['steps.wait_most', 'steps.wait_most_val'],
                    ['steps.wait_slow', 'steps.wait_slow_val']] as [string, string][]).map(([name, value]) => <div key={name} style={{ border: `1px solid ${cream(0.14)}`, borderRadius: 6, padding: '6px 8px' }}>
              <div style={{ font: `500 17px ${serif}`, color: CREAM }}>{t(value)}</div>
              <div style={{ font: `9px ${mono}`, color: cream(0.5), letterSpacing: '.06em' }}>{t(name)}</div>
            </div>)}
        </div>
        <p style={{ margin: '4px 0 0' }}>{t('steps.wait_many')}</p>
        <p style={{ margin: '6px 0 0' }}>{t('steps.wait_first')}</p>
        <p style={{ margin: '6px 0 0', color: cream(0.5) }}>{t('steps.wait_leave')}</p>
      </div>}
    </div>}

    {!all && <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 10 }}>
      <button style={{ ...ghostBtn, padding: '4px 10px' }} onClick={() => update({ ...state, status: 'closed' })}>
        {t('steps.skip')}
      </button>
    </div>}
  </div>;
}
