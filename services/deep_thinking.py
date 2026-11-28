"""R18: 深度思考双路径实现。

两条可区分、可复现的路径：

路径 A —— reasoning 透传（``mode="reasoning"``）：
    provider 在流式 ``delta.reasoning_content``（兼容 ``reasoning`` / ``thought``）
    上输出思考链时，逐段透传为 ``thinking`` 事件。reasoner 类模型常不支持
    function-calling，因此该路径**不带 tools**，绕开工具调用循环。

路径 B —— 编排（``mode="orchestration"``）：
    任意已配置模型可跑 ``plan → execute(2-4 子步) → reflect → final``；
    每个子步一次真实 LLM 调用，``thinking_step`` 事件携带真实中间产物，
    子步上限 :data:`MAX_SUBSTEPS`（≤4）。不依赖付费推理模型。

``emitter`` 为 ``callable(evt: dict)``，由路由层把事件序列化为 SSE 数据帧。
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable

logger = logging.getLogger(__name__)

Emitter = Callable[[dict[str, Any]], None]

#: 编排子步上限（含规划后实际执行的子步骤；reflect 不计入子步）
MAX_SUBSTEPS = 4
#: 单步非流式调用 token 上限
_STEP_MAX_TOKENS = 800
#: 最终答复 token 上限
_FINAL_MAX_TOKENS = 2000

_PLAN_INSTRUCTION = (
    "请把下面的用户问题拆成 2 到 4 个可执行的分析子步骤，仅输出 JSON：\n"
    '{"steps": [{"title": "子步骤标题", "prompt": "该子步骤要完成的具体任务"}]}\n'
    "不要输出 JSON 以外的内容。"
)

_REFLECT_INSTRUCTION = (
    "基于以上各子步骤的产物，复盘：结论是否有据、有没有遗漏或自相矛盾；"
    "用 1-3 句话给出复盘要点。"
)

_FINAL_INSTRUCTION = (
    "综合规划、各子步骤产物与复盘要点，给出面向用户的最终回答；"
    "条理清晰，不确定处明确说明。"
)


def _strip_fence(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _extract_json_object(text: str) -> dict[str, Any] | None:
    """从模型输出中提取第一个平衡的 JSON 对象；失败返回 None。"""
    cleaned = _strip_fence(text)
    start = cleaned.find("{")
    if start < 0:
        return None
    depth = 0
    for idx in range(start, len(cleaned)):
        if cleaned[idx] == "{":
            depth += 1
        elif cleaned[idx] == "}":
            depth -= 1
            if depth == 0:
                candidate = cleaned[start : idx + 1]
                try:
                    parsed = json.loads(candidate)
                    return parsed if isinstance(parsed, dict) else None
                except Exception:
                    return None
    return None


def _parse_steps(plan_text: str) -> list[dict[str, str]]:
    """解析规划 JSON；解析失败回退到两个通用子步（保证任意模型可跑编排）。"""
    data = _extract_json_object(plan_text)
    steps: list[dict[str, str]] = []
    if isinstance(data, dict):
        raw_steps = data.get("steps") or data.get("substeps") or []
        if isinstance(raw_steps, list):
            for item in raw_steps:
                if isinstance(item, dict):
                    title = str(item.get("title") or "子步骤").strip()
                    prompt = str(item.get("prompt") or item.get("goal") or "").strip()
                    if title:
                        steps.append({"title": title, "prompt": prompt})
    if not steps:
        steps = [
            {"title": "梳理问题", "prompt": "拆解用户问题的核心诉求、已知信息与约束"},
            {"title": "形成结论", "prompt": "基于梳理结果给出可执行、可复核的结论"},
        ]
    return steps[:MAX_SUBSTEPS]


def _complete(client: Any, model: str, messages: list[dict], max_tokens: int) -> str:
    """非流式单次补全，返回文本内容；异常向上抛由路由层兜底。"""
    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=0.7,
    )
    message = resp.choices[0].message
    return (message.content or "").strip()


def run_reasoning(
    client: Any,
    model: str,
    messages: list[dict],
    emitter: Emitter,
) -> dict[str, Any]:
    """路径 A：流式透传 reasoning_content + content（不带 tools）。

    Returns:
        ``{"content", "reasoning", "mode": "reasoning", "elapsed_ms"}``。
    """
    t0 = time.monotonic()
    reasoning_parts: list[str] = []
    content_parts: list[str] = []

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        stream=True,
        max_tokens=_FINAL_MAX_TOKENS,
        temperature=0.7,
    )

    for chunk in response:
        if not getattr(chunk, "choices", None):
            continue
        choice = chunk.choices[0]
        delta = getattr(choice, "delta", None)
        if delta is None:
            continue
        # 兼容不同 provider 的思考链字段名
        reasoning = (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or getattr(delta, "thought", None)
        )
        if reasoning:
            reasoning_parts.append(reasoning)
            emitter({"type": "thinking", "content": reasoning})
        content = getattr(delta, "content", None)
        if content:
            content_parts.append(content)
            emitter({"type": "content", "content": content})

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        "content": "".join(content_parts),
        "reasoning": "".join(reasoning_parts),
        "mode": "reasoning",
        "elapsed_ms": elapsed_ms,
    }


def run_orchestration(
    client: Any,
    model: str,
    messages: list[dict],
    user_message: str,
    emitter: Emitter,
) -> dict[str, Any]:
    """路径 B：plan → execute(≤4) → reflect → final，每步一次真实调用。

    Returns:
        ``{"content", "steps", "reflection", "mode": "orchestration",
        "step_count", "elapsed_ms"}``。
    """
    t0 = time.monotonic()

    # 1) 规划
    plan_messages = messages + [{"role": "user", "content": _PLAN_INSTRUCTION}]
    plan_text = _complete(client, model, plan_messages, _STEP_MAX_TOKENS)
    steps = _parse_steps(plan_text)
    emitter(
        {"type": "thinking_step", "step": 0, "title": "规划", "content": plan_text[:500]}
    )

    # 2) 执行子步（每步一次真实 LLM 调用，产物累积进上下文）
    artifacts: list[str] = []
    for idx, step in enumerate(steps, 1):
        prior = "\n".join(artifacts) if artifacts else "（暂无中间产物）"
        step_user = (
            f"子步骤 {idx}/{len(steps)}：{step['title']}\n"
            f"任务要求：{step['prompt'] or '围绕用户问题完成本子步骤'}\n"
            f"已有中间产物：\n{prior}\n"
            f"请给出本子步骤的真实分析产物。"
        )
        step_text = _complete(
            client, model, messages + [{"role": "user", "content": step_user}],
            _STEP_MAX_TOKENS,
        )
        artifacts.append(f"{step['title']}：{step_text}")
        emitter(
            {
                "type": "thinking_step",
                "step": idx,
                "title": step["title"],
                "content": step_text[:500],
            }
        )

    # 3) 复盘
    reflect_user = (
        "各子步骤产物：\n" + "\n".join(artifacts) + "\n\n" + _REFLECT_INSTRUCTION
    )
    reflection = _complete(
        client, model, messages + [{"role": "user", "content": reflect_user}],
        _STEP_MAX_TOKENS,
    )
    emitter(
        {
            "type": "thinking_step",
            "step": len(steps) + 1,
            "title": "复盘",
            "content": reflection[:500],
        }
    )

    # 4) 最终综合（非流式；路由层负责把最终文本作为 content 事件发出）
    final_user = (
        "中间产物与复盘：\n" + "\n".join(artifacts) + f"\n复盘：{reflection}\n\n"
        f"原始用户问题：{user_message}\n\n" + _FINAL_INSTRUCTION
    )
    final_text = _complete(
        client, model, messages + [{"role": "user", "content": final_user}],
        _FINAL_MAX_TOKENS,
    )

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        "content": final_text,
        "steps": artifacts,
        "reflection": reflection,
        "mode": "orchestration",
        "step_count": len(steps),
        "elapsed_ms": elapsed_ms,
    }
