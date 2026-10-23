#!/usr/bin/env python3
"""Export the supplied 诡秘之主 as a self-contained, static reading site."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
TITLE = '诡秘之主'


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE.parent / TITLE / 'h5')
    args = parser.parse_args()
    output = args.output.resolve()
    catalog = json.loads((HERE / 'catalog.json').read_text(encoding='utf-8'))
    metadata = next(book for book in catalog if book['title'] == TITLE)
    source = (HERE / 'books' / (metadata['id'] + '.js')).read_text(encoding='utf-8')
    book = json.loads(source.split(' = ', 2)[2].rstrip(';\n'))
    if any(block['type'] == 'image' for chapter in book['chapters'] for block in chapter['blocks']):
        raise ValueError('这份版本新增了插图，需要先核对图片资源再导出。')
    output.mkdir(parents=True, exist_ok=True)
    (output / 'chapters').mkdir(exist_ok=True)
    generated = []

    def asset(stem, suffix, text):
        content = text.encode('utf-8')
        filename = f'{stem}.{hashlib.sha256(content).hexdigest()[:12]}.{suffix}'
        (output / filename).write_bytes(content)
        generated.append(filename)
        return filename

    metadata['chapters'] = []
    for i, chapter in enumerate(book['chapters'], 1):
        key = f"{book['id']}/{i}"
        payload = ('window.STORY_CHAPTERS = window.STORY_CHAPTERS || {};\n'
                   f'window.STORY_CHAPTERS[{encode(key)}] = {encode(chapter)};\n')
        filename = asset(f'chapters/{i:04}', 'js', payload)
        info = {k: v for k, v in chapter.items() if k not in {'blocks', 'source'}}
        metadata['chapters'].append({**info, 'dataFile': filename})
    library_file = asset('library', 'js', 'window.STORY_LIBRARY = ' + encode([metadata]) + ';\n')
    reader_file = asset('reader', 'js', (HERE / 'reader.js').read_text(encoding='utf-8'))
    css = (HERE / 'reader.css').read_text(encoding='utf-8')
    css += '\n.book-picker label,.book-picker #book,.reading-foot{display:none}\n'
    css += 'main{padding-bottom:140px}\n@media(max-width:760px){main{padding-bottom:120px}}\n'
    css_file = asset('reader', 'css', css)
    html = (HERE / 'index.html').read_text(encoding='utf-8')
    html = html.replace('<title>书间 · 小说阅读</title>', '<title>诡秘之主 · 阅读</title>')
    html = html.replace('本地小说阅读：选择书籍，按目录翻阅章节。', '诡秘之主：按章阅读，自动记住阅读位置。')
    html = html.replace('<span>书间<small>本地书架</small></span>', '<span>诡秘之主<small>章节阅读</small></span>')
    html, controls_removed = re.subn(r'      <div class="auto-scroll-controls">.*?</div>\n', '', html, count=1, flags=re.S)
    if controls_removed != 1:
        raise ValueError('阅读器控制区结构已改变，请核对 H5 精简布局。')
    html = html.replace('<span class="keyboard-hint">← 减速<span> / </span>加速 →</span>', '')
    html = html.replace('<small>章节 / 小节</small>', '<small>目录</small>')
    html = html.replace('href="reader.css"', f'href="{css_file}"')
    html = html.replace('src="library.js"', f'src="{library_file}"')
    html = html.replace('src="reader.js"', f'src="{reader_file}"')
    (output / 'index.html').write_text(html, encoding='utf-8')
    generated.append('index.html')
    instructions = f'''诡秘之主 H5 静态阅读器

部署
1. 将这个 h5 文件夹整体上传到静态服务器，保留 chapters 子目录。
2. 若放在站点的 h5 子目录，访问 https://你的域名/h5/ 或 /h5/index.html。
3. 也可以把 h5 里面的全部文件放到站点根目录，直接访问域名。
4. 不需要 Node.js、Python、数据库或后端接口；无需路由重写。
5. 请使用 UTF-8，按常规 HTML / JavaScript / CSS 类型提供文件。

内容与功能
仅包含《诡秘之主》，共 {len(book['chapters'])} 个章节及附页目录项。
正文按章加载，最近 8 章保存在运行内存里，不会在打开时下载整本书。
支持目录搜索、分部跳转和手机目录，阅读时手动上下滑动正文。
底部仅保留上一章、目录和下一章，不显示自动阅读和调速控件。
原名文字及章节顺序沿用当前本地版本，未重写小说内容。

阅读进度
进度和设置保存在访问者的浏览器本地，没有账号，也不会上传。
同一浏览器、同一网站地址可以续读。换域名、换浏览器、换设备，或从本地
文件改为线上网址，旧记录不会自动同步。清除浏览器数据也会清除进度。
未缓存的章节需要联网加载；本包没有注册离线 Service Worker。

更新
文件名带内容校验标识。更新时上传新资源和章节，再替换 index.html。
建议服务器对 index.html 使用 Cache-Control: no-cache；其余带标识的
JS / CSS 文件可以长期缓存。支持 gzip 或 Brotli 的服务器可开启文本压缩。
此文件夹已包含运行所需资源，不需要上传外层的小说原稿或共用阅读器。
'''
    (output / '部署说明.txt').write_text(instructions, encoding='utf-8')
    generated.append('部署说明.txt')
    # Archive only this build's files, excluding any old assets left by a rebuild.
    archive_path = output.parent / (TITLE + '-h5.zip')
    with ZipFile(archive_path, 'w', compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for filename in generated:
            archive.write(output / filename, 'h5/' + filename)
    print(f'Folder: {output}')
    print(f'Archive: {archive_path}')
    print(f'Chapters: {len(book["chapters"])}; runtime resources: {len(generated)} files')
    print(f'Archive size: {archive_path.stat().st_size / 1024 / 1024:.2f} MiB')


if __name__ == '__main__':
    main()
