import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
const css = readFileSync(new URL('../src/styles.css', import.meta.url), 'utf8');
const main = readFileSync(new URL('../src/main.ts', import.meta.url), 'utf8');

describe('legibilidade mobile dos cards de projetos', () => {
  it('aplica o mesmo card nas duas telas', () => {
    expect(main).toContain('currentProjects.map(projectCard)');
    expect(main).toContain('projects().map(projectCard)');
  });
  it('reserva uma coluna para título e selo, com ou sem imagem', () => {
    const mobile = css.slice(css.indexOf('/* Mobile: o nome do projeto tem prioridade'));
    expect(mobile).toContain('@media(max-width:650px)');
    expect(mobile).toContain('.project-card .project-head:has(.has-project-image)');
    expect(mobile).toContain('grid-template-columns:minmax(0,1fr)');
    expect(mobile).toContain('grid-column:1;grid-row:auto;justify-self:start');
    expect(mobile).toContain('grid-column:1;grid-row:2;width:100%');
    expect(mobile).toContain('white-space:normal;overflow-wrap:anywhere;word-break:normal');
    expect(mobile).toContain('overflow:visible;text-overflow:clip');
  });
});
