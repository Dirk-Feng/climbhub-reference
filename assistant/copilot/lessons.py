"""Plan-specific exercise sequence, independent of payment and venue eligibility."""

from __future__ import annotations

import re
from dataclasses import dataclass

from assistant.facts import _label
from assistant.rag.guided import library

from .state import COUNT, negated, number


@dataclass(frozen=True)
class Course:
    name: str
    keywords: str
    steps: tuple[str, ...]
    required: str = ""


# Ordered anchors, not stored chunks. A removed or split anchor is a visible
# gap. The default source is the course key, other documents are explicit.
COURSES = {
    "sloper": Course(
        "圆包握持",
        "圆包|馒头点|圆滑点|圆弧点|半球|sloper",
        ("寻找受力方向", "用脚维持接触", "管理汗液与浮粉"),
        "圆包",
    ),
    "pinch": Course(
        "捏点",
        "捏点|捏握|拇指.{0,3}捏|pinch",
        ("选择接触位置", "调整身体方向", "控制训练量"),
        "捏点",
    ),
    "swap": Course(
        "换脚",
        "换脚|倒脚|并脚|脚点交接|双脚交替|左右脚交换",
        ("并脚交接", "安排脚序", "小点的替代方案"),
        "可并脚的大脚点",
    ),
    "silent": Course(
        "安静脚",
        "安静脚|静音脚|无声脚|轻放脚|脚步声|踢墙",
        ("悬停再落脚", "减少二次调整", "迁移到实战"),
    ),
    "tiny": Course(
        "小脚点",
        "小脚点|小脚粒|不敢踩|窄脚点|精准踩点|脚点精度",
        ("不敢踩小脚点时渐进加载", "从大到小", "复盘滑脚"),
        "有大点可退的小脚点",
    ),
    "balance": Course(
        "静态平衡",
        "平衡|静态|三点支撑",
        ("静态平衡的三点支撑练习", "悬停检查", "从静止走向连贯"),
    ),
    "weight": Course(
        "重心转移",
        "移重|重心|移髋|单脚承重",
        ("左右摆髋", "站起的顺序", "诊断过度偏移"),
    ),
    "smear": Course(
        "摩擦踩点",
        "摩擦踩|蹭墙|抹墙|smear",
        ("前掌贴合", "髋的位置", "排查打滑"),
        "允许摩擦的干燥斜面",
    ),
    "edge": Course(
        "内外刃", "内刃|外刃|内外刃", ("用内刃站起", "外刃与侧身", "同点对比")
    ),
    "flag": Course(
        "旗式", "旗式|插旗|旗杆|flagging", ("侧向伸腿", "交叉旗式", "什么时候换方法")
    ),
    "barn": Course(
        "控制开门", "开门|侧翻|摆荡", ("检查支撑线", "换脚或伸腿", "摆动与落地区分")
    ),
    "hip": Course(
        "侧身送髋",
        "侧身|转髋|送髋|转胯|送胯",
        ("低位转身练习", "比较正面与侧身", "避免过度扭转"),
    ),
    "high": Course(
        "高抬脚",
        "高抬脚|高脚|高步|高抬腿|脚点(?:位置)?(?:太|很|过|偏|特别|比较)?高|高的脚点",
        ("分两步移重", "找中间点", "关节舒适度"),
    ),
    "heel": Course(
        "勾脚跟",
        "[勾钩挂]脚跟|heel hook",
        ("低位试受力", "检查退出路线", "何时停下"),
        "可退出的脚跟支点",
    ),
    "toe": Course(
        "勾脚尖",
        "[勾钩挂]脚尖|toe hook",
        ("试验拉力方向", "先想好解除顺序", "比较踩与勾"),
        "可退出的脚尖支点",
    ),
    "straight": Course(
        "直臂省力", "直臂|屈臂|直手臂", ("伸长手臂休息", "从腿开始", "直臂的限制")
    ),
    "pacing": Course(
        "耐力与节奏",
        "耐力|节奏|前臂泵|持续攀爬",
        ("标记快慢段落", "用易线比较", "rest/把休息纳入节奏"),
    ),
    "rest": Course(
        "休息点", "甩手|休息点", ("先找站得住的地方", "交替放松", "把休息纳入节奏")
    ),
    "breath": Course(
        "呼吸", "呼吸|屏息|憋气", ("察觉屏息", "给动作配节奏", "在休息点重置")
    ),
    "read": Course(
        "读线",
        "读线|预读|预演|读图|看线|看线路",
        ("先读规则", "从脚开始预演", "根据点型猜方向", "更新解法"),
    ),
    "project": Course(
        "分段攻线",
        "分段|攻线|冲级|连招|连贯|冲[Vv][0-9]+",
        ("拆解难点", "分配多次训练", "评价本周的尝试"),
    ),
    "traverse": Course(
        "横移",
        "横移|横着走|横向移动",
        ("确定起止点", "改变脚法任务", "左右方向对比"),
        "允许低位横移的空间",
    ),
    "dyno": Course(
        "动态与死点", "动态|死点|dyno", ("理解动量", "低位节奏练习", "死点的时机")
    ),
    "overhang": Course(
        "仰角张力",
        "仰角|负角|陡墙|张力|掉脚",
        ("脚尖主动发力", "侧身减少摆动", "安排练习"),
        "轻微仰角和大手点",
    ),
    "slab": Course(
        "缓板站姿",
        "缓板|slab|斜板",
        ("练习静态平衡", "小脚点与平面", "向下走一遍"),
        "可安全下攀的缓板",
    ),
    "vertical": Course(
        "直墙站姿", "直墙|直壁|垂直墙", ("脚先行", "静态与精准", "直墙的反馈")
    ),
    "volume": Course(
        "体积点",
        "体积点|几何块|volume|大造型",
        ("规则先于动作", "踩棱还是踩面", "绕过凸起"),
        "可使用的体积点",
    ),
    "crimp": Course(
        "小边用力管理",
        "小边|指边|扣握|crimp",
        ("小边与抓法", "减少突然加载", "管理重复尝试"),
        "有大点替代的短线",
    ),
    "fear": Course(
        "低位信心", "怕高|恐高|害怕高度", ("建立退出选项", "逐步尝试", "如何与同伴沟通")
    ),
    "warm": Course(
        "热身流程",
        "热身|暖身",
        ("先让身体活动起来", "在墙上逐步加量", "为目标动作做准备"),
    ),
    "drill": Course(
        "脚法",
        "脚法|踩点|脚点|步法|落脚",
        ("第一阶段练精准", "silent/减少二次调整", "第三阶段检验迁移"),
    ),
    "basic": Course(
        "基础体验",
        "基础|入门|新手",
        ("begin/降低任务难度", "read/从脚开始预演", "log/写下可观察的问题"),
    ),
    "transfer": Course(
        "脚法与平衡迁移",
        "",
        ("drill/第一阶段练精准", "drill/第二阶段练平衡", "project/把练习带回线路"),
    ),
}
PATTERNS = {
    key: re.compile(c.keywords, re.IGNORECASE)
    for key, c in COURSES.items()
    if c.keywords
}
POSITION = re.compile(r"第([一二两三四五六七1-7])(?:场|次|天|节)|首场|最后一场")
UNSAFE = re.compile(
    "指力板|悬挂板|极限指力|负重|禁食|速降|冰镐|冰攀|攀冰|伤病|术后|康复|治疗|诊断|徒手独攀|无保护|冲坠|打结|跳抓|竞速"
)
NEGATIVE = re.compile("不要|不想|不练|别练|取消|避开|排除")


