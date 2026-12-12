// Run with Aside CLI. Only fingerprints of the three public articles leave the tab.
const pages = {
  writing: 'https://m.blog.naver.com/naver_search/224296857688',
  exposure: 'https://help.naver.com/service/23038/contents/14624?lang=ko',
  citation: 'https://help.naver.com/service/30056/contents/25217?lang=ko',
};
const guides = {};
for (const [name, url] of Object.entries(pages)) {
  let tab;
  try {
    tab = await openTab(url);
    guides[name] = await tab.evaluate(async target => {
      const expected = new URL(target);
      const match = expected.pathname.match(/contents\/(\d+)$/);
      const selector = match ? '#help-panel-' + match[1] + ' .se-main-container' : '.se-main-container';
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
}
console.log(JSON.stringify({guides}));
