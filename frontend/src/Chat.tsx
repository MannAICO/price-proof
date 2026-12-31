import { useEffect, useRef, useState } from 'react'
import { money, send, type Config, type Found, type Item, type Store, type Stores } from './api'

interface Need { search: string; size: string; budget: string | null; wish: string }
interface Advice { text: string; found: Found | null; stores: Stores | null; best: Store | null; others: Item[]; names: string[]; team: { who: string; did: string }[] }
interface Line { who: 'you' | 'helper'; text: string; options?: string[]; advice?: Advice }

const HELLO: Line = { who: 'helper', text: 'Hi! Tell me what you need and your budget. I look in real shops and suggest one product, with a few other choices.', options: ['Protein powder under ₹3,000', 'Earbuds for running', 'Gift for a 6 year old'] }
/** Shown where Google's free plan doesn't allow the live chat. Made-up shops, like the example search. */
const SAMPLE: Line[] = [
  { who: 'you', text: 'I want a protein powder under ₹3,000. I am a beginner.' },
  { who: 'helper', text: 'Which size do you want?' },
  { who: 'you', text: '1 kg' },
  { who: 'helper', text: 'I suggest PeakForm Whey Protein Chocolate 1 kg. It is a simple whey that suits beginners. The cheapest of 5 shops is FitBasket: ₹2,329, delivery included.' }]