def goals(text):
    """Match technical concepts, resolving overlaps in favor of longer names."""
    candidates = sorted(
        (m.start(), -len(m[0]), key, m)
        for key, pattern in PATTERNS.items()
        for m in pattern.finditer(text)
    )
    found = []
    end = -1
    for start, _, key, match in candidates:
        if (
            start < end
            or negated(text, match)
            or re.search("(?:取消|别练|不练)(?:练习)?$", text[:start])
        ):
            continue
        end = match.end()
        if key not in found:
            found.append(key)
    # A project grade describes the desired transfer. It should never replace
    # the named technique. Likewise a wall is usually context, not a goal.
    if (
        "project" in found
        and re.search("冲[Vv][0-9]+", text)
        and "drill" in found
        and "balance" in found
    ):
        return ["transfer"]
    if len(found) > 1:
        found = [
            k for k in found if k not in ("basic", "project", "slab", "vertical")
        ] or found[:1]
    if "balance" in found and "flag" in found and "旗式平衡" in text:
        found.remove("balance")
    if "drill" in found and any(
        k in found for k in ("tiny", "silent", "smear", "edge", "swap")
    ):
        found.remove("drill")
    return found


def _request(text):
    if UNSAFE.search(text):
        return ["unknown"]
    found = goals(text)
    if found:
        return found
    # Unknown explicit skills must never fall back to an unrelated default.
    if re.search(
        r"(?:专(?:门|项)?练|想练习?|练习|训练目标[为是]?|(?<!训)练)\s*(?!习?\s*(?:[0-9一二两三四五六七八九]|次|场|一下|训练|攀岩|抱石|难度|晚上|周|计划|安排|[，。！？、]))[\u4e00-\u9fa5A-Za-z]{2,}",
        text,
    ):
        return ["unknown"]
    return []


