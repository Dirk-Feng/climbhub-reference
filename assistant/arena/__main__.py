import argparse
import asyncio
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from .runner import STRATEGIES, run


def parse(argv=None):
    parser = argparse.ArgumentParser(description="V2 Arena。默认只跑离线开发集。")
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="dev")
    parser.add_argument("--experiment", choices=("B", "C", "D", "E", "all"), default="all")
    parser.add_argument("--strategy", choices=(*STRATEGIES, "all"), default="all")
    parser.add_argument("--case", help="场景 id。多轮场景从第一轮开始执行。")
    parser.add_argument("--mode", choices=("offline", "local", "live"), default="offline")
    parser.add_argument("--model", action="append", help="重复指定，依次测试各模型")
    parser.add_argument("--confirm-provider", action="store_true", help="确认已获授权且接受服务商费用")
    parser.add_argument("--output", type=Path,
                        default=Path(".run/arena") / datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    args = parser.parse_args(argv)
    if args.mode == "offline" and args.model:
        parser.error("离线策略无生成模型，请去掉 --model")
    if args.mode == "live":
        url = urlparse(os.getenv("CLIMBHUB_MODEL_URL", ""))
        if not args.confirm_provider or not os.getenv("CLIMBHUB_MODEL_KEY") or url.scheme != "https":
            parser.error("外部模型需要确认授权并配置 HTTPS 地址及密钥")
        if not (args.model or os.getenv("CLIMBHUB_MODEL_NAME")):
            parser.error("请指定已授权模型名")
    if args.mode == "local":
        url = urlparse(os.getenv("CLIMBHUB_MODEL_URL", "http://127.0.0.1"))
        if url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"} or url.username:
            parser.error("本地模式仅允许回环地址")
    return args


if __name__ == "__main__":
    asyncio.run(run(parse()))
