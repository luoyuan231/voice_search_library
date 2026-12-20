# 语音搜索 STD 2.0（建设中）

标准普通话库，按要求重建：**40 小时、130 段以上、1–30 分钟、只要干净纯净语音**。
本库从零开始，不复用旧库片段；旧库 `D:\study\语音搜索` 原样封存。

## 当前库容（2026-12-20）

**总库容：339 条片段，40.29 小时**（STD）；ACC 0 h、FILM 0 h。待下载链接 0 条。

按场景与长度分档（单位：条）：

| 场景 | <1 min* | 1–3 min | 3–10 min | 10–20 min | 20–30 min | 合计 | 时长 |
|---|---:|---:|---:|---:|---:|---:|---:|
| S01 新闻 | 9 | 53 | 50 | 5 | 1 | 118 | 7.30 h |
| S02 朗读/讲述 | 0 | 25 | 34 | 17 | 6 | 82 | 11.19 h |
| S03 访谈 | 0 | 9 | 15 | 18 | 4 | 46 | 8.10 h |
| S04 会议 | 0 | 19 | 21 | 18 | 10 | 68 | 11.79 h |
| S05 短视频/口播 | 0 | 12 | 12 | 1 | 0 | 25 | 1.91 h |
| **合计** | **9** | **118** | **132** | **59** | **21** | **339** | **40.29 h** |

\* `<1 min` 是低于 1 分钟下限的异常片段（S01 的 9 条 `BAD_DURATION`，待清理）。质检报告把 `<1 min` 也计入 `1–3 min` 档，所以报告里 `1–3 min` 为 127 条；剔除这 9 条后，`1–3 min` 为 118 条，总时长约 40.22 h。

长度按 `docs/library_manifest.csv` 的 `duration_sec` 统计：`1–3 min` 为 `[1,3)`，`3–10` 为 `[3,10)`，`10–20` 为 `[10,20)`，`20–30` 为 `[20,30]`。

质检：ERROR **9** / WARN **3**（9 个 ERROR 均为上述不足 1 分钟的短片段）。

---

## 1. 目标

| 项 | 目标 |
|---|---|
| 总时长 | 40 h（建到 42 h 留余量） |
| 段数 | 130–160 |
| 长度 | 1–30 分钟，各档都要有 |
| 场景 | S01 新闻、S02 朗读、S03 访谈、S04 会议、S05 短视频/口播 |
| 纯净 | 无片头片尾音乐、无背景音乐、无强噪声 |
| 相似内容 | 不避开，允许多个文件出现同一话题（如“全面从严治党”） |
| 去重 | 只按 md5 防重复入库，不做内容去重 |

长度分布建议：1–3 min 25 段、3–10 min 45 段、10–20 min 50 段、20–30 min 25 段。

**影视剧、综艺这类大段影视内容一律放 `FILM/`，不进 STD**；STD 的 S05 只放短口播、vlog、直播切片。

---

## 2. 目录结构

```
voice_search_library/
├─ README.md                 本文件
├─ library/                  只有音频
│  ├─ STD/                   标准库（本次建设）
│  │  ├─ S01_news/
│  │  ├─ S02_reading/
│  │  ├─ S03_interview/
│  │  ├─ S04_meeting/
│  │  └─ S05_shortvideo/
│  ├─ ACC/                   方言库（预留，暂空）
│  └─ FILM/                  影视库（预留）
│     ├─ F01_movie/
│     ├─ F02_tv/
│     ├─ F03_doc/
│     └─ F04_variety/
├─ raw/                      原始素材，可整包移走
├─ docs/                     所有文档与记录
│  ├─ library_manifest.csv   台账（一条片段一行，42 列）
│  ├─ run_log.csv            每次切分记录
│  ├─ batch_log.csv          批次记录
│  ├─ source_inventory.csv   来源与链接
│  ├─ rejected.csv           弃用记录
│  └─ reports/               质检报告与统计
└─ scripts/                  建库脚本
```

`raw/` 可以随时剪切到其他磁盘：台账只记原文件名和起止秒数，不依赖 raw 路径，`library/` 的使用与质检不受影响；只有重新切分时才需要它。

---

## 3. 命名

```
{库}_{口音}_{场景}_{来源}_{4位序号}.wav
STD_STD_S01_NEWS_0001.wav
```

- 库固定 `STD`，口音固定 `STD`，场景码 S01–S05，来源码 `NEWS/POD/UGC`；
- 文件名不含内容标题，具体内容写在台账 `content_desc` 列。

---

## 4. 什么叫“干净”

一条片段入 STD 2.0 必须同时满足：

- `has_music=0`；
- 语音占比 ≥ 0.75；
- 段内最长连续静音 ≤ 5 秒；
- 无片头曲、片尾曲、广告、掌声、音乐垫底；
- 无削波、无明显底噪。

**片头片尾必须剪掉**：新闻联播这类节目片头约 20–30 秒、片尾 15–25 秒，切分前用 ffmpeg 预剪，或在切分后把带音乐的段剔除。

**S05 短视频/口播例外**：允许轻微背景音、语速偏快，但仍要求标准普通话、无片头音乐、无强噪声。

---

## 5. 怎么开始

```powershell
cd "D:\Study\voice_search_library"

# 1) 下载到 raw（每批一个独立子目录）
yt-dlp -f "bestaudio" -P "raw\S01_news\b01" -o "%(title).60s.%(ext)s" "链接"

# 2) 剪掉片头（例：跳过前 28 秒）
ffmpeg -y -ss 28 -i "raw\S01_news\b01\原文件.m4a" -c copy "raw\S01_news\b01\trimmed.m4a"

# 3) 先看切分方案
python scripts\segment_long_audio.py -i "raw\S01_news\b01\trimmed.m4a" --lib STD --acc STD --scene S01 --src NEWS --batch B01 --target 900 --plan-only

# 4) 正式切
python scripts\segment_long_audio.py -i "raw\S01_news\b01\trimmed.m4a" --lib STD --acc STD --scene S01 --src NEWS --batch B01 --target 900 --min-sil 0.8 --content-desc "新闻联播 2026-12-01，单人播报"

# 5) 质检
python scripts\qc_library.py --deep 5
```

切分有四种用法：单档 `--target 90 / 420 / 900 / 1500`（1–3 / 3–10 / 10–20 / 20–30 分钟）；多档混排 `--targets 120,420,900,1500`（一条素材里切出长短不一的段，按序列循环）；手动切点 `--cuts-file cuts.txt`（每行一个时间点）；区间清单 `--ranges-file plan.txt`（第一列 keep=1/0 选择要哪几段，可整段丢掉广告、片花、片尾）。B 站自带分段的视频可以用 `scripts/chapter_cuts.py` 直接生成区间清单，再加 `--snap 2` 让端点自动吸附到最近的静音。

---

## 6. 记录在哪

| 文件 | 内容 |
|---|---|
| `docs/library_manifest.csv` | 每条片段的全部元数据 |
| `docs/run_log.csv` | 每次切分的参数与结果 |
| `docs/batch_log.csv` | 人工填写的批次记录 |
| `docs/source_inventory.csv` | 每个来源的链接、许可、下载日期 |
| `docs/rejected.csv` | 弃用片段及原因 |
| `docs/reports/qc_report.md` | 质检报告 |

---

## 7. 当前状态

- [x] 目录骨架、脚本、空台账
- [x] 素材下载与片头裁剪
- [x] 切分到 40 h（当前 40.29 h / 339 段）
- [ ] 质检与标注（ERROR 9 / WARN 3 待处理）
- [ ] 冻结 v1.0
