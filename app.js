const PDFJS = 'https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/legacy/build/';
const PAGE_SIZE = 100;
const $ = id => document.getElementById(id);
const trace = (step, info = {}) => console.debug('[dataco]', step, info);
const fault = (step, err) => console.error('[dataco]', step, err);

const el = (tag, props = {}, ...kids) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === 'data') Object.assign(node.dataset, value);
    else if (key.startsWith('aria-')) node.setAttribute(key, value);
    else node[key] = value;
  }
  node.append(...kids.filter(kid => kid != null));
  return node;
};

const rupiah = value => (value == null || value === '' ? '' : Number(value).toLocaleString('id-ID'));
const digits = text => {
  const clean = String(text ?? '').replace(/\D/g, '');
  return clean ? Number(clean) : null;
};
const dayText = iso => {
  if (!iso) return '';
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('id-ID', { day: 'numeric', month: 'short', year: 'numeric' });
};

const longDay = iso => {
  if (!iso) return '';
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('id-ID', { day: 'numeric', month: 'long', year: 'numeric' });
};
const readDay = text => {
  const hit = text.trim().match(/^(\d{1,2})[\s/.-]+([a-z]+|\d{1,2})[\s/.-]+(\d{4})$/i);
  if (!hit) return '';
  const [d, y] = [Number(hit[1]), Number(hit[3])];
  const m = Number(hit[2]) || MONTHS[hit[2].slice(0, 3).toLowerCase()];
  const day = new Date(y, m - 1, d);
  return m && day.getDate() === d && day.getMonth() === m - 1 ? `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}` : '';
};

const store = (() => {
  let opening;
  const open = () => opening ??= new Promise((resolve, reject) => {
    const req = indexedDB.open('dataco', 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore('co', { keyPath: 'id' });
      req.result.createObjectStore('file', { keyPath: 'id' });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => { opening = null; reject(req.error); };
  });
  const run = async (names, mode, work) => {
    const db = await open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(names, mode);
      const req = work(tx);
      tx.oncomplete = () => resolve(req?.result);
      tx.onerror = tx.onabort = () => reject(tx.error);
    });
  };
  return {
    list: () => run(['co'], 'readonly', tx => tx.objectStore('co').getAll()),
    file: id => run(['file'], 'readonly', tx => tx.objectStore('file').get(id)).then(row => row?.blob),
    save: (co, blob, replacedId) => run(['co', 'file'], 'readwrite', tx => {
      if (replacedId) {
        tx.objectStore('co').delete(replacedId);
        tx.objectStore('file').delete(replacedId);
      }
      if (blob) tx.objectStore('file').put({ id: co.id, blob });
      return tx.objectStore('co').put(co);
    }),
    remove: id => run(['co', 'file'], 'readwrite', tx => {
      tx.objectStore('co').delete(id);
      return tx.objectStore('file').delete(id);
    })
  };
})();

let pdfLib;
const loadPdf = async blob => {
  pdfLib ??= import(PDFJS + 'pdf.min.mjs').then(lib => {
    lib.GlobalWorkerOptions.workerSrc = PDFJS + 'pdf.worker.min.mjs';
    return lib;
  }).catch(err => { pdfLib = null; throw err; });
  const lib = await pdfLib;
  return lib.getDocument({ data: new Uint8Array(await blob.arrayBuffer()), isEvalSupported: false }).promise;
};

const readLines = async pdf => {
  const lines = [];
  for (let page = 1; page <= pdf.numPages; page++) {
    const sheet = await pdf.getPage(page);
    const { items } = await sheet.getTextContent();
    const rows = [];
    for (const item of items) {
      if (!item.str) continue;
      const part = { page, text: item.str, x: item.transform[4], y: item.transform[5], w: item.width, h: Math.abs(item.transform[3]) || 10 };
      const row = rows.find(r => Math.abs(r.y - part.y) < 1.6);
      if (row) row.parts.push(part);
      else if (item.str.trim()) rows.push({ page, y: part.y, parts: [part] });
    }
    sheet.cleanup();
    for (const row of rows.sort((a, b) => b.y - a.y)) {
      row.parts.sort((a, b) => a.x - b.x);
      row.text = joinParts(row.parts);
      row.parts = row.parts.filter(part => part.text.trim());
      if (!/^Made By\s+Checked/i.test(row.text)) lines.push(row);
    }
  }
  return lines;
};

