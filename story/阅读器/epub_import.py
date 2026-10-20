"""Import the supplied Don edition and the standalone Never Let Me Go EPUB.

No text is fetched. The anthology splitter copies the selected XHTML unchanged.
"""
import copy
import hashlib
import posixpath
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

OPF = 'http://www.idpf.org/2007/opf'
DC = 'http://purl.org/dc/elements/1.1/'
NCX = 'http://www.daisy.org/z3986/2005/ncx/'


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        self.links.extend(value for key, value in attrs
                          if key in {'src', 'href'} and value)


def local_reference(source, href):
    url = urlsplit(href)
    if url.scheme or url.netloc or not url.path:
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(url.path)))


def split_never_let_me_go(collection, destination):
    """Extract the final novel, including its front matter, notes and assets."""
    with ZipFile(collection) as archive:
        package = ET.fromstring(archive.read('OEBPS/content.opf'))
        manifest = package.find(f'{{{OPF}}}manifest')
        spine = package.find(f'{{{OPF}}}spine')
        entries = {item.get('id'): item for item in manifest}
        paths = {key: local_reference('OEBPS/content.opf', item.get('href'))
                 for key, item in entries.items()}
        documents = [paths[item.get('idref')] for item in spine]
        ncx = ET.fromstring(archive.read('OEBPS/toc.ncx'))
        nav = ncx.find(f'{{{NCX}}}navMap')
        novel = next(node for node in nav
                     if node.find(f'{{{NCX}}}navLabel/{{{NCX}}}text').text == '莫失莫忘')
        first = local_reference('OEBPS/toc.ncx', novel.find(f'{{{NCX}}}content').get('src'))
        selected = documents[documents.index(first):]
        if selected != [f'OEBPS/text{i:05}.html' for i in range(169, 202)]:
            raise ValueError('合集版本已变化，需重新核对《莫失莫忘》的边界。')
        included = set(selected)
        pending = list(selected)
        while pending:
            source = pending.pop()
            refs = []
            if source.endswith(('.html', '.xhtml')):
                parser = References()
                parser.feed(archive.read(source).decode('utf-8-sig'))
                refs = parser.links
            elif source.endswith('.css'):
                text = archive.read(source).decode('utf-8-sig')
                refs = re.findall(r'url\(\s*[\'"]?([^\'")\s]+)', text)
                refs += re.findall(r'@import\s+[\'"]([^\'"]+)', text)
            for href in refs:
                resource = local_reference(source, href)
                if resource is None or resource in included:
                    continue
                if resource in documents:
                    raise ValueError(f'单本中存在指向其他小说的链接：{resource}')
                archive.getinfo(resource)
                included.add(resource)
                pending.append(resource)

        # Retain source manifest IDs, so font, image and stylesheet links resolve.
        uid = 'urn:sha256:' + hashlib.sha256(
            b''.join(archive.read(p) for p in selected)).hexdigest()
        output = ET.Element('package', {'xmlns': OPF, 'version': '2.0', 'unique-identifier': 'bookid'})
        meta = ET.SubElement(output, 'metadata', {'xmlns:dc': DC})
        ET.SubElement(meta, 'dc:identifier', {'id': 'bookid'}).text = uid
        ET.SubElement(meta, 'dc:title').text = '莫失莫忘（别让我走）'
        ET.SubElement(meta, 'dc:creator').text = '石黑一雄'
        ET.SubElement(meta, 'dc:language').text = 'zh-CN'
        out_manifest = ET.SubElement(output, 'manifest')
        ncx_id = next(key for key, item in entries.items()
                      if item.get('media-type') == 'application/x-dtbncx+xml')
        for key, item in entries.items():
            if paths[key] in included or key == ncx_id:
                ET.SubElement(out_manifest, 'item', dict(item.attrib))
        cover_id = next(key for key in entries if paths[key] == 'OEBPS/Image00029.jpg')
        ET.SubElement(meta, 'meta', {'name': 'cover', 'content': cover_id})
        out_spine = ET.SubElement(output, 'spine', {'toc': ncx_id})
        for item in spine:
            if paths[item.get('idref')] in included:
                ET.SubElement(out_spine, 'itemref', dict(item.attrib))
        for node in list(nav):
            nav.remove(node)
        nav.append(copy.deepcopy(novel))
        ncx.find(f'{{{NCX}}}docTitle/{{{NCX}}}text').text = '莫失莫忘（别让我走）'
        for node in ncx.findall(f'{{{NCX}}}head/{{{NCX}}}meta'):
            if node.get('name') == 'dtb:uid':
                node.set('content', uid)
        for i, node in enumerate(nav.iter(f'{{{NCX}}}navPoint'), 1):
            node.set('id', f'nav-{i}')
            node.set('playOrder', str(i))
        destination.parent.mkdir(exist_ok=True)
        temporary = destination.with_suffix('.epub.tmp')
        with ZipFile(temporary, 'w', compression=ZIP_DEFLATED) as out:
            out.writestr('mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
            out.writestr('META-INF/container.xml', archive.read('META-INF/container.xml'))
            out.writestr('OEBPS/content.opf', ET.tostring(output, encoding='utf-8', xml_declaration=True))
            out.writestr('OEBPS/toc.ncx', ET.tostring(ncx, encoding='utf-8', xml_declaration=True))
            for source in sorted(included):
                out.writestr(source, archive.read(source))
        temporary.replace(destination)


def read_epub_novels(path, make_chapter, story, page_parser):
    if path.stem == '静静的顿河':
        return [read_don(path, make_chapter, story, page_parser)]
    if path.stem == '别让我走':
        return [read_never(path, make_chapter, story, page_parser)]
    raise ValueError(f'尚未核对这份 EPUB 的章节结构：{path.name}')


def book_info(title, author, path, story):
    return {'id': 'novel-' + hashlib.sha256(title.encode()).hexdigest()[:12],
            'series': author, 'title': title, 'author': author,
            'source': str(path.relative_to(story)), 'start': 1, 'chapters': []}


DON_FOOTERS = {'资料收集于网上，版权归原作者所有', '本书由“无间盗”免费制作',
               '【苏联】肖洛霍夫', '静静的顿河'}
DON_HEADING = re.compile(r'^(?:(第[一二三四五六七八九十百]+卷)\s+)?(第[一二三四五六七八九十百]+章)$')


def read_don(path, make_chapter, story, page_parser):
    with ZipFile(path) as archive:
        page = page_parser()
        page.feed(archive.read('OEBPS/text00000.html').decode('utf-8-sig'))
        page.flush()
    blocks = page.blocks
    tail = next(i for i in range(len(blocks) - 1, -1, -1) if blocks[i].get('text') == '目录')
    markers = []
    for i, block in enumerate(blocks[:tail]):
        text = block.get('text', '')
        match = DON_HEADING.fullmatch(text)
        if match and (i == 0 or blocks[i - 1].get('text') != text):
            markers.append((i, match.group(1), match.group(2)))
    counts = []
    for _, volume, _ in markers:
        if volume:
            counts.append(0)
        counts[-1] += 1
    if counts != [23, 21, 24, 21, 31, 65, 29, 18]:
        raise ValueError(f'《静静的顿河》章节边界需要重新核对：{counts}')
    book = book_info('静静的顿河', '肖洛霍夫', path, story)
    clean = lambda rows: [b for b in rows if b.get('text') not in DON_FOOTERS]
    book['chapters'].append(make_chapter('新版说明与顿河悲歌', clean(blocks[:markers[0][0]]),
                                         'OEBPS/text00000.html', '卷首'))
    section = ''
    for n, (start, volume, title) in enumerate(markers):
        section = volume or section
        end = markers[n + 1][0] if n + 1 < len(markers) else tail
        rows = clean(blocks[start:end])
        heading = blocks[start]['text']
        while rows and rows[0].get('text') == heading:
            rows.pop(0)
        book['chapters'].append(make_chapter(title, rows, f'OEBPS/text00000.html:block:{start}', section))
    book['chapters'].append(make_chapter('原书目录', clean(blocks[tail:]), 'OEBPS/text00000.html', '附页'))
    book['chapters'].append(make_chapter('原书制作信息',
        [{'type': 'p', 'text': t} for t in ('资料收集于网上，版权归原作者所有', '本书由“无间盗”免费制作')],
        'OEBPS/text00000.html', '附页'))
    return book


def read_never(path, make_chapter, story, page_parser):
    book = book_info('别让我走', '石黑一雄', path, story)
    book['sourceTitle'] = '莫失莫忘'
    book['editionNote'] = '本文件采用《莫失莫忘》译名，张坤译；书架按《别让我走》收录。'
    front, section = [], ''
    with ZipFile(path) as archive:
        package = ET.fromstring(archive.read('OEBPS/content.opf'))
        manifest = {x.get('id'): x.get('href') for x in package.find(f'{{{OPF}}}manifest')}
        docs = [local_reference('OEBPS/content.opf', manifest[x.get('idref')])
                for x in package.find(f'{{{OPF}}}spine')]
        for source in docs:
            page = page_parser()
            page.feed(archive.read(source).decode('utf-8-sig'))
            page.flush()
            for block in page.blocks:
                if block['type'] == 'image':
                    resource = local_reference(source, block['src'])
                    blob = archive.read(resource)
                    filename = hashlib.sha256(blob).hexdigest()[:20] + Path(resource).suffix.lower()
                    folder = story / book['title'] / '插图'
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / filename).write_bytes(blob)
                    block['src'] = f"../{book['title']}/插图/{filename}"
            title = page.blocks[0].get('text', '') if page.blocks else ''
            if re.fullmatch(r'第[一二三]部', title) and len(page.blocks) == 1:
                section = title
            elif re.fullmatch(r'第[一二三四五六七八九十]+章', title) or title == '译后记':
                if not book['chapters']:
                    book['chapters'].append(make_chapter('封面与书籍信息', front, docs[0], '卷首'))
                book['chapters'].append(make_chapter(title, page.blocks, source,
                                                     '附页' if title == '译后记' else section))
            else:
                front.extend(page.blocks)
    if len(book['chapters']) != 25:
        raise ValueError('《别让我走》应含 23 章、卷首及译后记，请核对版本。')
    return book
