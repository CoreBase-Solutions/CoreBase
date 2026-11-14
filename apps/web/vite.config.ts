import { defineConfig } from 'vite';

export default defineConfig({
  base: '/app/',
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000', '/users-ui': 'http://127.0.0.1:8000' },
  },
  preview: { port: 4173, strictPort: true },
  build: { target: 'es2022', sourcemap: false },
});
