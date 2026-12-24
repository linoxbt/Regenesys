import { readdirSync } from 'node:fs'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { site } from './site.ts'

export default defineConfig({
  appType: 'mpa',
  plugins: [site(), react(), tailwindcss()],
  build: { target: ['chrome87', 'safari14'], assetsInlineLimit: 0, rollupOptions: { input: readdirSync(import.meta.dirname).filter(f => f.endsWith('.html')) } },
  server: { proxy: { '/api': 'http://localhost:8000' } },
})
