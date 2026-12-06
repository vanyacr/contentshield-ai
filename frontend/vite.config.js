import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const api = env.VITE_API_BASE_URL?.trim();
  const appMode = env.VITE_APP_MODE || (api ? 'cloud' : process.env.VERCEL ? 'demo' : 'local');
  if (!['local', 'cloud', 'demo'].includes(appMode) || (process.env.VERCEL && appMode === 'local')) {
    throw new Error('Use demo or cloud mode on Vercel.');
  }
  if (appMode === 'cloud') {
    const url = new URL(api);
    if (url.protocol !== 'https:' || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
      throw new Error('VITE_API_BASE_URL must be an HTTPS origin without credentials or a path.');
    }
  }
  return {
    plugins: [react(), tailwindcss()],
    define: { __CS_MODE__: JSON.stringify(appMode) },
    server: {
      host: '127.0.0.1',
      proxy: { '/api': process.env.CONTENTSHIELD_API_PROXY || 'http://127.0.0.1:8000' },
    },
  };
});
