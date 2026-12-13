# -*- coding: utf-8 -*-
"""
长音频 → 1~30 分钟片段（首选工具）。

它做四件事：
  1) 解码/转码成 16k 单声道 16bit（原始文件不动，转码结果放临时目录）；
  2) 逐帧算能量，找出静音段，在静音中间下刀（避免把词切断）；
  3) 按 1~30 分钟切分，自动避开"尾段不足下限"的浪费（回退上一刀）；
  4) 直接写库端 WAV + 追加 docs/library_manifest.csv（含 md5、语音占比、最长静音）。

用法示例
--------
# 单文件，先看切分方案不落盘
python scripts/segment_long_audio.py -i raw/WS_lenovo/podcast_01.mp4 \
    --lib STD --acc STD --scene S03 --src WS --batch B01_pilot --plan-only

# 确认方案没问题后真正切分
python scripts/segment_long_audio.py -i raw/WS_lenovo/podcast_01.mp4 \
    --lib STD --acc STD --scene S03 --src WS --batch B01_pilot

# 一整个目录批量切（常用）
python scripts/segment_long_audio.py -i raw/KES_southwest --lib ACC --acc SW --scene S03 --src KES

依赖：纯 Python 可处理 16k 单声道 wav；其它格式（mp4/mp3/m4a/flac）需要 ffmpeg。
      pip install numpy 可显著加速（长音频建议装）。
"""
import argparse
import array
import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_schema as S

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".mp4", ".flac", ".ogg", ".opus", ".aac", ".wma", ".webm", ".mkv"}
SR = S.TARGET_SR


# ------------------------------------------------------------------ 基础工具
def have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def run(cmd, **kw):
    # Windows 默认按 GBK 解码外部程序输出，遇到中文路径会 UnicodeDecodeError，这里强制 UTF-8
    return subprocess.run(cmd, check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def ffprobe_info(path: Path):
    """返回 (duration, sr, channels)。优先 ffprobe，wav 可直接读头。"""
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path)) as w:
                return w.getnframes() / w.getframerate(), w.getframerate(), w.getnchannels()
        except wave.Error:
            pass
    if not have("ffprobe"):
        raise RuntimeError(
            f"需要 ffprobe 读取 {path.name} 的信息。请先安装 ffmpeg（winget install Gyan.FFmpeg），"
            "或手动把该文件转成 16k 单声道 wav 再跑。")
    try:
        out = run(["ffprobe", "-v", "error", "-show_entries",
                   "format=duration:stream=sample_rate,channels",
                   "-of", "json", str(path)]).stdout
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"ffprobe 读不了 {path.name}：{(e.stderr or '').strip()[:300]}")
    info = json.loads(out)
    st = info["streams"][0]
    return float(info["format"]["duration"]), int(st.get("sample_rate", 0)), int(st.get("channels", 0))


def ensure_16k_mono(src: Path, tmpdir: Path) -> Path:
    """非 16k/单声道/wav 的文件先用 ffmpeg 转一份临时 wav。"""
    if src.suffix.lower() == ".wav":
        try:
            with wave.open(str(src)) as w:
                if w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2:
                    return src
        except wave.Error:
            pass
    if not have("ffmpeg"):
        raise RuntimeError(
            f"{src.name} 不是 16k 单声道 16bit wav，需要 ffmpeg 转码。\n"
            "  Windows 安装：winget install --id Gyan.FFmpeg -e\n"
            "  或先手动执行：ffmpeg -i 输入 -ac 1 -ar 16000 -c:a pcm_s16le 输出.wav")
    dst = tmpdir / (hashlib.md5(str(src).encode("utf-8")).hexdigest()[:8] + "_16k.wav")
    if not dst.exists():
        try:
            run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                 "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(dst)])
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"ffmpeg 转码失败 {src.name}：{(e.stderr or '').strip()[:300]}")
    return dst


