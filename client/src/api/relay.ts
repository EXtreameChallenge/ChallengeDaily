// ── 接力链动作执行（依赖后端 be2 补丁：POST /api/relay/actions）──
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
  /** 执行成功后的结果说明（supported=true 时可选） */
  result?: string
  /** 不支持或失败的原因（supported=false / 失败时返回） */
  reason?: string
}

/** 调用后端接力动作执行器 */
export async function executeRelayAction(
  action: RelayActionType,
  data?: Record<string, unknown>,
): Promise<RelayActionResult> {
  const res = await request('/api/relay/actions', {
    method: 'POST',
    body: JSON.stringify({ action, data: data ?? {} }),
  })
  return res as RelayActionResult
}
