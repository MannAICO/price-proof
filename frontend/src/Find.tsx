import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { api, keepCode, money, send, type Config, type Found, type Hit, type Hits, type Item, type Option, type Scan, type Store, type Stores } from './api'
import Also, { daily } from './Also'
import Chat from './Chat'
import Intro from './Intro'
import Photo, { amount as weight, SAMPLE, Saving, ShopPrice, shrink, Strip, Working } from './Photo'
import PriceLine from './PriceLine'

const IDEAS = ['MuscleBlaze whey protein 1 kg', 'boAt Airdopes 141', 'Tata Tea Gold 1 kg']

/** These deliver from a shop near you, so price and stock depend on where you live. */
const LOCAL = /zepto|blinkit|instamart|big ?basket|jiomart (grocery|smart)|dmart|flipkart minutes|amazon fresh/i
const CITY = 'Grocery prices and stock can change by city. Check with your PIN code on the shop\'s page.'

const amount = (size: string) => parseFloat(size) * (/ (g|ml)$/.test(size) ? .001 : 1)

/** "2 months ago" for a new web address, "in 2017" for an old one. */
const days = (d: string) => (Date.now() - Date.parse(d)) / 864e5
const ago = (d: string) => {
  const n = days(d), m = Math.floor(n / 30.4)
  return n < 60 ? `${Math.max(1, Math.round(n))} days ago` : n < 365 ? `${m} months ago` : `in ${d.slice(0, 4)}`
}

