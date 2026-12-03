import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// `npm run dev` with `uv run bg3c gui --dev`: the API listens on 127.0.0.1:8765.
export default defineConfig({
  plugins: [svelte()],
  server: { port: 5173, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8765' } },
  build: { outDir: '../src/bg3chronicles/web', emptyOutDir: true },
})
