# scripts 使用说明

七个小工具，覆盖"读章节 → 建骨架 → 切分 → 拼接 → 质检 → 冻结 → 出登记表"全流程。都是纯 Python（3.10+），只依赖标准库；
`numpy` 可选（长音频能量计算快 10 倍以上，建议装）；只有处理非 16k wav 的格式才需要 `ffmpeg`。

| 脚本 | 一句话 |
|---|---|
| `db_schema.py` | 规范的唯一来源：字段、代码表、阈值。**改规范只改这里** |
| `make_scaffold.py` | 生成 `library/`、`raw/`、`docs/` 目录骨架和空清单 |
| `segment_long_audio.py` | 长音频 → 1–30 min 库端片段 |
| `chapter_cuts.py` | 读 B 站自带的章节，生成可勾选的区间清单（不下载视频） |
| `concat_short_clips.py` | 短句语料 → 1–30 min 拼接片段 |
| `qc_library.py` | 质检 + 时长账本 + 冻结快照 |
| `build_workbook.py` | 重新生成 `建库登记表.xlsx` |

所有脚本的 `--db-root` 默认都是 `.`（当前目录），所以在项目根目录 `D:\Study\voice_search_library` 下直接跑即可，不用带这个参数。

---

## 1. 标准动作

```powershell
cd "D:\Study\voice_search_library"
python scripts/make_scaffold.py                     # 建目录骨架（已建好则只补表头）
python scripts/segment_long_audio.py -i "raw\S01_news\b01\trimmed.m4a" --lib STD --acc STD --scene S01 --src NEWS --batch B01 --target 900 --plan-only
python scripts/segment_long_audio.py -i "raw\S01_news\b01\trimmed.m4a" --lib STD --acc STD --scene S01 --src NEWS --batch B01 --target 900
python scripts/qc_library.py --deep 10              # 每批入库后
python scripts/qc_library.py --freeze               # 定版时
python scripts/build_workbook.py                    # 出建库登记表.xlsx
```

## 2. segment_long_audio.py 参数

| 参数 | 说明 | 默认 |
|---|---|---|
| `-i/--input` | 音频文件或目录（目录则批量） | 必填 |
| `--db-root` | 库根目录 | `.`（当前目录） |
| `--lib` | `STD` 标准库 / `ACC` 口音库 / `FILM` 影视库 | 必填 |
| `--acc` | 口音码；标准库填 `STD`；影视库填语言码 | 必填 |
| `--scene` | 标准/口音库填 `S01`–`S05`；影视库填 `F01`–`F04` | 必填 |
| `--src` | 来源码 `WS/KES/CV/POD/NEWS/UGC/SELF/MD/AIS/THC` | 必填 |
| `--target` | 目标长度（秒），单档等分 | 600 |
| `--targets` | 手动指定多档段长，逗号分隔、按顺序循环，如 `120,420,900,1500` | 空（用 `--target`） |
| `--cuts-file` | 手动切点文件，每行一个时间点（秒 / `mm:ss` / `h:mm:ss`） | 空 |
| `--ranges-file` | 区间清单（Tab 分隔 `keep start end 标题`），`keep=0` 的段跳过，允许中间留空 | 空 |
| `--snap` | 手动端点吸附：挪到 ±N 秒内最近的静音；0 = 不吸附、完全照写 | 0 |
| `--min / --max` | 长度上下限（秒） | 60 / 1800 |
| `--sil-thresh` | 静音阈值 dBFS，或 `auto` | -35 |
| `--min-sil` | 判定静音的最短时长（秒） | 0.5 |
| `--plan-only` | 只打印切分方案，不落盘 | 关 |
| `--recursive` | 目录递归 | 关 |
| `--content-desc` | 内容描述（写进清单） | 占位文本 |
| `--batch` / `--annotator` / `--notes` | 批次 / 标注人 / 备注 | B00 / 系统用户名 / 空 |

### 四种切法（按素材选一种）

**① 单档等分 `--target`**：一条素材切成差不多长的段。
`90`（1–3 min）、`420`（3–10）、`900`（10–20）、`1500`（20–30）。

**② 多档混排 `--targets`**：一条素材里切出长短不一的段，按序列循环。
```powershell
--targets 120,420,900,1500     # 40 分钟素材 → 约 2 / 7 / 15 / 16 分钟四段
```
这是"每个场景都有不同长度"的主力用法。

**③ 手动切点 `--cuts-file`**：新闻这类"一条一条"的素材，人听过边界后把时间点写进文件。
```text
# raw\S01_news\b01\cuts.txt
01:48.6
03:42.1
05:51.0
```
```powershell
python scripts/segment_long_audio.py -i "raw\S01_news\b01\trimmed.wav" --db-root . ^
  --lib STD --acc STD --scene S01 --src NEWS --batch B01 --cuts-file "raw\S01_news\b01\cuts.txt"
```
切点不去对齐静音（人已经听过），台账自动记 `seg_method=manual`。

时间点可以用 `scripts/listen_cuts.html` 打点导出：双击用 Edge 打开 → 选音频 → 空格播放、`M` 打点 → 点「导出 cuts.txt」。纯本地、不联网、不用安装。

**④ B 站章节 `--ranges-file`**：视频自带分段的（如新闻联播），先读章节生成清单，再用记事本勾选要哪几段。

