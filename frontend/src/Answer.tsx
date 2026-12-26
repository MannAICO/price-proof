import { useEffect, useMemo, useRef, useState } from 'react'
import { at, money, send, type Amount, type Line, type Offer, type Result } from './api'

const TIMING = { now: 'Off the price today', later: 'Cashback, comes later', unclear: "Not clear on the page" }

export default function Answer({ first, images, memory }: { first: Result; images: string[]; memory: boolean }) {
  const [r, setR] = useState(first)
  const [accepted, setAccepted] = useState(false)
  const [key, setKey] = useState(first.rows.find(x => x.key === 'upi')?.key ?? first.rows[0].key)
  const [shop, setShop] = useState(0)
  const [ref, setRef] = useState('0.price')
  const [err, setErr] = useState('')
  const row = r.rows.find(x => x.key === key) ?? r.rows[0], total = row.totals[shop], cur = r.shots[shop].currency
  const winners = useMemo(() => new Set(r.rows.map(x => x.winner).filter(x => x !== null)), [r])

  async function price(next: Result, ok = accepted) {
    setErr('')
    try { setR(await send<Result>('/api/price', { shots: next.shots, accepted: ok, reader: next.reader, learned: next.learned })) } catch (e: any) { setErr(e.message) }
  }
  function change(where: string, value: string) {
    const next: Result = structuredClone(r), a = at(next, where)
    if (!a || !/^\d{1,9}(\.\d{1,2})?$/.test(value)) { setErr('Please type a number, like 1299'); return }
    Object.assign(a, { value, status: 'you', why: 'You entered this number' }); price(next)
  }
  function timing(i: number, t: Offer['timing']) {
    const next: Result = structuredClone(r); next.shots[shop].offers[i].timing = t; price(next)
  }
  const pick = (k: string, s: number) => { setKey(k); setShop(s); setRef(`${s}.price`) }

  const title = r.shots[0].product, name = [title.brand, title.model].filter(Boolean).join(' ') || title.title || 'Your product'
  return (
    <main>
      <h1 className="what">{name}{title.storage ? `, ${title.storage}` : ''}</h1>
      <Same r={r} accepted={accepted} accept={() => { setAccepted(true); price(r, true) }} />
      {err && <p className="err" role="alert">{err}</p>}
      {winners.size > 1 && <p className="lead">The cheapest shop <mark>depends on how you pay.</mark></p>}

      <div className="scroll"><table className="who">
        <thead><tr><th>If you pay with</th>{r.shots.map((s, i) => <th key={i}>{s.shop}</th>)}<th>Cheapest</th></tr></thead>
        <tbody>{r.rows.map(x => (
          <tr key={x.key} className={x.key === key ? 'on' : ''}>
            <th scope="row">{x.label}</th>
            {x.totals.map((t, i) => <td key={i}>
              <button className={`cell ${x.winner === i ? 'win' : ''}`} aria-pressed={x.key === key && shop === i} onClick={() => pick(x.key, i)}>{money(t.total, r.shots[i].currency)}</button></td>)}
            <td className="res">{x.winner !== null && <><b>{r.shots[x.winner].shop}</b>, by {money(x.saving, r.shots[x.winner].currency)}</>}{x.message && <small>{x.message}</small>}</td>
          </tr>))}</tbody>
      </table></div>
      <p className="soft">Choose any price to see how it was worked out.</p>

      <div className="work">
        <section className="receipt" aria-label="How this price was worked out">
          <div className="tabs">{r.shots.map((s, i) => <button key={i} className={i === shop ? 'on' : ''} onClick={() => pick(key, i)}>{s.shop}</button>)}</div>
          <p className="soft">{row.label}. Choose a number to see it on the screenshot.</p>
          <ul>{total.lines.map(l => <Item key={l.ref} l={l} a={at(r, l.ref)} cur={cur} on={ref === l.ref} show={() => setRef(l.ref)} save={v => change(l.ref, v)} />)}</ul>
          <div className="sum"><span>You pay today</span><b>{money(total.total, cur)}</b></div>
          {total.notes.map(n => <p key={n} className="note">{n}</p>)}
          {total.later.length > 0 && <><h3>Comes back later</h3><ul>{total.later.map(l => <Item key={l.ref} l={l} a={at(r, l.ref)} cur={cur} on={ref === l.ref} show={() => setRef(l.ref)} save={v => change(l.ref, v)} />)}</ul>
            <p className="soft">Cashback isn't taken off today's price, because you pay first.</p></>}
          {total.skipped.length > 0 && <details open><summary>Offers not used, and why</summary><ul className="why">{total.skipped.map(s => { const [a, ...b] = s.split(': '); return <li key={s}><b>{a}</b>: {b.join(': ')}</li> })}</ul></details>}
          {r.shots[shop].offers.length > 0 && <details><summary>Did the app misunderstand an offer?</summary>
            <ul className="fix">{r.shots[shop].offers.map((o, i) => <Fix key={`${shop}-${i}`} o={o} memory={memory} set={t => timing(i, t)} />)}</ul></details>}
        </section>
        <Picture src={images[shop]} r={r} shop={shop} refs={[...total.lines, ...total.later].map(l => l.ref)} on={ref} pick={setRef} />
      </div>
      {r.reader && <p className="soft">Read by: {r.reader === 'Example' ? 'prepared in advance for this example' : r.reader}{r.learned ? `, with help from ${r.learned} earlier correction${r.learned > 1 ? 's' : ''}` : ''}.</p>}
    </main>)
}

