import { useRelayEngine, type RelayCard, type ActionRuntime } from './RelayEngine'
import { X, ChevronRight, Loader2, CheckCircle2, Ban, AlertCircle } from 'lucide-react'

/**
 * 接力卡片 UI 组件
 *
 * 设计理念：轻量、非阻塞、行动导向
 * - 从右侧滑入，不打断当前工作
 * - 标题+简短说明+1-3个行动按钮
 * - 主按钮高亮，用户一眼知道"推荐做什么"
 * - 可关闭，不强制
 *
 * 动作执行结果来自后端动作端点：
 * - 成功：展示执行结果；不支持：展示后端给出的原因；失败：展示错误提示。
 */

const RUNTIME_META: Record<ActionRuntime['status'], { icon: typeof CheckCircle2; cls: string } | null> = {
  pending: { icon: Loader2, cls: 'text-cd-text-tertiary' },
  ok: { icon: CheckCircle2, cls: 'text-cd-green' },
  unsupported: { icon: Ban, cls: 'text-amber-400' },
  error: { icon: AlertCircle, cls: 'text-red-400' },
}

export function RelayCardView({ card }: { card: RelayCard }) {
  const { dismissCard, executeAction } = useRelayEngine()

  return (
    <div className="bg-cd-card border border-cd-green/30 rounded-2xl shadow-lg shadow-cd-green/5 overflow-hidden animate-slide-in-right">
      {/* 顶部色条 */}
      <div className="h-1 bg-gradient-to-r from-cd-green to-cd-purple" />

      <div className="p-4">
        {/* 标题行 */}
        <div className="flex items-start justify-between gap-2 mb-2">
          <div className="flex items-center gap-2">
            {card.icon && <span className="text-lg">{card.icon}</span>}
            <h4 className="text-sm font-semibold text-cd-text">{card.title}</h4>
          </div>
          {card.dismissible && (
            <button
              onClick={() => dismissCard(card.id)}
              className="p-1 rounded-lg hover:bg-cd-hover transition shrink-0"
              title="关闭"
            >
              <X size={14} className="text-cd-text-tertiary" />
            </button>
          )}
        </div>

        {/* 说明文字 */}
        <p className="text-sm text-cd-text-secondary mb-4 leading-relaxed">
          {card.message}
        </p>

        {/* 行动按钮：点击后由后端动作端点执行，状态按后端响应如实展示 */}
        <div className="flex flex-wrap gap-2">
          {card.actions.map((action, idx) => {
            const rt = card.actionRuntimes?.[idx]
            const pending = rt?.status === 'pending'
            const meta = rt ? RUNTIME_META[rt.status] : null
            const Icon = meta?.icon
            return (
              <button
                key={idx}
                onClick={() => executeAction(card.id, idx)}
                disabled={pending}
                className={`flex items-center gap-1 px-3 py-1.5 rounded-2xl text-xs font-medium transition ${
                  action.primary
                    ? 'bg-cd-green text-white hover:opacity-90'
                    : 'border border-cd-border text-cd-text-secondary hover:bg-cd-hover hover:text-cd-text'
                } ${pending ? 'opacity-60 cursor-wait' : ''}`}
              >
                {Icon && <Icon size={12} className={meta?.cls} />}
                {action.label}
                {action.primary && !rt && <ChevronRight size={12} />}
              </button>
            )
          })}
        </div>

        {/* 最近一次动作的执行结果 / 原因 / 错误 */}
        {card.actionRuntimes && Object.values(card.actionRuntimes).length > 0 && (
          <div className="mt-2 space-y-1">
            {Object.entries(card.actionRuntimes).map(([idx, rt]) => {
              const meta = RUNTIME_META[rt.status]
              const Icon = meta?.icon
              return (
                <p key={idx} className={`text-xs flex items-center gap-1 ${meta?.cls || 'text-cd-text-tertiary'}`}>
                  {Icon && <Icon size={11} className={pendingCls(rt.status)} />}
                  {rt.message}
                </p>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

function pendingCls(status: ActionRuntime['status']): string {
  return status === 'pending' ? 'animate-spin' : ''
}

/**
 * 接力卡片容器
 * 固定在右下角，堆叠显示当前活跃的接力卡片
 */
export function RelayCardContainer() {
  const { cards } = useRelayEngine()

  if (cards.length === 0) return null

  return (
    <div className="fixed bottom-20 right-4 z-30 flex flex-col gap-3 max-w-sm w-full pointer-events-none">
      {cards.slice(0, 3).map(card => (
        <div key={card.id} className="pointer-events-auto">
          <RelayCardView card={card} />
        </div>
      ))}
      {cards.length > 3 && (
        <div className="text-xs text-cd-text-tertiary text-center pointer-events-auto">
          还有 {cards.length - 3} 条建议
        </div>
      )}
    </div>
  )
}
