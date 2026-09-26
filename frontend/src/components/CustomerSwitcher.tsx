import { Check, ChevronsUpDown, UserPlus, UserRound } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { money, totalBalance } from '../format'
import type { Customer } from '../types'
import { Avatar } from './ui'

interface Props {
  customers: Customer[]
  selected: Customer | null
  onSelect: (customerId: string) => void
  onNew: () => void
}

export function CustomerSwitcher({ customers, selected, onSelect, onNew }: Props) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onPointer = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <div className="switcher" ref={root}>
      <button
        type="button"
        id="customer-picker"
        className="switcher-button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {selected ? (
          <Avatar name={selected.name} size="sm" />
        ) : (
          <span className="avatar avatar-sm avatar-blank">
            <UserRound size={15} aria-hidden />
          </span>
        )}
        <span className="switcher-text">
          <span className="switcher-label">Acting as</span>
          <span className="switcher-name">{selected ? selected.name : 'No customer yet'}</span>
        </span>
        <ChevronsUpDown size={16} className="switcher-chevron" aria-hidden />
      </button>

      {open && (
        <div className="menu" role="menu">
          {customers.length > 0 && <p className="menu-label">Switch customer</p>}
          {customers.map((c) => {
            const current = c.customer_id === selected?.customer_id
            return (
              <button
                key={c.customer_id}
                type="button"
                role="menuitemradio"
                aria-checked={current}
                className="menu-item"
                onClick={() => {
                  onSelect(c.customer_id)
                  setOpen(false)
                }}
              >
                <Avatar name={c.name} size="sm" />
                <span className="menu-text">
                  <span>{c.name}</span>
                  <small>
                    {c.customer_id} · {money(totalBalance(c))}
                  </small>
                </span>
                {current && <Check size={16} className="menu-check" aria-hidden />}
              </button>
            )
          })}
          <button
            type="button"
            role="menuitem"
            className="menu-item menu-new"
            onClick={() => {
              setOpen(false)
              onNew()
            }}
          >
            <span className="avatar avatar-sm avatar-blank">
              <UserPlus size={15} aria-hidden />
            </span>
            <span className="menu-text">
              <span>New customer</span>
            </span>
          </button>
        </div>
      )}
    </div>
  )
}
