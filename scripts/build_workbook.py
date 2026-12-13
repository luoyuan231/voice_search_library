# -*- coding: utf-8 -*-
"""
生成《建库登记表.xlsx》：字段字典 + 库端清单 + 查询清单 + 代码表 + 时长账本 + 排期 + 验收。

所有表头、代码表都从 db_schema.py 取，改规范后重跑本脚本即可，避免"文档/表格/脚本"三套不一致。

用法：
    python scripts/build_workbook.py            # 输出到项目根目录 建库登记表.xlsx
    python scripts/build_workbook.py -o out.xlsx
"""
import argparse
import sys
from pathlib import Path

import xlsxwriter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_schema as S

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "库端清单"
QUERIES = "查询清单"
LEDGER = "时长账本"

TARGET_STD = {
    "S01": 2.0, "S02": 2.0, "S03": 4.0, "S04": 1.5, "S05": 1.5,
}
TARGET_ACC = {
    "NE": 1.0, "BJ": 1.0, "JL": 1.0, "JIAO": 1.0, "ZY": 1.0,
    "LY": 1.0, "SW": 1.0, "JH": 1.0,
    "YUE": 2.0, "WU": 2.0, "MIN": 1.0, "HAKKA": 1.0, "XIANG": 0.5, "GAN": 0.5,
    "JIN": 0.0, "HUI": 0.0,
}
TARGET_FILM = {"F01": 4.0, "F02": 3.0, "F03": 2.0, "F04": 1.0}   # 影视库 10 h

WIDTH = {
    "file_id": 24, "filename": 26, "rel_path": 46, "library": 8, "accent_code": 9,
    "accent_name": 12, "variety": 12, "region": 12, "scene_code": 9, "scene_name": 14,
    "source_id": 10, "source_name": 16, "source_url": 30, "license": 14, "raw_file": 26,
    "orig_start_sec": 12, "orig_end_sec": 12, "duration_sec": 11, "sample_rate": 10,
    "channels": 8, "bit_depth": 8, "speaker_count": 11, "speaker_gender": 11,
    "speaker_id": 13, "content_desc": 40, "transcript": 30, "speech_ratio": 10,
    "max_silence_sec": 13, "noise_type": 11, "snr_level": 9, "channel_type": 11,
    "has_music": 9, "is_spliced": 9, "quality": 9, "qc_status": 10, "is_query_source": 11,
    "md5": 34, "seg_method": 11, "batch_id": 13, "annotator": 11, "annot_date": 12, "notes": 30,
    "query_id": 10, "src_file_id": 24, "src_start_sec": 12, "src_end_sec": 12,
    "record_device": 20, "record_app": 16, "distance_m": 10, "environment": 14,
    "speech_rate": 10, "gt_verified": 10, "created_date": 12,
}


