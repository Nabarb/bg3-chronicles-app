import { paraglideVitePlugin } from '@inlang/paraglide-js'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// `npm run dev` with `uv run bg3c gui --dev`: the API listens on 127.0.0.1:8765.
export default defineConfig({
  plugins: [
    svelte(),
    // Same options as `npm run i18n` (package.json), which compiles before svelte-check.
    // The message-format plugin comes from node_modules (project.inlang/settings.json), never
    // from a CDN: the build needs no network.
    paraglideVitePlugin({
      project: './project.inlang',
      outdir: './src/lib/paraglide',
      strategy: ['localStorage', 'preferredLanguage', 'baseLocale'],
      disableAsyncLocalStorage: true,
    }),
  ],
  server: { port: 5173, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8765' } },
  build: { outDir: '../src/bg3chronicles/web', emptyOutDir: true },
})
