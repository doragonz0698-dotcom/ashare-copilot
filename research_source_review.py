import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

import yaml

from ai.openai_analyzer import analyze_decision_package
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso, china_now_text


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_RESEARCH_NOTES = PROJECT_DIR / "research_notes.yaml"
DEFAULT_EXTERNAL_NOTES = PROJECT_DIR / "reports" / "external_notes" / "external-notes-latest.yaml"
DEFAULT_GAP_REPORT = PROJECT_DIR / "reports" / "research_gaps" / "research-gaps-recommended-latest.yaml"
DEFAULT_DECISION_BASIS = PROJECT_DIR / "reports" / "decision_basis" / "decision-basis-recommended-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "research_sources" / "research-source-review-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "research_sources" / "research-source-review-latest.md"
REVIEW_STATUS_OK = "ai_reviewed_research_source"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    research_notes = load_yaml(args.research_notes)
    external_notes = load_yaml(args.external_notes)
    gap_report = load_yaml(args.gap_report)
    decision_basis = load_yaml(args.decision_basis)
    package = build_compact_review_package(research_notes, external_notes, gap_report, decision_basis, args)
    ai_review = analyze_decision_package(package, kind="research_source_review", enabled=bool(args.ai))
    status = review_status(ai_review, bool(args.ai))
    output = {
        "generated_at": china_now_iso(),
        "generated_at_text": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "review_status": status,
        "review_status_label": review_status_label(status),
        "source_paths": {
            "research_notes": str(Path(args.research_notes)),
            "external_notes": str(Path(args.external_notes)),
            "gap_report": str(Path(args.gap_report)),
            "decision_basis": str(Path(args.decision_basis)),
        },
        "safety": {
            "read_only": True,
            "calls_ai": bool(args.ai),
            "qmt_account_read": False,
            "raw_tick_stream_sent": False,
            "broker_action": False,
            "credentials_sent": False,
            "updates_research_notes_metadata_only": bool(args.update_research_notes and status == REVIEW_STATUS_OK),
        },
        "compact_package_summary": summarize_package(package),
        "ai_review": ai_review,
        "policy": {
            "not_final_truth": True,
            "meaning": (
                "AI review upgrades the structured RSS notes into reviewed research context only. "
                "It does not verify every source as final truth and does not replace price, sector, "
                "company-report, QMT activity, or postmarket learning evidence."
            ),
        },
    }
    write_yaml(args.output, output)
    write_text(args.markdown, render_markdown(output))
    if args.update_research_notes and status == REVIEW_STATUS_OK:
        update_research_notes_metadata(args.research_notes, output, args.output)
    if args.require_ai and status != REVIEW_STATUS_OK:
        print("research source review failed strict AI gate: {}".format(status))
        print("report: {}".format(args.output))
        return 1
    print("research source review written: {}".format(args.output))
    print("status={} ai_status={}".format(status, ai_review.get("status") or "--"))
    if args.update_research_notes and status == REVIEW_STATUS_OK:
        print("research_notes metadata updated: {}".format(args.research_notes))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Review structured research-source notes with a compact AI package")
    parser.add_argument("--research-notes", default=str(DEFAULT_RESEARCH_NOTES))
    parser.add_argument("--external-notes", default=str(DEFAULT_EXTERNAL_NOTES))
    parser.add_argument("--gap-report", default=str(DEFAULT_GAP_REPORT))
    parser.add_argument("--decision-basis", default=str(DEFAULT_DECISION_BASIS))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN))
    parser.add_argument("--max-notes", type=int, default=16)
    parser.add_argument("--max-gaps", type=int, default=5)
    parser.add_argument("--max-basis-items", type=int, default=4)
    parser.add_argument("--ai", action="store_true", help="Call OpenAI through the safe compact package path")
    parser.add_argument("--require-ai", action="store_true", help="Return non-zero unless AI review passes")
    parser.add_argument("--update-research-notes", action="store_true", help="Mark research_notes.yaml metadata as AI reviewed when strict review passes")
    return parser.parse_args()


