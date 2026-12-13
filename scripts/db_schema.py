# -*- coding: utf-8 -*-
"""
建库规范的"单一事实来源"(single source of truth)。

三个库：
  STD  标准库     library/STD/<场景>/
  ACC  口音库     library/ACC/<口音>/<场景>/
  FILM 影视库     library/FILM/<体裁>/      （只按体裁分，语言写进 accent_code）

所有脚本（生成骨架 / 切分 / 拼接 / 质检）和 建库登记表.xlsx 都从这里取字段、代码表、
硬性阈值，避免文档、表格、脚本三处各写一套导致对不上。

修改规范时只改这个文件，然后重跑：
    python scripts/make_scaffold.py --db-root .
    python scripts/build_workbook.py
"""

# ---------------------------------------------------------------- 硬性阈值
MIN_SEG_SEC = 60          # 片段下限 1 分钟
MAX_SEG_SEC = 1800         # 片段上限 30 分钟
TARGET_SR = 16000          # 统一采样率
TARGET_CH = 1              # 统一单声道
SAMPLE_WIDTH = 2           # 16 bit
MIN_SPEECH_RATIO = 0.75    # 单段语音占比下限（低于此值 warn）
MAX_INNER_SILENCE_SEC = 5  # 单段内最长连续静音上限（超过 warn）

# ---------------------------------------------------------------- 库类型
# STD=标准库 / ACC=口音库 / FILM=影视库(大库3)
LIB_VALUES = {"STD", "ACC", "FILM"}
LIB_NAMES = {"STD": "标准库", "ACC": "口音库", "FILM": "影视库（大库3）"}

# ---------------------------------------------------------------- 文件命名
# 例：STD_STD_S02_WS_0007.wav / ACC_SW_S03_KES_0021.wav / FILM_YUE_F01_UGC_0003.wav
FILE_ID_RE = (r"^(STD|ACC|FILM)_"
              r"(STD|NE|BJ|JL|JIAO|ZY|LY|SW|JH|JIN|WU|YUE|MIN|HAKKA|XIANG|GAN|HUI)_"
              r"(S\d{2}|F0[1-4])_([A-Z]{2,6})_(\d{4})$")

# ---------------------------------------------------------------- 库端元数据字段
# (字段, 中文名, 必填, 示例, 说明)
FIELDS_LIB = [
    ("file_id",     "片段ID",     1, "STD_STD_S02_WS_0007", "主键；与文件名（去掉扩展名）一致"),
    ("filename",    "文件名",     1, "STD_STD_S02_WS_0007.wav", "实际文件名"),
    ("rel_path",    "相对路径",   1, "library/STD/S02_reading/STD_STD_S02_WS_0007.wav", "相对项目根目录的路径，便于换机器迁移"),
    ("library",     "库类型",     1, "STD", "STD=标准库 / ACC=口音库 / FILM=影视库(大库3)"),
    ("accent_code", "口音码",     1, "SW", "见代码表_口音；影视库里表示语言（STD/YUE/WU…）"),
    ("accent_name", "口音名称",   1, "西南官话", "中文名，方便人看"),
    ("variety",     "语种变体",   1, "口音普通话", "标准普通话 / 口音普通话 / 方言"),
    ("region",      "地区",       0, "四川成都", "尽量具体到城市；未知留空"),
    ("scene_code",  "场景/体裁码", 1, "S02", "标准/口音库填 S01~S05；影视库填 F01~F04"),
    ("scene_name",  "场景名称",   1, "朗读/有声书", "中文名"),
    ("source_id",   "来源ID",     1, "WS", "见代码表_来源；自录用 SELF"),
    ("source_name", "来源名称",   1, "WenetSpeech", "数据集/网站/节目名"),
    ("source_url",  "来源链接",   0, "https://github.com/wenet-e2e/WenetSpeech", "能追溯即可；自录写录音批次"),
    ("license",     "许可",       1, "学术申请", "CC0/Apache-2.0/学术申请/内部研究/自录授权"),
    ("raw_file",    "原始文件",   1, "ws_podcast_0012.mp4", "raw/ 下的原始长音频名"),
    ("orig_start_sec", "原始起点", 0, "1234.5", "该片段在原文件中的起始秒；拼接段（is_spliced=1）留空"),
    ("orig_end_sec",   "原始终点", 0, "1890.0", "该片段在原文件中的结束秒；拼接段留空"),
    ("duration_sec",   "时长秒",   1, "655.5", "脚本自动写入，禁止手填"),
    ("sample_rate", "采样率",     1, "16000", "必须 16000"),
    ("channels",    "声道数",     1, "1", "必须 1"),
    ("bit_depth",   "位深",       1, "16", "必须 16"),
    ("speaker_count", "说话人数", 1, "1", "1/2/3/many/unknown"),
    ("speaker_gender", "说话人性别", 0, "F", "M/F/mixed/unknown"),
    ("speaker_id",  "说话人ID",   0, "SPK0231", "数据集自带或自建；未知留空"),
    ("content_desc", "内容描述",  1, "两人聊考研择校，语速中等，有少量笑声", "一句话说清内容，方便人工抽检"),
    ("transcript",  "转写/摘要",  0, "前 100 字或主题摘要", "不做 ASR 训练可只填摘要"),
    ("speech_ratio", "语音占比",  0, "0.86", "0~1，--deep 质检时自动估算"),
    ("max_silence_sec", "最长静音", 0, "4.2", "段内最长连续静音秒数"),
    ("noise_type",  "噪声类型",   0, "clean", "clean/babble/music/street/office/vehicle/phone/other"),
    ("snr_level",   "信噪比档",   0, "high", "high/mid/low（不想量化就用档位）"),
    ("channel_type", "信道",      1, "mic", "mic/phone/internet/loudspeaker"),
    ("has_music",   "含音乐",     1, "0", "0/1；背景音乐过强会干扰 DTW，单独统计"),
    ("is_spliced",  "是否拼接",   1, "0", "0=自然长音频切出；1=短句拼接（DTW 指标需单独看）"),
    ("quality",     "质量等级",   1, "A", "A 可直接用 / B 可用需注意 / C 仅作负例"),
    ("qc_status",   "质检状态",   1, "pass", "pass/warn/reject"),
    ("is_query_source", "查询源", 1, "0", "1=留给查询端重录的片段（仍留在库内）"),
    ("md5",         "MD5",        1, "d41d8cd98f00b204e9800998ecf8427e", "脚本自动写入，去重用"),
    ("seg_method",  "切分方式",   1, "silence", "silence/fixed/manual/concat/mixed"),
    ("batch_id",    "批次",       1, "B01_pilot", "同批下载/处理的一批数据"),
    ("annotator",   "标注人",     1, "范依依", "谁打的标签"),
    ("annot_date",  "标注日期",   1, "2026-11-25", "YYYY-MM-DD"),
    ("notes",       "备注",       0, "", "任何异常情况写这里"),
]

