"""Select complementary, verifiable passages before composing technical advice."""

from __future__ import annotations

import re
from time import perf_counter

from assistant.rag.guided import library
from assistant.rag.retrieve import rewrite, terms

from .lessons import COURSES, goals, reference

# Subtopics identify distinct evidence needs within broad parent documents.
# They never supply a factual sentence or claim that a particular venue has it.
FACETS = [
    # Safety and human factors first
    (
        "landing",
        "旁观者的距离",
        "(?:拍摄|视频|朋友|同伴|旁观).*(?:下方|下面|落地|落区|拍摄)|站在?.{0,5}下(?:面|方)",
    ),
    ("film", "拍摄前先征求同意", "录像|拍视频|拍摄|机位"),
    ("fear", "建立退出选项", "恐高|怕高|害怕|不敢下|害怕下|紧张.*高度"),
    ("landing", "优先可控下攀", "下攀|下撤|从高处下来"),
    ("landing", "先学落地", "落地|落垫|跳下"),
    ("warm", "在墙上逐步加量", "热身|暖身|开练前|上墙前.*活动"),
    ("crimp", "减少突然加载", "小边|指边|半扣|全扣|crimp"),
    (
        "recovery",
        "按负荷分开安排",
        "(?:训练|到馆|练习|冲级).*(?:强度|间隔|休息日|轻重)|(?:恢复|负荷|连续两天|隔天)",
    ),
    # Background and reading a line
    ("grades", "跨馆比较", "跨馆|不同馆|换.{0,2}(?:岩?馆|家店)|同级别|同等级"),
    ("grades", "绳攀难度体系", "换算|难度体系|5\\.\\d+|绳攀等级"),
    ("grades", "V级的含义", "v级|v数|v等|级别|等级"),
    ("reset", "近期换过线的含义", "换线|定线|重新布线|新线路"),
    ("passes", "次卡怎样计次", "次卡|次数卡|跨店|跨馆用|可用.{1,3}次"),
    ("passes", "时间卡怎样判断", "时间卡|月卡|年卡"),
    (
        "gear",
        "室内抱石",
        "(?:第一次|新手|入门|首次|初学).*(?:带|装备|准备|穿)|抱石.*装备",
    ),
    ("gear", "难度攀登", "(?:难度|绳攀).*(?:装备|准备)"),
    ("shoe", "试穿合脚度", "鞋码|鞋子|攀岩鞋|岩鞋|穿什么鞋"),
    ("chalk", "刷点礼仪", "浮粉|岩刷|刷点|清(?:洁|理)(?:手点|岩点)"),
    ("chalk", "避免扬尘", "扬尘|粉尘|粉雾"),
    ("chalk", "粉袋与液体镁粉", "液体(?:镁)?粉|粉袋|粉球|散粉"),
    ("chalk", "吸汗与摩擦", "镁粉|防滑粉|手汗|手(?:掌|上)?出汗"),
    ("rope", "顶绳攀登", "顶绳"),
    ("rope", "先锋攀登", "先锋"),
    ("rope", "自动保护器", "自动保护|自保器"),
    ("route", "起步位置", "起步规则|起步.{0,8}(?:规则|判定)|四肢起步"),
    ("route", "完攀判定", "完攀|终点规则"),
    ("read", "从脚开始预演", "读线|读图|预读|预演|手脚顺序"),
    ("project", "拆解难点", "拆解|拆线|衔接|连起来|单步|分段"),
    ("project", "分配多次训练", "冲v|冲级"),
    # Feet and the support chain
    ("silent", "减少二次调整", "补踩|二次调整|量化|脚步.*次数"),
    ("silent", "悬停再落脚", "安静脚|静音|脚步声|走得.*轻|落脚.*反复|踢墙|轻放脚"),
    ("log", "写下可观察的问题", "日记|记录|记到|写下|日志"),
    ("volume", "踩棱还是踩面", "体积点|大造型|大模块|几何块|volume"),
    ("smear", "前掌贴合", "斜面|抹墙|蹭墙|smear|鞋底.*摩擦|足底.*摩擦|摩擦踩"),
    (
        "high",
        "分两步移重",
        COURSES["high"].keywords + "|抬(?:脚|腿).{0,6}(?:站|失衡|离墙|顶|掉|甩)",
    ),
    ("swap", "并脚交接", "换脚|倒脚|并脚|脚点交接"),
    ("balance", "静态平衡的三点支撑练习", "静态|平衡|三点支撑|出手前.*稳"),
    ("weight", "左右摆髋", "重心|移重|承重脚"),
    ("hip", "侧身的作用", "转胯|转髋|侧身|送髋|送胯"),
    ("flag", "侧向伸腿", "自由腿|空闲腿|插旗|配重|flagging"),
    ("barn", "为什么会侧翻", "开门|甩出去|侧翻|摆荡"),
    ("overhang", "脚尖主动发力", "仰角|负角|张力|掉脚|陡墙|外悬"),
    ("toe", "认识脚尖钩", "勾脚尖|钩脚尖|脚尖.*(?:反向|勾|钩|拉住)|toe hook"),
    ("heel", "认识脚跟钩", "脚跟|脚后部|heel hook"),
    # Hands, movement timing and energy
    ("sloper", "寻找受力方向", "圆包|馒头点|半球|圆滑点|sloper"),
    ("pinch", "选择接触位置", "捏点|捏握|拇指|pinch"),
    ("dyno", "死点的时机", "死点|最高点|deadpoint"),
    ("straight", "从腿开始", "屈臂|弯臂|直臂|胳膊.*弯|手臂.*弯"),
    ("breath", "在休息点重置", "呼吸.*(?:停|休息)|(?:停|休息).*呼吸"),
    ("breath", "给动作配节奏", "屏息|呼吸|吐气|憋气|呼气"),
    ("pacing", "标记快慢段落", "长线|耐力|节奏|长距离"),
    ("rest", "交替放松", "甩手|休息点|泵感"),
]


