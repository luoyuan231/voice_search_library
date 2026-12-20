# 库端质检报告（2026-12-20）

- 库根目录：`D:\Study\voice_search_library`
- 片段总数：**339**，总时长：**40.29 小时**
- 标准库：**40.29 h** / 目标 15 h ✅
- 口音库：**0.00 h** / 目标 15 h ❌
- 影视库（大库3）：**0.00 h** / 目标 10 h ❌
- 检查结果：ERROR **9**，WARN **3**，拼接片段 0，查询源 0

## 一、分类时长

| 库 | 口音 | 场景 | 条数 | 小时 | 占本库 | 拼接 | 查询源 | A/B/C |
|---|---|---|---:|---:|---:|---:|---:|---|
| STD | 标准普通话 | 会议/讲座 | 68 | 11.79 | 29% | 0 | 0 | 0/68/0 |
| STD | 标准普通话 | 朗读/有声书 | 82 | 11.19 | 28% | 0 | 0 | 0/82/0 |
| STD | 标准普通话 | 访谈/对话 | 46 | 8.10 | 20% | 0 | 0 | 0/46/0 |
| STD | 标准普通话 | 新闻播报 | 118 | 7.30 | 18% | 0 | 0 | 0/118/0 |
| STD | 标准普通话 | 短视频/口播 | 25 | 1.91 | 5% | 0 | 0 | 0/25/0 |

## 二、片段长度分布

| 区间 | 条数 | 说明 |
|---|---:|---|
| 1-3 min | 127 | 短样本，专门考 DTW 短查询 |
| 3-10 min | 132 | 中短样本 |
| 10-20 min | 59 | 主力 |
| 20-30 min | 21 | 长片段，考验端点检测 |

## 三、抽检（语音占比 / 段内最长静音）

| 文件 | 语音占比 | 最长静音(s) |
|---|---:|---:|
| STD_STD_S01_NEWS_0001.wav | 0.79 | 1.9 |
| STD_STD_S01_NEWS_0068.wav | 0.82 | 0.6 |
| STD_STD_S02_POD_0017.wav | 0.58 | 1.2 |
| STD_STD_S03_NEWS_0002.wav | 0.40 | 2.5 |
| STD_STD_S04_NEWS_0023.wav | 0.54 | 5.0 |

## 四、问题清单

| 类型 | 数量 | 含义 |
|---|---:|---|
| BAD_DURATION | 9 | 时长越界 |
| LOW_SPEECH | 3 | 语音占比低 |

<details><summary>展开前 60 条明细</summary>

- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0023.wav` — 0.36 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0048.wav` — 0.16 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0049.wav` — 0.54 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0050.wav` — 0.26 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0068.wav` — 0.19 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0078.wav` — 0.76 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0080.wav` — 0.63 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0087.wav` — 0.36 分钟，超出 1~30 分钟
- `ERROR` **BAD_DURATION** `library/STD/S01_news/STD_STD_S01_NEWS_0103.wav` — 0.64 分钟，超出 1~30 分钟
- `WARN` **LOW_SPEECH** `library/STD/S02_reading/STD_STD_S02_POD_0017.wav` — 语音占比 0.58
- `WARN` **LOW_SPEECH** `library/STD/S03_interview/STD_STD_S03_NEWS_0002.wav` — 语音占比 0.40
- `WARN` **LOW_SPEECH** `library/STD/S04_meeting/STD_STD_S04_NEWS_0023.wav` — 语音占比 0.54

</details>

## 五、下一步

1. 先清 ERROR（格式、命名、重复、缺登记），这些会让后面的实验读错数据。
2. 回听语音占比低/静音过长的片段，考虑重新下刀或降级为 C。
3. 达到 15 h 且 ERROR=0 后，跑 `--freeze` 冻结一版并写 CHANGELOG。