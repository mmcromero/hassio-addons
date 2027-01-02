"use strict";
const $ = id => document.getElementById(id);
const numero = n => n.toLocaleString("pt-BR");
const reais = c => (c / 100).toLocaleString("pt-BR", {style: "currency", currency: "BRL"});
const hora = t => new Date(t * 1000).toLocaleTimeString("pt-BR", {hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo"});
const diaHora = t => new Date(t * 1000).toLocaleDateString("pt-BR", {day: "2-digit", month: "2-digit", timeZone: "America/Sao_Paulo"}) + " às " + hora(t);
const dia = d => d.slice(8) + "/" + d.slice(5, 7);
let dados = null, chegou = 0, periodo = "hoje", buscando = false;
try { const p = localStorage.getItem("periodo"); if (["hoje", "7", "30", "mes"].includes(p)) periodo = p; } catch {}

function el(nome, attrs = {}, ...filhos) {
  const e = nome === "svg" || ["rect", "line", "path"].includes(nome) ? document.createElementNS("http://www.w3.org/2000/svg", nome) : document.createElement(nome);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined && v !== false) e.setAttribute(k === "classe" ? "class" : k, v);
  e.append(...filhos.filter(x => x !== null && x !== undefined));
  return e;
}
function ha(t) {
  const s = Math.max(0, Math.round(dados.hora + (Date.now() - chegou) / 1000 - t));
  if (s < 60) return "agora mesmo";
  if (s < 3600) return `há ${Math.floor(s / 60)} min`;
  return s < 72000 ? "às " + hora(t) : "em " + diaHora(t);
}
function dias() {
  const todos = dados.dias;
  if (periodo === "hoje") return {atual: todos.slice(-1), antes: todos.slice(-2, -1), nome: "hoje", antesNome: "ontem, o dia todo"};
  if (periodo === "mes") return {atual: todos.filter(d => d.slice(0, 7) === dados.hoje.slice(0, 7)), antes: null, nome: "neste mês"};
  const n = +periodo;
  return {atual: todos.slice(-n), antes: todos.slice(-2 * n, -n), nome: `em ${n} dias`, antesNome: `nos ${n} dias antes`};
}
// Soma só dias que a fonte mediu; devolve null quando não há medição no período.
function soma(fonte, campo, lista, vendas) {
  if (!fonte || !fonte.ok_em || !lista) return null;
  const medidos = lista.filter(d => fonte.dias[d] && (vendas || (fonte.primeiro && d >= fonte.primeiro)));
  return medidos.length ? {total: medidos.reduce((t, d) => t + (fonte.dias[d][campo] || 0), 0), parcial: medidos.length < lista.length, desde: medidos[0]} : null;
}
const atrasada = f => f && f.ok_em && f.estado !== "ok";

function aviso(f) {
  if (!f || f.estado === "ok") return null;
  if (f.estado === "falta") return el("p", {classe: "aviso"}, `${f.titulo}: ${f.erro}.`);
  if (f.estado === "lendo") return el("p", {classe: "aviso"}, `${f.titulo}: primeira leitura em andamento.`);
  const texto = f.estado === "parado" ? "a leitura parou" : f.erro;
  return el("p", {classe: "aviso falhou"}, f.ok_em ? `${f.titulo}: ${texto}. Os números são de ${ha(f.ok_em).replace("há ", "").replace("às ", "").replace("em ", "")}${ha(f.ok_em).startsWith("há") ? " atrás" : ""}.` : `${f.titulo}: ${texto}.`);
}
function dica(evento, texto) {
  const d = $("dica");
  d.textContent = texto; d.hidden = false;
  const r = d.getBoundingClientRect();
  d.style.left = Math.min(Math.max(8, evento.clientX - r.width / 2), innerWidth - r.width - 8) + "px";
  d.style.top = Math.max(8, evento.clientY - r.height - 14) + "px";
}
function grafico(f, periodoAtual, troca) {
  const lista = dados.dias.slice(-30), L = 600, A = 92, passo = L / lista.length, largura = Math.min(24, passo - 2);
  const valor = d => f.primeiro && d >= f.primeiro && f.dias[d] ? f.dias[d].visitas || 0 : null;
  const maior = Math.max(1, ...lista.map(d => valor(d) || 0)), s = el("svg", {viewBox: `0 0 ${L} 96`, preserveAspectRatio: "none", role: "img", "aria-label": "Visitas por dia nos últimos 30 dias; os valores estão na tabela"});
  lista.forEach((d, i) => {
    const v = valor(d), a = v ? Math.max(3, v / maior * (A - 4)) : 0, x = i * passo + (passo - largura) / 2;
    const alvo = el("rect", {classe: "alvo", x: i * passo, y: 0, width: passo, height: 96});
    const mostra = e => dica(e, `${dia(d)}: ${v === null ? "sem medição" : numero(v) + (v === 1 ? " visita" : " visitas")}`);
    alvo.addEventListener("pointermove", mostra); alvo.addEventListener("pointerdown", mostra);
    alvo.addEventListener("pointerleave", () => { $("dica").hidden = true; });
    s.append(alvo);
    if (a) { const r = Math.min(4, a); s.append(el("path", {classe: periodoAtual.includes(d) ? "barra" : "fora", "pointer-events": "none", d: `M${x} ${A}V${A - a + r}Q${x} ${A - a} ${x + r} ${A - a}H${x + largura - r}Q${x + largura} ${A - a} ${x + largura} ${A - a + r}V${A}Z`})); }
  });
  const inicio = troca ? lista.indexOf(troca.dia) : -1;
  if (inicio > 0) s.append(el("line", {classe: "troca", x1: inicio * passo, x2: inicio * passo, y1: 0, y2: A, "vector-effect": "non-scaling-stroke"}));
  s.append(el("line", {classe: "base", x1: 0, x2: L, y1: A, y2: A, "vector-effect": "non-scaling-stroke"}));
  return [s, el("div", {classe: "eixo"}, el("span", {}, dia(lista[0])), el("span", {}, `maior dia: ${numero(Math.max(0, ...lista.map(d => valor(d) || 0)))}`), el("span", {}, "hoje"))];
}
function tabela(site, v, vendas, antiga) {
  const linhas = dados.dias.slice(-30).reverse().map(d => {
    const m = v.primeiro && d >= v.primeiro && v.dias[d];
    return el("tr", {}, el("td", {}, dia(d)), el("td", {}, m ? numero(m.visitas || 0) : "sem medição"), el("td", {}, m ? numero(m.paginas || 0) : ""), antiga ? el("td", {}, antiga[d] ? numero(antiga[d].visitas || 0) : "") : null,
      vendas ? el("td", {}, vendas.dias[d] ? numero(vendas.dias[d].pedidos || 0) : "") : null, vendas ? el("td", {}, vendas.dias[d] ? reais(vendas.dias[d].centavos || 0) : "") : null);
  });
  return el("details", {"data-abre": site.id}, el("summary", {}, "Ver dia a dia"), el("div", {classe: "rolagem"}, el("table", {}, el("thead", {}, el("tr", {}, ...["Dia", "Visitas", "Páginas", ...(antiga ? ["Contagem antiga"] : []), ...(vendas ? ["Pedidos", "Receita"] : [])].map(t => el("th", {scope: "col"}, t)))), el("tbody", {}, ...linhas))));
}
function caixa(nome, valor, velho, nota) { return el("div", {classe: velho ? "velho" : null}, el("dt", {}, nome), el("dd", {}, el("b", {}, valor), nota ? el("small", {}, " " + nota) : null)); }

function cartao(site) {
  const p = dias(), v = dados.fontes[site.visitas], vendas = site.vendas && dados.fontes[site.vendas], extra = site.extra && dados.fontes[site.extra];
  const visitas = soma(v, "visitas", p.atual), antes = soma(v, "visitas", p.antes), paginas = soma(v, "paginas", p.atual), caixas = [];
  const agora = v.agora ?? (extra ? extra.agora : null);
  if (paginas) caixas.push(caixa("Páginas abertas", numero(paginas.total), atrasada(v)));
  if (vendas) {
    const q = soma(vendas, "pedidos", p.atual, true), r = soma(vendas, "centavos", p.atual, true);
    caixas.push(caixa("Pedidos pagos", q ? numero(q.total) : "ainda sem leitura", atrasada(vendas)));
    if (r) caixas.push(caixa("Receita", reais(r.total), atrasada(vendas)));
  } else caixas.push(caixa("Vendas", "sem leitura", false));
  if (extra && extra.ok_em) { const g = soma(extra, "visitas", p.atual); caixas.push(caixa("No Google", g ? numero(g.total) : "0", atrasada(extra), "com aceite")); }
  const guardada = site.troca && dados.antigas[site.troca.fonte], antiga = guardada && dados.dias.slice(-30).some(d => guardada[d]) ? guardada : null;
  const frase = !visitas ? "" : visitas.parcial && periodo !== "hoje" ? `medindo desde ${dia(visitas.desde)}` : antes && !antes.parcial ? `${numero(antes.total)} ${p.antesNome}` : "";
  return el("article", {"data-site": site.id},
    el("div", {classe: "topo"}, el("h2", {}, el("a", {href: "https://" + site.dominio, target: "_blank", rel: "noopener"}, site.nome)),
      agora === null || agora === undefined ? null : el("span", {classe: "agora" + (agora ? " tem" : "")}, el("i"), `${numero(agora)} nos últimos 30 min`)),
    el("p", {classe: "grande" + (atrasada(v) ? " velho" : "")}, el("strong", {}, visitas ? numero(visitas.total) : "–"), el("span", {}, (visitas && visitas.total === 1 ? "visita " : "visitas ") + p.nome)),
    el("p", {classe: "antes"}, frase), ...(v.ok_em ? grafico(v, p.atual, antiga && site.troca) : []),
    antiga ? el("p", {classe: "troca"}, `O contador mudou em ${dia(site.troca.dia)}. Os números de antes podiam incluir robôs e não entram na soma; ficam separados em Ver dia a dia.`) : null, el("dl", {}, ...caixas), aviso(v), vendas ? aviso(vendas) : null, extra ? aviso(extra) : null, v.ok_em ? tabela(site, v, vendas, antiga) : null);
}
function desenhar() {
  const abertos = [...document.querySelectorAll("details[open]")].map(d => d.dataset.abre), rolagem = Object.fromEntries([...document.querySelectorAll("details[open] .rolagem")].map(d => [d.parentElement.dataset.abre, d.scrollTop]));
  $("ligar").hidden = !dados.ligar_cloudflare;
  $("sites").replaceChildren(...dados.sites.map(cartao));
  const mes = dados.dias.filter(d => d.slice(0, 7) === dados.hoje.slice(0, 7));
  $("metas").hidden = !dados.metas.length;
  $("metas").replaceChildren(el("h2", {}, "Metas de " + new Date(dados.hoje + "T12:00:00").toLocaleDateString("pt-BR", {month: "long"})), ...dados.metas.map(m => {
    const lidas = m.fontes.map(n => soma(dados.fontes[n], "centavos", mes, true)), t = lidas.some(x => x) ? lidas.reduce((a, x) => a + (x ? x.total : 0), 0) : null;
    return el("div", {classe: "meta"}, el("p", {}, el("span", {}, m.nome), el("b", {}, t === null ? "ainda sem leitura" : `${reais(t)} de ${reais(m.centavos)}`)),
      el("progress", {max: m.centavos, value: Math.min(t || 0, m.centavos), "aria-label": m.nome}), m.nota ? el("small", {}, m.nota) : null);
  }));
  const nomes = n => dados.sites.filter(s => [s.visitas, s.vendas, s.extra].includes(n)).map(s => s.nome).join(", ");
  $("fontes").replaceChildren(el("h2", {}, "De onde vem cada número"), el("ul", {}, ...Object.entries(dados.fontes).map(([n, f]) => el("li", {}, el("div", {}, el("b", {}, `${nomes(n)}: ${f.titulo}`),
    f.estado === "ok" ? el("span", {classe: "ok"}, "lido " + ha(f.ok_em)) : el("span", {classe: f.estado === "falta" || f.estado === "lendo" ? "espera" : "ruim"}, f.estado === "lendo" ? "lendo" : (f.erro || "leitura parada") + (f.ok_em ? ", última leitura " + ha(f.ok_em) : ""))), el("p", {}, f.conta)))));
  for (const d of document.querySelectorAll("details")) if (abertos.includes(d.dataset.abre)) { d.open = true; const r = d.querySelector(".rolagem"); if (r) r.scrollTop = rolagem[d.dataset.abre] || 0; }
  situacao();
}
const PERMISSOES = [["analytics", "read"], ["account_analytics", "read"], ["zone", "read"], ["d1", "read"]].map(([key, type]) => ({key, type}));
$("criar").href = "https://dash.cloudflare.com/profile/api-tokens?permissionGroupKeys=" + encodeURIComponent(JSON.stringify(PERMISSOES)) + "&accountId=*&zoneId=all&name=" + encodeURIComponent("Painel dos Sites (leitura)");
$("ligar").addEventListener("submit", async e => {
  e.preventDefault();
  const b = $("ligar").querySelector("button"), campo = $("chave"), r = $("resposta");
  if (b.disabled) return;
  b.disabled = true; b.textContent = "Conferindo…"; r.textContent = "Conferindo a chave nos sites…";
  try {
    const x = await fetch("api/ligar", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({cloudflare: campo.value})}), d = await x.json();
    if (x.ok) { dados = d; chegou = Date.now(); campo.value = ""; r.textContent = ""; desenhar(); } else r.textContent = d.erro;
  } catch { r.textContent = "O painel não respondeu. A chave não foi guardada; tente de novo."; }
  b.disabled = false; b.textContent = "Ligar";
});
function situacao() {
  if (!dados || buscando) return;
  const f = Object.values(dados.fontes), ruins = f.filter(x => x.estado === "falhou" || x.estado === "parado").length, falta = f.filter(x => x.estado === "falta").length, boas = f.filter(x => x.estado === "ok");
  const ultima = boas.length ? Math.max(...boas.map(x => x.ok_em)) : 0;
  $("situacao").textContent = (ultima ? "Lido " + ha(ultima) : "Nenhuma fonte lida ainda") + (ruins ? `. ${ruins} ${ruins === 1 ? "fonte falhou" : "fontes falharam"}` : "") + (falta ? `. ${falta} ${falta === 1 ? "fonte por ligar" : "fontes por ligar"}` : "");
}
async function buscar(forcar) {
  if (buscando) return;
  buscando = true;
  const b = $("atualizar");
  if (forcar) { b.disabled = true; b.textContent = "Atualizando…"; $("situacao").textContent = "Lendo todas as fontes…"; }
  let falhou = false;
  try {
    const r = await fetch(forcar ? "api/atualizar" : "api/dados", {method: forcar ? "POST" : "GET", cache: "no-store", headers: forcar ? {"Content-Type": "application/json"} : {}});
    if (!r.ok) throw 0;
    dados = await r.json(); chegou = Date.now();
  } catch { falhou = true; }
  buscando = false;
  if (forcar) { b.disabled = false; b.textContent = "Atualizar"; }
  if (dados) desenhar();
  if (falhou) $("situacao").textContent = dados ? `O painel não respondeu. Mostrando o que chegou às ${hora(chegou / 1000)}.` : "O painel não respondeu. Tentando de novo.";
}
$("atualizar").addEventListener("click", () => buscar(true));
function marcar() { for (const b of document.querySelectorAll("[data-periodo]")) b.setAttribute("aria-pressed", String(b.dataset.periodo === periodo)); }
$("periodos").addEventListener("click", e => {
  const b = e.target.closest("[data-periodo]"); if (!b) return;
  periodo = b.dataset.periodo; try { localStorage.setItem("periodo", periodo); } catch {}
  marcar(); if (dados) desenhar();
});
document.addEventListener("scroll", () => { $("dica").hidden = true; }, {passive: true});
document.addEventListener("visibilitychange", () => { if (!document.hidden) buscar(false); });
setInterval(() => { if (!document.hidden) buscar(false); }, 30000);
marcar(); buscar(false);
