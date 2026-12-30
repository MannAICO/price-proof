import { useState } from 'react'
import { api, markOwner, send } from './api'

interface Own { own: number; name: string; kind: string; words: string }
const EMPTY = { name: '', kind: '', words: '' }

/** For the owner: add products to the app's own search. */
export default function Review() {
  const [token, setToken] = useState(''), [mine, setMine] = useState<Own[] | null>(null), [add, setAdd] = useState(EMPTY), [ok, setOk] = useState(''), [err, setErr] = useState('')
  const headers = { 'x-token': token }
  const fail = (e: Error) => { setOk(''); setErr(e.message) }
  const load = () => api<Own[]>('/api/own', { headers }).then(x => { setMine(x); setErr(''); markOwner() }).catch(fail)
  const save = () => send('/api/own', add, headers).then(() => { setOk(`${add.name} was added`); setAdd(EMPTY); return load() }).catch(fail)
  const drop = (p: Own) => api(`/api/own/${p.own}`, { method: 'DELETE', headers }).then(() => { setOk(`${p.name} was deleted`); return load() }).catch(fail)
  return (
    <div className="page"><nav><a className="logo" href="/"><mark>Price</mark>Proof</a></nav>
      <h1 className="what">Owner page</h1>
      {err && <p className="err" role="alert">{err}</p>}
      {!mine ? <form className="own" onSubmit={e => { e.preventDefault(); load() }}><label>Owner password<input type="password" value={token} onChange={e => setToken(e.target.value)} autoComplete="current-password" /></label><button className="btn main">Open</button></form>
        : <><h2>Add a product to the search</h2>
          <form className="own-add" onSubmit={e => { e.preventDefault(); save() }}>
            <label>Product name<input required minLength={3} maxLength={100} value={add.name} onChange={e => setAdd({ ...add, name: e.target.value })} placeholder="Nakpro Whey Protein" /></label>
            <label>What is it?<input required minLength={3} maxLength={60} value={add.kind} onChange={e => setAdd({ ...add, kind: e.target.value })} placeholder="whey protein powder" /></label>
            <label>Other words people use<input maxLength={200} value={add.words} onChange={e => setAdd({ ...add, words: e.target.value })} placeholder="gym powder, muscle building" /></label>
            <button className="btn main">Add product</button></form>
          {ok && <p role="status">{ok}</p>}
          <h2>Products you added</h2>
          {mine.length === 0 ? <p className="soft">None yet. The search also knows the products in catalog.txt.</p>
            : <ul className="fix">{mine.map(p => <li key={p.own}><span>{p.name}<small>{p.kind}{p.words && `: ${p.words}`}</small></span><button className="link" onClick={() => drop(p)}>Delete</button></li>)}</ul>}</>}
    </div>)
}
