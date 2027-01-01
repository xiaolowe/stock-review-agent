# -*- coding: utf-8 -*-
"""判断今天是不是 A 股交易日：工作日 + 行情时间戳是今天。

launchd / cron 只能按「周一到周五」唤醒，法定节假日也会跑。
工作日休市时腾讯行情的时间戳仍停在上一交易日，用它区分节假日。
网络失败时回退为「工作日即交易日」，宁可多跑一次也不漏跑。

退出码：0 交易日，1 休市。
用法:
    python3 fetch/is_trading_day.py [--date YYYYMMDD]
"""
import argparse
import datetime
import sys


def probe_symbol():
    """取一个活跃票当探针：竞价结束后时间戳应更新为当天。"""
    return 'sz000001'


def latest_trade_date():
    import ssl
    import urllib.request
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ctx = ssl.create_default_context()
    req = urllib.request.Request('https://qt.gtimg.cn/q=' + probe_symbol(),
                                 headers={'User-Agent': 'Mozilla/5.0'})
    raw = urllib.request.urlopen(req, timeout=6, context=ctx).read()
    raw = raw.decode('gbk', 'replace')
    p = raw.split('="', 1)[1].rstrip('";\r\n').split('~')
    ts = p[30][:8] if len(p) > 30 else ''
    return ts if len(ts) == 8 and ts.isdigit() else ''


def is_trading_day(day=None):
    day = day or datetime.date.today().strftime('%Y%m%d')
    try:
        d = datetime.datetime.strptime(day, '%Y%m%d').date()
    except ValueError:
        return False
    if d.weekday() >= 5:
        return False
    try:
        latest = latest_trade_date()
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f'[is_trading_day] 行情检查失败({e})，按工作日处理\n')
        return True
    return latest == day


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default='')
    args = ap.parse_args()
    day = args.date or datetime.date.today().strftime('%Y%m%d')
    ok = is_trading_day(day)
    print(f"{day} {'交易日' if ok else '休市'}")
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
