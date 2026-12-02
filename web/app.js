'use strict';
// Estado de la vista. Los filtros viven en la URL (hash) para poder compartir y guardar búsquedas.
const CAMPOS = ['q', 'fuente', 'entidad', 'objeto', 'numero', 'contratista', 'depto', 'modalidad', 'estado',
  'tipo', 'min', 'max', 'desde', 'hasta', 'unspsc', 'abiertos'];
const CONTROLES = {
  q: 'q', fuente: 'c-fuente', entidad: 'c-entidad', objeto: 'c-objeto', numero: 'c-numero',
  contratista: 'c-contratista', depto: 'f-depto', modalidad: 'f-modalidad', estado: 'f-estado', tipo: 'f-tipo',
  min: 'f-min', max: 'f-max', desde: 'f-desde', hasta: 'f-hasta', unspsc: 'f-unspsc', abiertos: 'f-abiertos',
};
const PORTAL = { S1: 'SECOP I', S2: 'SECOP II' };
const $ = (id) => document.getElementById(id);
const estado = { filtros: {}, sort: 'fecha', dir: 'desc', page: 1, vista: 'todos', total: 0, size: 30 };
let filasActuales = [];

const guardado = {
  leer(clave, defecto) { try { return JSON.parse(localStorage.getItem(clave)) ?? defecto; } catch { return defecto; } },
  escribir(clave, valor) { try { localStorage.setItem(clave, JSON.stringify(valor)); } catch { /* sin almacenamiento */ } },
};
let seguimientos = new Set(guardado.leer('seguimientos', []));
let perfiles = guardado.leer('perfiles', []);

const nf = new Intl.NumberFormat('es-CO');
const pesos = (v) => (v == null ? '—' : '$ ' + nf.format(Math.round(v)));
const fecha = (v) => (v ? v.split('-').reverse().join('/') : '—');

function el(tag, attrs = {}, ...hijos) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') n.className = v; else if (k === 'text') n.textContent = v; else n.setAttribute(k, v);
  }
  for (const h of hijos) if (h != null) n.append(h);
  return n;
}

// ---------- URL <-> estado <-> controles ----------
function leerHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  estado.filtros = {};
  for (const c of CAMPOS) if (p.get(c)) estado.filtros[c] = p.get(c);
  estado.sort = p.get('sort') || 'fecha';
  estado.dir = p.get('dir') || 'desc';
  estado.page = Math.max(1, parseInt(p.get('page'), 10) || 1);
  estado.vista = p.get('vista') === 'seguimientos' ? 'seguimientos' : 'todos';
}
function escribirHash() {
  const p = new URLSearchParams(estado.filtros);
  if (estado.sort !== 'fecha') p.set('sort', estado.sort);
  if (estado.dir !== 'desc') p.set('dir', estado.dir);
  if (estado.page > 1) p.set('page', estado.page);
  if (estado.vista !== 'todos') p.set('vista', estado.vista);
  const h = p.toString();
  if (h !== location.hash.slice(1)) history.replaceState(null, '', h ? '#' + h : location.pathname);
}
function pintarControles() {
  for (const [campo, id] of Object.entries(CONTROLES)) {
    const c = $(id), v = estado.filtros[campo] || '';
    if (c.type === 'checkbox') c.checked = v === '1'; else c.value = v;
  }
  for (const b of document.querySelectorAll('.vistas button')) b.classList.toggle('activa', b.dataset.vista === estado.vista);
  for (const th of document.querySelectorAll('th[data-sort]')) {
    if (th.dataset.sort === estado.sort) th.setAttribute('aria-sort', estado.dir === 'asc' ? 'ascending' : 'descending');
    else th.removeAttribute('aria-sort');
  }
}
function leerControles() {
  estado.filtros = {};
  for (const [campo, id] of Object.entries(CONTROLES)) {
    const c = $(id), v = c.type === 'checkbox' ? (c.checked ? '1' : '') : c.value.trim();
    if (v) estado.filtros[campo] = v;
  }
}
function aplicar({ conservarPagina = false } = {}) {
  if (!conservarPagina) estado.page = 1;
  escribirHash();
  pintarControles();
  cargar();
}