def load_yaml(path):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def write_yaml(path, data):
    # type: (Any, Dict[str, Any]) -> None
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def write_text(path, text):
    # type: (Any, str) -> None
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def build_compact_review_package(research_notes, external_notes, gap_report, decision_basis, args):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], argparse.Namespace) -> Dict[str, Any]
    research_metadata = dict_value(research_notes.get("metadata"))
    external_metadata = dict_value(external_notes.get("metadata"))
    gap_counts = dict_value(gap_report.get("counts"))
    basis_summary = dict_value(decision_basis.get("summary"))
    return {
        "package_type": "research_source_review",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "source_status": {
            "research_notes_review_status": research_metadata.get("review_status") or "",
            "research_notes_not_final_truth": bool(research_metadata.get("not_final_truth")),
            "research_notes_source_generated_at": research_metadata.get("source_generated_at") or "",
            "external_notes_generated_at": external_metadata.get("generated_at") or "",
            "external_notes_source": external_metadata.get("source") or "",
            "gap_report_generated_at": dict_value(gap_report.get("metadata")).get("generated_at") or "",
            "decision_basis_status": basis_summary.get("decision_status") or "",
        },
        "source_counts": {
            "research_notes": count_research_notes(research_notes),
            "external_notes": count_external_notes(external_notes),
            "gap_report": {
                "total": int_value(gap_counts.get("total")),
                "by_category": dict_value(gap_counts.get("by_category")),
                "by_status": dict_value(gap_counts.get("by_status")),
            },
        },
        "review_policy": {
            "ai_review_target": "source_context_quality_not_final_fact_verification",
            "not_final_truth_must_remain_visible": True,
            "missing_qmt_activity_must_remain_gap": True,
            "rss_items_are_research_clues": True,
            "broker_action_allowed": False,
        },
        "selected_research_notes": select_research_notes(research_notes, args.max_notes),
        "research_gap_queue": compact_work_queue(gap_report, args.max_gaps),
        "decision_basis_items": compact_decision_basis_items(decision_basis, args.max_basis_items),
        "required_review_questions": [
            "哪些 RSS/研究笔记可以作为宏观、行业、公司或风险上下文进入盘前复核？",
            "哪些线索因为来源、时效、映射、噪声或缺少价格/行业对照而只能降级为待核实？",
            "公司/行业/国际新闻与特定价格位置、买入/止盈/风控点位之间是否有互证或冲突？",
            "QMT 当前日和历史委托/成交证据缺失时，哪些判断必须保留为缺口？",
            "AI 需要主动补充哪些没有被本地程序列出的额外对照？",
        ],
        "safety": {
            "qmt_account_read": False,
            "raw_tick_streams_included": False,
            "credentials_included": False,
            "broker_action": False,
            "compact_package_only": True,
        },
    }


def count_research_notes(data):
    # type: (Dict[str, Any]) -> Dict[str, int]
    items = list_value(data.get("items"))
    counts = {"items": len(items), "company": 0, "sector": 0, "macro": 0, "risk": 0, "neutral": 0}
    for item in items:
        if not isinstance(item, dict):
            continue
        category = str(item.get("category") or "neutral").strip().lower()
        if category not in counts:
            category = "neutral"
        counts[category] += 1
    return counts


def count_external_notes(data):
    # type: (Dict[str, Any]) -> Dict[str, int]
    return {
        "us_market": len(list_value(data.get("us_market"))),
        "sectors": len(list_value(data.get("sectors"))),
        "companies": len(list_value(data.get("companies"))),
        "risks": len(list_value(data.get("risks"))),
    }


