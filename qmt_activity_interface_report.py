import argparse
import inspect
import os
import re
from pathlib import Path
from typing import Any, Dict, List

import yaml

from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_QMT_ROOT = Path(r"D:\DFZQxtqmt_client_real_win64")
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_failure" / "qmt-activity-interface-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_failure" / "qmt-activity-interface-latest.md"

READ_METHOD_NAMES = (
    "query_account_infos",
    "query_stock_asset",
    "query_stock_positions",
    "query_stock_orders",
    "query_stock_trades",
)
ACTIVITY_TOKENS = (
    "order",
    "trade",
    "entrust",
    "fill",
    "deal",
    "委托",
    "成交",
    "报单",
)
HISTORY_TOKENS = (
    "history",
    "histor",
    "range",
    "date",
    "begin",
    "start",
    "from",
    "end",
    "历史",
    "区间",
    "日期",
    "起始",
    "开始",
    "结束",
)
CURRENT_DAY_TOKENS = (
    "当日",
    "today",
    "current day",
    "current-day",
)
READ_PREFIXES = (
    "query",
    "get",
    "fetch",
)


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_report(args)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    capability = report.get("xttrader_interface_capability") or {}
    policy = report.get("history_policy") or {}
    print("AShare Copilot QMT activity interface report")
    print("import_ok={}".format(capability.get("import_ok")))
    print("current_day_methods_ready={}".format(policy.get("current_day_methods_ready")))
    print("historical_backfill_available={}".format(policy.get("broker_historical_backfill_available")))
    print("history_candidate_count={}".format(len(capability.get("historical_order_trade_methods") or [])))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Read-only QMT/XtTrader activity interface capability report.")
    parser.add_argument("--qmt-root", default=str(DEFAULT_QMT_ROOT), help="QMT install root, used only for masked local metadata.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def build_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    capability = build_xttrader_interface_capability()
    userdata = inspect_userdata_candidates(Path(str(args.qmt_root or DEFAULT_QMT_ROOT)))
    history_policy = build_history_policy(capability)
    return {
        "report_type": "qmt_activity_interface_capability",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "xttrader_interface_capability": capability,
        "userdata_candidates": userdata,
        "history_policy": history_policy,
        "evidence_contract": {
            "current_day_activity_requires_snapshot_or_same_day_archive": True,
            "historical_activity_requires_local_archives_or_verified_broker_api": True,
            "method_introspection_is_not_activity_evidence": True,
            "missing_activity_is_not_no_activity": True,
        },
        "safety_boundary": {
            "read_only_report": True,
            "imports_xttrader_class_only": True,
            "does_not_create_xttrader_session": True,
            "does_not_connect_qmt": True,
            "does_not_query_accounts": True,
            "does_not_read_positions": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
        },
    }


def build_xttrader_interface_capability():
    # type: () -> Dict[str, Any]
    result = {
        "checked_without_account_connection": True,
        "import_ok": False,
        "import_error": "",
        "read_methods": {},
        "read_method_details": [],
        "activity_method_candidates": [],
        "read_like_activity_method_candidates": [],
        "non_read_activity_method_count": 0,
        "historical_order_trade_methods": [],
        "date_or_range_activity_methods": [],
        "execution_like_method_count": 0,
        "has_query_stock_orders": False,
        "has_query_stock_trades": False,
        "orders_scope": "missing",
        "trades_scope": "missing",
        "broker_historical_backfill_available": False,
        "summary": "",
        "safe_note": (
            "This check imports the XtQuantTrader class and inspects method names, signatures, and docstrings only. "
            "It does not create a trader session, connect to QMT, query accounts, read activity, or send broker commands."
        ),
    }  # type: Dict[str, Any]
    try:
        from xtquant.xttrader import XtQuantTrader  # type: ignore
        result["import_ok"] = True
    except Exception as exc:
        result["import_error"] = str(exc)
        result["summary"] = "xtquant.xttrader could not be imported, so Python account-activity query scope is unverified."
        return result

    method_names = sorted([name for name in dir(XtQuantTrader) if not name.startswith("_")])
    result["read_methods"] = dict((name, hasattr(XtQuantTrader, name)) for name in READ_METHOD_NAMES)
    result["has_query_stock_orders"] = bool(result["read_methods"].get("query_stock_orders"))
    result["has_query_stock_trades"] = bool(result["read_methods"].get("query_stock_trades"))
    result["read_method_details"] = [method_descriptor(XtQuantTrader, name) for name in READ_METHOD_NAMES]
    all_activity_names = [name for name in method_names if is_activity_method_name(name)]
    read_like_activity_names = [name for name in all_activity_names if name.startswith(READ_PREFIXES)]
    activity_candidates = [method_descriptor(XtQuantTrader, name) for name in read_like_activity_names]
    result["activity_method_candidates"] = activity_candidates
    result["read_like_activity_method_candidates"] = activity_candidates
    result["non_read_activity_method_count"] = max(0, len(all_activity_names) - len(read_like_activity_names))
    result["historical_order_trade_methods"] = [
        item.get("name") for item in activity_candidates
        if item.get("history_or_range_candidate") and ("order" in str(item.get("name") or "").lower() or "trade" in str(item.get("name") or "").lower())
    ]
    result["date_or_range_activity_methods"] = [
        item.get("name") for item in activity_candidates if item.get("history_or_range_candidate")
    ]
    result["execution_like_method_count"] = count_execution_like_methods(method_names)
    result["orders_scope"] = scope_for_method_details(result["read_method_details"], "query_stock_orders")
    result["trades_scope"] = scope_for_method_details(result["read_method_details"], "query_stock_trades")
    result["broker_historical_backfill_available"] = bool(result["historical_order_trade_methods"])
    result["summary"] = summarize_capability(result)
    return result


def method_descriptor(cls, name):
    # type: (Any, str) -> Dict[str, Any]
    method = getattr(cls, name, None)
    if method is None:
        return {
            "name": name,
            "exists": False,
            "signature": "",
            "scope": "missing",
            "read_like": name.startswith(READ_PREFIXES),
            "history_or_range_candidate": False,
            "doc_preview": "",
        }
    signature = safe_signature(method)
    doc = safe_doc(method)
    source = safe_source(method) if not doc else ""
    evidence_text = " ".join([name, signature, doc, source])
    return {
        "name": name,
        "exists": True,
        "signature": signature,
        "scope": infer_scope(evidence_text),
        "read_like": name.startswith(READ_PREFIXES),
        "history_or_range_candidate": has_any_token(evidence_text, HISTORY_TOKENS),
        "doc_preview": short_text(doc, 260),
    }


def safe_signature(method):
    # type: (Any) -> str
    try:
        return str(inspect.signature(method))
    except Exception:
        return ""


def safe_doc(method):
    # type: (Any) -> str
    try:
        return inspect.getdoc(method) or ""
    except Exception:
        return ""


def safe_source(method):
    # type: (Any) -> str
    try:
        return inspect.getsource(method)
    except Exception:
        return ""


def infer_scope(text):
    # type: (Any) -> str
    compact = normalize_text(text)
    if has_any_token(compact, CURRENT_DAY_TOKENS):
        return "current_day"
    if has_any_token(compact, HISTORY_TOKENS):
        return "historical_or_range_candidate"
    return "unknown"


def scope_for_method_details(details, name):
    # type: (List[Dict[str, Any]], str) -> str
    for item in details:
        if item.get("name") == name:
            return str(item.get("scope") or "unknown")
    return "missing"


def is_activity_method_name(name):
    # type: (str) -> bool
    return has_any_token(name, ACTIVITY_TOKENS)


def has_any_token(value, tokens):
    # type: (Any, Any) -> bool
    text = normalize_text(value)
    for token in tokens:
        normalized = normalize_text(token)
        if not normalized:
            continue
        if is_ascii_word(normalized):
            if ascii_token_present(text, normalized):
                return True
        elif normalized in text:
            return True
    return False


def normalize_text(value):
    # type: (Any) -> str
    return " ".join(str(value or "").lower().split())


def is_ascii_word(value):
    # type: (str) -> bool
    return bool(re.match(r"^[a-z0-9_ -]+$", value or ""))


def ascii_token_present(text, token):
    # type: (str, str) -> bool
    parts = re.split(r"[^a-z0-9]+", text.replace("_", " "))
    return token in parts


def count_execution_like_methods(method_names):
    # type: (List[str]) -> int
    # Count only for risk awareness; the names are not needed in reports.
    tokens = ("cancel", "submit", "insert", "buy", "sell", "withdraw", "replace", "algo")
    count = 0
    for name in method_names:
        lower = name.lower()
        if any(token in lower for token in tokens):
            count += 1
    return count


def summarize_capability(capability):
    # type: (Dict[str, Any]) -> str
    if not capability.get("import_ok"):
        return "xtquant.xttrader import failed; activity interface scope is unverified."
    current_ok = bool(capability.get("has_query_stock_orders") and capability.get("has_query_stock_trades"))
    history_methods = capability.get("historical_order_trade_methods") or []
    if current_ok and history_methods:
        return (
            "Local XtQuantTrader exposes current-day order/trade query methods and historical/range-like candidates: {}. "
            "Treat candidates as unverified until a broker-supported read-only call is proven."
        ).format(", ".join([str(item) for item in history_methods[:8]]))
    if current_ok:
        return (
            "Local XtQuantTrader exposes query_stock_orders/query_stock_trades, but no historical order/trade "
            "backfill method was found by method/signature/docstring inspection. Historical evidence should be "
            "accumulated from successful daily read-only archives unless broker support confirms another API."
        )
    return (
        "Local XtQuantTrader did not expose the expected current-day order/trade read methods in this environment. "
        "Activity evidence remains unavailable until the official interface is verified."
    )


def build_history_policy(capability):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    current_ready = bool(capability.get("has_query_stock_orders") and capability.get("has_query_stock_trades"))
    historical_methods = capability.get("historical_order_trade_methods") or []
    return {
        "current_day_methods_ready": current_ready,
        "orders_scope": capability.get("orders_scope") or "",
        "trades_scope": capability.get("trades_scope") or "",
        "historical_method_candidates": historical_methods,
        "date_or_range_activity_methods": capability.get("date_or_range_activity_methods") or [],
        "broker_historical_backfill_available": bool(historical_methods),
        "verified_historical_backfill": False,
        "longer_history_source": (
            "Use successful daily read-only activity snapshots/archives as the historical order-trade sample source "
            "unless broker/QMT support verifies a read-only historical order/trade backfill method."
        ),
        "current_day_snapshot_required_for_same_day_activity": True,
        "method_introspection_is_not_activity_evidence": True,
        "missing_is_not_no_activity": True,
    }


def inspect_userdata_candidates(root):
    # type: (Path) -> List[Dict[str, Any]]
    candidates = []
    seen = set()
    for path in [root / "userdata_mini", root / "userdata"]:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        candidates.append(inspect_userdata_path(path))
    return candidates


def inspect_userdata_path(path):
    # type: (Path) -> Dict[str, Any]
    users_path = path / "users"
    user_dirs = []
    if users_path.exists():
        try:
            for child in sorted(users_path.iterdir()):
                if child.is_dir():
                    user_dirs.append({
                        "name_masked": mask_account_like(child.name),
                        "has_xt_trade_data": (child / "XtTradeData").exists(),
                    })
        except Exception:
            user_dirs = []
    return {
        "path": str(path),
        "exists": path.exists(),
        "users_dir_exists": users_path.exists(),
        "user_dir_count": len(user_dirs),
        "user_dirs": user_dirs[:5],
        "safe_note": "Only path names are masked and child directory presence is checked; no user data files are opened.",
    }


def mask_account_like(value):
    # type: (Any) -> str
    text = str(value or "")
    if len(text) <= 4:
        return "*" * len(text)
    return "{}***{}".format(text[:2], text[-2:])


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    capability = report.get("xttrader_interface_capability") if isinstance(report.get("xttrader_interface_capability"), dict) else {}
    policy = report.get("history_policy") if isinstance(report.get("history_policy"), dict) else {}
    safety = report.get("safety_boundary") if isinstance(report.get("safety_boundary"), dict) else {}
    lines = [
        "# AShare Copilot QMT activity interface report",
        "",
        "- Generated at ({}): {}".format(report.get("time_zone_label") or CHINA_TIME_LABEL, report.get("generated_at") or ""),
        "- Import OK: `{}`".format(capability.get("import_ok")),
        "- Current-day read methods ready: `{}`".format(policy.get("current_day_methods_ready")),
        "- Orders scope: `{}`".format(policy.get("orders_scope") or "--"),
        "- Trades scope: `{}`".format(policy.get("trades_scope") or "--"),
        "- Historical backfill available: `{}`".format(policy.get("broker_historical_backfill_available")),
        "- Verified historical backfill: `{}`".format(policy.get("verified_historical_backfill")),
        "- Summary: {}".format(capability.get("summary") or "--"),
        "",
        "## Read Methods",
        "",
    ]
    for item in capability.get("read_method_details") or []:
        lines.append("- `{}` exists `{}` scope `{}` signature `{}`".format(
            item.get("name"),
            item.get("exists"),
            item.get("scope"),
            item.get("signature") or "--",
        ))
    lines.extend([
        "",
        "## Historical Method Search",
        "",
        "- Historical order/trade candidates: `{}`".format(capability.get("historical_order_trade_methods") or []),
        "- Date/range activity candidates: `{}`".format(capability.get("date_or_range_activity_methods") or []),
        "- Policy: {}".format(policy.get("longer_history_source") or ""),
        "",
        "## Local Userdata Metadata",
        "",
    ])
    for item in report.get("userdata_candidates") or []:
        lines.append("- `{}` exists `{}` users `{}` XtTradeData seen `{}`".format(
            item.get("path"),
            item.get("exists"),
            item.get("user_dir_count"),
            any(bool(child.get("has_xt_trade_data")) for child in (item.get("user_dirs") or [])),
        ))
    lines.extend([
        "",
        "## Safety Boundary",
        "",
        "- Class import only: `{}`".format(safety.get("imports_xttrader_class_only")),
        "- Does not connect QMT: `{}`".format(safety.get("does_not_connect_qmt")),
        "- Does not query accounts: `{}`".format(safety.get("does_not_query_accounts")),
        "- Does not read orders/trades: `{}` / `{}`".format(safety.get("does_not_read_orders"), safety.get("does_not_read_trades")),
        "- Does not create or cancel orders: `{}` / `{}`".format(safety.get("does_not_create_orders"), safety.get("does_not_cancel_orders")),
        "",
    ])
    return "\n".join(lines)


def short_text(value, limit):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[:limit - 3] + "..."


def write_yaml(path, data):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, allow_unicode=True, sort_keys=False)


if __name__ == "__main__":
    raise SystemExit(main())
