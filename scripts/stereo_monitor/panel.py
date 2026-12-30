"""Bilingual display for ROS callbacks and recorded MCAP timestamps."""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

BG, CARD, INK, DIM = "#0c1421", "#162336", "#f3f7fe", "#aec0d6"
CYAN, BLUE, AMBER = "#59e5ca", "#83baff", "#ffc076"
NS = 1_000_000_000


@lru_cache(maxsize=32)
def font(size, bold):
    style = "Bold" if bold else "Regular"
    file = Path(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{style}.ttc")
    if not file.exists():
        raise RuntimeError("面板需要 fonts-noto-cjk，或使用 --headless")
    return ImageFont.truetype(str(file), size, index=2)


@lru_cache(maxsize=512)
def label(text, size, color, bold):
    f = font(size, bold)
    box = f.getbbox(text, anchor="lm")
    im = Image.new("RGBA", (box[2]-box[0]+4, max(size*2, box[3]-box[1]+8)))
    ImageDraw.Draw(im).text((2-box[0], im.height//2), text, font=f,
                            fill=color, anchor="lm")
    return im


def render(report, latest, pairs, now, seconds):
    screen = Image.new('RGB', (1600, 900), BG)
    d = ImageDraw.Draw(screen)

    def txt(x, y, s, size=22, color=INK, bold=False, right=False):
        tile = label(str(s), size, color, bold)
        screen.paste(tile, (x-tile.width if right else x, y-tile.height//2), tile)

    def card(x, y, w, h):
        d.rounded_rectangle((x, y, x+w, y+h), 15, fill=CARD)

    live = seconds is not None
    mode = 'PC  /  ROS 2  实时订阅' if live else (
        'MCAP  /  历史录包统计' if report['mode'] == 'MCAP' else 'PC  /  ROS 2  实测结果')
    txt(38, 45, "Lite3   /   双目红外接收监测", 34, INK, True)
    txt(1560, 44, mode, 24, BLUE if not live else CYAN, True, True)
    if report:
        delay = report["source_to_pair"]
        dest = "PC 收齐" if report["mode"] == "ROS" else "录包收齐"
        if delay["valid_pairs"] and (not live or delay["latest_valid"]):
            text = (f"源戳 → {dest}   中位 {delay['median_ms']:.1f}   P95 {delay['p95_ms']:.1f} ms"
                    f"   ·   有效 {delay['valid_pairs']}/{report['paired']}")
            txt(500, 45, text, 21, CYAN, True)
        else:
            txt(545, 45, f"源戳 → {dest}    暂无可信时延   /   请检查跨机校时", 21, AMBER)
    for side, x in enumerate([40, 608]):
        card(x, 92, 552, 480)
        stream = ("left", "right")[side]
        txt(x+18, 124, ("左目   INFRA 1", "右目   INFRA 2")[side], 22, INK, True)
        rate = f"{report[stream]['hz']:.2f} Hz" if report else "—"
        txt(x+534, 124, rate, 25, CYAN, True, True)
        if latest:
            msg = latest[side]
            raw = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.step)[:, :msg.width]
            pic = Image.fromarray(cv2.resize(raw, (552,414), interpolation=cv2.INTER_AREA))
            screen.paste(pic, (x, 158))
            if live and (not pairs or now-pairs[-1][0] > 250_000_000):
                d.rectangle((x, 510, x+552, 572), fill=BG)
                txt(x+16, 540, "等待新图  /  当前为上一对画面", 21, AMBER)
        else:
            txt(x+170, 337, "等待同时间戳图像", 23, DIM)

    card(1176, 92, 384, 480)
    txt(1200, 130, "双目有效频率   /   全程平均", 22, DIM)
    if report is None:
        txt(1200, 215, "等待首对图像", 32, CYAN, True)
        return screen
    txt(1198, 208, f"{report['pair_hz']:.2f}", 74, CYAN, True)
    txt(1536, 224, "对 / 秒", 24, CYAN, True, True)
    d.line((1200, 267, 1534, 267), fill="#364962", width=2)
    elapsed = f"{report['seconds']:.2f} s" if not live else f"{report['seconds']:.1f} / {seconds} s"
    missing = sum(report[k]['unpaired'] for k in ("left", "right"))
    rows = [("测量时间", elapsed), ("同戳配对", f"{report['paired']:,} 对"),
            ("左 / 右帧数", f"{report['left']['unique']} / {report['right']['unique']}"),
            ("未配对单帧", f"{missing} 张")]
    if live:
        rate = sum(t > now-3*NS for t, _ in pairs) / 3
        rows.append(("最近 3 秒", f"{rate:.2f} 对/s" if report["seconds"] >= 3 else "采样中"))
    else:
        hz = report['paired_source_hz']
        rows.append(("源时间戳频率", f"{hz:.2f} Hz" if hz else "—"))
    for i, (name, value) in enumerate(rows):
        txt(1200, 308+54*i, name, 21, DIM)
        txt(1536, 308+54*i, value, 22, AMBER if i==3 and missing else INK, True, True)

    card(40, 592, 1520, 254)
    title = "PC 配对间隔" if report['mode']=="ROS" else "MCAP 配对记录间隔"
    txt(62, 627, title + ("   /   最近 5 秒" if live else "   /   全程峰值"), 23, INK, True)
    gaps = report["pair_arrival_gap"]
    def ms(key):
        return f"{gaps[key]:.1f} ms" if gaps[key] is not None else "—"
    txt(1518, 627, "全程    P95  "+ms('p95_ms')+"       最大  "+ms('max_ms')+
        f"       超过 100 ms   {gaps['over_100ms']} 次", 22, AMBER, True, True)

    left, width, top, bottom = 183, 1335, 663, 815
    high = max(130., gaps['max_ms'] or 0)
    def y(v):
        return bottom-round((bottom-top)*v/high)
    for v, color in [(100, AMBER), (33.33, CYAN), (0, DIM)]:
        txt(left-18, y(v), f"{v:g} ms", 17, color, False, True)
        d.line((left, y(v), left+width, y(v)), fill="#43516a")
    start = now-5*NS if live else report['start_ns']
    bins = {}
    times = sorted(t for t, _ in pairs if t <= now)
    for a,b in zip(times,times[1:]):
        if b < start:
            continue
        x = left+round(width*(b-start)/max(now-start,1))
        bins[x] = max((b-a)/1e6,bins.get(x,0))
    for x, v in bins.items():
        d.line((x,bottom-1,x,y(v)), fill=AMBER if v>100 else BLUE, width=3 if live or v>100 else 1)
    if latest:
        msg = latest[0]
        txt(39, 873, f"{msg.width} × {msg.height}   /   {msg.encoding}   /   按 header.stamp 精确配对", 18, DIM)
    txt(1558, 873, "间隔为相邻完整图像对的时间差，不代表端到端延迟", 18, DIM, False, True)
    return screen


def show(report, latest, tail, now, seconds):
    screen = render(report, latest, tail, now, seconds)
    title = "Lite3 | Stereo Monitor"
    cv2.imshow(title, cv2.cvtColor(np.asarray(screen), cv2.COLOR_RGB2BGR))
    if cv2.waitKey(1) in (27, ord('q')) or cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
        raise KeyboardInterrupt
