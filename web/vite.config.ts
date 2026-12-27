/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import preact from '@preact/preset-vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

// `M4_HOST=192.168.1.50 npm run dev` serves the app locally and passes
// everything the M4 answers (CGIs, the old pages, /sd, uploads) through to
// the board, so the UI can be tried without flashing the ESP.
// M4_HOST may be given as "192.168.1.50", "m4board.local:80" or a full URL.
const host = process.env.M4_HOST?.trim().replace(/^https?:\/\//, '').replace(/\/.*$/, '');
const m4 = host ? `http://${host}` : undefined;
if (!m4 && process.argv.some((a) => a.endsWith('vite') || a === 'dev' || a === 'serve')) {
  console.warn('\n  M4_HOST is not set: the board is not reachable, every page will show errors.\n  Start with: M4_HOST=<board IP> npm run dev\n');
}
const passThrough = [
  '/config.cgi', '/checkbox.cgi', '/checkbox2.cgi', '/checkbox3.cgi', '/checkbox4.cgi',
  '/settings.shtml', '/roms.shtml', '/files.shtml', '/control.shtml', '/classic.shtml',
  '/restart.shtml', '/running.shtml', '/upload.html', '/stylesheet.css', '/cpcfont.woff2', '/sd',
];

export default defineConfig({
  plugins: [preact(), viteSingleFile()],
  build: {
    target: 'es2020',
    cssCodeSplit: false,
    assetsInlineLimit: 100000000,
    modulePreload: false,
    reportCompressedSize: false,
  },
  server: m4
    ? {
        proxy: Object.fromEntries(
          passThrough.map((p) => [
            p,
            {
              target: m4,
              changeOrigin: true,
              // The ESP's httpd keeps only a short request in memory: send it
              // just what the board itself would get from a browser.
              configure: (proxy) => {
                proxy.on('proxyReq', (req) => {
                  for (const h of ['cookie', 'referer', 'origin', 'accept-language', 'user-agent']) req.removeHeader(h);
                  for (const h of req.getHeaderNames()) if (h.startsWith('sec-')) req.removeHeader(h);
                });
                proxy.on('error', (err) => console.warn(`  M4 ${m4}: ${err.message}`));
              },
            },
          ]),
        ),
      }
    : {},
  test: {
    environment: 'happy-dom',
    environmentOptions: { happyDOM: { settings: { disableCSSFileLoading: true, disableJavaScriptFileLoading: true } } },
  },
});
