import { useRef, useState } from 'react'
import { money, type Key, type Scan, type Store } from './api'

const KEYS: Key[] = ['name', 'size', 'mrp', 'tag']
export const short = (india: boolean): Record<Key, string> => ({ name: 'Name', size: 'Size', mrp: india ? 'MRP' : 'Printed price', tag: 'Shop price' })

/** A drawn packet with made-up brand and prices, so everybody can try this without a code. */
const DRAWN = `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="640" viewBox="0 0 600 640" font-family="Arial, sans-serif"><rect width="600" height="640" fill="#cfd8d3"/><rect y="520" width="600" height="120" fill="#8d9a93"/><rect x="150" y="50" width="300" height="470" rx="26" fill="#2b2f77"/><rect x="190" y="22" width="220" height="42" rx="10" fill="#1d2058"/><rect x="150" y="300" width="300" height="130" fill="#f3f1ff"/><text x="300" y="140" font-size="46" font-weight="700" fill="#fff" text-anchor="middle">PeakForm</text><text x="300" y="190" font-size="29" fill="#fff" text-anchor="middle">Whey Protein</text><text x="300" y="232" font-size="23" fill="#c9ccff" text-anchor="middle">Chocolate</text><text x="178" y="350" font-size="25" fill="#222">Net weight 1 kg</text><text x="178" y="400" font-size="25" fill="#222">MRP ₹2,999</text><rect x="195" y="548" width="210" height="66" rx="5" fill="#fff"/><text x="300" y="592" font-size="32" font-weight="700" fill="#111" text-anchor="middle">₹2,799</text></svg>`
export const SAMPLE: { scan: Scan; url: string } = {
  url: `data:image/svg+xml,${encodeURIComponent(DRAWN)}`,
  scan: { name: 'PeakForm Whey Protein Chocolate', size: '1 kg', mrp: '2999', tag: '2799', example: true, marks: {
    name: { left: 29, top: 14, width: 42, height: 24 }, size: { left: 28.5, top: 50.5, width: 34, height: 6 }, mrp: { left: 28.5, top: 58.5, width: 27, height: 6 }, tag: { left: 32, top: 85, width: 36, height: 11.5 } } },
}

/** Smaller, turned the right way, and without the place where it was taken. The marks are drawn on this same picture. */
export async function shrink(f: File): Promise<File> {
  try {
    const b = await createImageBitmap(f, { imageOrientation: 'from-image' }), k = Math.min(1, 1600 / Math.max(b.width, b.height))
    const c = document.createElement('canvas'); c.width = Math.round(b.width * k); c.height = Math.round(b.height * k)
    c.getContext('2d')!.drawImage(b, 0, 0, c.width, c.height)
    const out = await new Promise<Blob | null>(ok => c.toBlob(ok, 'image/jpeg', .9))
    return out ? new File([out], 'photo.jpg', { type: 'image/jpeg' }) : f
  } catch { return f }
}

export function Marks({ url, scan, india, on, tap }: { url: string; scan: Scan; india: boolean; on?: Key | null; tap?: (k: Key) => void }) {
  const names = short(india)
  return (
    <div className="marked"><img src={url} alt={scan.example ? 'A drawn protein packet with a price tag' : 'Your photo'} />
      {KEYS.map(k => { const m = scan.marks[k]; return m && <button key={k} type="button" className={`mark ${k} ${on === k ? 'on' : ''} ${k !== 'name' && m.left + m.width < 76 ? 'side' : m.top < 7 ? 'under' : ''}`} style={{ left: `${m.left}%`, top: `${m.top}%`, width: `${m.width}%`, height: `${m.height}%` }}
        aria-label={`${names[k]}: change it`} tabIndex={tap ? 0 : -1} onClick={() => tap?.(k)}><span>{names[k]}</span></button> })}
    </div>)
}

/** While the app reads the photo and asks the shops. Nobody has to press anything. */
export function Working({ url, scan, step }: { url: string; scan: Scan | null; step: number }) {
  const steps = [scan ? `Read: ${title(scan)}` : 'Reading the packet', 'Finding the product', 'Comparing the shops']
  return (
    <div className="wrap working">
      <img src={url} alt="Your photo" />
      <ol>{steps.map((s, k) => <li key={k} className={k < step ? 'done' : k === step ? 'now' : ''}>{s}{k === step && '…'}</li>)}</ol>
    </div>)
}

/** "Amul Cheese Cubes, 500 g" */
export const title = (s: Scan) => s.size && !s.name.toLowerCase().includes(s.size.toLowerCase()) ? `${s.name}, ${s.size}` : s.name

/** Above the result: what the app read, and the way to correct it. */
export function Strip({ url, scan, change, again }: { url: string; scan: Scan; change: () => void; again: () => void }) {
  return (
    <div className="strip"><img src={url} alt="" />
      <p><span>From {scan.example ? 'the example' : 'your'} photo</span><b>{title(scan)}</b></p>
      <div><button className="link" onClick={change}>Not right? Change it</button>{!scan.example && <button className="link" onClick={again}>New photo</button>}</div></div>)
}

