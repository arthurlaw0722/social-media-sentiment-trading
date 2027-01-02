export const DASHBOARD_MODES = ['Historical Research','Live Telemetry'] as const
export type DashboardMode = typeof DASHBOARD_MODES[number]
export const DEFAULT_DASHBOARD_MODE:DashboardMode = 'Historical Research'
export type DisplaySource = 'archive' | 'private' | 'public' | 'unavailable'

// A visible mode must never silently borrow metrics from a different dataset.
export function displaySource(mode:DashboardMode, privateReady:boolean, publicReady:boolean):DisplaySource {
  if (mode === 'Historical Research') return 'archive'
  if (privateReady) return 'private'
  if (publicReady) return 'public'
  return 'unavailable'
}
