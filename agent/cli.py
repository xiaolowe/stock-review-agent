# -*- coding: utf-8 -*-
"""Command-line entry for the read-only review tools.

Examples:
    python -m agent.cli days
    python -m agent.cli summary --date 20261216
    python -m agent.cli breadth --date 20261216
    python -m agent.cli ladder --date 20261216
    python -m agent.cli members --theme 机器人 --date 20261216
"""
import argparse
import json

from . import tools


def main():
    ap = argparse.ArgumentParser(prog='review-agent')
    sub = ap.add_subparsers(dest='cmd', required=True)

    sub.add_parser('days', help='列出快照里有数据的交易日')
    for name in ('sentiment', 'ranking', 'breadth', 'ladder', 'summary'):
        p = sub.add_parser(name)
        p.add_argument('--date', default='')
    p = sub.add_parser('members')
    p.add_argument('--theme', required=True)
    p.add_argument('--date', default='')

    args = ap.parse_args()
    if args.cmd == 'days':
        out = {'days': tools.available_days()}
    elif args.cmd == 'members':
        out = tools.members(args.theme, args.date)
    else:
        out = getattr(tools, args.cmd)(args.date)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
