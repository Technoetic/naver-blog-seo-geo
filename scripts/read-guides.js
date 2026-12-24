// check_guides.py runs this with Aside CLI and puts "const pages = {key: url};" from docs/guides.json in front.
// Only fingerprints of the public articles leave the tabs.
const guides = {};
// All tabs load at once: one after the other could pass the 120 s limit of a call.
await Promise.all(Object.entries(pages).map(async ([name, url]) => {
  let tab;
  try {
    tab = await openTab(url);
    guides[name] = await tab.evaluate(async target => {
      const expected = new URL(target);
      const match = expected.pathname.match(/contents\/(\d+)$/);
      // Help page: the panel of this article only. Blog post: current editor, or the older one (a cited post is from 2016).
      const selector = match ? '#help-panel-' + match[1] + ' .se-main-container'
        : '.se-main-container, .se_component_wrap.sect_dsc';
      let previous;
      for (let i = 0; i < 25; i++) {
        await new Promise(resolve => setTimeout(resolve, 350));
        if (location.origin !== expected.origin || location.pathname !== expected.pathname) continue;
        const body = document.querySelector(selector);
        const text = body?.textContent.normalize('NFC').replace(/[\s\u200b\ufeff]+/g, '');
        if (!text || text.length < 200) continue;
        if (previous === text) {
          const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
          return { chars: text.length, sha256: Array.from(new Uint8Array(hash),
            byte => byte.toString(16).padStart(2, '0')).join('') };
        }
        previous = text;
      }
      return null;
    }, url);
  } catch {
    guides[name] = null;
  } finally {
    if (tab) await closeTab(tab).catch(() => {});
  }
}));
console.log(JSON.stringify({guides}));