// ---------- Datos ----------
let peticion = 0;
async function cargar() {
  const n = ++peticion;
  // En "Mis seguimientos" se muestran todos los procesos seguidos, sin aplicar los filtros.
  const p = new URLSearchParams(estado.vista === 'seguimientos' ? {} : estado.filtros);
  p.set('sort', estado.sort); p.set('dir', estado.dir); p.set('page', estado.page); p.set('size', estado.size);
  if (estado.vista === 'seguimientos') {
    if (!seguimientos.size) return pintarFilas({ total: 0, data: [] });
    p.set('ids', [...seguimientos].join(','));
  }
  $('conteo').textContent = 'Cargando…';
  try {
    const r = await fetch('/api/procesos?' + p);
    if (!r.ok) throw new Error(r.status);
    const datos = await r.json();
    if (n === peticion) pintarFilas(datos);
  } catch (e) {
    if (n === peticion) { $('filas').replaceChildren(filaVacia('No se pudo cargar la información. Intenta de nuevo.')); $('conteo').textContent = 'Error'; }
  }
}
function filaVacia(texto) {
  return el('tr', { class: 'vacio-tabla' }, el('td', { colspan: '12', text: texto }));
}
function botonSeguir(id) {
  const b = el('button', { class: 'seg', type: 'button', 'aria-pressed': String(seguimientos.has(id)), title: 'Seguir este proceso', text: seguimientos.has(id) ? '★' : '☆' });
  b.addEventListener('click', (ev) => {
    ev.stopPropagation();
    if (seguimientos.has(id)) seguimientos.delete(id); else seguimientos.add(id);
    guardado.escribir('seguimientos', [...seguimientos]);
    b.textContent = seguimientos.has(id) ? '★' : '☆';
    b.setAttribute('aria-pressed', String(seguimientos.has(id)));
    $('n-seg').textContent = seguimientos.size;
    if (estado.vista === 'seguimientos') cargar();
  });
  return b;
}
function pintarFilas({ total, data }) {
  estado.total = total; filasActuales = data;
  const paginas = Math.max(1, Math.ceil(total / estado.size));
  $('conteo').textContent = nf.format(total) + (total === 1 ? ' resultado' : ' resultados');
  $('pagina').textContent = `Página ${nf.format(estado.page)} de ${nf.format(paginas)}`;
  $('prev').disabled = estado.page <= 1; $('next').disabled = estado.page >= paginas;
  if (!data.length) {
    const msg = estado.vista === 'seguimientos' && !seguimientos.size
      ? 'Aún no sigues ningún proceso. Marca la estrella de una fila para verlo aquí.'
      : 'No hay procesos que coincidan con estos filtros.';
    return $('filas').replaceChildren(filaVacia(msg));
  }
  $('filas').replaceChildren(...data.map((p, i) => {
    const tr = el('tr', { tabindex: '0', 'data-i': i },
      el('td', {}, botonSeguir(p.id)),
      el('td', {}, el('span', { class: 'badge ' + p.fuente, text: PORTAL[p.fuente] || p.fuente })),
      el('td', { class: 'entidad', text: p.entidad || '—' }),
      el('td', { class: 'objeto' }, el('div', { text: p.objeto || p.titulo || '—' })),
      el('td', { class: 'num', text: pesos(p.cuantia) }),
      el('td', { class: 'modalidad', text: p.modalidad || '—' }),
      el('td', { text: p.numero || '—' }),
      el('td', { text: p.estado || '—' }),
      el('td', { class: 'fecha', text: fecha(p.fecha) }),
      el('td', { class: 'fecha', text: fecha(p.cierre) }),
      el('td', { text: [p.ciudad, p.depto].filter(Boolean).join(', ') || '—' }),
      el('td', { text: p.contratista || '—' }));
    return tr;
  }));
}
function abrirDetalle(p) {
  const filas = [
    ['Portal', PORTAL[p.fuente]], ['Entidad', p.entidad], ['Número', p.numero], ['Modalidad', p.modalidad],
    ['Tipo de contrato', p.tipo], ['Estado', p.estado], ['Cuantía', pesos(p.cuantia)],
    ['Publicación', fecha(p.fecha)], ['Recepción de ofertas', p.cierre ? fecha(p.cierre) : null],
    ['Ubicación', [p.ciudad, p.depto].filter(Boolean).join(', ')],
    ['UNSPSC', [p.unspsc, p.unspsc_nombre].filter(Boolean).join(' — ')],
    ['Contratista', p.contratista], ['Valor adjudicado', p.valor_adjudicado ? pesos(p.valor_adjudicado) : null],
  ].filter(([, v]) => v);
  const dl = el('dl');
  for (const [k, v] of filas) dl.append(el('dt', { text: k }), el('dd', { text: v }));
  const acciones = el('div', { class: 'acciones' });
  // Solo se enlaza a los portales oficiales de SECOP.
  if (p.url && /^https:\/\/([\w-]+\.)*(secop\.gov\.co|contratos\.gov\.co|colombiacompra\.gov\.co)\//.test(p.url)) {
    acciones.append(el('a', { class: 'boton', href: p.url, target: '_blank', rel: 'noopener noreferrer', text: 'Ver en ' + PORTAL[p.fuente] }));
  }
  $('d-cuerpo').replaceChildren(
    el('h3', { id: 'd-titulo', text: p.titulo && p.titulo !== p.objeto ? p.titulo : (p.entidad || 'Proceso') }),
    el('p', { class: 'sub', text: p.id.slice(3) }),
    el('p', { class: 'objeto-largo', text: p.objeto || '' }), dl, acciones);
  $('detalle').showModal();
}

