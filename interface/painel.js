'use strict';
const $ = (s) => document.querySelector(s);
const all = (s) => [...document.querySelectorAll(s)];
const icon = (name) =>
  '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
  lucidePaths[name] +
  '</svg>';
for (const el of all('[data-icon]')) el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon));
const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const norm = (s) =>
  s
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
const fmt = (n) => n.toLocaleString('pt-BR');
const mobile = matchMedia('(max-width: 800px)');
const dialog = $('#drawer'),
  menu = $('details'),
  toggle = $('#toggle');
const links = all('nav a');
let page,
  profiles = [],
  current,
  state = {},
  summary,
  ticket = 0,
  timer,
  lastState = '',
  retryLoad = false,
  polling = false;
// Uma recarga inicia outra aba lógica, sem restaurar a conta anterior.
const aba = crypto.randomUUID();
localStorage.removeItem('perfil');
let uid = 0,
  primeiraEntrada = true;
window.addEventListener('pagehide', () => {
  if (state.porAba)
    fetch('/api', {
      method: 'POST',
      keepalive: true,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ aba, acao: 'sair' }),
    }).catch(() => {});
});
window.addEventListener('pageshow', (e) => {
  if (e.persisted) location.reload();
});
const text = (s, v) => ($(s).textContent = v);
function notify(msg) {
  clearTimeout(timer);
  text('#toast', msg);
  $('#toast').hidden = false;
  timer = setTimeout(() => ($('#toast').hidden = true), 4000);
}
async function api(acao, id = 0, extra = {}) {
  if (location.protocol === 'file:') throw Error('Abra painel.bat para consultar os dados locais.');
  let response;
  try {
    response = await fetch('/api', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ aba, acao, id, ...extra }),
    });
  } catch {
    throw Error('Sem conexão com o painel. Abra painel.bat e tente novamente.');
  }
  if (!response.ok) throw Error((await response.json()).erro || 'Pedido recusado.');
  return ['pdf', 'csv'].includes(acao) ? response.blob() : response.json();
}
function error(msg = '') {
  text('#error', msg);
  $('#error').hidden = !msg;
}
function expanded() {
  toggle.setAttribute(
    'aria-expanded',
    mobile.matches ? dialog.open : !document.body.classList.contains('compact'),
  );
}
// Reutiliza o mesmo menu na barra lateral e no diálogo de telas pequenas.
function layout() {
  dialog.close();
  (mobile.matches ? dialog : $('#rail')).append($('#sidebar'));
  expanded();
}
for (const link of links) {
  link.title = link.textContent;
  link.setAttribute('aria-label', link.textContent);
}
toggle.onclick = () => {
  if (mobile.matches) dialog.showModal();
  else document.body.classList.toggle('compact');
  expanded();
};
dialog.onclose = expanded;
$('#close').onclick = () => dialog.close();
dialog.onclick = (e) => {
  if (e.target === dialog) dialog.close();
};
document.addEventListener('click', (e) => {
  if (!menu.contains(e.target)) menu.open = false;
  if (e.target.closest('a')) {
    dialog.close();
    menu.open = false;
  }
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && menu.open) {
    menu.open = false;
    $('summary').focus();
  }
});
mobile.onchange = layout;
function route() {
  const selected = links.find((l) => l.hash === location.hash) || links[0];
  for (const link of links) {
    if (link === selected) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  page = selected.hash.slice(1);
  text('h1', selected.textContent);
  document.title = selected.textContent + ' · Roblox Payout Counter';
  window.scrollTo(0, 0);
  if (state.perfis) load();
}
function status() {
  const label = current?.ocupado ? 'Sincronizando' : current?.online ? 'Monitor ativo' : 'Desconectado';
  text('.status', label);
  $('.status').classList.toggle('online', !!current?.online);
  $('#refresh').disabled = !!current?.ocupado;
  $('#refresh').title = current?.online
    ? 'Atualizar pagamentos e revisar pendências agora'
    : 'Conectar ao Roblox para atualizar';
  $('#refresh').setAttribute('aria-label', $('#refresh').title);
  text(
    '#refreshLabel',
    current?.ocupado ? 'Atualizando…' : current?.online ? 'Atualizar agora' : 'Conectar e atualizar',
  );
  $('#selected').innerHTML = current
    ? portrait(current) + '<span>' + esc(titleOf(current)) + '</span>'
    : 'Conta Roblox';
  text('#profileCount', profiles.length + ' ' + (profiles.length === 1 ? 'perfil salvo' : 'perfis salvos'));
  error(current?.erro);
  text(
    '#times',
    'Última consulta · ' +
      (current?.ultima || '—') +
      '   /   Próxima · ' +
      (current?.proxima && !current.ocupado
        ? new Date(current.proxima * 1000).toLocaleTimeString('pt-BR')
        : '—'),
  );
}
// Verifica o estado local. Só o monitor Python faz consultas periódicas ao Roblox.
async function poll(force = false) {
  if (polling && !force) return;
  const seq = ++pollingId;
  polling = true;
  try {
    const s = await api('estado');
    if (seq !== pollingId) return;
    if (!s.porAba)
      throw Error('Feche o terminal antigo, abra painel.bat novamente e recarregue esta página.');
    const before = current;
    state = s;
    profiles = s.perfis;
    current = profiles.find((p) => p.id === uid);
    uid = current?.id || 0;
    if (uid !== before?.id && uid) {
      $('#filters').reset();
      $('#search').value = '';
      indexes.pagamentos = indexes.historico = 0;
    }
    const snapshot = JSON.stringify(profiles);
    if (lastState !== snapshot || force || retryLoad) {
      status();
      showAccounts();
      quick();
      if (
        force ||
        retryLoad ||
        !lastState ||
        uid !== before?.id ||
        JSON.stringify(before?.versao) !== JSON.stringify(current?.versao)
      )
        await load();
      if (seq !== pollingId) return;
      lastState = snapshot;
    }
    if (pendingSync && pendingSync.id === uid && current && !current.ocupado) {
      if (current.erro) pendingSync = null;
      else if (current.versao[0] !== pendingSync.previous && current.versao[2]) {
        notify('Consulta concluída em ' + current.ultima + '.');
        pendingSync = null;
      }
    }
    preview();
    if (primeiraEntrada || (!current && before)) {
      primeiraEntrada = false;
      if (!current && !modal.open) edit('conectar', null);
    }
  } catch (e) {
    lastState = '';
    error(e.message);
    text('.status', 'Sem conexão');
    $('#loading').hidden = true;
  } finally {
    if (seq === pollingId) polling = false;
  }
}
let pollingId = 0;
// O número da requisição impede uma resposta atrasada de substituir a tela atual.
async function load() {
  const n = ++ticket;
  retryLoad = false;
  for (const l of links) $(l.hash).hidden = true;
  $('#warning').hidden = $('#loading').hidden = $('#empty').hidden = true;
  if (['contas', 'configuracoes'].includes(page)) {
    $('#' + page).hidden = false;
    return;
  }
  if (!uid) {
    $('#empty').hidden = false;
    return;
  }
  $('#loading').hidden = false;
  try {
    const info = await api(page === 'inicio' ? 'resumo' : page, uid);
    if (n !== ticket) return;
    summary = info;
    $('#warning').hidden = !info.parcial;
    renderData(info.linhas);
    $('#' + page).hidden = false;
  } catch (e) {
    if (n === ticket) {
      // Repete a leitura local mesmo que o monitor não tenha gravado outro lote.
      retryLoad = true;
      error(e.message);
    }
  } finally {
    if (n === ticket) $('#loading').hidden = true;
  }
}
let pendingSync = null;
$('#refresh').onclick = async () => {
  try {
    if (!lastState) await poll(true);
    if (!lastState) return;
    if (!current?.online) {
      if (!modal.open) {
        edit('conectar', current);
      }
      return;
    }
    $('#refresh').disabled = true;
    pendingSync = { id: uid, previous: current.versao[0] };
    await api('atualizar', uid);
    notify('Consultando o Roblox…');
    await poll(true);
  } catch (e) {
    pendingSync = null;
    $('#refresh').disabled = false;
    notify(e.message);
  }
};
window.onhashchange = () => {
  route();
  $('h1').focus();
};
layout();
route();
