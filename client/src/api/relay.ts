// ── 接力链动作执行（POST /api/relay/actions）──
// 后端对当前不支持的动作返回 { supported: false, reason }；
// 前端据此如实提示，不伪造成功、不静默吞掉失败。
import { request } from './core'

export type RelayActionType =
  | 'start_pomodoro'
  | 'complete_todo'
  | 'create_todo'
  | 'create_goal'
  | 'create_habit'
  | 'block_app'
  | 'navigate'
  | 'show_insight'
  | 'take_break'
  | 'write_diary'

export interface RelayActionResult {
  /** 后端是否实际执行了该动作 */
  supported: boolean
  /** 后端执行状态：ok / error / skipped */
  status?: 'ok' | 'error' | 'skipped'
  /** 执行结果载荷（navigate.route / show_insight.payload / take_break 会话 / block_app 预览列表） */
  result?: Record<string, unknown> | null
  /** 不支持或失败的原因（supported=false / 失败时返回） */
  reason?: string
}

/**
 * 调用后端接力动作执行器。
 * @param confirm block_app 两阶段确认：二次确认后带 confirm:true 再调
 */
export async function executeRelayAction(
  action: RelayActionType,
  data?: Record<string, unknown>,
  confirm?: boolean,
): Promise<RelayActionResult> {
  const body: Record<string, unknown> = { action, data: data ?? {} }
  if (confirm !== undefined) body.confirm = confirm
  const res = await request('/api/relay/actions', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return res as RelayActionResult
}