# ---------------------------------------------------------------- 查询端元数据字段
FIELDS_QUERY = [
    ("query_id",     "查询ID",     1, "Q0001", "主键"),
    ("filename",     "文件名",     1, "Q0001.wav", ""),
    ("rel_path",     "相对路径",   1, "03_queries/rec01/Q0001.wav", ""),
    ("src_file_id",  "来源片段ID", 1, "STD_STD_S02_WS_0007", "标准答案所在片段；凭空自录且无法定位的填 UNKNOWN"),
    ("src_start_sec","片段内起点", 1, "12.0", "相对来源片段起点的秒数"),
    ("src_end_sec",  "片段内终点", 1, "24.5", ""),
    ("duration_sec", "时长秒",     1, "12.5", "查询一般 5~30 s"),
    ("record_device", "录音设备",  1, "Redmi K60 手机", ""),
    ("record_app",   "录音软件",   0, "系统录音机 48k", ""),
    ("distance_m",   "距离米",     0, "1.0", "扬声器到麦克风"),
    ("environment",  "录音环境",   0, "宿舍", "安静房间/宿舍/教室/食堂/路边/车内"),
    ("noise_type",   "噪声类型",   0, "babble", "同库端字段"),
    ("snr_level",    "信噪比档",   0, "mid", "high/mid/low"),
    ("speech_rate",  "语速",       0, "normal", "slow/normal/fast"),
    ("variety",      "语种变体",   0, "标准普通话", ""),
    ("accent_code",  "口音码",     0, "STD", ""),
    ("speaker_id",   "说话人",     0, "SPK0231", "与库端同一人=同说话人查询"),
    ("gt_verified",  "真值已核",   1, "1", "1=人工回听确认起点终点；0=待核"),
    ("created_date", "录制日期",   1, "2026-11-26", ""),
    ("notes",        "备注",       0, "", ""),
]

