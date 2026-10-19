"""Import the supplied Marquez collection without changing its PDF source.

The four unnumbered novels use the section breaks in this edition's layout.
They are labelled as sections in the reader, not invented chapter titles.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re


def extract_pages(path):
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError('导入 PDF 需要 pdfplumber：python3 -m pip install pdfplumber') from exc
    # This PDF contains optional, absent font bounding boxes; character boxes work.
    logger = logging.getLogger('pdfminer')
    previous_level = logger.level
    logger.setLevel(logging.ERROR)
    pages = []
    try:
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) != 1477:
                raise ValueError('这份 PDF 与已核对的 1477 页马尔克斯全集不同，请先核对目录。')
            for index, page in enumerate(pdf.pages):
                lines = []
                for line in page.extract_text_lines():
                    lines.append({key: line[key] for key in ('text', 'x0', 'x1', 'top', 'bottom')} |
                                 {'size': max((c['size'] for c in line['chars']), default=0)})
                pages.append({'number': index + 1, 'lines': lines})
                page.close()
                if (index + 1) % 200 == 0:
                    print(f'PDF：已提取 {index + 1} / 1477 页', flush=True)
    finally:
        logger.setLevel(previous_level)
    return pages


def page_blocks(pages):
    """Rejoin wrapped lines and cross-page paragraphs using the printed indents."""
    blocks = []
    current = None
    previous = None
    for page in pages:
        for line in page['lines']:
            text = line['text'].strip()
            if not text:
                continue
            heading = line['size'] >= 24
            new_note = bool(re.match(r'^(?:\[\d+\]|[①-⑳])', text))
            same_page = previous and previous['page'] == page['number']
            gap = line['top'] - previous['bottom'] if same_page else 0
            starts_paragraph = line['x0'] > 95 or gap > 16
            if current is None or heading or current['type'] == 'heading' or starts_paragraph or new_note:
                current = {'type': 'heading' if heading else 'note' if new_note else 'p', 'text': text}
                blocks.append(current)
            else:
                # Keep word boundaries in Latin text, but join Chinese line wraps.
                separator = ' ' if re.search(r'[A-Za-z0-9]$', current['text']) and re.match(r'[A-Za-z0-9]', text) else ''
                current['text'] += separator + text
            previous = line | {'page': page['number']}
    return blocks


def read_marquez(path, make_chapter, story_root, pages=None):
    if path.stem != '马尔克斯长篇小说全集':
        raise ValueError('当前 PDF 导入适配《马尔克斯长篇小说全集》，其他 PDF 需要先核对目录。')
    pages = pages if pages is not None else extract_pages(path)
    # Inclusive PDF page numbers, checked against the source's outline and layout.
    specs = [
        ('迷宫中的将军', 3, 216, [14, 39, 62, 86, 111, 137, 161, 186], 213, '伺候他最久的仆人'),
        ('族长的秋天', 217, 410, [222, 252, 281, 309, 338, 373], None, '周末，一些兀鹫'),
        ('爱情和其他魔鬼', 411, 571, [421, 449, 477, 506, 540], None, '一'),
        ('恶时辰', 572, 782, [579, 600, 623, 644, 661, 684, 707, 727, 746, 764], None, '恶时辰'),
        ('霍乱时期的爱情', 783, 1173, [790, 845, 902, 968, 1035, 1094], None, '不可避免，苦杏仁'),
        ('百年孤独', 1174, 1477, [1176, 1189, 1203, 1219, 1235, 1253, 1266, 1281, 1296, 1311,
                                   1327, 1342, 1357, 1373, 1390, 1405, 1418, 1433, 1448, 1464], None, '一'),
    ]
    numerals = '一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四 十五 十六 十七 十八 十九 二十'.split()
    books = []
    for title, first, last, starts, afterword, opening in specs:
        if not pages[starts[0] - 1]['lines'][0]['text'].startswith(opening):
            raise ValueError(f'《{title}》的正文位置与已核对的版本不符。')
        book = {'id': 'novel-' + hashlib.sha256(title.encode('utf-8')).hexdigest()[:12],
                'series': '马尔克斯长篇小说全集', 'title': title, 'author': '加西亚·马尔克斯',
                'source': os.path.relpath(path, story_root), 'start': 1, 'chapters': []}

        def append(label, start, end, section):
            blocks = page_blocks(pages[start - 1:end])
            if not blocks:
                raise ValueError(f'PDF 第 {start}–{end} 页没有可读文字。')
            item = make_chapter(label, blocks, f'pdf:{start}-{end}', section)
            item['pageStart'], item['pageEnd'] = start, end
            book['chapters'].append(item)

        front_end = 417 if title == '爱情和其他魔鬼' else starts[0] - 1
        append('扉页、版权与题记', first, front_end, '卷首')
        if title == '爱情和其他魔鬼':
            append('卷首文字', 418, 420, '卷首')
        for index, start in enumerate(starts):
            end = starts[index + 1] - 1 if index + 1 < len(starts) else (afterword - 1 if afterword else last)
            label = numerals[index] if title in {'爱情和其他魔鬼', '百年孤独'} else f'第 {index + 1} 节'
            append(label, start, end, '正文')
        if afterword:
            append('致谢', afterword, last, '附页')
        # No source text may vanish during line joining or section splitting.
        source_text = ''.join(line['text'] for page in pages[first - 1:last] for line in page['lines'])
        extracted_text = ''.join((c['title'] if pages[c['pageStart'] - 1]['lines'] and
                                 pages[c['pageStart'] - 1]['lines'][0]['text'] == c['title'] else '') +
                                 ''.join(b.get('text', '') for b in c['blocks']) for c in book['chapters'])
        normalize = lambda value: re.sub(r'\s+', '', value)
        if normalize(source_text) != normalize(extracted_text):
            raise ValueError(f'《{title}》提取内容与 PDF 文字不一致。')
        if '\ufffd' in extracted_text:
            raise ValueError(f'《{title}》提取文字含缺字占位符。')
        books.append(book)
    return books