const joinParts = parts => {
  let text = '';
  let end = null;
  for (const part of parts) {
    if (end != null && part.x - end > 3) text += ' ';
    text += part.text;
    end = part.x + part.w;
  }
  return text.replace(/\s+/g, ' ').trim();
};

const boxOf = parts => {
  if (!parts.length) return null;
  const page = parts[0].page;
  const same = parts.filter(part => part.page === page);
  const x = Math.min(...same.map(part => part.x));
  const y = Math.min(...same.map(part => part.y - part.h * .25));
  return {
    page, x, y,
    w: Math.max(...same.map(part => part.x + part.w)) - x,
    h: Math.max(...same.map(part => part.y + part.h * .85)) - y
  };
};

const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, mei: 5, may: 5, jun: 6, jul: 7, agu: 8, aug: 8, ags: 8, sep: 9, okt: 10, oct: 10, nov: 11, des: 12, dec: 12 };
const MONEY = /^-?\d{1,3}(\.\d{3})*$/;

const parseCo = lines => {
  const co = { noCo: '', tanggal: '', noQuo: '', noQuos: '', customer: '', alamatCustomer: '', proyek: '', alamatProyek: '', sales: '', lamaProduksi: null, total: null, termin: [], items: [], rincian: [] };
  const src = {};
  const put = (key, value, rows) => {
    if (!value) return;
    co[key] = value;
    src[key] = boxOf(rows.flatMap(row => row.parts));
  };

  const headAt = lines.findIndex(row => /\bDescription\b/i.test(row.text) && /\bQty\b/i.test(row.text));
  const head = lines.slice(0, headAt < 0 ? 25 : headAt).filter(row => row.page === 1);

  const dateAt = head.findIndex(row => /,\s*\d{1,2}\s+[a-z]+\s+\d{4}$/i.test(row.text));
  if (dateAt >= 0) {
    const [, d, m, y] = head[dateAt].text.match(/(\d{1,2})\s+([a-z]+)\s+(\d{4})$/i);
    put('tanggal', readDay(`${d} ${m} ${y}`), [head[dateAt]]);
  }

  const projectAt = head.findIndex(row => /^(Project|Proyek)\s*:/i.test(row.text));
  const coAt = head.findIndex(row => /^CO\s*No\b/i.test(row.text));
  const party = head.slice(dateAt + 1, projectAt >= 0 ? projectAt : Math.max(coAt, 0));
  if (party.length) {
    put('customer', party[0].text, [party[0]]);
    put('alamatCustomer', party.slice(1).map(row => row.text).join(' '), party.slice(1));
  }
  if (projectAt >= 0) {
    const place = head.slice(projectAt + 1, coAt > projectAt ? coAt : projectAt + 2);
    put('proyek', head[projectAt].text.replace(/^[^:]*:\s*/, ''), [head[projectAt]]);
    put('alamatProyek', place.map(row => row.text).join(' '), place);
  }

  let current = null;
  const refs = {};
  for (const row of coAt < 0 ? [] : head.slice(coAt)) {
    const hit = row.text.match(/^(CO|QUOS|Quo)\s*No\.?\s*:?\s*(.*)$/i);
    if (hit) {
      current = { co: 'noCo', quos: 'noQuos', quo: 'noQuo' }[hit[1].toLowerCase()];
      refs[current] = { text: hit[2], rows: [row] };
    } else if (current && row.text.includes('/')) {
      refs[current].text += ' ' + row.text;
      refs[current].rows.push(row);
    }
  }
  for (const [key, ref] of Object.entries(refs)) put(key, ref.text.trim(), ref.rows);

  const gambar = lines.flatMap(row => row.parts).find(part => part.text.trim() === 'Gambar');
  const sumAt = lines.findIndex(row => /^Subtotal\b/i.test(row.text));
  const totalAt = lines.findIndex(row => /^Total Price\b/i.test(row.text) && /\d$/.test(row.text));
  const lastMoney = parts => parts.filter(part => MONEY.test(part.text.trim())).sort((a, b) => b.x - a.x)[0];

  if (gambar && headAt >= 0) {
    const noEnd = gambar.x - 5;
    const codeEnd = gambar.x + gambar.w + 5;
    const parts = lines.slice(headAt + 1, sumAt > 0 ? sumAt : totalAt > 0 ? totalAt : undefined)
      .filter(row => row.page > gambar.page || row.y < gambar.y - 4)
      .flatMap(row => row.parts);
    const priceStart = Math.min(...parts.filter(part => part.text.trim() === 'Rp').map(part => part.x));
    let item = null;
    const blocks = [];
    for (const row of lines.slice(headAt + 1, sumAt > 0 ? sumAt : totalAt > 0 ? totalAt : undefined)) {
      if (row.page === gambar.page && row.y >= gambar.y - 4) continue;
      const first = row.parts[0];
      if (first.x < noEnd && /^\d+$/.test(first.text.trim())) blocks.push(item = { no: Number(first.text), rows: [] });
      item?.rows.push(row);
    }
    for (const block of blocks) {
      const all = block.rows.flatMap(row => row.parts);
      const code = block.rows.map(row => joinParts(row.parts.filter(part => part.x >= noEnd && part.x < codeEnd))).filter(Boolean);
      const desc = block.rows.map(row => joinParts(row.parts.filter(part => part.x >= codeEnd && part.x < priceStart)));
      const unit = code.find(text => /^\d+\s*Unit/i.test(text));
      const money = lastMoney(all.filter(part => part.x > priceStart));
      co.items.push({
        no: block.no,
        kode: code.filter(text => text !== unit).join(' '),
        unit: unit ? parseInt(unit, 10) : null,
        dimensi: desc.map(text => text.match(/^Dimension:\s*(.+)$/i)?.[1]).find(Boolean)?.toLowerCase() ?? '',
        total: money ? digits(money.text) : null,
        src: boxOf(all)
      });
    }
  }

  if (totalAt >= 0) {
    const money = lastMoney(lines[totalAt].parts);
    if (money) put('total', digits(money.text), [lines[totalAt]]);
    if (sumAt >= 0) {
      for (const row of lines.slice(sumAt, totalAt)) {
        const value = lastMoney(row.parts);
        const label = joinParts(row.parts.filter(part => part.text.trim() !== 'Rp' && !MONEY.test(part.text.trim())));
        if (value && label) co.rincian.push({ label, nilai: digits(value.text) });
      }
    }
  }

  const productionRow = lines.find(row => /Produksi\b.*\(\d+\)\s*hari/i.test(row.text));
  if (productionRow) put('lamaProduksi', Number(productionRow.text.match(/\((\d+)\)/)[1]), [productionRow]);

  const payAt = lines.findIndex(row => /Cara Pembayaran\s*:/i.test(row.text));
  if (payAt >= 0) {
    const rows = [];
    for (const row of lines.slice(payAt + 1)) {
      const hit = row.text.match(/^\W*(\d+(?:[.,]\d+)?)\s*%\s*(.*)$/);
      if (hit) co.termin.push({ persen: Number(hit[1].replace(',', '.')), ket: hit[2] });
      else if (/^[a-z]\.\s/.test(row.text) || /^Terima\s*kasih|^Hormat/i.test(row.text) || !co.termin.length) break;
      else co.termin.at(-1).ket += ' ' + row.text;
      rows.push(row);
    }
    src.termin = boxOf(rows.flatMap(row => row.parts));
  }

  const signAt = lines.findIndex(row => /^Hormat Kami/i.test(row.text));
  if (signAt >= 0) {
    const middle = lines[signAt].parts.find(part => /Menyetujui/i.test(part.text))?.x ?? 580;
    const name = lines.slice(signAt + 1).map(row => row.parts.filter(part => part.x < middle - 200)).find(parts => parts.length);
    if (name) put('sales', joinParts(name), [{ parts: name }]);
  }
  return { co, src };
};

