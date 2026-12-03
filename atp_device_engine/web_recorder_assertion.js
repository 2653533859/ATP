(() => {
  const isVisible = (el) => {
    if (!(el instanceof Element)) return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) return false;
    const rect = el.getBoundingClientRect();
    return rect.width >= 4 && rect.height >= 4;
  };
  const isUnique = (selector) => {
    if (!selector) return false;
    try {
      const matches = document.querySelectorAll(selector);
      return matches.length === 1 && isVisible(matches[0]);
    } catch {
      return false;
    }
  };
  const quote = (value) => String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"');
  const isDynamicId = (id) => !id || /^(?:el-(?:id|tooltip|popper)-|rc[_-]|ant-|_|:r[0-9a-z]+:)/i.test(id);
  const buildUniqueSelector = (el) => {
    if (!(el instanceof Element)) return '';
    for (const attr of ['data-testid', 'data-test-id']) {
      const testId = el.getAttribute(attr);
      if (testId) {
        const s = `[${attr}="${quote(testId)}"]`;
        if (isUnique(s)) return s;
      }
    }
    if (el.id && !isDynamicId(el.id)) {
      const s = `#${CSS.escape(el.id)}`;
      if (isUnique(s)) return s;
    }
    return '';
  };
  const cleanText = (el) => {
    if (!el) return '';
    const raw = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
    return raw.length >= 2 && raw.length <= 48 && /\p{L}/u.test(raw) ? raw : '';
  };
  let anchorSelector = '';
  for (const el of document.querySelectorAll('[data-testid], [data-test-id], main h1, h1, h2, [role="heading"], main, form')) {
    if (!isVisible(el)) continue;
    const sel = buildUniqueSelector(el);
    if (sel) {
      anchorSelector = sel;
      break;
    }
  }
  let anchorText = '';
  for (const el of document.querySelectorAll('h1, h2, [role="heading"], [role="alert"], button, a')) {
    if (!isVisible(el)) continue;
    const txt = cleanText(el);
    if (txt) {
      anchorText = txt;
      break;
    }
  }
  return { url: window.location.href, anchorSelector, anchorText };
})();
