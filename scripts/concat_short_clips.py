# -*- coding: utf-8 -*-
"""
短句语料 → 1~30 分钟"拼接片段"（口音库补充通道）。

为什么需要它：KeSpeech / Common Voice / AISHELL 这类开源方言数据是 3~10 秒一条的短句，
而本项目的检索单元是 1~30 分钟片段。做法是把"同一说话人、同一场景"的短句按顺序拼起来，
中间插入 0.3~0.5 s 静音，凑够 1 分钟以上。

代价：拼接点是人造的声学跳变，DTW 经过拼接点会失配。所以：
  * `is_spliced=1` 必须如实标注，评测时单独统计（建议 v1.0 中占比 ≤20%）；
  * 单段不要拼太多条（默认上限 200 条），否则片段内部一致性太差；
  * 拼接片段不能当查询源（is_query_source 恒为 0）。

用法：
python scripts/concat_short_clips.py -i raw/KES_SW/SPK0012 \
    --lib ACC --acc SW --scene S03 --src KES --speaker-id KES-SPK0012 \
    --target 600 --gap 0.4 --batch B01_pilot
"""
import argparse
import csv
import re
import shutil
import sys
import tempfile
import wave
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_schema as S
import segment_long_audio as SLA


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.stem)]


def to_16k(path: Path, tmpdir: Path) -> Path:
    return SLA.ensure_16k_mono(path, tmpdir)


def concat_group(srcs, dst: Path, gap_sec: float):
    gap = b"\x00\x00" * int(S.TARGET_SR * gap_sec)
    total = 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(S.TARGET_SR)
        for i, p in enumerate(srcs):
            if i:
                w.writeframes(gap)
            with wave.open(str(p)) as r:
                w.writeframes(r.readframes(r.getnframes()))
            total += 1
    with wave.open(str(dst)) as w:
        return w.getnframes() / w.getframerate()


