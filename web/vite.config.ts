/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import preact from '@preact/preset-vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

// `M4_HOST=192.168.1.50 npm run dev` serves the app locally and passes
// everything the M4 answers (CGIs, the old pages, /sd, uploads) through to
// the board, so the UI can be tried without flashing the ESP.
const m4 = process.env.M4_HOST ? `http://${process.env.M4_HOST}` : undefined;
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
  server: m4 ? { proxy: Object.fromEntries(passThrough.map((p) => [p, { target: m4, changeOrigin: true }])) } : {},
  test: {
    environment: 'happy-dom',
    environmentOptions: { happyDOM: { settings: { disableCSSFileLoading: true, disableJavaScriptFileLoading: true } } },
  },
});
