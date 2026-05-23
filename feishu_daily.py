#!/usr/bin/env python3
"""
飞书每日早安日报 — 定时发送到飞书群机器人

内容包含：
  - 日期与星期
  - 年月日时四柱干支（上干下支显示）
  - 北京天气
  - 北京尾号限行

使用方法：
  1. 安装依赖: pip install lunar-python
  2. 填写下方 FEISHU_WEBHOOK_URL
  3. 手动测试: python feishu_daily.py --dry-run
  4. 设置定时任务（Windows 任务计划程序 / Linux cron）
"""

import json
import urllib.request
import urllib.error
import ssl
import datetime
import sys
import os

# ═══════════════════════════════════════════════════════════════
# ✏️  配置区 — 请填写你的飞书机器人 Webhook URL
# ═══════════════════════════════════════════════════════════════
# 配置方式（优先级：环境变量 > 下方硬编码）：
#   1. 环境变量 FEISHU_WEBHOOK_URL（推荐用于 GitHub Actions）
#   2. 直接修改下方字符串
FEISHU_WEBHOOK_URL = "https://open.feishu.cn/open-apis/bot/v2/hook/64b0c708-1bdc-44cf-a51a-3edb2fb35889"  # ← 本地测试用

# ═══════════════════════════════════════════════════════════════
#  天干地支 常量（备用）
# ═══════════════════════════════════════════════════════════════
TIAN_GAN = ['甲', '乙', '丙', '丁', '戊', '己', '庚', '辛', '壬', '癸']
DI_ZHI   = ['子', '丑', '寅', '卯', '辰', '巳', '午', '未', '申', '酉', '戌', '亥']

# ═══════════════════════════════════════════════════════════════
#  干支计算（使用 lunar-python 库，精确节气月）
# ═══════════════════════════════════════════════════════════════

def get_ganzhi(dt: datetime.datetime):
    """
    使用 lunar-python 库计算四柱干支。

    返回: (年干, 年支, 月干, 月支, 日干, 日支, 时干, 时支)
    """
    from lunar_python import Solar

    solar = Solar.fromDate(dt)
    lunar = solar.getLunar()

    return (
        lunar.getYearGan(), lunar.getYearZhi(),
        lunar.getMonthGan(), lunar.getMonthZhi(),
        lunar.getDayGan(), lunar.getDayZhi(),
        lunar.getTimeGan(), lunar.getTimeZhi(),
    )


# ═══════════════════════════════════════════════════════════════
#  ⛅ 天气获取（wttr.in — 无需 API Key）
# ═══════════════════════════════════════════════════════════════

# 英文天气 → 中文映射
WEATHER_CN_MAP = {
    'Sunny': '☀️ 晴',
    'Clear': '🌙 晴',
    'Partly cloudy': '⛅ 多云',
    'Cloudy': '☁️ 阴',
    'Overcast': '☁️ 阴',
    'Mist': '🌫️ 雾',
    'Fog': '🌫️ 雾',
    'Light rain': '🌦️ 小雨',
    'Moderate rain': '🌧️ 中雨',
    'Heavy rain': '🌧️ 大雨',
    'Light rain shower': '🌦️ 小阵雨',
    'Moderate or heavy rain shower': '🌧️ 阵雨',
    'Patchy rain possible': '🌦️ 可能有雨',
    'Light drizzle': '🌦️ 毛毛雨',
    'Light snow': '🌨️ 小雪',
    'Moderate snow': '❄️ 中雪',
    'Heavy snow': '❄️ 大雪',
    'Thundery outbreaks possible': '⛈️ 可能有雷雨',
    'Light rain with thunder': '⛈️ 雷阵雨',
    'Haze': '🌫️ 霾',
    'Smoke': '💨 烟霾',
    'Dust': '💨 扬尘',
    'Sand': '💨 沙尘',
    'Patchy rain nearby': '🌦️ 附近有雨',
    'Light drizzle': '🌦️ 毛毛雨',
}

WIND_DIR_CN = {
    'N': '北', 'NNE': '北东北', 'NE': '东北', 'ENE': '东东北',
    'E': '东', 'ESE': '东东南', 'SE': '东南', 'SSE': '南东南',
    'S': '南', 'SSW': '南西南', 'SW': '西南', 'WSW': '西西南',
    'W': '西', 'WNW': '西西北', 'NW': '西北', 'NNW': '北西北',
}

