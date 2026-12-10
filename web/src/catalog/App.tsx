import { ThemeFilesBanner, ThemeUpdateBanner } from './components/ThemeFilesBanner';
import { ThemeInstall } from './components/ThemeInstall';
import { AttributeCreateDialog } from './components/AttributeFields';
import { useEffect, useState } from 'react';
import { useScrollMemory } from './scrollMemory';
import { useStore } from './store';
import { CardWall } from './components/CardWall';
import { CardView } from './components/CardView';
import { OutfitDrawer } from './components/OutfitDrawer';
import { ScenesBoard } from './components/ScenesBoard';
import { SetView } from './components/SetView';
import { SceneDrawer } from './components/SceneDrawer';
import { ImageDrawer } from './components/ImageDrawer';
import { FullscreenViewer, Gallery } from './components/Gallery';
import { Dataset } from './components/Dataset';
import { JobDock } from './components/JobDock';
import { DropInButton } from './components/DropIn';
import { ShowcaseButton } from './components/Showcase';
import { SettingsPage } from './components/SettingsPage';
import { RecipeWorkshop } from './components/RecipeWorkshop';
import { FirstUseNotice } from './components/FirstUseNotice';
import { FirstSteps } from './components/FirstSteps';
import { BusyBar, Skeleton, SkeletonGrid } from './components/bits';
import { ContextMenuHost } from './components/ContextMenu';
import { CREAM, INK, cream, mono, serif } from './ui';
import { t } from './i18n';
import type { Page } from './store';
import { isShotNumber } from './urlState';
const PAGES: {
    key: Page;
    label: (genrePageLabel: string) => string;
}[] = [
    { key: 'cards', label: (l) => l },
    { key: 'scenes', label: () => t('nav.scenes') },
    { key: 'gallery', label: () => t('nav.gallery') },
    { key: 'dataset', label: () => t('nav.dataset') },
    { key: 'settings', label: () => t('nav.settings') },
];
export default function App() {
    const store = useStore();
    const { meta, vocab, cat, page, saveState, toast, working, openCardId, setViewId, writer, sceneDrawerId, imageDrawerId, viewer, backStack, goBack, } = store;
    const [scroller, setScroller] = useState<HTMLDivElement | null>(null);
    useScrollMemory(scroller, `${cat}/${page}/${openCardId ?? ''}/${setViewId ?? ''}`);
    useEffect(() => {
        if (page === 'dataset' && vocab && !vocab.dataset)
            store.setPage('gallery');
    }, [page, vocab, store.setPage]);
    if (!meta || !vocab) {
        return (<div style={{ height: '100vh', display: 'flex', flexDirection: 'column', background: INK, color: CREAM }}>
        <div style={{ flex: 'none', height: 58, display: 'flex', alignItems: 'center', gap: 20, padding: '0 26px', borderBottom: `1px solid ${cream(0.12)}`, position: 'relative' }}>
          <Skeleton style={{ width: 150, height: 17, borderRadius: 3 }}/>
          <Skeleton style={{ width: 96, height: 20, borderRadius: 99 }}/>
          <Skeleton style={{ width: 210, height: 10, borderRadius: 99 }}/>
          <BusyBar on/>
        </div>
        <div style={{ flex: 1, overflow: 'hidden', padding: '36px 48px' }}>
          <Skeleton style={{ width: 300, height: 30, borderRadius: 3, marginBottom: 30 }}/>
          <SkeletonGrid count={12} w={216} h={284} caption={1}/>
        </div>
        <div style={{ flex: 'none', textAlign: 'center', padding: '14px 0 22px' }}>
          <span style={{ font: `italic 400 15px ${serif}`, color: cream(0.45) }}>{t('app.loading')}</span>
          <div style={{ font: `10px ${mono}`, marginTop: 7, color: cream(0.28) }}>
            {t('app.api_hint')}
          </div>
        </div>
      </div>);
    }
    const saveLabel = saveState === 'saved' ? `${t('save.saved')} ✓`
        : saveState === 'saving' ? t('save.saving')
            : saveState === 'conflict' ? t('save.conflict')
                : t('save.error');
    return (<div style={{ height: '100vh', display: 'flex', flexDirection: 'column', background: INK, color: CREAM }}>
      <ThemeFilesBanner />
      <ThemeUpdateBanner />
      <div style={{ flex: 'none', height: 58, display: 'flex', alignItems: 'center', gap: 20, padding: '0 26px', borderBottom: `1px solid ${cream(0.12)}`, position: 'relative', zIndex: 30 }}>
        <div style={{ font: `500 21px ${serif}`, letterSpacing: '.02em' }}>{vocab.wall_title}</div>
        <div style={{ display: 'flex', gap: 6 }}>
          {Object.keys(meta.categories).map((c) => (<div key={c} onClick={() => store.setCat(c)} style={{
                cursor: 'pointer', font: `600 9px ${mono}`, letterSpacing: '.18em',
                padding: '5px 13px', borderRadius: 99,
                color: cat === c ? INK : cream(0.55),
                background: cat === c ? CREAM : 'transparent',
                border: `1px solid ${cat === c ? CREAM : cream(0.18)}`,
            }}>
              {meta.categories[c]!.label}
            </div>))}
        </div>
        <div style={{ display: 'flex', gap: 18, marginLeft: 10 }}>
          {PAGES.filter(({ key }) => key !== 'dataset' || !!vocab.dataset).map(({ key, label }) => (<div key={key} onClick={() => {
                if (page !== key)
                    return store.setPage(key);
                store.setOpenCardId(null);
                store.setSetViewId(null);
            }} style={{
                cursor: 'pointer', font: `500 10px ${mono}`, letterSpacing: '.16em',
                color: page === key ? CREAM : cream(0.4),
                padding: '20px 0 18px',
                borderBottom: `1px solid ${page === key ? CREAM : 'transparent'}`,
            }}>
              {label(vocab.page_label)}
            </div>))}
        </div>
        
        {backStack.length > 0 && (<div onClick={goBack} title={t('nav.back')} style={{
                cursor: 'pointer', marginLeft: 18, alignSelf: 'center',
                font: `500 9px ${mono}`, letterSpacing: '.14em', color: cream(0.6),
                border: `1px solid ${cream(0.22)}`, borderRadius: 99,
                padding: '5px 12px', whiteSpace: 'nowrap',
            }}>
            ← {backStack[backStack.length - 1]!.label || t('nav.back')}
          </div>)}
        <div style={{ flex: 1 }}/>
        
        <ShowcaseButton />
        
        <DropInButton />
        
        <select value={store.locale} onChange={(e) => store.setLocale(e.target.value)} aria-label={t('app.language')} style={{
            font: `500 10px ${mono}`, letterSpacing: '.1em',
            color: cream(0.62), background: 'transparent',
            border: `1px solid ${cream(0.18)}`, borderRadius: 99,
            padding: '5px 9px', marginRight: 16, cursor: 'pointer',
            appearance: 'none',
        }}>
          {meta.locales.map((l) => (<option key={l.code} value={l.code} style={{ background: INK, color: CREAM }}>
              {l.name}
            </option>))}
        </select>
        <div style={{ font: `9px ${mono}`, letterSpacing: '.16em', color: saveState === 'saved' ? cream(0.35) : saveState === 'saving' ? '#D9C9A8' : '#D9A441' }}>
          {saveLabel}
        </div>
        
        <BusyBar on={working}/>
      </div>

      <div ref={setScroller} style={{ flex: 1, overflow: 'auto', position: 'relative', background: 'radial-gradient(70% 40% at 50% 0%, rgba(255,236,210,.07), transparent 70%)' }}>
        {page === 'cards' && !openCardId && <CardWall />}
        {page === 'cards' && openCardId && <CardView cardId={openCardId}/>}
        {page === 'scenes' && !setViewId && <ScenesBoard />}
        {page === 'scenes' && setViewId && <SetView sceneId={setViewId}/>}
        {page === 'gallery' && <Gallery />}
        {page === 'dataset' && vocab.dataset && <Dataset />}
        {page === 'settings' && <SettingsPage workshop={<RecipeWorkshop />}/>}
      </div>

      {store.attributeRequest && <AttributeCreateDialog request={store.attributeRequest}/>}
      {writer && writer.outfitId && <OutfitDrawer />}
      {sceneDrawerId && <SceneDrawer sceneId={sceneDrawerId}/>}
      
      {imageDrawerId && !isShotNumber(imageDrawerId) && <ImageDrawer imageId={imageDrawerId}/>}
      {viewer && <FullscreenViewer />}
      <JobDock />
      <ContextMenuHost />
      <FirstSteps />
      <FirstUseNotice />
      <ThemeInstall />

      {toast && (<div style={{
                position: 'fixed', left: '50%', transform: 'translateX(-50%)', bottom: 110, zIndex: 70,
                font: `10px ${mono}`, letterSpacing: '.08em', color: INK, background: CREAM,
                padding: '9px 18px', borderRadius: 99, boxShadow: '0 10px 30px rgba(0,0,0,.5)',
                maxWidth: '70vw',
            }}>
          {toast}
        </div>)}
    </div>);
}