def prepare_goals(turn):
    """Remember only public course keys, never a private prompt or a profile copy."""
    m = turn.memory
    text = turn.message
    old = list(m.lesson_goals)
    order = list(POSITION.finditer(text))
    if order:
        count = max(len(m.previous_plan), len(old), m.maximum, 1)
        assignments = [old[i % len(old)] if old else "basic" for i in range(count)]
        touched = False
        for j, pos in enumerate(order):
            idx = number(pos[1]) - 1 if pos[1] else count - 1 if "最后" in pos[0] else 0
            clause = text[
                pos.end() : order[j + 1].start() if j + 1 < len(order) else None
            ]
            requested = _request(clause)
            if requested:
                while len(assignments) <= idx:
                    assignments.append("basic")
                assignments[idx] = requested[0]
                touched = True
        if touched:
            m.lesson_goals = assignments[:7]
            return
    requested = _request(text)
    if (
        old
        and requested == ["basic"]
        and not re.search("练基础|练入门|改.{0,3}(?:基础|入门)", text)
    ):
        # "我是新手" describes the climber and need not replace a pending skill.
        return
    if requested:
        if "加练" in text or "还想练" in text:
            requested = list(dict.fromkeys(old + requested))
        m.lesson_goals = requested[:7]
    elif NEGATIVE.search(text):
        m.lesson_goals = [
            k for k in old if k not in PATTERNS or not PATTERNS[k].search(text)
        ]


def resolve_goals(text, topics, run):
    if run and run.turn.memory.lesson_goals:
        return run.turn.memory.lesson_goals
    explicit = _request(text)
    if explicit:
        return explicit
    if run and run.turn.profile.enabled and run.turn.profile.goal:
        return _request("想练" + run.turn.profile.goal) or ["unknown"]
    return goals(" ".join(topics)) or ["basic"]


def reference(code, phase, total, grade):
    course = COURSES.get(code)
    if course is None:
        return None
    sequence = course.steps
    if code == "transfer" and total == 2:
        sequence = (sequence[0], sequence[-1])
    if code == "project" and grade:
        sequence = ("选择目标", *sequence)
    source = sequence[phase % len(sequence)]
    return tuple(source.split("/", 1)) if "/" in source else (code, source)