def fetch_weather():
    """
    获取北京当前天气（wttr.in JSON 接口）。
    自动降级: https → http → 中文 local → 错误提示
    """
    urls = [
        'https://wttr.in/Beijing?format=j1',
        'http://wttr.in/Beijing?format=j1',
    ]

    data = None
    last_error = ''
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'curl/8.0'})
            # 在 SSL 可能受限的环境跳过证书验证
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                break
        except Exception as e:
            last_error = str(e)
            continue

    if data is None:
        # 最后尝试用中文城市名
        try:
            url = 'https://wttr.in/%E5%8C%97%E4%BA%AC?format=j1'
            req = urllib.request.Request(url, headers={'User-Agent': 'curl/8.0'})
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                data = json.loads(resp.read().decode('utf-8'))
        except Exception as e:
            return f"天气获取失败 (╥﹏╥)"

    try:
        cc = data['current_condition'][0]
        temp = cc['temp_C']
        feels = cc['FeelsLikeC']
        desc_en = cc['weatherDesc'][0]['value'] if cc.get('weatherDesc') else ''
        desc_en = desc_en.strip()
        desc_cn = WEATHER_CN_MAP.get(desc_en, desc_en)
        humidity = cc['humidity']
        wind_spd = cc['windspeedKmph']
        wind_dir = cc.get('winddir16Point', '')
        wind_dir_cn = WIND_DIR_CN.get(wind_dir, wind_dir)
        vis = cc.get('visibility', 'N/A')

        return (
            f"{desc_cn}  {temp}°C（体感 {feels}°C）\n"
            f"💧 湿度 {humidity}%  🌬️  {wind_dir_cn}风 {wind_spd}km/h  👁️ 能见度 {vis}km"
        )
    except Exception as e:
        return f"天气解析失败: {e}"


# ═══════════════════════════════════════════════════════════════
#  🚗 北京尾号限行 — 从网络获取最新规则
# ═══════════════════════════════════════════════════════════════

# 北京尾号限行每 13 周轮换一次，共 5 组循环：
CYCLE_GROUPS = [
    # Group 0: 一(1,6) 二(2,7) 三(3,8) 四(4,9) 五(5,0)
    (1, 6),
    # Group 1: 一(2,7) 二(3,8) 三(4,9) 四(5,0) 五(1,6)
    (2, 7),
    # Group 2: 一(3,8) 二(4,9) 三(5,0) 四(1,6) 五(2,7)
    (3, 8),
    # Group 3: 一(4,9) 二(5,0) 三(1,6) 四(2,7) 五(3,8)
    (4, 9),
    # Group 4: 一(5,0) 二(1,6) 三(2,7) 四(3,8) 五(4,9)
    (5, 0),
]
WEEKDAYS_CN = ['星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日']


def get_traffic_restriction(dt: datetime.date = None):
    """
    获取当日北京尾号限行。

    ⚡ 自动从百度搜索结果页抓取最新规则，你不需要手动更新！
    仅当网络请求失败时，使用本地预置的轮换表推算。
    """
    if dt is None:
        dt = datetime.date.today()

    if dt.weekday() >= 5:
        return "周末不限行 🎉"

    # 尝试从百度搜索抓取
    data = _fetch_from_baidu()
    if data:
        (start, end), pattern = data
        if start <= dt <= end:
            digits = pattern[dt.weekday()]
            return _fmt_digits(digits)

    # 本地推算
    return _local_calc(dt)


