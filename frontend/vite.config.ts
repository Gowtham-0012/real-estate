import {defineConfig} from 'vite';
import {compile} from 'tailwindcss';

export default defineConfig({
  build: {
    target:'es2022',
    rollupOptions: { output: { manualChunks: {
      charts:['recharts'],
      map:['leaflet'],
    } } },
  },
  plugins: [{
    name:'estateiq-tailwind',
    enforce:'pre',
    async transform(source, id) {
      if (!id.replaceAll('\\','/').endsWith('/style.css')) return;
      const tailwind = await compile(source);
      return tailwind.build(['antialiased','min-h-screen','tabular-nums']);
    },
  }],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  preview: { proxy: { '/api': 'http://127.0.0.1:8000' } },
});