const readCo = async blob => {
  const started = performance.now();
  const pdf = await loadPdf(blob);
  const result = parseCo(await readLines(pdf));
  trace('baca CO', { halaman: pdf.numPages, item: result.co.items.length, termin: result.co.termin.length, ms: Math.round(performance.now() - started) });
  return { pdf, ...result };
};

const hashOf = async blob => {
  if (!crypto.subtle) return null;
  const sum = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
  return Array.from(new Uint8Array(sum), byte => byte.toString(16).padStart(2, '0')).join('');
};

let rows = [];
let shown = PAGE_SIZE;
let now = null;
let waiting = [];
let batch = 0;
let route = '';
let watcher = null;

let toastTimer;
const toast = text => {
  $('toast').textContent = text;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 3600);
};

const ask = (text, choices) => new Promise(resolve => {
  const box = $('ask');
  box.querySelector('p').textContent = text;
  box.querySelector('div').replaceChildren(...choices.map(([value, label, look = '']) =>
    el('button', { type: 'button', className: 'btn ' + look, textContent: label, autofocus: value === 'simpan', onclick: () => box.close(value) })));
  box.returnValue = '';
  box.onclose = () => resolve(box.returnValue);
  box.showModal();
});

const refresh = async () => {
  rows = (await store.list()).sort((a, b) => (b.tanggal || '').localeCompare(a.tanggal || '') || b.disimpan - a.disimpan);
};