def _fetch_from_baidu():
    """从百度搜索抓取当前限行周期和规则（只抓取结构化部分）。"""
    import re
    url = ('https://www.baidu.com/s?wd='
           '%E5%8C%97%E4%BA%AC%E4%BB%8A%E6%97%A5%E5%B0%BE%E5%8F%B7%E9%99%90%E8%A1%8C')
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                           'AppleWebKit/537.36 (KHTML, like Gecko) '
                           'Chrome/120.0.0.0 Safari/537.36'),
            'Accept-Language': 'zh-CN,zh;q=0.9',
        })
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            html = resp.read().decode('utf-8', errors='replace')
    except Exception:
        return None

    # 提取时间段: "2026年03月30日至2026年06月28日"
    m = re.search(
        r'(\d{4})年(\d{2})月(\d{2})日[至到](\d{4})年(\d{2})月(\d{2})日',
        html
    )
    if not m:
        return None
    y1, m1, d1, y2, m2, d2 = map(int, m.groups())
    period = (datetime.date(y1, m1, d1), datetime.date(y2, m2, d2))

    # 提取 5 组限行数字
    m2 = re.search(
        r'分别为[：:]\s*'
        r'(\d)[和号](\d)[、，]\s*'
        r'(\d)[和号](\d)[、，]\s*'
        r'(\d)[和号](\d)[、，]\s*'
        r'(\d)[和号](\d)[、，]\s*'
        r'(\d)[和号](\d)',
        html
    )
    if not m2:
        return None
    g = m2.groups()
    nums = [(int(g[i]), int(g[i + 1])) for i in range(0, 10, 2)]
    # 标准化 10 → 0
    pattern = tuple((a, 0 if b in (10, 0) else b) for a, b in nums)
    return period, pattern


def _local_calc(dt: datetime.date):
    """
    本地推算。
    已知: 2026-03-30(周一)起 = Group 1 (Mon=2,7)
    验证: 2026-06-29起 = Group 0 (Mon=1,6) ← 与百度公布一致
    """
    known = datetime.date(2026, 3, 30)
    start_group = 1  # 该周一对应的 Group
    weeks = (dt - known).days // 7
    # 每 13 周轮换一组，轮换方向为 -1 (mod 5)
    g = (start_group - (weeks // 13)) % 5
    digits = CYCLE_GROUPS[(g + dt.weekday()) % 5]
    return _fmt_digits(digits)


def _fmt_digits(d):
    a, b = d
    return f"🚗 限行尾号: {a} 和 {'10' if b == 0 else str(b)}"


# ═══════════════════════════════════════════════════════════════
#  💬 飞书消息发送（消息卡片格式）
# ═══════════════════════════════════════════════════════════════

def build_card(year, month, day, weekday,
               y_s, y_b, m_s, m_b,
               d_s, d_b, h_s, h_b,
               weather_str, traffic_str):
    """构造飞书消息卡片（interactive card）。"""

    date_str = f"{year}年{month}月{day}日"
    weekday_cn = WEEKDAYS_CN[weekday]
    zodiac_idx = (year - 4) % 12
    zodiac_emoji = ['🐭', '🐮', '🐯', '🐰', '🐲', '🐍', '🐴', '🐏', '🐵', '🐔', '🐶', '🐷'][zodiac_idx]

    # 四行分隔布局
    content = [
        # ── 日期 ──
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**{date_str}　{weekday_cn}**"
            }
        },
        {"tag": "hr"},

        # ── 干支标题 ──
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**【干支】**　{zodiac_emoji} {y_s}{y_b}年 {m_s}{m_b}月 {d_s}{d_b}日 {h_s}{h_b}时"
            }
        },

        # ── 四柱上干下支 ──
        {
            "tag": "column_set",
            "flex_mode": "none",
            "background_style": "default",
            "columns": [
                {
                    "tag": "column",
                    "width": "weighted",
                    "weight": 1,
                    "vertical_align": "top",
                    "elements": [
                        {"tag": "div", "text": {"tag": "lark_md", "content": f"**年柱**\n{y_s}\n{y_b}"}}
                    ]
                },
                {
                    "tag": "column",
                    "width": "weighted",
                    "weight": 1,
                    "vertical_align": "top",
                    "elements": [
                        {"tag": "div", "text": {"tag": "lark_md", "content": f"**月柱**\n{m_s}\n{m_b}"}}
                    ]
                },
                {
                    "tag": "column",
                    "width": "weighted",
                    "weight": 1,
                    "vertical_align": "top",
                    "elements": [
                        {"tag": "div", "text": {"tag": "lark_md", "content": f"**日柱**\n{d_s}\n{d_b}"}}
                    ]
                },
                {
                    "tag": "column",
                    "width": "weighted",
                    "weight": 1,
                    "vertical_align": "top",
                    "elements": [
                        {"tag": "div", "text": {"tag": "lark_md", "content": f"**时柱**\n{h_s}\n{h_b}"}}
                    ]
                }
            ]
        },
        {"tag": "hr"},

        # ── 天气 ──
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**⛅ 北京天气**\n{weather_str}"
            }
        },
        {"tag": "hr"},

        # ── 限行 ──
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**{traffic_str}**"
            }
        },
    ]

    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {
                "tag": "plain_text",
                "content": f"☀️ 早安日报 · {y_s}{y_b}年"
            },
            "template": "blue"
        },
        "elements": content
    }

    return {"msg_type": "interactive", "card": card}


