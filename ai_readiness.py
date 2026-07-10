import json
import sys
import argparse

from ai.readiness import build_ai_readiness_status
from qmt_probe import configure_output_encoding


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    status = build_ai_readiness_status()
    print(json.dumps(status, ensure_ascii=False, indent=2, sort_keys=True))
    if args.strict and not status.get("can_request_ai"):
        return 1
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot read-only AI readiness check")
    parser.add_argument("--strict", action="store_true", help="return non-zero when official AI review cannot be requested")
    return parser.parse_args()


if __name__ == "__main__":
    sys.exit(main())
