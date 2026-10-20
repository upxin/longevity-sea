"""Reviewed literal display aliases for these two supplied translations.

Shared surnames and ambiguous nicknames are deliberately not identity rules.
"""
import hashlib
import json
import re


DON = {
    '葛利高里·潘苔莱耶维奇·麦列霍夫': '葛利',
    '葛利高里·潘苔莱耶维奇': '葛利',
    '葛利高里·潘苔莱维奇': '葛利',
    '葛利高里·潘苦莱耶维奇': '葛利',
    '葛利高里·潘苦莱维奇': '葛利',
    '葛利高里·潘苔莱耶夫': '葛利',
    '葛利高里·麦列霍夫': '葛利',
    '葛利高里': '葛利',
    '阿克西妮亚·阿司塔霍娃': '阿克西',
    '阿克西妮亚': '阿克西',
    '杜妮亚什卡·麦列霍娃': '杜妮亚',
    '杜妮亚什卡': '杜妮亚',
    '瓦西丽萨·伊莉妮奇娜': '伊莉妮',
    '伊莉妮奇娜': '伊莉妮',
    '彼得罗·潘苔莱耶维奇': '彼得罗',
    '彼得罗·潘苔莱维奇': '彼得罗',
    '彼得罗·潘苔莱耶夫': '彼得罗',
    '彼得罗·麦列霍夫': '彼得罗',
    '司捷潘·阿司塔霍夫': '司捷潘',
    '阿司塔霍夫·司捷潘': '司捷潘',
    '米吉卡·科尔舒诺夫': '米吉卡',
    '科尔舒诺夫·米吉卡': '米吉卡',
    '米伦·格里戈里耶维奇': '米伦',
    '米伦·格里戈甲耶维奇': '米伦',
    '米伦·格平戈里耶维奇': '米伦',
    '米哈伊尔·科舍沃伊': '科舍沃伊',
    '科舍沃伊·米哈伊尔': '科舍沃伊',
    '谢尔盖·普拉托诺维奇·莫霍夫': '莫霍夫',
    '谢尔盖·普拉托诺维奇': '莫霍夫',
    '谢尔盖·吉拉托诺维奇': '莫霍夫',
    '科特利亚罗夫伊万·阿列克谢耶维奇': '科特利',
    '伊万·阿列克谢耶维奇': '科特利',
    '伊万·阿列是谢耶维奇': '科特利',
    '科特利亚罗夫': '科特利',
    '约瑟夫·达维多维奇·施托克曼': '施托克曼',
    '奥西普·达维多维奇': '施托克曼',
    '叶梅利扬·康斯坦丁诺维奇·阿捷平': '阿捷平',
    '叶梅利扬·康斯坦丁诺维奇': '阿捷平',
    '普罗霍尔·济科夫': '普罗霍尔',
    '叶甫盖尼·利斯特尼茨基': '叶甫盖尼',
    '叶甫盖尼·尼古拉耶维奇': '叶甫盖尼',
    '赫里斯托尼亚': '赫里斯托',
}
# Source spelling variants were checked in context; do not generalize with a
# wildcard over father names, which could join unrelated people.
DON.update({name: '潘苔莱' for name in (
    '潘苔莱·普罗珂菲耶维奇', '潘苔莱·普罗河菲耶维奇',
    '潘苦菜·普罗珂菲耶维奇', '潘苦莱·普罗珂菲耶维奇',
    '潘苔莱·普罗阿菲耶维奇', '潘苔莱·普罗珂非耶维奇',
    '潘苦菜·普罗河菲耶维奇', '潘苔莱·普罗贝菲耶维奇',
    '潘苔莱·普罗可菲耶维奇', '潘苦莱·普罗河菲耶维奇',
    '潘苔莱·普罗柯耶维奇', '潘苔莱·普罗柯菲耶维奇',
    '潘苔莱·普罗列非耶维奇', '潘苦莱·普罗珂非耶维奇',
    '潘苔莱·普罗坷菲耶维奇', '潘苔菜·普罗珂菲耶维奇',
    '潘苔莱·普罗马菲耶维奇', '潘苔莱·普罗月菲耶维奇',
)})

RULES = {
    '静静的顿河': {
        'hash': '42ca85f59c16a78a5dae47a9d360f2a91c0e9fcfae5241cf7b527466c91ecc70',
        'aliases': DON,
        'note': '长名使用统一简称，如葛利、阿克西、潘苔莱。原有的小名和共用姓氏仍保留，不据此强行合并人物；卷首和附页保持原名。',
    },
    '别让我走': {
        'hash': '9d7ef96a697c15d97ac7f5b7d36bf0985204031cc99af80a3ada793b1efe52d4',
        'aliases': {'玛丽—克劳德': '玛丽', '朱迪·布里奇沃特': '朱迪'},
        'note': '凯西·H、露丝、汤米等短名保持原样，只缩短少数复合姓名。“夫人”等称呼沿用原文，不提前揭示身份。',
    },
}


def annotate_novel(book, folder):
    rules = RULES.get(book['title'])
    if not rules:
        return
    source_hash = hashlib.sha256(''.join(b.get('text', '') for c in book['chapters']
                                      for b in c['blocks']).encode()).hexdigest()
    if source_hash != rules['hash']:
        raise ValueError(f"《{book['title']}》的文字版本已变化，需要重新核对人名。")
    pattern = re.compile('|'.join(map(re.escape, sorted(rules['aliases'], key=len, reverse=True))))
    counts = {}
    for chapter in book['chapters']:
        for block in chapter['blocks']:
            block.pop('names', None)
            if chapter['section'] in {'卷首', '附页'}:
                continue
            text = block.get('text', '')
            names = []
            for match in pattern.finditer(text):
                # An unknown compound name must remain whole, e.g. a shared
                # surname preceded by another person's given name.
                if ((match.start() and text[match.start() - 1] in '·•')
                        or (match.end() < len(text) and text[match.end()] in '·•')):
                    continue
                original = match.group()
                alias = rules['aliases'][original]
                names.append({'start': match.start(), 'end': match.end(),
                              'original': original, 'alias': alias})
                counts[(alias, original)] = counts.get((alias, original), 0) + 1
            if names:
                block['names'] = names
    book.update(nameEdition=True, nameEditionVersion=1, nameEditionNote=rules['note'])
    guide = {'说明': rules['note'] + ' 简名只影响阅读显示和简名 TXT；原文及 EPUB 保留。',
             '原文校验': source_hash,
             '人名': [{'alias': alias, 'original': original, 'occurrences': count}
                      for (alias, original), count in counts.items()]}
    (folder / '人名对照.json').write_text(
        json.dumps(guide, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