def send_to_feishu(payload: dict):
    """向飞书 Webhook 发送 POST 请求。"""
    url = os.environ.get('FEISHU_WEBHOOK_URL', FEISHU_WEBHOOK_URL)
    if 'YOUR_FEISHU_WEBHOOK_URL' in str(url):
        print("❌ 错误：请先配置 FEISHU_WEBHOOK_URL！")
        return False

    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=data,
        headers={'Content-Type': 'application/json; charset=utf-8'}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode('utf-8')
            result = json.loads(body)
            if result.get('code') == 0:
                print("✅ 飞书消息发送成功！")
                return True
            else:
                print(f"❌ 飞书返回错误: {result}")
                return False
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8')
        print(f"❌ HTTP {e.code}: {detail}")
        return False
    except Exception as e:
        print(f"❌ 发送失败: {e}")
        return False


# ═══════════════════════════════════════════════════════════════
#  🏃 主程序
# ═══════════════════════════════════════════════════════════════

def _beijing_now():
    """获取北京时间（UTC+8），确保 GitHub Actions 等 UTC 环境也能正确计算时辰。"""
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    beijing = utc_now + datetime.timedelta(hours=8)
    return beijing.replace(tzinfo=None)


def build_message(now: datetime.datetime = None):
    """构建日报消息，返回 (文本摘要, 卡片payload, 天气字符串, 限行字符串)。"""
    if now is None:
        now = _beijing_now()

    y, m, d = now.year, now.month, now.day
    weekday = now.weekday()

    # 四柱干支（使用 lunar-python）
    y_s, y_b, m_s, m_b, d_s, d_b, h_s, h_b = get_ganzhi(now)

    # 天气
    weather = fetch_weather()

    # 限行
    traffic = get_traffic_restriction(now.date())

    # 卡片
    card = build_card(y, m, d, weekday,
                      y_s, y_b, m_s, m_b, d_s, d_b, h_s, h_b,
                      weather, traffic)

    date_str = f"{y}年{m}月{d}日"
    weekday_cn = WEEKDAYS_CN[weekday]
    text_summary = (
        f"{date_str} {weekday_cn}\n"
        f"干支: {y_s}{y_b}年 {m_s}{m_b}月 {d_s}{d_b}日 {h_s}{h_b}时\n"
        f"天气: {weather.split(chr(10))[0]}\n"
        f"限行: {traffic}"
    )

    return text_summary, card, weather, traffic


def main():
    import argparse

    parser = argparse.ArgumentParser(description="飞书早安日报")
    parser.add_argument('--dry-run', action='store_true',
                        help='仅打印预览，不发送飞书')
    args = parser.parse_args()

    now = _beijing_now()

    print(f"📅 当前时间: {now.strftime('%Y-%m-%d %H:%M')}")

    summary, payload, _, _ = build_message(now)

    for line in summary.split('\n'):
        print(f"  {line}")

    if args.dry_run:
        print("\n" + "═" * 40)
        print("📋 预览（dry-run 模式，未发送）")
        print("═" * 40)
        print(summary)
        print("═" * 40)
        print("\n📇 卡片 JSON（部分）：")
        card_preview = json.dumps(payload, ensure_ascii=False, indent=2)
        if len(card_preview) > 1200:
            card_preview = card_preview[:1200] + "\n  ... (truncated)"
        print(card_preview)
        return

    send_to_feishu(payload)


if __name__ == "__main__":
    main()
