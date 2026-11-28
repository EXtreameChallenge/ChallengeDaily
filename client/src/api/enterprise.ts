// ── 企业域与小黑模块（R18 契约 D）──
// 已真实现：browser（开窗 DeepSeek/ChatGPT）、survey（提交 + 结果回显）、student（本地提交 pending_manual_review）
// 凭证类模块：GET /api/enterprise/config（密钥掩码）+ PUT 保存；缺凭证时后端 412 返回 missing_credentials。
import { request, getBaseUrl, getApiToken, ensureBaseUrl } from './core'

export interface ConfigModuleState {
  configured?: boolean
  credentials?: Record<string, unknown>
  missing_credentials?: string[]
  fields?: string[]
}

export interface EnterpriseConfigResponse {
  modules?: Record<string, ConfigModuleState>
  [key: string]: unknown
}

/** 读取企业模块配置（密钥掩码，不回传明文） */
export async function getEnterpriseConfig(): Promise<EnterpriseConfigResponse> {
  return (await request('/api/enterprise/config', { method: 'GET' })) as EnterpriseConfigResponse
}

/** 保存某模块凭证（PUT /api/enterprise/config） */
export async function saveEnterpriseConfig(module: string, credentials: Record<string, string>) {
  return request('/api/enterprise/config', {
    method: 'PUT',
    body: JSON.stringify({ module, credentials }),
  })
}

// 直连 fetch：412 业务错误需要读取 body 里的 missing_credentials，核心封装会在 4xx 抛错并丢弃响应体
async function rawFetch(endpoint: string, options?: RequestInit): Promise<{ status: number; body: any }> {
  await ensureBaseUrl()
  const token = await getApiToken()
  const res = await fetch(`${getBaseUrl()}${endpoint}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { 'X-API-Token': token } : {}),
    },
    ...options,
  })
  const body = await res.json().catch(() => ({} as Record<string, unknown>))
  return { status: res.status, body }
}

/** 浏览器自动化：打开 DeepSeek / ChatGPT（真开浏览器） */
export async function openBrowserTarget(target: 'deepseek' | 'chatgpt') {
  return rawFetch(`/api/enterprise/browser/${target}`, { method: 'POST', body: '{}' })
}

/** 问卷结果回显 */
export async function getSurveyResults() {
  return request('/api/enterprise/survey/results', { method: 'GET' })
}

/** 问卷提交 */
export async function submitSurvey(payload: Record<string, unknown>) {
  return rawFetch('/api/enterprise/survey/submit', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/** 学生认证本地提交（pending_manual_review） */
export async function submitStudentVerification(payload: Record<string, unknown>) {
  return rawFetch('/api/enterprise/student/submit', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
