(() => {
  if (window.__atpRecorderInstalled) return;
  window.__atpRecorderInstalled = true;
  const quote = (value) => String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"');

  function isDynamicId(id) {
    if (!id || typeof id !== 'string') return true;
    if (/^el-(?:id|tooltip|popper)-/i.test(id)) return true;
    if (/^(?:rc[_-]|ant-|_|:r[0-9a-z]+:)/i.test(id)) return true;
    if (/^[0-9a-f]{8}-[0-9a-f]{4}/i.test(id) || /^[a-z]+[-_][0-9]{4,}/i.test(id)) return true;
    return false;
  }

  function selectorFor(element) {
    if (!(element instanceof Element)) return '';
    const tag = element.tagName.toLowerCase();

    for (const attr of ['data-testid', 'data-test-id']) {
      const testId = element.getAttribute(attr);
      if (testId) return `[${attr}="${quote(testId)}"]`;
    }

    if (element.id && !isDynamicId(element.id)) return `#${CSS.escape(element.id)}`;

    const name = element.getAttribute('name');
    if (name) return `${tag}[name="${quote(name)}"]`;

    const placeholder = element.getAttribute('placeholder');
    if (placeholder) return `${tag}[placeholder="${quote(placeholder)}"]`;

    const autocomplete = element.getAttribute('autocomplete');
    if (autocomplete && autocomplete !== 'off') return `${tag}[autocomplete="${quote(autocomplete)}"]`;

    const ariaLabel = element.getAttribute('aria-label');
    if (ariaLabel) return `${tag}[aria-label="${quote(ariaLabel)}"]`;

    if (tag === 'button' && element.className && typeof element.className === 'string') {
      const cls = element.className.split(/\s+/);
      if (cls.includes('submit-btn')) return 'button.submit-btn';
    }

    const type = element.getAttribute('type');
    if (tag === 'input' && type && ['submit', 'button', 'checkbox', 'radio'].includes(type)) {
      return `${tag}[type="${quote(type)}"]`;
    }
    const parts = [];
    let node = element;
    while (node && node !== document.body && parts.length < 6) {
      let part = node.tagName.toLowerCase();
      const parent = node.parentElement;
      if (parent) {
        const siblings = Array.from(parent.children).filter((item) => item.tagName === node.tagName);
        if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
      }
      parts.unshift(part);
      node = parent;
    }
    return parts.join(' > ');
  }

  function targetFor(event) {
    const raw = event.target;
    if (!(raw instanceof Element)) return null;
    return raw.closest('input, textarea, select, button, a, [role="button"], [contenteditable="true"]') || raw;
  }

  function send(payload) {
    if (typeof window.atpRecordEvent === 'function') {
      window.atpRecordEvent(payload).catch(() => {});
    }
  }
  function handleInputTarget(target) {
    if (!target) return;
    if (
      !(target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target.isContentEditable)
    ) return;
    const isPassword = target instanceof HTMLInputElement && target.type === 'password';
    const val = isPassword ? '' : (target.isContentEditable ? target.textContent || '' : target.value);
    const selector = selectorFor(target);
    if (selector) {
      send({
        type: 'input',
        selector,
        value: val,
        is_password: isPassword,
        sensitive: isPassword,
      });
    }
  }

  // 当用户点击登录按钮或提交表单前，预先扫描表单内带有非空值的输入项（捕获浏览器自动填充）
  document.addEventListener('click', (event) => {
    const target = targetFor(event);
    if (target && (target.tagName.toLowerCase() === 'button' || target.getAttribute('type') === 'submit' || target.getAttribute('role') === 'button')) {
      const form = target.closest('form');
      if (form) {
        const inputs = form.querySelectorAll('input, textarea');
        inputs.forEach((inp) => {
          if (inp.value) {
            handleInputTarget(inp);
          }
        });
      }
    }
    const selector = target ? selectorFor(target) : '';
    if (selector) send({ type: 'click', selector });
  }, true);

  document.addEventListener('input', (event) => {
    handleInputTarget(targetFor(event));
  }, true);

  document.addEventListener('paste', (event) => {
    setTimeout(() => {
      handleInputTarget(targetFor(event));
    }, 20);
  }, true);

  document.addEventListener('change', (event) => {
    const target = targetFor(event);
    if (target instanceof HTMLSelectElement) {
      send({ type: 'select', selector: selectorFor(target), value: target.value });
    } else {
      handleInputTarget(target);
    }
  }, true);
  document.addEventListener('keydown', (event) => {
    const key = event.key;
    if (!['Enter', 'Tab', 'Escape'].includes(key)) return;
    const target = targetFor(event);
    send({ type: 'press', selector: target ? selectorFor(target) : '', key });
  }, true);
})();
