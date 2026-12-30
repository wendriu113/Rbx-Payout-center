'use strict';
// Tabelas e filtros da conta ativa. O navegador pagina os itens já lidos do SQLite.
let sort = 'recebido',
  direction = -1,
  byId,
  payments = [];
const indexes = { pagamentos: 0, historico: 0 };
const columns = {
  nome: 'Grupo',
  grupo_id: 'ID do grupo',
  quantidade: 'Pagamentos',
  recebido: 'Recebido',
  pendente: 'Pendente',
};
const robux =
  '<svg class="robux" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-label="Robux"><path d="M12 1.5 22 7v10l-10 5.5L2 17V7Z"/><path d="M9 9h6v6H9Z"/></svg>';
const picture = (g) =>
  g.icone_png
    ? '<img alt="" src="' + esc(g.icone_png) + '">'
    : '<span class="fallback">' + esc(g.nome.slice(0, 2)) + '</span>';
const groupName = (g) =>
  '<div class="name">' +
  picture(g) +
  esc(g.nome) +
  (g.grupo_id === summary.destaque ? '<span title="Grupo prioritário" class="star">★</span>' : '') +
  '</div>';
const cash = (n, cls) => '<span class="cash ' + cls + '">' + robux + fmt(n) + '</span>';
const dateCell = (s) =>
  '<td>' + esc(s.slice(0, 10).split('-').reverse().join('/')) + ' <time>' + esc(s.slice(11)) + '</time></td>';
