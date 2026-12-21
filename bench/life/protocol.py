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
