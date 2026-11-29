import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import { get, post, getEnterpriseConfig, saveEnterpriseConfig, openBrowserTarget, getSurveyResults, submitSurvey, submitStudentVerification, type ConfigModuleState } from '../api/client'

// 凭证类模块的候选字段（最终缺失字段以后端 412 missing_credentials 与 config.fields 为准）
const CRED_FIELDS: Record<string, string[]> = {
  publisher: ['platform', 'api_key', 'account'],
  wechat: ['appid', 'secret', 'webhook'],
  miniprogram: ['appid', 'secret'],
}
const CRED_MODULES: Record<string, { icon: string; title: string; desc: string }> = {
  publisher: {
    icon: '📹', title: '视频发布器',
    desc: '填入平台开放平台凭证后，由后端补齐账号绑定与发布任务接口；当前不会创建发布任务。',
  },
  wechat: {
    icon: '💬', title: '微信集成',
    desc: '填入公众号 / 企业微信凭证与回调地址后，后端方可拉起绑定流程；当前不会写绑定状态。',
  },
  miniprogram: {
    icon: '📱', title: '小程序同步',
    desc: '填入小程序凭证与配套同步通道后，方可上传 / 下载数据；当前不会同步任何数据。',
  },
}
export default function EnterpriseHub() {
  const [activeTab, setActiveTab] = useState('overview')
  const [session, setSession] = useState<any>({ loggedIn: false })
  const [points, setPoints] = useState({ balance: 0, credits: 0 })
  const [templates, setTemplates] = useState<any[]>([])
  const [telemetry, setTelemetry] = useState<{ enabled: boolean; events: Array<any> }>({ enabled: false, events: [] })
  const [email, setEmail] = useState('')
  // 契约 D：模块配置（密钥掩码）
  const [config, setConfig] = useState<Record<string, ConfigModuleState>>({})
  // browser
  const [browserMsg, setBrowserMsg] = useState('')
  // survey
  const [surveyResults, setSurveyResults] = useState<any[]>([])
  const [surveyAnswer, setSurveyAnswer] = useState('')
  const [surveyMsg, setSurveyMsg] = useState('')
  // student
  const [studentForm, setStudentForm] = useState({ name: '', student_id: '', school: '', email: '' })
  const [studentMsg, setStudentMsg] = useState<{ status?: string; text: string } | null>(null)
  // 凭证表单
  const [credForm, setCredForm] = useState<Record<string, Record<string, string>>>({})
  const [credMsg, setCredMsg] = useState<Record<string, string>>({})
  const refreshReal = async () => {
    try {
      setSession(await get('/api/enterprise/auth/session'))
      setPoints((await get('/api/enterprise/points/balance')) as { balance: number; credits: number })
      setTemplates((await get('/api/enterprise/templates/list')) as any[])
    } catch { /* 真实接口未就绪时保留默认值 */ }
  }
  const refreshTelemetry = async () => {
    try {
      const status = await get('/api/enterprise/telemetry/status') as any
      const events = await get('/api/enterprise/telemetry/events?limit=20') as any
      setTelemetry({ enabled: !!status.enabled, events: Array.isArray(events.events) ? events.events : [] })
    } catch {
      setTelemetry({ enabled: false, events: [] })
    }
  }
  const refreshConfig = async () => {
    try {
      const cfg = await getEnterpriseConfig()
      setConfig(cfg.modules ?? (cfg as any)?.config ?? {})
    } catch { /* 配置接口未就绪时保留空态 */ }
  }
  const refreshSurvey = async () => {
    try {
      const r = await getSurveyResults() as any
      const list = Array.isArray(r?.results) ? r.results : Array.isArray(r) ? r : []
      setSurveyResults(list)
    } catch {
      setSurveyResults([])
    }
  }
  const downloadTemplate = async (templateId: number) => {
    await post(`/api/enterprise/templates/${templateId}/download`)
    await refreshReal()
  }
  useEffect(() => { refreshReal(); refreshTelemetry(); refreshConfig(); refreshSurvey() }, [])
  // ── browser：真开浏览器 ──
  const openTarget = async (target: 'deepseek' | 'chatgpt') => {
    setBrowserMsg('正在打开…')
    try {
      const { status, body } = await openBrowserTarget(target)
      if (status === 200 && body?.ok !== false) {
        setBrowserMsg(body?.message || '已在默认浏览器打开')
      } else if (status === 412) {
        const missing = Array.isArray(body?.missing_credentials) ? body.missing_credentials : []
        setBrowserMsg(missing.length > 0 ? `缺少凭证：${missing.join('、')}，填入凭证即可用` : '凭证未配置，填入凭证即可用')
      } else {
        setBrowserMsg(body?.error || body?.message || '打开失败')
      }
    } catch (e: any) {
      setBrowserMsg(e?.message || '打开失败（后端不可用）')
    }
  }
  // ── survey：提交 + 结果回显 ──
  const sendSurvey = async () => {
    if (!surveyAnswer.trim()) { setSurveyMsg('请填写答案'); return }
    setSurveyMsg('提交中…')
    try {
      const { body } = await submitSurvey({ answer: surveyAnswer, content: surveyAnswer })
      if (body?.ok || body?.status === 'submitted') {
        setSurveyMsg('已提交')
        setSurveyAnswer('')
        refreshSurvey()
      } else {
        setSurveyMsg(body?.error || body?.message || '提交失败')
      }
    } catch (e: any) {
      setSurveyMsg(e?.message || '提交失败（后端不可用）')
    }
  }
  // ── student：本地提交 pending_manual_review ──
  const submitStudent = async () => {
    setStudentMsg(null)
    try {
      const { body } = await submitStudentVerification(studentForm)
      if (body?.ok || body?.status === 'pending_manual_review') {
        setStudentMsg({ status: body.status || 'pending_manual_review', text: body.message || '已提交，等待人工复核' })
      } else {
        setStudentMsg({ status: 'error', text: body?.error || body?.message || '提交失败' })
      }
    } catch (e: any) {
      setStudentMsg({ status: 'error', text: e?.message || '提交失败（后端不可用）' })
    }
  }
  // ── 凭证保存 ──
  const credFields = (module: string): string[] => {
    const state = config[module]
    return state?.fields?.length ? state.fields
      : state?.missing_credentials?.length ? state.missing_credentials
      : CRED_FIELDS[module] ?? []
  }
  const saveCreds = async (module: string) => {
    try {
      await saveEnterpriseConfig(module, credForm[module] ?? {})
      setCredMsg(m => ({ ...m, [module]: '已保存，凭证加密存储于本机' }))
      refreshConfig()
    } catch (e: any) {
      setCredMsg(m => ({ ...m, [module]: e?.message || '保存失败' }))
    }
  }
  const tabs: Array<{ id: string; label: string; badge?: 'real' | 'config' | 'demo' }> = [
    { id: 'overview', label: '📊 总览' },
    { id: 'auth', label: '👤 账号' },
    { id: 'points', label: '💎 积分' },
    { id: 'templates', label: '📋 模板' },
    { id: 'publisher', label: '📹 发布', badge: 'config' },
    { id: 'wechat', label: '💬 微信', badge: 'config' },
    { id: 'browser', label: '🌐 浏览器', badge: 'real' },
    { id: 'mcp', label: '🔧 MCP', badge: 'demo' },
    { id: 'miniprogram', label: '📱 小程序', badge: 'config' },
    { id: 'student', label: '🎓 学生', badge: 'real' },
    { id: 'festival', label: '🎉 效率节', badge: 'demo' },
    { id: 'survey', label: '📝 问卷', badge: 'real' },
    { id: 'telemetry', label: '📡 遥测' },
  ]
  const badgeLabel: Record<string, string> = { real: '·已接入', config: '·待配凭证', demo: '·规划中' }
  return (
    <div className="p-6 max-w-6xl mx-auto">
      <div className="mb-6">
        <h1 className="text-xl font-bold">🏢 企业功能中心</h1>
        <p className="text-sm text-gray-500 mt-1">
          已接入：浏览器开窗 / 问卷 / 学生认证；凭证类模块填入本机凭证即可用；规划中模块明确标注，不返回假成功。
        </p>
      </div>
      {/* Tab栏 - 可滚动 */}
      <div className="glass rounded-2xl p-1 mb-6 flex gap-1 overflow-x-auto">
        {tabs.map(tab => (
          <button key={tab.id} onClick={() => setActiveTab(tab.id)}
            className={`px-3 py-2 rounded-xl text-xs font-medium whitespace-nowrap transition-all ${
              activeTab === tab.id ? 'bg-cd-accent text-white shadow' : 'text-gray-600 hover:bg-white/50'
            }`}>
            {tab.label}
            {tab.badge && <span className="ml-1 text-[10px] opacity-60">{badgeLabel[tab.badge]}</span>}
          </button>
        ))}
      </div>
      {/* 总览 */}
      {activeTab === 'overview' && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            { icon: '💎', label: '积分余额', value: points.balance },
            { icon: '👤', label: '登录状态', value: session.loggedIn ? '已登录' : '未登录' },
            { icon: '📡', label: '本地遥测', value: telemetry.enabled ? '已开启' : '已关闭（默认）' },
            { icon: '🧪', label: '模块状态', value: '已接入 3 · 待配 3 · 规划 2' },
          ].map((card, i) => (
            <div key={i} className="glass rounded-2xl p-5">
              <div className="text-3xl mb-2">{card.icon}</div>
              <div className="text-gray-500 text-sm">{card.label}</div>
              <div className="text-xl font-bold mt-1">{card.value}</div>
            </div>
          ))}
        </div>
      )}
      {/* 账号（真实本地会话） */}
      {activeTab === 'auth' && (
        <div className="glass rounded-2xl p-6">
          <h2 className="text-base font-semibold mb-1">账号体系</h2>
          <p className="text-xs text-gray-500 mb-4">本地账号会话写入 SQLite（enterprise_kv），不连接云端。</p>
          {session.loggedIn ? (
            <div>
              <p className="mb-4">欢迎，{session.user?.name}</p>
              <button onClick={() => post('/api/enterprise/auth/logout').then(refreshReal)}
                className="px-4 py-2 bg-red-500 text-white rounded-xl">退出登录</button>
            </div>
          ) : (
            <div className="flex gap-2">
              <input type="email" placeholder="邮箱" value={email} onChange={e => setEmail(e.target.value)}
                className="flex-1 px-3 py-2 rounded-xl border bg-white/50" />
              <button onClick={() => post('/api/enterprise/auth/login', { email, password: 'local' }).then(refreshReal)}
                className="px-4 py-2 bg-cd-accent text-white rounded-xl">登录</button>
            </div>
          )}
        </div>
      )}
      {/* 积分（本地账本） */}
      {activeTab === 'points' && (
        <div className="glass rounded-2xl p-6">
          <h2 className="text-base font-semibold mb-1">积分计费系统</h2>
          <p className="text-xs text-gray-500 mb-4">积分来自 SQLite points_ledger，与小黑积分共用同一账本。</p>
          <div className="flex gap-8">
            <div><span className="text-gray-500">余额: </span><span className="text-3xl font-bold">{points.balance}</span></div>
            <div><span className="text-gray-500">累计获得: </span><span className="text-3xl font-bold">{points.credits}</span></div>
          </div>
        </div>
      )}
      {/* 模板市场（本地模板） */}
      {activeTab === 'templates' && (
        <div className="glass rounded-2xl p-6">
          <h2 className="text-base font-semibold mb-1">模板市场</h2>
          <p className="text-xs text-gray-500 mb-4">模板与下载数来自 SQLite template_market，初始 0；点击下载/使用会真实 +1。</p>
          <div className="space-y-2">
            {templates.length === 0 && <p className="text-sm text-gray-500">暂无本地模板</p>}
            {templates.map((t: any) => (
              <div key={t.id} className="flex items-center p-4 bg-white/50 rounded-xl">
                <span className="font-medium">{t.name}</span>
                <span className="ml-auto text-sm text-gray-500">下载 {t.downloads}</span>
                <button onClick={() => downloadTemplate(t.id)}
                  className="ml-2 px-3 py-1 bg-cd-accent text-white text-sm rounded-lg">下载/使用</button>
              </div>
            ))}
          </div>
        </div>
      )}
      {/* browser：真开浏览器（DeepSeek / ChatGPT） */}
      {activeTab === 'browser' && (
        <div className="glass rounded-2xl p-6 space-y-4">
          <h2 className="text-base font-semibold">浏览器自动化</h2>
          <p className="text-xs text-gray-500">调用后端在本机默认浏览器打开目标站点；未配置受控浏览器驱动时后端会如实返回错误。</p>
          <div className="flex gap-2">
            <button onClick={() => openTarget('deepseek')}
              className="px-4 py-2 bg-cd-accent text-white rounded-xl text-sm">打开 DeepSeek</button>
            <button onClick={() => openTarget('chatgpt')}
              className="px-4 py-2 bg-cd-accent text-white rounded-xl text-sm">打开 ChatGPT</button>
          </div>
          {browserMsg && <p className="text-xs text-gray-600">{browserMsg}</p>}
        </div>
      )}
      {/* survey：问卷提交 + 结果回显 */}
      {activeTab === 'survey' && (
        <div className="glass rounded-2xl p-6 space-y-4">
          <h2 className="text-base font-semibold">问卷调查</h2>
          <div className="space-y-2">
            <textarea rows={3} placeholder="填写你的反馈 / 答案" value={surveyAnswer}
              onChange={e => setSurveyAnswer(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border bg-white/50 text-sm" />
            <div className="flex gap-2 items-center">
              <button onClick={sendSurvey} className="px-4 py-2 bg-cd-accent text-white rounded-xl text-sm">提交问卷</button>
              {surveyMsg && <span className="text-xs text-gray-600">{surveyMsg}</span>}
            </div>
          </div>
          <div className="space-y-2">
            <div className="text-xs text-gray-500">历史提交（{surveyResults.length}）</div>
            {surveyResults.length === 0 && <p className="text-sm text-gray-500">暂无提交记录</p>}
            {surveyResults.map((r: any, i: number) => (
              <div key={i} className="p-3 bg-white/50 rounded-xl text-sm">
                <div className="text-gray-800 whitespace-pre-wrap">{r.answer ?? r.content ?? r.text ?? JSON.stringify(r)}</div>
                {r.submitted_at && <div className="text-[11px] text-gray-400 mt-1">{String(r.submitted_at)}</div>}
              </div>
            ))}
          </div>
        </div>
      )}
      {/* student：本地提交，pending_manual_review */}
      {activeTab === 'student' && (
        <div className="glass rounded-2xl p-6 space-y-4">
          <h2 className="text-base font-semibold">学生认证</h2>
          <p className="text-xs text-gray-500">本地提交进入人工复核队列（pending_manual_review），不会自动通过。</p>
          <div className="grid grid-cols-2 gap-2">
            <input placeholder="姓名" value={studentForm.name} onChange={e => setStudentForm(f => ({ ...f, name: e.target.value }))}
              className="px-3 py-2 rounded-xl border bg-white/50 text-sm" />
            <input placeholder="学号" value={studentForm.student_id} onChange={e => setStudentForm(f => ({ ...f, student_id: e.target.value }))}
              className="px-3 py-2 rounded-xl border bg-white/50 text-sm" />
            <input placeholder="学校" value={studentForm.school} onChange={e => setStudentForm(f => ({ ...f, school: e.target.value }))}
              className="px-3 py-2 rounded-xl border bg-white/50" />
            <input placeholder="学校邮箱" value={studentForm.email} onChange={e => setStudentForm(f => ({ ...f, email: e.target.value }))}
              className="px-3 py-2 rounded-xl border bg-white/50 text-sm" />
          </div>
          <div className="flex gap-2 items-center">
            <button onClick={submitStudent} className="px-4 py-2 bg-cd-accent text-white rounded-xl text-sm">提交复核</button>
            {studentMsg && (
              <span className={`text-xs ${studentMsg.status === 'error' ? 'text-red-500' : 'text-green-600'}`}>{studentMsg.text}</span>
            )}
          </div>
        </div>
      )}
      {/* 凭证类模块：配置引导 + 缺失字段 */}
      {Object.keys(CRED_MODULES).includes(activeTab) && (() => {
        const meta = CRED_MODULES[activeTab]
        const fields = credFields(activeTab)
        const state = config[activeTab]
        const missing = state?.missing_credentials ?? []
        return (
          <div className="glass rounded-2xl p-6 space-y-4">
            <div className="flex items-center gap-2">
              <span className="text-3xl">{meta.icon}</span>
              <div>
                <h2 className="text-base font-semibold">{meta.title}</h2>
                <p className="text-xs text-gray-500">{meta.desc}</p>
              </div>
            </div>
            {missing.length > 0 && (
              <p className="text-xs text-amber-600">缺少凭证：{missing.join('、')}；填入凭证即可用。</p>
            )}
            <div className="space-y-2">
              {fields.map(field => (
                <div key={field} className="flex items-center gap-2">
                  <label className="text-xs text-gray-500 w-28 shrink-0">{field}</label>
                  <input type="password" placeholder={state?.credentials?.[field] ? '已配置（掩码）' : `请输入 ${field}`}
                    value={credForm[activeTab]?.[field] ?? ''}
                    onChange={e => setCredForm(f => ({ ...f, [activeTab]: { ...(f[activeTab] ?? {}), [field]: e.target.value } }))}
                    className="flex-1 px-3 py-2 rounded-xl border bg-white/50 text-sm" />
                </div>
              ))}
              <div className="flex gap-2 items-center">
                <button onClick={() => saveCreds(activeTab)} className="px-4 py-2 bg-cd-accent text-white rounded-xl text-sm">保存凭证</button>
                {credMsg[activeTab] && <span className="text-xs text-gray-600">{credMsg[activeTab]}</span>}
              </div>
            </div>
          </div>
        )
      })()}
      {/* MCP：说明 + 跳转设置（本页不重复管理） */}
      {activeTab === 'mcp' && (
        <div className="glass rounded-2xl p-8 text-center border border-amber-300/50">
          <div className="inline-block px-3 py-1 rounded-full bg-amber-100 text-amber-700 text-xs font-medium mb-4">规划中 · 真开关在设置</div>
          <div className="text-6xl mb-4">🔧</div>
          <h2 className="text-base font-semibold mb-2">MCP 服务器管理</h2>
          <p className="text-sm text-gray-500 max-w-lg mx-auto">企业页仅保留说明；真实 MCP stdio 开关在「设置 → 集成」中提供。</p>
          <Link to="/settings" className="inline-block mt-4 px-4 py-2 bg-cd-accent text-white text-sm rounded-xl">
            去设置 → 集成 → MCP 开关
          </Link>
        </div>
      )}
      {/* 效率节：活动数据未接入（如实占位） */}
      {activeTab === 'festival' && (
        <div className="glass rounded-2xl p-8 text-center border border-amber-300/50">
          <div className="inline-block px-3 py-1 rounded-full bg-amber-100 text-amber-700 text-xs font-medium mb-4">规划中 · 活动数据未接入</div>
          <div className="text-6xl mb-4">🎉</div>
          <h2 className="text-base font-semibold mb-2">效率节活动</h2>
          <p className="text-sm text-gray-500 max-w-lg mx-auto">活动规则、奖励配置与排名数据源尚未接入；当前不展示虚构奖励或排名。</p>
        </div>
      )}
      {/* 遥测：真实本地功能 */}
      {activeTab === 'telemetry' && (
        <div className="glass rounded-2xl p-6 space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold">本地诊断遥测</h2>
              <p className="text-xs text-gray-500 mt-1">
                仅写本机 SQLite（enterprise_telemetry），绝不上传；默认关闭。
              </p>
            </div>
            <span className={`px-3 py-1 rounded-full text-xs ${
              telemetry.enabled ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-500'
            }`}>
              {telemetry.enabled ? '已开启' : '已关闭'}
            </span>
          </div>
          <div className="flex gap-2">
            <Link to="/settings" className="px-4 py-2 bg-cd-accent text-white text-sm rounded-xl">
              去设置调整开关
            </Link>
            <button onClick={refreshTelemetry} className="px-4 py-2 bg-white/50 border text-sm rounded-xl">
              刷新事件
            </button>
          </div>
          {!telemetry.enabled ? (
            <p className="text-sm text-gray-500">
              遥测关闭时不会记录任何事件；如需排查采集失败 / AI 熔断 / 后端异常，请在设置中开启。
            </p>
          ) : (
            <div className="space-y-2">
              <div className="text-xs text-gray-500">最近事件（{telemetry.events.length}）</div>
              {telemetry.events.length === 0 ? (
                <p className="text-sm text-gray-500">暂无事件；触发一次失败后会写入这里。</p>
              ) : (
                telemetry.events.slice(0, 10).map((ev, i) => (
                  <div key={`${ev.time}-${i}`} className="flex items-center justify-between gap-2 text-xs p-2 bg-white/50 rounded-lg">
                    <span className="font-mono">{ev.event}</span>
                    <span className="text-gray-400">
                      {new Date(ev.time * 1000).toLocaleTimeString('zh-CN', { hour12: false })}
                    </span>
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
