import { defineConfig } from 'vite'
// Slidev 53 ships a katex CSS rule that lightningcss rejects; skip CSS minify.
export default defineConfig({ build: { cssMinify: false } })