const windowPane = flip => {
  const pane = el('div', { className: 'pane' });
  pane.innerHTML = `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><rect width="100" height="100"/><polyline points="${flip ? '100,0 0,50 100,100' : '0,0 100,50 0,100'}"/></svg>`;
  return pane;
};

const drawList = () => {
  const main = $('list');
  $('search').hidden = $('pick').hidden = !rows.length;
  if (!rows.length) {
    main.replaceChildren(el('div', { className: 'empty' }, el('div', { className: 'frame' },
      windowPane(false),
      el('div', { className: 'pane mid' },
        el('p', { textContent: 'Tarik PDF CO ke sini' }),
        el('button', { type: 'button', className: 'btn main', textContent: 'Pilih file', onclick: () => $('file').click() })),
      windowPane(true))));
    return;
  }
  const words = $('search').value.toLowerCase().split(/\s+/).filter(Boolean);
  const found = rows.filter(co => {
    const text = [co.noCo, co.noQuo, co.noQuos, co.customer, co.proyek, co.alamatProyek, co.sales].join(' ').toLowerCase();
    return words.every(word => text.includes(word));
  });
  if (!found.length) {
    main.replaceChildren(el('div', { className: 'none', textContent: 'CO tidak ditemukan' }));
    return;
  }
  const body = el('tbody', {}, ...found.slice(0, shown).map(co => el('tr', { onclick: () => { location.hash = 'co/' + co.id; } },
    el('td', {}, el('a', { href: '#co/' + co.id, textContent: co.noCo })),
    el('td', { textContent: co.customer }),
    el('td', { textContent: co.proyek }),
    el('td', { className: 'day', textContent: dayText(co.tanggal) }),
    el('td', { className: 'num', textContent: 'Rp ' + rupiah(co.total) }))));
  main.replaceChildren(
    el('table', { className: 'co' },
      el('thead', {}, el('tr', {}, ...['No. CO', 'Customer', 'Proyek', 'Tanggal'].map(text => el('th', { textContent: text })), el('th', { className: 'num', textContent: 'Total' }))),
      body),
    ...(found.length > shown ? [el('div', { className: 'more' }, el('button', { type: 'button', className: 'btn', textContent: 'Tampilkan lagi', onclick: () => { shown += PAGE_SIZE; drawList(); } }))] : []));
};

const grow = area => {
  area.style.height = 'auto';
  area.style.height = area.scrollHeight + 2 + 'px';
};

