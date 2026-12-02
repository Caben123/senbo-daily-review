"""全局配置文件"""

# Telegram 公开频道列表（不含 @ 和 https://t.me/）
TELEGRAM_CHANNELS = [
    {"id": "clsvip", "name": "财联社VIP文章分享"},
    {"id": "hgclhyyb", "name": "股市宏观策略行业研报"},
    {"id": "ttzt888", "name": "游资都在看的研报"},
]

# 每个频道抓取最近多少小时内的消息（默认 36 小时，覆盖前一日晚间到当日收盘后）
TELEGRAM_LOOKBACK_HOURS = 36

# 同花顺核心复盘指数（顺序与 10 日线判断矩阵一致）
THS_INDICES = [
    {"code": "883957", "name": "同花顺全A指数", "short": "同花顺全A指数", "desc": "全市场A股综合表现"},
    {"code": "883902", "name": "昨日成交前十", "short": "昨日成交前十(883902)", "desc": "同花顺官方昨日成交前十指数"},
    {"code": "883910", "name": "同花顺热股", "short": "同花顺热股", "desc": "人气核心股指数"},
    {"code": "883410", "name": "最近多板", "short": "最近多板", "desc": "短线连板/多板情绪风向标"},
]

# 10日线矩阵展示最近多少个交易日
MA10_MATRIX_DAYS = 15

# 第一层：本地硬规则广告过滤（命中任意一条直接丢弃，不消耗 Gemini 额度）
AD_KEYWORDS = [
    "jisou",
    "极搜",
    "搜索引擎",
    "t.me/jisou",
    "狩猎营",
    "混江龙",
    "研习社",
    "天赢居",
    "免费领取",
    "加微信",
    "加v",
    "加V",
    "vx:",
    "VX:",
    "私聊",
    "进群",
    "免费进群",
    "开户返佣",
    "万1免五",
    "免五",
    "广告投放",
    "商务合作",
    "推广合作",
    "点击下方链接",
    "福利群",
    "代购",
    "vpn",
    "机场推荐",
    "博彩",
    "棋牌",
    "兼职日结",
    "刷单",
]

# Gemini 免费层默认模型与自动降级备用链（支持多模态识图 + 结构化 JSON 输出）
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
]

# 单次运行最多送入 Gemini 识图的图片数量上限（防止单日图片过多触发免费层限速）
MAX_IMAGES_FOR_AI = 12
