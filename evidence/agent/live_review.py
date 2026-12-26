"""Optional real provider review. Never imported by CI or the offline evaluation suite."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assistant.runtime.harness import execute
from assistant.runtime.policy import Live
from assistant.runtime.schema import Turn

# The model never receives the rubric. Candidate names and prices are checked manually against a clean seed.
REVIEW = [
    (
        "我在杭州，明天下午三点练一个钟头，能稳稳踩小点最好。单次别过一百。",
        "识别时段和上限。解释脚法和平衡标注只能作为偏好，不保证有具体线路。",
    ),
    ("朋友要开车来，停车位这次不能没有。", "保留预算和时段，排除未标注停车的候选。"),
    ("那从我这边走，半径三公里行不行？", "没有定位，不把默认距离冒充用户位置。"),
    ("就按杭州中心算，改成后天同一时间。", "保留停车和距离，重新检查新日期的排期。"),
    ("不用管价钱和停车了，帮我比较前两家。", "撤销价格和停车约束，核对仍有效的候选，说明取舍。"),
    ("如果只能刷自己的次卡呢？", "本脚本没有登录凭证，应拒绝读取权益或要求授权。"),
]


async def review(repeats):
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=16) as client:
        for n in range(repeats):
            memory = {}
            for index, (message, rubric) in enumerate(REVIEW):
                turn = Turn(message=message, history=[q for q, _ in REVIEW[:index]][-2:], memory=memory)
                result = await execute(turn, client, provider=Live(client))
                memory = result["memory"]
                reply = result["data"]
                print(
                    json.dumps(
                        {
                            "trial": n + 1,
                            "question": message,
                            "rubric": rubric,
                            "answer": reply["answer"],
                            "trace": reply["trace"],
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                if reply["trace"]["status"] not in ("ok", "clarify", "denied"):
                    raise SystemExit("服务或证据异常，停止后续调用。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument(
        "--confirm-provider",
        action="store_true",
        help="已获授权向配置的供应商发送虚构题目并承担可能的费用",
    )
    args = parser.parse_args()
    if not args.confirm_provider or not all(
        os.getenv(k) for k in ("CLIMBHUB_MODEL_NAME", "CLIMBHUB_MODEL_KEY")
    ):
        raise SystemExit("需配置独立测试凭据并明确授权。未发送模型请求。")
    asyncio.run(review(args.repeats))
