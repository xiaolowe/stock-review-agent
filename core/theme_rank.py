# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
"""今日涨停题材统计：按同花顺「涨停原因」的标签顺序归类，保证每只股票都有归属。

归类规则：
    1. 按标签顺序逐个匹配关键词表（第一个标签优先，匹配不上再看第二个）；
    2. 名字梗/资本运作类标签（东方系、三季报、控制权变更…）跳过；
    3. 所有标签都匹配不上时，用第一个有效标签新建一个题材组——这条会写进
       theme_dict.json，下次自动生效，所以关键词表会随交易日自动扩充；
    4. 因此每一只涨停股都必然归入某个题材，不会被静默丢弃。

人工维护：theme_dict.json 可以随时手工编辑，往已有题材的列表里加同义词。
"""
import json
import csv
import os
import re
import ssl
import urllib.request

import certifi

_CTX = ssl.create_default_context(cafile=certifi.where())
_UA = {
    'User-Agent': ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/120.0.0.0 Safari/537.36'),
    'Referer': 'https://data.10jqka.com.cn/',
}

HERE = ROOT
DICT_PATH = os.path.join(HERE, 'theme_dict.json')
SYN_PATH = os.path.join(HERE, 'theme_synonyms.json')
DATA_DIR = os.path.join(HERE, 'data')

SHARE_CACHE = {}
MF_CACHE = {}


