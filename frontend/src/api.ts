export interface Config {
  ai: boolean; chat: boolean; uploads: boolean; needs_code: boolean
  search: boolean; searches_left: number; countries: { code: string; name: string }[]
}

/** From our own product list, before any shop is asked. */
export interface Hit { name: string; kind: string; by: 'words' | 'meaning' | 'both'; score: number }
export interface Hits { query: string; size: string; items: Hit[]; direct: boolean; meaning: boolean }

export type Key = 'name' | 'size' | 'mrp' | 'tag'
/** What was read on a photo. Marks are places in percent of the photo. */
export interface Scan { name: string; size: string; mrp: string | null; tag: string | null; marks: Partial<Record<Key, { left: number; top: number; width: number; height: number }>>; example?: boolean }

export interface Unit { price: string; per: string }
export interface Item { title: string; shop: string; price: string; more: boolean; shops: number; top: string | null; size: string; unit: Unit | null; image: string; link: string; token: string; fits: boolean; why: string }
export interface Found { query: string; country: string; currency: string; items: Item[]; best: number | null; example: boolean }
/** A claimed discount next to what the other shops ask today. */
export interface Deal { others: number; same: number; usual: string; below: number }
export interface Store { shop: string; title: string; price: string; delivery: string | null; total: string; size: string; known: boolean; unit: Unit | null; link: string; token: string; warnings: string[]; counts: boolean; site: string; big: boolean; low: boolean; was: string | null; off: number; city: string; spec: string; deal: Deal | null }
export interface Option { size: string; stores: Store[]; winner: number | null; message: string }
export interface Stores { title: string; currency: string; stores: Store[]; winner: number | null; by_unit: boolean; small: number | null; saving: string | null; message: string; versions: string; options: Option[]; chosen: number | null; more: string[] }

/** A code that worked is remembered in this browser only. */
export const oldCode = () => { try { return localStorage.getItem('code') ?? '' } catch { return '' } }
export const keepCode = (v: string) => { try { if (v) localStorage.setItem('code', v) } catch { /* private window */ } }

/** The owner's link shows only in a browser where the owner has signed in once. */
export const isOwner = () => { try { return localStorage.getItem('owner') === '1' } catch { return false } }
export const markOwner = () => { try { localStorage.setItem('owner', '1') } catch { /* private window */ } }

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let r: Response
  try { r = await fetch(path, init) } catch { throw new Error("The app can't be reached. Check your connection and try again.") }
  const data = await r.json().catch(() => null)
  if (!r.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : 'Something went wrong. Please try again.')
  return data
}
export const send = <T,>(path: string, body: unknown, headers: Record<string, string> = {}) =>
  api<T>(path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) })

export function money(v: string | number | null, currency: string): string {
  if (v === null) return '?'
  const n = Number(v), digits = Number.isInteger(n) ? 0 : 2
  try {
    return new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', { style: 'currency', currency, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n)
  } catch { return `${currency} ${n.toFixed(digits)}` }
}