def frame_db(path: Path, win=0.02, hop=0.01, block_sec=60):
    """逐帧 RMS(dBFS)。返回 (list[float], hop_sec)。内存友好：按 60s 分块读。

    只有 numpy / audioop 都不可用时才退化为 win=hop=20ms（精度略降、速度尚可）。
    """
    fallback = _np is None and _audioop is None
    if fallback:
        win = hop = 0.02
    win_n, hop_n = int(SR * win), int(SR * hop)
    dbs = []
    with wave.open(str(path)) as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise RuntimeError("frame_db 只接受 16bit 单声道 wav")
        block_frames = int(SR * block_sec)
        read_n = block_frames if fallback else block_frames + win_n
        carry = array.array("h")
        while True:
            raw = w.readframes(read_n)
            if not raw:
                break
            chunk = array.array("h")
            chunk.frombytes(raw)
            if carry:
                chunk = carry + chunk
            n = len(chunk)
            if n < win_n:
                break
            if _np is not None:
                x = _np.frombuffer(chunk.tobytes(), dtype=_np.int16).astype(_np.float32) / 32768.0
                m = 1 + (n - win_n) // hop_n
                idx = _np.arange(m)[:, None] * hop_n + _np.arange(win_n)[None, :]
                rms = _np.sqrt((x[idx] ** 2).mean(axis=1))
                dbs.extend((20 * _np.log10(_np.maximum(rms, 1e-9))).tolist())
            elif _audioop is not None:
                for i in range(0, n - win_n + 1, hop_n):
                    r = _audioop.rms(chunk[i:i + win_n].tobytes(), 2) / 32768.0
                    dbs.append(20 * math.log10(max(r, 1e-9)))
            else:
                # 纯 Python 兜底：win=hop=20ms 不重叠，够用
                for i in range(0, n - win_n + 1, win_n):
                    seg = chunk[i:i + win_n]
                    s = 0
                    for v in seg:
                        s += v * v
                    r = math.sqrt(s / win_n) / 32768.0
                    dbs.append(20 * math.log10(max(r, 1e-9)))
            carry = array.array("h") if fallback else chunk[len(chunk) - (win_n - hop_n):]
            if len(raw) < read_n * 2:
                break
    return dbs, hop_n / SR


def find_silences(dbs, hop, thresh_db, min_sil):
    """返回 [(start, end)] 秒。连续低于阈值的帧视为静音。"""
    sil, start = [], None
    for i, db in enumerate(dbs):
        if db < thresh_db:
            if start is None:
                start = i
        else:
            if start is not None:
                s, e = start * hop, i * hop
                if e - s >= min_sil:
                    sil.append((s, e))
                start = None
    if start is not None:
        s, e = start * hop, len(dbs) * hop
        if e - s >= min_sil:
            sil.append((s, e))
    return sil


def trim_edge(duration, silences, edge_sec=1.0):
    """掐掉首尾超过 edge_sec 的静音，避免片段以长空白开头结尾。"""
    a, b = 0.0, duration
    if silences and silences[0][0] <= 0.05 and silences[0][1] > edge_sec:
        a = silences[0][1]
    if silences and silences[-1][1] >= duration - 0.05 and duration - silences[-1][0] > edge_sec:
        b = silences[-1][0]
    return a, b


def _snap_to_silence(silences, lo, hi, ideal):
    """在 [lo,hi] 内找中点离 ideal 最近的静音段，返回其中点；没有则 None。"""
    best = None
    for s, e in silences:
        mid = (s + e) / 2
        if lo <= mid <= hi and (best is None or abs(mid - ideal) < abs(best - ideal)):
            best = mid
    return best


def _quietest_point(dbs, hop, lo, hi, ideal, band=8.0):
    """没有合格静音时：在理想切点附近 ±band 秒里取能量最低的帧（多半是字间缝隙）。"""
    a = max(lo, ideal - band)
    b = min(hi, ideal + band)
    if b <= a:
        a, b = lo, hi
    i0 = max(0, int(a / hop))
    i1 = min(int(b / hop) + 1, len(dbs))
    if i1 <= i0:
        return None
    j = min(range(i0, i1), key=lambda i: dbs[i])
    return (j + 0.5) * hop


