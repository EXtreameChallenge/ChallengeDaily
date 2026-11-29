import { createContext, useContext, useState, useCallback, useEffect, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { executeRelayAction, type RelayActionType } from '../../api/client'

// 允许前端跳转的合法路由白名单（navigate 动作校验，防止跳到未知/外部路径）
const LEGAL_ROUTES = new Set([
  '/', '/timeline', '/report', '/focus', '/week-plan', '/todos', '/diary',
  '/heatmap', '/calendar', '/apps', '/app-tags', '/history', '/agent', '/settings',
  '/profile', '/achievements', '/countdowns', '/ai-chat', '/dashboard', '/ai-coach',
  '/study-room', '/rules-engine', '/goals', '/export', '/habits', '/health',
  '/inspiration', '/daily-cards', '/memory', '/clipboard', '/toolbox',
  '/keyboard-heatmap', '/tools-hub', '/enterprise-hub', '/xiaohei-hub',
])
// 屏蔽动作匹配到的进程预览项
export interface BlockMatch {
  name: string
  pid?: number | string
}
// 休息会话（take_break）
export interface BreakSession {
  duration_min: number
  session_id?: string
}
// 单个接力动作的运行时状态（执行结果 / 不支持原因 / 失败提示 / 待确认 / 洞察 / 休息会话）
export interface ActionRuntime {
  status: 'pending' | 'ok' | 'unsupported' | 'error' | 'confirm'
  message: string
  insight?: Record<string, unknown>
  matches?: BlockMatch[]
  breakSession?: BreakSession
}
/**
 * 接力链引擎（Relay Engine）
 *
 * 设计理念：上一个功能的结束，自然引导到下一个功能的开始
 * - 监听系统事件（活动变化、番茄钟完成、待办完成等）
 * - 匹配接力链规则，生成推荐卡片
 * - 用户点击行动按钮后自动执行，形成闭环
 *
 * 科学依据：
 * - 执行意图（Implementation Intentions）："如果X发生，就做Y"比"我要做Y"执行率高2-3倍
 * - 决策疲劳：系统推荐下一步，减少用户"该干什么"的决策消耗
 * - 习惯回路：提示（接力卡片）→ 行为（点击行动）→ 奖赏（完成反馈）
 */
// 接力链触发事件类型
export type RelayEventType =
  | 'pomodoro_completed'      // 番茄钟完成
  | 'pomodoro_distraction'    // 番茄钟期间分心
  | 'todo_completed'           // 待办完成
  | 'report_generated'         // 日报生成
  | 'anomaly_detected'         // 异常数据检测
  | 'morning_brief'            // 早晨晨报
  | 'evening_review'           // 晚间复盘
  | 'habit_at_risk'            // 习惯即将中断
  | 'meeting_ended'            // 会议结束
  | 'low_energy'               // 低能量时段
// 接力行动
export interface RelayAction {
  type: RelayActionType
  label: string
  data?: Record<string, unknown>
  primary?: boolean
}
// 接力卡片
export interface RelayCard {
  id: string
  event: RelayEventType
  title: string
  message: string
  icon?: string
  actions: RelayAction[]
  dismissible: boolean
  createdAt: number
  expiresAt?: number
  // 各动作的执行状态（按 actions 下标索引）
  actionRuntimes?: Record<number, ActionRuntime>
}
// 接力链规则
export interface RelayRule {
  id: string
  event: RelayEventType
  condition?: (data: Record<string, unknown>) => boolean
  generateCard: (data: Record<string, unknown>) => Omit<RelayCard, 'id' | 'event' | 'createdAt'>
}
// 引擎上下文
interface RelayEngineContextType {
  cards: RelayCard[]
  triggerEvent: (event: RelayEventType, data?: Record<string, unknown>) => void
  dismissCard: (id: string) => void
  executeAction: (cardId: string, actionIndex: number) => Promise<void>
  confirmBlockAction: (cardId: string, actionIndex: number, confirm: boolean) => Promise<void>
  registerRule: (rule: RelayRule) => void
}
const RelayEngineContext = createContext<RelayEngineContextType | null>(null)
export function useRelayEngine() {
  const ctx = useContext(RelayEngineContext)
  if (!ctx) throw new Error('useRelayEngine must be used within RelayEngineProvider')
  return ctx
}
// 内置接力链规则
// SSE 事件数据为 Record<string, unknown>，取值前做归一化，避免 unknown 参与比较/赋值
const numVal = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) ? v : Number(v) || 0)
const strVal = (v: unknown): string => (typeof v === 'string' ? v : '')
const BUILTIN_RULES: RelayRule[] = [
  // 规则1：番茄钟完成 → 休息或继续
  {
    id: 'pomodoro-complete-break',
    event: 'pomodoro_completed',
    generateCard: (data) => ({
      title: '🍅 专注完成！',
      message: `完成了 ${data.durationMin || 25} 分钟专注。休息一下，还是继续下一个？`,
      icon: '🍅',
      actions: [
        { type: 'take_break', label: '☕ 休息5分钟', primary: true },
        { type: 'start_pomodoro', label: '▶ 继续专注' },
      ],
      dismissible: true,
      expiresAt: Date.now() + 5 * 60 * 1000,
    }),
  },
  // 规则2：番茄钟分心 → 屏蔽干扰
  {
    id: 'pomodoro-distraction-shield',
    event: 'pomodoro_distraction',
    condition: (data) => numVal(data.switchCount) >= 2,
    generateCard: (data) => ({
      title: '🤖 分心提醒',
      message: `你刚切到 ${data.appName || '干扰应用'} ${data.switchCount || 2} 次了。要帮你屏蔽一会儿吗？`,
      icon: '🤖',
      actions: [
        { type: 'block_app', label: '🛡️ 屏蔽5分钟', primary: true, data: { app: data.appName, duration: 5 } },
        { type: 'navigate', label: '我在处理工作' },
      ],
      dismissible: true,
      expiresAt: Date.now() + 2 * 60 * 1000,
    }),
  },
  // 规则3：待办完成 → 下一个任务
  {
    id: 'todo-complete-next',
    event: 'todo_completed',
    generateCard: (data) => ({
      title: '✅ 任务完成！',
      message: `"${data.todoTitle || '任务'}" 完成了。接下来做什么？`,
      icon: '✅',
      actions: data.nextTodo
        ? [
            { type: 'start_pomodoro', label: `▶ 开始：${data.nextTodoTitle || '下一个任务'}`, primary: true, data: { todoId: data.nextTodoId } },
            { type: 'navigate', label: '查看所有待办' },
          ]
        : [
            { type: 'navigate', label: '📋 查看待办列表', primary: true },
            { type: 'write_diary', label: '📝 记录一下' },
          ],
      dismissible: true,
      expiresAt: Date.now() + 3 * 60 * 1000,
    }),
  },
  // 规则4：日报异常 → 改进建议
  {
    id: 'report-anomaly-action',
    event: 'anomaly_detected',
    generateCard: (data) => ({
      title: '📊 发现一个模式',
      message: strVal(data.message) || '你的数据中有一个值得注意的模式。要看看怎么改进吗？',
      icon: '📊',
      actions: [
        { type: 'show_insight', label: '🔍 查看详情', primary: true },
        { type: 'create_goal', label: '🎯 设为改进目标' },
      ],
      dismissible: true,
    }),
  },
  // 规则5：低能量时段 → 轻量任务建议
  {
    id: 'low-energy-light-task',
    event: 'low_energy',
    generateCard: () => ({
      title: '☀️ 下午低谷期',
      message: '下午2-3点是注意力自然低谷期。建议切换到轻量任务，或者站起来走走。',
      icon: '☀️',
      actions: [
        { type: 'take_break', label: '🚶 走动5分钟', primary: true },
        { type: 'navigate', label: '📋 切换到轻量任务' },
      ],
      dismissible: true,
      expiresAt: Date.now() + 30 * 60 * 1000,
    }),
  },
  // 规则6：会议结束 → 记录决策
  {
    id: 'meeting-ended-notes',
    event: 'meeting_ended',
    generateCard: () => ({
      title: '📝 会议结束',
      message: '花2分钟记录一下关键决策和待办事项？',
      icon: '📝',
      actions: [
        { type: 'navigate', label: '✍️ 记录笔记', primary: true },
        { type: 'create_todo', label: '➕ 创建待办' },
      ],
      dismissible: true,
      expiresAt: Date.now() + 10 * 60 * 1000,
    }),
  },
]
// 卡片 id 自增序号（避免随机数；同事件同规则下保持唯一）
let cardSeq = 0
export function RelayEngineProvider({ children }: { children: ReactNode }) {
  const [cards, setCards] = useState<RelayCard[]>([])
  const [rules, setRules] = useState<RelayRule[]>(BUILTIN_RULES)
  const navigate = useNavigate()
  // 清理过期卡片
  useEffect(() => {
    const interval = setInterval(() => {
      const now = Date.now()
      setCards(prev => prev.filter(c => !c.expiresAt || c.expiresAt > now))
    }, 30000)
    return () => clearInterval(interval)
  }, [])
  const triggerEvent = useCallback((event: RelayEventType, data: Record<string, unknown> = {}) => {
    const matchingRules = rules.filter(r => {
      if (r.event !== event) return false
      if (r.condition && !r.condition(data)) return false
      return true
    })
    const newCards: RelayCard[] = matchingRules.map(rule => {
      const cardData = rule.generateCard(data)
      cardSeq += 1
      return {
        ...cardData,
        id: `${rule.id}-${Date.now()}-${cardSeq}`,
        event,
        createdAt: Date.now(),
      }
    })
    if (newCards.length > 0) {
      setCards(prev => [...prev, ...newCards])
    }
  }, [rules])
  const dismissCard = useCallback((id: string) => {
    setCards(prev => prev.filter(c => c.id !== id))
  }, [])
  const patchRuntime = useCallback((cardId: string, actionIndex: number, rt: ActionRuntime) => {
    setCards(prev => prev.map(c => {
      if (c.id !== cardId) return c
      const runtimes = { ...(c.actionRuntimes || {}), [actionIndex]: rt }
      return { ...c, actionRuntimes: runtimes }
    }))
  }, [])
  // 按动作类型分发后端返回结果（契约 C：navigate / show_insight / take_break / block_app）
  const applyResult = useCallback((
    cardId: string,
    actionIndex: number,
    action: RelayAction,
    res: { supported: boolean; status?: string; result?: Record<string, unknown> | null; reason?: string },
  ) => {
    if (!res.supported) {
      patchRuntime(cardId, actionIndex, { status: 'unsupported', message: res.reason || '该动作后端暂不支持执行' })
      return
    }
    const result = (res.result && typeof res.result === 'object') ? res.result : {}
    switch (action.type) {
      case 'navigate': {
        const route = typeof result.route === 'string' && result.route
          ? result.route
          : typeof action.data?.route === 'string' ? action.data.route : ''
        if (route && LEGAL_ROUTES.has(route)) {
          navigate(route)
          patchRuntime(cardId, actionIndex, { status: 'ok', message: `已跳转到 ${route}` })
        } else {
          patchRuntime(cardId, actionIndex, { status: 'error', message: `非法路由：${route || '空'}` })
        }
        break
      }
      case 'show_insight': {
        const payload = (result.payload && typeof result.payload === 'object') ? result.payload : result
        patchRuntime(cardId, actionIndex, {
          status: 'ok',
          message: '已展示洞察',
          insight: payload as Record<string, unknown>,
        })
        break
      }
      case 'take_break': {
        const rawMin = Number(result.duration_min)
        const dur = Number.isFinite(rawMin) && rawMin > 0 ? rawMin : 5
        patchRuntime(cardId, actionIndex, {
          status: 'ok',
          message: `开始休息 ${dur} 分钟`,
          breakSession: {
            duration_min: dur,
            session_id: result.session_id ? String(result.session_id) : undefined,
          },
        })
        break
      }
      case 'block_app': {
        const rawMatches = Array.isArray(result.matches) ? result.matches : []
        const matches: BlockMatch[] = rawMatches.map((m) => (
          typeof m === 'string'
            ? { name: m }
            : { name: String((m as Record<string, unknown>)?.name || (m as Record<string, unknown>)?.app || '未命名进程'), pid: (m as Record<string, unknown>)?.pid as BlockMatch['pid'] }
        ))
        if (matches.length > 0) {
          patchRuntime(cardId, actionIndex, { status: 'confirm', message: '请确认要屏蔽的应用', matches })
        } else {
          patchRuntime(cardId, actionIndex, {
            status: 'ok',
            message: typeof result.message === 'string' ? result.message : '未匹配到可屏蔽进程',
          })
        }
        break
      }
      default:
        patchRuntime(cardId, actionIndex, {
          status: 'ok',
          message: typeof result.message === 'string' ? result.message : '已执行',
        })
    }
  }, [navigate, patchRuntime])
  // 执行接力动作：调用后端动作端点（POST /api/relay/actions）。
  // 后端返回 supported:false 时如实展示原因；网络/HTTP 失败时给出明确错误提示，
  // 不弹假成功、不静默关闭卡片。
  const executeAction = useCallback(async (cardId: string, actionIndex: number) => {
    const card = cards.find(c => c.id === cardId)
    const action = card?.actions[actionIndex]
    if (!card || !action) return
    patchRuntime(cardId, actionIndex, { status: 'pending', message: '正在执行…' })
    try {
      const res = await executeRelayAction(action.type, action.data)
      applyResult(cardId, actionIndex, action, res)
    } catch (err) {
      patchRuntime(cardId, actionIndex, {
        status: 'error',
        message: err instanceof Error ? err.message : '动作执行失败，请稍后重试',
      })
    }
  }, [cards, applyResult, patchRuntime])
  // block_app 两阶段：取消 → 如实标记未执行；确认 → 带 confirm:true 再调一次
  const confirmBlockAction = useCallback(async (cardId: string, actionIndex: number, confirm: boolean) => {
    const card = cards.find(c => c.id === cardId)
    const action = card?.actions[actionIndex]
    if (!card || !action) return
    if (!confirm) {
      patchRuntime(cardId, actionIndex, { status: 'unsupported', message: '已取消屏蔽' })
      return
    }
    patchRuntime(cardId, actionIndex, { status: 'pending', message: '正在屏蔽…' })
    try {
      const res = await executeRelayAction(action.type, action.data, true)
      applyResult(cardId, actionIndex, action, res)
    } catch (err) {
      patchRuntime(cardId, actionIndex, {
        status: 'error',
        message: err instanceof Error ? err.message : '屏蔽动作执行失败，请稍后重试',
      })
    }
  }, [cards, applyResult, patchRuntime])
  const registerRule = useCallback((rule: RelayRule) => {
    setRules(prev => [...prev, rule])
  }, [])
  return (
    <RelayEngineContext.Provider value={{
      cards,
      triggerEvent,
      dismissCard,
      executeAction,
      confirmBlockAction,
      registerRule,
    }}>
      {children}
    </RelayEngineContext.Provider>
  )
}