/** Standing in a shop: its price against the internet. */
export function ShopPrice({ scan, change }: { scan: Scan; change: (s: Scan) => void }) {
  return <label className="shop-price">What does your shop charge?
    <input value={scan.tag ?? ''} readOnly={scan.example} inputMode="decimal" maxLength={10} placeholder="Type the price" onChange={e => change({ ...scan, tag: e.target.value.replace(/[^\d.]/g, '') || null })} /></label>
}

/** The photo with its marks, next to what was read. Everything can be corrected before a shop is asked. */
export default function Photo({ url, scan, india, busy, change, go, again }: { url: string; scan: Scan; india: boolean; busy: boolean; change: (s: Scan) => void; go: () => void; again: () => void }) {
  const [on, setOn] = useState<Key | null>(null), boxes = useRef<Partial<Record<Key, HTMLInputElement | null>>>({})
  const label: Record<Key, string> = { name: 'Product', size: 'Pack size', mrp: india ? 'MRP on the packet' : 'Price printed on the packet', tag: 'Price in this shop' }
  const hint: Record<Key, string> = { name: '', size: 'For example 1 kg', mrp: 'Not seen on the photo', tag: 'Not seen. Type it if you are in a shop' }
  const tap = (k: Key) => { boxes.current[k]?.focus(); boxes.current[k]?.select() }
  return (
    <div className="wrap stores">
      <h2>What the app read</h2>
      <p className="tiny">{scan.example ? 'This is an example with a drawn packet, a made-up brand and made-up prices.' : 'The marks show what was read on your photo.'} Tap a mark or a box to correct it.</p>
      <div className="scan">
        <Marks url={url} scan={scan} india={india} on={on} tap={tap} />
        <form onSubmit={e => { e.preventDefault(); go() }}>
          {KEYS.map(k => <label key={k} className={k}>{label[k]}
            <input ref={e => { boxes.current[k] = e }} value={scan[k] ?? ''} placeholder={hint[k]} readOnly={scan.example} required={k === 'name'} maxLength={k === 'name' ? 100 : 20} inputMode={k === 'mrp' || k === 'tag' ? 'decimal' : undefined}
              onFocus={() => setOn(k)} onBlur={() => setOn(null)}
              onChange={e => change({ ...scan, [k]: k === 'mrp' || k === 'tag' ? e.target.value.replace(/[^\d.]/g, '') || null : e.target.value })} /></label>)}
          <button className="b go" disabled={busy || !scan.name.trim()}>{busy ? 'Searching…' : 'Search again'}</button>
          <button type="button" className="link" onClick={again}>New photo</button>
        </form>
      </div>
    </div>)
}

/** "500 g" and "0.5 kg" are the same amount. Null when the size isn't clear. */
export function amount(size: string): [string, number] | null {
  const m = /([\d.]+)\s*(kg|kilo|g|gm|gram|l|ltr|lt|litre|liter|ml|lbs?|pounds?)s?\b/i.exec(size)
  if (!m || !Number(m[1])) return null
  const n = Number(m[1]), u = m[2].toLowerCase()
  return u === 'kg' || u === 'kilo' ? ['kg', n] : u[0] === 'g' ? ['kg', n / 1000] : u === 'ml' ? ['l', n / 1000] : /^(lb|pound)/.test(u) ? ['kg', n * .4536] : ['l', n]
}

/** What the photo's prices mean next to the cheapest shop. Says nothing it can't know: another pack size can't be compared. */
export function Saving({ scan, win, cur, india }: { scan: Scan; win: Store; cur: string; india: boolean }) {
  const mrp = Number(scan.mrp) || 0, tag = Number(scan.tag) || 0, online = Number(win.total)
  if (!mrp && !tag) return null
  const a = amount(scan.size), b = amount(win.size), printed = india ? 'MRP' : 'printed price'
  if (a && b && (a[0] !== b[0] || Math.abs(a[1] - b[1]) > .03 * b[1])) return <div className="saving"><p>Your packet is {scan.size}, and this price is for {win.size}. Choose {scan.size} above to compare them.</p></div>
  const diff = tag - online
  return (
    <div className="saving">
      {tag > 0 && (diff > 0 ? <p className="big"><b>{money(diff, cur)} cheaper online.</b> The shop you are in asks {money(tag, cur)}.</p>
        : diff < 0 ? <p className="big"><b>Buy it here: {money(-diff, cur)} cheaper.</b> The shop you are in asks {money(tag, cur)}, and the cheapest online is {money(online, cur)}.</p>
          : <p className="big"><b>The same price.</b> The shop you are in and the cheapest online both ask {money(tag, cur)}.</p>)}
      {mrp > 0 && (mrp > online ? <p className={tag ? '' : 'big'}><b>{money(mrp - online, cur)} below the {printed}</b> of {money(mrp, cur)}.{!tag && ' Many shops sell below it too, so also compare the price tag in the shop.'}</p>
        : <p>The cheapest online price isn't below the {printed} of {money(mrp, cur)}.</p>)}
      {tag > mrp && mrp > 0 && <p className="look">The shop price is above the {printed}. Check that both numbers were read correctly.</p>}
      {!(a && b) && <p>Check that the pack size is the same{scan.size && `: yours is ${scan.size}`}.</p>}
      {win.delivery === null && <p>The online shop doesn't show its delivery cost, so it can be more.</p>}
    </div>)
}