const highlight = box => {
  document.querySelectorAll('.mark').forEach(node => node.remove());
  const page = box && $('sheet').querySelector(`[data-page="${box.page}"]`);
  if (!page) return;
  const [width, height] = [Number(page.dataset.w), Number(page.dataset.h)];
  const mark = el('div', { className: 'mark' });
  Object.assign(mark.style, {
    left: (box.x - 4) / width * 100 + '%',
    top: (height - box.y - box.h - 2) / height * 100 + '%',
    width: (box.w + 8) / width * 100 + '%',
    height: (box.h + 4) / height * 100 + '%'
  });
  page.append(mark);
  const sheet = $('sheet');
  if (!sheet.offsetParent) return;
  const offset = mark.getBoundingClientRect().top - sheet.getBoundingClientRect().top;
  if (offset < 40 || offset + mark.offsetHeight > sheet.clientHeight - 40) sheet.scrollTop += offset - Math.min(160, sheet.clientHeight / 4);
};

const showPdf = async pdf => {
  watcher?.disconnect();
  const sheet = $('sheet');
  sheet.replaceChildren();
  sheet.scrollTop = 0;
  if (!pdf) return;
  watcher = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      watcher.unobserve(entry.target);
      paint(pdf, entry.target).catch(err => fault('tampil halaman', err));
    }
  }, { root: matchMedia('(max-width: 920px)').matches ? null : sheet, rootMargin: '400px' });
  for (let number = 1; number <= pdf.numPages; number++) {
    const view = (await pdf.getPage(number)).getViewport({ scale: 1 });
    const page = el('div', { className: 'page', data: { page: number, w: view.width, h: view.height } });
    page.style.aspectRatio = `${view.width} / ${view.height}`;
    sheet.append(page);
    watcher.observe(page);
  }
};

const paint = async (pdf, holder) => {
  const page = await pdf.getPage(Number(holder.dataset.page));
  const width = Math.max(holder.clientWidth, 900) * Math.min(devicePixelRatio || 1, 2);
  const viewport = page.getViewport({ scale: width / Number(holder.dataset.w) });
  const canvas = el('canvas', { width: viewport.width, height: viewport.height });
  await page.render({ canvasContext: canvas.getContext('2d'), viewport }).promise;
  holder.prepend(canvas);
};

const terminValues = () => {
  const { termin, total } = now.co;
  const sum = termin.reduce((acc, row) => acc + (Number(row.persen) || 0), 0);
  const full = Math.abs(sum - 100) < .001;
  let left = total ?? 0;
  return {
    sum, full,
    values: termin.map((row, index) => {
      if (total == null) return null;
      const value = full && index === termin.length - 1 ? left : Math.round(total * (Number(row.persen) || 0) / 100);
      left -= value;
      return value;
    })
  };
};

const touch = () => { now.dirty = true; };

const field = (key, label, { area = false, day = false, money = false, number = false, look = '' } = {}) => {
  const value = now.co[key];
  const input = el(area ? 'textarea' : 'input', { name: key, className: look, value: money ? rupiah(value) : day ? longDay(value) : value ?? '' });
  if (area) input.rows = 1;
  if (money || number) input.inputMode = 'numeric';
  const wrap = el('label', { className: 'field' }, el('span', { textContent: label }), input);
  input.onfocus = () => highlight(now.src[key]);
  if (day) input.onblur = () => { if (now?.co.tanggal) input.value = longDay(now.co.tanggal); };
  input.oninput = () => {
    if (day) now.co[key] = readDay(input.value);
    else if (money) {
      const tail = input.value.slice(input.selectionStart).replace(/\D/g, '').length;
      now.co[key] = digits(input.value);
      input.value = rupiah(now.co[key]);
      let at = input.value.length;
      for (let count = 0; at > 0 && count < tail; at--) if (/\d/.test(input.value[at - 1])) count++;
      input.setSelectionRange(at, at);
      updateTermin();
    } else now.co[key] = number ? digits(input.value) : area ? input.value.replace(/\n/g, ' ') : input.value;
    if (area) grow(input);
    wrap.classList.remove('bad');
    wrap.querySelector('.warn')?.remove();
    touch();
  };
  return wrap;
};

const updateTermin = () => {
  const { sum, full, values } = terminValues();
  $('form').querySelectorAll('.term output').forEach((node, index) => { node.textContent = values[index] == null ? '' : 'Rp ' + rupiah(values[index]); });
  const note = $('form').querySelector('.termfoot .warn');
  if (note) note.textContent = now.co.termin.length && !full ? `Total ${sum.toLocaleString('id-ID')}%, harus 100%` : '';
};