def _choose_cut(silences, dbs, hop, start, ideal, min_len, max_len, duration, min_after):
    """返回 (切点, 是否非静音切)。优先静音中点，其次最低能量帧，最后才硬切。"""
    lo = start + min_len
    hi = min(duration - min_after, start + max_len)
    if hi < lo:
        hi = lo
    cut = _snap_to_silence(silences, lo, hi, ideal)
    if cut is not None:
        return cut, False
    cut = _quietest_point(dbs, hop, lo, hi, ideal)
    if cut is not None:
        return cut, True
    return min(max(ideal, lo), hi), True


def plan_equal(duration, silences, dbs, hop, target, min_len, max_len):
    """单一目标长度：先由 target 定段数 n，再等分，每个切点吸附到静音。"""
    target = min(max(target, min_len), max_len)
    n = max(1, int(round(duration / target)))
    while n > 1 and duration / n < min_len:
        n -= 1
    while duration / n > max_len:
        n += 1
    segs, fixed, start = [], 0, 0.0
    for i in range(1, n):
        ideal = duration * i / n
        left = n - i                      # 后面还剩几段，每段至少 min_len
        cut, soft = _choose_cut(silences, dbs, hop, start, ideal,
                                min_len, max_len, duration, left * min_len)
        segs.append((start, cut, None))
        fixed += soft
        start = cut
    segs.append((start, duration, None))
    return segs, fixed


def plan_sequence(duration, silences, dbs, hop, lengths, min_len, max_len):
    """多个目标长度按序列循环切；剩余时长够一段时自然收尾。"""
    segs, fixed, start, idx = [], 0, 0.0, 0
    while True:
        rem = duration - start
        want = lengths[idx % len(lengths)]
        if rem <= max_len and (rem <= want * 1.5 or rem - want < min_len):
            break
        cut, soft = _choose_cut(silences, dbs, hop, start, start + want,
                                min_len, max_len, duration, min_len)
        if cut - start < min_len - 1e-6:
            break
        segs.append((start, cut, None))
        fixed += soft
        start = cut
        idx += 1
    tail = duration - start
    if tail >= min_len:
        segs.append((start, duration, None))
    elif segs:
        ps, _, _ = segs[-1]
        print(f"  [注意] 尾段 {tail:.0f} 秒不足下限，已并入最后一段")
        segs[-1] = (ps, duration, None)
    return segs, fixed


def parse_time(text: str) -> float:
    """把 '秒' / 'mm:ss' / 'hh:mm:ss' 解析成秒。"""
    sec = 0.0
    for part in text.split(":"):
        sec = sec * 60 + float(part)
    return sec


def read_cuts(path: Path):
    """读手动切点：每行一个时间点，支持 秒 / mm:ss / hh:mm:ss，# 后为注释。"""
    cuts = []
    for ln, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        text = line.split("#", 1)[0].strip()
        if not text:
            continue
        try:
            cuts.append(parse_time(text))
        except ValueError:
            raise RuntimeError(f"{path.name} 第 {ln} 行不是时间：{line.strip()}")
    return cuts


def read_ranges(path: Path):
    """读区间清单（Tab 分隔）：

        keep  start  end  [orig_start  orig_end]  标题

    keep 填 1 表示要这一段、0 表示不要；时间支持 秒 / mm:ss / hh:mm:ss。
    最少三列，最后一列当标题（没有就算了）。
    """
    rows = []
    for ln, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        raw = line.split("#", 1)[0].strip()
        if not raw:
            continue
        parts = [p.strip() for p in raw.split("\t")]
        if len(parts) < 3:
            raise RuntimeError(
                f"{path.name} 第 {ln} 行至少要有三列 keep/start/end（用 Tab 分隔）：{line.strip()}")
        keep = parts[0].lower() in ("1", "y", "yes", "true", "k", "要", "留")
        try:
            start, end = parse_time(parts[1]), parse_time(parts[2])
        except ValueError:
            raise RuntimeError(f"{path.name} 第 {ln} 行时间不对：{line.strip()}")
        title = parts[-1] if len(parts) >= 4 else ""
        rows.append({"keep": keep, "start": start, "end": end, "title": title})
    return rows


