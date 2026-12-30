import { useEffect, useRef, useState } from 'react'
import { api, isOwner, keepCode, oldCode, type Config, type Result, type Score } from './api'
import Answer from './Answer'
import Find from './Find'

const pct = (a: number, b: number) => `${(100 * a / b).toFixed(1)}%`

/** The main page finds the cheapest shop. /offers is a separate page for comparing card offers on screenshots. */
export default function App({ offers = false }: { offers?: boolean }) {
  const [cfg, setCfg] = useState<Config | null>(null)
  const [score, setScore] = useState<Score>({})
  const [files, setFiles] = useState<File[]>([])
  const [thumbs, setThumbs] = useState<string[]>([])
  const [code, setCode] = useState(oldCode)
  const [team, setTeam] = useState(false)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [out, setOut] = useState<{ result: Result; images: string[] } | null>(null)
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null), top = useRef<HTMLDivElement>(null)

  useEffect(() => { api<Config>('/api/config').then(setCfg).catch(e => setErr(e.message)); api<Score>('/api/score').then(setScore).catch(() => {}) }, [])
  useEffect(() => { const u = files.map(f => URL.createObjectURL(f)); setThumbs(u) }, [files])
  useEffect(() => { if (out) top.current?.scrollIntoView({ block: 'start' }) }, [out])

  function add(list: FileList | null) {
    const pics = [...(list ?? [])].filter(f => /^image\/(png|jpeg|webp)$/.test(f.type))
    setErr(pics.length ? '' : 'Please choose PNG, JPG or WebP pictures')
    setFiles(x => [...x, ...pics].slice(0, cfg?.max_files ?? 3))
  }
  async function example(name: string) {
    setBusy(name); setErr('')
    try {
      const result = await api<Result>(`/api/examples/${name}`)
      setOut({ result, images: cfg!.examples.find(e => e.name === name)!.images.map(i => `/examples/${i}`) })
    } catch (e: any) { setErr(e.message) }
    setBusy('')
  }
  async function read() {
    setBusy('read'); setErr('')
    const f = new FormData()
    files.forEach(x => f.append('files', x)); f.append('team', String(team)); f.append('code', code)
    try { setOut({ result: await api<Result>('/api/read', { method: 'POST', body: f }), images: thumbs }); keepCode(code) } catch (e: any) { setErr(e.message) }
    setBusy('')
  }

  if (out) return (
    <div className="page" ref={top}>
      <nav><button className="logo" onClick={() => setOut(null)}><mark>Price</mark>Proof</button><button className="btn" onClick={() => setOut(null)}>Compare something else</button></nav>
      <Answer first={out.result} images={out.images} memory={!!cfg?.memory} />
    </div>)

  const p = score.proof
  return (
    <div className="page">
      <nav><a className="logo" href="/"><mark>Price</mark>Proof</a><a href="https://github.com/MannAICO/price-proof">GitHub</a></nav>
      {!offers ? <>
        <header className="hero">
          <h1>Find the <mark>cheapest shop</mark></h1>
          <p>Type a product or use a photo. We compare the shops for you.</p>
        </header>
        {err && <p className="err" role="alert">{err}</p>}
        {cfg && <Find cfg={cfg} code={code} setCode={setCode} />}
        <ul className="why">
          <li><b>Many shops in one list</b>Prices with delivery, cheapest first</li>
          <li><b>Pick your pack size</b>500 g, 1 kg, 2 kg and more</li>
          <li><b>See who is selling</b>Well-known shops, and new ones to check first</li>
        </ul>
      </> : <>
      <header className="hero">
        <h1>Compare <mark>card offers</mark></h1>
        <p>Card offers show only on the shop's own page. Add a screenshot from each shop to see the final price for UPI, each card and cash.</p>
      </header>
      {err && <p className="err" role="alert">{err}</p>}
      <div className="more">
      <div className="start">
        <section>
          <h2>Try an example</h2>
          <p className="soft">Made-up shops. The reading was prepared in advance, so it opens straight away.</p>
          {cfg?.examples.map(e => (
            <button key={e.name} className="ex" disabled={!!busy} onClick={() => example(e.name)}>
              <span className="pics">{e.images.map(i => <img key={i} src={`/examples/${i}`} alt="" />)}</span>
              <span>{busy === e.name ? 'Opening…' : e.title}</span>
            </button>))}
        </section>

        <section>
          <h2>Use your own screenshots</h2>
          {cfg && !cfg.uploads ? <p className="soft">Reading new screenshots isn't switched on here yet. The examples show everything the app does.</p> : <>
            <button type="button" className={`drop ${over ? 'over' : ''}`} onClick={() => input.current?.click()} disabled={!cfg || files.length >= cfg.max_files}
              onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={e => { e.preventDefault(); setOver(false); add(e.dataTransfer.files) }}>
              <b>Choose screenshots</b><span>or drop them here. 2 or 3 pictures, one for each shop</span>
            </button>
            <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" multiple hidden onChange={e => { add(e.target.files); e.target.value = '' }} />
            {files.length > 0 && <ul className="files">{files.map((f, i) => (
              <li key={i}><img src={thumbs[i]} alt="" /><span>{f.name}</span><button className="link" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Remove</button></li>))}</ul>}
            <p className="warn"><b>Hide your name, address and order details first.</b> The pictures go to Google's Gemini. On its free plan, Google may use them and people may look at them. This app doesn't save them. For adults only.</p>
            {cfg?.needs_code && <label>Access code<input type="password" value={code} onChange={e => setCode(e.target.value)} placeholder="Ask the owner for a code" autoComplete="off" /></label>}
            <label className="tick"><input type="checkbox" checked={team} onChange={e => setTeam(e.target.checked)} /> <span>Use the team of three AI agents. Slower: one reads, one checks the product, one looks for mistakes</span></label>
            <button className="btn main" disabled={!files.length || !!busy} onClick={read}>{busy === 'read' ? 'Reading. This can take a minute or two…' : 'Find the real price'}</button>
          </>}
        </section>
      </div>
      </div>

      {p && <details className="more"><summary>How accurate is the screenshot check?</summary><section className="score">
        <div><strong>{pct(p.right_place, p.numbers)}</strong><span>of {p.numbers} correct numbers were found in the right place</span></div>
        <div><strong>{pct(p.wrong_caught, p.wrong_numbers)}</strong><span>of {p.wrong_numbers} wrong numbers were caught and not confirmed</span></div>
        <p className="soft">Tested on {p.screenshots} made-up screenshots that weren't used while building it. This tests the proof check, not how well the AI model reads.</p>
      </section></details>}
      </>}
      <footer>Portfolio project by Mann Makwana. Not connected to any shop. Prices change often, so check the final price before you pay.{isOwner() && <> <a href="/review">Owner page</a></>}</footer>
    </div>)
}