/** A photo or a name in, the cheapest shops out. */
export default function Find({ cfg, code, setCode, down }: { cfg: Config | null; code: string; setCode: (v: string) => void; down: string }) {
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
  const [tips, setTips] = useState<Hit[]>([])                             // while typing
  const [tip, setTip] = useState(-1)
  const [own, setOwn] = useState<Hits | null>(null)                      // what our own product list suggests
  const [scan, setScan] = useState<Scan | null>(null)                    // what was read on the photo
  const [sure, setSure] = useState(false)                                // and the visitor said it is right
  const typed = useRef('')
  const [hot, setHot] = useState<Store | null>(null)              // the row under the pointer, shown on the price line
  const runs = useRef(0), turn = useRef(0)                                                 // leaving the page stops what a photo started
  const input = useRef<HTMLInputElement>(null), gallery = useRef<HTMLInputElement>(null), box = useRef<HTMLInputElement>(null), list = useRef<HTMLDivElement>(null)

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

  useEffect(() => {                                                       // suggestions, a moment after the last key
    const q = name.trim()
    if (typed.current !== name || q.length < 2) return setTips([])
    const t = setTimeout(() => api<Hits>(`/api/products?typing=true&country=${country}&q=${encodeURIComponent(q)}`)
      .then(r => { if (typed.current === name) { setTips(r.items.slice(0, 6)); setTip(-1) } }).catch(() => { /* typing works without it */ }), 160)
    return () => clearTimeout(t)
  }, [name, country])

  async function run(what: string, job: () => Promise<void>) {
    const mine = ++runs.current                                          // an old answer never changes a newer page
    setBusy(what); setErr('')
    try { await job() } catch (e: any) { if (mine === runs.current) setErr(e.message) }
    if (mine === runs.current) setBusy('')
  }
  const show = (f: Found) => { setOwn(null); setFound(f); setStores(null); setOthers(false) }
  const look = (what = name) => run('find', async () => {
    typed.current = ''; setTips([])
    show(await send<Found>('/api/find', { name: what, country, code }))
  })
  const forget = () => { setPhoto(null); setScan(null); setSure(false) }
  /** One photo in, the cheapest shop out. It stops to ask only when it isn't clear which product is meant. */
  const readPhoto = (file = photo!) => run('photo', async () => {
    const mine = ++turn.current, f = new FormData(); f.append('photo', file); f.append('code', code)
    const r = await api<Scan>('/api/photo', { method: 'POST', body: f })
    if (mine !== turn.current) return
    if (cfg?.needs_code) keepCode(code)
    setFound(null); setStores(null); setOwn(null); setScan(r)
    await search(r, mine)
  })
  const search = async (s: Scan, mine: number) => {
    const q = weight(s.size) && weight(s.name) ? s.name : `${s.name} ${s.size}`.trim()
    setSure(true); setName(q); setBusy('find'); typed.current = ''
    let f: Found
    try { f = await send<Found>('/api/find', { name: q, country, code }) } catch (e) { if (mine === turn.current) setSure(false); throw e }
    if (mine !== turn.current) return
    const i = f.best === null ? null : f.items[f.best]
    if (i) {
      setBusy('match')
      try {
        const r = await send<Stores>('/api/find/stores', { token: i.token, title: i.title, country, code, query: q })
        if (mine !== turn.current) return
        show(f); setLeft(false); setSize(r.chosen); return setStores(r)
      } catch (e) { if (mine === turn.current) show(f); throw e }
    }
    show(f)
  }
  /** The reading is right: now ask the shops. */
  const goScan = () => {
    if (scan!.example) { setSure(true); return demo() }
    run('find', () => search(scan!, ++turn.current))
  }
  const samplePhoto = () => { home(); setScan(SAMPLE.scan); setSure(true); demo() }
  const choose = (h: Hit, size = '') => { forget(); const q = size ? `${h.name} ${size}` : h.name; setName(q); look(q) }
  /** Our own list first: it costs no shop search. A full product name goes straight to the shops. */
  const ask = async () => {
    typed.current = ''; setTips([])
    if (photo && !scan) return readPhoto()
    forget()
    setBusy('own'); setErr('')
    let r: Hits | null = null
    try { r = await api<Hits>(`/api/products?country=${country}&q=${encodeURIComponent(name.trim())}`) } catch { /* then ask the shops */ }
    setBusy('')
    if (!r || r.direct) return look()
    setFound(null); setStores(null); setOwn(r)
  }
  const keys = (e: KeyboardEvent) => {
    if (!tips.length) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setTip(t => (t + (e.key === 'ArrowDown' ? 2 : tips.length + 1)) % (tips.length + 1) - 1) }
    if (e.key === 'Escape') setTips([])
    if (e.key === 'Enter' && tip >= 0) { e.preventDefault(); choose(tips[tip]) }
  }
  const open = (i: Item) => run(i.token, async () => {
    setLeft(false)
    const r = await send<Stores>('/api/find/stores', { token: i.token, title: i.title, country: found!.country, code, query: found!.query, example: found!.example })
    setSize(r.chosen); setStores(r)
  })
  const demo = () => run('example', async () => {
    const f = await api<Found>('/api/find/example'), i = f.items[0]
    const r = await send<Stores>('/api/find/stores', { token: i.token, title: i.title, example: true })
    show(f); setLeft(false); setSize(r.chosen); setStores(r)
  })
  const home = () => { turn.current++; runs.current++; setBusy(''); setOwn(null); setTips([]); setFound(null); setStores(null); setErr(''); forget(); setName('') }
  const pick = async (f?: File) => {
    if (!f) return
    const small = await shrink(f)                                          // this also turns other kinds of pictures into a JPG
    if (!/^image\/(png|jpeg|webp)$/.test(small.type)) return setErr('Please choose a PNG, JPG or WebP picture')
    home(); setPhoto(small)
    if (!cfg?.needs_code || code) readPhoto(small)
  }

  const fits = found?.items.filter(i => i.fits) ?? [], rest = found?.items.filter(i => !i.fits) ?? []
  const card = (i: Item, k: number) => (
    <li key={k} className="hit">
      {i.image && <img src={i.image} alt="" loading="lazy" referrerPolicy="no-referrer" onError={e => { e.currentTarget.style.display = 'none' }} />}
      <div><b>{i.title}</b><span>{i.top ? `${money(i.price, found!.currency)} to ${money(i.top, found!.currency)}` : `from ${money(i.price, found!.currency)}`} at {i.shops > 1 ? `${i.shops} shops` : i.shop}</span>{i.why && <small>{i.why}</small>}</div>
      {i.token ? <button className="b" disabled={!!busy} onClick={() => open(i)}>{busy === i.token ? 'Checking shops…' : 'Find cheapest'}</button>
        : i.link && <a className="b" href={i.link} target="_blank" rel="noopener noreferrer">Open shop</a>}
    </li>)

  const one = stores && size !== null ? stores.options[size] : null, view = one ?? stores
  const cur = stores?.currency ?? 'INR', win = view?.winner != null ? view.stores[view.winner] : null
  const good = view?.stores.filter(s => s.counts) ?? [], perUnit = !one && !!stores?.by_unit && new Set(good.map(s => s.size)).size > 1      // one size only: just the price
  const small = perUnit && stores?.small != null ? stores.stores[stores.small] : null, bad = view?.stores.filter(s => !s.counts) ?? []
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
  /** Is the claimed discount a lower price than the other shops ask today? */
  const deal = (s: Store) => {
    const d = s.deal
    if (!d) return null
    const who = `${d.others} other shops${s.size && perUnit ? ' with this size' : ''}`, some = d.same === d.others ? `all ${who}` : `${d.same || 'none'} of ${who}`
    return d.same * 2 >= d.others ? <p className="deal usual"><b>Says {s.off}% off,</b> but {some} charge about the same or less.</p>
      : d.below >= 3 ? <p className="deal lower"><b>Says {s.off}% off.</b> It is {d.below}% below the middle price of {who}.</p>
        : <p className="deal"><b>Says {s.off}% off.</b> {some[0].toUpperCase() + some.slice(1)} charge about the same or less.</p>
  }
  const claims = good.filter(s => s.deal), usual = claims.filter(s => s.deal!.same * 2 >= s.deal!.others)
  const known = win && !win.big && !perUnit ? good.find(s => s.big) : null
  const worth = (s: Store) => Number(perUnit && s.unit ? s.unit.price : s.total)
  const equal = win ? good.filter(s => worth(s) === worth(win) && (s.delivery === null) === (win.delivery === null)) : []      // more than one can be cheapest
  const row = (s: Store, k: number) => (
    <li key={k} className={`shop ${s === win ? 'first' : ''} ${s.counts ? '' : 'out'}`} onMouseEnter={() => setHot(s)} onMouseLeave={() => setHot(null)}>
      <div><b className="name">{s.shop}</b><span>{s.size ? `${s.size} pack${s.known ? '' : ' (not confirmed)'}. ` : ''}{s.spec && `${s.spec}. `}{delivery(s)}</span>
        {s.city && <em className="tag look">Price for {s.city}</em>}{s.city && ' '}{badge(s)}{deal(s)}
        {s.warnings.filter(w => w !== 'Delivery cost not shown').map(w => <small key={w}>{w}</small>)}
        {!found!.example && (s.city || LOCAL.test(s.shop)) && (s.token || !s.link.startsWith('https://www.google.')) && <a className="alt" href={`https://www.google.com/search?q=${encodeURIComponent(`${s.shop} ${s.title || found!.query || ''}`)}`} target="_blank" rel="noopener noreferrer">Page not found? Search Google</a>}</div>
      <p className="cost"><b>{money(s.total, cur)}</b>{s.off >= 5 && s.was && <s>{money(s.was, cur)}</s>}{perUnit && s.unit && <span>{money(s.unit.price, cur)} for {s.unit.per}</span>}</p>
      {found!.example ? null : s.token ? <button className="b" onClick={() => go(s)}>Open shop</button>
        : <a className="b" href={s.link} target="_blank" rel="noopener noreferrer">{s.link.startsWith('https://www.google.') ? 'Find on Google' : 'Open shop'}</a>}
    </li>)
  const take = () => input.current?.click(), again = () => take()
  const working = !photo || !['photo', 'find', 'match'].includes(busy) ? -1 : busy === 'photo' ? 0 : !scan ? -1 : busy === 'find' ? 1 : 2
  const strip = scan && sure && <Strip url={scan.example ? SAMPLE.url : thumb} scan={scan} change={() => { setSure(false); setErr('') }} again={again} />
  const near = win ?? good[0]                                             // one shop alone wins nothing, but its price still helps
  const asking = !!scan && !sure, india = country === 'in'
  const also = found && !found.example && india && daily(found.query, fits.map(i => i.title), [...found.items, ...good].some(s => LOCAL.test(s.shop)))
    ? <Also query={found.query} size={stores ? one?.size ?? (stores.options.length === 1 ? stores.options[0].size : '') : ''} /> : null
  const active = !!(scan || found || stores || own || working >= 0 || busy === 'find' || busy === 'example')
  return (
    <>
      <header className={`top ${active ? 'small' : ''}`}><div className="wrap">
        <nav><button className="brand" onClick={home}><mark>Price</mark>Proof</button><span>{!active && <a href="#checks">What gets checked</a>}<a href="https://github.com/MannAICO/price-proof">GitHub</a></span></nav>
        {!active && <><h1>Find the cheapest shop before you buy</h1>
          <p className="sub">Type a product. PriceProof compares many shops, adds delivery and checks whether the discount means anything.</p></>}
        {cfg?.search !== false ? <form className="search" onSubmit={e => { e.preventDefault(); ask() }}>
          {photo && !scan ? <div className="mine"><img src={thumb} alt="Your photo" /><span>Your photo</span><button type="button" className="link" onClick={forget}>Remove</button></div>
            : <input ref={box} aria-label="Product name" value={name} maxLength={120} placeholder="What do you want to buy?" autoComplete="off" onKeyDown={keys}
              onChange={e => { typed.current = e.target.value; setName(e.target.value) }} onBlur={() => setTimeout(() => setTips([]), 150)}
              role="combobox" aria-expanded={tips.length > 0} aria-controls="tips" aria-autocomplete="list" aria-activedescendant={tip >= 0 ? `tip${tip}` : undefined} />}
          {cfg && <select aria-label="Shops in" value={country} onChange={e => setCountry(e.target.value)}>{cfg.countries.map(c => <option key={c.code} value={c.code}>{c.name}</option>)}</select>}
          {cfg?.uploads && <button type="button" className="b photo" disabled={!!busy} onClick={take}>{photo && !scan ? 'New photo' : 'Take a photo'}</button>}
          <button className="b go" disabled={!cfg || !!busy || (photo && !scan ? false : !name.trim())}>{photo && !scan ? busy === 'photo' ? 'Reading…' : cfg?.needs_code ? 'Read photo' : 'Try again' : busy === 'find' || busy === 'match' || busy === 'own' ? 'Searching…' : 'Find cheapest'}</button>
          <input ref={input} type="file" accept="image/*" capture="environment" hidden onChange={e => { pick(e.target.files?.[0]); e.target.value = '' }} />
          <input ref={gallery} type="file" accept="image/*" hidden onChange={e => { pick(e.target.files?.[0]); e.target.value = '' }} />
          {photo && !scan && cfg?.needs_code && <input className="code" type="password" aria-label="Access code" value={code} onChange={e => setCode(e.target.value)} placeholder="Access code for photos" autoComplete="off" />}
          {tips.length > 0 && <ul id="tips" role="listbox" className="tips">{tips.map((h, k) => (
            <li key={h.name} id={`tip${k}`} role="option" aria-selected={k === tip} onMouseDown={e => { e.preventDefault(); choose(h) }}><b>{h.name}</b><span>{h.kind}</span></li>))}</ul>}
        </form> : <p className="sub">Searching real shops isn't switched on here yet. The example shows how it works.</p>}
        {!active && !photo && <p className="hint">{cfg?.search && country === 'in' && <>Try {IDEAS.map(x => <button key={x} className="idea" onClick={() => { typed.current = ''; setName(x); box.current?.focus() }}>{x}</button>)}</>}
          <button className="link" disabled={!!busy} onClick={() => { forget(); demo() }}>Show me an example</button></p>}
        {!active && !photo && (cfg?.ai || cfg?.uploads) && <p className="fine">{cfg.ai && 'You can also describe what you need, like “something to keep water hot”. '}Your words and photos may go to Google's Gemini, which can use them, so don't include people or personal details.{cfg.uploads && <> <button className="link saved" onClick={() => gallery.current?.click()}>Use a saved photo</button></>}</p>}
        {(err || down) && <p className="oops" role="alert">{err || down}</p>}
      </div></header>

      <main ref={list} aria-live="polite">
        {working >= 0 ? <Working url={thumb} scan={scan} step={working} />
        : busy === 'find' ? <div className="wrap wait" aria-label="Searching the shops"><i /><i /><i /></div>
        : asking ? <Photo url={scan!.example ? SAMPLE.url : thumb} scan={scan!} india={india} busy={!!busy} change={setScan} go={goScan} again={again} />
        : stores ? <div className="wrap stores">
          <p className="back">{!scan?.example && <button className="link" onClick={() => setStores(null)}>Choose a different product</button>}</p>
          {strip}
          <h2>{stores.title}</h2>
          {found?.example && <p className="tiny">This is an example with made-up shops and prices.</p>}
          {(stores.options.length > 1 || (stores.options.length === 1 && stores.more.length > 0)) && <div className="sizes" role="group" aria-label="Pack size">
            <button aria-pressed={size === null} onClick={() => { setSize(null); setLeft(false) }}>All sizes</button>
            {stores.options.map((o, k) => <button key={o.size} aria-pressed={size === k} onClick={() => { setSize(k); setLeft(false) }}>{o.size}</button>)}
            {!found?.example && stores.more.length > 0 && <select aria-label="Search for another size" value="" disabled={!!busy} onChange={e => otherSize(e.target.value)}>
              <option value="" disabled>{busy === 'size' ? 'Searching…' : 'Other size'}</option>{stores.more.map(m => <option key={m}>{m}</option>)}</select>}
          </div>}
          {win && <div className="answer"><div className="label"><div><span>{one ? `Cheapest shop for ${one.size}` : perUnit ? 'Best value of all sizes' : equal.length > 1 ? 'Cheapest shops' : 'Cheapest shop'}</span><strong>{equal.length === 2 ? `${win.shop} and ${equal[1].shop}` : equal.length > 2 ? `${win.shop} and ${equal.length - 1} others` : win.shop}</strong></div>
              <div className="big-price">{money(win.total, cur)}{perUnit && win.unit && <small>{win.size} pack, {money(win.unit.price, cur)} for {win.unit.per}</small>}</div></div>
            {(small || win.city || doubts(win).length > 0 || known) && <div className="facts">
              {win.city && <p className="look"><b>This price is for {win.city}.</b> It can be different where you live, or not sold there.</p>}
              {doubts(win).length > 0 && <p className="look"><b>Check this shop before you pay:</b> {doubts(win).join(', ')}.</p>}
              {known && <p>Cheapest well-known shop: <b>{known.shop}</b>, {money(known.total, cur)}. That is {money(Number(known.total) - Number(win.total), cur)} more.</p>}
              {small && <p>Want to spend less today? {small.shop} has the {small.size} pack for {money(small.total, cur)}.</p>}</div>}</div>}
          {scan && near && <div className="compare"><ShopPrice scan={scan} change={setScan} /><Saving scan={scan} win={near} cur={cur} india={india} /></div>}
          {view!.message && <p className="note">{view!.message}</p>}
          {(good.length > 2 || claims.length > 0) && <div className="market">
            <PriceLine stores={good} value={worth} currency={cur} hot={hot} note={perUnit ? `, for ${good[0]?.unit?.per}` : ''} />
            {claims.length > 0 && <p className="sum-deals"><b>Discount check:</b> {claims.length} {claims.length === 1 ? 'shop shows' : 'shops show'} a discount. {usual.length === 0 ? `${claims.length === 1 ? 'It is' : 'They are'} cheaper than most other shops.` : usual.length === claims.length ? `${claims.length === 1 ? 'It charges' : 'They charge'} no less than most other shops.` : `${usual.length} of them ${usual.length === 1 ? 'charges' : 'charge'} no less than most other shops.`}</p>}
          </div>}
          {!one && stores.versions && <p className="note">{stores.versions}</p>}
          {good.some(s => LOCAL.test(s.shop)) && <p className="tiny">{CITY}</p>}
          <ul className="shops">{good.map(row)}</ul>
          {bad.length > 0 && (left ? <ul className="shops">{bad.map(row)}</ul>
            : <button className="link" onClick={() => setLeft(true)}>Show {bad.length} {bad.length === 1 ? 'shop' : 'shops'} left out, and why</button>)}
          {also}
          <p className="tiny">Prices come from Google Shopping and can be a little old. Check the shop's page before you pay.</p>
          <details className="how"><summary>How are shops and discounts checked?</summary>
            <p>“Well-known” means the shop is on this app's own list of big shops. On those sites, check the seller's name too. The age is when the web address was registered, from the public register. An old address doesn't prove a shop is good, and a new one doesn't prove it is bad. This app can't tell you if a shop is safe.</p>
            <p>A discount is compared with the prices other shops charge today for the same size, without delivery. At least three other shops are needed. It can't show what the shop charged last month.</p></details>
        </div> : found ? <div className="wrap stores">
          {strip}
          <h2>{found.items.length ? scan ? 'Which one is yours?' : 'Choose your product' : 'Nothing found. Try a shorter name.'}</h2>
          {found.example && <p className="tiny">This is an example with made-up shops and prices.</p>}
          {found.items.some(i => LOCAL.test(i.shop)) && <p className="tiny">{CITY}</p>}
          <ul className="hits">{(others || !fits.length ? [...fits, ...rest] : fits).map(card)}</ul>
          {!others && fits.length > 0 && rest.length > 0 && <button className="link" onClick={() => setOthers(true)}>Show {rest.length} more that may be a different product or size</button>}
          {also}
        </div> : own ? <div className="wrap stores">
          <h2>Which one do you mean?</h2>
          <p className="tiny">These come from this app's own product list{own.items.some(h => h.by !== 'words') ? ', found by the meaning of your words' : ''}. Pick one to compare the shops.</p>
          <ul className="picks">{own.items.map(h => <li key={h.name}><button disabled={!!busy} onClick={() => choose(h, own.size)}><b>{h.name}</b><span>{h.kind}{own.size && `, ${own.size}`}</span></button></li>)}</ul>
          <p className="other">Not here? <button className="b" disabled={!!busy} onClick={() => look()}>Search all shops for “{own.query}”</button></p>
        </div> : <Intro open={() => { forget(); demo() }} photo={samplePhoto} take={cfg?.uploads ? take : undefined} code={!!cfg?.needs_code} busy={!!busy} />}
      </main>
      {cfg?.search && <Chat cfg={cfg} country={country} code={code} show={(f, r) => { forget(); show(f); setErr(''); setLeft(false); setSize(r.chosen); setStores(r) }} />}
    </>)
}
