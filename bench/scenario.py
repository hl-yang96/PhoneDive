"""Private USB browser fixture. No network resources or booking actions."""

import random
import sys
from pathlib import Path


def data(seed):
    rng = random.Random(seed)
    return [
        [
            (
                leg * 1000 + 101 + i,
                rng.randrange(35, 99) * 10,
                rng.choice([0, 60, 120]),
                rng.choice([1, 2]),
                7 + i // 2,
                rng.choice([0, 0, 0, 1]),
            )
            for i in range(24)
        ]
        for leg in (1, 2)
    ]


def render(seed):
    sections = []
    for leg, rows in enumerate(data(seed)):
        rows_html = "".join(
            "<div>" + "".join(f"<span>{n}</span>" for n in row) + "</div>"
            for row in rows
        )
        sections.append(
            f'<section id="s{leg}">{rows_html}<footer>END {leg + 1}</footer></section>'
        )
    return (
        """<!doctype html><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1">
<style>*{box-sizing:border-box}body{margin:0;font:16px sans-serif;color:#163553;background:#eef4fa}
header{height:16vh;background:#173650;color:white;padding:1vh 4vw;line-height:4vh}
button{font-size:16px;padding:3px 18px;border:0;border-radius:6px}button.on{background:#32dfcb}
div,aside{display:grid;grid-template-columns:24% 18% 16% 14% 14% 14%;align-items:center;text-align:center}
aside{height:6vh}section{height:78vh;overflow:auto;overscroll-behavior:none}
div{height:12vh;font:bold 5vw Arial;background:white;border-bottom:1px solid #d9e1e9}div:nth-child(even){background:#f3f8ff}
footer{height:9vh;text-align:center;font:bold 21px Arial;padding:2vh}span:first-child{color:#006095}
</style><header>FLIGHT LAB · """
        + str(seed)
        + """ · 北京 ⇄ 乌鲁木齐<br>1 首都　2 大兴　每人单程价格（元）<br>
<button id=b0 onclick="show(0)">去程 OUT</button> <button id=b1 onclick="show(1)">返程 RET</button></header>
<aside><span>编号</span><span>票价</span><span>行李</span><span>机场</span><span>时</span><span>停</span></aside>"""
        + "".join(sections)
        + """<script>function show(k){for(let i=0;i<2;i++){let s=document.getElementById('s'+i);s.hidden=i!==k;s.scrollTop=0;document.getElementById('b'+i).className=i===k?'on':''}}show(0)</script>"""
    )


if __name__ == "__main__":
    path = Path(sys.argv[1])
    html = render(int(sys.argv[2]))
    path.write_text(html)
    sample = html.split("<section")[0] + '<section id="s0">'
    for a, b, c in [
        ("0123", "456", "789"),
        ("4567", "890", "123"),
        ("8901", "234", "567"),
    ]:
        sample += f"<div><span>{a}</span><span>{b}</span><span>{c}</span></div>"
    path.with_name("font.html").write_text(sample + "</section>")
