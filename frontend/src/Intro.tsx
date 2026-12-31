import { useEffect, useState } from 'react'
import { money, send, type Stores } from './api'
import { Marks, SAMPLE } from './Photo'
import PriceLine from './PriceLine'

/** What a visitor sees before searching: one real result of the example, and what is checked. */
export default function Intro({ open, photo, take, code, busy }: { open: () => void; photo: () => void; take?: () => void; code: boolean; busy: boolean }) {
  const [ex, setEx] = useState<Stores | null>(null)
  useEffect(() => { send<Stores>('/api/find/stores', { token: 'example-1', title: '', example: true }).then(setEx).catch(() => { /* the page works without it */ }) }, [])
  const one = ex?.options.find(o => o.size === '1 kg'), good = one?.stores.filter(s => s.counts) ?? []
  const win = one?.winner != null ? one.stores[one.winner] : null, loud = good.find(s => s.deal && s.deal.same * 2 >= s.deal.others)
  return (
    <>
      {win && <section className="wrap show">
        <div>
          <h2>See the whole market at once</h2>
          <p>Each dot is a shop. The yellow one costs least with delivery added.</p>
          {loud && <p>In this example, {loud.shop} says <b>{loud.off}% off</b>. But {loud.deal!.same === loud.deal!.others ? 'all' : `${loud.deal!.same} of`} {loud.deal!.others} other shops charge about the same or less.</p>}
          <button className="b" disabled={busy} onClick={open}>Open the example</button>
        </div>
        <div className="demo">
          <div className="label"><div><span>Cheapest shop for 1 kg</span><strong>{win.shop}</strong></div><b className="big-price">{money(win.total, 'INR')}</b></div>
          <PriceLine stores={good} value={s => Number(s.total)} currency="INR" />
          <p className="tiny">Example with made-up shops and prices.</p>
        </div>
      </section>}
      <section className="wrap show shot">
        <Marks url={SAMPLE.url} scan={SAMPLE.scan} india />
        <div>
          <h2>Standing in a shop? Take a photo</h2>
          <p>One photo of the front is enough. The app reads the name and the pack size, and shows you the cheapest shop.</p>
          <p>Type the price in your shop, and it tells you if the internet is cheaper, and by how much.</p>
          <p className="two">{take && <button className="b go" disabled={busy} onClick={take}>Take a photo</button>}<button className={take ? 'link' : 'b'} disabled={busy} onClick={photo}>See an example</button></p>
          {take && <p className="tiny">The photo goes to Google's Gemini, which may use it. Don't include people or addresses.{code && ' Photos need an access code where you are.'}</p>}
        </div>
      </section>
      <section className="wrap checks" id="checks">
        <h2>What gets checked</h2>
        <dl>
          <div><dt>The discount</dt><dd>“50% off” means little if every shop charges that price. You see how many others charge the same or less.</dd></div>
          <div><dt>The pack size</dt><dd>Prices for 500 g and 1 kg are never mixed up. Pick your size, or see which pack is the best value.</dd></div>
          <div><dt>The delivery cost</dt><dd>It is added to the price. If a shop doesn't show it, you're told.</dd></div>
          <div><dt>The seller</dt><dd>Big shops are marked. For others, you see when their web address was registered.</dd></div>
        </dl>
        <p className="tiny">Prices come from Google Shopping, so not every shop is listed. PriceProof shows facts. It can't tell you whether a shop is safe.</p>
      </section>
    </>)
}