# ---------------------------------------------------------------- 代码表：场景（标准库/口音库）
# (code, 中文, 英文, 说明, 是否进小库, 标准库建议占比, 口音库建议占比)
SCENES = [
    ("S01", "新闻播报",   "news_broadcast", "主播/记者播报，单人为主，播音腔，干净", 1, "15%", "15%"),
    ("S02", "朗读/有声书", "reading",       "朗读、有声书、评书，单人，稳定语速",     1, "15%", "10%"),
    ("S03", "访谈/对话",  "interview",     "两人及以上自然对话，有交叠、口语化",     1, "20%", "30%"),
    ("S04", "会议/讲座",  "meeting",       "公开课、讲座、会议，远场、混响明显",     1, "10%", "10%"),
    ("S05", "短视频/口播", "shortvideo",    "口播、vlog、直播切片；可能有轻微背景音、语速偏快，仍为标准普通话", 0, "10%", "10%"),
]

# ---------------------------------------------------------------- 代码表：影视库体裁（大库3）
# (code, 中文, 英文, 说明, 备注)
GENRES = [
    ("F01", "电影",      "movie",   "院线/网络电影，情节、配乐、多说话人，最贴近日常复杂场景", "大库3主力"),
    ("F02", "电视剧",    "tv",      "连续剧、网剧，长对话、场景切换、有配乐",                 "大库3主力"),
    ("F03", "纪录片",    "doc",     "旁白+同期声+配乐，国宝档案、历史人文纪录片等",            "旁白干净、BGM 中等"),
    ("F04", "综艺/晚会", "variety", "综艺、访谈秀、晚会，多人抢话、笑声、掌声",                "难度最高，比例压小"),
]

# ---------------------------------------------------------------- 代码表：口音
# (code, 中文, 大类, 代表地区, 语种变体, 是否进小库, 备注)
ACCENTS = [
    ("STD",   "标准普通话",   "标准", "全国（播音/朗读为主）", "标准普通话", 1, "口音码固定为 STD，标准库专用"),
    ("NE",    "东北官话",     "官话", "黑龙江/吉林/辽宁",      "口音普通话", 0, "与普通话接近，做'近口音'难负例"),
    ("BJ",    "北京官话",     "官话", "北京/河北北部",         "口音普通话", 0, "儿化音重"),
    ("JL",    "冀鲁官话",     "官话", "河北/山东",             "口音普通话", 0, ""),
    ("JIAO",  "胶辽官话",     "官话", "山东半岛/辽东",         "口音普通话", 0, ""),
    ("ZY",    "中原官话",     "官话", "河南/陕西/安徽北部",     "口音普通话", 1, "使用人口多，优先"),
    ("LY",    "兰银官话",     "官话", "甘肃/宁夏/新疆",        "口音普通话", 0, ""),
    ("SW",    "西南官话",     "官话", "四川/重庆/云南/贵州",    "口音普通话", 1, "使用人口最多，小库必做"),
    ("JH",    "江淮官话",     "官话", "江苏/安徽中部",         "口音普通话", 0, ""),
    ("JIN",   "晋语",         "独立大区", "山西/内蒙中部",       "方言",       0, "入声明显"),
    ("WU",    "吴语",         "非官话", "上海/苏州/浙江",       "方言",       1, "与普通话差异大，小库建议做"),
    ("YUE",   "粤语",         "非官话", "广东/广西/香港",       "方言",       0, "资源多（Common Voice 粤语）"),
    ("MIN",   "闽语",         "非官话", "福建/台湾/潮汕",       "方言",       0, "内部差异大，需细分闽南/闽东"),
    ("HAKKA", "客家话",       "非官话", "广东梅州/江西/福建",   "方言",       0, "资源少，靠自录/网络"),
    ("XIANG", "湘语",         "非官话", "湖南",                 "方言",       0, ""),
    ("GAN",   "赣语",         "非官话", "江西",                 "方言",       0, ""),
    ("HUI",   "徽语",         "非官话", "安徽南部",             "方言",       0, "资源极少"),
]

# ---------------------------------------------------------------- 代码表：来源
# (source_id, 名称, 类型, 获取方式, 长音频?, 许可要点)
SOURCES = [
    ("WS",   "WenetSpeech",          "开源数据集", "GitHub 申请", "部分长", "学术免费，需同意协议；不可商用"),
    ("AIS",  "AISHELL-1/2/3",        "开源数据集", "OpenSLR/MagicData", "短句为主", "AISHELL-1 Apache-2.0；2 需申请；3 学术"),
    ("KES",  "KeSpeech",             "开源数据集", "官网/申请", "短句为主", "含普通话+8种官话次方言，1542h，学术"),
    ("CV",   "Common Voice",         "开源数据集", "官网直接下载", "短句", "CC0；粤语约 300h，普通话较少"),
    ("MD",   "MagicData",            "商业/申请", "官网申请", "部分长", "非商用免费，需申请"),
    ("THC",  "THCHS-30",             "开源数据集", "OpenSLR", "短句", "Apache-2.0"),
    ("POD",  "播客/有声书",          "网络采集", "手动/爬取", "长音频", "版权归原作者，仅内部研究，勿再分发"),
    ("NEWS", "新闻/访谈节目",         "网络采集", "手动/爬取", "长音频", "同上；央视/卫视节目版权风险高"),
    ("UGC",  "短视频/直播回放",       "网络采集", "手动/爬取", "长音频", "同上；注意平台条款"),
    ("SELF", "自己录制",             "自采",     "手机/录音笔", "可控", "需被录者口头同意，保留同意记录"),
]

