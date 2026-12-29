import { useEffect, useRef, useState } from 'react'
import { api, keepCode, money, send, type Config, type Found, type Item, type Option, type Store, type Stores } from './api'

const amount = (size: string) => parseFloat(size) * (/ (g|ml)$/.test(size) ? .001 : 1)

/** "2 months ago" for a new web address, "in 2017" for an old one. */
const days = (d: string) => (Date.now() - Date.parse(d)) / 864e5
const ago = (d: string) => {
  const n = days(d), m = Math.floor(n / 30.4)
  return n < 60 ? `${Math.max(1, Math.round(n))} days ago` : n < 365 ? `${m} months ago` : `in ${d.slice(0, 4)}`
}

/** A photo or a name in, the cheapest shops out. */
export default function Find({ cfg, code, setCode }: { cfg: Config; code: string; setCode: (v: string) => void }) {
  const [name, setName] = useState('')
  const [country, setCountry] = useState('in')
  const [photo, setPhoto] = useState<File | null>(null)
  const [thumb, setThumb] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [found, setFound] = useState<Found | null>(null)
  const [stores, setStores] = useState<Stores | null>(null)
  const [others, setOthers] = useState(false)
  const [left, setLeft] = useState(false)
  const [since, setSince] = useState<Record<string, string | null>>({})          // when each shop's web address was registered
  const [size, setSize] = useState<number | null>(null)          // null: all sizes
  const input = useRef<HTMLInputElement>(null), list = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!photo) return setThumb('')
    const u = URL.createObjectURL(photo); setThumb(u)
    return () => URL.revokeObjectURL(u)
  }, [photo])
  useEffect(() => { if (found || stores) list.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [found, stores?.title])

  useEffect(() => {                                                       // the prices show first, the facts about the shops follow
    const all = [...(stores?.stores ?? []), ...(stores?.options.flatMap(o => o.stores) ?? [])]
    const sites = [...new Set(all.filter(s => s.site && !s.big).map(s => s.site))].filter(x => !(x in since))
    for (let i = 0; i < sites.length; i += 15) send<Record<string, string | null>>('/api/find/trust', { sites: sites.slice(i, i + 15) })
      .then(r => setSince(old => ({ ...old, ...r }))).catch(() => { /* the list works without it */ })
  }, [stores])

  async function run(what: string, job: () => Promise<void>) {
    setBusy(what); setErr('')
    try { await job() } catch (e: any) { setErr(e.message) }
    setBusy('')
  }
  const show = (f: Found) => { setFound(f); setStores(null); setOthers(false); if (f.from_photo) { setName(f.query); setPhoto(null) } }
  const look = () => run('find', async () => {
    const f = new FormData()
    if (photo) f.append('photo', photo); else f.append('name', name)
    f.append('country', country); f.append('code', code)
    show(await api<Found>('/api/find', { method: 'POST', body: f })); if (photo) keepCode(code)
  })
  const open = (i: Item) => run(i.token, async () => {
    setLeft(false)
    const r = await send<Stores>('/api/find/stores', { token: i.token, title: i.title, country: found!.country, code, query: found!.query, example: found!.example })
    setSize(r.chosen); setStores(r)
  })
  const pick = (f?: File) => {
    if (!f) return
    if (!/^image\/(png|jpeg|webp)$/.test(f.type)) return setErr('Please choose a PNG, JPG or WebP picture')
    setErr(''); setPhoto(f)
  }

  const fits = found?.items.filter(i => i.fits) ?? [], rest = found?.items.filter(i => !i.fits) ?? []
  const card = (i: Item, k: number) => (
    <li key={k} className="hit">
      {i.image && <img src={i.image} alt="" loading="lazy" referrerPolicy="no-referrer" onError={e => { e.currentTarget.style.display = 'none' }} />}
      <div><b>{i.title}</b><span>from {money(i.price, found!.currency)} at {i.shop}</span>{i.why && <small>{i.why}</small>}</div>
      {i.token ? <button className="btn" disabled={!!busy} onClick={() => open(i)}>{busy === i.token ? 'Checking shops…' : 'Find cheapest'}</button>
        : i.link && <a className="btn" href={i.link} target="_blank" rel="noopener noreferrer">Open shop</a>}
    </li>)

  const one = stores && size !== null ? stores.options[size] : null, view = one ?? stores
  const cur = stores?.currency ?? 'INR', win = view?.winner != null ? view.stores[view.winner] : null
  const small = !one && stores?.small != null ? stores.stores[stores.small] : null, perUnit = !one && !!stores?.by_unit
  const good = view?.stores.filter(s => s.counts) ?? [], bad = view?.stores.filter(s => !s.counts) ?? []
  const otherSize = (v: string) => run('size', async () => {               // no shop here has it: look for it, and stay on this page
    const o = await send<Option>('/api/find/size', { title: stores!.title, size: v, country: found!.country, code })
    const options = [...stores!.options, o].sort((a, b) => amount(a.size) - amount(b.size))
    setStores({ ...stores!, options, more: stores!.more.filter(m => m !== v) }); setSize(options.indexOf(o)); setLeft(false)
  })
  async function go(s: Store) {                                           // the tab opens at once, or the browser blocks it
    const tab = window.open('', '_blank')
    if (tab) { tab.opener = null; tab.document.body.textContent = `Opening ${s.shop}…` }
    let link = s.link
    try { link = (await send<{ link: string }>('/api/find/link', { token: s.token, shop: s.shop, title: s.title, code })).link } catch { /* the Google search still works */ }
    if (tab) tab.location.replace(link); else location.assign(link)
  }
  const delivery = (s: Store) => s.delivery === null ? 'Delivery cost not shown' : Number(s.delivery) ? `Includes ${money(s.delivery, cur)} delivery` : 'Free delivery'
  /** Reasons to look twice. Facts only: the app can't know if a shop is safe or fake. */
  const doubts = (s: Store) => s.big ? [] : [
    ...(since[s.site] && days(since[s.site]!) < 365 ? [`web address registered only ${ago(since[s.site]!)}`] : []), ...(s.low ? ['price far below the other shops'] : [])]
  const badge = (s: Store) => {
    if (s.big) return <em className="tag big">Well-known shop</em>
    const d = doubts(s)
    if (d.length) return <em className="tag look">Check first: {d.join(', ')}</em>
    return since[s.site] ? <em className="tag">Web address registered {ago(since[s.site]!)}</em> : null
  }
  const known = win && !win.big && !perUnit ? good.find(s => s.big) : null
  const row = (s: Store, k: number) => (
    <li key={k} className={`shop ${s === win ? 'first' : ''} ${s.counts ? '' : 'out'}`}>
      <div><b>{s.shop}</b><span>{s.size ? `${s.size} pack${s.known ? '' : ' (not confirmed)'}. ` : ''}{delivery(s)}</span>
        {badge(s)}
        {s.warnings.filter(w => w !== 'Delivery cost not shown').map(w => <small key={w}>{w}</small>)}</div>
      <p><b>{money(s.total, cur)}</b>{perUnit && s.unit && <span>{money(s.unit.price, cur)} for {s.unit.per}</span>}</p>
      {found!.example ? <i /> : s.token ? <button className="btn" onClick={() => go(s)}>Open shop</button>
        : <a className="btn" href={s.link} target="_blank" rel="noopener noreferrer">{s.link.startsWith('https://www.google.') ? 'Find on Google' : 'Open shop'}</a>}
    </li>)
  return (
    <section className="find">
      {cfg.search ? <form onSubmit={e => { e.preventDefault(); look() }}>
        {photo ? <div className="mine"><img src={thumb} alt="Your photo" /><span>Searching with this photo</span><button type="button" className="link" onClick={() => setPhoto(null)}>Remove</button></div>
          : <input aria-label="Product name" value={name} maxLength={120} onChange={e => setName(e.target.value)} placeholder="What do you want to buy?" autoFocus />}
        {!photo && cfg.uploads && <button type="button" className="btn" onClick={() => input.current?.click()}>Use a photo</button>}
        <button className="btn main" disabled={!!busy || (!photo && !name.trim())}>{busy === 'find' ? 'Searching…' : 'Find cheapest'}</button>
        <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e => { pick(e.target.files?.[0]); e.target.value = '' }} />
        {photo && cfg.needs_code && <input className="code" type="password" aria-label="Access code" value={code} onChange={e => setCode(e.target.value)} placeholder="Access code for photos" autoComplete="off" />}
      </form> : <p className="soft">Searching real shops isn't switched on here yet. The example shows how it works.</p>}
      {photo && <p className="soft">The photo goes to Google's Gemini, which may use it. Don't include people or addresses.</p>}
      <div className="under">
        {cfg.search && <label>Shops in <select value={country} onChange={e => setCountry(e.target.value)}>{cfg.countries.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}</select></label>}
        <button className="link" disabled={!!busy} onClick={() => run('example', async () => show(await api<Found>('/api/find/example')))}>Show me an example</button>
      </div>
      {err && <p className="err" role="alert">{err}</p>}

      <div ref={list} aria-live="polite">
        {stores ? <div className="stores">
          <button className="link" onClick={() => setStores(null)}>Choose a different product</button>
          <h3>{stores.title}</h3>
          {(stores.options.length > 1 || (stores.options.length === 1 && stores.more.length > 0)) && <div className="sizes" role="group" aria-label="Pack size">
            <button aria-pressed={size === null} onClick={() => { setSize(null); setLeft(false) }}>All sizes</button>
            {stores.options.map((o, k) => <button key={o.size} aria-pressed={size === k} onClick={() => { setSize(k); setLeft(false) }}>{o.size}</button>)}
            {!found?.example && stores.more.length > 0 && <select aria-label="Search for another size" value="" disabled={!!busy} onChange={e => otherSize(e.target.value)}>
              <option value="" disabled>{busy === 'size' ? 'Searching…' : 'Other size'}</option>{stores.more.map(m => <option key={m}>{m}</option>)}</select>}
          </div>}
          {win && <div className="answer"><span>{one ? `Cheapest shop for ${one.size}` : perUnit ? 'Best value of all sizes' : 'Cheapest shop'}</span><strong>{win.shop}</strong>
            <p>{perUnit && win.unit ? <>{money(win.total, cur)} for the {win.size} pack. That is {money(win.unit.price, cur)} for {win.unit.per}.</> : <>You pay {money(win.total, cur)}.</>}</p>
            {small && <p>Want to spend less today? {small.shop} has the {small.size} pack for {money(small.total, cur)}.</p>}
            {doubts(win).length > 0 && <p className="look"><b>Check this shop before you pay:</b> {doubts(win).join(', ')}.</p>}
            {known && <p>Cheapest well-known shop: <b>{known.shop}</b>, {money(known.total, cur)}. That is {money(Number(known.total) - Number(win.total), cur)} more.</p>}</div>}
          {view!.message && <p className="note">{view!.message}</p>}
          <ul className="shops">{good.map(row)}</ul>
          {bad.length > 0 && (left ? <ul className="shops">{bad.map(row)}</ul>
            : <button className="link" onClick={() => setLeft(true)}>Show {bad.length} {bad.length === 1 ? 'shop' : 'shops'} left out, and why</button>)}
          <p className="soft">Prices come from Google Shopping and can be a little old. Check the shop's page before you pay.</p>
          <details className="how"><summary>How are shops checked?</summary><p className="soft">“Well-known” means the shop is on this app's own list of big shops. On those sites, check the seller's name too. The age is when the web address was registered, from the public register. An old address doesn't prove a shop is good, and a new one doesn't prove it is bad. This app can't tell you if a shop is safe.</p></details>
        </div> : found && <>
          <h3>{found.items.length ? 'Choose your product' : 'Nothing found. Try a shorter name.'}</h3>
          {found.from_photo && <p className="soft">Your photo was read as “{found.query}”. If that's wrong, change the name above and search again.</p>}
          {found.example && <p className="soft">This is an example with made-up shops and prices.</p>}
          <ul className="hits">{(others || !fits.length ? [...fits, ...rest] : fits).map(card)}</ul>
          {!others && fits.length > 0 && rest.length > 0 && <button className="link" onClick={() => setOthers(true)}>Show {rest.length} more that may be a different product or size</button>}
        </>}
      </div>
    </section>)
}