def main():
    ap = argparse.ArgumentParser(description="短句拼接成 1~30 分钟片段")
    ap.add_argument("-i", "--input", required=True, help="同一说话人的短句目录")
    ap.add_argument("--db-root", default=".", help="库根目录，默认当前目录")
    ap.add_argument("--lib", default="ACC", choices=["STD", "ACC"])
    ap.add_argument("--acc", required=True)
    ap.add_argument("--scene", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--source-name", default="")
    ap.add_argument("--source-url", default="")
    ap.add_argument("--license", default="学术申请")
    ap.add_argument("--region", default="")
    ap.add_argument("--speaker-id", default="")
    ap.add_argument("--speaker-gender", default="")
    ap.add_argument("--content-desc", default="")
    ap.add_argument("--target", type=float, default=600)
    ap.add_argument("--min", type=float, default=S.MIN_SEG_SEC)
    ap.add_argument("--max", type=float, default=S.MAX_SEG_SEC)
    ap.add_argument("--gap", type=float, default=0.4, help="拼接处静音秒数")
    ap.add_argument("--max-clips", type=int, default=200, help="单段最多拼多少条")
    ap.add_argument("--min-clip", type=float, default=0.3)
    ap.add_argument("--batch", default="B00")
    ap.add_argument("--annotator", default="")
    ap.add_argument("--recursive", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    root = Path(args.db_root).resolve()
    if not root.exists():
        sys.exit(f"库根目录不存在：{root}")
    src_dir = Path(args.input).resolve()
    it = src_dir.rglob("*") if args.recursive else src_dir.glob("*")
    clips = sorted([p for p in it if p.suffix.lower() in SLA.AUDIO_EXT], key=natural_key)
    if not clips:
        sys.exit(f"没有音频：{src_dir}")

    tmpdir = Path(tempfile.mkdtemp(prefix="cat16k_"))
    try:
        # 预转换 + 读时长
        items = []
        for p in clips:
            q = to_16k(p, tmpdir)
            with wave.open(str(q)) as w:
                d = w.getnframes() / w.getframerate()
            if d >= args.min_clip:
                items.append((q, d, p.name))
        total_src = sum(d for _, d, _ in items)
        print(f"输入 {len(clips)} 条，有效 {len(items)} 条，合计 {total_src/60:.1f} 分钟")

        # 贪心分组
        groups, cur, cur_dur = [], [], 0.0
        for q, d, name in items:
            if cur and (cur_dur + d > args.target or len(cur) >= args.max_clips):
                groups.append(cur)
                cur, cur_dur = [], 0.0
            cur.append((q, d, name))
            cur_dur += d
        if cur:
            groups.append(cur)

        manifest = root / "docs" / "library_manifest.csv"
        seq = SLA.next_seq(manifest, args.lib, args.acc, args.scene, args.src)
        out_dir = (root / "library" / "STD" / S.SCENE_DIR_SUFFIX[args.scene]) if args.lib == "STD" else (
            root / "library" / "ACC" / S.ACCENT_DIR_SUFFIX[args.acc] / S.SCENE_DIR_SUFFIX[args.scene])
        rows, used = [], 0.0
        for gi, g in enumerate(groups, 1):
            dur_est = sum(d for _, d, _ in g) + args.gap * (len(g) - 1)
            if dur_est < args.min:
                print(f"  [SKIP] 第 {gi} 组只有 {dur_est/60:.2f} 分钟，不够 {args.min/60:.0f} 分钟")
                continue
            if dur_est > args.max:
                print(f"  [SKIP] 第 {gi} 组 {dur_est/60:.1f} 分钟超出上限（调小 --target 或 --max-clips）")
                continue
            fid = f"{args.lib}_{args.acc}_{args.scene}_{args.src}_{seq:04d}"
            dst = out_dir / f"{fid}.wav"
            if args.dry_run:
                print(f"  #{gi:02d} 预计 {len(g)} 条 → {dur_est/60:.2f} 分钟 ({fid})")
                seq += 1
                continue
            real_dur = concat_group([q for q, _, _ in g], dst, args.gap)
            seq += 1
            if real_dur < args.min or real_dur > args.max:
                dst.unlink(missing_ok=True)
                print(f"  [SKIP] {fid} 实际 {real_dur/60:.2f} 分钟越界，已删除")
                continue
            used += real_dur
            rows.append({
                "file_id": fid, "filename": dst.name,
                "rel_path": dst.relative_to(root).as_posix(),
                "library": args.lib, "accent_code": args.acc,
                "accent_name": S.accent_name(args.acc),
                "variety": "标准普通话" if args.acc == "STD" else "口音普通话",
                "region": args.region, "scene_code": args.scene,
                "scene_name": S.scene_name(args.scene),
                "source_id": args.src,
                "source_name": args.source_name or next((s[1] for s in S.SOURCES if s[0] == args.src), args.src),
                "source_url": args.source_url, "license": args.license,
                "raw_file": src_dir.name,
                "orig_start_sec": "", "orig_end_sec": "",
                "duration_sec": f"{real_dur:.1f}", "sample_rate": S.TARGET_SR,
                "channels": 1, "bit_depth": 16,
                "speaker_count": "1", "speaker_gender": args.speaker_gender,
                "speaker_id": args.speaker_id,
                "content_desc": args.content_desc or f"待补充：{len(g)} 条短句拼接（{src_dir.name}）",
                "transcript": "",
                "speech_ratio": f"{1 - args.gap*(len(g)-1)/real_dur:.2f}",
                "max_silence_sec": f"{args.gap:.1f}",
                "noise_type": "clean", "snr_level": "high", "channel_type": "mic",
                "has_music": 0, "is_spliced": 1, "quality": "B",
                "qc_status": "pass", "is_query_source": 0,
                "md5": SLA.md5_file(dst), "seg_method": "concat",
                "batch_id": args.batch, "annotator": args.annotator or "unknown",
                "annot_date": date.today().isoformat(),
                "notes": f"拼接 {len(g)} 条：{g[0][2]} … {g[-1][2]}",
            })
            print(f"  #{gi:02d} {fid}  {len(g):3d} 条  {real_dur/60:5.2f} 分钟")
        if rows and not args.dry_run:
            SLA.append_manifest(manifest, rows)
        print(f"\n完成：{len(rows)} 个拼接片段，合计 {used/3600:.2f} 小时")
        if total_src - used > args.min and not rows:
            print("提示：素材总长够但分组后都不达标，可把多个说话人/多个来源的短句合并，"
                  "或降低 --target。")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()
