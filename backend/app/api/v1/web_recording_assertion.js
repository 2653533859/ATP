(() => {
  const isVisible = (el) => {
    if (!(el instanceof Element)) return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) {
      return false;
    }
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
  const isDynamicId = (id) => {
    if (!id || typeof id !== 'string') return true;
    if (/^el-(?:id|tooltip|popper)-/i.test(id)) return true;
    if (/^(?:rc[_-]|ant-|_|:r[0-9a-z]+:)/i.test(id)) return true;
    if (/^[0-9a-f]{8}-[0-9a-f]{4}/i.test(id) || /^[a-z]+[-_][0-9]{4,}/i.test(id)) return true;
    return false;
  };

  const buildUniqueSelector = (el) => {
    if (!(el instanceof Element)) return '';
    const tag = el.tagName.toLowerCase();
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
    const ariaLabel = el.getAttribute('aria-label');
    if (ariaLabel) {
      const s = `${tag}[aria-label="${quote(ariaLabel)}"]`;
      if (isUnique(s)) return s;
    }
    const parts = [];
    let node = el;
    while (node && node !== document.body && parts.length < 5) {
      let part = node.tagName.toLowerCase();
      if (node.id && !isDynamicId(node.id)) {
        parts.unshift(`#${CSS.escape(node.id)}`);
        const candidate = parts.join(' > ');
        if (isUnique(candidate)) return candidate;
      } else {
        const parent = node.parentElement;
        if (parent) {
          const siblings = Array.from(parent.children).filter((item) => item.tagName === node.tagName);
          if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
        }
        parts.unshift(part);
        const candidate = parts.join(' > ');
        if (isUnique(candidate)) return candidate;
      }
      node = node.parentElement;
    }
    const full = parts.join(' > ');
    return isUnique(full) ? full : '';
  };

  const cleanText = (el) => {
    if (!el) return '';
    const raw = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
    if (raw.length < 2 || raw.length > 48) return '';
    if (!/\p{L}/u.test(raw)) return '';
    return raw;
  };

  const anchorCandidates = Array.from(
    document.querySelectorAll(
      '[data-testid], [data-test-id], main h1, [role="main"] h1, h1, main h2, [role="main"] h2, h2, [role="heading"], [role="alert"], main, form'
    )
  );
  let anchorSelector = '';
  for (const el of anchorCandidates) {
    if (!isVisible(el)) continue;
    const sel = buildUniqueSelector(el);
    if (sel) {
      anchorSelector = sel;
      break;
    }
  }

  const textCandidates = Array.from(
    document.querySelectorAll(
      'main h1, [role="main"] h1, main h2, [role="main"] h2, main h3, [role="heading"], h1, h2, [role="alert"], .ant-message-notice, .el-message, h3'
    )
  );
  let anchorText = '';
  for (const el of textCandidates) {
    if (!isVisible(el)) continue;
    const txt = cleanText(el);
    if (txt) {
      anchorText = txt;
      break;
    }
  }

  return {
    url: window.location.href || '',
    anchorSelector,
    anchorText,
  };
})()
