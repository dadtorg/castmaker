                                                                         
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { StudioClient } from './api.ts'
import { StudioController, type Outcome } from './controller.ts'
import { active, characterBody, safeMediaPath, sceneBody, type Card, type CastMember,
  type CharacterDraft, type GalleryGroup, type Outfit, type Page, type Render,
  type Scene, type SceneDraft, type StudioView } from './types.ts'
import './studio.css'

type Act = <T>(label: string, action: (client: StudioClient) => Promise<T>) => Promise<Outcome<T>>
const emptyView: StudioView = { cards: [], scenes: [], groups: [], jobs: [], loaded: false,
  connected: false, working: false, error: '', notice: '', revision: 0 }

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="studio-field"><span>{label}</span>{children}</label>
}
function Artwork({ render, label }: { render?: Render | null; label: string }) {
  const [failed, setFailed] = useState(false)
  const url = render ? safeMediaPath(render, true) : ''
  useEffect(() => setFailed(false), [url])
  return url && !failed ? <img src={url} alt={label} loading="lazy" onError={() => setFailed(true)} />
    : <div className="studio-art-placeholder" role="img" aria-label={url ? 'Preview unavailable; your image is still saved.' : 'No image generated yet'}>
      <span aria-hidden="true">✦</span><small>{url ? 'Preview unavailable' : 'Ready for your imagination'}</small></div>
}

function useEntity<T>(load: (signal: AbortSignal) => Promise<T>, dependencies: unknown[]) {
  const [value, setValue] = useState<T | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const abort = new AbortController()
    void load(abort.signal).then(next => { if (!abort.signal.aborted) { setValue(next); setError('') } },
      reason => { if (!abort.signal.aborted) setError(reason instanceof Error ? reason.message : 'This item could not be read.') })
    return () => abort.abort()
                                                                              
  }, dependencies)
  return { value, setValue, error }
}

function useDraft<T>(value: T, revision: number) {
  const [draft, setDraft] = useState(value)
  const [baseRev, setBaseRev] = useState(revision)
  const [dirty, setDirty] = useState(false)
  useEffect(() => { if (!dirty) { setDraft(value); setBaseRev(revision) } }, [revision, dirty])
  const change = (next: T) => { if (!dirty) setBaseRev(revision); setDraft(next); setDirty(true) }
  const reload = () => { setDraft(value); setBaseRev(revision); setDirty(false) }
  return { draft, change, baseRev, dirty, changed: dirty && baseRev !== revision, reload,
    saved: () => setDirty(false) }
}

function Changed({ show, reload }: { show: boolean; reload: () => void }) {
  return show ? <p className="studio-notice" role="status">This item changed while you were editing. Your draft is kept.
    <button type="button" className="studio-text-button" onClick={reload}>Reload saved version</button></p> : null
}