def snap_point(t, silences, span):
    """把时间点吸附到 ±span 秒内最近的静音中点；没有就原样返回。"""
    if span <= 0 or not silences:
        return t, False
    best = None
    for s, e in silences:
        mid = (s + e) / 2
        if abs(mid - t) <= span and (best is None or abs(mid - t) < abs(best - t)):
            best = mid
    if best is None:
        return t, False
    return best, True


def plan_from_cuts(duration, cuts, min_len, max_len, silences=None, snap=0.0):
    """按人工指定的切点切；给了 snap 才吸附静音，默认完全照写。"""
    pts, snapped = [], 0
    for c in cuts:
        if not (0 < c < duration):
            continue
        if snap > 0:
            c, hit = snap_point(c, silences or [], snap)
            snapped += int(hit)
        pts.append(round(c, 3))
    pts = sorted(set(pts))
    bounds = [0.0] + pts + [duration]
    segs = [(bounds[i], bounds[i + 1], None) for i in range(len(bounds) - 1)]
    for s, e, _ in segs:
        if e - s < min_len:
            print(f"  [警告] 手动切点产生 {e - s:.0f} 秒的段，低于下限 {min_len:.0f} 秒")
        elif e - s > max_len:
            print(f"  [警告] 手动切点产生 {(e - s) / 60:.1f} 分钟的段，超过上限 {max_len / 60:.0f} 分钟")
    if snapped:
        print(f"  [吸附] {snapped} 个切点已挪到最近的静音（±{snap:g} 秒）")
    return segs, snapped


def plan_from_ranges(duration, rows, min_len, max_len, silences=None, snap=0.0):
    """按区间清单切：keep=0 的段直接跳过，因此允许中间留空。"""
    segs, dropped, snapped = [], 0, 0
    for r in rows:
        if not r["keep"]:
            dropped += 1
            continue
        s = min(max(r["start"], 0.0), duration)
        e = min(max(r["end"], 0.0), duration)
        if e - s <= 0.5:
            print(f"  [跳过] {r['title'] or '未命名'}：区间 {r['start']:.1f}–{r['end']:.1f} 秒无效")
            continue
        if snap > 0 and silences:
            s, hit1 = snap_point(s, silences, snap)
            e, hit2 = snap_point(e, silences, snap)
            snapped += int(hit1) + int(hit2)
            s, e = max(0.0, s), min(duration, e)
        if e - s <= 0.5:
            print(f"  [跳过] {r['title'] or '未命名'}：吸附后区间无效")
            continue
        if e - s < min_len:
            print(f"  [警告] {r['title'] or '未命名'} 只有 {e - s:.0f} 秒，低于下限 {min_len:.0f} 秒")
        elif e - s > max_len:
            print(f"  [警告] {r['title'] or '未命名'} {(e - s) / 60:.1f} 分钟，超过上限 {max_len / 60:.0f} 分钟")
        segs.append((s, e, r["title"] or None))
    if dropped:
        print(f"  [区间清单] 跳过 {dropped} 段（keep=0）")
    if snapped:
        print(f"  [吸附] {snapped} 个端点已挪到最近的静音（±{snap:g} 秒）")
    return segs, snapped


def seg_stats(dbs, hop, start, end, thresh_db):
    """片段内语音占比 + 最长连续静音。"""
    i0, i1 = int(start / hop), min(int(end / hop), len(dbs))
    if i1 <= i0:
        return 0.0, end - start
    sub = dbs[i0:i1]
    voiced = sum(1 for x in sub if x >= thresh_db)
    ratio = voiced / len(sub)
    longest, cur = 0.0, 0
    for x in sub:
        if x < thresh_db:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0
    return ratio, longest * hop


