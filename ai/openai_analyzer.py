import json
import os
import re
import socket
import urllib.error
import urllib.request
from typing import Any, Dict

from dotenv import load_dotenv


OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-5.5"
DEFAULT_REQUEST_TIMEOUT_SECONDS = 180
DEFAULT_MAX_OUTPUT_TOKENS = 9000
DEFAULT_REASONING_EFFORT = "low"
REASONING_EFFORT_VALUES = set(["none", "minimal", "low", "medium", "high", "xhigh"])
MODEL_REASONING_EFFORT_FALLBACKS = {
    "gpt-5.5": {
        "minimal": "low",
    },
}
MAX_PACKAGE_CHARS = 120000
REVIEW_PROTOCOL_VERSION = "2026-07-05-structured-context-expansion-v2"
MIN_EXTRA_CONTEXT_CHECK_CATEGORIES = 2
STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS = 2
STRUCTURED_CONTEXT_EXPANSION_FIELDS = [
    "category",
    "trigger_reason",
    "comparison_target",
    "decision_effect",
    "verification",
]

EXTRA_CONTEXT_CHECK_CATALOG = [
    {
        "key": "liquidity_volume_gap",
        "label": "流动性/量能/缺口确认",
        "terms": ["流动性", "成交量", "量能", "换手", "缺口", "放量", "缩量"],
    },
    {
        "key": "valuation_earnings_sensitivity",
        "label": "估值/业绩敏感性",
        "terms": ["估值", "PE", "PB", "市盈率", "市净率", "业绩敏感", "利润弹性"],
    },
    {
        "key": "related_index_etf",
        "label": "相关 ETF/指数/同类标的",
        "terms": ["ETF", "指数", "相关标的", "同类标的", "板块指数"],
    },
    {
        "key": "sector_crowding_rotation",
        "label": "板块拥挤度/轮动持续性",
        "terms": ["拥挤", "轮动", "一致预期", "筹码", "抱团", "持续性"],
    },
    {
        "key": "policy_fx_commodity",
        "label": "政策/汇率/商品价格敏感性",
        "terms": ["政策", "汇率", "美元", "人民币", "商品价格", "原材料", "有色", "黄金", "铜", "锂"],
    },
    {
        "key": "event_realization_risk",
        "label": "事件兑现/预期差风险",
        "terms": ["兑现", "预期差", "落地", "催化", "低于预期", "高于预期"],
    },
]


def analyze_event(event):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    """Reserved hook for future event-level AI analysis.

    First-stage behavior is intentionally local-only: no network call is made here.
    Future implementations must pass only a compact event summary, not full tick streams.
    """
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return {
            "enabled": False,
            "summary": "AI 分析未启用：未从环境变量读取到 OPENAI_API_KEY。",
        }

    return {
        "enabled": False,
        "summary": "AI 分析接口已预留，但第一阶段默认不主动调用外部 API。",
        "event_type": event.get("event_type"),
        "code": event.get("code"),
    }


def ai_enabled():
    # type: () -> bool
    load_dotenv()
    flag = str(os.getenv("ASHARE_COPILOT_AI_ENABLED") or os.getenv("ASHARE_AI_ENABLED") or "").strip().lower()
    return bool(os.getenv("OPENAI_API_KEY")) and flag in ("1", "true", "yes", "on")


