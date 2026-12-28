// Gera painel/ds.js e painel/ds.css a partir do Design System (branch desenvolvimento).
// Uso: node build_ds.mjs <checkout do design-system> <caminho do módulo typescript>
import { readFileSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';
const [root, tsPath] = process.argv.slice(2);
const ts = (await import(pathToFileURL(tsPath).href)).default;
const sha = execFileSync('git', ['-C', root, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
const src = `${root}/packages/components/src`;
const code = ['utils/light-slot.ts', 'utils/base-element.ts', 'components/ds-button.ts']
  .map((f) => ts.transpileModule(readFileSync(`${src}/${f}`, 'utf8'), { compilerOptions: { target: 'ES2022', module: 'ESNext', removeComments: true } }).outputText)
  .join('\n').replace(/^import .*$/gm, '').replace(/^export /gm, '');
const note = `/* Gerado por operator/build_ds.mjs de mmcromero/design-system ${sha}. Não editar. */\n`;
writeFileSync(new URL('../painel/ds.js', import.meta.url), `${note}(() => {\n${code}\ncustomElements.define('ds-button', DsButton);\n})();\n`);
const css = readFileSync(`${src}/styles/components.css`, 'utf8');
const end = css.indexOf('/* ====', css.indexOf('@keyframes ds-spin'));
writeFileSync(new URL('../painel/ds.css', import.meta.url), note + readFileSync(`${root}/packages/tokens/dist/tokens.css`, 'utf8') + css.slice(0, end));