/** The shopping helper at the side of the page. */
export default function Chat({ cfg, country, code, show }: { cfg: Config; country: string; code: string; show: (f: Found, s: Stores) => void }) {
  const [on, setOn] = useState(false)
  const [lines, setLines] = useState<Line[]>([HELLO])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [ask, setAsk] = useState('')                                      // the other choice whose shops are being asked
  const [again, setAgain] = useState('')                                  // the message to send once more after a problem
  const end = useRef<HTMLDivElement>(null), box = useRef<HTMLInputElement>(null), opener = useRef<HTMLButtonElement>(null)
  const live = cfg.chat

  useEffect(() => { if (on) { if (live) send('/api/chat/open', {}).catch(() => { /* only a head start */ }); box.current?.focus() } }, [on, live])
  useEffect(() => { if (on) end.current?.scrollIntoView({ block: 'end' }) }, [lines, busy, err, on])
  useEffect(() => { document.body.classList.toggle('with-chat', on); return () => document.body.classList.remove('with-chat') }, [on])
  const close = () => { setOn(false); opener.current?.focus() }

  async function say(what: string, before = lines) {
    const t = what.trim().slice(0, 300)
    if (!t || busy) return
    const talk: Line[] = [...before, { who: 'you', text: t }]
    setLines(talk); setText(''); setErr(''); setBusy('Reading your message…')
    try {
      // a finished suggestion starts a new search, so only what came after the last one is sent
      const from = before.map(l => !!l.advice).lastIndexOf(true) + 1
      const past = talk.slice(from).filter(l => l !== HELLO).slice(-9)
      const last = from ? talk.slice(0, from).filter(l => l.who === 'you').slice(-1) : []
      const heard = await send<{ text: string; options: string[]; need: Need | null }>('/api/chat', { said: [...last, ...past].map(l => ({ who: l.who, text: l.text.slice(0, 400) })), country })
      if (!heard.need) { setLines([...talk, { who: 'helper', text: heard.text, options: heard.options }]); setBusy(''); return box.current?.focus() }
      setBusy(`${heard.text}…`)
      const advice = await send<Advice>('/api/chat/advice', { need: heard.need, country, code })
      setLines([...talk, { who: 'helper', text: advice.text, advice }])
    } catch (e: any) { setErr(e.message); setAgain(t) }
    setBusy(''); box.current?.focus()
  }

  /** One of the other choices: ask its shops and show them on the page. */
  const compare = async (a: Advice, i: Item) => {
    setAsk(i.token); setErr(''); setAgain('')
    try {
      const f = a.found!, r = await send<Stores>('/api/find/stores', { token: i.token, title: i.title, country: f.country, code, query: f.query })
      show(f, r); if (innerWidth < 1100) close()
    } catch (e: any) { setErr(e.message) }
    setAsk('')
  }
  /** A tip with their own product in it. When they already named a brand, the plain words are clearer. */
  const tip = (a: Advice) => {
    const q = a.found!.query, brand = q.split(' ')[0].toLowerCase()
    return a.others.some(i => i.title.toLowerCase().startsWith(brand)) ? 'Want another brand? Type its name and the product.' : `Want another brand? Type its name and “${q}”.`
  }
  const more = (a: Advice) => <div className="chat-more"><h3>Other choices</h3>
    <ul>{a.others.map(i => <li key={i.token}><span>{i.title}<small>from {money(i.price, a.found!.currency)} at {i.shop}</small></span>
      <button className="b" disabled={!!ask || !!busy} aria-label={`Compare shops for ${i.title}`} onClick={() => compare(a, i)}>{ask === i.token ? 'Checking…' : 'Compare'}</button></li>)}</ul>
    <p>{tip(a)}</p></div>

  const card = (a: Advice) => {
    const s = a.stores, view = s && (s.chosen !== null ? s.options[s.chosen] : s), good = view?.stores.filter(x => x.counts) ?? [], best = a.best
    if (!s || !best || !a.found) return a.names.length > 0 ? <ul className="chat-names">{a.names.map(n => <li key={n}>{n}</li>)}</ul> : null
    const known = !best.big && good.find(x => x.big), d = best.deal
    return (
      <div className="chat-card">
        <div className="chat-price"><span>{best.shop}</span><b>{money(best.total, s.currency)}</b></div>
        {d && <p>{d.same * 2 >= d.others ? `Says ${best.off}% off, but ${d.same} of ${d.others} other shops charge about the same or less.` : `Says ${best.off}% off, and most of the ${d.others} other shops charge more.`}</p>}
        {best.big ? <p>Well-known shop.</p> : <p><b>Check this shop first.</b> It isn't on our list of well-known shops.{known && ` ${known.shop} has it for ${money(known.total, s.currency)}.`}</p>}
        <div className="chat-go">{best.link && <a className="b go" href={best.link} target="_blank" rel="noopener noreferrer">{best.link.startsWith('https://www.google.') ? 'Find on Google' : 'Open shop'}</a>}
          <button className="b" onClick={() => { show(a.found!, s); if (innerWidth < 1100) close() }}>Compare all shops</button></div>
      </div>)
  }
  const line = (l: Line, k: number) => (
    <li key={k} className={l.who}>
      <p>{l.text}</p>
      {l.advice && card(l.advice)}
      {l.advice?.found && l.advice.others.length > 0 && more(l.advice)}
      {l.advice && l.advice.team.length > 1 && <details><summary>How the AI team chose</summary><ol>{l.advice.team.map((t, i) => <li key={i}><b>{t.who}.</b> {t.did}</li>)}</ol></details>}
      {live && !busy && k === lines.length - 1 && l.options && l.options.length > 0 && <div className="chat-chips">{l.options.map(o => <button key={o} onClick={() => say(o)}>{o}</button>)}</div>}
    </li>)

  return (
    <>
      {!on && <button ref={opener} className="chat-open" onClick={() => setOn(true)}>Help me choose</button>}
      {on && <aside className="chat" role="dialog" aria-label="Shopping helper" onKeyDown={e => { if (e.key === 'Escape') close() }}>
        <header><h2>Help me choose</h2><button onClick={close}>Close</button></header>
        <ul className="chat-lines" aria-live="polite">
          {live ? lines.map(line) : <><li className="note-line">The live chat isn't available where you are. This is an example with made-up shops. The search box works everywhere.</li>{SAMPLE.map(line)}</>}
          {busy && <li className="helper"><p className="chat-busy">{busy}</p></li>}
          {err && <li className="note-line" role="alert">{err} {again && <button className="link" onClick={() => say(again, lines.slice(0, -1))}>Try again</button>}</li>}
          <div ref={end} />
        </ul>
        {live && <form onSubmit={e => { e.preventDefault(); say(text) }}>
          <input ref={box} aria-label="Your message" value={text} maxLength={300} onChange={e => setText(e.target.value)} placeholder="What do you need?" autoComplete="off" />
          <button className="b go" disabled={!!busy || !text.trim()}>Send</button>
          <p>Suggestions come from an AI and can be wrong, so check before you pay. Google may use what you type. Don't write personal details. For adults only.</p>
        </form>}
      </aside>}
    </>)
}