```powershell
# 1) 读章节，生成可勾选的区间清单（只读元数据，不下载视频）
python scripts/chapter_cuts.py "https://www.bilibili.com/video/BVxxx" --trim-start 490 --trim-end 2230 -o "raw\S01_news\b01\plan.txt"

# 2) 记事本打开 plan.txt，把不要的段（广告/片花/片尾）第一列 keep 改成 0

# 3) 按清单切；--snap 2 = 端点离静音 2 秒内就自动吸附，默认不加
python scripts/segment_long_audio.py -i "raw\S01_news\b01\trimmed.wav" --db-root . ^
  --lib STD --acc STD --scene S01 --src NEWS --batch B01 ^
  --ranges-file "raw\S01_news\b01\plan.txt" --snap 2 --plan-only
```

清单是 Tab 分隔，标题会自动写进台账 `content_desc`：

```text
keep	start	end	orig_start	orig_end	标题
1	0.000	414.000	490.000	904.000	片头+开场+新思想引领新征程：河湖安澜，碧水长流
0	1497.000	1569.000	1987.000	2059.000	片花+俄外交部批评日政府以谎言为借口加快军事
```

`keep=0` 的段直接跳过，所以允许中间留空——广告、片花、片尾都能这样剔掉。

### 切点规则（三种模式都一样）

- **切点只落在静音段中点**，两侧各留半个静音时长的余量，物理上不会切到字；
- 窗口里没有合格静音时，退到**能量最低的那一帧**（一般就是换气点），并计入 `n_fixed_cuts`；
- 尾段不足下限时**并入最后一段**，不会丢内容；
- 会议/访谈把 `--min-sil` 提到 `1.0–1.2`，可排除句内换气停顿，减少"把一句话切成两段"。

**建议先 `--plan-only` 看切点**，确认都落在静音上再正式切。`0 刀为定长切` 是正常结果；定长切多说明 `--sil-thresh` 不合适（噪声大的素材调高到 -30）。

**同一个目录只切一次**：再切会重新生成全部片段、序号后移，库时长直接翻倍。

## 3. concat_short_clips.py 参数

| 参数 | 说明 | 默认 |
|---|---|---|
| `-i` | 同一说话人的短句目录 | 必填 |
| `--acc` / `--scene` / `--src` | 同切分脚本 | 必填 |
| `--speaker-id` / `--speaker-gender` | 说话人信息 | 空 |
| `--target` | 每组目标长度 | 600 |
| `--gap` | 拼接处静音秒数 | 0.4 |
| `--max-clips` | 单段最多拼多少条 | 200 |
| `--dry-run` | 只看分组，不写文件 | 关 |

拼接段会自动写 `is_spliced=1`、`seg_method=concat`，并在 `notes` 里记"拼接 N 条：首个…末个"。

## 4. qc_library.py 参数

| 参数 | 说明 | 默认 |
|---|---|---|
| `--db-root` | 库根目录 | `.`（当前目录） |
| `--deep N` | 抽 N 条算语音占比/最长静音（需要 numpy） | 0 |
| `--no-md5` | 跳过 md5（大库快速检查时用） | 关 |
| `--freeze` | 生成 `docs/manifest_snapshot_YYYYMMDD.csv` | 关 |
| `--min-hours` | 标准库/口音库目标小时数 | 15 |

STD 2.0 的目标是 40 h，跑账本时用 `--min-hours 40`。

产出：`docs/reports/qc_report.md`、`hours_summary.csv`、`stats.json`。
有 ERROR 时退出码为 1（方便以后接 CI）。

**入库硬指标**（阈值都在 `db_schema.py`）：1–30 分钟、16k/单声道/16bit、语音占比 ≥0.75（`MIN_SPEECH_RATIO`）、段内最长连续静音 ≤5 s（`MAX_INNER_SILENCE_SEC`）、`has_music=0`。

## 5. 退出码

| 码 | 含义 |
|---|---|
| 0 | 正常 |
| 1 | `qc_library.py` 发现 ERROR；或参数/环境错误（会打印原因） |

## 6. 常见报错

| 报错 | 原因 | 解决 |
|---|---|---|
| `需要 ffprobe 读取…` | 没装 ffmpeg | `winget install --id Gyan.FFmpeg -e`，重开终端 |
| `不是 16k 单声道 16bit wav，需要 ffmpeg 转码` | 同上 | 同上，或先手动转成 16k wav |
| `库根目录不存在` / `没有库目录` | 没建骨架，或 `--db-root` 指错 | 在项目根目录下跑，或 `python scripts/make_scaffold.py` |
| `未知场景码` / `未知口音码` | 码表里没有 | 见 `db_schema.py` 的代码表 |
| `ModuleNotFoundError: xlsxwriter` | 生成 Excel 需要 | `pip install xlsxwriter`（只有 `build_workbook.py` 需要） |
| 中文输出乱码 | 控制台编码 | `chcp 65001` + `$env:PYTHONIOENCODING="utf-8"` |

## 7. 想改规范怎么办

1. 改 `db_schema.py`（字段、代码表、阈值都在里面）；
2. `python scripts/make_scaffold.py`（只覆盖说明和表头，不动音频）；
3. `python scripts/build_workbook.py` 重新生成登记表；
4. 同步改 `README.md` 和 `docs/` 里的规范文档。

**不要**手改已经入库的 CSV 表头——列错位比缺数据更难查。
