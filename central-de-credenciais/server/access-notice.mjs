// Goes into the first HTML response. Tokens include their Design System
// snapshots because the stylesheet bundle may not load on the HTTP path.
export const accessNoticeCss = `
body:has(main > [data-access-notice]){margin:0;min-width:0;background:var(--ds-ref-color-neutral-50,#f8fafc)}
body:has(#app > [data-access-notice]) > .central-header{display:none}
main:has(> [data-access-notice]){display:grid;place-items:start center;box-sizing:border-box;max-width:none;margin:0;padding:clamp(1rem,7vw,4rem) clamp(1rem,4vw,2rem)}
[data-access-notice],[data-access-notice] *{box-sizing:border-box}
[data-access-notice]{width:100%;max-width:34rem;margin:0;overflow-wrap:break-word;padding:clamp(1.25rem,5vw,2.25rem);
 background:var(--ds-ref-color-neutral-0,#fff);color:var(--ds-ref-color-neutral-900,#0f172a);border:1px solid var(--ds-ref-color-neutral-200,#e2e8f0);
 border-radius:1rem;box-shadow:0 12px 32px rgba(15,23,42,.08);font:1rem/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
[data-access-notice] .access-notice__brand{display:flex;align-items:center;gap:.75rem;margin:0 0 1rem;
 font-size:.8rem;font-weight:700;letter-spacing:.045em;color:var(--ds-ref-color-neutral-700,#334155)}
[data-access-notice] .access-notice__icon{display:grid;flex:none;place-items:center;width:2.5rem;height:2.5rem;border-radius:.75rem;
 background:var(--ds-ref-color-amber-50,#fffbeb);color:var(--ds-ref-color-amber-800,#92400e)}
[data-access-notice] h1,[data-access-notice] h2{margin:0;font-size:clamp(1.35rem,4vw,2rem);font-weight:750;line-height:1.2;letter-spacing:-.025em}
[data-access-notice] p{margin:.65rem 0 0;color:var(--ds-ref-color-neutral-700,#334155)}
[data-access-notice] .access-notice__next{margin-top:1.2rem;padding:.8rem .95rem;border-radius:.65rem;
 border-inline-start:3px solid var(--ds-ref-color-amber-700,#b45309);background:var(--ds-ref-color-amber-50,#fffbeb);color:var(--ds-ref-color-neutral-900,#0f172a)}
[data-access-notice] .access-notice__action{display:flex;align-items:center;justify-content:center;min-height:2.75rem;margin-top:1.2rem;padding:.65rem 1rem;border-radius:.65rem;
 background:var(--ds-ref-color-blue-700,#1d4ed8);color:#fff;font-weight:700;text-align:center;text-decoration:none}
[data-access-notice] .access-notice__action:focus-visible{outline:3px solid var(--ds-ref-color-blue-700,#1d4ed8);outline-offset:3px}
`.trim();

// O destino vem só da opção do aplicativo; nunca do Host, de cabeçalhos ou da URL aberta.
export function httpsPanelUrl(value){
 if(typeof value!=="string"||!/^https:\/\/[A-Za-z0-9.-]+(?::[0-9]{1,5})?\/app\/[A-Za-z0-9_-]+$/.test(value))return "";
 try{return new URL(value).href===value.replace(/:443(?=\/)/,"")?value:"";}catch{return "";}
}
const ACTION="<!-- CENTRAL_HTTPS_ACTION -->";
const action=url=>httpsPanelUrl(url)?`<a class="access-notice__action" href="${url}" target="_top" rel="noreferrer">Abrir a Central por HTTPS</a>`:"";
export function withHttpsAction(html,url){
 const safe=httpsPanelUrl(url);
 return html.replaceAll(ACTION,action(safe)).replace("<body",safe?`<body data-https-url="${safe}"`:"<body");
}

const copy = Object.freeze({
 startup:["Abra a Central por HTTPS","A Central precisa de uma conexão segura para exibir credenciais. Se você entrou pelo endereço HTTP, troque para o endereço HTTPS que já usa no Home Assistant."],
 http:["Abra a Central por HTTPS","Você está usando HTTP. Para proteger as credenciais, a Central não abre neste endereço."],
 denied:["Acesso não autorizado","Entre no Home Assistant com uma conta de administrador para acessar a Central de Credenciais."]
});
export function accessNoticeMarkup(mode, heading = "h1", url = "") {
 const [title,body]=copy[mode];
 const direct=mode==="http"?action(url):"";
 if(heading!=="h1"&&heading!=="h2")throw Error("INVALID_NOTICE_HEADING");
 return `<section data-access-notice aria-labelledby="access-notice-title">
  <div class="access-notice__brand"><span class="access-notice__icon"><svg aria-hidden="true" focusable="false" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/></svg></span>Central de Credenciais</div>
  <${heading} id="access-notice-title">${title}</${heading}>
  <p>${body}</p>
  ${direct||`<p class="access-notice__next"><strong>Como continuar:</strong> abra o Home Assistant pelo endereço HTTPS configurado e entre novamente na Central de Credenciais.</p>`}
  ${mode==="startup"?ACTION:""}
 </section>`;
}
export function withStartupAccessNotice(html) {
 return html.replace("<!-- CENTRAL_ACCESS_STYLE -->",`<style>${accessNoticeCss}</style>`)
  .replace("<!-- CENTRAL_ACCESS_NOTICE -->",accessNoticeMarkup("startup"));
}
