#!/usr/bin/env python3
"""前后端接口契约静态比对（ChallengeDaily R19-T2）。

职责：
    静态扫描后端 ``routes/*.py`` 蓝图注册表与前端 ``client/src`` 的 API 调用
    （method + 归一化 path），输出漂移清单；发现未登记漂移时以非零码退出。

设计借鉴（仅思路，未复制任何第三方代码）：
    - routedrift / contractwatch / api-ghost-hunter：不启动应用与数据库，纯静态
      提取前端 fetch/封装调用与后端路由，双向比对缺失路由与方法不一致；
      动态分段（``${var}`` / ``<id>``）先归一化再匹配；无法静态解析的变量
      URL 只作提示，不判死错。
    - apiguard / oasdiff：允许按条目登记豁免（whitelist），豁免必须带原因。
    - schemathesis：契约以 schema/注册表为唯一事实源的思路；本仓库无 OpenAPI
      spec，故直接以 Flask 蓝图注册表为后端事实源。

本脚本仅用 Python 标准库，不在 Linux 上导入后端应用（避开 ctypes.windll 阻断）。

退出码：
    0  无硬漂移（missing_route / method_mismatch / scene_key_drift）
    1  存在未登记硬漂移
    2  脚本自身运行错误（路径缺失、解析异常等）
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# ── 路径常量（相对仓库根） ──
REPO_ROOT = Path(__file__).resolve().parent.parent
ROUTES_DIR = REPO_ROOT / "routes"
SCENE_FILE = REPO_ROOT / "services" / "chat_scenes.py"
FRONTEND_DIR = REPO_ROOT / "client" / "src"
WHITELIST_FILE = REPO_ROOT / "scripts" / "contract_whitelist.json"

# 前端封装调用名（与 client/src/api/core.ts 的 request/get/post、
# enterprise.ts 的 rawFetch、原生 fetch、EventSource 对齐）。
FRONTEND_CALLS = ("request", "rawFetch", "fetch", "EventSource", "get", "post")
# 包装助手名 → 固定方法（不读取 options.method）。
WRAPPER_METHODS = {"get": "GET", "post": "POST", "EventSource": "GET"}
DEFAULT_METHOD = "GET"
SUPPORTED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

# 硬漂移类别：任一存在即门禁失败。
HARD_CATEGORIES = {"missing_route", "method_mismatch", "scene_key_drift"}


# ── 归一化 ──────────────────────────────────────────────────────────────

# 模板中裸标识符且语义为查询串的变量，视为 query 后缀，不进入路径匹配。
_QUERY_VAR_NAMES = {"params", "qs", "q", "m", "query", "searchparams", "querystring"}


def _replace_template_placeholders(path: str) -> str:
    """括号感知替换 ``${...}``；裸查询变量后缀直接丢弃。"""
    out: List[str] = []
    i = 0
    while i < len(path):
        if path[i:i+2] == "${":
            depth = 1
            j = i + 2
            while j < len(path) and depth:
                if path[j] == "{":
                    depth += 1
                elif path[j] == "}":
                    depth -= 1
                j += 1
            expr = path[i+2:j-1].strip()
            is_query_ternary = "?" in expr and ":" in expr
            is_query_var = re.fullmatch(
                r"[A-Za-z_][A-Za-z0-9_]*", expr) and expr.lower() in _QUERY_VAR_NAMES
            if is_query_ternary or is_query_var:
                pass  # 查询串构造/查询变量，丢弃
            else:
                out.append(":param")
            i = j
        else:
            out.append(path[i])
            i += 1
    return "".join(out)


def normalize_path(path: str) -> str:
    """归一化路径：去 query、模板/转换器变量统一为 ``:param``、去尾斜杠。"""
    if not path:
        return ""
    # 先替换模板占位（括号感知），再剥离 query / hash
    path = _replace_template_placeholders(path)
    path = path.split("?", 1)[0].split("#", 1)[0]
    # Flask 转换器 <int:id> / <id> → :param
    path = re.sub(r"<[^>:]+:[^>]+>", ":param", path)
    path = re.sub(r"<[^>]+>", ":param", path)
    # 折叠重复斜杠、去尾斜杠
    path = re.sub(r"/+", "/", path)
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return path


# ── 后端注册表提取（AST，不导入 Flask 应用） ─────────────────────────────

@dataclass
class BackendRoute:
    method: str
    path: str
    file: str
    endpoint: str


def _extract_blueprint_prefixes(tree: ast.AST) -> Dict[str, str]:
    """收集模块内 ``bp = Blueprint(..., url_prefix='/api/x')`` 的变量名→前缀。"""
    prefixes: Dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not isinstance(node.value, ast.Call):
            continue
        func = node.value.func
        if not (isinstance(func, ast.Name) and func.id == "Blueprint"):
            continue
        prefix = ""
        for kw in node.value.keywords:
            if kw.arg == "url_prefix" and isinstance(kw.value, ast.Constant):
                prefix = kw.value.value or ""
        for target in node.targets:
            if isinstance(target, ast.Name):
                prefixes[target.id] = prefix
    return prefixes


def _parse_route_decorator(dec: ast.AST) -> Optional[Tuple[str, List[str]]]:
    """从装饰器节点解析 (route_path, [methods])；非路由装饰器返回 None。"""
    shorthand = {"get": "GET", "post": "POST", "put": "PUT",
                 "patch": "PATCH", "delete": "DELETE"}
    if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
        attr = dec.func.attr
        # @bp.route('/path', methods=[...])
        if attr == "route":
            path = _literal_str(dec.args[0]) if dec.args else ""
            methods = _methods_from_keywords(dec)
            return path, methods
        # @bp.get('/path') 等简写（当前代码库未使用，保留健壮性）
        if attr in shorthand:
            path = _literal_str(dec.args[0]) if dec.args else ""
            return path, [shorthand[attr]]
    return None


def _literal_str(node: Optional[ast.AST]) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ""


def _methods_from_keywords(dec: ast.Call) -> List[str]:
    for kw in dec.keywords:
        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
            methods = [
                el.value for el in kw.value.elts
                if isinstance(el, ast.Constant) and isinstance(el.value, str)
            ]
            if methods:
                return [m.upper() for m in methods]
    return [DEFAULT_METHOD]


def extract_backend_routes(routes_dir: Path) -> List[BackendRoute]:
    routes: List[BackendRoute] = []
    if not routes_dir.is_dir():
        raise FileNotFoundError(f"后端路由目录不存在: {routes_dir}")
    for py in sorted(routes_dir.glob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8-sig"), filename=str(py))
        prefixes = _extract_blueprint_prefixes(tree)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                parsed = _parse_route_decorator(dec)
                if parsed is None:
                    continue
                raw_path, methods = parsed
                # 装饰器所属蓝图变量名 → 对应前缀
                bp_var = ""
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    if isinstance(dec.func.value, ast.Name):
                        bp_var = dec.func.value.id
                prefix = prefixes.get(bp_var, "")
                full = normalize_path(prefix + raw_path)
                for method in methods:
                    routes.append(BackendRoute(
                        method=method, path=full, file=py.name, endpoint=node.name,
                    ))
    return routes


# ── 前端调用提取（文本正则 + 括号配对） ────────────────────────────────────

@dataclass
class FrontendCall:
    method: str
    path: str
    file: str
    line: int
    raw: str = ""


def _match_call_args(text: str, open_paren: int) -> str:
    """从 ``(`` 位置配对到闭合 ``)``，返回括号内文本。"""
    depth = 0
    in_str: Optional[str] = None
    escape = False
    for i in range(open_paren, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[open_paren + 1:i]
    return text[open_paren + 1:]


def _extract_path_from_arg(arg: str) -> Optional[str]:
    """从实参表达式提取路径；仅接受字符串/模板字面量，否则返回 None（动态 URL）。"""
    arg = arg.strip()
    # 模板字面量
    if arg.startswith("`") and arg.endswith("`"):
        inner = arg[1:-1]
        # 去掉 ${getBaseUrl()} / ${BASE_URL} 这类主机前缀
        inner = re.sub(r"^\$\{[^}]*\}", "", inner)
        return normalize_path(inner)
    # 普通字符串
    if len(arg) >= 2 and arg[0] in ("'", '"') and arg[-1] == arg[0]:
        return normalize_path(arg[1:-1])
    return None


def _method_from_args(args: str, call_name: str) -> str:
    if call_name == "EventSource":
        return "GET"
    m = re.search(r"method:\s*['\"]([A-Za-z]+)['\"]", args)
    if m:
        return m.group(1).upper()
    return DEFAULT_METHOD


def extract_frontend_calls(frontend_dir: Path) -> Tuple[List[FrontendCall], List[str]]:
    calls: List[FrontendCall] = []
    unresolved: List[str] = []
    if not frontend_dir.is_dir():
        raise FileNotFoundError(f"前端目录不存在: {frontend_dir}")
    call_re = re.compile(
        r"(?<![\w.])(" + "|".join(FRONTEND_CALLS) + r")\s*\("
    )
    for ts in sorted(frontend_dir.rglob("*")):
        if ts.suffix not in (".ts", ".tsx"):
            continue
        text = ts.read_text(encoding="utf-8-sig")
        for m in call_re.finditer(text):
            name = m.group(1)
            args = _match_call_args(text, m.end() - 1)
            if not args.strip():
                continue
            # 第一个实参：取到第一个顶层逗号
            first_arg = _split_top_level(args)[0]
            path = _extract_path_from_arg(first_arg)
            line = text.count("\n", 0, m.start()) + 1
            if path is None:
                unresolved.append(f"{ts.name}:{line} {name}(<dynamic-url>)")
                continue
            if not path.startswith("/api/"):
                # 外部 URL（天气/地理编码等）不纳入后端契约比对
                continue
            method = WRAPPER_METHODS.get(name) or _method_from_args(args, name)
            calls.append(FrontendCall(
                method=method,
                path=path,
                file=ts.name,
                line=line,
                raw=first_arg.strip()[:120],
            ))
    return calls, unresolved


def _split_top_level(args: str) -> List[str]:
    parts: List[str] = []
    depth = 0
    in_str: Optional[str] = None
    escape = False
    cur: List[str] = []
    for ch in args:
        if in_str:
            cur.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            cur.append(ch)
        elif ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur))
    return parts


# ── 场景白名单契约（第五类历史漂移：scene 键两侧不一致） ───────────────────

def extract_backend_scene_keys() -> Set[str]:
    if not SCENE_FILE.is_file():
        return set()
    text = SCENE_FILE.read_text(encoding="utf-8-sig")
    m = re.search(r"SCENE_KEYS\s*=\s*\(([^)]*)\)", text)
    if not m:
        return set()
    return set(re.findall(r"['\"]([a-z_]+)['\"]", m.group(1)))


def extract_frontend_scene_keys(frontend_dir: Path) -> Set[str]:
    keys: Set[str] = set()
    target = frontend_dir / "pages" / "AIChat.tsx"
    if not target.is_file():
        return keys
    text = target.read_text(encoding="utf-8-sig")
    keys.update(re.findall(r"key:\s*['\"]([a-z_]+)['\"]", text))
    return keys


# ── 白名单 ────────────────────────────────────────────────────────────────

def load_whitelist() -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
    """加载豁免清单。

    返回 ``(approved, pending_review)``：
    - ``approved``：已批准豁免，不判漂移；
    - ``pending_review``：待裁决疑似漂移，告警展示但不阻断门禁，
      必须附证据与待裁决方向，禁止长期滞留。
    """
    if not WHITELIST_FILE.is_file():
        return {}, {}
    try:
        data = json.loads(WHITELIST_FILE.read_text(encoding="utf-8"))
        approved = data.get("entries", data) if isinstance(data, dict) else {}
        pending = data.get("pending_review", {}) if isinstance(data, dict) else {}
        return (
            {str(k): list(v) for k, v in approved.items()},
            {str(k): list(v) for k, v in pending.items()},
        )
    except (json.JSONDecodeError, OSError) as exc:
        raise SystemExit(f"白名单文件解析失败: {WHITELIST_FILE}: {exc}")


# ── 比对主流程 ────────────────────────────────────────────────────────────

@dataclass
class Drift:
    category: str
    method: str
    path: str
    detail: str
    source: str


def compare() -> Tuple[List[Drift], List[str], Dict[str, object]]:
    backend = extract_backend_routes(ROUTES_DIR)
    backend_index: Dict[str, Set[str]] = {}
    for r in backend:
        backend_index.setdefault(r.path, set()).add(r.method)

    frontend, unresolved = extract_frontend_calls(FRONTEND_DIR)
    approved, pending_review = load_whitelist()
    exempt = {**approved, **pending_review}

    drifts: List[Drift] = []
    seen: Set[Tuple[str, str]] = set()

    for call in frontend:
        key = f"{call.method} {call.path}"
        if key in exempt:
            continue
        registered = backend_index.get(call.path)
        source = f"{call.file}:{call.line}"
        if registered is None:
            if (call.method, call.path) not in seen:
                drifts.append(Drift(
                    category="missing_route", method=call.method, path=call.path,
                    detail="前端调用的路径未在后端 routes 注册表中登记", source=source,
                ))
                seen.add((call.method, call.path))
        elif call.method not in registered:
            if (call.method, call.path) not in seen:
                drifts.append(Drift(
                    category="method_mismatch", method=call.method, path=call.path,
                    detail=f"路径已登记但方法不一致；后端方法: {sorted(registered)}",
                    source=source,
                ))
                seen.add((call.method, call.path))

    # 场景键契约
    backend_scenes = extract_backend_scene_keys()
    frontend_scenes = extract_frontend_scene_keys(FRONTEND_DIR)
    for key in sorted(frontend_scenes - backend_scenes):
        if f"scene:{key}" in exempt:
            continue
        drifts.append(Drift(
            category="scene_key_drift", method="-", path="-",
            detail=f"前端场景键 '{key}' 不在后端 SCENE_KEYS 白名单内",
            source="client/src/pages/AIChat.tsx",
        ))

    # 后端未被前端调用的路由：仅提示，不计硬漂移（可能由 Electron 主进程/调试触发）
    unused: List[str] = []
    frontend_paths = {c.path for c in frontend}
    for path, methods in sorted(backend_index.items()):
        if path not in frontend_paths:
            unused.append(f"{sorted(methods)} {path}")

    summary: Dict[str, object] = {
        "backend_routes": len(backend),
        "backend_endpoints": len(backend),
        "backend_paths": len(backend_index),
        "frontend_calls": len(frontend),
        "frontend_paths": len(frontend_paths),
        "hard_drifts": sum(1 for d in drifts if d.category in HARD_CATEGORIES),
        "approved_exempt": len(approved),
        "pending_review": len(pending_review),
        "unresolved_dynamic": len(unresolved),
        "unused_backend_routes": len(unused),
    }
    return drifts, unresolved, {
        "summary": summary,
        "unused_backend_routes": unused,
        "pending_review": pending_review,
    }


def render_text(drifts: List[Drift], unresolved: List[str],
                meta: Dict[str, object]) -> str:
    lines: List[str] = []
    s = meta["summary"]
    lines.append("== 契约比对摘要 ==")
    for k, v in s.items():
        lines.append(f"  {k}: {v}")
    if drifts:
        lines.append("")
        lines.append("== 硬漂移清单 ==")
        for d in drifts:
            lines.append(f"  [{d.category}] {d.method} {d.path}")
            lines.append(f"      {d.detail}  ({d.source})")
    else:
        lines.append("")
        lines.append("  无硬漂移。")
    pending = meta.get("pending_review") or {}
    if pending:
        lines.append("")
        lines.append("== 待复核疑似漂移（告警，不阻断门禁） ==")
        for key, reasons in pending.items():
            lines.append(f"  - {key}")
            for reason in reasons:
                lines.append(f"      {reason}")
    if unresolved:
        lines.append("")
        lines.append("== 未解析动态 URL（提示，不计漂移） ==")
        for u in unresolved:
            lines.append(f"  - {u}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="前后端接口契约静态比对")
    parser.add_argument("--json", metavar="PATH", help="把机器可读报告写入 JSON 文件")
    args = parser.parse_args(argv)

    try:
        drifts, unresolved, meta = compare()
    except (FileNotFoundError, OSError, SyntaxError) as exc:
        print(f"[contract_check] 运行错误: {exc}", file=sys.stderr)
        return 2

    report = {
        "summary": meta["summary"],
        "drifts": [d.__dict__ for d in drifts],
        "unresolved_dynamic": unresolved,
        "unused_backend_routes": meta["unused_backend_routes"],
    }
    print(render_text(drifts, unresolved, meta))

    if args.json:
        Path(args.json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    hard = [d for d in drifts if d.category in HARD_CATEGORIES]
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
