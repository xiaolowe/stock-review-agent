# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
"""把内置关键词表导出成 题材关键词表.md，方便人工对照。

改完 theme_rank_v1.THEMES / NOISE_TAGS / _THEME_ADDITIONS 之后跑一次：
    python3 gen_theme_doc.py
"""
import theme_rank_v1 as T

OUT = '题材关键词表.md'


def main():
    total = sum(len(k) for _, k in T.THEMES)
    lines = [f'# 题材关键词表（共 {len(T.THEMES)} 组 / {total} 个关键词）', '',
             '> 自动生成，请勿手改：改 `theme_rank_v1.py` 后跑 '
             '`python3 gen_theme_doc.py`', '',
             '> 2026-12-18：重新加入「海南自贸区」单列题材'
             '（海南自贸区/自贸港/封关）；泛「自贸、一带一路」仍作噪音。', '']

    for i, (name, kws) in enumerate(T.THEMES, 1):
        lines += [f'## {i}. {name}（{len(kws)} 个关键词）', '',
                  '、'.join(kws), '']

    lines += [f'## 噪音标签（{len(T.NOISE_TAGS)} 个，不参与归类）', '',
              '、'.join(T.NOISE_TAGS), '']

    if T._THEME_ADDITIONS:
        lines += ['## 2026-11-18 本批新增', '']
        for name, kws in T._THEME_ADDITIONS.items():
            lines.append(f'- {name}：{"、".join(kws)}')
        lines += ['', f'- 噪音词：{"、".join(T._NOISE_ADDITIONS)}', '']

    learned = T.load_learned()
    synonyms = T.load_synonyms()
    lines += [f'## 自动学到的题材（{len(learned)} 个，审阅重点）', '']
    if learned:
        for name, kws in sorted(learned.items()):
            lines.append(f'- {name}：{"、".join(kws)}')
    else:
        lines.append('（无）')
    lines += ['', f'## 自动归并的同义词（{len(synonyms)} 条，审阅重点）', '']
    if synonyms:
        for tag, name in sorted(synonyms.items()):
            lines.append(f'- {tag} → {name}')
    else:
        lines.append('（无）')
    lines.append('')

    with open(OUT, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print(f'已写入 {OUT}：{len(T.THEMES)} 组 / {total} 个关键词 / '
          f'{len(T.NOISE_TAGS)} 个噪音词')


if __name__ == '__main__':
    main()