def export_wav(src: Path, dst: Path, start: float, end: float):
    dst.parent.mkdir(parents=True, exist_ok=True)
    s0, s1 = int(round(start * SR)), int(round(end * SR))
    with wave.open(str(src)) as r, wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        r.setpos(s0)
        remain = s1 - s0
        while remain > 0:
            n = min(remain, SR * 10)
            data = r.readframes(n)
            if not data:
                break
            w.writeframes(data)
            remain -= n


def md5_file(path: Path, chunk=1 << 20):
    h = hashlib.md5()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def next_seq(manifest: Path, lib, acc, scene, src):
    """从清单里找同 (库,口音,场景,来源) 的最大序号。"""
    pat = re.compile(rf"^{lib}_{acc}_{scene}_{src}_(\d{{4}})$")
    mx = 0
    if manifest.exists():
        with manifest.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                m = pat.match(row.get("file_id", ""))
                if m:
                    mx = max(mx, int(m.group(1)))
    return mx + 1


def append_run_log(db_root: Path, row: dict):
    """每次切分追加一条运行摘要，方便回溯（含 --plan-only）。"""
    log = db_root / "docs" / "reports" / "run_log.csv"
    log.parent.mkdir(parents=True, exist_ok=True)
    header = ["run_time", "mode", "input", "lib", "acc", "scene", "src", "batch",
              "n_input_files", "n_segments", "n_fixed_cuts", "hours",
              "target_sec", "targets", "cuts_file", "ranges_file", "snap", "min_sil", "sil_thresh",
              "annotator", "notes"]
    new = not log.exists()
    with log.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def append_manifest(manifest: Path, rows):
    manifest.parent.mkdir(parents=True, exist_ok=True)
    new = not manifest.exists()
    with manifest.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=S.MANIFEST_HEADER, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)


def auto_thresh(dbs):
    """噪声底 + 6 dB，夹在 [-50, -25] 之间。"""
    if not dbs:
        return -35.0
    s = sorted(dbs)
    p10 = s[max(0, int(len(s) * 0.10) - 1)]
    return float(min(max(p10 + 6, -50), -25))


# ------------------------------------------------------------------ 主流程
_np = None
_audioop = None
try:
    import numpy as _np
except Exception:
    try:
        import audioop as _audioop
    except Exception:
        _audioop = None


