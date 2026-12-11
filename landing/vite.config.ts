import { defineConfig } from 'vite';
export default defineConfig({ build: { chunkSizeWarningLimit: 700, target: 'es2020' }, server: { port: 5173 } });
