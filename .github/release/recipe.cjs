'use strict';

// What is special to this repository. release.cjs does the rest. See docs/releasing.md.
const fs = require('node:fs');

module.exports = {
  branch: 'main',
  // No manifest states the version here. The release link at the top of the README is the one place that does.
  versionFile: 'README.md',
  readVersion: text => text.match(/\/releases\/tag\/v([^"]+)"/)?.[1],
  versions: read => ({ 'README.md release badge': read('README.md').match(/badge-release\.svg" alt="v(\S+)/)?.[1] }),
  checks: [{ workflow: 'verify.yml' }],
  wait: 30,
  titleInBody: false,
  assets: v => [`naver-blog-seo-geo-v${v}.zip`, 'SHA256SUMS.txt'],
  // v0.3.0 was packed on Windows in Korea: files without a line-ending rule in .gitattributes get CRLF,
  // and the ZIP times are Korean time. Kept, so that the files can be compared byte for byte.
  build({ out, version, run, sha256 }) {
    const name = `naver-blog-seo-geo-v${version}.zip`;
    run('git', ['-c', 'core.autocrlf=true', 'archive', '--format=zip', `--prefix=naver-blog-seo-geo-${version}/`, '-o', `${out}/${name}`, 'HEAD'], { TZ: 'KST-9' });
    fs.writeFileSync(`${out}/SHA256SUMS.txt`, `${sha256(fs.readFileSync(`${out}/${name}`))}  ${name}\n`);
  },
  baseline: { tag: 'v0.3.0' },
};