def select_research_notes(data, limit):
    # type: (Dict[str, Any], int) -> List[Dict[str, Any]]
    items = [item for item in list_value(data.get("items")) if isinstance(item, dict)]
    buckets = ["company", "sector", "macro", "risk", "neutral"]
    selected = []  # type: List[Dict[str, Any]]
    seen = set()
    per_bucket = max(2, int(limit / max(1, len(buckets))))
    for bucket in buckets:
        count = 0
        for item in items:
            if len(selected) >= limit:
                break
            if count >= per_bucket:
                break
            if str(item.get("category") or "neutral").strip().lower() != bucket:
                continue
            key = str(item.get("id") or item.get("subject") or item.get("summary") or "")
            if key in seen:
                continue
            seen.add(key)
            selected.append(compact_research_note(item))
            count += 1
    if len(selected) < limit:
        for item in items:
            if len(selected) >= limit:
                break
            key = str(item.get("id") or item.get("subject") or item.get("summary") or "")
            if key in seen:
                continue
            seen.add(key)
            selected.append(compact_research_note(item))
    return selected


def compact_research_note(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "id": short(item.get("id"), 80),
        "category": short(item.get("category"), 30),
        "evidence_type": short(item.get("evidence_type"), 80),
        "code": short(item.get("code"), 20),
        "name": short(item.get("name"), 40),
        "subject": short(item.get("subject"), 100),
        "summary": short(item.get("summary"), 220),
        "direction": short(item.get("direction"), 30),
        "confidence": short(item.get("confidence"), 30),
        "published_at": short(item.get("published_at"), 80),
        "source": short(item.get("source"), 80),
        "related_codes": list_value(item.get("related_codes"))[:8],
        "related_sectors": list_value(item.get("related_sectors"))[:8],
        "ai_questions": [short(value, 120) for value in list_value(item.get("ai_questions"))[:2]],
    }


def compact_work_queue(gap_report, limit):
    # type: (Dict[str, Any], int) -> List[Dict[str, Any]]
    result = []
    for item in list_value(gap_report.get("work_queue"))[:limit]:
        if not isinstance(item, dict):
            continue
        result.append({
            "code": short(item.get("code"), 20),
            "name": short(item.get("name"), 40),
            "plan_layer": short(item.get("plan_layer"), 40),
            "plan_rank": item.get("plan_rank"),
            "todo_count": item.get("todo_count"),
            "blocking_score": item.get("blocking_score"),
            "categories": dict_value(item.get("categories")),
            "statuses": dict_value(item.get("statuses")),
            "waiting_on": [short(value, 120) for value in list_value(item.get("waiting_on"))[:4]],
            "top_gaps": [short(value, 120) for value in list_value(item.get("top_gaps"))[:4]],
            "immediate_research_actions": [
                short(value, 120) for value in list_value(item.get("immediate_research_actions"))[:4]
            ],
        })
    return result


def compact_decision_basis_items(decision_basis, limit):
    # type: (Dict[str, Any], int) -> List[Dict[str, Any]]
    result = []
    for key in ("recommended_items", "items", "rows"):
        values = list_value(decision_basis.get(key))
        if not values:
            continue
        for item in values[:limit]:
            if not isinstance(item, dict):
                continue
            result.append({
                "code": short(item.get("code"), 20),
                "name": short(item.get("name"), 40),
                "role": short(item.get("role") or item.get("plan_layer"), 50),
                "rank": item.get("rank") or item.get("plan_rank"),
                "plan_reason": short(item.get("plan_reason") or item.get("reason"), 180),
                "basis_summary": short(item.get("basis_summary") or item.get("evidence_summary"), 180),
                "cross_evidence_summary": short(item.get("cross_evidence_summary"), 180),
            })
            if len(result) >= limit:
                return result
        if result:
            break
    return result


def review_status(ai_review, ai_requested):
    # type: (Dict[str, Any], bool) -> str
    if not ai_requested:
        return "local_research_source_review_draft"
    quality = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    if ai_review.get("status") == "ok" and quality.get("passed") is True:
        return REVIEW_STATUS_OK
    return "ai_review_failed"


def review_status_label(status):
    # type: (str) -> str
    if status == REVIEW_STATUS_OK:
        return "AI reviewed research context"
    if status == "local_research_source_review_draft":
        return "Local draft; AI not requested"
    return "AI review failed quality gate"


