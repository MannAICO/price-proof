import { money, type Store } from './api'

export const middle = (v: number[]) => { const a = [...v].sort((x, y) => x - y), h = a.length >> 1; return a.length % 2 ? a[h] : (a[h - 1] + a[h]) / 2 }

/** Every shop as a dot, from cheap to expensive. Needs three shops to mean anything. */
export default function PriceLine({ stores, value, currency, hot, note }: { stores: Store[]; value: (s: Store) => number; currency: string; hot?: Store | null; note?: string }) {
  const v = stores.map(value), lo = Math.min(...v), hi = Math.max(...v)
  if (v.length < 3 || lo === hi) return null
  const at = (x: number) => 3 + 94 * (x - lo) / (hi - lo), mid = middle(v), m = at(mid)
  const first = stores[v.indexOf(lo)], last = stores[v.indexOf(hi)]
  return (
    <figure className="pline">
      <figcaption>{stores.length} prices, from cheapest to most expensive{note}</figcaption>
      <div className="pl-mid" style={{ left: `${m}%`, transform: `translateX(-${m < 20 ? 0 : m > 80 ? 100 : 50}%)` }}>Middle price {money(mid, currency)}</div>
      <div className="pl-bar" role="img" aria-label={`${first.shop} is lowest at ${money(lo, currency)}, the middle price is ${money(mid, currency)}, ${last.shop} is highest at ${money(hi, currency)}`}>
        <i className="tick" style={{ left: `${m}%` }} />
        {stores.map((s, k) => <i key={k} title={`${s.shop}: ${money(v[k], currency)}`} className={`dot ${v[k] === lo ? 'low' : ''} ${s === hot ? 'hot' : ''}`} style={{ left: `${at(v[k])}%` }} />)}
      </div>
      <div className="pl-ends"><span><b>{money(lo, currency)}</b> {first.shop}</span><span><b>{money(hi, currency)}</b> {last.shop}</span></div>
    </figure>)
}