function CharacterForm({ card, busy, act, done, onDirty }: { card?: Card; busy: boolean; act: Act; done: (card: Card) => void; onDirty?: (dirty: boolean) => void }) {
  const edit = useDraft<CharacterDraft>({ name: card?.name ?? '', age: card?.age == null ? '' : String(card.age), brief: card?.brief ?? '' }, card?.rev ?? 0)
  const [error, setError] = useState('')
  useEffect(() => { onDirty?.(edit.dirty) }, [edit.dirty, onDirty])
  async function submit(event: FormEvent) {
    event.preventDefault(); setError('')
    try {
      const body = characterBody(edit.draft)
      const result = await act('Character saved.', client => card
        ? client.updateCard(card.id, edit.baseRev, body) : client.createCard(body))
      if (result.ok) { edit.saved(); done(result.value) }
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Check the character details.') }
  }
  return <form className="studio-form" onSubmit={event => void submit(event)}>
    <div className="studio-form-row"><Field label="Character name"><input required maxLength={200} disabled={busy}
      value={edit.draft.name} onChange={event => edit.change({ ...edit.draft, name: event.target.value })} /></Field>
    <Field label="Age"><input type="number" required min={21} step={1} disabled={busy}
      value={edit.draft.age} onChange={event => edit.change({ ...edit.draft, age: event.target.value })} /></Field></div>
    <Field label="Your character's story"><textarea rows={5} disabled={busy} value={edit.draft.brief}
      placeholder="An elven cartographer who maps forgotten kingdoms. Weathered travelling clothes, a brass compass, and an unshakable curiosity."
      onChange={event => edit.change({ ...edit.draft, brief: event.target.value })} /></Field>
    <Changed show={edit.changed} reload={edit.reload} />
    {error && <p className="studio-error" role="alert">{error}</p>}
    <button className="studio-button studio-primary" disabled={busy || edit.changed} type="submit">{card ? 'Save character' : 'Create character'}</button>
    <p className="studio-hint">Saving keeps a draft in your library. Generate when you are ready.</p>
  </form>
}

function OutfitForm({ outfit, cardId, busy, act, done }: { outfit?: Outfit; cardId: string; busy: boolean; act: Act; done: () => void }) {
  const edit = useDraft({ name: outfit?.name ?? '', brief: outfit?.brief ?? '' }, outfit?.rev ?? 0)
  async function submit(event: FormEvent) {
    event.preventDefault()
    const body = { name: edit.draft.name.trim(), brief: edit.draft.brief.trim() }
    const result = await act('Outfit saved.', client => outfit ? client.updateOutfit(outfit.id, edit.baseRev, body) : client.createOutfit(cardId, body))
    if (result.ok) { edit.saved(); done() }
  }
  return <form className="studio-form" onSubmit={event => void submit(event)}>
    <Field label="Outfit name"><input required disabled={busy} value={edit.draft.name}
      onChange={event => edit.change({ ...edit.draft, name: event.target.value })} /></Field>
    <Field label="Clothes, materials, and details"><textarea rows={3} disabled={busy} value={edit.draft.brief}
      placeholder="A moss-green cloak, worn leather boots, and a satchel filled with maps."
      onChange={event => edit.change({ ...edit.draft, brief: event.target.value })} /></Field>
    <Changed show={edit.changed} reload={edit.reload} />
    <button className="studio-button" type="submit" disabled={busy || edit.changed}>{outfit ? 'Save outfit' : 'Add outfit'}</button>
  </form>
}

function CharacterDetail({ id, revision, client, busy, act, back }: {
  id: string; revision: number; client: StudioClient; busy: boolean; act: Act; back: () => void
}) {
  const { value: card, setValue, error } = useEntity(signal => client.card(id, signal), [id, revision])
  const [outfit, setOutfit] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [dirty, setDirty] = useState(false)
  if (!card) return <p className="studio-empty">{error || 'Opening your character…'}</p>
  const currentOutfit = card.outfits?.find(item => item.id === outfit)
  return <>
    <button className="studio-text-button" onClick={back}>← All characters</button>
    <div className="studio-detail-grid"><div className="studio-portrait"><Artwork render={card.current_render} label={card.name} /></div>
      <section><p className="studio-eyebrow">CHARACTER</p><h2>{card.name || 'Your character'}</h2>
        {error && <p className="studio-error">{error}</p>}
        <CharacterForm card={card} busy={busy} act={act} done={setValue} onDirty={setDirty} />
        {!card.age_ok && card.gate_message && <p className="studio-notice">{card.gate_message}</p>}
        {dirty && <p className="studio-hint">Save your changes before generating the portrait.</p>}
        <button className="studio-button studio-primary" disabled={busy || dirty || !card.age_ok || !!card.active_job && active(card.active_job)}
          onClick={() => void act('Portrait generation queued.', connection => connection.produceCard(card.id))}>
          {card.active_job && active(card.active_job) ? 'Creating your portrait…' : 'Generate portrait'} <span aria-hidden="true">✦</span></button>
      </section></div>
    <section className="studio-section"><div className="studio-section-heading"><div><p className="studio-eyebrow">WARDROBE</p><h2>Dress for the adventure.</h2></div>
      <button className="studio-button" disabled={busy} onClick={() => { setAdding(!adding); setOutfit(null) }}>Add outfit</button></div>
      {adding && <OutfitForm cardId={card.id} busy={busy} act={act} done={() => setAdding(false)} />}
      {!card.outfits?.length && !adding && <p className="studio-empty">Create an outfit to carry this character's look from scene to scene.</p>}
      <div className="studio-grid">{card.outfits?.map(item => <article className="studio-tile" key={item.id}>
        <button className="studio-tile-open" onClick={() => { setOutfit(item.id); setAdding(false) }}><Artwork render={item.current_render} label={item.name} /><h3>{item.name || 'Untitled outfit'}</h3></button>
        <button className="studio-button" disabled={busy || outfit === item.id || !card.age_ok || !!item.active_job && active(item.active_job)}
          onClick={() => void act('Outfit generation queued.', connection => connection.produceOutfit(item.id))}>Generate outfit</button>
      </article>)}</div>
      {currentOutfit && <div className="studio-editor-panel"><div className="studio-section-heading"><h3>{currentOutfit.name}</h3>
        <button className="studio-text-button" onClick={() => setOutfit(null)}>Close</button></div>
        <OutfitForm key={currentOutfit.id} outfit={currentOutfit} cardId={card.id} busy={busy} act={act} done={() => setOutfit(null)} /></div>}
    </section>
  </>
}

function SceneForm({ scene, busy, act, done, onDirty }: { scene?: Scene; busy: boolean; act: Act; done: (scene: Scene) => void; onDirty?: (dirty: boolean) => void }) {
  const edit = useDraft<SceneDraft>({ title: scene?.title ?? '', brief: scene?.brief ?? '',
    target_count: scene?.target_count ?? 10, aspect_ratio: scene?.aspect_ratio ?? '' }, scene?.rev ?? 0)
  const [error, setError] = useState('')
  useEffect(() => { onDirty?.(edit.dirty) }, [edit.dirty, onDirty])
  async function submit(event: FormEvent) {
    event.preventDefault(); setError('')
    try {
      const body = sceneBody(edit.draft)
      const result = await act('Scene saved.', client => scene ? client.updateScene(scene.id, edit.baseRev, body) : client.createScene(body))
      if (result.ok) { edit.saved(); done(result.value) }
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Check the scene details.') }
  }
  return <form className="studio-form" onSubmit={event => void submit(event)}>
    <Field label="Scene title"><input required disabled={busy} value={edit.draft.title}
      onChange={event => edit.change({ ...edit.draft, title: event.target.value })} /></Field>
    <Field label="What happens here?"><textarea rows={4} disabled={busy} value={edit.draft.brief}
      placeholder="At dawn, our adventurers discover an overgrown observatory above the clouds."
      onChange={event => edit.change({ ...edit.draft, brief: event.target.value })} /></Field>
    <div className="studio-form-row"><Field label="Images"><input type="number" min={1} max={64} required disabled={busy}
      value={edit.draft.target_count} onChange={event => edit.change({ ...edit.draft, target_count: Number(event.target.value) })} /></Field>
    <Field label="Frame"><select value={edit.draft.aspect_ratio} disabled={busy}
      onChange={event => edit.change({ ...edit.draft, aspect_ratio: event.target.value })}>
      <option value="">RPG default</option><option value="16:9">Landscape · 16:9</option><option value="9:16">Portrait · 9:16</option>
    </select></Field></div>
    <Changed show={edit.changed} reload={edit.reload} />
    {error && <p className="studio-error" role="alert">{error}</p>}
    <button className="studio-button" type="submit" disabled={busy || edit.changed}>{scene ? 'Save scene' : 'Create scene'}</button>
  </form>
}

function CastEditor({ scene, cards, client, busy, act, done, onDirty }: {
  scene: Scene; cards: Card[]; client: StudioClient; busy: boolean; act: Act; done: (scene: Scene) => void; onDirty: (dirty: boolean) => void
}) {
  const edit = useDraft<CastMember[]>((scene.cast ?? []).map(member => ({ card_id: member.card_id, outfit_id: member.outfit_id ?? null })), scene.rev)
  const [details, setDetails] = useState<Record<string, Card>>({})
  const [error, setError] = useState('')
  useEffect(() => { onDirty(edit.dirty) }, [edit.dirty, onDirty])
  const selected = edit.draft.map(member => member.card_id).join(',')
  useEffect(() => {
    const abort = new AbortController()
    void Promise.all(edit.draft.map(member => client.card(member.card_id, abort.signal))).then(values => {
      if (!abort.signal.aborted) { setDetails(Object.fromEntries(values.map(card => [card.id, card]))); setError('') }
    }, reason => { if (!abort.signal.aborted) setError(reason instanceof Error ? reason.message : 'Wardrobes could not be loaded.') })
    return () => abort.abort()
  }, [selected, client, scene.rev])
  function choose(card: Card, checked: boolean) {
    edit.change(checked ? [...edit.draft, { card_id: card.id, outfit_id: null }] : edit.draft.filter(member => member.card_id !== card.id))
  }
  return <section className="studio-editor-panel"><h3>Cast your scene</h3><p className="studio-hint">Choose your characters and the outfits they will wear.</p>
    {!cards.length && <p className="studio-empty">Create a character first, then return to cast this scene.</p>}
    {cards.map(card => {
      const member = edit.draft.find(entry => entry.card_id === card.id)
      return <div className="studio-cast-row" key={card.id}><label><input type="checkbox" checked={!!member} disabled={busy || !card.age_ok}
        onChange={event => choose(card, event.target.checked)} />{card.name || 'Untitled character'}</label>
        {member && <select aria-label={`Outfit for ${card.name}`} disabled={busy} value={member.outfit_id ?? ''}
          onChange={event => edit.change(edit.draft.map(entry => entry.card_id === card.id ? { ...entry, outfit_id: event.target.value || null } : entry))}>
          <option value="">Character's own look</option>{details[card.id]?.outfits?.map(outfit => <option key={outfit.id} value={outfit.id}>{outfit.name || 'Untitled outfit'}</option>)}</select>}
      </div>
    })}
    {error && <p className="studio-error">{error}</p>}
    <Changed show={edit.changed} reload={edit.reload} />
    <button className="studio-button" disabled={busy || edit.changed || !edit.dirty} onClick={() => void (async () => {
      const result = await act('Scene cast saved.', connection => connection.setCast(scene.id, edit.baseRev, edit.draft))
      if (result.ok) { edit.saved(); done(result.value) }
    })()}>Save cast</button>
  </section>
}

function SceneDetail({ id, revision, client, cards, busy, act, back, jobs }: {
  id: string; revision: number; client: StudioClient; cards: Card[]; busy: boolean; act: Act; back: () => void; jobs: StudioView['jobs']
}) {
  const { value: scene, setValue, error } = useEntity(signal => client.scene(id, signal), [id, revision])
  const [sceneDirty, setSceneDirty] = useState(false)
  const [castDirty, setCastDirty] = useState(false)
  if (!scene) return <p className="studio-empty">{error || 'Opening your scene…'}</p>
  const running = jobs.some(job => active(job) && (job.scene_id === scene.id || job.target_type === 'scene' && job.target_id === scene.id))
  return <><button className="studio-text-button" onClick={back}>← All scenes</button>
    <div className="studio-section-heading"><div><p className="studio-eyebrow">SCENE</p><h2>{scene.title}</h2></div>
      <div className="studio-actions"><button className="studio-button studio-primary" disabled={busy || running || sceneDirty || castDirty || scene.gate}
        onClick={() => void act('Scene production queued.', connection => connection.produceScene(scene.id))}>Generate scene <span aria-hidden="true">✦</span></button>
        {running && <button className="studio-button" disabled={busy} onClick={() => void act('Scene work stopped. Saved images and prompts are kept.', connection => connection.stopScene(scene.id))}>Stop scene</button>}</div></div>
    {error && <p className="studio-error">{error}</p>}
    {scene.gate_message && <p className="studio-notice">{scene.gate_message}</p>}
    {(sceneDirty || castDirty) && <p className="studio-hint">Save your scene and cast changes before generating.</p>}
    <div className="studio-editor-grid"><SceneForm scene={scene} busy={busy} act={act} done={setValue} onDirty={setSceneDirty} />
      <CastEditor scene={scene} cards={cards} client={client} busy={busy} act={act} done={setValue} onDirty={setCastDirty} /></div>
    <section className="studio-section"><div className="studio-section-heading"><h3>Your story in images</h3><span>{scene.images?.length ?? 0} / {scene.target_count} planned</span></div>
      {!scene.images?.length && <p className="studio-empty">Generate the scene when its story and cast are ready. New images will appear here.</p>}
      <div className="studio-grid studio-scenes-grid">{scene.images?.map(image => <article className="studio-tile" key={image.id}>
        <Artwork render={image.current_render} label={image.beat || `Scene image ${image.position + 1}`} />
        <div className="studio-tile-copy"><small>IMAGE {String(image.position + 1).padStart(2, '0')}</small><p>{image.beat || 'Your next story beat'}</p>
          <span>{image.active_job && active(image.active_job) ? 'In progress' : image.current_render ? 'Saved to your gallery' : 'Waiting for generation'}</span></div>
      </article>)}</div>
    </section></>
}

function Gallery({ groups }: { groups: GalleryGroup[] }) {
  const [opened, setOpened] = useState<{ render: Render; title: string } | null>(null)
  const preview = useRef<HTMLDialogElement | null>(null)
  useEffect(() => {
    const dialog = preview.current
    if (opened && dialog && !dialog.open) dialog.showModal()
    return () => dialog?.close()
  }, [opened])
  return <>{!groups.length && <p className="studio-empty">Your finished scenes will live here. Create a scene to begin your gallery.</p>}
    {groups.map(group => <section className="studio-section" key={group.scene_id}><h2>{group.title}</h2>
      <div className="studio-grid studio-gallery-grid">{group.items.map(item => <button className="studio-gallery-item" key={item.image_id}
        onClick={() => setOpened({ render: item.current, title: item.beat || group.title })}><Artwork render={item.current} label={item.beat || group.title} />
        <span>{item.beat || `Image ${item.position + 1}`}</span></button>)}</div></section>)}
    {opened && <dialog ref={preview} className="studio-lightbox" aria-label={opened.title} onCancel={() => setOpened(null)}>
      <button className="studio-button" autoFocus onClick={() => setOpened(null)}>Close preview ×</button>
      <img src={safeMediaPath(opened.render)} alt={opened.title} /><div><p>{opened.title}</p>
        <a className="studio-button" href={safeMediaPath(opened.render)} download>Save image</a></div></dialog>}
  </>
}

export function Studio({ onSetup }: { onSetup?: () => void }) {
  const [view, setView] = useState(emptyView)
  const [page, setPage] = useState<Page>('characters')
  const [opened, setOpened] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const controller = useRef<StudioController | null>(null)
  if (!controller.current) controller.current = new StudioController(setView)
  const current = controller.current
  useEffect(() => { current.start(); return () => current.stop() }, [current])
  const busy = view.working || !view.connected
  const act: Act = (label, action) => current.act(label, action)
  const navigate = (next: Page) => { setPage(next); setOpened(null); setCreating(false) }
  return <main className="castden-studio">
    <header className="studio-header"><a className="studio-brand" href="#studio" onClick={() => navigate('characters')}>CASTDEN <span aria-hidden="true">✳</span></a>
      <nav aria-label="Studio">{(['characters', 'scenes', 'gallery'] as Page[]).map(item => <button key={item}
        className={page === item ? 'studio-nav-active' : ''} aria-current={page === item ? 'page' : undefined} onClick={() => navigate(item)}>{item[0]!.toUpperCase() + item.slice(1)}</button>)}</nav>
      <button className="studio-button" onClick={onSetup ?? (() => { window.location.search = '' })}>Connections</button></header>
    <div className="studio-shell"><div className="studio-heading"><div><p className="studio-eyebrow">RPG STUDIO</p>
      <h1>{page === 'characters' ? 'Meet your next adventure.' : page === 'scenes' ? 'Make a world worth exploring.' : 'Every image, a story.'}</h1></div>
      {page !== 'gallery' && !opened && <button className="studio-button studio-primary" disabled={busy} onClick={() => setCreating(!creating)}>
        {creating ? 'Close draft' : page === 'characters' ? '+ New character' : '+ New scene'}</button>}</div>
      {!view.connected && <div className="studio-notice" role="status"><strong>{view.loaded ? 'Reconnecting to your studio' : 'Opening your studio'}</strong>
        <p>{view.loaded ? 'Your saved library stays here. We will reconnect when the local service returns.' : 'Loading your characters, scenes, and saved images.'}</p>
        <button className="studio-button" onClick={() => void current.refresh()}>Try again</button></div>}
      {view.error && <p className="studio-error" role="alert">{view.error}</p>}
      {view.notice && <p className="studio-notice" role="status">{view.notice}</p>}
      <section className="studio-content" aria-busy={view.working}>
        {!view.loaded && <div className="studio-grid" aria-label="Loading library">{[0, 1, 2].map(key => <div className="studio-skeleton" key={key} />)}</div>}
        {view.loaded && page === 'characters' && (opened ? <CharacterDetail key={opened} id={opened} revision={view.revision} client={current.client} busy={busy} act={act} back={() => setOpened(null)} />
          : <>{creating && <div className="studio-editor-panel"><h2>Create your character</h2><CharacterForm busy={busy} act={act} done={card => { setCreating(false); setOpened(card.id) }} /></div>}
            {!view.cards.length && !creating && <p className="studio-empty">Start with a character. Describe who they are, then bring their portrait and wardrobe to life.</p>}
            <div className="studio-grid">{view.cards.map(card => <button className="studio-tile studio-tile-open" key={card.id} onClick={() => setOpened(card.id)}>
              <Artwork render={card.current_render} label={card.name} /><div className="studio-tile-copy"><h3>{card.name || 'Untitled character'}</h3>
                <p>{card.char_class || 'RPG character'}</p><span>{card.outfit_count ?? 0} outfits</span></div></button>)}</div></>)}
        {view.loaded && page === 'scenes' && (opened ? <SceneDetail key={opened} id={opened} revision={view.revision} client={current.client} cards={view.cards} busy={busy} act={act} back={() => setOpened(null)} jobs={view.jobs} />
          : <>{creating && <div className="studio-editor-panel"><h2>Imagine your scene</h2><SceneForm busy={busy} act={act} done={scene => { setCreating(false); setOpened(scene.id) }} /></div>}
            {!view.scenes.length && !creating && <p className="studio-empty">Bring your characters together in a scene. The engine will turn your direction into a sequence of images.</p>}
            <div className="studio-grid studio-scenes-grid">{view.scenes.map(scene => <button className="studio-tile studio-tile-open" key={scene.id} onClick={() => setOpened(scene.id)}>
              <Artwork render={scene.cover} label={scene.title} /><div className="studio-tile-copy"><h3>{scene.title}</h3><p>{scene.brief}</p>
                <span>{scene.target_count} images · {scene.aspect_ratio || 'RPG frame'}</span></div></button>)}</div></>)}
        {view.loaded && page === 'gallery' && <Gallery groups={view.groups} />}
      </section>
      <section className="studio-jobs" aria-label="Generation queue"><div className="studio-section-heading"><h2>Your creative queue</h2>
        <span>{view.jobs.filter(active).length} in progress</span></div>
        {!view.jobs.length && <p className="studio-hint">Ready when inspiration arrives. Generation starts only when you ask.</p>}
        {view.jobs.map(job => <article className={`studio-job studio-job-${job.state}`} key={job.id}>
          <span className="studio-job-dot" aria-hidden="true" /><div><strong>{job.label || 'Generation'}</strong>
            {job.error && <p>{job.error}</p>}</div><span>{job.state === 'queued' ? 'Waiting' : job.state === 'running' ? 'Creating' : job.state === 'done' ? 'Finished' : 'Needs attention'}</span>
          {job.state === 'error' && <button className="studio-button" disabled={busy} onClick={() => void act('Job queued again.', client => client.retryJob(job.id))}>Retry</button>}</article>)}
      </section>
      <footer className="studio-footer">Your library stays on this computer. Generation uses your connected services.</footer>
    </div>
  </main>
}
