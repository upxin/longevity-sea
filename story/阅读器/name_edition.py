"""Reversible, source-anchored display names for the supplied 百年孤独 edition."""
import hashlib
import json
import re


# Preserve repeated name roots, the twins' numbering, and distinct compound names.
ALIASES = {
    '何塞·阿尔卡蒂奥·布恩迪亚': '何塞族长',
    '何塞·阿尔卡蒂奥第二': '何塞第二',
    '奥雷里亚诺·布恩迪亚上校': '奥雷上校',
    '奥雷里亚诺·布恩迪亚第二': '奥雷第二',
    '奥雷里亚诺·布恩迪亚': '奥雷·布恩迪亚',
    '奥雷里亚诺第二': '奥雷第二',
    '奥雷里亚诺·何塞': '奥雷·何塞',
    '奥雷里亚诺·巴比伦': '奥雷·巴比伦',
    '奥雷里亚诺·特里斯特': '奥雷·特里斯特',
    '奥雷里亚诺·森特诺': '奥雷·森特诺',
    '奥雷里亚诺·阿玛多': '奥雷·阿玛多',
    '奥雷里亚诺': '奥雷',
    '乌尔苏拉·伊瓜兰': '乌尔苏拉',
    '小阿玛兰妲·乌尔苏拉': '小阿玛·乌尔苏拉',
    '阿玛兰妲·乌尔苏拉': '阿玛·乌尔苏拉',
    '桑塔索菲亚·德拉·彼达': '索菲亚',
    '费尔南达·德尔·卡皮奥': '费尔南达',
    '庇拉尔·特尔内拉': '庇拉尔',
    '佩特拉·科特斯': '佩特拉',
    '梅尔基亚德斯': '梅尔基',
    '皮埃特罗·克雷斯皮': '皮埃特罗',
    '赫里内勒多·马尔克斯': '赫里内勒多',
    '阿波利纳尔·摩斯科特': '摩斯科特',
    '普鲁邓希奥·阿基拉尔': '普鲁邓希奥',
    '何塞·拉克尔·蒙卡达': '蒙卡达',
    '马乌里肖·巴比伦': '马乌·巴比伦',
    '尼卡诺尔·雷伊纳': '尼卡诺尔',
    '雷纳塔·蕾梅黛丝': '雷纳塔·蕾梅',
    '蕾梅黛丝·摩斯科特': '蕾梅·摩斯科特',
    '蕾梅黛丝': '蕾梅',
}
JOSE = '何塞·阿尔卡蒂奥'
SOURCE_HASH = '16395812866a8ef8232852dce5bdbdb351607503f78d7254b28e347e96627a53'
PATTERN = re.compile('|'.join(re.escape(name) for name in sorted(
    [*ALIASES, JOSE, '小' + JOSE], key=len, reverse=True)))


def jose_name(chapter, block, before, original):
    """Disambiguate the two men, while leaving generic naming passages generic.

    These contexts were reviewed in this edition. Later chapters include memories
    of the older man, so chapter number alone is not a valid identity rule.
    """
    if (chapter, block) in {(6, 31), (10, 2), (10, 18), (19, 5), (20, 23)}:
        return '何塞'
    if chapter < 10 or (chapter, block) in {(10, 5), (12, 2), (13, 8), (13, 23)}:
        return '小时候的大何塞' if original.startswith('小') else '大何塞'
    if (chapter, block) == (13, 0) and before.endswith('长子'):
        return '大何塞'
    return '小何塞'


def simplified_text(block):
    text = block.get('text', '')
    pieces, cursor = [], 0
    for name in block.get('names', []):
        assert text[name['start']:name['end']] == name['original']
        pieces.extend((text[cursor:name['start']], name['alias']))
        cursor = name['end']
    pieces.append(text[cursor:])
    return ''.join(pieces)


def annotate(book, folder):
    if book['title'] != '百年孤独':
        from novel_names import annotate_novel
        annotate_novel(book, folder)
        return
    # Context-sensitive rules must not silently apply to a different translation.
    source_hash = hashlib.sha256(''.join(b.get('text', '') for c in book['chapters'] for b in c['blocks']).encode()).hexdigest()
    if source_hash != SOURCE_HASH:
        raise ValueError('《百年孤独》的文字版本发生变化，需要重新核对同名人物后才能生成简名版。')
    assert len(book['chapters']) == 21
    assert book['chapters'][13]['blocks'][0]['text'].startswith('在最后惶惑的几年')
    assert '不是随他伯父的名字，而是随他祖父' in book['chapters'][6]['blocks'][31]['text']
    counts = {}
    for ci, chapter in enumerate(book['chapters']):
        for bi, block in enumerate(chapter['blocks']):
            text = block.get('text', '')
            block.pop('names', None)
            if ci == 0:
                continue  # Leave the dedication and publication information untouched.
            names = []
            for match in PATTERN.finditer(text):
                original = match.group()
                alias = (jose_name(ci, bi, text[:match.start()], original)
                         if original in {JOSE, '小' + JOSE} else ALIASES[original])
                names.append({'start': match.start(), 'end': match.end(), 'original': original, 'alias': alias})
                counts[(alias, original)] = counts.get((alias, original), 0) + 1
            if names:
                block['names'] = names
    book['nameEdition'] = True
    book['nameEditionVersion'] = 1
    records = [{'alias': alias, 'original': original, 'occurrences': count}
               for (alias, original), count in counts.items()]
    guide = {
        '说明': '简名只作用于阅读显示和简名 TXT，原文与原 PDF 保留。大、小何塞按上下文区分；泛指同名、给孩子起名的段落保留共同名称“何塞”。“奥雷”保留原作的重复命名，不擅自给每次简称补写身份。',
        '原文校验': source_hash,
        '人名': records,
    }
    (folder / '人名对照.json').write_text(json.dumps(guide, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def export_text(book, path, simple=False):
    heading = book['title'] + ('（人名简化阅读版）' if simple else '')
    lines = [heading, f"作者：{book['author']}", '']
    if simple:
        lines += ['仅简化人名，正文其他文字不改。原名和简名可在阅读器中切换；人名对照见同目录 JSON。',
                  book.get('nameEditionNote', '保留重复命名、第二等区别；何塞族长、大何塞、小何塞是辅助辨认的称呼。'), '']
    for chapter in book['chapters']:
        lines.extend([chapter['section'] + ' · ' + chapter['title'] if chapter['section'] else chapter['title'], ''])
        for block in chapter['blocks']:
            if block['type'] == 'image':
                lines.append('【原书插图】')
            else:
                lines.append(simplified_text(block) if simple else block.get('text', ''))
            lines.append('')
    path.write_text('\n'.join(lines), encoding='utf-8')