def load_shares(day):
    """流通股本：取当日或之前最近的竞价快照（股本变化慢，近似即可）。"""
    if day in SHARE_CACHE:
        return SHARE_CACHE[day]
    out = {}
    d = os.path.join(DATA_DIR, 'auction_full')
    files = sorted(f for f in os.listdir(d)
                   if f.endswith('.csv') and f[:8] <= day) if os.path.isdir(d) else []
    if files:
        with open(os.path.join(d, files[-1]), encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                try:
                    out[r['代码']] = float(r['流通股本(股)'] or 0)
                except ValueError:
                    continue
    SHARE_CACHE[day] = out
    return out


def load_money(day):
    """当日资金流：代码 -> {net: 净流入率%, r0: 超大单占比%}。"""
    if day in MF_CACHE:
        return MF_CACHE[day]
    out = {}
    path = os.path.join(DATA_DIR, 'money_flow', f'{day}.csv')
    if os.path.exists(path):
        with open(path, encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                try:
                    out[r['代码']] = {'net': float(r['净流入率']),
                                      'r0': float(r['超大单占比'])}
                except (KeyError, TypeError, ValueError):
                    continue
    MF_CACHE[day] = out
    return out

# (题材名, 关键词)。同一标签命中多个题材时，靠前的优先。
THEMES = [
    ('机器人', ('人形机器人', '机器人', '具身智能', '减速器', '减速机',
                '谐波', '丝杠', '关节模组', '电子皮肤', '四足', '仿生', '灵巧手',
                '宇树', '机器视觉', '柔性传感', '工业自动化')),
    ('光模块 / CPO', ('光模块', 'CPO', '光通信', '光芯片', '光纤', '光缆',
                   '空芯光纤', 'MPO', '光器件', '光收发', '光耦合', '光耦')),
    ('算力 / 数据中心', ('算力', '数据中心', '液冷', '服务器', '交换机', 'IDC',
                   '智算', '存算', 'AI智能通信', '算电', '物联网', '专网通信')),
    ('PCB / 电子硬件', ('PCB', '覆铜板', '电子元件', '连接器', '电连接',
                  '偏光片', '面板', 'MLCC', '电子布', '微动开关', '监控',
                  '安防', '传感器', '电子纸', 'HDI', '模切', '通信模组', '高频通讯',
                  '印制电路板')),
    ('半导体 / 芯片', ('半导体', '芯片', '存储', '光刻胶', '电子化学品', '封测',
                  '晶圆', 'GPU', 'HBM', '功率器件', '刻蚀', '光刻机',
                  '磷化铟', '硅片', '光刻气', '洁净室', 'TGV', '集成电路',
                  '射频', 'MEMS', 'SSD', '封装', '玻璃基板')),
    ('商业航天 / 卫星', ('商业航天', '航天', '卫星', '火箭', '航材')),
    ('低空经济', ('低空', 'eVTOL', '无人机')),
    ('冰雪经济', ('冰雪', '滑雪', '冰雪旅游')),
    ('AI 应用 / 传媒', ('AI应用', 'AI短剧', 'AI漫剧', 'AI影视', 'AI视频', '短剧',
                    '漫剧', '游戏', '影视', '院线', '出版', '广告', 'IP',
                    '在线导购', '职业培训', '词元', '物理AI', 'AI营销',
                    'AI智能体', '互联网营销', '数字营销', '教育', 'AI视讯', '语料',
                    '新媒体', 'AI电影', '图书', '端侧AI', '人工智能', 'AI设计', '智能体',
                    'AIGC', '互动影游', '数字阅读', '文化', '教科书', '数字展示')),
    ('AI 眼镜 / 消费电子', ('AI眼镜', 'AI PC', 'VR', 'MR', '消费电子', '声学',
                       '智能音频', '可穿戴', '商用显示', '指纹', '裸眼3D',
                       'AR', '折叠屏', '显示', '苹果产业链', '智能终端', '视频会议')),
    ('军工', ('军工', '国防', '制导', '航空发动机', '军贸', '导弹',
            '航空制造', '成飞', '船舶海工', '造船', '船厂')),
    ('前沿科技', ('量子', '核聚变', '熔盐堆', '超导', '脑机')),
    ('网络安全 / 数据', ('网络安全', 'AI安全', '数据要素', '数据库', '密码',
                   '信创', '数据复制', '内容安全', '视听安全', '数据安全', '数字安全')),
    ('光伏', ('光伏', '硅料', '组件', '电池片', '逆变器')),
    ('储能 / 新能源', ('储能', '固态电池', '钠电', '锂电', '电解液', '风电',
                  '风光储', '充电', '超充', '磷酸铁锂', '电池结构件',
                  '氢能', '燃料电池', '隔膜', '铝塑膜', '水冷板', 'SOFC',
                  '电池', '锌锰', '新能源', '超级电容')),
    ('电力 / 电网', ('电力', '电网', '输变电', '输配电', '水电', '火电', '核电',
                 '发电', '电线电缆', '开关设备', '空冷', '清洁能源', '热电',
                 '锅炉', '电缆', '特高压', '供热', '虚拟电厂')),
    ('照明 / LED', ('LED', '照明', '灯')),
    ('环保 / 水务', ('环保', '污水', '水务', '固废', '环卫', '水处理')),
    ('汽车零部件', ('汽车', '无人驾驶', '线控', '一体化压铸', '车企', '整车',
                 '客车', '热管理', '商用车', '丰田', '座舱', '尊界', '车型',
                 '乘用车', '车联网', '智能驾驶', '涡轮', '车载模组',
                 '舱驾', '重卡', '水泵', '胎圈', '特斯拉', '轮胎', '巨胎')),
    ('有色金属', ('黄金', '白银', '稀土', '铜', '铝', '钨', '锡', '锑', '钼',
              '铟', '锆', '钽', '铌', '小金属', '有色', '铅锌', '铁精粉',
              '贵金属', '锂矿', '铬')),
    ('天然气 / 能源', ('天然气', '燃气', '供暖', '燃机', '煤炭', '焦炭',
                  '煤层气', '空气能热泵', '热力')),
    ('油气 / 石化', ('油气', '油服', '石化', '成品油', '炼化', 'PTA', '乙烯',
                 '甲醇', '煤制烯烃', '石油', '原油')),
    ('券商 / 金融', ('券商', '证券', '创投', '金融科技', '期货', '保险', '银行',
                 '支付', '金融', '互联网金融', '数字人民币', '资管', '数字货币')),
    ('房地产 / 建材', ('房地产', '地产', '物业', '装修', '建材', '瓷砖', '门窗',
                  '电梯', '城市更新', '智慧空间', '产业新城', '新城', '卫浴',
                  '厨卫', '智慧城市', '园区', '房产经纪', '室内设计', '商业综合体')),
    ('高端装备 / 精密制造', ('高端装备', '精密制造', '工业母机', '机床', '智能制造',
                    '结构件', '刀具', '3D打印', '缝制', '缝纫机')),
    ('基建 / 工程', ('管道', '工程', '建筑', '水泥', '钢铁', '钢材', '特钢',
                 '阀门', '混塔', '水利', '公路', '轨道', '轨交', '铁路',
                 '隧道', '扣件', '物料输送', '矿山', '输送带', '智慧交通',
                 'EPC', '冶金', '钢企')),
    ('航运 / 物流', ('航运', '运价', '油运', '物流', '港口', '快递', '集运',
                 'VLCC', '运输', '红海', '航线')),
    ('消费 / 百货', ('百货', '零售', '免税', '预制菜', '食品', '白酒', '黄酒',
                 '海参', '日化', '家居', '定制家居', '乳制品', '乳业', '保健',
                 '潮玩', '化妆品', '老字号', '电商', '大消费', '个护', '面点',
                 '调味品', '甜蛋白', '牙膏', '睡眠', '餐厨', '乳品', '机制糖',
                 '菜籽油', '奶酪', '矿泉水', '葡萄酒', '洗护', '宠物', '体育',
                 '户外', '蹦床', '烟草', '小家电', '家电', '电竞', '外设',
                 '功能糖', '植物基', '食养', '木作', '食糖', '三胎', '代糖',
                 '露营', '洗染', '陶瓷', '折扣', '窖池', '培育钻石', '珠宝')),
    ('纺织服装', ('纺织', '男装', '女装', '服装', '服饰', '牛仔', '羊毛', '羊绒',
              '面料', '裘皮', '职业装', '色纺', '涤纶', '羽绒', '皮鞋', '皮具',
              '太空裤', '家纺')),
    ('农林牧渔', ('养殖', '生猪', '猪饲料', '猪肉', '禽', '饲料', '种业',
              '种子', '农业', '水产', '钾肥', '化肥', '农药', '种植', '玉米',
              '棉花', '棉', '林业', '肉鸡', '捕捞', '复合肥', '肥料',
              '农产品', '农资', '粮食', '渔业', '远洋', '供销社', '草铵膦',
              '鹿茸', '食用菌', '肉牛', '转基因', '尿素', '鱼粉')),
    ('医药 / 医疗', ('医药', '创新药', '医疗', 'CXO', '中药', '阿尔茨海默',
                 '新药', '药', 'MASH', '创口贴', '敷料', 'mRNA', '病理',
                 '重组蛋白', '医用手套', '抗生素', '合胞病毒', '疫苗',
                 'CRO', '体外诊断', '医学检测', '细胞治疗', '诊断', '甾体',
                 '血液制品', '抗肿瘤', '合成生物', '女性健康')),
    ('化工 / 材料', ('化工', '树脂', '氯化', 'MOFs', '钛白粉', '聚烯烃',
                 '醋酸纤维素', '聚酰胺', '铂', '民爆', '材料', '化学',
                 '染料', '维生素', '蛋氨酸', '芳香胺', '尼龙', '氧化锆',
                 '氮化铝', '电子气体', '涂层', '氨回收', '牛磺酸', '电子胶',
                 '纳米', '有机硅', '碳纤维', '生物柴油', '深冷', '橡胶',
                 '合成革', '薄膜', '石英', '炭黑', '碳酸锶', 'PMMA',
                 '多元醇', '季戊四醇', '环氧丙烷', '沥青', '氧化铁', '涂料',
                 '辐射制冷', '可降解', '二元酸', '金刚石', '电子特气', '帘子布',
                 '石墨烯')),
    ('造纸 / 包装', ('瓦楞纸', '造纸', '包装', '纸浆', '烟标', '竹浆')),
    ('旅游 / 酒店', ('旅游', '酒店', '景区', '演艺', '出行', '文旅')),
    ('海峡两岸', ('海峡两岸', '平潭', '福建')),
    # 封关是海南独有的事件驱动主线；只收自贸区/港与封关标签，
    # 「海南国资入主」这类资本运作标签不混进来
    ('海南自贸区', ('海南自贸区', '海南自贸港', '封关')),
]

# 2026-11-18 用最近一年（253 个交易日 / 19752 条）涨停快照补的关键词。
# 只补「首标签就是真实产业方向、但内置表没覆盖」的高频标签，
# 否则这些标签会漏到「其他」，或被自动学习拆成假题材。
_THEME_ADDITIONS = {
    '光模块 / CPO': ('光通讯', '5G通信', '通信服务'),
    '算力 / 数据中心': ('东数西算', '昇腾', '智算中心', '云服务'),
    '半导体 / 芯片': ('碳化硅', '长鑫', 'TPU', '硅光'),
    'AI 应用 / 传媒': ('AI大模型', '大模型', 'AI政务', 'AI教育', '智能体',
                        'MiniMax', 'AI导购', '交通AI'),
    'AI 眼镜 / 消费电子': ('音响', '音箱'),
    '军工': ('船舶', '海工装备', '军需'),
    '光伏': ('钙钛矿', 'TCO玻璃'),
    '储能 / 新能源': ('六氟磷酸锂',),
    '电力 / 电网': ('绿电', '变压器', '蒙电', '特高压', '智能电表', '电站'),
    '汽车零部件': ('两轮车', '增程', '柴油'),
    '有色金属': ('盐湖提锂', '碳酸锂', '锂矿', '金价', '贵金属',
                 '铀矿', '天然铀'),
    '油气 / 石化': ('页岩油',),
    '天然气 / 能源': ('LPG',),
    '高端装备 / 精密制造': ('电气自动化',),
    '房地产 / 建材': ('家装', '日用玻璃', '玻璃深加工', '墙布'),
    '基建 / 工程': ('管网',),
    '消费 / 百货': ('益生菌', '酱油', '调味品', '母婴', '家电', '集成灶',
                    '啤酒', '饮料', '家用电器', '厨电', '奶粉', '自有品牌',
                    '眼部护理', '美容护理'),
    '纺织服装': ('革基布', '无纺布', '呢绒', '毛毯', '童装'),
    '农林牧渔': ('花卉', '乡村振兴'),
    '医药 / 医疗': ('流感', '虫草', '细胞免疫'),
    '化工 / 材料': ('氦气', '溴素', '香精', '香料', '聚酯', '生物航煤',
                    '电子级双氧水', '硅烷', '烟花爆竹', '二氧化硅', '聚醚'),
    '造纸 / 包装': ('原纸', '三片罐', '瓶盖', '卷烟纸', '特种纸'),
    '环保 / 水务': ('水环境', '危废', '蓝藻'),
    '网络安全 / 数据': ('移动安全', '华为欧拉', '麒麟OS'),
}
THEMES = [(name, tuple(dict.fromkeys(kws + _THEME_ADDITIONS.get(name, ()))))
          for name, kws in THEMES]

# 用户指定保留的自动学习题材：reclassify 从空表重建时也要带上
PINNED_LEARNED = {'足球概念': ('足球概念',)}

# 名字梗、资本运作、财务数据类标签，不代表产业方向，归类时跳过
_NOISE_BASE = ('东方系', '东方', '羊字辈', '国资', '国企改革', '央企', '改革',
              '股权转让', '控制权', '实控人', '资产出售', '回购', '增持', '定增',
              '股权激励', '三季报', '业绩', '扭亏', '减亏', '高分红', '估值提升',
              '专精特新', '次新股', '拟更名', '复牌', '解除冻结', '中标', '签署',
              '收购', '重组', '入主', '重整', '扩产', '扩产推进',
              '会计师事务所', '聘任', '合作',
              'ST板块', '摘帽', '撤销退市', '超跌反弹', '董事长离任',
              '诉讼和解', '股份过户', '协议转让', '重大合同', '拟购', '拟投建',
              '参投', '订单', '全运会', '增资扩股', '现金赠与', '字辈', '出海',
              '董事会换届', '中报增长', '半年报增长', '参股', '可转债', '并购', '业务优化', '预增', '增长', '营收', '净利',
              '亏损', '降本增效', '海外', '产能', '研发', '全球销售',
              '越南制造', '资产剥离', '国企', '全产业链', '拓展', '越南基地', '员工持股', '资产注入', '直供')

# 2026-11-18 按一年快照补：退市/分红/业绩/泛化修饰词，都不是产业方向
_NOISE_ADDITIONS = (
              '退市', 'ST博弈', 'ST重整', '*ST', '分红', '高股息', '送转', 'H股',
              '拟上市', '国产替代', '外销', '出口', '一季报', '中报', '年报',
              '预盈', '高增', '大增', '涨价',
              # 「XX一体化」「XX产业链」「XX龙头」是修饰性后缀，不拦会被
              # 自动学习挂成「光储一体化→汽车零部件」这类错映射
              '一体化', '产业链', '龙头',
              '轻资产', '复工复产', '债务豁免',
              # 泛「自贸 / 一带一路」区域标签不参与归类；具体「海南自贸区」
              # 已在 THEMES 单独建组（2026-12-18 封关主线）
              '自贸', '一带一路')

NOISE_TAGS = _NOISE_BASE + _NOISE_ADDITIONS


def _pool_page(date, page):
    url = ('https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool'
           f'?page={page}&limit=200&field=199112,10,9001,330323,330324,330325,9002,'
           '330329,133971,133970,1968584,3475914,9003,9004'
           '&filter=HS,GEM2STAR&order_field=330324&order_type=0'
           f'&date={date}')
    req = urllib.request.Request(url, headers=_UA)
    raw = urllib.request.urlopen(req, timeout=15, context=_CTX).read().decode()
    data = json.loads(raw)
    info = (data.get('data') or {}).get('info') or []
    pg = (data.get('data') or {}).get('page') or {}
    return info, pg.get('total') or len(info)


def fetch_pool(date):
    """涨停池；超过一页（200 条）时逐页取完。2026-11-27 有 413 家，只取首页会漏一半。"""
    info, total = _pool_page(date, 1)
    out = list(info)
    page = 2
    while len(out) < total and page <= 10:
        more, _ = _pool_page(date, page)
        if not more:
            break
        out.extend(more)
        page += 1
    return out, total


_ZERO_WIDTH = re.compile(r'[​‌‍﻿]')
_QUOTED = re.compile(r'“[^”]*”')


def clean_tag(tag):
    """去掉标签里的零宽字符，避免「MAS​​H」这类词匹配不上。"""
    return _ZERO_WIDTH.sub('', tag).strip()


def split_tags(reason):
    """按 + 切标签，但引号内的「“AI+零售”」算一个标签，不能拆。"""
    s = _QUOTED.sub(lambda m: m.group(0).replace('+', '\x00'), reason)
    return [clean_tag(t.replace('\x00', '+'))
            for t in s.split('+') if t.strip()]


def parse_time(ts):
    """同花顺给的是秒级时间戳，转成 HH:MM:SS。"""
    if not ts:
        return ''
    try:
        import datetime
        return datetime.datetime.fromtimestamp(int(ts)).strftime('%H:%M:%S')
    except Exception:
        return ''


def fmt_amount(v):
    """封单金额（元）：≥1 亿写成 X.X亿，否则 X万。视频和审计共用。"""
    if not v:
        return ''
    if v >= 1e8:
        s = f'{v / 1e8:.1f}'
        return (s[:-2] if s.endswith('.0') else s) + '亿'
    if v >= 1e4:
        return f'{v / 1e4:.0f}万'
    return f'{v:.0f}元'


def is_noise(tag):
    return any(n in tag for n in NOISE_TAGS)


# ---------------------------------------------------------------- 自动学习
# 词表没覆盖的标签会进这两个文件：theme_dict.json 存新题材，
# theme_synonyms.json 存「标签 → 已有题材」的映射。调用方负责保存。

def load_learned():
    try:
        with open(DICT_PATH, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_learned(learned):
    with open(DICT_PATH, 'w', encoding='utf-8') as f:
        json.dump(learned, f, ensure_ascii=False, indent=2, sort_keys=True)


def load_synonyms():
    try:
        with open(SYN_PATH, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_synonyms(syn):
    with open(SYN_PATH, 'w', encoding='utf-8') as f:
        json.dump(syn, f, ensure_ascii=False, indent=2, sort_keys=True)


def _lcs_len(a, b):
    """最长公共子串长度，用来判断新标签最像哪个已有题材。"""
    best = 0
    for i in range(len(a)):
        for j in range(i + best + 1, len(a) + 1):
            if a[i:j] in b:
                best = j - i
            else:
                break
    return best


def auto_map_tag(tag, themes):
    """把表外标签挂到最相似的已有题材组；相似度不足返回 None。

    打分依次看：公共子串长度 → 关键词是否是标签的开头/结尾。
    2 个字的公共子串太容易撞车（「AI床垫」会挂到「AI智能通信」、
    「集成灶」挂到「集成吊顶」），只有整个关键词落在标签首尾时才认。
    """
    best, best_score = None, (0, 0)
    for name, keys in themes:
        for k in keys:
            n = _lcs_len(tag, k)
            if n < 2:
                continue
            edge = 1 if (tag.startswith(k) or tag.endswith(k)) else 0
            if n == 2 and not edge:
                continue
            score = (n, edge)
            if score > best_score:
                best, best_score = name, score
    return best


def all_themes(learned):
    """内置题材在前，自动学到的在后。"""
    return list(THEMES) + [(name, tuple(kws)) for name, kws in learned.items()]



# 显式钉住的歧义标签：命中就直接定，不看 THEMES 的先后顺序。
# 原来歧义谁赢取决于题材列表排第几（化学制药归医药，只因为医药排 31、化工排 32），
# 往表里插新题材就可能翻掉一片，而且看不出来。
TAG_PINS = (
    ('光伏硅片', '光伏'),
    ('硅光芯片', '光模块 / CPO'),
    ('光芯片', '光模块 / CPO'),
    ('覆铜板', 'PCB / 电子硬件'),
    ('半导体材料', '半导体 / 芯片'),
    ('电子化学品', '半导体 / 芯片'),
    ('化学制药', '医药 / 医疗'),
    ('锂电材料', '储能 / 新能源'),
    ('钙钛矿电池', '光伏'),
    ('光伏储能', '光伏'),
)


def pin_of(tag):
    for key, name in TAG_PINS:
        if key in tag:
            return name
    return None


def _kw_hit(tag, keys):
    """关键词是否命中标签；短词 'IP' 不能吃 'IPO'。"""
    for k in keys:
        if k not in tag:
            continue
        if k == 'IP' and 'IPO' in tag.upper():
            continue
        return True
    return False


def match_group(tags, themes):
    """按标签顺序匹配，返回 (题材名, 命中的标签)。

    先看题材关键词，匹配不上才考虑是不是噪音——像「算力PCB订单饱满」
    虽然含噪音词「订单」，但里面有算力、PCB，应当正常归类。
    """
    for tag in tags:
        p = pin_of(tag)
        if p:
            return p, tag
        for name, keys in themes:
            if _kw_hit(tag, keys):
                return name, tag
    return None, None


def all_groups(tags, themes):
    """命中该股票的全部题材组（按标签顺序去重），用来识别叠加票。"""
    out = []
    for tag in tags:
        p = pin_of(tag)
        if p:
            if p not in out:
                out.append(p)
            continue
        for name, keys in themes:
            if _kw_hit(tag, keys):
                if name not in out:
                    out.append(name)
                break
    return out


def first_valid_tag(tags):
    """第一个不是名字梗/资本运作的标签；全是噪音时返回 None。"""
    for tag in tags:
        if not is_noise(tag):
            return tag
    return None


def classify_stocks(stocks, learned, synonyms):
    """给每只票打上 group / matched_tag / groups_all。

    词表 = 内置表 + learned（自动学到的新题材）；synonyms 负责把表外标签
    挂到已有题材。两个 dict 由调用方持有、由调用方落盘，所以 reclassify.py
    可以从空表重建，保证同一份快照重算两次结果完全一致。
    返回 (counts, new_themes, new_syn, pending)。
    """
    themes = all_themes(learned)
    counts, new_themes, new_syn, pending = {}, [], {}, {}

    # 预扫：每个首标签当天被几只股票用到。表外标签只有 ≥3 只共用才建新题材，
    # 孤立杂标签归「其他」，避免词表越学越碎。
    for s in stocks:
        s['first_tag'] = first_valid_tag(s['reason'])
    first_freq = {}
    for s in stocks:
        t = s['first_tag']
        if t:
            first_freq[t] = first_freq.get(t, 0) + 1

    for s in stocks:
        group, matched = match_group(s['reason'], themes)
        if group is None:
            tag = s['first_tag']
            if tag is None:
                group, matched = '其他', ''
            else:
                mapped = synonyms.get(tag) or auto_map_tag(tag, themes)
                if mapped:
                    if synonyms.get(tag) != mapped:
                        synonyms[tag] = mapped
                        new_syn[tag] = mapped
                    group, matched = mapped, tag
                elif first_freq.get(tag, 0) >= 3:
                    group = tag.strip('“”"')
                    matched = tag
                    if group not in learned:
                        learned[group] = [tag]
                        themes.append((group, (tag,)))
                        new_themes.append(group)
                else:
                    group, matched = '其他', tag
                    pending[tag] = pending.get(tag, 0) + 1
        s['group'] = group
        s['matched_tag'] = matched
        s['groups_all'] = all_groups(s['reason'], themes)
        if group not in s['groups_all']:
            s['groups_all'].insert(0, group)
        counts.setdefault(group, []).append(s)
    return counts, new_themes, new_syn, pending


def analyze(date):
    info, total = fetch_pool(date)
    stocks = [{
        'code': x['code'],
        'name': x['name'],
        'reason': split_tags(x.get('reason_type') or ''),
        'high_days': x.get('high_days') or '',
        'first_time': parse_time(x.get('first_limit_up_time')),
        'limit_type': x.get('limit_up_type') or '',
        'turnover': float(x.get('turnover_rate') or 0),
        'latest': float(x.get('latest') or 0),
        'order_amount': float(x.get('order_amount') or 0),
    } for x in info]

    # 和情绪温度（fuyao 口径）对齐：ST 一律不进榜单。filter 里已经去掉 ST，
    # 这里再按名称兜一道，防止接口仍返回 ST 票导致家数对不上。
    kept = [s for s in stocks if 'ST' not in s['name'].upper()]
    total -= len(stocks) - len(kept)
    stocks = kept

    learned = load_learned()
    synonyms = load_synonyms()
    counts, new_themes, new_syn, pending = classify_stocks(stocks, learned, synonyms)
    if new_themes:
        save_learned(learned)
    if new_syn:
        save_synonyms(synonyms)

    # 「其他」是兜底桶，不参与题材排名，只在核对里体现
    other_count = len(counts.pop('其他', []))
    ranked = sorted(counts.items(), key=theme_sort_key)

    top = []
    for name, items in ranked[:10]:
        items = sorted(items, key=stock_sort_key)
        top.append({'theme': name, 'stocks': items, 'count': len(items)})

    return {'date': date, 'total_limit_up': total,
            'stock_count': len(stocks),
            'ranked': [{'theme': n, 'count': len(v)} for n, v in ranked],
            'top10': top,
            'top5': top[:5],
            'top3': top[:3],
            'stocks': stocks,
            'pending_tags': pending,
            'new_themes': new_themes,
            'new_synonyms': new_syn,
            'other_count': other_count,
            'unclassified': [s for s in stocks if not s['group']]}


def _streak(high_days):
    """'4天3板' -> 3；'首板' -> 1。"""
    if not high_days:
        return 0
    if '板' in high_days:
        digits = high_days.replace('天', ' ').replace('板', ' ').split()
        try:
            return int(digits[-1])
        except Exception:
            return 1
    return 1


def _hd_parts(high_days):
    """'5天4板' -> (5, 4)；'首板' -> (1, 1)。"""
    m = re.match(r'(\d+)天(\d+)板', high_days or '')
    if m:
        return int(m.group(1)), int(m.group(2))
    return 1, 1


def stock_sort_key(s):
    """题材内个股顺序：两板以上按天梯规则（板数降序→连续优先→天数少优先
    →同档封板时间早的在前），首板排在后面、按封板时间从早到晚。"""
    days, boards = _hd_parts(s['high_days'])
    first = s.get('first_time') or '99:99'
    if boards >= 2:
        return (0, -boards, 0 if days == boards else 1, days, first)
    return (1, 0, 0, 0, 0, first)


def theme_sort_key(kv):
    """题材排名：先比家数，并列时比该题材内最高连板数。"""
    name, items = kv
    top_streak = max((_streak(s['high_days']) for s in items), default=0)
    return (-len(items), -top_streak, name)


def classification_report(data):
    """归类情况报告：未归类、新学题材、自动归并、待补标签，逐条列出。"""
    lines = [f"【归类报告】{data['date']}"]
    lines.append(f"涨停 {data['stock_count']} 家，"
                 f"未归类 {len(data['unclassified'])} 家")

    if data['new_themes']:
        lines.append(f"本次新学题材 {len(data['new_themes'])} 个："
                     + '、'.join(data['new_themes']))
    if data.get('new_synonyms'):
        pairs = '、'.join(f'{k}→{v}' for k, v in data['new_synonyms'].items())
        lines.append(f"自动归并标签 {len(data['new_synonyms'])} 个：{pairs}")

    pending = data.get('pending_tags') or {}
    if pending:
        top = sorted(pending.items(), key=lambda x: -x[1])[:8]
        detail = '、'.join(f'{t}({n})' for t, n in top)
        lines.append(f"待补标签 {len(pending)} 个（词表没覆盖，已归「其他」）：{detail}")
    else:
        lines.append("待补标签：无（关键词表已覆盖全部首标签）")

    others = [s for s in data['stocks'] if s['group'] == '其他']
    if others:
        lines.append(f"归入「其他」{len(others)} 家（无明确产业题材，不参与排名）："
                     + '、'.join(s['name'] for s in others))

    fallback = [s for s in data['stocks']
                if s.get('matched_tag') and s['matched_tag'] != s['first_tag']]
    if fallback:
        lines.append(f"首标签未命中、由后续标签归类 {len(fallback)} 家：")
        for s in fallback:
            lines.append(f"  - {s['name']}：首标签「{s['first_tag']}」"
                         f" → 命中「{s['matched_tag']}」 → {s['group']}")
    else:
        lines.append("首标签未命中、由后续标签归类：无（全部按首标签归类）")

    if data['unclassified']:
        lines.append("未归类明细：")
        for s in data['unclassified']:
            lines.append(f"  - {s['name']}：{'+'.join(s['reason'])}")
    return '\n'.join(lines)


TITLE_LIMIT = 30


def fit_title(candidates, limit=TITLE_LIMIT):
    """抖音标题限 30 字符：按顺序挑第一个不超长的，都超就硬截断。"""
    for c in candidates:
        c = c.strip()
        if len(c) <= limit:
            return c
    last = candidates[-1].strip()
    return last if len(last) <= limit else last[:limit - 1] + '…'


def build_title(data):
    """标题放在 30 字符内：只带月日，不带年份。

    前五题材优先用简称全列；塞不下再退回前三（全称三名 → 简写三名 → 全称两名
    → 只留主线一）。fit_title 取第一个够短的。
    """
    d = str(data['date'])
    day = f"{int(d[4:6])}月{int(d[6:8])}日"
    tops = [t['theme'].replace(' / ', '/').replace(' ', '') for t in data['top3']]
    short = [t.split('/')[0] for t in tops]
    a, b, c = tops
    sa, sb, sc = short
    five = '·'.join(t['theme'].split('/')[0].replace(' ', '')
                    for t in data.get('top5') or data['top3'])
    return fit_title([
        f"{day}题材涨停榜：{five}",
        f"{day}题材榜：{five}",
        f"{day}A股题材个股涨停榜：{a}·{b}·{c}",
        f"{day}题材个股涨停榜：{a}·{b}·{c}",
        f"{day}题材个股涨停榜：{sa}·{sb}·{sc}",
        f"{day}题材个股涨停前三：{sa}·{sb}·{sc}",
        f"{day}题材个股涨停榜：{sa}·{sb}·{sc}",
        f"{day}题材个股涨停榜：{a}·{b}",
        f"{day}主线：{sa}·{sb}·{sc}",
        f"{day}A股题材个股涨停榜：{a}",
        f"{day}题材个股涨停榜：{a}",
    ])


def detail_rows(data):
    """按题材排名顺序逐只铺开，产出 (序号, 各列字典)。

    纯文本和 CSV 共用同一份顺序，避免两边排出来不一样。
    """
    buckets = {}
    for s in data['stocks']:
        buckets.setdefault(s['group'] or '未归类', []).append(s)

    groups = [r['theme'] for r in data['ranked'] if r['theme'] in buckets]
    groups += [g for g in ('其他', '未归类') if g in buckets]
    groups += [g for g in buckets if g not in groups]

    i = 0
    for g in groups:
        for s in sorted(buckets[g], key=stock_sort_key):
            i += 1
            yield i, s


def classification_markdown(data):
    """逐只明细的 Markdown 表格，一个题材一张表。

    封流比＝封单金额/(流通股本×收盘价)，封成比＝封单金额/收盘价÷成交量，
    强封沿用看板口径（封流比≥1.5%），资金流取当日 money_flow。
    """
    shares = load_shares(data['date'])
    mf = load_money(data['date'])
    rank = {r['theme']: i for i, r in enumerate(data['ranked'], 1)}
    out, state = [], {'group': None, 'rows': []}

    def seal_cells(s):
        amt = s.get('order_amount') or 0
        price = s.get('latest') or 0
        sh = shares.get(s['code']) or 0
        turnover = s.get('turnover') or 0
        mv = amt / (sh * price) * 100 if (amt and sh and price) else None
        vol = turnover / 100 * sh
        st = amt / price / vol * 100 if (amt and price and vol) else None
        f = mf.get(s['code']) or {}
        net, r0 = f.get('net'), f.get('r0')
        return [
            f"{mv:.2f}%" if mv is not None else '-',
            f"{st:.0f}%" if st is not None else '-',
            '强' if (mv or 0) >= 1.5 else '-',
            f"{net:+.1f}%" if net is not None else '-',
            f"{r0:+.1f}%" if r0 is not None else '-',
        ]

    def flush():
        if state['group'] is None:
            return
        num = rank.get(state['group'])
        title = f"{num}. {state['group']}" if num else state['group']
        out.append(f"### {title}（{len(state['rows'])} 家）")
        out.append('')
        out.append('| 序号 | 代码 | 名称 | 板数 | 时间 | 封单金额 | 封流比 '
                   '| 封成比 | 强封 | 净流入 | 超大单 | 命中标签 | 涨停原因 |')
        out.append('|---:|:---:|:---:|---:|---:|---:|---:|---:|:---:|---:|---:|:---:|---|')
        out.extend(state['rows'])
        out.append('')

    for i, s in detail_rows(data):
        g = s['group'] or '未归类'
        if g != state['group']:
            flush()
            state = {'group': g, 'rows': []}
        cells = seal_cells(s)
        state['rows'].append(
            f"| {i} | {s['code']} | {s['name']} | {s['high_days'] or '首板'} | "
            f"{s.get('first_time') or '-'} | "
            f"{fmt_amount(s.get('order_amount')) or '-'} | "
            + ' | '.join(cells) + ' | '
            f"{s.get('matched_tag') or '-'} | "
            f"{'+'.join(s['reason'])} |")
    flush()
    out.append('> 封流比＝封单金额/(流通股本×收盘价)；封成比＝封单金额/收盘价÷'
               '(换手率×流通股本)；强封＝封流比≥1.5%；净流入/超大单为当日'
               '资金流占比（东方财富口径）。')
    return '\n'.join(out).rstrip()


def ranking_markdown(data):
    """题材涨停排名的 Markdown 表格。"""
    base = max(1, data['stock_count'])
    lines = ['| 序号 | 题材 | 涨停家数 | 占比 |',
             '|---:|---|---:|---:|']
    for i, r in enumerate(data['ranked'], 1):
        lines.append(f"| {i} | {r['theme']} | {r['count']} | "
                     f"{r['count'] / base * 100:.0f}% |")
    return '\n'.join(lines)


def reconciliation(data):
    """核对：各题材家数 + 其他 + 未归类，是否等于当日涨停总数。"""
    ranked_sum = sum(r['count'] for r in data['ranked'])
    other = data.get('other_count', 0)
    unclassified = len(data['unclassified'])
    total = data['total_limit_up']
    got = ranked_sum + other + unclassified
    if got == total == data['stock_count']:
        verdict = f"与涨停总数 {total} 家一致 ✓"
    else:
        verdict = f"与涨停总数 {total} 家【不一致】✗"
    return '\n'.join([
        f"当日涨停：{total} 家（接口返回 {data['stock_count']} 条）",
        f"各题材家数合计：{ranked_sum} 家",
        f"无明确题材（其他）：{other} 家",
        f"未归类：{unclassified} 家",
        f"核对结果：{ranked_sum} + {other} + {unclassified} = {got}，{verdict}",
    ])


if __name__ == '__main__':
    import sys
    d = analyze(sys.argv[1] if len(sys.argv) > 1 else '20261113')
    print(classification_report(d))
    print('--- 排名 ---')
    for r in d['ranked'][:12]:
        print(f"  {r['count']:2d}  {r['theme']}")
