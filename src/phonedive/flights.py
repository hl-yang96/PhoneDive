"""Small, offline policy helpers for evidence-based Ctrip roundtrip searches."""

from __future__ import annotations

import re
from datetime import date

_DATE = re.compile(
    r"(?<!\d)(?:(?P<cy>\d{4})年)?(?P<cm>\d{1,2})月(?P<cd>\d{1,2})(?:日|号)?(?!\d)"
    r"|(?<!\d)(?:(?P<ny>\d{4})[-/])(?P<nm>\d{1,2})[-/](?P<nd>\d{1,2})(?!\d)"
)


def parse_roundtrip_dates(
    task: str, reference: date | None = None
) -> tuple[date, date] | None:
    """Parse exactly two Chinese or ISO dates, resolving implicit year rollover.

    Missing dates return None. Ambiguous counts, invalid calendar dates, explicit
    past dates and reversed explicit ranges raise ValueError; never silently fix
    a user's explicit year. The reference date is injectable for reproducibility.
    """
    reference = reference or date.today()
    matches = list(_DATE.finditer(task))
    if not matches:
        return None
    if len(matches) != 2:
        raise ValueError(
            "往返查询需要恰好两个完整日期（月、日）；不能猜测缺失或多个日期"
        )
    result = []
    for match in matches:
        explicit_year = match.group("cy") or match.group("ny")
        month = int(match.group("cm") or match.group("nm"))
        day = int(match.group("cd") or match.group("nd"))
        baseline = result[-1] if result else reference
        year = int(explicit_year) if explicit_year else baseline.year
        value = date(year, month, day)
        if value < baseline:
            if explicit_year:
                raise ValueError("明确日期早于参考日期或返程早于去程")
            value = date(year + 1, month, day)
        result.append(value)
    return result[0], result[1]


def instructions(task: str) -> str:
    """Return concise GUI and evidence rules; user task is supplied separately."""
    # Keep the task separate from policy; do not interpolate untrusted task text.
    return (
        "携程往返机票查询：只操作当前可见界面，每步后核对新画面；不猜坐标、不复用旧状态。"
        "按用户指定城市/机场、去返日期（核对年份及跨年）、人数和舱位查询，先读回条件。"
        "往返分别核对航班号、机场/航站楼、起降当地日期时间、跨日及中转。"
        "报价须对应已选去返组合、人数、舱位、税费和优惠条件；单程价、起价不可充当往返应付总额。"
        "只根据实际看见的页面和截图记录价格、可售状态、观察时间及证据；未见信息写未核实，禁止补造。"
        "比较时给出已核实的往返总价及条件；总价未显示则明确仅有单程/起价，不能宣称最便宜。"
        "缺少条件、无航班、页面不可达或证据不足时停止并报告部分结果、缺项及原因；"
        "遇登录验证/账号设备风险提示立即停止交还用户，不反复尝试。不要下单、付款或提交乘机人。"
    )
