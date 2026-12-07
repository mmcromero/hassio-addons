// Same Vite output as the standalone route. A relative base preserves the
// current Ingress path without copying any session value into the document.
export const embeddedHealth = Object.freeze({service:'central-kanban',contract:'1.0',mode:'embedded',ready:true});
export function embeddedDocument(html) {
  if (!html.includes('<head>') || !html.includes('<body>')) throw Error('EMBEDDED_TEMPLATE_INVALID');
  return html.replace('<head>', '<head><base href="../">')
    .replace('<body>', '<body data-portal-embedded="1">');
}