// ---------- Perfiles ----------
function pintarPerfiles() {
  const ul = $('perfiles');
  if (!perfiles.length) return ul.replaceChildren(el('li', { class: 'vacio', text: 'Todavía no hay perfiles guardados.' }));
  ul.replaceChildren(...perfiles.map((pf, i) => {
    const aplicarBtn = el('button', { class: 'aplicar', type: 'button', title: 'Aplicar perfil', text: pf.nombre });
    aplicarBtn.addEventListener('click', () => { estado.filtros = { ...pf.filtros }; estado.vista = 'todos'; aplicar(); });
    const borrar = el('button', { class: 'borrar', type: 'button', 'aria-label': 'Borrar perfil ' + pf.nombre, text: '×' });
    borrar.addEventListener('click', () => {
      if (!confirm(`¿Borrar el perfil «${pf.nombre}»?`)) return;
      perfiles.splice(i, 1); guardado.escribir('perfiles', perfiles); pintarPerfiles();
    });
    return el('li', {}, aplicarBtn, borrar);
  }));
}

// ---------- Resumen y facetas ----------
async function cargarResumen() {
  try {
    const r = await (await fetch('/api/resumen')).json();
    $('r-total').textContent = nf.format(r.total);
    $('r-s1').textContent = nf.format(r.ultimo_dia_por_fuente.S1 || 0);
    $('r-s2').textContent = nf.format(r.ultimo_dia_por_fuente.S2 || 0);
    for (const s of document.querySelectorAll('.r-dia')) s.textContent = fecha(r.ultimo_dia);
    if (r.ultima_sync) $('sync').textContent = 'Actualizado ' + fecha(r.ultima_sync.slice(0, 10)) + ' ' + r.ultima_sync.slice(11, 16);
    const dias = [...new Set(r.por_dia.map((d) => d.fecha))];
    const porDia = Object.fromEntries(dias.map((d) => [d, { S1: 0, S2: 0 }]));
    for (const d of r.por_dia) porDia[d.fecha][d.fuente] = d.n;
    const max = Math.max(1, ...dias.map((d) => porDia[d].S1 + porDia[d].S2));
    const ancho = 300 / Math.max(1, dias.length), svg = $('chart'), NS = 'http://www.w3.org/2000/svg';
    svg.replaceChildren();
    dias.forEach((d, i) => {
      let y = 48;
      for (const f of ['S2', 'S1']) {
        const h = (porDia[d][f] / max) * 46;
        if (h <= 0) continue;
        y -= h;
        const rect = document.createElementNS(NS, 'rect');
        rect.setAttribute('x', (i * ancho + 0.5).toFixed(2)); rect.setAttribute('y', y.toFixed(2));
        rect.setAttribute('width', Math.max(0.5, ancho - 1).toFixed(2)); rect.setAttribute('height', h.toFixed(2));
        rect.setAttribute('class', 'bar-' + f.toLowerCase());
        const t = document.createElementNS(NS, 'title');
        t.textContent = `${fecha(d)}: ${nf.format(porDia[d][f])} en ${PORTAL[f]}`;
        rect.append(t); svg.append(rect);
      }
    });
  } catch { /* el resumen es accesorio; la tabla sigue funcionando */ }
}
async function cargarFacetas() {
  try {
    const f = await (await fetch('/api/facetas')).json();
    for (const [campo, id] of [['depto', 'f-depto'], ['modalidad', 'f-modalidad'], ['estado', 'f-estado'], ['tipo', 'f-tipo']]) {
      const sel = $(id);
      for (const o of f[campo] || []) sel.append(el('option', { value: o.valor, text: `${o.valor} (${nf.format(o.n)})` }));
    }
    pintarControles();
  } catch { /* sin facetas los filtros de texto siguen disponibles */ }
}