def build(path: Path):
    wb = xlsxwriter.Workbook(str(path), {"nan_inf_to_errors": True})
    wb.set_properties({"title": "语音检索建库登记表", "subject": "库端/查询端台账",
                       "author": "建库脚本自动生成", "comments": "由 scripts/build_workbook.py 生成"})

    # ---------------- 格式
    f_title = wb.add_format({"bold": True, "font_size": 16, "font_color": "#1F3864"})
    f_h1 = wb.add_format({"bold": True, "font_size": 12, "font_color": "#1F3864", "bottom": 1})
    f_note = wb.add_format({"font_size": 10, "font_color": "#595959", "text_wrap": True, "valign": "top"})
    f_head = wb.add_format({"bold": True, "font_color": "white", "bg_color": "#2F5597",
                            "border": 1, "border_color": "#8EA9DB", "align": "center",
                            "valign": "vcenter", "text_wrap": True, "font_size": 10})
    f_sec = wb.add_format({"bold": True, "bg_color": "#D9E2F3", "border": 1, "border_color": "#8EA9DB"})
    f_cell = wb.add_format({"border": 1, "border_color": "#BFBFBF", "font_size": 10,
                            "valign": "top", "text_wrap": False})
    f_cell_wrap = wb.add_format({"border": 1, "border_color": "#BFBFBF", "font_size": 10,
                                 "valign": "top", "text_wrap": True})
    f_input = wb.add_format({"border": 1, "border_color": "#BFBFBF", "bg_color": "#FFF2CC",
                             "font_size": 10})
    f_auto = wb.add_format({"border": 1, "border_color": "#BFBFBF", "bg_color": "#F2F2F2",
                            "font_size": 10})
    f_num = wb.add_format({"border": 1, "border_color": "#BFBFBF", "font_size": 10, "num_format": "0.0"})
    f_num2 = wb.add_format({"border": 1, "border_color": "#BFBFBF", "font_size": 10, "num_format": "0.00"})
    f_pct = wb.add_format({"border": 1, "border_color": "#BFBFBF", "font_size": 10, "num_format": "0%"})
    f_bad = wb.add_format({"bg_color": "#FFC7CE", "font_color": "#9C0006"})
    f_warn = wb.add_format({"bg_color": "#FFEB9C", "font_color": "#9C6500"})
    f_gray = wb.add_format({"bg_color": "#D9D9D9", "font_color": "#595959"})
    f_total = wb.add_format({"bold": True, "bg_color": "#D9E2F3", "border": 1, "num_format": "0.00"})

    # =========================================================== 说明
    ws = wb.add_worksheet("说明")
    ws.hide_gridlines(2)
    ws.set_column("A:A", 3)
    ws.set_column("B:B", 22)
    ws.set_column("C:C", 90)
    ws.write("B2", "语音检索建库登记表 v1.0", f_title)
    ws.write("B3", "配套：01_建库工作流程.md / 02_目录_命名_标签_元数据规范.md / 03_查询集与评测协议.md", f_note)

    rows = [
        ("三个硬指标", "① 标准库 ≥15 h、口音库 ≥15 h、影视库(大库3) ≥10 h；② 每段 1–30 min；③ 查询源占 10%（is_query_source=1）"),
        ("怎么用", "库里每切出一条片段，就在「库端清单」加一行；录一条查询，就在「查询清单」加一行。不要另建表。"),
        ("自动列", "灰底列由脚本写（file_id/duration/md5/speech_ratio…），手改会和实际文件对不上。"),
        ("可编辑列", "黄底列需要你填或确认（目标小时、标签、内容描述、备注）。"),
        ("枚举列", "带下拉箭头的列只能选，不要手输；填错会被 qc_library.py 报 BAD_ENUM。"),
        ("必填", "「02 规范」第 6 节列了 42 个字段，必填项空一个就报 WARN，冻结前必须清零。"),
        ("时长账本", "「时长账本」用 SUMIFS 自动汇总，改完清单按 F9 重算。目标值可以按实际情况改。"),
        ("不要做的事", "不要把 CSV 另存为 xlsx 再覆盖；不要按 duration 排序后保存；不要手工改 file_id。"),
        ("导出 CSV", "需要给脚本读时，用「库端清单」另存为 UTF-8 CSV，或直接用 docs/library_manifest.csv。"),
    ]
    r = 5
    for k, v in rows:
        ws.write(r, 1, k, f_sec)
        ws.write(r, 2, v, f_note)
        ws.set_row(r, 30)
        r += 1

    r += 1
    ws.write(r, 1, "一条库端记录的示例", f_h1)
    r += 1
    sample = {
        "file_id": "ACC_SW_S03_KES_0021", "filename": "ACC_SW_S03_KES_0021.wav",
        "rel_path": "library/ACC/SW_southwest/S03_interview/ACC_SW_S03_KES_0021.wav",
        "library": "ACC", "accent_code": "SW", "accent_name": "西南官话",
        "variety": "口音普通话", "region": "四川成都", "scene_code": "S03",
        "scene_name": "访谈/对话", "source_id": "KES", "source_name": "KeSpeech",
        "source_url": "https://modelscope.cn/datasets/KeSpeech", "license": "学术申请",
        "raw_file": "kes_spk0231_01.wav", "orig_start_sec": 120.0, "orig_end_sec": 775.5,
        "duration_sec": 655.5, "sample_rate": 16000, "channels": 1, "bit_depth": 16,
        "speaker_count": "2", "speaker_gender": "mixed", "speaker_id": "KES-SPK0231",
        "content_desc": "两人聊成都房价，语速偏快，有笑声", "transcript": "",
        "speech_ratio": 0.86, "max_silence_sec": 4.2, "noise_type": "clean", "snr_level": "high",
        "channel_type": "mic", "has_music": 0, "is_spliced": 0, "quality": "B",
        "qc_status": "pass", "is_query_source": 1, "md5": "9f2c…（32 位）",
        "seg_method": "silence", "batch_id": "B03_kes_sw", "annotator": "范依依",
        "annot_date": "2026-12-02", "notes": "第 3 分钟有 6 s 静音，不影响",
    }
    ws.write(r, 1, "字段", f_head)
    ws.write(r, 2, "值", f_head)
    r += 1
    for k, _, _, _, _ in S.FIELDS_LIB:
        if k in sample:
            ws.write(r, 1, k, f_cell)
            v = sample[k]
            ws.write(r, 2, v, f_num if isinstance(v, (int, float)) else f_cell)
            r += 1

    # =========================================================== 清单
    def write_manifest_sheet(name, fields, extra_valid=None):
        ws = wb.add_worksheet(name)
        for c, (key, cn, req, ex, note) in enumerate(fields):
            ws.write(0, c, f"{cn}\n{key}" + ("*" if req else ""), f_head)
            ws.set_column(c, c, WIDTH.get(key, 14))
        ws.set_row(0, 44)
        ws.freeze_panes(1, 2)
        ws.autofilter(0, 0, 2000, len(fields) - 1)
        for c in range(len(fields)):
            for r in range(1, 2001):
                ws.write_blank(r, c, None, f_cell)
        # 提示：必填标记
        ws.write(2002, 0, "带 * 为必填；灰底=脚本自动写，黄底=人工填。", f_note)
        return ws

    ws = write_manifest_sheet(MANIFEST, S.FIELDS_LIB)
    col = {f[0]: i for i, f in enumerate(S.FIELDS_LIB)}
    validations = {
        "library": ["STD", "ACC", "FILM"],
        "accent_code": [a[0] for a in S.ACCENTS] + ["unknown"],
        "scene_code": [s[0] for s in S.SCENES] + [g[0] for g in S.GENRES],
        "variety": sorted(S.VARIETY_VALUES),
        "quality": sorted(S.QUALITY_VALUES),
        "qc_status": sorted(S.QC_VALUES),
        "channel_type": sorted(S.CHANNEL_VALUES),
        "noise_type": sorted(S.NOISE_VALUES),
        "snr_level": sorted(S.SNR_VALUES),
        "seg_method": sorted(S.SEG_METHOD_VALUES),
        "speaker_count": ["1", "2", "3", "many", "unknown"],
        "speaker_gender": ["M", "F", "mixed", "unknown"],
        "has_music": ["0", "1"],
        "is_spliced": ["0", "1"],
        "is_query_source": ["0", "1"],
    }
    for key, values in validations.items():
        ws.data_validation(1, col[key], 2000, col[key],
                           {"validate": "list", "source": values,
                            "error_title": "取值不合法",
                            "error_message": f"{key} 只能从下拉里选：{', '.join(values)}"})

    dur_c = col["duration_sec"]
    ws.conditional_format(1, dur_c, 2000, dur_c, {
        "type": "formula",
        "criteria": f'=AND(${chr(65+dur_c)}2<>"",OR(${chr(65+dur_c)}2<{S.MIN_SEG_SEC},'
                    f'${chr(65+dur_c)}2>{S.MAX_SEG_SEC}))',
        "format": f_bad})
    qc_c = col["qc_status"]
    ws.conditional_format(1, qc_c, 2000, qc_c, {"type": "cell", "criteria": "==",
                                                "value": '"warn"', "format": f_warn})
    ws.conditional_format(1, qc_c, 2000, qc_c, {"type": "cell", "criteria": "==",
                                                "value": '"reject"', "format": f_bad})
    q_c = col["quality"]
    ws.conditional_format(1, q_c, 2000, q_c, {"type": "cell", "criteria": "==",
                                              "value": '"C"', "format": f_gray})

    ws2 = write_manifest_sheet(QUERIES, S.FIELDS_QUERY)
    c2 = {f[0]: i for i, f in enumerate(S.FIELDS_QUERY)}
    ws2.data_validation(1, c2["gt_verified"], 2000, c2["gt_verified"],
                        {"validate": "list", "source": ["0", "1"]})
    ws2.data_validation(1, c2["speech_rate"], 2000, c2["speech_rate"],
                        {"validate": "list", "source": ["slow", "normal", "fast"]})
    ws2.data_validation(1, c2["accent_code"], 2000, c2["accent_code"],
                        {"validate": "list", "source": [a[0] for a in S.ACCENTS] + ["unknown"]})
    ws2.conditional_format(1, c2["gt_verified"], 2000, c2["gt_verified"],
                           {"type": "cell", "criteria": "==", "value": '"0"', "format": f_warn})

    # =========================================================== 代码表
    ws = wb.add_worksheet("代码表_场景")
    head = ["场景码", "场景", "英文", "说明", "是否进小库", "标准库建议占比", "口音库建议占比"]
    for c, h in enumerate(head):
        ws.write(0, c, h, f_head)
    ws.set_column("A:A", 9); ws.set_column("B:B", 16); ws.set_column("C:C", 18)
    ws.set_column("D:D", 46); ws.set_column("E:E", 12); ws.set_column("F:G", 15)
    for r, (code, cn, en, desc, pilot, p1, p2) in enumerate(S.SCENES, 1):
        ws.write(r, 0, code, f_cell)
        ws.write(r, 1, cn, f_cell)
        ws.write(r, 2, en, f_cell)
        ws.write(r, 3, desc, f_cell_wrap)
        ws.write(r, 4, "是" if pilot else "", f_cell)
        ws.write(r, 5, p1, f_cell)
        ws.write(r, 6, p2, f_cell)
    ws.freeze_panes(1, 0)

    ws = wb.add_worksheet("代码表_口音")
    head = ["口音码", "口音", "大类", "代表地区", "语种变体", "备注"]
    for c, h in enumerate(head):
        ws.write(0, c, h, f_head)
    ws.set_column("A:A", 10); ws.set_column("B:B", 14); ws.set_column("C:C", 12)
    ws.set_column("D:D", 26); ws.set_column("E:E", 14); ws.set_column("F:F", 40)
    for r, (code, cn, grp, reg, var, pilot, note) in enumerate(S.ACCENTS, 1):
        ws.write(r, 0, code, f_cell)
        ws.write(r, 1, cn, f_cell)
        ws.write(r, 2, grp, f_cell)
        ws.write(r, 3, reg, f_cell)
        ws.write(r, 4, var, f_cell)
        ws.write(r, 5, note, f_cell)
    ws.freeze_panes(1, 0)

    ws = wb.add_worksheet("代码表_体裁")
    head = ["体裁码", "体裁", "英文", "说明", "是否进小库", "备注"]
    for c, h in enumerate(head):
        ws.write(0, c, h, f_head)
    ws.set_column("A:A", 9); ws.set_column("B:B", 14); ws.set_column("C:C", 12)
    ws.set_column("D:D", 52); ws.set_column("E:E", 12); ws.set_column("F:F", 26)
    for r, (code, cn, en, desc, note) in enumerate(S.GENRES, 1):
        ws.write(r, 0, code, f_cell)
        ws.write(r, 1, cn, f_cell)
        ws.write(r, 2, en, f_cell)
        ws.write(r, 3, desc, f_cell_wrap)
        ws.write(r, 4, "是" if code in ("F01", "F03") else "", f_cell)
        ws.write(r, 5, note, f_cell)
    ws.write(len(S.GENRES) + 2, 0,
             "影视库路径：library/FILM/<体裁>/，文件名 FILM_<语言>_<体裁>_<来源>_<序号>.wav", f_note)

    ws = wb.add_worksheet("代码表_来源")
    head = ["来源ID", "名称", "类型", "获取方式", "形态", "许可要点"]
    for c, h in enumerate(head):
        ws.write(0, c, h, f_head)
    ws.set_column("A:A", 10); ws.set_column("B:B", 24); ws.set_column("C:C", 14)
    ws.set_column("D:E", 18); ws.set_column("F:F", 40)
    for r, row in enumerate(S.SOURCES, 1):
        for c, v in enumerate(row):
            ws.write(r, c, v, f_cell)

    # =========================================================== 时长账本
    ws = wb.add_worksheet(LEDGER)
    ws.set_column("A:A", 8); ws.set_column("B:B", 10); ws.set_column("C:C", 16)
    ws.set_column("D:G", 13)
    ws.write("A1", "时长账本（SUMIFS 自动汇总；改完清单按 F9）", f_title)
    ws.write("A2", "目标小时是可编辑的计划值，按实际口音策略调整；缺口 = MAX(0, 目标-已入库)。", f_note)
    head = ["库", "代码", "名称", "目标(h)", "已入库(h)", "缺口(h)", "达成率"]
    for c, h in enumerate(head):
        ws.write(3, c, h, f_head)

    def sumifs(lib, code, by_scene=True):
        col2 = "I" if by_scene else "E"
        return (f"=IFERROR(SUMIFS('{MANIFEST}'!$R$2:$R$5000,'{MANIFEST}'!$D$2:$D$5000,"
                f"$A{{r}},'{MANIFEST}'!${col2}$2:${col2}$5000,$B{{r}})/3600,0)")

    r = 4
    std_start = r
    for code, cn, *_ in S.SCENES:
        ws.write(r, 0, "STD", f_cell)
        ws.write(r, 1, code, f_cell)
        ws.write(r, 2, cn, f_cell)
        ws.write_number(r, 3, TARGET_STD[code], f_input)
        ws.write_formula(r, 4, sumifs("STD", code, True).format(r=r + 1), f_num2, 0)
        ws.write_formula(r, 5, f"=MAX(0,D{r+1}-E{r+1})", f_num2, 0)
        ws.write_formula(r, 6, f"=IFERROR(E{r+1}/D{r+1},0)", f_pct, 0)
        r += 1
    std_end = r - 1

    r += 1
    ws.write(r, 0, "口音库 ACC", f_sec)
    for c in range(1, 7):
        ws.write_blank(r, c, None, f_sec)
    r += 1
    acc_start = r
    for code, cn, grp, reg, var, pilot, note in S.ACCENTS:
        if code == "STD":
            continue
        ws.write(r, 0, "ACC", f_cell)
        ws.write(r, 1, code, f_cell)
        ws.write(r, 2, cn, f_cell)
        ws.write_number(r, 3, TARGET_ACC.get(code, 0.0), f_input)
        ws.write_formula(r, 4, sumifs("ACC", code, False).format(r=r + 1), f_num2, 0)
        ws.write_formula(r, 5, f"=MAX(0,D{r+1}-E{r+1})", f_num2, 0)
        ws.write_formula(r, 6, f"=IFERROR(E{r+1}/D{r+1},0)", f_pct, 0)
        r += 1
    acc_end = r - 1

    r += 1
    ws.write(r, 0, "影视库 FILM（大库3）", f_sec)
    for c in range(1, 7):
        ws.write_blank(r, c, None, f_sec)
    r += 1
    film_start = r
    for code, cn, en, desc, note in S.GENRES:
        ws.write(r, 0, "FILM", f_cell)
        ws.write(r, 1, code, f_cell)
        ws.write(r, 2, cn, f_cell)
        ws.write_number(r, 3, TARGET_FILM.get(code, 0.0), f_input)
        ws.write_formula(r, 4, sumifs("FILM", code, True).format(r=r + 1), f_num2, 0)
        ws.write_formula(r, 5, f"=MAX(0,D{r+1}-E{r+1})", f_num2, 0)
        ws.write_formula(r, 6, f"=IFERROR(E{r+1}/D{r+1},0)", f_pct, 0)
        r += 1
    film_end = r - 1

    r += 1
    ws.write(r, 0, "合计", f_total)
    ws.write_blank(r, 1, None, f_total)
    ws.write_blank(r, 2, None, f_total)
    ws.write_formula(r, 3, f"=SUM(D{std_start+1}:D{std_end+1})+SUM(D{acc_start+1}:D{acc_end+1})+SUM(D{film_start+1}:D{film_end+1})", f_total, 0)
    ws.write_formula(r, 4, f"=SUM(E{std_start+1}:E{std_end+1})+SUM(E{acc_start+1}:E{acc_end+1})+SUM(E{film_start+1}:E{film_end+1})", f_total, 0)
    ws.write_formula(r, 5, f"=MAX(0,D{r+1}-E{r+1})", f_total, 0)
    ws.write_formula(r, 6, f"=IFERROR(E{r+1}/D{r+1},0)", f_total, 0)
    total_row = r

    r += 2
    ws.write(r, 0, "全局指标", f_h1)
    r += 1
    metrics = [
        ("片段总数", f"=COUNTA('{MANIFEST}'!$A$2:$A$5000)", "0"),
        ("总时长(h)", f"=SUM('{MANIFEST}'!$R$2:$R$5000)/3600", "0.00"),
        ("平均片段长度(min)", f"=IFERROR(AVERAGE('{MANIFEST}'!$R$2:$R$5000)/60,0)", "0.0"),
        ("拼接片段数", f"=COUNTIF('{MANIFEST}'!$AG$2:$AG$5000,1)", "0"),
        ("拼接时长占比", f"=IFERROR(SUMIF('{MANIFEST}'!$AG$2:$AG$5000,1,'{MANIFEST}'!$R$2:$R$5000)/SUM('{MANIFEST}'!$R$2:$R$5000),0)", "0.0%"),
        ("查询源片段数", f"=COUNTIF('{MANIFEST}'!$AJ$2:$AJ$5000,1)", "0"),
        ("A 级片段占比", f"=IFERROR(COUNTIF('{MANIFEST}'!$AH$2:$AH$5000,\"A\")/COUNTA('{MANIFEST}'!$A$2:$A$5000),0)", "0.0%"),
        ("查询条数", f"=COUNTA('{QUERIES}'!$A$2:$A$5000)", "0"),
        ("真值已核查询数", f"=COUNTIF('{QUERIES}'!$R$2:$R$5000,1)", "0"),
    ]
    for name, formula, fmt in metrics:
        ws.merge_range(r, 0, r, 2, name, f_cell)
        ws.write_formula(r, 3, formula, wb.add_format({"num_format": fmt, "border": 1,
                                                       "border_color": "#BFBFBF", "bold": True}))
        r += 1
    ws.freeze_panes(4, 0)

    # =========================================================== 批次日志
    ws = wb.add_worksheet("批次日志")
    head = ["批次ID", "日期", "动作", "库", "口音", "场景", "文件数", "净增(h)", "操作人", "备注"]
    for c, h in enumerate(head):
        ws.write(0, c, h, f_head)
        ws.set_column(c, c, 14 if c not in (9,) else 40)
    ws.freeze_panes(1, 0)
    for r in range(1, 200):
        for c in range(len(head)):
            ws.write_blank(r, c, None, f_input)
    ws.data_validation(1, 3, 200, 3, {"validate": "list", "source": ["STD", "ACC", "FILM"]})
    ws.data_validation(1, 5, 200, 5, {"validate": "list",
                                      "source": [s[0] for s in S.SCENES] + [g[0] for g in S.GENRES]})
    ws.write(201, 0, "每完成一个批次写一行；出问题时要靠这张表定位是哪批带进来的。", f_note)

    # =========================================================== 排期
    ws = wb.add_worksheet("排期")
    ws.set_column("A:A", 22); ws.set_column("B:B", 10); ws.set_column("C:C", 30)
    ws.set_column("D:D", 34); ws.set_column("E:E", 26); ws.set_column("F:F", 14)
    head = ["阶段", "周次", "任务", "产出", "里程碑", "状态"]
    for c, h in enumerate(head):
        ws.write(0, c, h, f_head)
    plan = [
        ("小库 Pilot", "W1", "冻结规范；下载 2–3 个源；切 25 条；打标签", "小库 3–4 h", "给师兄评审", "未开始"),
        ("小库 Pilot", "W1", "录 20–30 条查询（重录法）并核真值", "queries.csv", "演示能跑通", "未开始"),
        ("标准库", "W2", "补 S01/S02/S03，扩到 6 h", "6 h / 40 条", "场景覆盖 5 类", "未开始"),
        ("标准库", "W3", "补 S04/S05，扩到 10 h", "10 h", "—", "未开始"),
        ("标准库", "W4", "补 S01/S03，扩到 14 h；口音库启动", "14 h + 口音 2 h", "标准库接近验收", "未开始"),
        ("口音库", "W5", "官话 4 个口音各 1.5 h", "6 h", "口音 4 个", "未开始"),
        ("口音库", "W6", "粤语/吴语长音频 4 h", "10 h", "非官话有着落", "未开始"),
        ("口音库", "W7", "补缺口 + 全量质检", "两库 ≥15 h", "ERROR=0", "未开始"),
        ("冻结交付", "W8", "冻结 v1.0、写统计与 CHANGELOG、备份", "db_v1.0 + 报告", "可交付", "未开始"),
    ]
    for r, row in enumerate(plan, 1):
        for c, v in enumerate(row):
            ws.write(r, c, v, f_input if c == 5 else f_cell_wrap)
    ws.data_validation(1, 5, len(plan), 5,
                       {"validate": "list", "source": ["未开始", "进行中", "完成", "延期"]})
    ws.freeze_panes(1, 0)

    # =========================================================== 验收清单
    ws = wb.add_worksheet("验收清单")
    ws.set_column("A:A", 22); ws.set_column("B:B", 26); ws.set_column("C:C", 40)
    ws.set_column("D:D", 16); ws.set_column("E:E", 12)
    for c, h in enumerate(["指标", "目标", "检查方式", "当前值", "状态"]):
        ws.write(0, c, h, f_head)
    checks = [
        ("标准库净时长", "≥15 h（建议 17 h）", "qc_library.py 报告 / 时长账本",
         f"='{LEDGER}'!E{std_start+1}+'{LEDGER}'!E{std_end+1}", "公式"),
        ("口音库净时长", "≥15 h（建议 17 h）", "同上",
         f"=SUM('{LEDGER}'!E{acc_start+1}:E{acc_end+1})", "公式"),
        ("影视库净时长", "≥10 h（大库3，电影/剧/纪录片）", "qc_library.py 报告 / 时长账本",
         f"=SUM('{LEDGER}'!E{film_start+1}:E{film_end+1})", "公式"),
        ("片段时长", f"100% 在 {S.MIN_SEG_SEC/60:.0f}–{S.MAX_SEG_SEC/60:.0f} min", "ERROR 数 = 0", "=COUNTIFS('库端清单'!$R$2:$R$5000,\"<" + str(S.MIN_SEG_SEC) + "\")+COUNTIFS('库端清单'!$R$2:$R$5000,\">" + str(S.MAX_SEG_SEC) + "\")", "违规数"),
        ("片段数", "每库 80–120 条", "COUNTA", f"=COUNTA('{MANIFEST}'!$A$2:$A$5000)", "公式"),
        ("长度分布", "每个场景 1-3 / 3-10 / 10-20 / 20-30 分钟都要有", "报告「时长分布」表", "—", "人工"),
        ("场景覆盖", "标准库 ≥5 类，口音库 ≥4 类", "分类统计表", "—", "人工"),
        ("口音覆盖", "≥6 个口音，单一 ≤30%", "分类统计表", "—", "人工"),
        ("标签完整率", "必填 100%，content_desc 100%", "qc 报告 WARN 明细", "—", "人工"),
        ("拼接占比", "≤20%", "账本“拼接时长占比”", "—", "人工"),
        ("查询源", "每场景 8–12%，总 10%", "账本“查询源片段数”", "—", "人工"),
        ("重复率", "0（md5 唯一）", "qc 报告 DUPLICATE", "—", "人工"),
        ("可复现", "换机器按 README 能重跑", "找同学试一次", "—", "人工"),
    ]
    for r, (name, target, how, cur, kind) in enumerate(checks, 1):
        ws.write(r, 0, name, f_cell)
        ws.write(r, 1, target, f_cell_wrap)
        ws.write(r, 2, how, f_cell_wrap)
        if isinstance(cur, str) and cur.startswith("="):
            ws.write_formula(r, 3, cur, f_num2, 0)
        else:
            ws.write(r, 3, cur, f_cell)
        ws.write(r, 4, "待检", f_input)
    ws.data_validation(1, 4, len(checks), 4,
                       {"validate": "list", "source": ["待检", "通过", "不通过", "不适用"]})
    ws.freeze_panes(1, 0)
    ws.conditional_format(1, 4, len(checks), 4, {"type": "cell", "criteria": "==",
                                                 "value": '"不通过"', "format": f_bad})
    ws.conditional_format(1, 4, len(checks), 4, {"type": "cell", "criteria": "==",
                                                 "value": '"通过"', "format": wb.add_format({"bg_color": "#C6EFCE"})})

    # 打印设置
    for sheet in wb.worksheets():
        sheet.set_paper(9)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
    wb.close()
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--output", default=str(ROOT / "建库登记表.xlsx"))
    args = ap.parse_args()
    p = build(Path(args.output))
    print(f"[OK] 已生成：{p}")


if __name__ == "__main__":
    main()
