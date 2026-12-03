import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import mermaid from 'astro-mermaid';
import { navigation } from './scripts/content.mjs';

const guidePages = navigation('user-guide');
const guideLink = name => (name === 'index' ? '/user-guide/' : `/user-guide/${name}/`);
const guide = (...names) => names.map(name => {
  const found = guidePages.find(item => item.link === guideLink(name));
  if (!found) throw new Error(`The sidebar names a guide page that does not exist: ${name}`);
  return found;
});
const CHEAT_SHEET = 'cheat-sheet';
const GUIDE_GROUPS = [
  { label: 'Get started', names: ['index', 'before-you-start', 'installation', 'setup', 'first-hero'] },
  { label: 'Make pictures', names: ['studio', 'characters', 'wardrobe', 'scenes', 'jobs', 'gallery', 'sharing'] },
  { label: 'Look after Castmaker', names: ['settings', 'updating', 'stop-and-uninstall'] },
  { label: 'Fix a problem', names: ['troubleshooting'] },
];
const placed = new Set([CHEAT_SHEET, ...GUIDE_GROUPS.flatMap(group => group.names)].map(guideLink));
const unplaced = guidePages.filter(item => !placed.has(item.link)).map(item => item.link);
if (unplaced.length) throw new Error(`These guide pages have no place in the sidebar: ${unplaced.join(', ')}`);

export default defineConfig({
  output: 'static',
  base: '/docs',
  trailingSlash: 'always',
  publicDir: './.generated/public',
  outDir: '../server/static/docs',
  vite: { build: { sourcemap: false } },
  integrations: [
    mermaid({ theme: 'default', autoTheme: true }),
    starlight({
      title: 'Castmaker',
      description: 'The Castmaker user guide and technical documentation.',
      lastUpdated: false,
      pagination: true,
      pagefind: false,
      customCss: ['./src/styles/docs.css'],
      components: {
        Head: './src/components/Head.astro',
        Search: './src/components/Search.astro',
      },
      sidebar: [
        { label: 'Cheat sheet', link: guideLink(CHEAT_SHEET) },
        ...GUIDE_GROUPS.map(({ label, names }) => ({ label, items: guide(...names) })),
        { label: 'Learn about Castmaker', items: navigation('00-overview').filter(item => item.link !== '/00-overview/architecture/') },
        { label: 'Work on the code', collapsed: true, items: [
          { label: 'Operations', collapsed: true, items: navigation('11-operations') },
          { label: 'Architecture', collapsed: true, items: [
            { label: 'System overview', link: '/00-overview/architecture/' },
            { label: 'Domain model', collapsed: true, items: navigation('01-concepts') },
            { label: 'Character and scene direction', link: '/03-soul-and-mood/' },
            { label: 'Backend', collapsed: true, items: navigation('05-backend') },
            { label: 'Frontend', collapsed: true, items: navigation('06-frontend') },
            { label: 'Data and storage', collapsed: true, items: navigation('07-data') },
            { label: 'Rendering', collapsed: true, items: navigation('08-farm') },
            { label: 'Safety', collapsed: true, items: navigation('10-safety') },
          ] },
          { label: 'Reference', collapsed: true, items: [
            { label: 'Installation and release', collapsed: true, items: navigation('reference') },
            { label: 'API', collapsed: true, items: navigation('09-api') },
            { label: 'Drop-in documents', collapsed: true, items: navigation('02-sharing') },
          ] },
          { label: 'Development', collapsed: true, items: [
            { label: 'Testing', collapsed: true, items: navigation('12-testing') },
            { label: 'Architecture decisions', collapsed: true, items: navigation('adr') },
          ] },
        ] },
      ],
    }),
  ],
});