# ---------------------------------------------------------------- 质检规则（供 qc_library.py 与文档引用）
QC_RULES = [
    ("时长区间", f"{MIN_SEG_SEC/60:.0f}–{MAX_SEG_SEC/60:.0f} 分钟", "超出即 reject；过短的段并入相邻段"),
    ("采样/声道/位深", f"{TARGET_SR} Hz / {TARGET_CH} ch / {SAMPLE_WIDTH*8} bit", "不符即 reject（重新转码）"),
    ("文件命名", "库_口音_场景或体裁_来源_4位序号.wav", "不符即 reject（脚本重命名）"),
    ("语音占比", f"≥ {MIN_SPEECH_RATIO:.0%}", "低于则 warn，人工判断是否换段"),
    ("段内最长静音", f"≤ {MAX_INNER_SILENCE_SEC} s", "超出则 warn，DTW 易失配"),
    ("标签完整性", "必填字段非空", "缺一即 warn，补齐后才能 freeze"),
    ("重复文件", "md5 全局唯一", "重复即 reject，保留信息更全的一条"),
    ("内容一致性", "抽听 10% 与 content_desc 一致", "不一致改标签或降级为 C"),
]

# ---------------------------------------------------------------- 目录骨架
SCENE_DIR_SUFFIX = {
    "S01": "S01_news", "S02": "S02_reading", "S03": "S03_interview",
    "S04": "S04_meeting", "S05": "S05_shortvideo",
}
GENRE_DIR_SUFFIX = {
    "F01": "F01_movie", "F02": "F02_tv", "F03": "F03_doc", "F04": "F04_variety",
}
# 场景与体裁共用一套"码 -> 目录名"，切分/质检按它定位
SCENE_OR_GENRE_DIR = {**SCENE_DIR_SUFFIX, **GENRE_DIR_SUFFIX}
DIR_TO_CODE = {v: k for k, v in SCENE_OR_GENRE_DIR.items()}

ACCENT_DIR_SUFFIX = {
    "NE": "NE_northeast", "BJ": "BJ_beijing", "JL": "JL_jilu", "JIAO": "JIAO_jiaoliao",
    "ZY": "ZY_zhongyuan", "LY": "LY_lanyin", "SW": "SW_southwest", "JH": "JH_jianghuai",
    "JIN": "JIN_jin", "WU": "WU_wu", "YUE": "YUE_yue", "MIN": "MIN_min",
    "HAKKA": "HAKKA_hakka", "XIANG": "XIANG_xiang", "GAN": "GAN_gan", "HUI": "HUI_hui",
}
# 影视库的语言层：普通话 + 16 种方言
FILM_LANG_DIR = {"STD": "STD_mandarin", **ACCENT_DIR_SUFFIX}

MANIFEST_HEADER = [f[0] for f in FIELDS_LIB]
QUERY_HEADER = [f[0] for f in FIELDS_QUERY]

REQUIRED_LIB = [f[0] for f in FIELDS_LIB if f[2] == 1]
REQUIRED_QUERY = [f[0] for f in FIELDS_QUERY if f[2] == 1]

QUALITY_VALUES = {"A", "B", "C"}
QC_VALUES = {"pass", "warn", "reject"}
VARIETY_VALUES = {"标准普通话", "口音普通话", "方言"}
CHANNEL_VALUES = {"mic", "phone", "internet", "loudspeaker"}
NOISE_VALUES = {"clean", "babble", "music", "street", "office", "vehicle", "phone", "other"}
SNR_VALUES = {"high", "mid", "low"}
SEG_METHOD_VALUES = {"silence", "fixed", "manual", "concat", "mixed"}


def scene_name(code: str) -> str:
    for row in SCENES:
        if row[0] == code:
            return row[1]
    for row in GENRES:
        if row[0] == code:
            return row[1]
    return ""


def accent_name(code: str) -> str:
    for c, cn, *_ in ACCENTS:
        if c == code:
            return cn
    return ""


def lib_name(code: str) -> str:
    return LIB_NAMES.get(code, code)


def is_genre(code: str) -> bool:
    return code in GENRE_DIR_SUFFIX
