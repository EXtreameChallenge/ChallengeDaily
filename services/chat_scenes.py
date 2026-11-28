"""R17: AI 对话场景（scene）提示词映射。

文档依据：WORKBENCH_LOOP_PLAN.md P1-3-1 —— 对话增加场景标签
[时间分析 / 日记反思 / 学习辅导 / 通用]，不同场景注入不同 System Prompt。

场景 key 与 routes/validators.py ``AIChatRequest.scene`` 的白名单一致；
未知场景由调用方按白名单拒绝，本模块只负责 key → 提示词解析。
"""
from __future__ import annotations

# 合法场景 key 白名单
SCENE_KEYS = ("time_analysis", "journal_reflection", "study_tutor", "general")

SCENE_PROMPTS: dict[str, str] = {
    "time_analysis": (
        "【当前场景：时间分析】\n"
        "用户在分析时间去向与效率表现。回答时优先调用工具核对活动记录、"
        "应用时长、分类占比与番茄钟数据；按时间段/分类拆解时间流向，"
        "指出高效与分心环节，并给出可执行的时间调整建议。不要脱离数据做泛泛评价。"
    ),
    "journal_reflection": (
        "【当前场景：日记反思】\n"
        "用户在做当日复盘与情绪梳理。回答以倾听和引导为主，帮助用户梳理"
        "今天完成的事、遇到的卡点与感受；语气温和克制，不替用户下结论，"
        "必要时可结合待办/活动记录提醒遗漏事项。"
    ),
    "study_tutor": (
        "【当前场景：学习辅导】\n"
        "用户在学习或备考。回答采用讲解式：先给结论，再拆步骤，概念用"
        "大白话举例；鼓励循序渐进，可结合番茄钟建议学习节奏；"
        "不编造教材中不存在的知识点，不确定时明确说明。"
    ),
    "general": (
        "【当前场景：通用】\n"
        "默认工作伙伴模式，按基础系统提示回答即可。"
    ),
}

DEFAULT_SCENE = "general"


def resolve_scene(scene: str | None) -> str:
    """返回合法场景 key；非法/空值回退 ``general``。

    路由层若需要对显式传入的非法 scene 返回 400，应先用
    :func:`is_valid_scene` 判断；本函数不抛异常。
    """
    if scene in SCENE_PROMPTS:
        return scene
    return DEFAULT_SCENE


def is_valid_scene(scene: str | None) -> bool:
    """scene 是否在白名单内（None 视为合法，等价默认 general）。"""
    return scene is None or scene in SCENE_PROMPTS


def scene_prompt(scene: str | None) -> str:
    """取场景对应的系统提示词片段。"""
    return SCENE_PROMPTS[resolve_scene(scene)]
