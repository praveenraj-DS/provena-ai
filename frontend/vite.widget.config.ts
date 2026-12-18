import { defineConfig } from 'vite'

// Builds the visitor widget as one self-contained script: dist/widget.js.
// Runs after the console build, so it must not empty dist/.
export default defineConfig({
  publicDir: false,
  build: {
    emptyOutDir: false,
    outDir: 'dist',
    lib: {
      entry: 'widget/widget.ts',
      name: 'ProvenaWidget',
      formats: ['iife'],
      fileName: () => 'widget.js',
    },
  },
})
