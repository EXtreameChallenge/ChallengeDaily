import { useState, useEffect, useCallback } from 'react'
import { getAnomalies, type AnomalyItem, type AnomalySeverity } from '../api/client'
import { AlertTriangle, AlertCircle, Info, X, RefreshCw } from 'lucide-react'
import { safeString } from '../utils/helpers'

const SEVERITY_CONFIG: Record<AnomalySeverity, {
  icon: typeof AlertCircle
  color: string
  bg: string
  border: string
  label: string
}> = {
  high: {
    icon: AlertCircle,
    color: 'text-red-400',
    bg: 'bg-red-500/10',
    border: 'border-red-500/20',
    label: '严重',
  },
  medium: {
    icon: AlertTriangle,
    color: 'text-amber-400',
    bg: 'bg-amber-500/10',
    border: 'border-amber-500/20',
    label: '警告',
  },
  low: {
    icon: Info,
    color: 'text-blue-400',
    bg: 'bg-blue-500/10',
    border: 'border-blue-500/20',
    label: '提示',
  },
}

type FetchState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'empty' }
  | { status: 'data'; anomalies: AnomalyItem[] }

export default function AnomalyAlert() {
  const [state, setState] = useState<FetchState>({ status: 'loading' })
  const [dismissed, setDismissed] = useState<Set<string>>(new Set())

  const fetchData = useCallback(async () => {
    try {
      const result = await getAnomalies(7)
      const list = Array.isArray(result.anomalies) ? result.anomalies : []
      setState(list.length === 0 ? { status: 'empty' } : { status: 'data', anomalies: list })
    } catch (err) {
      setState({ status: 'error', message: err instanceof Error ? err.message : '异常提醒加载失败' })
    }
  }, [])

  useEffect(() => {
    fetchData()
    const interval = setInterval(() => {
      if (!document.hidden) fetchData()
    }, 180000) // 3 分钟刷新
    return () => clearInterval(interval)
  }, [fetchData])

  const dismiss = (type: string) => {
    setDismissed(prev => new Set([...prev, type]))
  }

  if (state.status === 'loading') return null

  if (state.status === 'error') {
    return (
      <div className="flex items-center justify-between gap-3 p-3 rounded-2xl border border-cd-border bg-cd-card">
        <p className="text-xs text-cd-text-tertiary">异常提醒：{state.message}</p>
        <button onClick={fetchData} className="shrink-0 p-1 rounded-lg hover:bg-cd-bg-secondary text-cd-text-tertiary transition" title="重试">
          <RefreshCw size={13} />
        </button>
      </div>
    )
  }

  if (state.status === 'empty') {
    return (
      <div className="p-3 rounded-2xl border border-cd-border bg-cd-card">
        <p className="text-xs text-cd-text-tertiary">近期未检测到明显的行为异常。</p>
      </div>
    )
  }

  const visibleAnomalies = state.anomalies.filter(a => !dismissed.has(a.type))
  if (visibleAnomalies.length === 0) return null

  return (
    <div className="space-y-2">
      {visibleAnomalies.map((anomaly, i) => {
        const config = SEVERITY_CONFIG[anomaly.severity] || SEVERITY_CONFIG.low
        const Icon = config.icon
        return (
          <div key={`${anomaly.type}-${i}`}
            className={`flex items-start gap-3 p-3 rounded-2xl border ${config.bg} ${config.border}`}>
            <Icon size={18} className={`shrink-0 mt-0.5 ${config.color}`} />
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 mb-0.5">
                <span className="text-sm font-medium text-cd-text">{safeString(anomaly.title)}</span>
                <span className={`text-[10px] px-1.5 py-0.5 rounded-lg ${config.bg} ${config.color} font-medium`}>
                  {config.label}
                </span>
              </div>
              <p className="text-xs text-cd-text-secondary mb-1">{safeString(anomaly.detail)}</p>
              <p className="text-xs text-cd-text-tertiary">
                <span className="text-cd-green">建议</span> · {safeString(anomaly.suggestion)}
              </p>
            </div>
            <button
              onClick={() => dismiss(anomaly.type)}
              className="shrink-0 p-1 rounded-lg hover:bg-cd-bg-secondary text-cd-text-tertiary transition"
              title="忽略"
            >
              <X size={14} />
            </button>
          </div>
        )
      })}
    </div>
  )
}
