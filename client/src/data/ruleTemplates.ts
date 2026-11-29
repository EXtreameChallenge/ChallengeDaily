// ── 规则模板库：预设 10 条常用自动化规则 ──

export interface RuleTemplate {
  id: string
  name: string
  description: string
  icon: string
  trigger_type: string
  trigger_condition: Record<string, unknown>
  action_type: string
  action_config: Record<string, unknown>
}

export const RULE_TEMPLATES: RuleTemplate[] = [
  {
    id: 'tpl_focus_reminder',
    name: '连续分心提醒',
    description: '当检测到连续 3 次分心时，推送提醒通知',
    icon: '🔔',
    trigger_type: 'condition',
    trigger_condition: { metric: 'distraction_count', op: '>=', value: 3, window: 'today' },
    action_type: 'notification',
    action_config: { title: '专注提醒', body: '你今天已经分心 3 次了，试试深呼吸重新集中注意力' },
  },
  {
    id: 'tpl_auto_start_pomodoro',
    name: '工作时段自动番茄',
    description: '每天 9:00 自动建议启动第一个番茄钟',
    icon: '🍅',
    trigger_type: 'schedule',
    trigger_condition: { time: '09:00', weekdays: [1, 2, 3, 4, 5] },
    action_type: 'notification',
    action_config: { title: '早安番茄', body: '开始今天第一个番茄钟吧！' },
  },
  {
    id: 'tpl_low_score_alert',
    name: '低效预警',
    description: 'Focus Score 连续 2 天低于 50 分时发出预警',
    icon: '⚠️',
    trigger_type: 'condition',
    trigger_condition: { metric: 'focus_score', op: '<', value: 50, window: '2days' },
    action_type: 'notification',
    action_config: { title: '效率预警', body: '最近两天效率分数偏低，建议复盘调整' },
  },
  {
    id: 'tpl_deep_work_block',
    name: '深度工作时段保护',
    description: '上午 10-12 点检测到娱乐活动时提醒',
    icon: '🛡️',
    trigger_type: 'activity',
    trigger_condition: { category: '娱乐', time_range: '10:00-12:00' },
    action_type: 'notification',
    action_config: { title: '深度工作保护', body: '当前是深度工作时段，检测到娱乐活动' },
  },
  {
    id: 'tpl_evening_review',
    name: '晚间复盘提醒',
    description: '每天 21:00 提醒生成日报并复盘',
    icon: '📝',
    trigger_type: 'schedule',
    trigger_condition: { time: '21:00' },
    action_type: 'notification',
    action_config: { title: '晚间复盘', body: '该生成今天的日报了，回顾一下今天的成果' },
  },
  {
    id: 'tpl_habit_streak',
    name: '习惯连续达标庆祝',
    description: '习惯连续打卡 7 天时发送庆祝通知',
    icon: '🎉',
    trigger_type: 'condition',
    trigger_condition: { metric: 'habit_streak', op: '>=', value: 7 },
    action_type: 'notification',
    action_config: { title: '习惯达成', body: '恭喜！你已经连续打卡 7 天了！' },
  },
  {
    id: 'tpl_overwork_warn',
    name: '过度工作警告',
    description: '单日活动超过 10 小时时发出健康警告',
    icon: '🏥',
    trigger_type: 'condition',
    trigger_condition: { metric: 'total_active_min', op: '>=', value: 600, window: 'today' },
    action_type: 'notification',
    action_config: { title: '健康警告', body: '今天已工作超过 10 小时，请注意休息' },
  },
  {
    id: 'tpl_weekly_report',
    name: '周报自动生成',
    description: '每周五 18:00 自动生成周报',
    icon: '📊',
    trigger_type: 'schedule',
    trigger_condition: { time: '18:00', weekdays: [5] },
    action_type: 'generate_report',
    action_config: { type: 'weekly' },
  },
  {
    id: 'tpl_no_motion',
    name: '久坐提醒',
    description: '连续 2 小时无运动活动时提醒活动',
    icon: '🏃',
    trigger_type: 'condition',
    trigger_condition: { metric: 'no_exercise_hours', op: '>=', value: 2, window: 'today' },
    action_type: 'notification',
    action_config: { title: '久坐提醒', body: '你已经坐了 2 小时了，起来活动一下' },
  },
  {
    id: 'tpl_milestone_celebrate',
    name: '里程碑庆祝',
    description: '等级提升或解锁成就时发送庆祝通知',
    icon: '🏆',
    trigger_type: 'event',
    trigger_condition: { event: 'level_up' },
    action_type: 'notification',
    action_config: { title: '升级了！', body: '恭喜升级！继续加油！' },
  },
]
