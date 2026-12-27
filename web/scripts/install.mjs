// Copies the single-file build to the ESP's web file system as index.shtml,
// the page lwIP's httpd serves for "/". The server runs every .shtml file
// through its SSI parser, so the build must not contain an SSI tag.
import { readFileSync, writeFileSync } from 'node:fs';

const src = new URL('../dist/index.html', import.meta.url);
const dst = new URL('../../esp8266-firmware/www/index.shtml', import.meta.url);
const html = readFileSync(src);
if (html.includes('<!--#')) {
  console.error('dist/index.html contains "<!--#", which the ESP would treat as an SSI tag');
  process.exit(1);
}
writeFileSync(dst, html);
console.log(`esp8266-firmware/www/index.shtml: ${html.length} bytes`);