function Same({ r, accepted, accept }: { r: Result; accepted: boolean; accept: () => void }) {
  const { verdict, reasons } = r.match
  if (r.shots.length < 2 || verdict === 'same') return null
  const text = { colour: 'Same product, but a different colour.', unsure: 'Is this the same product?', different: "I can't compare these. They look like different products." }[verdict]
  return (
    <div className={`same ${verdict}`} role="status"><b>{text}</b><ul>{reasons.map(x => <li key={x}>{x}</li>)}</ul>
      {verdict !== 'colour' && !accepted && <button className="btn" onClick={accept}>They are the same, compare them</button>}
      {verdict !== 'colour' && accepted && <span>You said they are the same.</span>}
    </div>)
}

const SAY = { confirmed: 'Found by both readers', check: 'Not proved. Please check', you: 'You entered this' }

function Item({ l, a, cur, on, show, save }: { l: Line; a: Amount | null; cur: string; on: boolean; show: () => void; save: (v: string) => void }) {
  const [edit, setEdit] = useState<string | null>(null)
  const status = (a?.status ?? 'check') as keyof typeof SAY, off = Number(l.value) < 0
  return (
    <li className={`item ${status} ${on ? 'on' : ''}`}>
      <button className="line" onClick={show} aria-pressed={on}><span>{l.label}</span><b>{off ? '−' : ''}{Number(l.value) === 0 ? 'Free' : money(Math.abs(Number(l.value)), cur)}</b></button>
      <div className="state"><span>{a ? SAY[status] : 'Worked out from a percentage'}</span>
        {a && edit === null && <button className="link" onClick={() => { show(); setEdit(String(Number(a.value))) }}>Correct it</button>}</div>
      {edit !== null && <form onSubmit={e => { e.preventDefault(); save(edit); setEdit(null) }}>
        <input inputMode="decimal" aria-label={`Correct amount for ${l.label}`} value={edit} onChange={e => setEdit(e.target.value)} autoFocus /><button className="btn">Save</button><button type="button" className="link" onClick={() => setEdit(null)}>Cancel</button></form>}
    </li>)
}

function Fix({ o, memory, set }: { o: Offer; memory: boolean; set: (t: Offer['timing']) => void }) {
  const [was] = useState(o.timing)
  const [msg, setMsg] = useState('')
  const teach = async () => { try { await send('/api/corrections', { text: o.text || o.label, timing: o.timing }); setMsg('Thank you. It will be used after the owner checks it.') } catch (e: any) { setMsg(e.message) } }
  return (
    <li><span>{o.label}{o.text && o.text !== o.label ? <small>“{o.text}”</small> : null}</span>
      <select aria-label={`When does ${o.label} apply?`} value={o.timing} onChange={e => set(e.target.value as Offer['timing'])}>{Object.entries(TIMING).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      {memory && o.timing !== was && !msg && <button className="link" onClick={teach}>Teach the app. Only the words of the offer are saved</button>}
      {msg && <small>{msg}</small>}
    </li>)
}

function Picture({ src, r, shop, refs, on, pick }: { src: string; r: Result; shop: number; refs: string[]; on: string; pick: (r: string) => void }) {
  const wrap = useRef<HTMLDivElement>(null), [big, setBig] = useState(true), [ready, setReady] = useState('')
  useEffect(() => {
    const a = on ? at(r, on) : null, w = wrap.current
    if (!a?.box || !w) return
    const img = w.querySelector('img')!
    w.scrollTo({ left: (a.box[0] + a.box[2]) / 2 * img.clientWidth - w.clientWidth / 2, top: (a.box[1] + a.box[3]) / 2 * img.clientHeight - w.clientHeight / 2, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  }, [on, big, shop, ready])
  const a = on ? at(r, on) : null
  return (
    <section className="shot" aria-label={`Screenshot from ${r.shots[shop].shop}`}>
      <div className="bar"><span>{a && !a.box ? "This number wasn't found on the screenshot" : `Your screenshot of ${r.shots[shop].shop}`}</span><button className="link" onClick={() => setBig(!big)}>{big ? 'Show it all' : 'Zoom in'}</button></div>
      <div className="view" ref={wrap}><div className={big ? 'big' : ''}>
        <img src={src} alt={`Screenshot from ${r.shots[shop].shop}`} onLoad={() => setReady(src)} />
        {refs.map(k => { const x = at(r, k); return x?.box && <button key={k} title={SAY[x.status]} aria-label={`${x.text || k}. ${SAY[x.status]}`} onClick={() => pick(k)} className={`box ${x.status} ${on === k ? 'on' : ''}`}
          style={{ left: `${x.box[0] * 100}%`, top: `${x.box[1] * 100}%`, width: `${(x.box[2] - x.box[0]) * 100}%`, height: `${(x.box[3] - x.box[1]) * 100}%` }} /> })}
      </div></div>
      <p className="key"><span className="box confirmed" /> found by both readers <span className="box check" /> please check</p>
    </section>)
}
