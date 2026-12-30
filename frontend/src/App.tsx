import { useEffect, useState } from 'react'
import { api, isOwner, oldCode, type Config } from './api'
import Find from './Find'

export default function App() {
  const [cfg, setCfg] = useState<Config | null>(null)
  const [code, setCode] = useState(oldCode)
  const [err, setErr] = useState('')
  useEffect(() => { api<Config>('/api/config').then(setCfg).catch(e => setErr(e.message)) }, [])
  return (
    <div className="site">
      <Find cfg={cfg} code={code} setCode={setCode} down={err} />
      <footer className="foot"><div className="wrap">
        <p><b>PriceProof</b> is a portfolio project by Mann Makwana. It isn't connected to any shop. Prices change often, so check the final price before you pay.</p>
        <p><a href="https://github.com/MannAICO/price-proof">Code on GitHub</a>{isOwner() && <a href="/review">Owner page</a>}</p>
      </div></footer>
    </div>)
}
