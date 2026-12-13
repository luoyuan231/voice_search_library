# -*- coding: utf-8 -*-
"""
库端质检 + 时长账本（每次入库后必跑）。

检查项：
  1. 目录/命名是否合规，清单与磁盘是否一一对应
  2. 时长 1~30 分钟、16k/单声道/16bit
  3. 必填字段完整性、枚举值合法性、content_desc 是否还是"待补充"
  4. md5 是否重复（同一文件被切两次 / 换名重复入库）
  5. 分类统计：每个库/口音/场景多少小时、拼接占比、查询源数量、时长分布
  6. --deep N：抽 N 条算语音占比与段内最长静音（需要 numpy 才快）

产出：
  docs/reports/qc_report.md      人看的报告
  docs/reports/hours_summary.csv 给账本/画图用
  docs/reports/stats.json        给脚本用
  --freeze 时再写 docs/manifest_snapshot_YYYYMMDD.csv

用法：
  python scripts/qc_library.py
  python scripts/qc_library.py --deep 20 --freeze
"""
import argparse
import csv
import hashlib
import json
import math
import re
import sys
import wave
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_schema as S

ERROR, WARN = "ERROR", "WARN"


def md5_file(path: Path, chunk=1 << 20):
    h = hashlib.md5()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def wav_info(path: Path):
    try:
        with wave.open(str(path)) as w:
            return {
                "duration": w.getnframes() / w.getframerate(),
                "sr": w.getframerate(),
                "ch": w.getnchannels(),
                "sw": w.getsampwidth(),
            }
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def deep_check(path: Path, win=0.02, thresh=-35.0):
    """返回 (语音占比, 段内最长静音秒)。numpy 不可用时跳过。"""
    try:
        import numpy as np
    except Exception:
        return None, None
    try:
        with wave.open(str(path)) as w:
            sr = w.getframerate()
            win_n = int(sr * win)
            dbs = []
            while True:
                raw = w.readframes(win_n * 500)
                if len(raw) < win_n * 2:
                    break
                x = np.frombuffer(raw[: (len(raw) // (win_n * 2)) * win_n * 2], dtype=np.int16)
                x = x[: (len(x) // win_n) * win_n].astype(np.float32).reshape(-1, win_n) / 32768.0
                rms = np.sqrt((x ** 2).mean(axis=1))
                dbs.extend((20 * np.log10(np.maximum(rms, 1e-9))).tolist())
        if not dbs:
            return 0.0, 0.0
        voiced = sum(1 for d in dbs if d >= thresh)
        longest = cur = 0
        for d in dbs:
            if d < thresh:
                cur += 1
                longest = max(longest, cur)
            else:
                cur = 0
        return voiced / len(dbs), longest * win
    except Exception:
        return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-root", default=".", help="库根目录，默认当前目录")
    ap.add_argument("--deep", type=int, default=0, help="抽检条数，0 表示不抽检")
    ap.add_argument("--no-md5", action="store_true")
    ap.add_argument("--freeze", action="store_true", help="生成冻结快照")
    ap.add_argument("--min-hours", type=float, default=15.0, help="标准库/口音库的目标小时数")
    ap.add_argument("--film-hours", type=float, default=10.0, help="影视库(大库3)的目标小时数")
    args = ap.parse_args()

    root = Path(args.db_root).resolve()
    lib_dir = root / "library"
    meta = root / "docs"
    rep = root / "docs" / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    if not lib_dir.exists():
        sys.exit(f"没有库目录：{lib_dir}")

    issues = []  # (level, code, file, msg)
    rows = {}
    if (meta / "library_manifest.csv").exists():
        with (meta / "library_manifest.csv").open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("file_id"):
                    rows[r["file_id"]] = r
    else:
        issues.append((ERROR, "NO_MANIFEST", "-", "缺少 docs/library_manifest.csv"))

    files = sorted(p for p in lib_dir.rglob("*.wav"))
    if not files:
        issues.append((WARN, "EMPTY", "-", "库里还没有 wav 文件"))

    by_key = defaultdict(lambda: {"n": 0, "sec": 0.0, "spliced_n": 0, "spliced_sec": 0.0,
                                  "qs": 0, "A": 0, "B": 0, "C": 0})
    buckets = Counter()
    md5_map = defaultdict(list)
    seen_ids = set()
    total_sec = 0.0
    name_re = re.compile(S.FILE_ID_RE)

    for p in files:
        rel = p.relative_to(root).as_posix()
        fid = p.stem
        info = wav_info(p)
        if "error" in info:
            issues.append((ERROR, "UNREADABLE", rel, info["error"]))
            continue
        dur = info["duration"]
        total_sec += dur
        parts = p.relative_to(lib_dir).parts
        lib = parts[0] if parts else "?"
        if lib == "FILM":
            acc = (rows.get(fid, {}).get("accent_code") or "?").strip()
        elif lib == "ACC":
            acc = parts[1].split("_")[0] if len(parts) > 2 else "?"
        else:
            acc = "STD"
        scene = S.DIR_TO_CODE.get(parts[-2], "-") if len(parts) > 2 else "-"

        # ---- 命名
        m = name_re.match(fid)
        if not m:
            issues.append((ERROR, "BAD_NAME", rel, "文件名不符合 {库}_{口音}_{场景}_{来源}_{4位序号}"))
        else:
            if m.group(1) != lib or m.group(2) != acc or m.group(3) != scene:
                issues.append((WARN, "NAME_MISMATCH", rel,
                               f"文件名标记 {m.group(1)}/{m.group(2)}/{m.group(3)} 与目录 {lib}/{acc}/{scene} 不一致"))
        # ---- 格式
        if info["sr"] != S.TARGET_SR or info["ch"] != S.TARGET_CH or info["sw"] != S.SAMPLE_WIDTH:
            issues.append((ERROR, "BAD_FORMAT", rel,
                           f"{info['sr']}Hz/{info['ch']}ch/{info['sw']*8}bit，应为 16000/1/16"))
        # ---- 时长
        if dur < S.MIN_SEG_SEC or dur > S.MAX_SEG_SEC:
            issues.append((ERROR, "BAD_DURATION", rel,
                           f"{dur/60:.2f} 分钟，超出 {S.MIN_SEG_SEC/60:.0f}~{S.MAX_SEG_SEC/60:.0f} 分钟"))
        # ---- 清单对应
        if fid not in rows:
            issues.append((ERROR, "NOT_IN_MANIFEST", rel, "磁盘有文件但清单无记录"))
        else:
            r = rows[fid]
            seen_ids.add(fid)
            try:
                if abs(float(r.get("duration_sec") or 0) - dur) > 1.0:
                    issues.append((WARN, "DUR_MISMATCH", rel,
                                   f"清单 {r.get('duration_sec')}s vs 实际 {dur:.1f}s"))
            except ValueError:
                issues.append((WARN, "DUR_PARSE", rel, "duration_sec 不是数字"))
            for key in S.REQUIRED_LIB:
                if not (r.get(key) or "").strip():
                    issues.append((WARN, "MISSING_FIELD", rel, f"必填字段为空：{key}"))
            if (r.get("content_desc") or "").startswith("待补充"):
                issues.append((WARN, "PLACEHOLDER", rel, "content_desc 还是占位文本"))
            checks = {
                "library": S.LIB_VALUES, "quality": S.QUALITY_VALUES, "qc_status": S.QC_VALUES,
                "variety": S.VARIETY_VALUES, "channel_type": S.CHANNEL_VALUES,
                "noise_type": S.NOISE_VALUES, "snr_level": S.SNR_VALUES,
                "seg_method": S.SEG_METHOD_VALUES,
            }
            for k, allowed in checks.items():
                v = (r.get(k) or "").strip()
                if k == "accent_code" and v == "unknown":
                    continue  # 听不出方言时的合法取值，由 quality=C 兜底
                if v and v not in allowed:
                    issues.append((WARN, "BAD_ENUM", rel, f"{k}={v} 不在 {sorted(allowed)}"))
            if r.get("is_query_source") == "1":
                by_key[(lib, acc, scene)]["qs"] += 1
            q = r.get("quality", "")
            if q in ("A", "B", "C"):
                by_key[(lib, acc, scene)][q] += 1
            if r.get("is_spliced") == "1":
                by_key[(lib, acc, scene)]["spliced_n"] += 1
                by_key[(lib, acc, scene)]["spliced_sec"] += dur

        k = by_key[(lib, acc, scene)]
        k["n"] += 1
        k["sec"] += dur
        if dur < 180:
            buckets["1-3 min"] += 1
        elif dur < 600:
            buckets["3-10 min"] += 1
        elif dur < 1200:
            buckets["10-20 min"] += 1
        else:
            buckets["20-30 min"] += 1

        if not args.no_md5:
            md5_map[md5_file(p)].append(rel)

    for fid in rows:
        if fid not in seen_ids:
            issues.append((WARN, "MISSING_FILE", rows[fid].get("rel_path", fid), "清单有记录但磁盘找不到文件"))

    for h, fs in md5_map.items():
        if len(fs) > 1:
            issues.append((ERROR, "DUPLICATE", ", ".join(fs), f"{len(fs)} 个文件 md5 相同"))

    # ---- 抽检
    deep_rows = []
    if args.deep > 0 and files:
        step = max(1, len(files) // args.deep)
        for p in files[::step][: args.deep]:
            ratio, msil = deep_check(p)
            if ratio is None:
                issues.append((WARN, "DEEP_SKIP", p.name, "numpy 不可用，跳过抽检"))
                break
            deep_rows.append((p.name, ratio, msil))
            if ratio < S.MIN_SPEECH_RATIO:
                issues.append((WARN, "LOW_SPEECH", p.relative_to(root).as_posix(), f"语音占比 {ratio:.2f}"))
            if msil > S.MAX_INNER_SILENCE_SEC:
                issues.append((WARN, "LONG_SILENCE", p.relative_to(root).as_posix(), f"段内最长静音 {msil:.1f}s"))

    # ---- 汇总
    lib_total = defaultdict(float)
    for (lib, acc, scene), v in by_key.items():
        lib_total[lib] += v["sec"]

    out_csv = rep / "hours_summary.csv"
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["library", "accent_code", "accent_name", "scene_code", "scene_name",
                    "n_files", "hours", "hours_pct_in_library", "n_spliced", "spliced_hours",
                    "n_query_source", "n_A", "n_B", "n_C"])
        for (lib, acc, scene), v in sorted(by_key.items()):
            w.writerow([lib, acc, S.accent_name(acc), scene, S.scene_name(scene),
                        v["n"], f"{v['sec']/3600:.3f}",
                        f"{(v['sec']/lib_total[lib]*100 if lib_total[lib] else 0):.1f}",
                        v["spliced_n"], f"{v['spliced_sec']/3600:.3f}", v["qs"],
                        v["A"], v["B"], v["C"]])

    n_err = sum(1 for i in issues if i[0] == ERROR)
    n_warn = sum(1 for i in issues if i[0] == WARN)
    stats = {
        "date": date.today().isoformat(),
        "n_files": len(files),
        "total_hours": round(total_sec / 3600, 3),
        "hours_by_library": {k: round(v / 3600, 3) for k, v in lib_total.items()},
        "duration_buckets": dict(buckets),
        "n_error": n_err, "n_warn": n_warn,
        "n_spliced": sum(v["spliced_n"] for v in by_key.values()),
        "n_query_source": sum(v["qs"] for v in by_key.values()),
    }
    (rep / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- Markdown 报告
    L = []
    L.append(f"# 库端质检报告（{date.today().isoformat()}）\n")
    L.append(f"- 库根目录：`{root}`")
    L.append(f"- 片段总数：**{len(files)}**，总时长：**{total_sec/3600:.2f} 小时**")
    for lib, target in (("STD", args.min_hours), ("ACC", args.min_hours), ("FILM", args.film_hours)):
        h = lib_total.get(lib, 0) / 3600
        flag = "✅" if h >= target else "❌"
        L.append(f"- {S.lib_name(lib)}：**{h:.2f} h** / 目标 {target:.0f} h {flag}")
    L.append(f"- 检查结果：ERROR **{n_err}**，WARN **{n_warn}**，"
             f"拼接片段 {stats['n_spliced']}，查询源 {stats['n_query_source']}\n")

    L.append("## 一、分类时长\n")
    L.append("| 库 | 口音 | 场景 | 条数 | 小时 | 占本库 | 拼接 | 查询源 | A/B/C |")
    L.append("|---|---|---|---:|---:|---:|---:|---:|---|")
    for (lib, acc, scene), v in sorted(by_key.items(), key=lambda kv: (kv[0][0], -kv[1]["sec"])):
        L.append(f"| {lib} | {S.accent_name(acc)} | {S.scene_name(scene)} | {v['n']} | "
                 f"{v['sec']/3600:.2f} | {(v['sec']/lib_total[lib]*100 if lib_total[lib] else 0):.0f}% | "
                 f"{v['spliced_n']} | {v['qs']} | {v['A']}/{v['B']}/{v['C']} |")

    L.append("\n## 二、片段长度分布\n")
    L.append("| 区间 | 条数 | 说明 |")
    L.append("|---|---:|---|")
    for k, note in [("1-3 min", "短样本，专门考 DTW 短查询"), ("3-10 min", "中短样本"),
                    ("10-20 min", "主力"), ("20-30 min", "长片段，考验端点检测")]:
        L.append(f"| {k} | {buckets.get(k, 0)} | {note} |")

    if deep_rows:
        L.append("\n## 三、抽检（语音占比 / 段内最长静音）\n")
        L.append("| 文件 | 语音占比 | 最长静音(s) |")
        L.append("|---|---:|---:|")
        for n, r, m in deep_rows:
            L.append(f"| {n} | {r:.2f} | {m:.1f} |")

    L.append("\n## 四、问题清单\n")
    if not issues:
        L.append("没有发现问题。")
    else:
        cnt = Counter(i[1] for i in issues)
        L.append("| 类型 | 数量 | 含义 |")
        L.append("|---|---:|---|")
        meaning = {
            "BAD_NAME": "命名不合规", "NAME_MISMATCH": "文件名与目录不一致",
            "BAD_FORMAT": "采样率/声道/位深不对", "BAD_DURATION": "时长越界",
            "NOT_IN_MANIFEST": "磁盘有文件但清单没登记", "MISSING_FILE": "清单有登记但文件丢了",
            "MISSING_FIELD": "必填字段为空", "PLACEHOLDER": "内容描述还是占位文本",
            "BAD_ENUM": "枚举值非法", "DUPLICATE": "md5 重复", "UNREADABLE": "文件读不了",
            "LOW_SPEECH": "语音占比低", "LONG_SILENCE": "段内静音过长",
            "DUR_MISMATCH": "清单时长与实际不符", "NO_MANIFEST": "没有清单",
            "EMPTY": "库是空的", "DEEP_SKIP": "抽检跳过",
        }
        for code, c in cnt.most_common():
            L.append(f"| {code} | {c} | {meaning.get(code, '')} |")
        L.append("\n<details><summary>展开前 60 条明细</summary>\n")
        for lvl, code, f, msg in issues[:60]:
            L.append(f"- `{lvl}` **{code}** `{f}` — {msg}")
        L.append("\n</details>")

    L.append("\n## 五、下一步\n")
    todo = []
    if n_err:
        todo.append("先清 ERROR（格式、命名、重复、缺登记），这些会让后面的实验读错数据。")
    if any(c == "PLACEHOLDER" for _, c, _, _ in issues):
        todo.append("补 `content_desc`：一句话写清内容，后面抽检和写论文举例都要用。")
    if any(c == "MISSING_FIELD" for _, c, _, _ in issues):
        todo.append("补必填字段（说话人数、性别、信道、噪声等），否则没法按场景/口音切实验。")
    if any(c == "LOW_SPEECH" or c == "LONG_SILENCE" for _, c, _, _ in issues):
        todo.append("回听语音占比低/静音过长的片段，考虑重新下刀或降级为 C。")
    todo.append("达到 15 h 且 ERROR=0 后，跑 `--freeze` 冻结一版并写 CHANGELOG。")
    for i, t in enumerate(todo, 1):
        L.append(f"{i}. {t}")

    (rep / "qc_report.md").write_text("\n".join(L), encoding="utf-8")

    if args.freeze:
        snap = meta / f"manifest_snapshot_{date.today():%Y%m%d}.csv"
        with snap.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=S.MANIFEST_HEADER, extrasaction="ignore")
            w.writeheader()
            for r in rows.values():
                w.writerow(r)
        print(f"[freeze] 快照：{snap}")

    print(f"文件 {len(files)} 个，{total_sec/3600:.2f} 小时；ERROR {n_err} / WARN {n_warn}")
    print(f"报告：{rep / 'qc_report.md'}")
    print(f"账本：{out_csv}")
    if n_err:
        sys.exit(1)


if __name__ == "__main__":
    main()