def anchors(question):
    """Partition a question into at most three non-redundant lesson topics."""
    found = {}
    for doc, chapter, pattern in FACETS:
        if re.search(pattern, question, re.IGNORECASE):
            found.setdefault(doc, chapter)
    if "high" in found and re.search(
        "失衡|顶离|掉出|挤出|离墙|甩出|过渡点|中间点", question
    ):
        found["high"] = "找中间点"
    if "rope" in found and len(found) > 1 and not re.search("保护|绳索|挂绳", question):
        # The discipline can be context for a breathing or movement question.
        found["rope"] = found.pop("rope")
    if "reset" in found and "grades" in found:
        found.pop("grades")
    if "gear" in found and re.search("绳攀|难度攀登", question):
        found["gear"] = "难度攀登"
    if "hip" in found and "sloper" in found:
        found.pop("hip")
    if "warm" in found and re.search("小脚点|仰角", question):
        found["warm"] = "为目标动作做准备"
    if "sloper" in found and re.search("粉|汗|清理|刷", question):
        # A grip adjustment cannot resolve surface contamination by itself.
        found["sloper"] = "管理汗液与浮粉"
        found = {"sloper": found["sloper"], **found}
    if "shoe" in found:
        if re.search("租|买|购置", question):
            found["shoe"] = "买鞋还是租鞋"
        elif re.search("清洗|清洁|保养|护理|晾|湿漉|潮湿|磨损|脱胶|鞋尖破", question):
            found["shoe"] = "干燥与护理"
        elif re.search("软硬|软底|硬底|鞋底", question):
            found["shoe"] = "鞋底与练习"
    if not found:
        for goal in goals(question):
            key = reference(goal, 0, 1, None)
            if key:
                found.setdefault(*key)
    needs = list(found.items())
    # Comparison questions may require two different sections of one parent.
    if "rope" in found and "顶绳" in question and "先锋" in question:
        needs.append(("rope", "先锋攀登"))
    if found.get("route") == "起步位置" and re.search("结束|完攀|终点", question):
        needs.append(("route", "完攀判定"))
    return needs[:3]


def select(text, *, previous="", hint="", prefetched=None, trace=None):
    """One retrieval pass plus a bounded chapter fetch for missing facets."""
    start = perf_counter()
    lib = library()
    query = hint or text
    first = (
        lib.engine.search(query, k=4, previous=previous)
        if prefetched is None
        else lib.verified(prefetched)
    )
    needs = anchors(text)
    if not needs and previous and re.search("这|那|它|之后|再说|刚才|继续", text):
        needs = anchors(previous)
    if not needs and hint:
        needs = anchors(hint)
    chosen = {}
    extra = 0
    for doc, section in needs:
        row = next(
            (r for r in first if (r["doc_id"], r["section"]) == (doc, section)), None
        )
        if row is None:
            row = lib.chapter(doc, section)
            extra += 1
        if row:
            chosen[row["id"]] = row
    unresolved = max(0, len(needs) - len(chosen))
    if not chosen and not needs:
        # No factual match merely because a dense nearest neighbour exists.
        q_terms = set(terms(rewrite(query)))
        for row in first:
            overlap = q_terms.intersection(
                terms(row["title"] + " " + row["section"] + " " + row["text"])
            )
            if (
                any(t.startswith("@") or len(t) >= 3 for t in overlap)
                or len(overlap) >= 2
            ):
                chosen[row["id"]] = row
                if len(chosen) >= 2:
                    break
    # A single concept can merit both an explanation and a drill. Only keep
    # an additional passage inside that parent article, not the next broad hit.
    if len(chosen) == 1 and re.search("怎么|怎样|练|方法|办法|原因", text):
        primary = next(iter(chosen.values()))
        course = COURSES.get(primary["doc_id"])
        if course:
            for section in course.steps:
                second = lib.chapter(primary["doc_id"], section)
                if second and second["id"] not in chosen:
                    chosen[second["id"]] = second
                    extra += 1
                    break
    if trace is not None:
        if unresolved:
            trace["grounding"] = "partial" if chosen else "insufficient"
        trace["groundingDetail"] = {
            "initial": [r["id"] for r in first],
            "additional": extra,
            "transport": "mcp" if prefetched is not None else "direct",
            "unresolved": unresolved,
            "ms": round((perf_counter() - start) * 1000, 2),
        }
    return list(chosen.values())
