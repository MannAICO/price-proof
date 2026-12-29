import { useState } from 'react'
import { api, markOwner, send } from './api'

interface Item { id: number; text: string; answer: Record<string, string>; approved: boolean }

// For the owner: decide which corrections the app may learn from.
export default function Review() {
  const [token, setToken] = useState(''), [rows, setRows] = useState<Item[] | null>(null), [err, setErr] = useState('')
  const load = () => api<Item[]>('/api/review', { headers: { 'x-token': token } }).then(x => { setRows(x); setErr(''); markOwner() }).catch(e => setErr(e.message))
  const act = (id: number, approve: boolean) => send(`/api/review/${id}`, { approve }, { 'x-token': token }).then(load).catch(e => setErr(e.message))
  return (
    <div className="page"><nav><a className="logo" href="/"><mark>Price</mark>Proof</a></nav>
      <h1 className="what">What should the app learn?</h1>
      {err && <p className="err" role="alert">{err}</p>}
      {!rows ? <form className="own" onSubmit={e => { e.preventDefault(); load() }}><label>Owner password<input type="password" value={token} onChange={e => setToken(e.target.value)} autoComplete="current-password" /></label><button className="btn main">Open</button></form>
        : rows.length === 0 ? <p className="soft">No corrections yet.</p>
          : <ul className="fix">{rows.map(x => <li key={x.id}><span>“{x.text}”<small>means {Object.entries(x.answer).map(([k, v]) => `${k}: ${v}`).join(', ')}</small></span>
            <span>{x.approved ? 'In use' : <button className="btn" onClick={() => act(x.id, true)}>Use it</button>} <button className="link" onClick={() => act(x.id, false)}>Delete</button></span></li>)}</ul>}
    </div>)
}