def move_goals(run, selected):
    """Move a goal with its visit, keeping dates not involved in a swap stable."""
    memory = run.turn.memory
    before = [x.slot.day for x in memory.previous_plan]
    after = [x.day for x in memory.windows]
    if len(selected) < 2 or len(before) != len(after):
        return selected
    removed = set(before) - set(after)
    added = set(after) - set(before)
    if len(added) != 1 or len(removed) != 1:
        return selected
    ordered = {day: selected[i % len(selected)] for i, day in enumerate(before)}
    ordered[added.pop()] = ordered.pop(removed.pop())
    memory.lesson_goals = [ordered[d] for d in after]
    return memory.lesson_goals


def curriculum(text, topics, run):
    """Preload at most one section per planned visit and one recovery reference."""
    lib = library()
    selected = resolve_goals(text, topics, run)
    grade = run.plan.grade if run else None
    if run and run.turn.memory.lesson_goals and not getattr(run, "lessons", None):
        selected = move_goals(run, selected)
    requested = COUNT.search(text)
    count = (
        run.turn.memory.maximum
        if run
        else (number(requested[2] or requested[1]) if requested else 3)
    )
    count = min(7, max(count, 1))
    selections = []
    citations = {}
    for i in range(count):
        code = selected[i % len(selected)]
        phase = sum(1 for goal, _ in selections if goal == code)
        key = reference(code, phase, count, grade)
        row = lib.chapter(*key) if key else None
        if row:
            citations[row["id"]] = row
        selections.append((code, row))
    if citations and (rest := lib.chapter("recovery", "按负荷分开安排")):
        citations[rest["id"]] = rest
    if run:
        run.lessons = selections
        run.trace["lessonGoals"] = [
            COURSES[c].name if c in COURSES else "资料不足" for c, _ in selections
        ]
    return list(citations.values())


def session(run, visit, index, item):
    """Bind a real wall and a time window to an already verified passage."""
    choices = getattr(run, "lessons", [])
    code, row = choices[index] if index < len(choices) else ("unknown", None)
    course = COURSES.get(code)
    goal = course.name if course else "待确认专项"
    if not row or not course:
        item.update(
            goal=goal,
            topic="暂无对应教材",
            exercise="资料不足，不能据此安排专项练习。请补充动作名称或请现场教练指导。",
            practice="此场只核对到馆条件。",
            supported=False,
            citationId=None,
        )
        return
    wall = visit.choices.pair(visit.shop)[1]
    grade = run.plan.grade
    minutes = visit.choices.slot.minutes
    beginner = bool(
        (grade and grade in ("V0", "V1")) or "新手" in run.turn.memory.topics
    )
    duration = (
        "短时段，保留热身，只做一个可控动作"
        if minutes <= 30
        else "先热身，动作变形就结束本组"
    )
    prep = "请教练协助，先从低位体验" if beginner else "选低于平时难度的线路"
    if wall.sport == "难度":
        prep = "先由现场人员确认保护安排，再选易线" + (
            "，请教练带练" if beginner else ""
        )
    elif code == "pacing":
        prep += "，仅在允许的短线比较节奏，勿擅自串线"
    repeated = [c for c, _ in choices[:index] if c == code]
    if repeated:
        prep += "，对照上次的动作感受"
    if len(repeated) >= len(course.steps):
        prep += "，记录这次与上次的差别"
    if course.required:
        prep += f"，先确认有{course.required}，若缺少就跳过"
    if code in ("slab", "overhang", "vertical"):
        expected = {
            "slab": "缓板|斜板",
            "overhang": "仰角|负角|陡墙",
            "vertical": "直墙|直壁|垂壁",
        }[code]
        if not re.search(expected, wall.style):
            prep += "。当前墙区未标明所需墙型，请勿在不匹配的墙面照做"
    if (
        code in ("balance", "drill", "tiny", "weight", "transfer")
        and "仰角" in wall.style
    ):
        prep += "，仅有仰角信息，先确认有可控低位段，否则换区"
    grade_note = f"按{grade}水平，" if grade else ""
    item.update(
        goal=goal,
        topic=row["section"],
        exercise=row["text"],
        citationId=row["id"],
        supported=True,
        practice=f"{wall.sport} · {_label(wall.style)} · {minutes} 分钟。{grade_note}{prep}。{duration}。",
    )