const drawTermin = holder => {
  holder.replaceChildren(...now.co.termin.map((row, index) => el('div', { className: 'term' },
    el('span', { className: 'pct' }, el('input', {
      value: String(row.persen ?? '').replace('.', ','), inputMode: 'decimal', 'aria-label': 'Persen',
      onfocus: () => highlight(now.src.termin),
      oninput: event => { row.persen = Number(event.target.value.replace(',', '.')) || 0; updateTermin(); touch(); }
    })),
    el('input', {
      value: row.ket, 'aria-label': 'Keterangan termin',
      onfocus: () => highlight(now.src.termin),
      oninput: event => { row.ket = event.target.value; touch(); }
    }),
    el('output'),
    el('button', {
      type: 'button', className: 'drop', textContent: '×', 'aria-label': 'Hapus termin',
      onclick: () => { now.co.termin.splice(index, 1); drawTermin(holder); touch(); }
    }))));
  updateTermin();
};

const drawForm = () => {
  const { co } = now;
  const pair = (...kids) => el('div', { className: 'pair' }, ...kids);
  const terms = el('div');
  const form = $('form');
  const itemSum = co.items.reduce((acc, item) => acc + (item.total ?? 0), 0);
  const subtotal = co.rincian[0]?.nilai;
  form.replaceChildren(
    pair(field('noCo', 'No. CO'), field('tanggal', 'Tanggal', { day: true })),
    field('noQuo', 'No. Quo', { area: true }),
    field('noQuos', 'No. QUOS', { area: true }),
    field('customer', 'Customer'),
    field('alamatCustomer', 'Alamat customer', { area: true }),
    field('proyek', 'Proyek'),
    field('alamatProyek', 'Alamat proyek', { area: true }),
    pair(field('sales', 'Sales'), field('lamaProduksi', 'Produksi (hari kerja)', { number: true })),
    field('total', 'Total (Rp)', { money: true, look: 'total' }),
    el('h2', { textContent: 'Termin' }),
    terms,
    el('div', { className: 'termfoot' },
      el('button', {
        type: 'button', className: 'btn bare', textContent: 'Tambah termin',
        onclick: () => {
          const { sum } = terminValues();
          co.termin.push({ persen: Math.max(0, 100 - sum), ket: '' });
          drawTermin(terms);
          terms.lastElementChild.querySelectorAll('input')[1].focus();
          touch();
        }
      }),
      el('span', { className: 'warn', role: 'status' })),
    co.items.length ? el('details', {},
      el('summary', { textContent: `${co.items.length} item` }),
      subtotal != null && Math.abs(itemSum - subtotal) > co.items.length ? el('span', { className: 'warn', textContent: `Jumlah item selisih Rp ${rupiah(Math.abs(itemSum - subtotal))} dari subtotal` }) : null,
      el('table', { className: 'items' },
        el('thead', {}, el('tr', {}, ...['Kode', 'Unit', 'Dimensi', 'Total (Rp)'].map(text => el('th', { textContent: text })))),
        el('tbody', {},
          ...co.items.map((item, index) => el('tr', { data: { src: index }, onclick: () => highlight(item.src) },
            el('td', { textContent: item.kode }), el('td', { textContent: item.unit ?? '' }),
            el('td', { textContent: item.dimensi }), el('td', { textContent: rupiah(item.total) }))),
          ...co.rincian.map(row => el('tr', {}, el('td', { colSpan: 3, textContent: row.label }), el('td', { textContent: rupiah(row.nilai) })))))) : '');
  drawTermin(terms);
  form.querySelectorAll('textarea').forEach(grow);
  form.scrollTop = 0;
};

const setTab = tab => {
  $('edit').dataset.tab = tab;
  document.querySelectorAll('.tabs button').forEach(node => node.setAttribute('aria-pressed', node.dataset.tab === tab));
  if (tab === 'data') $('form').querySelectorAll('textarea').forEach(grow);
};

