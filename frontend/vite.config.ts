import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// public/ only holds the static-demo data and _redirects, so it is copied into dist only for `npm run build:static`.
const STATIC = process.env.VITE_STATIC_DEMO === '1';

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  publicDir: STATIC ? 'public' : false,
  build: { outDir: 'dist' },
});
