import type { Customer } from './types'

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const dayTime = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})

// The API sends microseconds; trim to milliseconds so every browser parses it.
const parse = (iso: string) => new Date(iso.replace(/(\.\d{3})\d+/, '$1'))

export const money = (value: string | number) => usd.format(Number(value))
export const when = (iso: string) => dayTime.format(parse(iso))
export const shortId = (id: string) => id.slice(0, 8)
export const label = (value: string) =>
  value.charAt(0).toUpperCase() + value.slice(1).toLowerCase().replaceAll('_', ' ')

export function secondsBetween(from: string | null, to: string | null): number | null {
  if (!from || !to) return null
  return (parse(to).getTime() - parse(from).getTime()) / 1000
}

export function newSessionId() {
  return `sess_${crypto.randomUUID().slice(0, 8)}`
}

export function initials(name: string) {
  const words = name.trim().split(/\s+/).filter(Boolean)
  const letters = words.length > 1 ? words[0][0] + words[words.length - 1][0] : name.slice(0, 2)
  return letters.toUpperCase()
}

/** A stable hue per name, so a customer keeps their avatar colour everywhere. */
export function hue(name: string) {
  let hash = 0
  for (const char of name) hash = (hash * 31 + char.charCodeAt(0)) % 360
  return hash
}

export const firstName = (name: string) => name.trim().split(/\s+/)[0] ?? name

export const totalBalance = (customer: Customer) =>
  customer.accounts.reduce((sum, account) => sum + Number(account.balance), 0)