def process_one(src: Path, args, tmpdir: Path, seq: int, manifest: Path):
    duration, sr, ch = ffprobe_info(src)
    if duration < args.min:
        print(f"  [SKIP] {src.name}: 总时长 {duration/60:.1f} 分钟 < {args.min/60:.0f} 分钟，"
              f"不适合切库端片段（可作查询/负例素材）")
        return [], 0, seq
    wav = ensure_16k_mono(src, tmpdir)
    dbs, hop = frame_db(wav)
    if args.sil_thresh == "auto":
        thresh = auto_thresh(dbs)
    else:
        thresh = float(args.sil_thresh)
    silences = find_silences(dbs, hop, thresh, args.min_sil)
    manual = bool(getattr(args, "ranges_file", "") or getattr(args, "cuts_file", ""))
    if manual:
        # 手动模式完全照人给的秒数，不做首尾静音裁剪，避免时间被平移
        a, b = 0.0, duration
    else:
        a, b = trim_edge(duration, silences)
    inner = [(s - a, e - a) for s, e in silences if e > a and s < b]
    span = b - a
    dbs2 = dbs[int(round(a / hop)):] if a > 0 else dbs
    snap = float(getattr(args, "snap", 0) or 0)
    if getattr(args, "ranges_file", ""):
        rows_r = read_ranges(Path(args.ranges_file))
        segs, fixed = plan_from_ranges(span, rows_r, args.min, args.max, inner, snap)
    elif getattr(args, "cuts_file", ""):
        cuts = read_cuts(Path(args.cuts_file))
        segs, fixed = plan_from_cuts(span, cuts, args.min, args.max, inner, snap)
    elif getattr(args, "targets", None):
        segs, fixed = plan_sequence(span, inner, dbs2, hop, args.targets, args.min, args.max)
    else:
        segs, fixed = plan_equal(span, inner, dbs2, hop, args.target, args.min, args.max)
    segs = [(s + a, e + a, t) for s, e, t in segs]

    if manual:
        note = f"，端点吸附静音 {fixed} 个" if snap > 0 else "，切点按清单原样"
    else:
        note = f"，其中 {fixed} 刀未落在静音上"
    print(f"\n[{src.name}] 时长 {duration/60:.1f} min，静音阈值 {thresh:.0f} dBFS，"
          f"检出静音 {len(silences)} 段 → {len(segs)} 个片段{note}")
    if args.plan_only:
        for i, (s, e, title) in enumerate(segs, 1):
            tag = f"  {title}" if title else ""
            print(f"  #{i:02d} {s/60:8.2f} – {e/60:8.2f} min  ({(e-s)/60:5.2f} min){tag}")
        print(f"  合计 {sum(e - s for s, e, _ in segs)/3600:.2f} 小时")
        return [], fixed, seq

    scene_dir = S.SCENE_OR_GENRE_DIR[args.scene]
    if args.lib == "STD":
        out_dir = args.db_root / "library" / "STD" / scene_dir
    elif args.lib == "ACC":
        out_dir = args.db_root / "library" / "ACC" / S.ACCENT_DIR_SUFFIX[args.acc] / scene_dir
    else:
        out_dir = args.db_root / "library" / "FILM" / scene_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    total = 0.0
    for i, (s, e, title) in enumerate(segs):
        fid = f"{args.lib}_{args.acc}_{args.scene}_{args.src}_{seq:04d}"
        dst = out_dir / f"{fid}.wav"
        while dst.exists():  # 防撞号
            seq += 1
            fid = f"{args.lib}_{args.acc}_{args.scene}_{args.src}_{seq:04d}"
            dst = out_dir / f"{fid}.wav"
        export_wav(wav, dst, s, e)
        ratio, max_sil = seg_stats(dbs, hop, s, e, thresh)
        dur = e - s
        total += dur
        row = {
            "file_id": fid, "filename": dst.name,
            "rel_path": dst.relative_to(args.db_root).as_posix(),
            "library": args.lib, "accent_code": args.acc,
            "accent_name": S.accent_name(args.acc), "variety": args.variety,
            "region": args.region, "scene_code": args.scene,
            "scene_name": S.scene_name(args.scene),
            "source_id": args.src, "source_name": args.source_name,
            "source_url": args.source_url, "license": args.license,
            "raw_file": src.name if not args.subdir_tag else f"{args.subdir_tag}/{src.name}",
            "orig_start_sec": f"{s:.1f}", "orig_end_sec": f"{e:.1f}",
            "duration_sec": f"{dur:.1f}", "sample_rate": SR, "channels": 1, "bit_depth": 16,
            "speaker_count": "unknown", "speaker_gender": "", "speaker_id": "",
            "content_desc": (
                f"{args.content_desc}｜{title}".strip("｜") if title
                else (args.content_desc or f"待补充：{S.scene_name(args.scene)}片段（{src.stem}）")),
            "transcript": "", "speech_ratio": f"{ratio:.2f}", "max_silence_sec": f"{max_sil:.1f}",
            "noise_type": args.noise, "snr_level": args.snr,
            "channel_type": args.channel,
            "has_music": "1" if (args.lib == "FILM" or args.scene == "S05") else "0",
            "is_spliced": 0, "quality": "B", "qc_status": "pass" if ratio >= S.MIN_SPEECH_RATIO else "warn",
            "is_query_source": 0, "md5": md5_file(dst),
            "seg_method": "manual" if manual else ("silence" if fixed == 0 else "mixed"),
            "batch_id": args.batch, "annotator": args.annotator,
            "annot_date": date.today().isoformat(), "notes": args.notes,
        }
        rows.append(row)
        flag = "" if ratio >= S.MIN_SPEECH_RATIO else "  ⚠ 语音占比低"
        print(f"  #{i+1:02d} {fid}  {dur/60:5.2f} min  语音占比 {ratio:.2f}  最长静音 {max_sil:4.1f}s{flag}")
        seq += 1

    if rows:
        append_manifest(manifest, rows)
    return rows, fixed, seq


