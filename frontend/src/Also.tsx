/** Grocery shops that Google Shopping often leaves out. Each link opens that shop's own search. Zepto isn't here: its search page found nothing when it was opened from a link. */
const SHOPS: [string, (q: string) => string][] = [
  ['BigBasket', q => `https://www.bigbasket.com/ps/?q=${q}`],
  ['Blinkit', q => `https://blinkit.com/s/?q=${q}`],
  ['JioMart', q => `https://www.jiomart.com/products/?q=${q}`],
]
const WEIGHT = /\d\s*(g|gm|gms|gram|grams|kg|ml|l|ltr|litre|liter)\b/i
const FOOD = /\b(milk|cheese|paneer|butter|ghee|curd|dahi|yogh?urt|atta|rice|dal|oil|salt|sugar|tea|coffee|biscuits?|cookies|noodles|maggi|masala|chips|namkeen|chocolate|juice|jam|honey|ketchup|sauce|oats|cornflakes|bread|eggs?|soap|shampoo|toothpaste|detergent|diapers?)\b/i
const TOOL = /\b(cooker|maker|machine|kettle|mug|cup|flask|bottle|container|dispenser|frother|heater|grinder|table)\b/i          // a rice cooker isn't rice

/** Food and daily needs: sold by weight, and either named like it or sold by a shop that delivers groceries. */
export const daily = (query: string, titles: string[], local: boolean) => !TOOL.test(query) && (FOOD.test(query) || (local && [query, ...titles].some(t => WEIGHT.test(t))))

/** Shops' own searches trip over counts: "20 Cubes" becomes "Cubes", and "pack of 6" or "10 pcs" goes. The weight stays. */
export const plain = (q: string) => q.replace(/\b(pack|set|box) of \d+\b|\b\d+\s*(pcs?|pieces?|nos?|units?|count|packs?)\b/gi, ' ')
  .replace(/\b\d+\s*(?=(cubes?|slices?|sachets?|eggs?|bars?|rolls?|tablets?|bags?|tea bags?)\b)/gi, '').replace(/[()|,]+/g, ' ').replace(/\s+/g, ' ').trim()

export default function Also({ query, size }: { query: string; size: string }) {
  const name = plain(query) || query, words = size && !WEIGHT.test(name) ? `${name} ${size}` : name, q = encodeURIComponent(words)
  return (
    <section className="also" aria-label="Other grocery shops">
      <h3>Also check these shops yourself</h3>
      <p>Google often leaves out their prices, so one of them may be cheaper. Each button searches for “{words}” in that shop. If a shop shows nothing, choose your city there and press the button again.</p>
      <div>{SHOPS.map(([name, to]) => <a key={name} className="b" href={to(q)} target="_blank" rel="noopener noreferrer">{name}</a>)}</div>
    </section>)
}