def analyze_decision_package(package, kind="holding_plan", enabled=None):
    # type: (Dict[str, Any], str, Any) -> Dict[str, Any]
    """Analyze a compact decision package with AI when explicitly enabled.

    This function must only receive compressed decision evidence, daily plan,
    premarket, or postmarket review summaries. It must not receive raw tick
    streams or account credentials.
    """
    load_dotenv()
    if enabled is None:
        enabled = ai_enabled()
    review_protocol = build_review_protocol(kind)
    safe_package = sanitize_decision_package(package)
    safe_package["ai_review_protocol"] = review_protocol
    prompt = build_decision_prompt(safe_package, kind=kind, review_protocol=review_protocol)
    api_key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("OPENAI_MODEL") or DEFAULT_MODEL
    request_timeout = env_int("OPENAI_REQUEST_TIMEOUT_SECONDS", DEFAULT_REQUEST_TIMEOUT_SECONDS, minimum=10)
    max_output_tokens = env_int("OPENAI_MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS, minimum=512)
    requested_reasoning_effort = env_choice("OPENAI_REASONING_EFFORT", DEFAULT_REASONING_EFFORT, REASONING_EFFORT_VALUES)
    reasoning_config = normalize_reasoning_effort_for_model(model, requested_reasoning_effort)
    reasoning_effort = str(reasoning_config.get("effective") or "")

    if not enabled:
        return {
            "enabled": False,
            "status": "disabled",
            "summary": "AI 默认关闭；设置 ASHARE_COPILOT_AI_ENABLED=1 且提供 OPENAI_API_KEY 后才会分析压缩依据包。",
            "model": model,
            "request_timeout_seconds": request_timeout,
            "max_output_tokens": max_output_tokens,
            "reasoning_effort": reasoning_effort,
            "requested_reasoning_effort": requested_reasoning_effort,
            "reasoning_effort_normalized": bool(reasoning_config.get("normalized")),
            "reasoning_effort_normalization_reason": reasoning_config.get("reason") or "",
            "kind": kind,
            "review_protocol_version": REVIEW_PROTOCOL_VERSION,
            "required_sections": review_protocol.get("required_sections"),
            "quality_gate": {
                "passed": False,
                "status": "not_run",
                "reason": "ai_disabled",
            },
            "input_characters": len(prompt),
        }
    if not api_key:
        return {
            "enabled": False,
            "status": "missing_api_key",
            "summary": "未从环境变量读取到 OPENAI_API_KEY。",
            "model": model,
            "request_timeout_seconds": request_timeout,
            "max_output_tokens": max_output_tokens,
            "reasoning_effort": reasoning_effort,
            "requested_reasoning_effort": requested_reasoning_effort,
            "reasoning_effort_normalized": bool(reasoning_config.get("normalized")),
            "reasoning_effort_normalization_reason": reasoning_config.get("reason") or "",
            "kind": kind,
            "review_protocol_version": REVIEW_PROTOCOL_VERSION,
            "required_sections": review_protocol.get("required_sections"),
            "quality_gate": {
                "passed": False,
                "status": "not_run",
                "reason": "missing_api_key",
            },
            "input_characters": len(prompt),
        }

    request_payload = {
        "model": model,
        "store": False,
        "max_output_tokens": max_output_tokens,
        "input": [
            {
                "role": "developer",
                "content": (
                    "You are AShare Copilot's portfolio decision reviewer. Use only the compact "
                    "evidence package, and clearly mark missing or stale evidence as missing. "
                    "Your job is research review, not restating local scores. Audit evidence "
                    "freshness, contradictions, counter-evidence, scenario feasibility, and at "
                    "least two distinct relevant extra cross-check categories inferred from context. Section 7 must "
                    "include structured bullets with category, trigger reason, comparison target, plan effect, "
                    "and later verification. Return Chinese "
                    "manual-review analysis only. Output the required eight Markdown headings "
                    "first and in order; sections 7 and 8 are mandatory even when token budget is "
                    "tight. Keep row detail compact, avoid tables, and summarize lower-priority "
                    "rows instead of dropping required sections. Prioritize recommended_items over "
                    "extended_review_items if space is limited. Never produce broker instructions, "
                    "executable trading commands, conditional orders, or account-control steps."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
    }
    if model_supports_reasoning(model) and reasoning_effort:
        request_payload["reasoning"] = {"effort": reasoning_effort}
    data = json.dumps(request_payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        OPENAI_RESPONSES_URL,
        data=data,
        headers={
            "Authorization": "Bearer {}".format(api_key),
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=request_timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return build_api_error_result(
            status="api_http_error",
            kind=kind,
            model=model,
            review_protocol=review_protocol,
            prompt=prompt,
            request_timeout=request_timeout,
            max_output_tokens=max_output_tokens,
            reasoning_effort=reasoning_effort,
            requested_reasoning_effort=requested_reasoning_effort,
            reasoning_config=reasoning_config,
            message="OpenAI API returned HTTP {}.".format(exc.code),
            details=read_http_error_body(exc),
        )
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        return build_api_error_result(
            status="api_timeout",
            kind=kind,
            model=model,
            review_protocol=review_protocol,
            prompt=prompt,
            request_timeout=request_timeout,
            max_output_tokens=max_output_tokens,
            reasoning_effort=reasoning_effort,
            requested_reasoning_effort=requested_reasoning_effort,
            reasoning_config=reasoning_config,
            message="OpenAI API request did not finish within the local timeout.",
            details=short_error_text(exc),
        )
    except Exception as exc:
        return build_api_error_result(
            status="api_error",
            kind=kind,
            model=model,
            review_protocol=review_protocol,
            prompt=prompt,
            request_timeout=request_timeout,
            max_output_tokens=max_output_tokens,
            reasoning_effort=reasoning_effort,
            requested_reasoning_effort=requested_reasoning_effort,
            reasoning_config=reasoning_config,
            message="OpenAI API request failed before a usable response was returned.",
            details=short_error_text(exc),
        )
    payload = json.loads(body)
    summary = extract_response_text(payload)
    quality_gate = validate_ai_review_text(summary, review_protocol)
    status = "ok" if quality_gate.get("passed") else "quality_failed"
    return {
        "enabled": True,
        "status": status,
        "kind": kind,
        "model": model,
        "request_timeout_seconds": request_timeout,
        "max_output_tokens": max_output_tokens,
        "reasoning_effort": reasoning_effort,
        "requested_reasoning_effort": requested_reasoning_effort,
        "reasoning_effort_normalized": bool(reasoning_config.get("normalized")),
        "reasoning_effort_normalization_reason": reasoning_config.get("reason") or "",
        "review_protocol_version": REVIEW_PROTOCOL_VERSION,
        "required_sections": review_protocol.get("required_sections"),
        "summary": summary,
        "quality_gate": quality_gate,
        "raw_response_id": payload.get("id"),
    }


def env_int(name, default, minimum=None, maximum=None):
    # type: (str, int, Any, Any) -> int
    try:
        value = int(str(os.getenv(name) or "").strip())
    except (TypeError, ValueError):
        value = int(default)
    if minimum is not None:
        value = max(int(minimum), value)
    if maximum is not None:
        value = min(int(maximum), value)
    return value


def env_choice(name, default, allowed):
    # type: (str, str, Any) -> str
    value = str(os.getenv(name) or default or "").strip().lower()
    if value in allowed:
        return value
    return str(default or "").strip().lower()


def model_supports_reasoning(model):
    # type: (str) -> bool
    value = str(model or "").lower()
    return value.startswith("gpt-5") or value.startswith("o")


def normalize_reasoning_effort_for_model(model, reasoning_effort):
    # type: (str, str) -> Dict[str, Any]
    """Return a model-compatible reasoning effort without reading environment state."""
    effective = str(reasoning_effort or "").strip().lower()
    model_value = str(model or "").strip().lower()
    requested = effective
    reason = ""

    for prefix, fallbacks in MODEL_REASONING_EFFORT_FALLBACKS.items():
        if model_value.startswith(prefix) and effective in fallbacks:
            effective = str(fallbacks.get(effective) or effective)
            reason = "{} does not accept reasoning.effort={}; using {}.".format(model, requested, effective)
            break

    return {
        "requested": requested,
        "effective": effective,
        "normalized": effective != requested,
        "reason": reason,
    }


def build_api_error_result(
    status,
    kind,
    model,
    review_protocol,
    prompt,
    request_timeout,
    max_output_tokens,
    reasoning_effort,
    requested_reasoning_effort,
    reasoning_config,
    message,
    details="",
):
    # type: (str, str, str, Dict[str, Any], str, int, int, str, str, Dict[str, Any], str, str) -> Dict[str, Any]
    return {
        "enabled": True,
        "status": status,
        "kind": kind,
        "model": model,
        "request_timeout_seconds": request_timeout,
        "max_output_tokens": max_output_tokens,
        "reasoning_effort": reasoning_effort,
        "requested_reasoning_effort": requested_reasoning_effort,
        "reasoning_effort_normalized": bool(reasoning_config.get("normalized")) if isinstance(reasoning_config, dict) else False,
        "reasoning_effort_normalization_reason": reasoning_config.get("reason") if isinstance(reasoning_config, dict) else "",
        "review_protocol_version": REVIEW_PROTOCOL_VERSION,
        "required_sections": review_protocol.get("required_sections"),
        "summary": "{} {}".format(message, details).strip(),
        "quality_gate": {
            "passed": False,
            "status": "not_run",
            "reason": status,
        },
        "input_characters": len(prompt),
        "raw_response_id": None,
    }


def read_http_error_body(exc):
    # type: (urllib.error.HTTPError) -> str
    try:
        body = exc.read().decode("utf-8", errors="replace")
    except Exception:
        body = ""
    return body[:1200]


def short_error_text(exc):
    # type: (BaseException) -> str
    text = str(exc or "").strip()
    return text[:500]


def build_review_protocol(kind="holding_plan"):
    # type: (str) -> Dict[str, Any]
    required_sections = [
        "1. 核心结论与置信度",
        "2. 证据互证矩阵",
        "3. 反证、冲突与缺口",
        "4. 今日人工情景计划",
        "5. 点位与仓位约束复核",
        "6. 盘后学习与下一次权重调整",
        "7. 仍需补充的数据",
        "8. 边界声明",
    ]
    kind_focus = {
        "premarket_brief": [
            "判断盘前市场/行业/公司线索是否足以支撑当天情景假设。",
            "把外部新闻、行业大盘、历史价格位置和冻结持仓计划相互对照。",
            "指出哪些盘前假设必须等开盘/成交量/板块确认后才成立。",
        ],
        "premarket_holding_plan": [
            "逐条审稿推荐持仓、扩展复核、买入/止盈/风控点位和仓位上限。",
            "如果包含 point_basis，逐项审买入、止盈/做T、风控点位是否被历史盘面、行业/大盘、国际/新闻、公司事件、委托/成交和复盘记忆共同支持。",
            "判断做T、补仓、减仓、等待场景的前提、失效条件和复盘指标。",
            "区分推荐持仓、扩展复核、纯持仓风控、观察池样本，不把样本当仓位建议。",
        ],
        "postmarket_review": [
            "对照盘前形成原因、日内价格/提醒/活动证据，判断情景是否被验证或推翻。",
            "识别成功、失败、未触发、证据不足四类结果，并给出下一次权重调整建议。",
            "只把 AI 复核后的正式样本作为学习建议，不把草稿或缺证据结论当作训练事实。",
        ],
        "research_source_review": [
            "审查 RSS/外部线索和结构化 research_notes 是否足以作为研究上下文，而不是最终事实。",
            "把宏观/国际、行业/大盘、公司事件、价格位置、活动证据缺口和记忆缺口相互对照。",
            "指出哪些线索可以进入盘前 AI 审稿上下文，哪些必须降级为待核实缺口或噪声。",
        ],
    }
    return {
        "version": REVIEW_PROTOCOL_VERSION,
        "language": "zh-CN",
        "role": "AI 只做压缩证据包的研究审稿和人工复核建议，不做交易执行。",
        "core_principles": [
            "不能只复述本地分数、排序、扫描价或仓位数字；必须解释证据之间如何互证或冲突。",
            "用户列举的历史交易记录、盘面、行业、大盘、国际信息、公司业绩报告只是最低要求；必须根据上下文主动补充至少两个不同类别的额外相关对照。",
            "缺失、过期、日期不匹配、未映射的证据是缺口，不是支持依据。",
            "每个具体建议都必须包含支持依据、反证或缺口、失效条件、盘后要验证什么。",
            "所有输出都是人工复核建议，禁止生成下单、撤单、条件单、券商操作或自动执行步骤。",
        ],
        "required_cross_checks": [
            "公司事件/业绩报告 对照 当前股价位置、估值压力、止盈/风控点位。",
            "新闻/风险/国际市场 对照 当前股价位置、行业敏感度和当日情景。",
            "股价变化/历史盘面 对照 新闻、行业、公司事件能否解释该变化。",
            "行业/大盘/板块结构 对照 个股强弱、成交量和趋势持续性。",
            "只读委托/成交活动 对照 当前持仓、可卖数量、计划股数和执行过程。",
            "历史复盘/交易记忆 对照 当前入选理由、是否重复旧错误或验证旧优势。",
            "AI 主动补充至少两个不同类别的上下文相关额外对照，并说明为什么需要它们。",
        ],
        "required_sections": required_sections,
        "output_rules": [
            "必须按 required_sections 的顺序输出 Markdown 小标题。",
            "每个重要标的或场景都要写明：支持依据、反证/缺口、失效条件、盘后验证项。",
            "如果证据包没有某类数据，必须写“缺失/过期/日期不匹配”，不能编造。",
            "不得输出真实交易指令、券商菜单路径、自动化命令、条件单或账户控制建议。",
            "必须先完整输出 1 到 8 的全部章节，再展开较长的个股明细；第 7 和第 8 节不能省略。",
            "正文保持精简，不使用 Markdown 表格；空间不足时压缩低优先级标的，而不是删章节。",
        ],
        "extra_context_check_catalog": [
            {"key": item["key"], "label": item["label"]} for item in EXTRA_CONTEXT_CHECK_CATALOG
        ],
        "extra_context_check_min_required": MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
        "structured_context_expansion": {
            "required": True,
            "min_items": STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
            "required_fields": STRUCTURED_CONTEXT_EXPANSION_FIELDS,
            "line_format": "category | trigger_reason | comparison_target | decision_effect | verification",
            "policy": (
                "AI must not merely name extra categories. Each extra check must explain why it is relevant "
                "to the current package, what it compares against, how it affects the manual plan, and what "
                "must be verified later."
            ),
        },
        "kind_focus": kind_focus.get(kind, [
            "审查证据是否足以支撑本地计划。",
            "指出冲突、缺口、失效条件和后续学习建议。",
        ]),
    }


def build_decision_prompt(package, kind="holding_plan", review_protocol=None):
    # type: (Dict[str, Any], str, Any) -> str
    protocol = review_protocol if isinstance(review_protocol, dict) else build_review_protocol(kind)
    safe_json = dump_package_for_prompt(package)
    if len(safe_json) > MAX_PACKAGE_CHARS:
        safe_json = safe_json[:MAX_PACKAGE_CHARS] + "\n...TRUNCATED..."
    sections = protocol.get("required_sections") or []
    checks = protocol.get("required_cross_checks") or []
    focus = protocol.get("kind_focus") or []
    extra_catalog = protocol.get("extra_context_check_catalog") or []
    try:
        extra_min = int(protocol.get("extra_context_check_min_required") or MIN_EXTRA_CONTEXT_CHECK_CATEGORIES)
    except (TypeError, ValueError):
        extra_min = MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
    structured = protocol.get("structured_context_expansion") if isinstance(protocol.get("structured_context_expansion"), dict) else {}
    try:
        structured_min = int(structured.get("min_items") or STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS)
    except (TypeError, ValueError):
        structured_min = STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS
    return (
        "结构化主动扩展硬要求: 第 7 节至少 {structured_min} 条；每条必须包含类别、触发原因、对照对象、对计划影响、需补证/盘后验证。\n"
        "任务类型: {kind}\n"
        "审稿协议版本: {version}\n"
        "AI 主动扩展最低要求: 至少 {extra_min} 类具体额外对照。\n"
        "你的任务不是复述程序排序，而是做研究审稿。请基于压缩依据包，判断本地计划是否被多源证据支持、被哪些证据反驳、哪些数据缺失或过期。\n\n"
        "必须使用以下输出章节，且按顺序输出：\n{sections}\n\n"
        "必须执行并显式讨论的交叉验证：\n{checks}\n\n"
        "本任务特别关注：\n{focus}\n\n"
        "硬性要求：\n"
        "- 不要只说“本地评分高/低”“价格接近某点位”；必须说明历史盘面、行业/大盘、国际/新闻、公司业绩事件、只读委托/成交、复盘记忆之间如何互证或冲突。\n"
        "- 用户列举的因素只是最低清单。你必须额外提出至少 {extra_min} 个不同类别、且能从当前证据包推导出的相关检查，例如流动性、估值/业绩敏感性、板块拥挤度、相关 ETF/指数、缺口/放量确认、事件兑现风险等。\n"
        "- 第 7 节必须写成结构化清单，每条用这个格式：“类别: ... | 触发原因: ... | 对照对象: ... | 对计划影响: ... | 需补证/盘后验证: ...”。只写“额外检查流动性”不够，必须说明为什么是今天这个证据包需要的对照。\n"
        "- 对每个重要标的或情景，必须写：支持依据；反证/缺口；什么条件下观点失效；盘后应该验证什么。\n"
        "- 如果包含 point_basis，必须逐项审查买入、止盈/做T、风控点位的依据优先级、互证、冲突、缺口和失效条件；不能只按价格距离或可用资金判断。\n"
        "- 如果包含 scenario_plan，逐项评估做T、补仓、止盈/降仓、风控、等待的可行性、前提、失败后果和复盘指标。\n"
        "- 如果包含 scenario_review_targets，判断哪些盘前假设被验证、被推翻、未触发或证据不足，并说明哪些样本应影响下一次权重。\n"
        "- 缺失、过期、日期不匹配、未映射证据必须标为缺口，不能当作支持依据。\n"
        "- 展开个股明细前，必须先按顺序写完 1 到 8 的全部章节；第 7 和第 8 节必须出现，空间不足时用一段话压缩低优先级标的。\n"
        "- 回答要精简，不使用 Markdown 表格；每个章节优先用短要点。\n"
        "- 只给人工观察、复核、等待、记录、降级/升级优先级等建议；禁止输出下单、撤单、条件单、券商操作、自动化命令或账户控制步骤。\n\n"
        "压缩依据包:\n{payload}"
    ).format(
        kind=kind,
        version=protocol.get("version") or REVIEW_PROTOCOL_VERSION,
        extra_min=extra_min,
        structured_min=structured_min,
        sections="\n".join("- {}".format(item) for item in sections),
        checks="\n".join("- {}".format(item) for item in checks),
        extra_catalog="\n".join("- {label}".format(**item) for item in extra_catalog),
        focus="\n".join("- {}".format(item) for item in focus),
        payload=safe_json,
    )


def dump_package_for_prompt(package):
    # type: (Dict[str, Any]) -> str
    return json.dumps(package, ensure_ascii=False, sort_keys=False, separators=(",", ":"))


def validate_ai_review_text(text, review_protocol):
    # type: (str, Dict[str, Any]) -> Dict[str, Any]
    """Check whether an AI review is strong enough to become an official gate.

    This is deliberately a conservative structure check. It does not judge
    investment quality, but it prevents a generic model response from passing
    strict workflows merely because the API call succeeded.
    """
    content = str(text or "").strip()
    normalized = normalize_review_text(content)
    sections = review_protocol.get("required_sections") if isinstance(review_protocol, dict) else []
    missing_sections = []
    matched_sections = []
    for section in sections or []:
        if review_section_present(normalized, section):
            matched_sections.append(section)
        else:
            missing_sections.append(section)

    evidence_families = [
        {
            "key": "company_events",
            "label": "公司事件/业绩报告",
            "terms": ["公司", "业绩", "公告", "事件", "财报"],
        },
        {
            "key": "news_global_risk",
            "label": "新闻/国际/风险",
            "terms": ["新闻", "国际", "海外", "风险", "外部"],
        },
        {
            "key": "sector_market",
            "label": "行业/大盘/板块",
            "terms": ["行业", "大盘", "板块", "指数", "ETF"],
        },
        {
            "key": "price_history",
            "label": "股价/历史盘面",
            "terms": ["股价", "价格", "历史", "盘面", "趋势"],
        },
        {
            "key": "activity",
            "label": "委托/成交/交易记录",
            "terms": ["委托", "成交", "交易记录", "活动", "可卖"],
        },
        {
            "key": "memory_learning",
            "label": "复盘/记忆/学习",
            "terms": ["复盘", "记忆", "学习", "权重", "样本"],
        },
    ]
    matched_families = []
    missing_families = []
    for family in evidence_families:
        if any(term in content for term in family["terms"]):
            matched_families.append(family["key"])
        else:
            missing_families.append(family["label"])

    structured_context_expansion_items = extract_structured_context_expansion_items(content)
    matched_catalog_extra_context_checks = match_extra_context_checks(content)
    matched_dynamic_extra_context_checks = dynamic_context_check_keys(structured_context_expansion_items)
    matched_extra_context_checks = merge_unique(
        matched_catalog_extra_context_checks + matched_dynamic_extra_context_checks
    )
    try:
        extra_min = int(review_protocol.get("extra_context_check_min_required") or MIN_EXTRA_CONTEXT_CHECK_CATEGORIES)
    except (TypeError, ValueError):
        extra_min = MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
    structured = review_protocol.get("structured_context_expansion") if isinstance(review_protocol, dict) else {}
    structured = structured if isinstance(structured, dict) else {}
    try:
        structured_min = int(structured.get("min_items") or STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS)
    except (TypeError, ValueError):
        structured_min = STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS
    extra_check_count = len(matched_extra_context_checks)
    structured_context_count = len(structured_context_expansion_items)
    missing_extra_context_checks = [
        item["label"] for item in EXTRA_CONTEXT_CHECK_CATALOG
        if item["key"] not in matched_extra_context_checks
    ]

    checks = {
        "specific_extra_context_check_named": extra_check_count >= 1,
        "specific_extra_context_check_min_met": extra_check_count >= extra_min,
        "structured_context_expansion_min_met": structured_context_count >= structured_min,
        "structured_context_expansion_fields_present": structured_context_count >= structured_min,
        "required_sections_present": len(missing_sections) == 0,
        "cross_evidence_discussed": contains_any(content, ["互证", "交叉", "对照", "相互验证"]),
        "counter_evidence_or_gaps_discussed": contains_any(content, ["反证", "冲突", "缺口", "缺失", "过期", "日期不匹配", "反驳"]),
        "enough_evidence_families_discussed": len(matched_families) >= 4,
        "extra_context_check_present": contains_any(content, ["额外", "主动补充", "补充检查", "另一个", "还需要检查", "进一步检查"]) or structured_context_count >= structured_min,
        "manual_boundary_present": contains_any(content, ["人工", "不是交易指令", "不构成交易", "不得下单", "禁止下单", "不自动执行"]),
        "learning_loop_present": contains_any(content, ["盘后", "复盘", "学习", "权重", "下一次"]),
    }
    failed_checks = [key for key, passed in checks.items() if not passed]
    passed = bool(content) and len(failed_checks) == 0
    return {
        "passed": passed,
        "status": "passed" if passed else "failed",
        "protocol_version": REVIEW_PROTOCOL_VERSION,
        "matched_sections": matched_sections,
        "missing_sections": missing_sections,
        "matched_evidence_families": matched_families,
        "missing_evidence_families": missing_families,
        "matched_extra_context_checks": matched_extra_context_checks,
        "matched_catalog_extra_context_checks": matched_catalog_extra_context_checks,
        "matched_dynamic_extra_context_checks": matched_dynamic_extra_context_checks,
        "missing_extra_context_checks": missing_extra_context_checks,
        "extra_context_check_count": extra_check_count,
        "extra_context_check_min_required": extra_min,
        "structured_context_expansion_items": structured_context_expansion_items,
        "structured_context_expansion_count": structured_context_count,
        "structured_context_expansion_min_required": structured_min,
        "structured_context_expansion_required_fields": STRUCTURED_CONTEXT_EXPANSION_FIELDS,
        "checks": checks,
        "failed_checks": failed_checks,
        "reason": "ai_review_passed_protocol_quality_gate" if passed else "ai_review_did_not_satisfy_required_protocol",
    }


def review_section_present(normalized_text, section):
    # type: (str, str) -> bool
    normalized_section = normalize_review_text(section)
    short_section = strip_section_number(normalized_section)
    return bool(
        normalized_section and normalized_section in normalized_text
        or short_section and short_section in normalized_text
    )


def normalize_review_text(value):
    # type: (str) -> str
    text = str(value or "")
    for char in "#*_`> \t\r\n":
        text = text.replace(char, "")
    return text


def strip_section_number(value):
    # type: (str) -> str
    text = str(value or "")
    while text and (text[0].isdigit() or text[0] in ".、:：)）-"):
        text = text[1:]
    return text


def contains_any(text, terms):
    # type: (str, Any) -> bool
    value = str(text or "")
    return any(str(term) in value for term in terms)


def match_extra_context_checks(text):
    # type: (str) -> Any
    value = str(text or "")
    markers = ["额外", "主动补充", "补充检查", "另一个", "还需要检查", "进一步检查"]
    matched = []
    for item in EXTRA_CONTEXT_CHECK_CATALOG:
        key = item.get("key")
        label = str(item.get("label") or "")
        terms = [str(term) for term in item.get("terms") or []]
        label_present = bool(label and label in value)
        marker_term_present = False
        for marker in markers:
            start = value.find(marker)
            while start >= 0:
                window = value[max(0, start - 50): start + 140]
                if any(term and term in window for term in terms):
                    marker_term_present = True
                    break
                start = value.find(marker, start + len(marker))
            if marker_term_present:
                break
        if key and (label_present or marker_term_present):
            matched.append(key)
    return matched


def extract_structured_context_expansion_items(text):
    # type: (str) -> Any
    value = str(text or "")
    items = []
    for raw_line in value.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        fields = structured_context_fields_in_line(line)
        required = set(STRUCTURED_CONTEXT_EXPANSION_FIELDS)
        if required.issubset(set(fields)):
            category = extract_structured_context_category(line)
            items.append({
                "category": category,
                "fields": fields,
                "field_values": structured_context_field_values(line),
                "text": compact_line(line, 520),
            })
    return items


def extract_structured_context_category(line):
    # type: (str) -> str
    value = str(line or "")
    match = re.search(r"(?:类别|category)\s*[:：]\s*([^|；;，,]+)", value, flags=re.IGNORECASE)
    if not match:
        return ""
    return compact_line(match.group(1), 80)


def dynamic_context_check_keys(items):
    # type: (Any) -> Any
    result = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        category = str(item.get("category") or "").strip()
        if not category:
            continue
        key = "dynamic:" + category
        if key not in result:
            result.append(key)
    return result


def merge_unique(values):
    # type: (Any) -> Any
    result = []
    for value in values or []:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def structured_context_fields_in_line(line):
    # type: (str) -> Any
    value = str(line or "")
    field_markers = {
        "category": ["类别", "类型", "category"],
        "trigger_reason": ["触发原因", "为什么", "原因", "trigger reason"],
        "comparison_target": ["对照对象", "对照标的", "对照", "comparison target"],
        "decision_effect": ["对计划影响", "计划影响", "影响", "decision effect", "plan effect"],
        "verification": ["需补证", "盘后验证", "后续验证", "verification"],
    }
    result = []
    lower = value.lower()
    for key, markers in field_markers.items():
        for marker in markers:
            if marker and (marker in value or marker.lower() in lower):
                result.append(key)
                break
    return result


def structured_context_field_values(line):
    # type: (str) -> Dict[str, str]
    pieces = [clean_structured_piece(piece) for piece in str(line or "").split("|")]
    keys = [
        "category",
        "trigger_reason",
        "comparison_target",
        "decision_effect",
        "verification",
    ]
    values = {}
    for index, key in enumerate(keys):
        if index < len(pieces):
            values[key] = structured_value_after_colon(pieces[index])
    return values


def clean_structured_piece(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    while text.startswith("-") or text.startswith("*") or text.startswith(" "):
        text = text[1:].strip()
    return text


def structured_value_after_colon(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    for marker in (":", "\uff1a"):
        if marker in text:
            return text.split(marker, 1)[1].strip()
    return text


def compact_line(value, limit):
    # type: (Any, int) -> str
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= limit:
        return text
    return text[: max(0, int(limit) - 3)] + "..."


def sanitize_decision_package(package):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(package, dict):
        return {}
    blocked_keys = set([
        "raw_data_json",
        "raw_tick",
        "ticks",
        "password",
        "token",
        "cookie",
        "api_key",
        "account_id",
        "full_account_id",
    ])
    return _sanitize_value(package, blocked_keys)


def _sanitize_value(value, blocked_keys):
    # type: (Any, Any) -> Any
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            key_text = str(key).lower()
            if (
                key_text in blocked_keys
                or "password" in key_text
                or "token" in key_text
                or "cookie" in key_text
                or "api_key" in key_text
            ):
                continue
            result[key] = _sanitize_value(item, blocked_keys)
        return result
    if isinstance(value, list):
        return [_sanitize_value(item, blocked_keys) for item in value[:80]]
    if isinstance(value, str):
        return value[:2000]
    return value


def extract_response_text(payload):
    # type: (Dict[str, Any]) -> str
    if not isinstance(payload, dict):
        return ""
    if payload.get("output_text"):
        return str(payload.get("output_text"))
    parts = []
    for item in payload.get("output") or []:
        if not isinstance(item, dict):
            continue
        for content in item.get("content") or []:
            if isinstance(content, dict) and content.get("text"):
                parts.append(str(content.get("text")))
    return "\n".join(parts).strip()
