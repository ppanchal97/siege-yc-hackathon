import { LayoutDashboard, FileBarChart, Settings, User, Shield } from 'lucide-react'

const NAV_ITEMS = [
  { icon: LayoutDashboard, label: 'Dashboard', active: true },
  { icon: FileBarChart, label: 'Reports' },
  { icon: Settings, label: 'Settings' },
]

export function Sidebar() {
  return (
    <div className="h-full w-14 bg-[var(--color-surface)] border-r border-[var(--color-border)] flex flex-col items-center py-4 shrink-0">
      {/* Logo */}
      <div className="w-8 h-8 rounded-lg bg-[var(--color-accent)] flex items-center justify-center mb-6">
        <Shield size={16} className="text-white" />
      </div>

      {/* Nav items */}
      <div className="flex flex-col items-center gap-1 flex-1">
        {NAV_ITEMS.map(({ icon: Icon, label, active }) => (
          <button
            key={label}
            title={label}
            className={`w-10 h-10 rounded-lg flex items-center justify-center transition-colors
              ${active
                ? 'bg-[var(--color-accent-dim)] text-[var(--color-accent)]'
                : 'text-[var(--color-text-dim)] hover:text-[var(--color-text)] hover:bg-[var(--color-surface-2)]'
              }`}
          >
            <Icon size={18} />
          </button>
        ))}
      </div>

      {/* User avatar at bottom */}
      <button
        title="Account"
        className="w-10 h-10 rounded-lg flex items-center justify-center text-[var(--color-text-dim)]
          hover:text-[var(--color-text)] hover:bg-[var(--color-surface-2)] transition-colors"
      >
        <User size={18} />
      </button>
    </div>
  )
}
