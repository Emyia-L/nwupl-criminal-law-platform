import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
export default defineConfig(({ mode }) => {
  // Only these explicitly selected settings reach the dev server config.
  // No model or database secrets are defined in the browser bundle.
  const env = loadEnv(mode, root, '');
  return {
    plugins: [react()],
    server: {
      port: Number(env.WEB_PORT || 5173),
      strictPort: true,
      proxy: {
        '/api': { target: `http://127.0.0.1:${env.API_PORT || 8000}`, changeOrigin: true },
      },
    },
    preview: { port: 4173 },
    build: { outDir: 'dist' },
  };
});
