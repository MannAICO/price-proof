import { useState } from 'react'
import { api, markOwner, send } from './api'

interface Own { own: number; name: string; kind: string; words: string }
interface Item { id: number; text: string; answer: Record<string, string>; approved: boolean }

// For the owner: decide which corrections the app may learn from.
export default function Review() {
  const [token, setToken] = useState(''), [rows, setRows] = useState<Item[] | null>(null), [err, setErr] = useState('')
  const [mine, setMine] = useState<Own[]>([]), [add, setAdd] = useState({ name: '', kind: '', words: '' }), [ok, setOk] = useState('')
  const list = () => api<Own[]>('/api/own', { headers: { 'x-token': token } }).then(setMine)
  const save = () => send('/api/own', add, { 'x-token': token }).then(() => { setOk(`${add.name} was added`); setAdd({ name: '', kind: '', words: '' }); setErr(''); return list() }).catch(e => { setOk(''); setErr(e.message) })
  const load = () => api<Item[]>('/api/review', { headers: { 'x-token': token } }).then(x => { list(); setRows(x); setErr(''); markOwner() }).catch(e => setErr(e.message))
  const act = (id: number, approve: boolean) => send(`/api/review/${id}`, { approve }, { 'x-token': token }).then(load).catch(e => setErr(e.message))
  return (
    <div className="page"><nav><a className="logo" href="/"><mark>Price</mark>Proof</a></nav>
      <h1 className="what">Owner page</h1>
      {err && <p className="err" role="alert">{err}</p>}
      {!rows ? <form className="own" onSubmit={e => { e.preventDefault(); load() }}><label>Owner password<input type="password" value={token} onChange={e => setToken(e.target.value)} autoComplete="current-password" /></label><button className="btn main">Open</button></form>
        : <><h2>Add a product to the search</h2>
          <form className="own-add" onSubmit={e => { e.preventDefault(); save() }}>
            <label>Product name<input required minLength={3} maxLength={100} value={add.name} onChange={e => setAdd({ ...add, name: e.target.value })} placeholder="Nakpro Whey Protein" /></label>
            <label>What is it?<input required minLength={3} maxLength={60} value={add.kind} onChange={e => setAdd({ ...add, kind: e.target.value })} placeholder="whey protein powder" /></label>
            <label>Other words people use<input maxLength={200} value={add.words} onChange={e => setAdd({ ...add, words: e.target.value })} placeholder="gym powder, muscle building" /></label>
            <button className="btn main">Add product</button></form>
          {ok && <p role="status">{ok}</p>}
          <ul className="fix">{mine.map(p => <li key={p.own}><span>{p.name}<small>{p.kind}{p.words && `: ${p.words}`}</small></span><button className="link" onClick={() => api(`/api/own/${p.own}`, { method: 'DELETE', headers: { 'x-token': token } }).then(list).catch(e => setErr(e.message))}>Delete</button></li>)}</ul>
          <h2>Offer fixes waiting</h2>{rows.length === 0 ? <p className="soft">No corrections yet.</p>
          : <ul className="fix">{rows.map(x => <li key={x.id}><span>“{x.text}”<small>means {Object.entries(x.answer).map(([k, v]) => `${k}: ${v}`).join(', ')}</small></span>
            <span>{x.approved ? 'In use' : <button className="btn" onClick={() => act(x.id, true)}>Use it</button>} <button className="link" onClick={() => act(x.id, false)}>Delete</button></span></li>)}</ul>}</>}
    </div>)
}
