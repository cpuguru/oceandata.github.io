/* Keep every format and command readable without scripting. */
(() => {
  'use strict';

  const formats = document.getElementById('formats');
  const tabs = Array.from(formats.querySelectorAll('button'));
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute('aria-controls')));

  function activate(index, moveFocus) {
    tabs.forEach((tab, i) => {
      const active = i === index;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      panels[i].hidden = !active;
    });
    if (moveFocus) tabs[index].focus();
  }

  formats.setAttribute('role', 'tablist');
  tabs.forEach((tab, index) => {
    tab.setAttribute('role', 'tab');
    panels[index].setAttribute('role', 'tabpanel');
    panels[index].setAttribute('aria-labelledby', tab.id);
    tab.addEventListener('click', () => activate(index, false));
    tab.addEventListener('keydown', event => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      let next;
      switch (event.key) {
        case 'ArrowRight': next = (index + 1) % tabs.length; break;
        case 'ArrowLeft': next = (index + tabs.length - 1) % tabs.length; break;
        case 'Home': next = 0; break;
        case 'End': next = tabs.length - 1; break;
        default: return;
      }
      event.preventDefault();
      activate(next, true);
    });
  });
  activate(0, false);
  formats.hidden = false;

  function selectText(code) {
    const selection = window.getSelection();
    if (!selection) return false;
    const range = document.createRange();
    range.selectNodeContents(code);
    selection.removeAllRanges();
    selection.addRange(range);
    return selection.toString() === code.textContent;
  }

  document.querySelectorAll('[data-copy]').forEach(button => {
    const code = document.getElementById(button.dataset.copy);
    const feedback = button.closest('.snippet').querySelector('.feedback');
    button.addEventListener('click', async () => {
      feedback.textContent = '';
      try {
        await navigator.clipboard.writeText(code.textContent);
        feedback.textContent = 'Copied to clipboard.';
      } catch {
        // Local file previews and browser permissions can limit clipboard access.
        feedback.textContent = selectText(code)
          ? 'Text selected. Press Ctrl+C or Command+C, or use the Copy menu.'
          : 'Clipboard unavailable. Select the text above and copy it manually.';
      }
    });
    button.hidden = false;
  });
})();