// ---------- Eventos ----------
let espera;
function alCambiar() { clearTimeout(espera); espera = setTimeout(() => { leerControles(); aplicar(); }, 350); }
for (const id of Object.values(CONTROLES)) {
  if (id === 'q') continue;
  $(id).addEventListener($(id).tagName === 'SELECT' || $(id).type === 'checkbox' || $(id).type === 'date' ? 'change' : 'input', alCambiar);
}
$('quick').addEventListener('submit', (ev) => { ev.preventDefault(); leerControles(); aplicar(); });
$('limpiar').addEventListener('click', () => { estado.filtros = {}; aplicar(); });
$('prev').addEventListener('click', () => { estado.page--; aplicar({ conservarPagina: true }); });
$('next').addEventListener('click', () => { estado.page++; aplicar({ conservarPagina: true }); });
for (const th of document.querySelectorAll('th[data-sort]')) {
  th.addEventListener('click', () => {
    if (estado.sort === th.dataset.sort) estado.dir = estado.dir === 'asc' ? 'desc' : 'asc';
    else { estado.sort = th.dataset.sort; estado.dir = 'desc'; }
    aplicar();
  });
}
for (const b of document.querySelectorAll('.vistas button')) {
  b.addEventListener('click', () => { estado.vista = b.dataset.vista; aplicar(); });
}
function abrirFila(ev) {
  const tr = ev.target.closest('tr[data-i]');
  if (tr && filasActuales[tr.dataset.i]) abrirDetalle(filasActuales[tr.dataset.i]);
}
$('filas').addEventListener('click', abrirFila);
$('filas').addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.matches('tr')) abrirFila(ev); });
$('nuevo-perfil').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const nombre = $('perfil-nombre').value.trim();
  if (!nombre) return;
  leerControles();
  perfiles = perfiles.filter((p) => p.nombre !== nombre).concat({ nombre, filtros: { ...estado.filtros } });
  guardado.escribir('perfiles', perfiles);
  $('perfil-nombre').value = '';
  pintarPerfiles();
});
window.addEventListener('hashchange', () => { leerHash(); pintarControles(); cargar(); });

leerHash();
pintarControles();
pintarPerfiles();
$('n-seg').textContent = seguimientos.size;
cargarResumen();
cargarFacetas().then(cargar);