const emptyRow = (n, msg) => '<tr><td class="none" colspan="' + n + '">' + msg + '</td></tr>';
function renderData(rows) {
  const gs = summary.grupos;
  byId = new Map(gs.map((g) => [g.grupo_id, g]));
  if (page === 'inicio') {
    const sum = (k) => gs.reduce((a, g) => a + g[k], 0);
    const metrics = [
      ['Recebido', 'circle-check', cash(sum('recebido'), 'green')],
      ['Pendente', 'clock-3', cash(sum('pendente'), 'yellow')],
      ['Pagamentos', 'wallet', fmt(sum('quantidade'))],
      ['Grupos', 'users', fmt(gs.length)],
    ];
    $('#metrics').innerHTML = metrics
      .map(
        ([label, i, v]) => '<article><div>' + icon(i) + label + '</div><strong>' + v + '</strong></article>',
      )
      .join('');
    groups();
  } else if (page === 'pagamentos') {
    payments = rows;
    const old = $('#group').value;
    $('#group').replaceChildren(new Option('Todos', ''), ...gs.map((g) => new Option(g.nome, g.grupo_id)));
    if (byId.has(Number(old))) $('#group').value = old;
    filter();
  } else {
    historyTable(rows);
  }
}
// A prioridade do grupo vem do servidor e permanece ao ordenar qualquer coluna.
function groups() {
  const q = norm($('#search').value);
  const rows = summary.grupos
    .filter((g) => norm(g.nome + ' ' + g.grupo_id).includes(q))
    .sort((a, b) => {
      const priority = Number(b.grupo_id === summary.destaque) - Number(a.grupo_id === summary.destaque);
      if (priority) return priority;
      return direction * (sort === 'nome' ? a.nome.localeCompare(b.nome, 'pt-BR') : a[sort] - b[sort]);
    });
  text('#count', rows.length);
  $('#cols').innerHTML = Object.entries(columns)
    .map(
      ([k, v]) =>
        '<th aria-sort="' +
        (k !== sort ? 'none' : direction > 0 ? 'ascending' : 'descending') +
        '"><button data-sort="' +
        k +
        '">' +
        v +
        (k === sort ? (direction > 0 ? ' ↑' : ' ↓') : '') +
        '</button></th>',
    )
    .join('');
  $('#groups').innerHTML =
    rows
      .map(
        (g) =>
          '<tr><td>' +
          groupName(g) +
          '</td><td>' +
          g.grupo_id +
          '</td><td>' +
          fmt(g.quantidade) +
          '</td><td>' +
          cash(g.recebido, 'green') +
          '</td><td>' +
          cash(g.pendente, 'yellow') +
          '</td></tr>',
      )
      .join('') || emptyRow(5, 'Nenhum grupo encontrado.');
}
$('#cols').onclick = (e) => {
  const key = e.target.closest('button')?.dataset.sort;
  if (!key) return;
  direction = key === sort ? -direction : key === 'nome' ? 1 : -1;
  sort = key;
  groups();
  $('[data-sort="' + key + '"]').focus();
};
$('#search').oninput = groups;
function paginate(rows, render, tbody, columns) {
  const size = 50,
    total = Math.max(1, Math.ceil(rows.length / size));
  const index = (indexes[page] = Math.min(indexes[page], total - 1));
  $(tbody).innerHTML =
    rows
      .slice(index * size, (index + 1) * size)
      .map(render)
      .join('') || emptyRow(columns, 'Nenhum registro encontrado.');
  const pager = $('#' + page + ' .pager');
  pager.innerHTML =
    '<button class="secondary" ' +
    (!index ? 'disabled' : '') +
    '>Anterior</button><span>' +
    fmt(index + 1) +
    ' de ' +
    fmt(total) +
    '</span><button class="secondary" ' +
    (index + 1 === total ? 'disabled' : '') +
    '>Próxima</button>';
  pager.querySelectorAll('button').forEach(
    (button, i) =>
      (button.onclick = () => {
        indexes[page] += i ? 1 : -1;
        paginate(rows, render, tbody, columns);
        $('#' + page + ' .sheet').scrollIntoView();
      }),
  );
}
// Some todos os pagamentos filtrados antes de separar a página visível.
function filter() {
  const [id, status, from, until, min, max] = ['group', 'status', 'from', 'until', 'min', 'max'].map(
    (k) => $('#' + k).value,
  );
  let received = 0,
    pending = 0;
  const rows = payments.filter(([dt, g, v, p]) => {
    const d = dt.slice(0, 10);
    if (
      (id && g !== +id) ||
      (status && p !== +status) ||
      (from && d < from) ||
      (until && d > until) ||
      (min && v < +min) ||
      (max && v > +max)
    )
      return false;
    if (p) pending += v;
    else received += v;
    return true;
  });
  $('#subtotal').innerHTML =
    '<strong>' +
    fmt(rows.length) +
    ' pagamentos</strong> Recebido ' +
    cash(received, 'green') +
    ' Pendente ' +
    cash(pending, 'yellow');
  paginate(
    rows,
    ([dt, id, v, p]) =>
      '<tr>' +
      dateCell(dt) +
      '<td>' +
      groupName(byId.get(id)) +
      '</td><td>Pagamento de grupo</td><td>' +
      fmt(v) +
      '</td><td class="' +
      (p ? 'yellow">Pendente' : 'green">Recebido') +
      '</td></tr>',
    '#payments',
    5,
  );
}
$('#filters').oninput = () => {
  indexes.pagamentos = 0;
  filter();
};
$('#filters').onsubmit = (e) => e.preventDefault();
$('#filters').onreset = () => {
  if (page === 'pagamentos')
    setTimeout(() => {
      indexes.pagamentos = 0;
      filter();
    }, 0);
};
function historyTable(historyRows) {
  paginate(
    historyRows,
    (r) =>
      '<tr>' +
      dateCell(r.horario) +
      '<td>' +
      esc(r.nome || 'Sem alterações') +
      '</td>' +
      ['novos', 'recebidos', 'pendentes', 'liberados', 'reabertos']
        .map((k) => '<td>' + fmt(r[k]) + '</td>')
        .join('') +
      '</tr>',
    '#history',
    7,
  );
}
for (const ext of ['pdf', 'csv'])
  $('#' + ext).onclick = async () => {
    const id = uid;
    try {
      const blob = await api(ext, id);
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = (ext === 'pdf' ? 'grupos-' : 'atualizacoes-') + id + '.' + ext;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    } catch (e) {
      notify(e.message);
    }
  };
