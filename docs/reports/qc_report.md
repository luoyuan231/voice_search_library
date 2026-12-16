# 库端质检报告（2026-12-16）

- 库根目录：`D:\Study\voice_search_library`
- 片段总数：**281**，总时长：**33.63 小时**
- 标准库：**33.63 h** / 目标 15 h ✅
- 口音库：**0.00 h** / 目标 15 h ❌
- 影视库（大库3）：**0.00 h** / 目标 10 h ❌
- 检查结果：ERROR **9**，WARN **5**，拼接片段 0，查询源 0

## 一、分类时长

| 库 | 口音 | 场景 | 条数 | 小时 | 占本库 | 拼接 | 查询源 | A/B/C |
|---|---|---|---:|---:|---:|---:|---:|---|
| STD | 标准普通话 | 朗读/有声书 | 82 | 11.19 | 33% | 0 | 0 | 0/82/0 |
| STD | 标准普通话 | 会议/讲座 | 51 | 9.10 | 27% | 0 | 0 | 0/51/0 |
| STD | 标准普通话 | 访谈/对话 | 43 | 7.66 | 23% | 0 | 0 | 0/43/0 |
| STD | 标准普通话 | 新闻播报 | 105 | 5.69 | 17% | 0 | 0 | 0/105/0 |

## 二、片段长度分布

| 区间 | 条数 | 说明 |
|---|---:|---|
| 1-3 min | 105 | 短样本，专门考 DTW 短查询 |
| 3-10 min | 108 | 中短样本 |
| 10-20 min | 50 | 主力 |
| 20-30 min | 18 | 长片段，考验端点检测 |

## 三、抽检（语音占比 / 段内最长静音）

| 文件 | 语音占比 | 最长静音(s) |
|---|---:|---:|
| STD_STD_S01_NEWS_0001.wav | 0.79 | 1.9 |
| STD_STD_S01_NEWS_0057.wav | 0.78 | 3.1 |
| STD_STD_S02_POD_0008.wav | 0.44 | 6.0 |
| STD_STD_S02_POD_0064.wav | 0.74 | 2.4 |
| STD_STD_S03_NEWS_0038.wav | 0.64 | 5.9 |

## 四、问题清单

| 类型 | 数量 | 含义 |
|---|---:|---|
| BAD_DURATION | 9 | 时长越界 |
| LOW_SPEECH | 3 | 语音占比低 |
| LONG_SILENCE | 2 | 段内静音过长 |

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
- `WARN` **LOW_SPEECH** `library/STD/S02_reading/STD_STD_S02_POD_0008.wav` — 语音占比 0.44
- `WARN` **LONG_SILENCE** `library/STD/S02_reading/STD_STD_S02_POD_0008.wav` — 段内最长静音 6.0s
- `WARN` **LOW_SPEECH** `library/STD/S02_reading/STD_STD_S02_POD_0064.wav` — 语音占比 0.74
- `WARN` **LOW_SPEECH** `library/STD/S03_interview/STD_STD_S03_NEWS_0038.wav` — 语音占比 0.64
- `WARN` **LONG_SILENCE** `library/STD/S03_interview/STD_STD_S03_NEWS_0038.wav` — 段内最长静音 5.9s

</details>

## 五、下一步

1. 先清 ERROR（格式、命名、重复、缺登记），这些会让后面的实验读错数据。
2. 回听语音占比低/静音过长的片段，考虑重新下刀或降级为 C。
3. 达到 15 h 且 ERROR=0 后，跑 `--freeze` 冻结一版并写 CHANGELOG。