import argparse
import io
import socket
import pprint
import sys
import time
from typing import Any, Optional

from time_utils import china_now_text


TEST_CODE = "300059.SZ"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    print("QMT 行情连接测试")
    print("运行前请先手动打开并登录东方证券迅投 QMT 极速交易终端。")
    print("即将订阅 {} tick 行情。按 Ctrl+C 退出。".format(args.code))

    try:
        from xtquant import xtdata  # type: ignore
    except ImportError:
        print()
        print("无法 import xtquant。")
        print("请使用 QMT/迅投官方推荐方式安装或配置官方 Python 包，并确认当前 Python 环境可访问 xtquant。")
        return 2

    def on_tick(data):
        # type: (Any) -> None
        now = china_now_text()
        print("\n[{}] 收到行情数据：".format(now))
        print(pprint.pformat(data, width=120, compact=False))

    try:
        subscribe_result = subscribe_tick_with_ports(xtdata, args.code, on_tick, args.qmt_port)
    except Exception as exc:
        print()
        print("订阅失败：{}".format(exc))
        print("请检查：QMT 是否已启动、是否已登录、行情源是否正常、股票代码格式是否为 300059.SZ / 600000.SH。")
        return 3

    print("订阅请求已发送，返回值：{!r}".format(subscribe_result))
    print("等待 tick 数据中。如果非交易时间没有新 tick，可在交易时间再测试。")

    try:
        if args.seconds > 0:
            wait_for_seconds(args.seconds, xtdata, subscribe_result)
        elif hasattr(xtdata, "run"):
            xtdata.run()
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        print("\n已退出 QMT 行情连接测试。")
        return 0
    except Exception as exc:
        print("\n行情等待过程中发生异常：{}".format(exc))
        print("请检查 QMT 是否仍在运行并保持登录。")
        return 4

    print("\n测试时间结束，qmt_probe 已退出。")
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="QMT xtdata 最小行情连接测试")
    parser.add_argument("--code", default=TEST_CODE, help="测试订阅代码，默认 300059.SZ")
    parser.add_argument("--seconds", type=int, default=0, help="运行多少秒后自动退出，0 表示持续运行")
    parser.add_argument("--qmt-port", type=int, default=0, help="显式指定本地 xtdata 行情服务端口，例如 58600")
    return parser.parse_args()


def subscribe_tick_with_ports(xtdata, code, callback, preferred_port):
    # type: (Any, str, Any, int) -> Any
    last_error = None  # type: Optional[Exception]
    for port in candidate_qmt_ports(preferred_port):
        if port != preferred_port and not local_port_is_open(port):
            continue
        try:
            if port:
                connect_xtdata_port(xtdata, port)
                print("已尝试连接本地行情服务端口：{}".format(port))
            subscribe_result = subscribe_tick(xtdata, code, callback)
            validate_subscribe_result(subscribe_result)
            return subscribe_result
        except Exception as exc:
            last_error = exc
            continue

    if last_error:
        raise last_error
    return subscribe_tick(xtdata, code, callback)


def subscribe_tick(xtdata, code, callback):
    # type: (Any, str, Any) -> Any
    if not hasattr(xtdata, "subscribe_quote"):
        raise RuntimeError("当前 xtdata 未提供 subscribe_quote，无法执行最小行情订阅测试。")

    attempts = build_subscribe_attempts(xtdata, code, callback)

    last_error = None  # type: Optional[Exception]
    for attempt in attempts:
        try:
            return attempt()
        except TypeError as exc:
            last_error = exc
            continue

    raise RuntimeError("subscribe_quote 调用失败：{}".format(last_error))


def validate_subscribe_result(subscribe_result):
    # type: (Any) -> None
    if isinstance(subscribe_result, int) and subscribe_result < 0:
        raise RuntimeError("subscribe_quote 返回失败码：{}".format(subscribe_result))


def build_subscribe_attempts(xtdata, code, callback):
    # type: (Any, str, Any) -> tuple
    return (
        lambda: xtdata.subscribe_quote(stock_code=code, period="tick", count=-1, callback=callback),
        lambda: xtdata.subscribe_quote(code, period="tick", count=-1, callback=callback),
        lambda: xtdata.subscribe_quote(code, "tick", -1, callback),
        lambda: xtdata.subscribe_quote(code, callback=callback),
    )


def connect_xtdata_port(xtdata, port):
    # type: (Any, int) -> None
    if port and hasattr(xtdata, "reconnect"):
        xtdata.reconnect("localhost", port)


def local_port_is_open(port):
    # type: (int) -> bool
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.2)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    finally:
        sock.close()


def candidate_qmt_ports(preferred_port):
    # type: (int) -> list
    ports = []
    if preferred_port:
        ports.append(preferred_port)
    ports.extend([58610, 58600, 58601, 58602, 58603, 58604, 58605])
    seen = set()
    result = []
    for port in ports:
        if port not in seen:
            seen.add(port)
            result.append(port)
    return result


def wait_for_seconds(seconds, xtdata, subscribe_result):
    # type: (int, Any, Any) -> None
    started_at = time.time()
    while time.time() - started_at < seconds:
        time.sleep(1)

    if subscribe_result is not None and hasattr(xtdata, "unsubscribe_quote"):
        try:
            xtdata.unsubscribe_quote(subscribe_result)
        except Exception:
            pass


def configure_output_encoding():
    # type: () -> None
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
                continue
            except Exception:
                pass

        buffer = getattr(stream, "buffer", None)
        if buffer is not None:
            try:
                setattr(
                    sys,
                    name,
                    io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", line_buffering=True),
                )
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
