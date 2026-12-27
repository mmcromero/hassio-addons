'use strict';
const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="painel-token"]').content;
const NOMES = { 15: '15 minutos', 30: '30 minutos', 60: '60 minutos', indefinido: 'Indefinido' };
const MOTIVOS = {
  prazo: 'Desligou sozinho porque o prazo terminou.',
  proprietario: 'Você desligou.',
  estado_ausente: 'Voltou desligado porque o registro de quando foi ligado não existe. Ligue de novo se precisar.',
  estado_invalido: 'Voltou desligado porque o registro de quando foi ligado estava danificado. Ligue de novo se precisar.',
};
const ERROS = {
  estado_mudou: 'A situação mudou enquanto você clicava. Confira acima e tente de novo.',
  sessao_expirada: 'O app reiniciou. Recarregue esta página e tente de novo.',
  acesso_negado: 'Só um administrador do Home Assistant pode mudar isto.',
  target_changed: 'O endereço do Raspberry mudou na configuração. Reinicie o app.',
};
let estado = null;
let ocupado = false;

const hora = (s) => {
  const d = new Date(s * 1000);
  const relogio = d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? `hoje às ${relogio}` : `${d.toLocaleDateString('pt-BR')} às ${relogio}`;
};

function mostrar(e) {
  estado = e;
  const ativo = e.estado === 'ativo';
  let titulo = 'Verificando…';
  let detalhe = '';
  let aviso = '';
  if (ativo) {
    titulo = e.ate === null ? 'Ativo, sem prazo' : `Ativo até ${hora(e.ate)}`;
    detalhe = `Ligado desde ${hora(e.desde)}.` + (e.ate === null ? ' Fica assim até você desligar.' : '');
    if (!e.pronto) aviso = 'O Raspberry ainda não respondeu. O app continua tentando; sua escolha está guardada.';
  } else if (e.estado === 'desligado') {
    titulo = 'Desligado';
    detalhe = MOTIVOS[e.motivo] || 'Nenhum agente tem acesso administrativo.';
    if (e.problema) aviso = 'Ainda não consegui confirmar com o Raspberry. O acesso já está negado; o app continua conferindo.';
  } else if (e.estado === 'desligando') {
    titulo = 'Desligando';
    detalhe = 'O acesso já está negado. Falta o Home Assistant confirmar a mudança.';
  } else if (e.estado === 'indisponivel') {
    titulo = 'Sem confirmação';
    detalhe = 'Não consegui ler a situação agora. O acesso administrativo está negado.';
  }
  $('situacao').textContent = titulo;
  $('detalhe').textContent = detalhe;
  $('aviso').textContent = aviso;
  $('aviso').hidden = !aviso;
  document.querySelector('.cartao').classList.toggle('ativo', ativo);
  $('acao-desligar').hidden = !(ativo || e.estado === 'desligando' || $('retorno-desligar').textContent);
  $('desligar').hidden = !(ativo || e.estado === 'desligando');
  $('titulo-prazo').textContent = ativo ? 'Trocar o prazo' : 'Ligar por quanto tempo?';
  if (!ocupado) {
    rotulo($('ligar'), ativo ? 'Aplicar novo prazo' : 'Ligar');
    $('ligar').toggleAttribute('disabled', e.estado === 'verificando');
  }
}

function rotulo(botao, texto) {
  const alvo = botao.querySelector('.ds-btn-label') || botao;
  if (alvo.textContent !== texto) alvo.textContent = texto;
}

async function consultar() {
  if (ocupado) return;
  try {
    const r = await fetch('estado', { cache: 'no-store' });
    if (!r.ok) throw new Error();
    const e = await r.json();
    if (!ocupado) mostrar(e);
  } catch {
    if (!ocupado) {
      $('aviso').textContent = 'Sem resposta do app. Tentando de novo…';
      $('aviso').hidden = false;
    }
  }
}

async function agir(botao, retorno, pedido, processando, sucesso) {
  // O bloqueio vale antes de qualquer espera: um segundo clique não envia nada.
  if (ocupado) return;
  ocupado = true;
  const original = botao.querySelector('.ds-btn-label').textContent;
  const outro = botao === $('ligar') ? $('desligar') : $('ligar');
  const outroEstava = outro.hasAttribute('disabled');
  botao.setAttribute('loading', '');
  outro.setAttribute('disabled', '');
  document.querySelectorAll('#prazos input').forEach((i) => { i.disabled = true; });
  rotulo(botao, processando);
  $('retorno-ligar').textContent = '';
  $('retorno-desligar').textContent = '';
  let mensagem;
  let novo = null;
  try {
    const r = await fetch('acao', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Painel-Token': token },
      body: JSON.stringify(pedido),
      signal: AbortSignal.timeout(60000),
    });
    const corpo = await r.json();
    if (r.ok) { novo = corpo; mensagem = sucesso(corpo); }
    else mensagem = ERROS[corpo.erro] || 'Não consegui confirmar a mudança. Confira a situação acima antes de tentar de novo.';
  } catch {
    mensagem = 'Não consegui confirmar a mudança. Confira a situação acima antes de tentar de novo.';
  }
  retorno.textContent = mensagem;
  rotulo(botao, original);
  botao.removeAttribute('loading');
  outro.toggleAttribute('disabled', outroEstava);
  document.querySelectorAll('#prazos input').forEach((i) => { i.disabled = false; });
  ocupado = false;
  if (novo) mostrar(novo); else await consultar();
  setTimeout(() => { $('anuncio').textContent = mensagem; }, 400);
}

$('ligar').addEventListener('click', () => {
  if ($('ligar').hasAttribute('disabled')) return;
  const prazo = document.querySelector('input[name="prazo"]:checked').value;
  const visto = estado && estado.estado === 'ativo' ? estado.desde : 0;
  agir($('ligar'), $('retorno-ligar'), { acao: 'ligar', prazo, visto }, 'Ligando…',
    (e) => (e.estado !== 'ativo' ? 'Não ficou ligado. Confira a situação acima.'
      : e.ate === null ? 'Ligado, sem prazo.' : `Ligado por ${NOMES[e.prazo]}.`));
});
$('desligar').addEventListener('click', () => {
  if ($('desligar').hasAttribute('disabled')) return;
  agir($('desligar'), $('retorno-desligar'), { acao: 'desligar' }, 'Desligando…',
    (e) => (e.estado === 'desligado' ? 'Desligado. O acesso foi cortado.' : 'Acesso negado. Falta o Home Assistant confirmar.'));
});
consultar();
setInterval(() => { if (!document.hidden) consultar(); }, 5000);
