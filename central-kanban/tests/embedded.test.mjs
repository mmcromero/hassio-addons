import {expect,it} from 'vitest';
import {embeddedDocument, embeddedHealth} from '../server/embedded.mjs';

it('reutiliza o build e resolve a API no Ingress original, sem repetir o ID de sessão no HTML', () => {
  const body='<html><head></head><body><div id="app"></div><script src="./assets/ui.js"></script></body></html>';
  const html=embeddedDocument(body);
  expect(html).toContain('<body data-portal-embedded="1">');
  expect(html).toContain('<script src="./assets/ui.js">');
  const url=new URL(html.match(/<base href="([^"]+)">/)[1],'https://ha.test/api/hassio_ingress/sample/embedded/');
  expect(String(new URL('api/v1/projects',url))).toBe('https://ha.test/api/hassio_ingress/sample/api/v1/projects');
  expect(html).not.toContain('sample');
  expect(embeddedHealth).toEqual({service:'central-kanban',contract:'1.0',mode:'embedded',ready:true});
});
