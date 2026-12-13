# -*- coding: utf-8 -*-
"""把 B 站视频自带的章节（分段）转成切分用的「区间清单」。

流程：
  1) 读章节（只读元数据，不下载视频）；
  2) 按 --trim-start / --trim-end 换算成「预剪后文件」的时间；
  3) 写一个 Tab 分隔的清单，第一列 keep 决定这段要不要（1 要 / 0 不要）；
  4) 你用记事本改 keep 列，再交给 segment_long_audio.py --ranges-file。

示例：
  python scripts/chapter_cuts.py "https://www.bilibili.com/video/BV1yQ1szCEVp" ^
      --trim-start 490 --trim-end 2230 -o "raw\\S01_news\\b01\\plan.txt"

  # 记事本改完 keep 后
  python scripts/segment_long_audio.py -i "raw\\S01_news\\b01\\trimmed.wav" --db-root . ^
      --lib STD --acc STD --scene S01 --src NEWS --batch B01 ^
      --ranges-file "raw\\S01_news\\b01\\plan.txt" --snap 2 --plan-only

清单列（Tab 分隔）：
  keep    start    end    orig_start    orig_end    标题
  start/end 是预剪后文件的秒数；orig_* 是原始视频的秒数，方便对着 B 站看。
  --snap 不开时，start/end 原样使用；开了 --snap N，端点会挪到 ±N 秒内最近的静音。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# 明显是广告/报时/包装的章节：默认不要
DROP_WORDS = re.compile(r"广告|报时|宣传片|主题曲|台标|片尾字幕")
# 但只要标题里还提到正片内容，就不能自动丢
KEEP_WORDS = re.compile(r"新闻|要闻|快讯|报道|会见|会议|考察|调研|讲话|发表|签署|举行|开幕|闭幕")
# 可能带音乐、要人工确认的
MUSIC_WORDS = re.compile(r"片花|片头|片尾|音乐|歌曲|开场|宣传")

MIN_SEG = 60
MAX_SEG = 1800


def probe(url: str):
    """用 yt-dlp 读章节、时长、标题，不下载。"""
    if not shutil.which("yt-dlp"):
        sys.exit("找不到 yt-dlp：先运行  python -m pip install yt-dlp")
    cmd = ["yt-dlp", "--skip-download", "--no-warnings",
           "--print", "%(chapters)j",
           "--print", "%(duration)s",
           "--print", "%(title)s",
           "--print", "%(id)s",
           url]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        sys.exit("yt-dlp 读取失败：\n" + (p.stderr or p.stdout or "").strip()[:600])
    lines = p.stdout.splitlines()
    if len(lines) < 4:
        sys.exit(f"yt-dlp 返回内容不对：{p.stdout[:300]}")
    raw_ch, dur_s, title, vid = lines[0].strip(), lines[1].strip(), lines[2].strip(), lines[3].strip()
    if raw_ch in ("NA", "null", "None", "[]", ""):
        return None, float(dur_s), title, vid
    try:
        chapters = json.loads(raw_ch)
    except json.JSONDecodeError:
        return None, float(dur_s), title, vid
    if not chapters:
        return None, float(dur_s), title, vid
    return chapters, float(dur_s), title, vid


def fmt_t(sec: float) -> str:
    return f"{sec:.3f}"


def main():
    ap = argparse.ArgumentParser(description="B 站章节 → 区间清单（可手动选段）")
    ap.add_argument("url", help="视频链接")
    ap.add_argument("--trim-start", type=float, default=0.0,
                    help="预剪时 ffmpeg -ss 的秒数（原始视频时间轴），默认 0")
    ap.add_argument("--trim-end", type=float, default=0.0,
                    help="预剪时 ffmpeg -to 的秒数，默认到视频结束")
    ap.add_argument("-o", "--out", default="", help="输出清单路径，默认 <视频ID>_plan.txt")
    ap.add_argument("--keep-all", action="store_true",
                    help="全部 keep=1，不做广告/报时的自动剔除")
    args = ap.parse_args()

    chapters, duration, title, vid = probe(args.url)
    if not chapters:
        print(f"[无章节] 《{title}》没有 B 站分段，只能手动听切：")
        print("         用 scripts/listen_cuts.html 打点 → 导出 cuts.txt → --cuts-file")
        return 2

    ts = max(0.0, args.trim_start)
    te = args.trim_end if args.trim_end > 0 else duration
    te = min(te, duration)
    if te <= ts:
        sys.exit(f"预剪区间不对：trim-start={ts}，trim-end={te}")

    out = Path(args.out) if args.out else Path(f"{vid}_plan.txt")
    rows, warns, auto = [], [], []

    for ch in chapters:
        cs, ce = float(ch.get("start_time") or 0), float(ch.get("end_time") or 0)
        name = (ch.get("title") or "").replace("\t", " ").replace("\n", " ").strip()
        # 换算到预剪后的时间轴
        s, e = cs - ts, ce - ts
        if e <= 0 or s >= (te - ts):
            continue
        s = max(0.0, s)
        e = min(te - ts, e)
        if e - s < 0.5:
            continue

        keep = True
        if not args.keep_all and DROP_WORDS.search(name) and not KEEP_WORDS.search(name):
            keep = False
        if keep and (e - s) < 0.75 * MIN_SEG:
            auto.append(f"第 {len(rows) + 1} 段「{name[:20]}」只有 {e - s:.0f} 秒，像截断的残段，已默认 keep=0（要保留就改成 1）")
            keep = False
        rows.append({"keep": keep, "s": s, "e": e, "os": cs, "oe": ce, "name": name})

    if not rows:
        sys.exit("预剪区间内没有落在任何章节里，检查 --trim-start / --trim-end")

    lines = [
        f"# B 站章节 → 区间清单（用记事本改第一列 keep：1 要 / 0 不要）",
        f"# 视频：{vid}  《{title}》",
        f"# 原片时长 {duration:.1f} 秒；预剪 -ss {ts:g} -to {te:g}（下面 start/end 已减去该偏移）",
        f"# 列：keep\tstart\tend\torig_start\torig_end\t标题",
        f"# keep=0 的段会被跳过，允许中间留空（用来丢广告/片花/片尾）",
    ]
    for r in rows:
        lines.append("\t".join([
            "1" if r["keep"] else "0",
            fmt_t(r["s"]), fmt_t(r["e"]),
            fmt_t(r["os"]), fmt_t(r["oe"]),
            r["name"],
        ]))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    # 控制台摘要
    print(f"\n《{title}》（{vid}）共 {len(chapters)} 个章节，"
          f"预剪 {ts:g}–{te:g} 秒后剩下 {len(rows)} 段：\n")
    print(f"  {'keep':<5}{'起点':>9}{'终点':>9}{'时长':>8}   标题")
    kept_s = 0.0
    for i, r in enumerate(rows, 1):
        dur = r["e"] - r["s"]
        if r["keep"]:
            kept_s += dur
        mark = "✓" if r["keep"] else "✗"
        print(f"  {mark:<5}{r['s']:>9.1f}{r['e']:>9.1f}{dur/60:>7.2f}m   {r['name'][:40]}")
        if r["keep"] and MUSIC_WORDS.search(r["name"]):
            warns.append(f"第 {i} 段「{r['name'][:24]}」标题像片头/片花/片尾，切前确认没有音乐")
        if r["keep"] and dur < MIN_SEG:
            warns.append(f"第 {i} 段「{r['name'][:24]}」只有 {dur:.0f} 秒，低于 1 分钟下限")
        if r["keep"] and dur > MAX_SEG:
            warns.append(f"第 {i} 段「{r['name'][:24]}」{(dur/60):.1f} 分钟，超过 30 分钟上限")

    print(f"\n  保留 {sum(1 for r in rows if r['keep'])} 段，合计 {kept_s/60:.1f} 分钟")
    if auto:
        print("\n  已自动标成不要（要就改回 1）：")
        for a in auto:
            print("   - " + a)
    if warns:
        print("\n  需要人工确认：")
        for w in warns:
            print("   - " + w)
    print(f"\n已写出：{out.resolve()}")
    print("下一步：记事本改 keep 列 → segment_long_audio.py --ranges-file 本文件 [--snap 2]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