def summarize_package(package):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    counts = dict_value(package.get("source_counts"))
    research = dict_value(counts.get("research_notes"))
    external = dict_value(counts.get("external_notes"))
    gaps = dict_value(counts.get("gap_report"))
    return {
        "research_note_items": research.get("items", 0),
        "research_company": research.get("company", 0),
        "research_sector": research.get("sector", 0),
        "research_macro": research.get("macro", 0),
        "research_risk": research.get("risk", 0),
        "external_macro": external.get("us_market", 0),
        "external_sector": external.get("sectors", 0),
        "external_company": external.get("companies", 0),
        "external_risk": external.get("risks", 0),
        "gap_total": gaps.get("total", 0),
        "selected_notes": len(list_value(package.get("selected_research_notes"))),
        "gap_queue_items": len(list_value(package.get("research_gap_queue"))),
        "basis_items": len(list_value(package.get("decision_basis_items"))),
    }


def update_research_notes_metadata(path, review_output, report_path):
    # type: (Any, Dict[str, Any], Any) -> None
    target = Path(path)
    data = load_yaml(target)
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    previous_status = metadata.get("review_status") or ""
    metadata.update({
        "review_status": REVIEW_STATUS_OK,
        "review_status_previous": previous_status,
        "not_final_truth": True,
        "ai_review_status": "ok",
        "ai_reviewed_at": review_output.get("generated_at") or china_now_iso(),
        "ai_review_report": str(Path(report_path)),
        "ai_review_protocol": (((review_output.get("ai_review") or {}).get("quality_gate") or {}).get("protocol_version") or ""),
        "ai_review_policy": (
            "Reviewed as compact research context only. RSS notes remain non-final clues and must be cross-checked "
            "against price, sector, company reports, QMT activity evidence, and postmarket learning."
        ),
    })
    data["metadata"] = metadata
    write_yaml(target, data)


def render_markdown(output):
    # type: (Dict[str, Any]) -> str
    summary = dict_value(output.get("compact_package_summary"))
    ai_review = dict_value(output.get("ai_review"))
    quality = dict_value(ai_review.get("quality_gate"))
    lines = [
        "# Research Source Review",
        "",
        "- Generated: `{}` ({})".format(output.get("generated_at_text") or output.get("generated_at"), CHINA_TIME_LABEL),
        "- Status: `{}` / `{}`".format(output.get("review_status"), output.get("review_status_label")),
        "- AI status: `{}` / quality `{}`".format(ai_review.get("status") or "--", quality.get("status") or "--"),
        "- Research notes: `{}` items; company `{}`, sector `{}`, macro `{}`, risk `{}`".format(
            summary.get("research_note_items", 0),
            summary.get("research_company", 0),
            summary.get("research_sector", 0),
            summary.get("research_macro", 0),
            summary.get("research_risk", 0),
        ),
        "- External notes: macro `{}`, sector `{}`, company `{}`, risk `{}`".format(
            summary.get("external_macro", 0),
            summary.get("external_sector", 0),
            summary.get("external_company", 0),
            summary.get("external_risk", 0),
        ),
        "- Research gaps: `{}` total; compact queue `{}`".format(
            summary.get("gap_total", 0),
            summary.get("gap_queue_items", 0),
        ),
        "",
        "## Safety",
        "",
        "- Read-only: `true`",
        "- QMT account read: `false`",
        "- Raw tick stream sent: `false`",
        "- Broker action: `false`",
        "- Credentials sent: `false`",
        "",
        "## AI Review",
        "",
        str(ai_review.get("summary") or "AI review was not requested."),
        "",
        "## Policy",
        "",
        "This review upgrades RSS-derived notes only into reviewed research context. It does not make every RSS item final truth and it does not close QMT activity or historical activity gaps.",
        "",
    ]
    return "\n".join(lines)


def dict_value(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_value(value):
    # type: (Any) -> List[Any]
    if isinstance(value, list):
        return value
    return []


def int_value(value):
    # type: (Any) -> int
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def short(value, limit):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


if __name__ == "__main__":
    raise SystemExit(main())