def main():
    ap = argparse.ArgumentParser(description="长音频切分为 1~30 分钟库端片段")
    ap.add_argument("-i", "--input", required=True, help="音频文件或目录（目录则批量处理）")
    ap.add_argument("--db-root", default=".", help="库根目录，默认当前目录")
    ap.add_argument("--lib", required=True, choices=["STD", "ACC", "FILM"],
                    help="STD 标准库 / ACC 口音库 / FILM 影视库(大库3)")
    ap.add_argument("--acc", required=True, help="口音/语言码：标准库填 STD；影视库填 STD/YUE/WU…")
    ap.add_argument("--scene", required=True, help="标准/口音库填场景码 S01~S05；影视库填体裁码 F01~F04")
    ap.add_argument("--src", required=True, help="来源ID，如 WS/KES/CV/POD/SELF")
    ap.add_argument("--source-name", default="", help="来源中文名，默认按代码表")
    ap.add_argument("--source-url", default="")
    ap.add_argument("--license", default="内部研究")
    ap.add_argument("--variety", default="", help="标准普通话/口音普通话/方言；默认按口音码推断")
    ap.add_argument("--region", default="")
    ap.add_argument("--content-desc", default="")
    ap.add_argument("--noise", default="clean", choices=sorted(S.NOISE_VALUES))
    ap.add_argument("--snr", default="high", choices=sorted(S.SNR_VALUES))
    ap.add_argument("--channel", default="mic", choices=sorted(S.CHANNEL_VALUES))
    ap.add_argument("--batch", default="B00")
    ap.add_argument("--annotator", default=os.environ.get("USERNAME", ""))
    ap.add_argument("--notes", default="")
    ap.add_argument("--target", type=float, default=600, help="目标片段长度（秒），默认 600")
    ap.add_argument("--targets", default="",
                    help="手动指定多档段长（秒，逗号分隔），按顺序循环，如 120,420,900,1500；"
                         "给了它就忽略 --target")
    ap.add_argument("--cuts-file", default="",
                    help="手动切点文件：每行一个时间点（秒 / mm:ss / hh:mm:ss），"
                         "以 # 开头为注释；按人定的切点切成连续段")
    ap.add_argument("--ranges-file", default="",
                    help="区间清单（Tab 分隔：keep start end [标题]）。keep=1 要、0 不要；"
                         "允许中间留空，用来丢掉广告/片花/片尾")
    ap.add_argument("--snap", type=float, default=0.0,
                    help="手动切点吸附：把端点挪到 ±N 秒内最近的静音（默认 0 = 不吸附，完全照写）")
    ap.add_argument("--min", type=float, default=S.MIN_SEG_SEC, help=f"最短，默认 {S.MIN_SEG_SEC:.0f} 秒")
    ap.add_argument("--max", type=float, default=S.MAX_SEG_SEC, help=f"最长，默认 {S.MAX_SEG_SEC:.0f} 秒")
    ap.add_argument("--min-sil", type=float, default=0.5, help="判定静音的最短时长（秒）")
    ap.add_argument("--sil-thresh", default="-35", help="静音阈值 dBFS，默认 -35；可填 auto")
    ap.add_argument("--plan-only", action="store_true", help="只打印方案，不落盘")
    ap.add_argument("--recursive", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="等于 --plan-only，不写清单")
    args = ap.parse_args()

    args.targets = [float(x) for x in args.targets.replace("，", ",").split(",") if x.strip()]
    for v in args.targets:
        if v <= 0:
            sys.exit(f"--targets 里的段长必须大于 0：{v}")

    args.db_root = Path(args.db_root).resolve()
    if not args.db_root.exists():
        sys.exit(f"库根目录不存在：{args.db_root}\n先跑 python scripts/make_scaffold.py")
    if args.scene not in S.SCENE_OR_GENRE_DIR:
        sys.exit(f"未知场景/体裁码 {args.scene}，可选：{', '.join(S.SCENE_OR_GENRE_DIR)}")
    if args.lib == "FILM":
        if not S.is_genre(args.scene):
            sys.exit("影视库的 --scene 要填体裁码 F01~F04（电影/电视剧/纪录片/综艺）")
        if args.acc not in S.FILM_LANG_DIR:
            sys.exit(f"影视库的 --acc 是语言码，可选：{', '.join(S.FILM_LANG_DIR)}")
    else:
        if S.is_genre(args.scene):
            sys.exit("标准库/口音库不能用体裁码 F01~F04，请填 S01~S05")
        if args.acc not in S.ACCENT_DIR_SUFFIX and args.acc != "STD":
            sys.exit(f"未知口音码 {args.acc}，可选：{', '.join(S.ACCENT_DIR_SUFFIX)}")
        if args.lib == "STD" and args.acc != "STD":
            sys.exit("标准库的 --acc 必须是 STD")
        if args.lib == "ACC" and args.acc == "STD":
            sys.exit("口音库的 --acc 不能是 STD，请填 SW/WU/YUE...")
    if not args.variety:
        args.variety = "标准普通话" if args.acc == "STD" else (
            "方言" if args.acc in {"WU", "YUE", "MIN", "HAKKA", "XIANG", "GAN", "JIN", "HUI"} else "口音普通话")
    if not args.source_name:
        args.source_name = next((s[1] for s in S.SOURCES if s[0] == args.src), args.src)
    if args.plan_only or args.dry_run:
        pass

    src = Path(args.input).resolve()
    if not src.exists():
        sys.exit(f"路径不存在：{src}\n如果是下载出来的目录，说明下载没成功——先看 yt-dlp 那条命令有没有报错。")
    manifest = args.db_root / "docs" / "library_manifest.csv"
    files = []
    if src.is_dir():
        it = src.rglob("*") if args.recursive else src.glob("*")
        files = sorted(p for p in it if p.suffix.lower() in AUDIO_EXT)
        if not files:
            sys.exit(f"目录里没有音频文件：{src}")
    else:
        files = [src]

    seq = next_seq(manifest, args.lib, args.acc, args.scene, args.src)
    args.subdir_tag = ""
    tmpdir = Path(tempfile.mkdtemp(prefix="seg16k_"))
    all_rows, n_fixed = [], 0
    try:
        for f in files:
            if src.is_dir():
                args.subdir_tag = f.parent.name if f.parent != src else ""
            try:
                rows, fixed, seq = process_one(f, args, tmpdir, seq, manifest)
            except RuntimeError as e:
                sys.exit(f"\n[错误] {f.name}：{e}")
            all_rows.extend(rows)
            n_fixed += fixed
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    total = sum(float(r["duration_sec"]) for r in all_rows)
    append_run_log(args.db_root, {
        "run_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "plan" if (args.plan_only or args.dry_run) else "cut",
        "input": str(src),
        "lib": args.lib, "acc": args.acc, "scene": args.scene, "src": args.src,
        "batch": args.batch, "n_input_files": len(files),
        "n_segments": len(all_rows), "n_fixed_cuts": n_fixed,
        "hours": f"{total/3600:.3f}",
        "target_sec": args.target,
        "targets": ",".join(f"{v:g}" for v in args.targets),
        "cuts_file": Path(args.cuts_file).name if args.cuts_file else "",
        "ranges_file": Path(args.ranges_file).name if args.ranges_file else "",
        "snap": args.snap,
        "min_sil": args.min_sil,
        "sil_thresh": args.sil_thresh,
        "annotator": args.annotator, "notes": args.notes,
    })
    if args.ranges_file or args.cuts_file:
        tail = f"端点吸附静音 {n_fixed} 个" if args.snap > 0 else "切点按清单原样"
    else:
        tail = f"{n_fixed} 刀为定长切（建议人工回听边界）"
    print(f"\n完成：{len(all_rows)} 个片段，合计 {total/3600:.2f} 小时，{tail}")
    if all_rows:
        print(f"清单已追加：{manifest}")
        print("下一步：python scripts/qc_library.py")


if __name__ == "__main__":
    main()