const showEditor = async next => {
  if (now?.url) URL.revokeObjectURL(now.url);
  now?.pdf?.destroy();
  now = { dirty: false, src: {}, ...next };
  now.url = now.blob && URL.createObjectURL(now.blob);
  $('listBar').hidden = $('list').hidden = true;
  $('editBar').hidden = $('edit').hidden = false;
  $('queue').textContent = now.fresh && batch > 1 ? `${batch - waiting.length} dari ${batch}` : '';
  $('remove').hidden = !!now.fresh;
  $('skip').hidden = !(now.fresh && waiting.length);
  $('save').textContent = now.fresh && waiting.length ? 'Simpan dan lanjut' : 'Simpan';
  $('open').hidden = !now.url;
  if (now.url) $('open').href = now.url;
  setTab('data');
  drawForm();
  await showPdf(now.pdf);
};

const showList = () => {
  watcher?.disconnect();
  if (now?.url) URL.revokeObjectURL(now.url);
  now?.pdf?.destroy();
  now = null;
  waiting = [];
  batch = 0;
  $('sheet').replaceChildren();
  $('listBar').hidden = $('list').hidden = false;
  $('editBar').hidden = $('edit').hidden = true;
  drawList();
};

const go = hash => {
  route = hash;
  history.pushState(null, '', hash ? '#' + hash : location.pathname + location.search);
  return render();
};

const render = async () => {
  if (route === 'baru' && now?.fresh) return;
  const id = route.startsWith('co/') ? route.slice(3) : null;
  const co = id && rows.find(row => row.id === id);
  if (!co) {
    if (route) { route = ''; history.replaceState(null, '', location.pathname + location.search); }
    return showList();
  }
  $('busy').hidden = false;
  try {
    const blob = await store.file(id);
    const pdf = blob ? await loadPdf(blob) : null;
    await showEditor({ co: structuredClone(co), src: co.src ?? {}, blob, pdf });
  } catch (err) {
    fault('buka CO', err);
    await showEditor({ co: structuredClone(co), src: {} });
    toast('PDF gagal dibuka. Coba lagi.');
  } finally {
    $('busy').hidden = true;
  }
};

const leave = async () => {
  if (!now || !(now.dirty || now.fresh)) return true;
  const answer = await ask(now.fresh ? 'CO ini belum disimpan.' : 'Perubahan belum disimpan.', [['buang', 'Buang', 'risk'], ['simpan', 'Simpan', 'main']]);
  if (answer === 'simpan') return save(true);
  return answer === 'buang';
};

const nextFile = async () => {
  while (waiting.length) {
    const file = waiting.shift();
    $('busy').hidden = false;
    try {
      const hash = await hashOf(file);
      const known = hash && rows.find(row => row.hash === hash);
      if (known) {
        toast(`${known.noCo} sudah ada`);
        if (batch === 1) return await go('co/' + known.id);
        continue;
      }
      const { pdf, co, src } = await readCo(file);
      const kosong = !co.noCo;
      await showEditor({ co: { id: Array.from(crypto.getRandomValues(new Uint8Array(12)), byte => byte.toString(16).padStart(2, '0')).join(''), hash, ...co }, src, blob: file, pdf, fresh: true });
      route = 'baru';
      if (location.hash !== '#baru') history.pushState(null, '', '#baru');
      if (kosong) toast('Isi PDF tidak terbaca. Isi datanya manual.');
      return;
    } catch (err) {
      fault('baca file', err);
      toast(navigator.onLine ? `${file.name} gagal dibaca` : 'Koneksi internet terputus');
    } finally {
      $('busy').hidden = true;
    }
  }
  await go('');
};

const addFiles = async list => {
  const files = [...list].filter(file => file.type === 'application/pdf' || /\.pdf$/i.test(file.name));
  if (!files.length) return toast('Pilih file PDF');
  if (!(await leave())) return;
  waiting = files;
  batch = files.length;
  trace('upload', { file: files.length });
  await nextFile();
};

