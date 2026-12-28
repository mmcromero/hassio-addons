// Clique real no Chromium, atrás de um proxy com o prefixo do Ingress.
// Uso: node operator/test_painel.mjs <módulo playwright> [pasta para as imagens]
import http from 'node:http';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const { chromium } = (await import(pathToFileURL(process.argv[2]).href)).default;
const shots = process.argv[3];
const PORT = 8792, PREFIX = '/api/hassio_ingress/abc123';
const bench = spawn('python3', ['-B', new URL('bancada.py', import.meta.url).pathname, 'serve', String(PORT)], { stdio: ['pipe', 'pipe', 'inherit'] });
const lines = createInterface({ input: bench.stdout })[Symbol.asyncIterator]();
const next = async () => (await lines.next()).value;
const tell = async (t) => { bench.stdin.write(`${t}\n`); return next(); };
assert.equal(await next(), 'READY');
let posts = 0;
const proxy = http.createServer((q, r) => {
  if (!q.url.startsWith(`${PREFIX}/`)) { r.writeHead(404); return r.end(); }
  if (q.method === 'POST') posts += 1;
  const up = http.request({ port: PORT, path: q.url.slice(PREFIX.length), method: q.method, headers: { ...q.headers, 'x-ingress-path': PREFIX, 'x-remote-user-id': 'a'.repeat(32), 'x-remote-user-groups': 'system-admin' } }, (u) => { r.writeHead(u.statusCode, u.headers); u.pipe(r); });
  up.on('error', () => { r.writeHead(502); r.end(); });
  q.pipe(up);
});
await new Promise((ok) => proxy.listen(18793, ok));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined, args: ['--no-sandbox'] });
const erros = [];
try {
  for (const [nome, viewport, colorScheme] of [['celular', { width: 390, height: 844 }, 'dark'], ['mesa', { width: 1100, height: 800 }, 'light']]) {
    const page = await browser.newPage({ viewport, colorScheme, timezoneId: 'America/Sao_Paulo' });
    page.on('console', (m) => { if (m.type() === 'error') erros.push(m.text()); });
    page.on('pageerror', (e) => erros.push(String(e)));
    const foto = (n) => shots && page.screenshot({ path: `${shots}/${nome}-${n}.png` });
    const titulo = (t) => page.waitForFunction((x) => document.getElementById('situacao').textContent.startsWith(x), t);
    await page.goto(`http://127.0.0.1:18793${PREFIX}/`);
    await titulo('Desligado');
    assert.equal(await page.locator('#desligar').isVisible(), false);
    assert.equal(await page.locator('input[value="30"]').isChecked(), true, 'Indefinido não é o padrão');
    await foto('1-desligado');
    // Ligar sem prazo, com clique duplo e resposta lenta.
    await tell('delay=1.2'); posts = 0;
    await page.getByText('Indefinido, até eu desligar').click();
    await page.locator('#ligar button').dblclick();
    const ligar = page.locator('#ligar button');
    assert.equal(await ligar.isDisabled(), true); assert.equal(await ligar.getAttribute('aria-busy'), 'true'); assert.match(await ligar.textContent(), /Ligando…/);
    assert.equal(await page.locator('#ligar .ds-spinner').isVisible(), true);
    await foto('2-ligando');
    await titulo('Ativo, sem prazo');
    assert.equal(posts, 1, 'clique duplo envia um pedido só');
    assert.equal(await page.locator('#retorno-ligar').textContent(), 'Ligado, sem prazo.');
    assert.match(await page.locator('#detalhe').textContent(), /^Ligado desde hoje às \d\d:\d\d\. Fica assim até você desligar\.$/);
    assert.equal(await ligar.isDisabled(), false); assert.match(await ligar.textContent(), /Aplicar novo prazo/);
    await page.waitForFunction(() => document.getElementById('anuncio').textContent === 'Ligado, sem prazo.');
    await foto('3-ativo');
    // Reinício do processo: a tela continua ativa; o pedido antigo é recusado com explicação.
    await tell('delay=0'); await tell('restart');
    await page.locator('#desligar button').click();
    await page.waitForFunction(() => document.getElementById('retorno-desligar').textContent.startsWith('O app reiniciou'));
    await page.reload(); await titulo('Ativo, sem prazo');
    // Falha ao desligar: não finge sucesso e o acesso fica negado.
    await tell('refuse=1');
    await page.locator('#desligar button').click();
    await page.waitForFunction(() => document.getElementById('retorno-desligar').textContent.startsWith('Não consegui confirmar'));
    await titulo('Desligando'); assert.equal(await page.locator('#desligar button').isDisabled(), false);
    await foto('4-falha');
    await tell('refuse=0'); await titulo('Desligado');
    // Troca de prazo e desligar com clique duplo.
    await page.getByText('60 minutos').click(); await ligar.click(); await titulo('Ativo até');
    await tell('delay=0.8'); posts = 0;
    await page.locator('#desligar button').dblclick();
    assert.match(await page.locator('#desligar button').textContent(), /Desligando…/); assert.equal(await page.locator('#desligar button').isDisabled(), true); assert.equal(await ligar.isDisabled(), true);
    await titulo('Desligado'); assert.equal(posts, 1); await tell('delay=0');
    assert.equal(await page.locator('#retorno-desligar').textContent(), 'Desligado. O acesso foi cortado.');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'sem rolagem lateral');
    await foto('5-desligou');
    await page.locator('#ligar button').click(); await titulo('Ativo até'); await tell('damage');
    await page.reload(); await titulo('Desligado'); assert.match(await page.locator('#detalhe').textContent(), /estava danificado/);
    await page.close();
  }
  assert.deepEqual(erros.filter((e) => !/40[39]|50\d/.test(e)), []);
  console.log('PAINEL=PASS');
} finally { await browser.close(); proxy.close(); bench.stdin.end(); }
