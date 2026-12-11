// Production build of the spike, to measure sizes and frame times without dev-mode overhead:
//   npx vite build -c spikes/m3_11_timeline/vite.config.ts && npx vite preview -c spikes/m3_11_timeline/vite.config.ts --port 5180
import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

export default defineConfig({
  root: import.meta.dirname,
  base: './',
  plugins: [svelte()],
  build: { outDir: '../../node_modules/.spike-m3-11', emptyOutDir: true, reportCompressedSize: true },
})
