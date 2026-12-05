import {request} from 'node:https';

function check(ok) {
  if (!ok) throw Error('EXTERNAL_CREDENTIAL_UNAVAILABLE');
}

export function createExternalCredentialProvider({origin, profile, audience, scope, ca, cert, key, now = Date.now}) {
  const base = new URL(origin);
  check(base.origin === origin && base.protocol === 'https:' && ca && cert && key);
  check(typeof profile === 'string' && /^[a-f0-9]{32}$/.test(profile));
  check(typeof audience === 'string' && /^[a-z0-9][a-z0-9_-]{0,79}$/.test(audience));
  check(Array.isArray(scope) && scope.length >= 1 && scope.length <= 8 &&
        scope.every(value => typeof value === 'string' && /^[a-z0-9][a-z0-9:_-]{0,79}$/.test(value)) &&
        new Set(scope).size === scope.length);
  const expectedScope = JSON.stringify([...scope].sort());
  const endpoint = new URL('/v1/external-credential', base);
  const body = JSON.stringify({profile, audience});
  return () => new Promise((resolve, reject) => {
    const fail = () => reject(Error('EXTERNAL_CREDENTIAL_UNAVAILABLE'));
    const req = request(endpoint, {
      method: 'POST', agent: false, ca, cert, key, minVersion: 'TLSv1.2', rejectUnauthorized: true,
      signal: AbortSignal.timeout(15000),
      headers: {'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body)}
    }, res => {
      if (res.statusCode !== 200 || res.headers['content-type'] !== 'application/json') {
        res.resume();
        fail();
        return;
      }
      const chunks = [];
      let size = 0;
      res.on('error', fail);
      res.on('aborted', fail);
      res.on('data', chunk => {
        size += chunk.length;
        if (size > 54000) {
          res.destroy();
          fail();
        } else chunks.push(chunk);
      });
      res.on('end', () => {
        try {
          const item = JSON.parse(Buffer.concat(chunks).toString('utf8'));
          check(item.profile === profile && item.audience === audience && JSON.stringify(item.scope) === expectedScope &&
                Number.isSafeInteger(item.expires_at) && item.expires_at * 1000 > now() &&
                typeof item.value === 'string' && item.value.length >= 1 && item.value.length <= 8192 &&
                !/[\u0000-\u001f\u007f]/.test(item.value));
          resolve(item.value);
        } catch { fail(); }
      });
    });
    req.on('error', fail);
    req.end(body);
  });
}
