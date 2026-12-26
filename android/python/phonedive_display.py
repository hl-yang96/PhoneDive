"""Android transport selection only. No changes to the shared action grammar."""
import re

# An ordinary word such as 酒店前台 or 后台权限 must not move a task.
_ROUTE = re.compile(
    r"(?:^|[，,。！!；;\s])(?:请|麻烦|那就|还是|改成|切到|转到|帮我|给我|这次|这个任务|让它|你|就在|在|到|用|从|去|放到|放在)*"
    r"(?P<where>前台|后台|主屏幕?|副屏幕?|虚拟屏幕?)(?=去|给|执行|做|处理|操作|完成|运行|打开|查|帮|继续|看|搜|点|[，,。！!；;\s]|$)"
    r"|(?P<suffix>前台|后台|主屏幕?|副屏幕?|虚拟屏幕?)(?=执行|运行|操作|处理|完成)"
)


def requested_display(words):
    """Return True for secondary, False for primary, None to stay on the current route."""
    decision = None
    for match in _ROUTE.finditer(words):
        prefix = words[:match.start()].rstrip()
        if prefix.endswith(("别", "不要", "不用", "不能", "不在", "别在", "不要在", "取消", "禁止", "酒店")):
            continue
        mode = match.group("where") or match.group("suffix")
        decision = mode.startswith(("后台", "副屏", "虚拟屏"))
    return decision
