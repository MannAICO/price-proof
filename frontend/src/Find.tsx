import { useEffect, useRef, useState } from 'react'
import { api, keepCode, money, send, type Config, type Found, type Item, type Stores } from './api'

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
  const input = useRef<HTMLInputElement>(null), list = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!photo) return setThumb('')
    const u = URL.createObjectURL(photo); setThumb(u)
    return () => URL.revokeObjectURL(u)
  }, [photo])
  useEffect(() => { if (found || stores) list.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [found, stores])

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
    show(await api<Found>('/api/find', { method: 'POST', body: f })); keepCode(code)
  })
  const open = (i: Item) => run(i.token, async () =>
    setStores(await send<Stores>('/api/find/stores', { token: i.token, title: i.title, country: found!.country, code, example: found!.example })))
  const pick = (f?: File) => {
    if (!f) return
    if (!/^image\/(png|jpeg|webp)$/.test(f.type)) return setErr('Please choose a PNG, JPG or WebP picture')
    setErr(''); setPhoto(f)
  }

  const fits = found?.items.filter(i => i.fits) ?? [], rest = found?.items.filter(i => !i.fits) ?? []
  const card = (i: Item, k: number) => (
    <li key={k} className="hit">
      {i.image && <img src={i.image} alt="" loading="lazy" referrerPolicy="no-referrer" onError={e => { e.currentTarget.style.display = 'none' }} />}
      <div><b>{i.title}</b>
        <span>{money(i.price, found!.currency)} at {i.shop}{i.more && ' and more shops'}{i.unit && i.size !== i.unit.per && <> · {money(i.unit.price, found!.currency)} for {i.unit.per}</>}</span>
        {i.why && <small>{i.why}</small>}</div>
      {i.token ? <button className="btn" disabled={!!busy} onClick={() => open(i)}>{busy === i.token ? 'Looking…' : 'Compare shops'}</button>
        : i.link && <a className="btn" href={i.link} target="_blank" rel="noopener noreferrer">Open</a>}
    </li>)

  const win = stores?.winner != null ? stores.stores[stores.winner] : null
  return (
    <section className="find">
      <h2>Find the cheapest shop</h2>
      {cfg.search ? <>
        <form onSubmit={e => { e.preventDefault(); look() }}>
          {photo ? <div className="mine"><img src={thumb} alt="Your photo" /><span>{photo.name}</span><button type="button" className="link" onClick={() => setPhoto(null)}>Remove</button></div> : <>
            {cfg.uploads && <><button type="button" className="btn" onClick={() => input.current?.click()}>Add a photo</button><span className="or">or</span></>}
            <input aria-label="Product name" value={name} maxLength={120} onChange={e => setName(e.target.value)} placeholder="Type a product, like MuscleBlaze whey 1 kg" /></>}
          <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={e => { pick(e.target.files?.[0]); e.target.value = '' }} />
          <select aria-label="Country" value={country} onChange={e => setCountry(e.target.value)}>{cfg.countries.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
          {cfg.needs_code && <input className="code" type="password" aria-label="Access code" value={code} onChange={e => setCode(e.target.value)} placeholder="Access code" autoComplete="off" />}
          <button className="btn main" disabled={!!busy || (!photo && !name.trim())}>{busy === 'find' ? 'Searching…' : 'Search shops'}</button>
        </form>
        <p className="soft">A photo goes to Google's Gemini, which may use it on the free plan, so don't include people or addresses. The product name goes to SerpApi. {cfg.searches_left} searches left today. </p>
      </> : <p className="soft">Searching real shops isn't switched on here yet. The example shows how it works.</p>}
      <button className="link" disabled={!!busy} onClick={() => run('example', async () => show(await api<Found>('/api/find/example')))}>See an example with made-up shops</button>
      {err && <p className="err" role="alert">{err}</p>}

      <div ref={list} aria-live="polite">
        {stores ? <div className="stores">
          <button className="link" onClick={() => setStores(null)}>Back to the products</button>
          <h3>{stores.title}</h3>
          {win && <p className="lead"><mark>{win.shop}</mark> is cheapest: {stores.by_unit && win.unit ? `${money(win.unit.price, stores.currency)} for ${win.unit.per}` : money(win.total, stores.currency)}
            {stores.saving && <small>{money(stores.saving, stores.currency)} less than the most expensive shop{stores.by_unit && win.unit ? `, for ${win.unit.per}` : ''}</small>}</p>}
          {stores.message && <p className="note">{stores.message}</p>}
          {stores.stores.length > 0 && <div className="scroll"><table className="who">
            <thead><tr><th>Shop</th>{stores.by_unit && <th>Pack</th>}<th className={stores.by_unit ? 'wide' : ''}>Price</th><th>Delivery</th><th>You pay</th>{stores.by_unit && <th>For {win?.unit?.per ?? '1 unit'}</th>}</tr></thead>
            <tbody>{stores.stores.map((s, k) => <tr key={k} className={s.counts ? '' : 'out'}>
              <th>{s.link ? <a href={s.link} target="_blank" rel="noopener noreferrer">{s.shop}</a> : s.shop}{s.warnings.map(w => <small key={w}>{w}</small>)}</th>
              {stores.by_unit && <td>{s.size || '?'}</td>}
              <td className={stores.by_unit ? 'wide' : ''}>{money(s.price, stores.currency)}</td><td>{s.delivery === null ? '?' : Number(s.delivery) ? money(s.delivery, stores.currency) : 'Free'}</td>
              <td><span className={k === stores.winner && !stores.by_unit ? 'best' : ''}>{money(s.total, stores.currency)}</span></td>
              {stores.by_unit && <td><span className={k === stores.winner ? 'best' : ''}>{s.unit ? money(s.unit.price, stores.currency) : '?'}</span></td>}
            </tr>)}</tbody></table></div>}
          <p className="soft">These are the shops Google Shopping lists, not every shop. Prices can be a little old, so check the shop's page. Card offers aren't included: add screenshots below to compare those.</p>
        </div> : found && <>
          <h3>{found.items.length ? 'Which one is yours?' : 'Nothing was found'}</h3>
          <p className="soft">{found.from_photo ? 'Your photo was read as' : 'You searched for'} “{found.query}”. {found.items.length ? 'Choose the exact product to compare its shops.' : 'Try a shorter name.'}{found.from_photo && ' If that is wrong, change the name above and search again.'}</p>
          <ul className="hits">{(others || !fits.length ? [...fits, ...rest] : fits).map(card)}</ul>
          {!others && fits.length > 0 && rest.length > 0 && <button className="link" onClick={() => setOthers(true)}>Show {rest.length} other results that may be a different product or size</button>}
        </>}
      </div>
    </section>)
}
