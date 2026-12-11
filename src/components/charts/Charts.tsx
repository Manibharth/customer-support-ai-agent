import { useMemo } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useUIStore } from '../../stores/ui'

// Semantic colours (status/priority/sentiment) stay fixed; brand colours come from the active palette.
const PRIORITY_COLORS: Record<string, string> = { low: '#94a3b8', medium: '#0ea5e9', high: '#f59e0b', urgent: '#ef4444' }
const SENTIMENT_COLORS: Record<string, string> = { positive: '#10b981', neutral: '#94a3b8', negative: '#ef4444' }

function cssVar(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
}

/** Reads the active palette's colours (re-computed when the theme or brand palette changes). */
function useChartColors() {
  const dark = useUIStore((s) => s.theme === 'dark')
  const brand = useUIStore((s) => s.brand)
  return useMemo(() => {
    const v = (n: string, f: string) => cssVar(`--color-${n}`, f)
    const series = [v('indigo-600', '#7457FF'), dark ? v('navy-300', '#97a9d1') : v('navy-600', '#475569'), '#10b981', '#f59e0b', '#0ea5e9', '#ef4444', v('slate-400', '#94a3b8')]
    return {
      series,
      grid: dark ? v('navy-800', '#1b2548') : v('slate-200', '#e2e8f0'),
      tick: { fill: dark ? v('slate-400', '#97a9d1') : v('slate-500', '#64748b'), fontSize: 11 },
      tooltip: {
        contentStyle: { background: dark ? v('navy-900', '#121a36') : '#fff', border: `1px solid ${dark ? v('navy-700', '#273461') : v('slate-200', '#e2e8f0')}`, borderRadius: 10, fontSize: 12 },
        labelStyle: { color: dark ? v('slate-100', '#e2e8f0') : v('slate-900', '#0f172a'), fontWeight: 600 },
      },
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dark, brand])
}

export function VolumeChart({ data, keys = ['conversations', 'tickets', 'escalations'] }: { data: Record<string, unknown>[]; keys?: string[] }) {
  const a = useChartColors()
  return (
    <ResponsiveContainer width="100%" height={280}>
      <AreaChart data={data} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
        <defs>
          {keys.map((k, i) => (
            <linearGradient key={k} id={`g-${k}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={a.series[i]} stopOpacity={0.35} />
              <stop offset="100%" stopColor={a.series[i]} stopOpacity={0} />
            </linearGradient>
          ))}
        </defs>
        <CartesianGrid stroke={a.grid} vertical={false} />
        <XAxis dataKey="date" tick={a.tick} tickFormatter={(d: string) => d.slice(5)} axisLine={false} tickLine={false} minTickGap={16} />
        <YAxis allowDecimals={false} tick={a.tick} axisLine={false} tickLine={false} />
        <Tooltip {...a.tooltip} />
        <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
        {keys.map((k, i) => <Area key={k} type="monotone" dataKey={k} stroke={a.series[i]} strokeWidth={2} fill={`url(#g-${k})`} />)}
      </AreaChart>
    </ResponsiveContainer>
  )
}

export function SimpleBar({ data, x, y, colorBy, height = 240, layout = 'horizontal' }: { data: Record<string, unknown>[]; x: string; y: string; colorBy?: 'priority' | 'sentiment'; height?: number; layout?: 'horizontal' | 'vertical' }) {
  const a = useChartColors()
  const color = (d: Record<string, unknown>, i: number) =>
    colorBy === 'priority' ? PRIORITY_COLORS[String(d[x])] ?? a.series[i % a.series.length] : colorBy === 'sentiment' ? SENTIMENT_COLORS[String(d[x])] ?? a.series[i] : a.series[i % a.series.length]
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout={layout} margin={{ top: 10, right: 12, left: layout === 'vertical' ? 24 : -16, bottom: 0 }}>
        <CartesianGrid stroke={a.grid} horizontal={layout === 'horizontal'} vertical={layout === 'vertical'} />
        {layout === 'horizontal' ? (
          <>
            <XAxis dataKey={x} tick={a.tick} axisLine={false} tickLine={false} />
            <YAxis allowDecimals={false} tick={a.tick} axisLine={false} tickLine={false} />
          </>
        ) : (
          <>
            <XAxis type="number" allowDecimals={false} tick={a.tick} axisLine={false} tickLine={false} />
            <YAxis type="category" dataKey={x} tick={a.tick} axisLine={false} tickLine={false} width={90} />
          </>
        )}
        <Tooltip {...a.tooltip} cursor={{ fill: 'rgba(99,102,241,0.08)' }} />
        <Bar dataKey={y} radius={layout === 'horizontal' ? [6, 6, 0, 0] : [0, 6, 6, 0]} maxBarSize={42}>
          {data.map((d, i) => <Cell key={i} fill={color(d, i)} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

export function Donut({ data, nameKey, valueKey, colorBy }: { data: Record<string, unknown>[]; nameKey: string; valueKey: string; colorBy?: 'priority' | 'sentiment' }) {
  const a = useChartColors()
  const total = data.reduce((s, d) => s + Number(d[valueKey] ?? 0), 0)
  if (!total) return <p className="flex h-[220px] items-center justify-center text-sm text-slate-500">No data in this period</p>
  return (
    <ResponsiveContainer width="100%" height={220}>
      <PieChart>
        <Pie data={data} dataKey={valueKey} nameKey={nameKey} innerRadius={55} outerRadius={85} paddingAngle={2} stroke="none">
          {data.map((d, i) => (
            <Cell key={i} fill={colorBy === 'priority' ? PRIORITY_COLORS[String(d[nameKey])] : colorBy === 'sentiment' ? SENTIMENT_COLORS[String(d[nameKey])] : a.series[i % a.series.length]} />
          ))}
        </Pie>
        <Tooltip {...a.tooltip} />
        <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
      </PieChart>
    </ResponsiveContainer>
  )
}
