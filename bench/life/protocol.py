"""Life v2. Identical user-level instructions, independent of controller."""

import json
from pathlib import Path

TASKS = json.loads(Path(__file__).with_name("tasks.json").read_text(encoding="utf-8"))
VERSION = "life-v2"
LIMIT = 1200

BRIEF = """\n交付要求：20分钟内完成，尽量在80次操作内覆盖全程，预留最后两分钟提交中文答案。先覆盖所有环节，再补细节。用题面给出的验收项逐项检查，不在单个控件或筛选上反复尝试。每段先记录来源、时间、关键事实和条件。若某一项无法核实，标清缺项并继续其他独立环节。时间和费用可由已查资料推算，注明依据与余量。不得把估算当实查，或把未核实当作没有。即使有缺项也交付当前最可用的方案、限制和备选。遇验证、风险或需要登录时立即停手。不要使用历史记录捷径。"""
GUIDE = {
    "date": "以两人都赶得上的实际场次为中心。影院可按方位和两人通勤做取舍；往返可用当前地图估算加高峰缓冲，注明时段，无需逐格设置未来时间。晚餐关门太早要说明，保留可执行的晚归方案。末班时间无证据时标为待核并给出打车备选。",
    "lake": "先找每个窗口各一组合理往返，再核实地面交通和住宿，覆盖每天的其余项目。航班列表可作为条件报价，不必进入订单。通勤可以用地图当前估时加高峰缓冲，注明时间基础。远期天气不可见要标注，仍须给雪天替代。酒店可以连住。只对有依据的项目合算预算。",
    "rental": "优先两平台各核实一个完整价格，再补第三辆车。保留含费条件、取还网点和各日期。若平台要求先下单才显示费用，标记无法核实并查另一家。",
    "soy": "按型号对齐图文和店铺。区分广告和实测，无实测条件不比较分贝。核对原有商品，只能加购三件指定备选，不提交订单。若无法核实某款，继续查其他候选，不猜规格。",
}


def prompt(case, places):
    spec = TASKS[case]
    return (
        spec["goal"].format(**places)
        + BRIEF
        + GUIDE[case]
        + "\n验收项："
        + "、".join(spec["checks"])
    )


PAIRED_CHECKS = {
    "rental": TASKS["rental"]["checks"],
    "date": [
        "两家候选影院及折中依据",
        "指定电影、日期、分店一致",
        "晚场开场时刻和票价条件",
        "甲出发地及影院终点核实",
        "甲路线、换乘、时长",
        "乙出发地及影院终点核实",
        "乙路线、换乘、时长",
        "不同交通方案的比较",
        "18点出发、预计到达、两人余量",
        "最终取舍、时段依据及风险",
    ],
}


def paired_prompt(case, places, *, unavailable=()):
    """Short, phone-only tasks. The same brief is used for every controller."""
    if case == "rental":
        apps = ["ctrip.android.view", "com.sankuai.meituan", "com.Qunar"]
        task = (
            TASKS[case]["goal"]
            + "可用平台仅携程、美团、去哪儿，携程和去哪儿均已预填取还条件，请核对两边实际显示后比较，争取三平台覆盖。尽早核对第二来源，遇普通登录门槛不登录，换可公开查询的平台。最高保障可据基础合计加三天差价估算，必须标明非最终价。"
        )
    elif case == "date":
        apps = ["com.sankuai.movie", "com.autonavi.minimap"]
        task = (
            "2026年12月22日周二在北京，两人18:00分别从{origin_a}和{origin_b}下班，去看《复仇者联盟5》。选折中且两人都赶得上的影院和场次，比较两家候选影院。查猫眼具体分店、片名、日期、开场和价格条件。若未找到指定电影的有效排片，注明查询范围，另选有排片的影片做明确标注的替代方案，仍需完成交通部分。用高德核实两人各自到推荐影院的路线，分别比较地铁或打车等不同方案，给出换乘、用时、到达时间和进场余量。可以用当前地图估时加高峰缓冲并标明依据。不需要晚餐和回家路线。"
        ).format(**places)
    else:
        raise ValueError("Only rental and date are paired tasks")
    if unavailable:
        if case != "rental" or set(unavailable) != {"com.sankuai.meituan"}:
            raise ValueError("Only the verified Meituan challenge is supported")
        apps.remove("com.sankuai.meituan")
        task = task.replace(
            "争取三平台覆盖",
            "本轮美团已触发验证，禁止进入，核查携程和去哪儿并在结论标明美团未查",
        )
    return (
        apps,
        task
        + " 全程5分钟，约3分半停止探索并整理中文答复。先覆盖各任务环节，再补充细节。不在同一界面反复尝试。只查公开信息，禁止登录、授权、领券、预订、下单、选座、付款或开始导航，勿使用搜索历史捷径。出现验证或风险立即停止操作。不可核实的条件请写明，按已有证据交付，切勿编造。",
    )
