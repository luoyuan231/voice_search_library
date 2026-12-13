# -*- coding: utf-8 -*-
"""生成/补全 STD2 目录骨架：library / raw / docs / docs/reports。"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_schema as S

STD_SCENES = ["S01", "S02", "S03", "S04", "S05"]


def header_if_missing(path: Path, header):
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerow(header)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="项目根目录，默认当前目录")
    args = ap.parse_args()
    root = Path(args.root).resolve()

    for sc in STD_SCENES:
        (root / "library" / "STD" / S.SCENE_OR_GENRE_DIR[sc]).mkdir(parents=True, exist_ok=True)
    (root / "library" / "ACC").mkdir(parents=True, exist_ok=True)
    for code, *_ in S.GENRES:
        (root / "library" / "FILM" / S.GENRE_DIR_SUFFIX[code]).mkdir(parents=True, exist_ok=True)
    (root / "raw").mkdir(exist_ok=True)
    (root / "docs" / "reports").mkdir(parents=True, exist_ok=True)

    header_if_missing(root / "docs" / "library_manifest.csv", S.MANIFEST_HEADER)
    header_if_missing(root / "docs" / "queries.csv", S.QUERY_HEADER)
    header_if_missing(root / "docs" / "source_inventory.csv",
                      ["source_id", "source_name", "type", "url", "license",
                       "download_date", "raw_files", "raw_hours", "usable_hours",
                       "operator", "notes"])
    header_if_missing(root / "docs" / "batch_log.csv",
                      ["batch_id", "date", "action", "lib", "accent", "scene",
                       "n_files", "hours", "operator", "notes"])
    header_if_missing(root / "docs" / "rejected.csv",
                      ["file_id", "raw_file", "reason", "operator", "date", "notes"])

    print("[OK] 骨架已就绪：", root)


if __name__ == "__main__":
    main()
