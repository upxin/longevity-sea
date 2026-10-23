(() => {
  'use strict';
  const library = window.STORY_LIBRARY || [];
  const $ = id => document.getElementById(id);
  const content = $('content');
  const sidebar = $('sidebar');
  const mobile = window.matchMedia('(max-width: 760px)');
  const bookLoads = new Map();
  const chapterLoads = new Map();
  const chapterCache = new Map();
  let activeBook = null;
  let chapterIndex = 0;
  let requestNumber = 0;
  let tocBook = null;
  let loading = false;
  let positionReady = false;
  let saveTimer = null;
  let saveIdle = null;
  let pendingResume = null;
  const progressPrefix = 'shujian:reading:v2:';
  const legacyPrefix = 'shujian:reading:v1:';
  const memoryProgress = new Map();
  const scrollSpeeds = [5, 10, 15, 20, 25, 30, 40, 55, 75, 100];
  const pageIntervals = [90, 75, 60, 50, 40, 30, 25, 20, 15, 10];
  let readingMode = 'page';
  let pageTimer = null;
  let pageStartedAt = 0;
  let scrollSpeed = 3;
  let autoScrolling = false;
  let scrollFrame = null;
  let scrollTimestamp = null;
  let scrollPosition = 0;
  let scrollSaveTimestamp = null;

  // Let the reader restore its own paragraph position instead of racing the browser.
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';

  function storageUnavailable() {
    $('save-status').textContent = '进度暂未保存';
    $('save-status').title = '浏览器未允许保存本地数据，关闭页面后可能无法继续上次的位置。';
  }

  function readSaved(key) {
    try {
      const raw = localStorage.getItem(progressPrefix + key);
      return raw ? JSON.parse(raw) : memoryProgress.get(key);
    } catch {
      storageUnavailable();
      return memoryProgress.get(key);
    }
  }

  function writeSaved(key, value) {
    memoryProgress.set(key, value);
    try {
      localStorage.setItem(progressPrefix + key, JSON.stringify(value));
      return true;
    } catch {
      storageUnavailable();
      return false;
    }
  }

  function bookName(book) {
    return book.title.normalize('NFKC').replace(/\s+/g, ' ').trim();
  }

  function bookKey(book) {
    return 'book:' + encodeURIComponent(bookName(book));
  }

  function readLegacy(key) {
    try {
      const raw = localStorage.getItem(legacyPrefix + key);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }

  function removeLegacy(key) {
    try { localStorage.removeItem(legacyPrefix + key); } catch { /* Keep the old record if unavailable. */ }
  }

  function migrateProgress() {
    for (const book of library) {
      if (readSaved(bookKey(book))) continue;
      const old = readLegacy(book.id);
      if (!old || !Number.isInteger(old.chapter) || !book.chapters[old.chapter]) continue;
      const migrated = {...old, bookTitle: book.title, chapterTitle: chapterLabel(book.chapters[old.chapter])};
      if (writeSaved(bookKey(book), migrated)) removeLegacy(book.id);
    }
    if (!readSaved('last-book')) {
      const oldId = readLegacy('last-book');
      const book = library.find(book => book.id === oldId);
      if (book && writeSaved('last-book', bookName(book))) removeLegacy('last-book');
    }
  }

  function savedPosition(book) {
    const saved = readSaved(bookKey(book));
    if (!saved || typeof saved !== 'object') return null;
    // A book's position in the shelf and a chapter's index can both change.
    if (typeof saved.chapterTitle === 'string') {
      const matches = book.chapters.map((chapter, index) => ({chapter, index}))
        .filter(entry => chapterLabel(entry.chapter) === saved.chapterTitle);
      if (matches.length === 1) return {...saved, chapter: matches[0].index};
      if (!matches.length) return null;
    }
    if (!Number.isInteger(saved.chapter) || saved.chapter < 0 || saved.chapter >= book.chapters.length) return null;
    return saved;
  }

  function saveProgress() {
    if (!activeBook || loading || !positionReady) return;
    const blocks = content.children;
    let anchor = -1;
    if (scrollY > 0) {
      // Blocks follow document order. Find the visible paragraph without
      // measuring every paragraph above it on each progress save.
      let low = 0, high = blocks.length;
      while (low < high) {
        const middle = Math.floor((low + high) / 2);
        if (blocks[middle].getBoundingClientRect().bottom > 32) high = middle;
        else low = middle + 1;
      }
      if (low < blocks.length) anchor = low;
    }
    const rect = anchor >= 0 ? blocks[anchor].getBoundingClientRect() : null;
    writeSaved(bookKey(activeBook), {
      bookTitle: activeBook.title,
      chapterTitle: chapterLabel(activeBook.chapters[chapterIndex]),
      chapter: chapterIndex,
      scrollY: Math.max(0, scrollY),
      anchor,
      offset: rect ? Math.max(0, Math.min(1, (32 - rect.top) / Math.max(1, rect.height))) : 0,
    });
    const name = bookName(activeBook);
    const seriesKey = 'series:' + encodeURIComponent(activeBook.series);
    if (memoryProgress.get('last-book') !== name) writeSaved('last-book', name);
    if (memoryProgress.get(seriesKey) !== name) writeSaved(seriesKey, name);
  }

  function flushProgress() {
    clearTimeout(saveTimer);
    saveTimer = null;
    if (saveIdle !== null) {
      window.cancelIdleCallback(saveIdle);
      saveIdle = null;
    }
    saveProgress();
  }

  function scheduleProgressSave() {
    if (saveIdle !== null || saveTimer !== null) return;
    // Storage writes are synchronous. Keep them out of the animation callback.
    if (window.requestIdleCallback && window.cancelIdleCallback) {
      saveIdle = window.requestIdleCallback(() => {
        saveIdle = null;
        saveProgress();
      }, {timeout: 1500});
    } else {
      saveTimer = setTimeout(() => {
        saveTimer = null;
        saveProgress();
      }, 0);
    }
  }

  function setScrollSpeed(value, persist = false) {
    const level = Number(value);
    scrollSpeed = Number.isInteger(level) && level >= 1 && level <= scrollSpeeds.length ? level : 3;
    $('scroll-speed').value = String(scrollSpeed);
    $('scroll-speed').setAttribute('aria-valuetext', `${scrollSpeed} 档，共 10 档`);
    $('scroll-speed-value').textContent = `${scrollSpeed} 档`;
    updateAutoControls();
    if (autoScrolling && readingMode === 'page') scheduleNextScreen(false);
    if (persist) writeSaved('auto-scroll-speed', scrollSpeed);
  }

  function updateAutoControls() {
    if (!$('auto-scroll')) return;
    const label = readingMode === 'page' ? '翻屏' : '滚动';
    $('auto-scroll').textContent = autoScrolling ? `Ⅱ 暂停${label}` : `▶ 自动${label}`;
    $('auto-scroll').setAttribute('aria-pressed', String(autoScrolling));
    $('auto-scroll').title = '空格暂停 / 继续；到章末自动暂停';
    $('auto-reading-note').textContent = readingMode === 'page'
      ? `文字保持静止，每 ${pageIntervals[scrollSpeed - 1]} 秒翻一屏`
      : '文字持续向上滚动';
  }

  function setReadingMode(value, persist = false) {
    stopAutoScroll();
    readingMode = value === 'scroll' ? 'scroll' : 'page';
    $('reading-mode').value = readingMode;
    updateAutoControls();
    if (persist) writeSaved('auto-reading-mode', readingMode);
  }

  function scheduleNextScreen(reset = true) {
    clearTimeout(pageTimer);
    if (reset) pageStartedAt = performance.now();
    const remaining = Math.max(0, pageIntervals[scrollSpeed - 1] * 1000 - (performance.now() - pageStartedAt));
    pageTimer = setTimeout(advanceScreen, remaining);
  }

  function advanceScreen() {
    pageTimer = null;
    if (!autoScrolling || readingMode !== 'page') return;
    if (loading || !positionReady || document.hidden || sidebar.classList.contains('open')) {
      stopAutoScroll();
      return;
    }
    const limit = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    const controlHeight = document.querySelector('.bottom-bar').getBoundingClientRect().height;
    const lineHeight = parseFloat(window.getComputedStyle(content).lineHeight) || 40;
    const visibleHeight = Math.max(1, window.innerHeight - controlHeight - 32);
    // Retain up to two lines of context; do not animate the transition.
    const overlap = Math.min(lineHeight * 2, visibleHeight / 3);
    scrollPosition = Math.min(limit, Math.max(0, window.scrollY) + visibleHeight - overlap);
    window.scrollTo({top: scrollPosition, left: window.scrollX, behavior: 'instant'});
    scheduleProgressSave();
    if (scrollPosition >= limit) stopAutoScroll();
    else scheduleNextScreen();
  }

  function stopAutoScroll() {
    if (scrollFrame !== null) cancelAnimationFrame(scrollFrame);
    clearTimeout(pageTimer);
    pageTimer = null;
    scrollFrame = null;
    scrollTimestamp = null;
    const wasScrolling = autoScrolling;
    autoScrolling = false;
    updateAutoControls();
    if (wasScrolling) flushProgress();
  }

  function advanceAutoScroll(timestamp) {
    scrollFrame = null;
    if (!autoScrolling || readingMode !== 'scroll') return;
    if (loading || !positionReady || document.hidden || sidebar.classList.contains('open')) {
      stopAutoScroll();
      return;
    }
    const limit = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    // Keep fractional pixels: rounding every frame would stall at low speeds.
    const elapsed = scrollTimestamp === null ? 0 : Math.min(100, Math.max(0, timestamp - scrollTimestamp));
    scrollTimestamp = timestamp;
    scrollPosition = Math.min(limit, scrollPosition + scrollSpeeds[scrollSpeed - 1] * elapsed / 1000);
    window.scrollTo({top: scrollPosition, left: window.scrollX, behavior: 'instant'});
    // Continuous scrolling never reaches the ordinary scroll debounce.
    if (scrollSaveTimestamp === null || timestamp - scrollSaveTimestamp >= 2000) {
      scheduleProgressSave();
      scrollSaveTimestamp = timestamp;
    }
    if (scrollPosition >= limit) stopAutoScroll();
    else scrollFrame = requestAnimationFrame(advanceAutoScroll);
  }

  function toggleAutoScroll() {
    if (!$('auto-scroll')) return;
    if (autoScrolling) { stopAutoScroll(); return; }
    if (loading || !positionReady || document.hidden || sidebar.classList.contains('open')) return;
    if (window.scrollY >= document.documentElement.scrollHeight - window.innerHeight) return;
    autoScrolling = true;
    scrollPosition = Math.max(0, window.scrollY);
    scrollTimestamp = null;
    scrollSaveTimestamp = null;
    updateAutoControls();
    if (readingMode === 'page') scheduleNextScreen();
    else scrollFrame = requestAnimationFrame(advanceAutoScroll);
  }

  async function restorePosition(saved, token) {
    if (!saved || saved.chapter !== chapterIndex) return;
    const blocks = [...content.children];
    const anchor = Number.isInteger(saved.anchor) && saved.anchor >= 0 ? blocks[saved.anchor] : null;
    // Load illustrations above the saved paragraph before measuring its position.
    if (anchor) {
      const images = blocks.slice(0, saved.anchor + 1).filter(block => block.tagName === 'IMG');
      for (const image of images) image.loading = 'eager';
      if (images.length) await Promise.allSettled(images.map(image => image.decode()));
    }
    await new Promise(resolve => requestAnimationFrame(resolve));
    if (token !== requestNumber) return;
    const fallback = Number.isFinite(saved.scrollY) ? Math.max(0, saved.scrollY) : 0;
    const offset = Number.isFinite(saved.offset) ? Math.max(0, Math.min(1, saved.offset)) : 0;
    const rect = anchor?.getBoundingClientRect();
    window.scrollTo(0, rect ? Math.max(0, scrollY + rect.top + offset * rect.height - 32) : fallback);
  }

  function setMenu(open) {
    if (open) stopAutoScroll();
    sidebar.classList.toggle('open', open);
    $('scrim').hidden = !open;
    $('open-menu').setAttribute('aria-expanded', String(open));
    document.body.classList.toggle('menu-open', open);
    sidebar.inert = mobile.matches && !open;
    if (open) {
      (sidebar.querySelector('[aria-current="page"]') || $('book')).focus();
    }
  }

  function syncLayout() {
    setMenu(false);
  }

  function loadBook(id) {
    if (window.STORY_BOOKS?.[id]) return Promise.resolve(window.STORY_BOOKS[id]);
    if (bookLoads.has(id)) return bookLoads.get(id);
    const promise = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = `books/${id}.js`;
      const timer = setTimeout(() => fail(), 15000);
      const fail = () => {
        clearTimeout(timer);
        bookLoads.delete(id);
        script.remove();
        reject(new Error('无法打开这本书，请确认 books 文件夹与阅读页放在一起。'));
      };
      script.onerror = fail;
      script.onload = () => {
        clearTimeout(timer);
        if (window.STORY_BOOKS?.[id]) resolve(window.STORY_BOOKS[id]);
        else fail();
      };
      document.head.append(script);
    });
    bookLoads.set(id, promise);
    return promise;
  }

  function loadChapter(book, index) {
    const file = book.chapters[index].dataFile;
    if (!file) return loadBook(book.id).then(data => data.chapters[index]);
    const key = `${book.id}/${index + 1}`;
    if (chapterCache.has(key)) {
      const chapter = chapterCache.get(key);
      chapterCache.delete(key);
      chapterCache.set(key, chapter);
      return Promise.resolve(chapter);
    }
    if (chapterLoads.has(key)) return chapterLoads.get(key);
    const promise = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = file;
      const cleanup = () => {
        clearTimeout(timer);
        chapterLoads.delete(key);
        script.remove();
        script.onload = script.onerror = null;
      };
      const fail = () => {
        cleanup();
        if (window.STORY_CHAPTERS) delete window.STORY_CHAPTERS[key];
        reject(new Error('章节加载失败，请检查网络后重试。'));
      };
      const timer = setTimeout(fail, 15000);
      script.onerror = fail;
      script.onload = () => {
        const chapter = window.STORY_CHAPTERS?.[key];
        if (!chapter || !Array.isArray(chapter.blocks)) { fail(); return; }
        cleanup();
        delete window.STORY_CHAPTERS[key];
        chapterCache.set(key, chapter);
        // A static deployment loads only the requested chapter and keeps a
        // small recent cache, even after reading hundreds of chapters.
        while (chapterCache.size > 8) chapterCache.delete(chapterCache.keys().next().value);
        resolve(chapter);
      };
      document.head.append(script);
    });
    chapterLoads.set(key, promise);
    return promise;
  }

  function chapterLabel(chapter) {
    return chapter.section ? `${chapter.section} · ${chapter.title}` : chapter.title;
  }

  function nameMode(book) {
    return readSaved('name-mode:' + encodeURIComponent(bookName(book))) === 'original' ? 'original' : 'simple';
  }

  function renderNamedText(element, block, simple) {
    if (!simple || !block.names?.length) {
      element.textContent = block.text;
      return;
    }
    // Annotation positions are Unicode code points, not JavaScript UTF-16 units.
    const characters = Array.from(block.text);
    let cursor = 0;
    for (const name of block.names) {
      element.append(document.createTextNode(characters.slice(cursor, name.start).join('')));
      const label = document.createElement('abbr');
      label.className = 'simplified-name';
      label.title = name.original;
      label.textContent = name.alias;
      element.append(label);
      cursor = name.end;
    }
    element.append(document.createTextNode(characters.slice(cursor).join('')));
  }

  function updateNameGuide(chapter) {
    const names = new Map();
    for (const block of chapter.blocks) {
      for (const name of block.names || []) names.set(name.alias + '\u0000' + name.original, name);
    }
    const fragment = document.createDocumentFragment();
    for (const name of names.values()) {
      const alias = document.createElement('dt');
      const original = document.createElement('dd');
      alias.textContent = name.alias;
      original.textContent = name.original;
      fragment.append(alias, original);
    }
    $('name-list').replaceChildren(fragment);
    $('name-guide').hidden = names.size === 0;
  }

  function renderToc(book) {
    if (tocBook === book.id) return;
    tocBook = book.id;
    $('chapter-search').value = '';
    $('search-empty').hidden = true;
    $('section-select').replaceChildren(new Option('跳转分部', ''));
    const sections = new Set();
    const fragment = document.createDocumentFragment();
    let section = '';
    book.chapters.forEach((chapter, index) => {
      if (chapter.section && chapter.section !== section) {
        section = chapter.section;
        if (!sections.has(section)) {
          sections.add(section);
          $('section-select').append(new Option(section, String(index)));
        }
        const heading = document.createElement('h3');
        heading.className = 'toc-group';
        heading.textContent = section;
        fragment.append(heading);
      }
      const button = document.createElement('button');
      button.dataset.chapter = index;
      button.dataset.search = `${index + 1} ${chapterLabel(chapter)}`.toLocaleLowerCase();
      button.title = chapterLabel(chapter);
      const number = document.createElement('span');
      number.className = 'number';
      number.textContent = String(index + 1).padStart(2, '0');
      const title = document.createElement('span');
      title.textContent = chapter.title;
      button.append(number, title);
      button.addEventListener('click', () => navigate(book.id, index));
      fragment.append(button);
    });
    $('toc').replaceChildren(fragment);
    $('chapter-total').textContent = `${book.chapters.length} 章 / 节`;
    $('section-select').hidden = sections.size === 0;
  }

  function filterChapters() {
    const query = $('chapter-search').value.trim().toLocaleLowerCase();
    let matches = 0;
    let group = null;
    for (const item of $('toc').children) {
      if (item.tagName === 'H3') {
        group = item;
        group.hidden = true;
      } else {
        item.hidden = !!query && !item.dataset.search.includes(query);
        if (!item.hidden) {
          matches++;
          if (group) group.hidden = false;
        }
      }
    }
    $('search-empty').hidden = matches > 0;
  }

  function updateNavigation() {
    const count = activeBook?.chapters.length || 0;
    if ($('auto-scroll')) $('auto-scroll').disabled = loading || !positionReady;
    for (const id of ['prev', 'bottom-prev']) $(id).disabled = loading || chapterIndex <= 0;
    for (const id of ['next', 'bottom-next']) $(id).disabled = loading || chapterIndex >= count - 1;
    $('prev-title').textContent = chapterIndex > 0 ? chapterLabel(activeBook.chapters[chapterIndex - 1]) : '已是本书开篇';
    $('next-title').textContent = chapterIndex < count - 1 ? chapterLabel(activeBook.chapters[chapterIndex + 1]) : '已读至本书末尾';
    $('page-position').textContent = `${chapterIndex + 1} / ${count}`;
  }

  async function showChapter(id, index, resume = false) {
    stopAutoScroll();
    const book = library.find(b => b.id === id) || library[0];
    if (!book) {
      $('chapter-title').textContent = '还没有可读的书籍';
      $('status').textContent = '请先生成书籍目录。';
      $('status').hidden = false;
      return;
    }
    flushProgress();
    positionReady = false;
    const saved = resume ? savedPosition(book) : null;
    const token = ++requestNumber;
    activeBook = book;
    chapterIndex = Number.isInteger(index) ? Math.max(0, Math.min(index, book.chapters.length - 1)) : (book.start || 0);
    const chapter = book.chapters[chapterIndex];
    $('book').value = book.id;
    $('book-title').textContent = book.title;
    const format = book.sourceKind === 'extracted' ? '原书文本' : book.source.endsWith('.pdf') ? 'PDF 分节' : book.source.endsWith('.epub') ? '原书目录' : 'TXT 分章';
    $('book-meta').textContent = `${book.author} 著 · ${format}${book.sourceTitle ? ` · 原书译名《${book.sourceTitle}》` : ''}`;
    $('chapter-kicker').textContent = chapter.section || book.title;
    $('chapter-title').textContent = chapter.section && /^[一二三四五六七八九十百]+$/.test(chapter.title) ? `第${chapter.title}节` : chapter.title;
    $('chapter-count').textContent = `${chapterIndex + 1} / ${book.chapters.length}`;
    $('word-count').textContent = `约 ${chapter.characters.toLocaleString('zh-CN')} 字`;
    $('name-tools').hidden = !book.nameEdition;
    $('name-mode').value = nameMode(book);
    $('name-note').textContent = (book.nameEditionNote || '保留重名与称谓的联系；大、小何塞按上下文区分。') + ' 只列本章出现的人名。';
    $('name-list').replaceChildren();
    $('source').textContent = `原文件：${book.source}`;
    if (chapter.pageStart) {
      const original = document.createElement('a');
      original.href = `../${encodeURI(book.source)}#page=${chapter.pageStart}`;
      original.target = '_blank';
      original.rel = 'noopener';
      original.textContent = `查看原 PDF，第 ${chapter.pageStart}–${chapter.pageEnd} 页`;
      $('source').append(document.createElement('br'), original);
    }
    document.title = `${chapterLabel(chapter)} — ${book.title} · 书间`;
    renderToc(book);
    // A selected chapter should always remain reachable in the table of contents.
    $('chapter-search').value = '';
    filterChapters();
    const sectionStart = book.chapters.findIndex(item => item.section && item.section === chapter.section);
    $('section-select').value = sectionStart >= 0 ? String(sectionStart) : '';
    $('toc').querySelectorAll('button').forEach(button => {
      if (Number(button.dataset.chapter) === chapterIndex) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    loading = true;
    document.body.classList.add('loading');
    content.setAttribute('aria-busy', 'true');
    content.replaceChildren();
    $('status').hidden = false;
    $('status').textContent = '正在打开章节…';
    setMenu(false);
    updateNavigation();
    window.scrollTo(0, 0);
    try {
      const data = await loadChapter(book, chapterIndex);
      if (token !== requestNumber) return;
      if (book.nameEdition) updateNameGuide(data);
      const fragment = document.createDocumentFragment();
      for (const block of data.blocks) {
        const element = document.createElement(block.type === 'image' ? 'img' : block.type === 'heading' ? 'h2' : 'p');
        if (block.type === 'image') {
          element.src = block.src;
          element.alt = block.alt;
          element.loading = 'lazy';
        } else {
          renderNamedText(element, block, book.nameEdition && nameMode(book) === 'simple');
          if (block.type === 'note') element.className = 'source-note';
        }
        fragment.append(element);
      }
      content.replaceChildren(fragment);
      $('status').hidden = true;
      $('reading').focus({preventScroll: true});
      const current = $('toc').querySelector('[aria-current="page"]');
      if (current) $('toc').scrollTop = Math.max(0, current.offsetTop - $('toc').offsetTop - 110);
      await restorePosition(saved, token);
      if (token !== requestNumber) return;
      positionReady = true;
    } catch (error) {
      if (token !== requestNumber) return;
      $('status').textContent = error.message;
      const retry = document.createElement('button');
      retry.textContent = '重新打开';
      retry.onclick = () => showChapter(book.id, chapterIndex, resume);
      $('status').append(retry);
    } finally {
      if (token === requestNumber) {
        loading = false;
        document.body.classList.remove('loading');
        content.removeAttribute('aria-busy');
        updateNavigation();
        saveProgress();
      }
    }
  }

  function navigate(id, index, resume = false) {
    stopAutoScroll();
    const hash = `#${id}/${index + 1}`;
    if (location.hash === hash) showChapter(id, index, resume);
    else {
      pendingResume = resume;
      location.hash = hash;
    }
  }

  function readRoute() {
    const match = location.hash.match(/^#([a-z0-9-]+)\/(\d+)$/);
    const resume = pendingResume ?? true;
    pendingResume = null;
    if (match && library.some(book => book.id === match[1])) {
      showChapter(match[1], Number(match[2]) - 1, resume);
    } else {
      const lastBook = readSaved('last-book');
      const requestedBook = new URLSearchParams(location.search).get('book');
      const requestedSeries = new URLSearchParams(location.search).get('series');
      const seriesBooks = library.filter(book => book.series === requestedSeries);
      const seriesLastBook = readSaved('series:' + encodeURIComponent(requestedSeries || ''));
      const book = library.find(book => book.id === requestedBook || book.title === requestedBook)
        || seriesBooks.find(book => bookName(book) === (seriesLastBook || lastBook)) || seriesBooks[0]
        || library.find(book => bookName(book) === lastBook) || library[0];
      const saved = book && savedPosition(book);
      showChapter(book?.id, saved?.chapter ?? book?.start ?? 0, true);
    }
  }

  function turnPage(direction) {
    if (!activeBook || loading) return;
    const next = chapterIndex + direction;
    if (next >= 0 && next < activeBook.chapters.length) navigate(activeBook.id, next);
  }

  const groups = new Map();
  for (const book of library) {
    if (!groups.has(book.series)) {
      const group = document.createElement('optgroup');
      group.label = book.series;
      groups.set(book.series, group);
      $('book').append(group);
    }
    const option = document.createElement('option');
    option.value = book.id;
    option.textContent = book.title;
    groups.get(book.series).append(option);
  }
  $('library-count').textContent = `${library.length} 册藏书`;
  if ($('auto-scroll')) {
    setScrollSpeed(readSaved('auto-scroll-speed'));
    setReadingMode(readSaved('auto-reading-mode'));
    $('auto-scroll').addEventListener('click', toggleAutoScroll);
    $('reading-mode').addEventListener('change', () => {
      setReadingMode($('reading-mode').value, true);
      $('reading').focus({preventScroll: true});
    });
    $('scroll-speed').addEventListener('input', () => setScrollSpeed($('scroll-speed').value, true));
  }
  window.addEventListener('wheel', stopAutoScroll, {passive: true});
  document.addEventListener('pointerdown', event => {
    if (!event.target.closest('.auto-scroll-controls')) stopAutoScroll();
  }, {passive: true});
  $('name-mode').addEventListener('change', () => {
    if (!activeBook?.nameEdition || loading) return;
    flushProgress();
    writeSaved('name-mode:' + encodeURIComponent(bookName(activeBook)), $('name-mode').value);
    showChapter(activeBook.id, chapterIndex, true);
  });
  $('chapter-search').addEventListener('input', filterChapters);
  $('section-select').addEventListener('change', () => {
    if (activeBook && $('section-select').value !== '') navigate(activeBook.id, Number($('section-select').value));
  });
  document.querySelector('.skip').onclick = event => {
    event.preventDefault();
    $('reading').focus();
    $('reading').scrollIntoView();
  };
  $('book').addEventListener('change', () => {
    const book = library.find(b => b.id === $('book').value);
    const saved = savedPosition(book);
    navigate(book.id, saved?.chapter ?? book.start ?? 0, true);
  });
  for (const id of ['prev', 'bottom-prev']) $(id).onclick = () => turnPage(-1);
  for (const id of ['next', 'bottom-next']) $(id).onclick = () => turnPage(1);
  $('open-menu').onclick = () => setMenu(true);
  $('close-menu').onclick = $('scrim').onclick = () => { setMenu(false); $('open-menu').focus(); };
  $('current-chapter').onclick = () => {
    if (mobile.matches) setMenu(true);
    $('chapter-search').value = '';
    filterChapters();
    const current = $('toc').querySelector('[aria-current="page"]');
    current?.focus();
  };
  document.addEventListener('keydown', event => {
    const typing = event.target.isContentEditable || event.target.matches('textarea, select, input:not([type="range"])');
    if ($('auto-scroll') && event.key === ' ' && !typing && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey &&
        (autoScrolling || !event.target.closest('button, a') || event.target.id === 'auto-scroll')) {
      event.preventDefault();
      if (!event.repeat) toggleAutoScroll();
      return;
    }
    if (event.key === 'Escape' || (!event.target.closest('.auto-scroll-controls') &&
        ['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key))) stopAutoScroll();
    if (event.key === 'Escape' && sidebar.classList.contains('open')) {
      setMenu(false); $('open-menu').focus(); return;
    }
    if (event.key === 'Tab' && mobile.matches && sidebar.classList.contains('open')) {
      const targets = [...sidebar.querySelectorAll('button, select, input')].filter(element => !element.hidden && element.getClientRects().length);
      const first = targets[0], last = targets.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || sidebar.classList.contains('open') || typing) return;
    if ($('auto-scroll') && (event.key === 'ArrowLeft' || event.key === 'ArrowRight')) {
      event.preventDefault();
      const direction = event.key === 'ArrowLeft' ? -1 : 1;
      const nextSpeed = Math.max(1, Math.min(scrollSpeeds.length, scrollSpeed + direction));
      if (nextSpeed !== scrollSpeed) setScrollSpeed(nextSpeed, true);
    }
  });
  window.addEventListener('hashchange', readRoute);
  window.addEventListener('scroll', () => {
    // Pause on wheel / pointer / keyboard input, not small discrepancies in
    // asynchronously reported scroll positions. Automatic frames save on a timer.
    if (autoScrolling) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = null;
      scheduleProgressSave();
    }, 200);
  }, {passive: true});
  window.addEventListener('pagehide', () => { stopAutoScroll(); flushProgress(); });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') { stopAutoScroll(); flushProgress(); }
  });
  mobile.addEventListener('change', syncLayout);
  syncLayout();
  migrateProgress();
  readRoute();
})();
