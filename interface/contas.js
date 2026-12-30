'use strict';
const modal = $('#modal');
const titleOf = (p) => p.alias || p.nome || 'Roblox ' + p.id;
const portrait = (p) =>
  p.avatar
    ? '<img class="portrait" alt="" src="' + esc(p.avatar) + '">'
    : '<span class="portrait">' + esc(titleOf(p).slice(0, 2).toUpperCase()) + '</span>';
let reverse = false,
  mode,
  target,
  working = false;
// O seletor e a lista de perfis compartilham a mesma busca e ordenação.
function matches(q) {
  return profiles
    .filter((p) => norm([p.alias, p.nome, p.id].join(' ')).includes(norm(q)))
    .sort((a, b) => (reverse ? -1 : 1) * titleOf(a).localeCompare(titleOf(b), 'pt-BR', { numeric: true }));
}
function quick() {
  $('#choices').innerHTML =
    matches($('#quick').value)
      .map(
        (p) =>
          '<button aria-pressed="' +
          (uid === p.id) +
          '" data-id="' +
          p.id +
          '">' +
          portrait(p) +
          '<span>' +
          esc(titleOf(p)) +
          '</span>' +
          (uid === p.id ? icon('check') : '') +
          '</button>',
      )
      .join('') || '<p>Nenhuma conta encontrada.</p>';
}
menu.ontoggle = () => {
  if (menu.open) {
    $('#quick').value = '';
    quick();
    $('#quick').focus();
  }
};
$('#quick').oninput = quick;
menu.onkeydown = (e) => {
  const buttons = all('#choices button');
  if (e.key === 'Enter' && e.target === $('#quick')) return buttons[0]?.click();
  if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
  e.preventDefault();
  const i = buttons.indexOf(document.activeElement);
  (buttons[i + (e.key === 'ArrowDown' ? 1 : -1)] || $('#quick')).focus();
};
async function select(id) {
  menu.open = false;
  uid = id;
  await poll(true);
  notify('Conta ativa · ' + titleOf(current));
}
$('#choices').onclick = (e) => {
  const button = e.target.closest('button');
  if (button) select(+button.dataset.id);
};
function identity(p) {
  return (
    portrait(p) +
    '<div class="identity"><strong>' +
    esc(titleOf(p)) +
    '</strong><p>' +
    (p.nome ? '@' + esc(p.nome) + ' · ' : '') +
    'ID ' +
    p.id +
    '</p></div>'
  );
}
function showAccounts() {
  $('#profiles').innerHTML =
    matches($('#profilesQuery').value)
      .map(
        (p) =>
          '<article data-id="' +
          p.id +
          '"><div class="profile">' +
          identity(p) +
          (uid === p.id ? '<small>Ativa</small>' : '') +
          '</div><p class="' +
          (p.online ? 'green' : '') +
          '">' +
          (p.ocupado ? 'Sincronizando' : p.online ? 'Conectada' : 'Somente dados locais') +
          ' · Última consulta ' +
          esc(p.ultima || 'indisponível') +
          '</p><div class="actions">' +
          (!p.online ? '<button data-action="conectar">Conectar</button>' : '') +
          (uid !== p.id ? '<button data-action="usar" class="secondary">Usar conta</button>' : '') +
          '<button class="secondary" data-action="editar">Editar</button><button class="remove" data-action="remover">Remover</button></div></article>',
      )
      .join('') || '<p>Nenhuma conta encontrada.</p>';
}
$('#profilesQuery').oninput = showAccounts;
$('#order').onclick = () => {
  reverse = !reverse;
  text('#order', reverse ? 'Z–A' : 'A–Z');
  showAccounts();
};
$('#profiles').onclick = (e) => {
  const action = e.target.closest('button')?.dataset.action;
  if (!action) return;
  const id = +e.target.closest('article').dataset.id;
  if (action === 'usar') select(id);
  else
    edit(
      action,
      profiles.find((p) => p.id === id),
    );
};
$('#add').onclick = () => edit('conectar', null);
const field = $('#sessionValue');
const localReady = () => state.sessaoLocal && location.hostname === '127.0.0.1';
function mask(hidden = true) {
  field.type = hidden ? 'password' : 'text';
  $('#reveal').setAttribute('aria-label', hidden ? 'Mostrar valor' : 'Ocultar valor');
  $('#reveal').setAttribute('aria-pressed', String(!hidden));
}
function clearField() {
  field.value = '';
  mask();
  $('#sessionBox').hidden = true;
}
$('#reveal').onclick = () => mask(field.type === 'text');
window.addEventListener('pagehide', clearField);
modal.addEventListener('close', clearField);
// Um único diálogo trata conexão, edição do apelido e remoção.
function edit(action, p) {
  clearField();
  target = p;
  mode = action;
  text(
    '#heading',
    action === 'editar'
      ? 'Editar perfil'
      : action === 'remover'
        ? 'Remover perfil?'
        : p || !profiles.length
          ? 'Conectar conta Roblox'
          : 'Adicionar conta Roblox',
  );
  text(
    '#instructions',
    action === 'remover'
      ? 'O monitor desta conta será encerrado. Seus pagamentos continuarão no SQLite.'
      : action === 'editar'
        ? 'O apelido só aparece neste computador.'
        : 'Valide sua própria conta para iniciar a sincronização. O painel mantém a sessão em memória.',
  );
  $('#nickname').hidden = action !== 'editar';
  $('#alias').value = p?.alias || '';
  $('#preview').innerHTML = p ? identity(p) : '';
  text('#feedback', '');
  $('#save').disabled = false;
  $('#save').classList.toggle('danger', action === 'remover');
  text('#save', action === 'remover' ? 'Remover' : action === 'editar' ? 'Salvar' : 'Conectar com Roblox');
  if (action === 'conectar') {
    if (localReady()) $('#sessionBox').hidden = false;
    else {
      $('#save').disabled = true;
      text('#feedback', 'Feche o terminal antigo, execute painel.bat novamente e recarregue a página.');
    }
  }
  modal.showModal();
  if (!$('#sessionBox').hidden) field.focus();
}
// A validação é assíncrona. O monitor só inicia após confirmar o perfil exibido.
function preview() {
  const item = state.entrada;
  if (!item || !localReady()) return;
  if (!modal.open && (item.aguardando || item.perfil || item.erro)) {
    edit(
      'conectar',
      profiles.find((p) => p.id === item.alvo),
    );
    mode = 'aguardar';
  }
  if (!modal.open) return;
  if (!working && ['aguardar', 'repetir', 'confirmar'].includes(mode) && !Object.hasOwn(item, 'alvo')) {
    mode = '';
    modal.close();
    return;
  }
  if (mode !== 'aguardar') return;
  if (item.erro) {
    $('#sessionBox').hidden = false;
    text('#feedback', item.erro);
    text('#save', 'Tentar novamente');
    mode = 'repetir';
    field.focus();
  } else if (item.perfil) {
    clearField();
    $('#preview').innerHTML = identity(item.perfil);
    $('#alias').value = item.perfil.alias || '';
    $('#nickname').hidden = false;
    text('#instructions', 'Confira a identidade antes de iniciar o monitoramento.');
    text('#save', 'Confirmar');
    mode = 'confirmar';
  } else {
    clearField();
    text('#instructions', 'Aguarde enquanto o painel confirma sua conta com o Roblox.');
    text('#save', 'Validando…');
  }
  $('#save').disabled = mode === 'aguardar';
}
// Se o cancelamento chegar durante o envio, conclua-o assim que o servidor responder.
let cancelPending = false;
async function cancel() {
  if (working) {
    if (['conectar', 'aguardar', 'repetir'].includes(mode)) cancelPending = true;
    return;
  }
  working = true;
  clearField();
  try {
    if (['aguardar', 'confirmar', 'repetir'].includes(mode)) {
      await api('cancelar');
    }
    mode = '';
    modal.close();
    await poll(true);
  } catch (e) {
    text('#feedback', e.message);
  } finally {
    working = false;
    cancelPending = false;
  }
}
$('#cancel').onclick = cancel;
modal.oncancel = (e) => {
  e.preventDefault();
  cancel();
};
$('#accountForm').onsubmit = async (e) => {
  e.preventDefault();
  if (working || mode === 'aguardar') return;
  working = true;
  $('#save').disabled = true;
  text('#feedback', '');
  try {
    if (['conectar', 'repetir'].includes(mode)) {
      if (!localReady()) throw Error('Reinicie painel.bat para usar a conexão local.');
      if (!field.value.trim()) throw Error('Preencha o cookie da sua conta.');
    }
    if (mode === 'repetir') {
      await api('cancelar');
      mode = 'conectar';
    }
    if (mode === 'conectar') {
      const request = api('conectar', target?.id || 0, { sessao: field.value.trim() });
      clearField();
      await request;
      mode = 'aguardar';
    } else {
      const id = mode === 'confirmar' ? state.entrada.perfil.id : target.id;
      await api(mode, id, { alias: $('#alias').value });
      if (mode === 'confirmar') {
        pendingSync = { id, previous: target?.versao?.[0] };
        uid = id;
      }
      notify(
        mode === 'remover'
          ? 'Perfil removido. Histórico preservado.'
          : mode === 'confirmar'
            ? 'Conta conectada. Consultando o Roblox…'
            : 'Perfil salvo.',
      );
      mode = '';
      modal.close();
    }
    await poll(true);
  } catch (e) {
    if (mode === 'conectar' && localReady()) $('#sessionBox').hidden = false;
    text('#feedback', e.message);
  } finally {
    working = false;
    $('#save').disabled = mode === 'aguardar';
    if (cancelPending) await cancel();
  }
};
poll();
setInterval(() => {
  if (!document.hidden || modal.open) poll();
}, 3000);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) poll();
});
