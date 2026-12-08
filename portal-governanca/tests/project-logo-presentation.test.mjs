import {readFileSync} from 'node:fs';
import {describe,expect,it} from 'vitest';
const css=readFileSync(new URL('../src/styles.css',import.meta.url),'utf8');
describe('destaque visual do logo no card',()=>{
 it('usa a largura do card e não impõe fundo ou moldura às marcas',()=>{
  const rule=css.match(/\.project-card \.project-logo\.has-project-image\{([^}]+)\}/)?.[1];
  expect(rule).toContain('grid-column:1/-1');
  expect(rule).toContain('height:7.5rem');
  expect(rule).toContain('background:transparent');
  expect(rule).toContain('border:0');
  expect(css).toContain('object-fit:contain');
 });
});