const NEED = { noCo: 'Isi No. CO', tanggal: 'Isi tanggal, contoh 21/8/2026', customer: 'Isi customer', proyek: 'Isi proyek', total: 'Isi total' };
const save = async stay => {
  const { co, src, blob, fresh } = now;
  for (const key of ['noCo', 'noQuo', 'noQuos', 'customer', 'alamatCustomer', 'proyek', 'alamatProyek', 'sales']) co[key] = String(co[key] ?? '').trim();
  $('form').querySelectorAll('.field .warn').forEach(node => node.remove());
  const missing = Object.keys(NEED).filter(key => !co[key]);
  for (const key of missing) {
    const wrap = $('form').elements[key].closest('.field');
    wrap.classList.add('bad');
    wrap.append(el('span', { className: 'warn', textContent: NEED[key] }));
  }
  if (missing.length) {
    setTab('data');
    $('form').elements[missing[0]].focus();
    return false;
  }
  if (co.termin.length && !terminValues().full) {
    setTab('data');
    $('form').querySelector('.term input').focus();
    return false;
  }
  const key = text => text.replace(/\s+/g, '').toUpperCase();
  const twin = rows.find(row => row.id !== co.id && key(row.noCo) === key(co.noCo));
  if (twin && await ask(`${co.noCo} sudah ada. Ganti dengan yang ini?`, [['', 'Batal'], ['ganti', 'Ganti', 'main']]) !== 'ganti') return false;
  $('save').disabled = true;
  try {
    await store.save({ ...co, src, disimpan: Date.now() }, fresh ? blob : null, twin?.id);
    await refresh();
    trace('simpan', { id: co.id, ganti: !!twin });
    now.dirty = now.fresh = false;
    toast(`${co.noCo} tersimpan`);
    if (!stay) {
      if (waiting.length) await nextFile();
      else await go('');
    }
    return true;
  } catch (err) {
    fault('simpan', err);
    toast(err?.name === 'QuotaExceededError' ? 'Penyimpanan browser penuh' : 'Gagal menyimpan. Coba lagi.');
    return false;
  } finally {
    $('save').disabled = false;
  }
};

$('pick').onclick = () => $('file').click();
$('file').onchange = event => {
  const files = [...event.target.files];
  event.target.value = '';
  if (files.length) addFiles(files);
};
$('search').oninput = () => { shown = PAGE_SIZE; drawList(); };
$('save').onclick = () => save();
$('skip').onclick = () => nextFile();
$('back').onclick = async () => { if (await leave()) await go(''); };
$('remove').onclick = async () => {
  const { id, noCo } = now.co;
  if (await ask(`Hapus ${noCo}?`, [['', 'Batal'], ['hapus', 'Hapus', 'main risk']]) !== 'hapus') return;
  try {
    await store.remove(id);
    await refresh();
    now.dirty = false;
    await go('');
    toast(`${noCo} dihapus`);
  } catch (err) {
    fault('hapus', err);
    toast('Gagal menghapus. Coba lagi.');
  }
};
$('form').onsubmit = event => { event.preventDefault(); save(); };
document.querySelectorAll('.tabs button').forEach(node => { node.onclick = () => setTab(node.dataset.tab); });

document.addEventListener('keydown', event => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && now) {
    event.preventDefault();
    if (!$('ask').open && !$('save').disabled) save();
  }
});
const carriesFile = event => event.dataTransfer?.types.includes('Files');
document.addEventListener('dragover', event => {
  if (!carriesFile(event)) return;
  event.preventDefault();
  $('dropper').hidden = false;
});
document.addEventListener('dragleave', event => { if (!event.relatedTarget) $('dropper').hidden = true; });
document.addEventListener('drop', event => {
  if (!carriesFile(event)) return;
  event.preventDefault();
  $('dropper').hidden = true;
  if (!$('ask').open) addFiles(event.dataTransfer.files);
});
window.addEventListener('resize', () => $('form').querySelectorAll('textarea').forEach(grow));
window.addEventListener('beforeunload', event => { if (now?.dirty || now?.fresh) event.preventDefault(); });
window.addEventListener('popstate', async () => {
  const target = location.hash.slice(1);
  if (target === route) return;
  if (now?.dirty || now?.fresh) {
    history.pushState(null, '', '#' + route);
    if (!(await leave())) return;
    return go(target === 'baru' ? '' : target);
  }
  route = target;
  render();
});

try {
  await refresh();
  route = location.hash.slice(1);
  await render();
} catch (err) {
  fault('mulai', err);
  drawList();
  toast('Browser ini tidak bisa menyimpan data');
}