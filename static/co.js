import { $, api, el, isian, jejak, kabar, tanya } from 'umum';

const { co: awal, master } = JSON.parse($('data').textContent);
const form = $('isian');
const kolom = form.elements;
let co = awal;
let antre = {};
let jam = 0;
let kirim = null;
const tanpaAlamat = new Set();

const angka = n => (n == null || n === '' ? '' : Number(n).toLocaleString('id-ID'));
const digit = teks => { const d = String(teks ?? '').replace(/\D/g, ''); return d ? Number(d) : null; };
const persen = p => String(p ?? '').replace('.', ',');
const hari = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d).toLocaleDateString('id-ID', { day: 'numeric', month: 'long', year: 'numeric' }); };
const BULAN = ['jan', 'feb', 'mar', 'apr', 'mei', 'jun', 'jul', 'agu', 'sep', 'okt', 'nov', 'des'];
const bacaHari = teks => {
  const m = teks.trim().match(/^(\d{1,2})[\s/.-]+([a-z]+|\d{1,2})[\s/.-]+(\d{4})$/i);
  if (!m) return '';
  const [d, y] = [Number(m[1]), Number(m[3])];
  const b = Number(m[2]) || BULAN.indexOf(m[2].slice(0, 3).toLowerCase()) + 1;
  const t = new Date(y, b - 1, d);
  return b && y > 1999 && t.getDate() === d && t.getMonth() === b - 1 ? `${y}-${String(b).padStart(2, '0')}-${String(d).padStart(2, '0')}` : '';
};
const tulis = { nilai: angka, tgl_co: v => v && hari(v), tgl_spk: v => v && hari(v) };
const wadah = nama => nama === 'termin' ? $('termin') : form.querySelector(`[data-nama="${nama}"]`) ?? kolom[nama]?.closest?.('.field');
const masukan = nama => {
  if (nama === 'no_spk') return kolom.tgl_spk;
  if (nama === 'termin') return $('termin').querySelector('input');
  const x = kolom[nama];
  return x instanceof RadioNodeList ? [...x].find(r => r.checked) ?? x[0] : x;
};
const tinggi = x => { x.style.height = 'auto'; x.style.height = x.scrollHeight + 2 + 'px'; };

const pilihanMaster = () => {
  const teks = {
    penandatangan: m => `${m.sapaan} ${m.nama}, ${m.jabatan}`,
    rekening: m => `${m.nama}, ${m.bank} ${m.nomor}`,
    sales: m => `${m.sapaan} ${m.nama}`
  };
  for (const [nama, susun] of Object.entries(teks)) {
    kolom[nama].replaceChildren(
      ...(master[nama].some(m => m.id_master === co.isi[nama]) ? [] : [el('option', { value: '', textContent: 'Pilih' })]),
      ...master[nama].map(m => el('option', { value: m.id_master, textContent: susun(m) })));
    kolom[nama].value = co.isi[nama] ?? '';
  }
};

const samaPola = p => p.termin.length === co.isi.termin.length && p.termin.every((t, i) => Number(t.persen) === Number(co.isi.termin[i].persen) && t.id === co.isi.termin[i].id && t.en === co.isi.termin[i].en);
const tandaiPola = () => {
  const cocok = master.pola.find(samaPola);
  [...$('pola').children].forEach(x => x.setAttribute('aria-pressed', x.dataset.pola === String(cocok?.id_master ?? '')));
  const jumlah = co.isi.termin.reduce((a, t) => a + (Number(t.persen) || 0), 0);
  $('simpanPola').hidden = !!cocok || Math.abs(jumlah - 100) > .001 || co.isi.termin.some(t => !t.id || !t.en || !(Number(t.persen) > 0));
};
const gambarPola = () => {
  $('pola').replaceChildren(...master.pola.map(p => el('button', {
    type: 'button', textContent: p.nama, data: { pola: p.id_master },
    onclick: () => { co.isi.termin = structuredClone(p.termin); gambarTermin(); sorot('termin'); ubah({ termin: co.isi.termin }, 0); }
  })), el('button', { type: 'button', textContent: 'Custom', data: { pola: '' }, onclick: () => $('termin').querySelector('input')?.select() }));
  tandaiPola();
};

const hitungTermin = () => {
  const { termin, nilai } = co.isi;
  const jumlah = termin.reduce((a, t) => a + (Number(t.persen) || 0), 0);
  const pas = Math.abs(jumlah - 100) < .001;
  let sisa = nilai ?? 0;
  $('termin').querySelectorAll('output').forEach((x, i) => {
    const bagian = pas && i === termin.length - 1 ? sisa : Math.round((nilai ?? 0) * (Number(termin[i].persen) || 0) / 100);
    sisa -= bagian;
    x.textContent = nilai ? angka(bagian) : '';
  });
  const nada = ['#16a34a', '#5cc585', '#9bdcb4', '#c9edd6'];
  $('bilah').replaceChildren(...termin.map((t, i) => el('span', { style: `flex: ${Math.max(Number(t.persen) || 0, 0)} 0 0; background: ${nada[Math.min(i, 3)]}` })),
    ...(jumlah < 99.999 ? [el('span', { className: 'sisa', style: `flex: ${100 - jumlah} 0 0` })] : []));
  tandaiPola();
  $('jumlah').textContent = !termin.length ? '' : !pas ? `Total ${persen(jumlah)}%, harus 100%` : termin.some(t => !(Number(t.persen) > 0)) ? 'Isi persennya' : '';
  return jumlah;
};

const gambarTermin = () => {
  const ubahTermin = (i, isi) => { Object.assign(co.isi.termin[i], isi); hitungTermin(); ubah({ termin: co.isi.termin }); };
  $('termin').replaceChildren(...co.isi.termin.map((t, i) => {
    const dikenal = master.termin.some(m => m.id_master === t.kalimat);
    const pilih = el('select', {
      'aria-label': 'Waktu bayar', onfocus: () => sorot('termin'),
      onchange: e => {
        const m = master.termin.find(x => x.id_master === Number(e.target.value));
        ubahTermin(i, m ? { kalimat: m.id_master, id: m.id, en: m.en, dp: !!m.dp } : { kalimat: null, dp: false });
        gambarTermin();
        if (!m) $('termin').children[i].querySelector('.lain')?.focus();
      }
    }, ...master.termin.map(m => el('option', { value: m.id_master, textContent: m.nama })), el('option', { value: '', textContent: 'Lainnya' }));
    pilih.value = dikenal ? t.kalimat : '';
    const lain = (nama, contoh) => el('input', {
      className: 'lain', value: t[nama], placeholder: contoh, 'aria-label': contoh, onfocus: () => sorot('termin'),
      oninput: e => ubahTermin(i, { [nama]: e.target.value })
    });
    return el('div', { className: 'baris' },
      el('span', { className: 'persen' }, el('input', {
        value: persen(t.persen), inputMode: 'decimal', 'aria-label': 'Persen', onfocus: () => sorot('termin'),
        oninput: e => ubahTermin(i, { persen: Number(e.target.value.replace(',', '.')) || 0 })
      })),
      pilih,
      el('output'),
      el('button', {
        type: 'button', className: 'buang', textContent: '×', 'aria-label': 'Hapus termin',
        onclick: () => { co.isi.termin.splice(i, 1); gambarTermin(); ubah({ termin: co.isi.termin }); }
      }),
      !dikenal && lain('id', 'sebelum barang dikirim'),
      !dikenal && lain('en', 'before goods delivered at site'));
  }));
  hitungTermin();
};

const gambarSaran = () => {
  form.querySelectorAll('.saran').forEach(x => x.remove());
  for (const [nama, daftar] of Object.entries(co.pilihan)) {
    for (const { asal, nilai } of daftar) {
      const teks = nama === 'nilai' ? 'Rp ' + angka(nilai) : nama === 'tgl_co' ? hari(nilai) : nilai;
      wadah(nama)?.append(el('button', {
        type: 'button', className: 'saran', title: teks,
        onclick: e => { e.preventDefault(); co.isi[nama] = nilai; isiForm([nama]); ubah({ [nama]: nilai }, 0); }
      }, el('b', { textContent: asal }), el('span', { textContent: teks }), el('em', { textContent: 'Pakai' })));
    }
  }
};

const gambarStatus = () => {
  form.querySelectorAll('.perlu').forEach(x => x.classList.remove('perlu'));
  co.kurang.forEach(nama => nama !== 'termin' && wadah(nama)?.classList.add('perlu'));
  const badan = co.isi.jenis !== 'perorangan';
  form.querySelector('[data-badan]').hidden = !badan;
  $('labelBadan').textContent = `Nama ${co.isi.jenis}`;
  $('judul').replaceChildren(co.isi.no_co || 'Tanpa nomor', el('span', { textContent: badan ? `${co.isi.jenis}. ${co.isi.perusahaan}` : co.isi.nama }));
  if (co.isi.rekening && !co.kedudukan) tanpaAlamat.add(co.isi.rekening);
  $('kedudukan').hidden = !tanpaAlamat.has(co.isi.rekening);
  $('kedudukan').firstElementChild.textContent = `Alamat ${master.rekening.find(m => m.id_master === co.isi.rekening)?.nama ?? 'pihak kedua'}`;
  if (document.activeElement !== kolom.kedudukan) { kolom.kedudukan.value = co.kedudukan; tinggi(kolom.kedudukan); }
  $('noSpk').textContent = co.no_spk;
  $('salesJabatan').replaceChildren($('salesJabatan').firstElementChild, ...[...new Set(['Senior Sales', 'Sales', co.sales_jabatan])].map(v =>
    el('label', {}, el('input', { type: 'radio', name: 'sales_jabatan', value: v, checked: v === co.sales_jabatan }), v)));
  document.querySelectorAll('.isian section').forEach((x, i) => {
    const ada = !!x.querySelector('.perlu') || (co.kurang.includes('termin') && x.contains($('termin')));
    x.classList.toggle('kurang', ada);
    $('bagian').children[i]?.classList.toggle('kurang', ada);
  });
  $('unduhWord').classList.toggle('belum', !!co.kurang.length);
  $('unduhWord').textContent = co.kurang.length ? `Lengkapi ${co.kurang.length} isian` : 'Unduh Word';
  $('unduhPdf').hidden = !!co.kurang.length;
};

const isiForm = hanya => {
  for (const [nama, nilai] of Object.entries(co.isi)) {
    if (hanya && !hanya.includes(nama)) continue;
    const x = kolom[nama];
    if (!x || ['penandatangan', 'rekening', 'sales', 'sales_jabatan'].includes(nama)) continue;
    if (x instanceof RadioNodeList) x.forEach(r => { r.checked = r.value === nilai; });
    else if (x !== document.activeElement || hanya) x.value = (tulis[nama] ?? (v => v ?? ''))(nilai) ?? '';
  }
  if (!hanya || hanya.includes('termin')) gambarTermin();
  if (!hanya) gambarPola();
  if (!hanya) { kolom.no_so.value = co.no_so; pilihanMaster(); }
  hitungTermin();
  form.querySelectorAll('textarea').forEach(tinggi);
};

const terima = (baru, penuh) => {
  const lama = co.isi;
  co = { ...baru, isi: { ...baru.isi, ...antre } };
  if (penuh) isiForm();
  else isiForm(Object.keys(co.isi).filter(k => k !== 'termin' && !(k in antre) && JSON.stringify(co.isi[k]) !== JSON.stringify(lama[k]) && masukan(k) !== document.activeElement));
  gambarSaran();
  gambarStatus();
};

const simpan = async () => {
  clearTimeout(jam);
  jam = 0;
  if (kirim) await kirim.catch(() => {});
  if (!Object.keys(antre).length) return;
  const isi = antre;
  antre = {};
  $('status').textContent = 'Menyimpan';
  kirim = api('PATCH', '/api/co/' + co.id, isi);
  try {
    const baru = await kirim;
    form.querySelectorAll('.field .salah').forEach(x => x.remove());
    terima(baru);
    $('status').textContent = 'Tersimpan';
    lihat();
  } catch (e) {
    if (e.field && kolom[e.field]) {
      const tempat = kolom[e.field].closest('.field');
      tempat.querySelector('.salah')?.remove();
      tempat.append(el('span', { className: 'salah', role: 'alert', textContent: e.message }));
      $('status').textContent = '';
    } else {
      antre = { ...isi, ...antre };
      $('status').textContent = 'Belum tersimpan';
      kabar(e.message);
    }
    throw e;
  } finally {
    kirim = null;
  }
};

const ubah = (isi, tunda = 300) => {
  Object.assign(antre, structuredClone(isi));
  clearTimeout(jam);
  jam = setTimeout(() => simpan().catch(() => {}), tunda);
};

form.addEventListener('input', e => {
  const { name, value } = e.target;
  if (!name || name === 'no_so' || e.target.closest('#termin')) return;
  if (name === 'jenis') return ubah({ jenis: value }, 0);
  if (name === 'nilai') {
    const ekor = value.slice(e.target.selectionStart).replace(/\D/g, '').length;
    co.isi.nilai = digit(value);
    e.target.value = angka(co.isi.nilai);
    let di = e.target.value.length;
    for (let n = 0; di > 0 && n < ekor; di--) if (/\d/.test(e.target.value[di - 1])) n++;
    e.target.setSelectionRange(di, di);
    hitungTermin();
    return ubah({ nilai: co.isi.nilai });
  }
  if (e.target.tagName === 'TEXTAREA') tinggi(e.target);
  if (name === 'kedudukan') { tinggi(e.target); return ubah({ kedudukan: value }); }
  if (name === 'tgl_co' || name === 'tgl_spk') {
    const iso = bacaHari(value);
    if (iso) { co.isi[name] = iso; ubah({ [name]: iso }); }
    return;
  }
  const isi = ['penandatangan', 'rekening', 'sales'].includes(name) ? Number(value) || null : value;
  tampilLangsung(name, value);
  co.isi[name] = isi;
  ubah({ [name]: isi }, e.target.tagName === 'SELECT' || e.target.type === 'radio' ? 0 : undefined);
});
form.addEventListener('focusin', e => {
  if (!e.target.closest('#termin') && e.target.name) sorot(e.target.name);
});
form.addEventListener('focusout', e => {
  if (['tgl_co', 'tgl_spk'].includes(e.target.name)) e.target.value = tulis.tgl_co(co.isi[e.target.name]) || '';
});
form.querySelectorAll('.tanggal').forEach(x => {
  const [teks, pilih] = [x.querySelector('[name]'), x.querySelector('.pemilih')];
  x.querySelector('.kalender').onclick = () => { pilih.value = co.isi[teks.name]; pilih.showPicker?.(); };
  pilih.onchange = () => { if (pilih.value) { teks.value = hari(pilih.value); co.isi[teks.name] = pilih.value; ubah({ [teks.name]: pilih.value }, 0); } };
});
form.onsubmit = e => e.preventDefault();

$('tambahTermin').onclick = () => {
  const jumlah = hitungTermin();
  const m = co.isi.termin.length ? master.termin.find(x => !co.isi.termin.some(t => t.kalimat === x.id_master)) : master.termin[0];
  co.isi.termin.push({ persen: Math.max(0, 100 - jumlah), kalimat: m?.id_master ?? null, id: m?.id ?? '', en: m?.en ?? '', dp: !!m?.dp });
  gambarTermin();
  ubah({ termin: co.isi.termin });
  $('termin').lastElementChild.querySelector('input').select();
};

$('simpanPola').onclick = () => tanya('Simpan sebagai opsi', [isian('nama', 'Nama', { value: co.isi.termin.map(t => persen(t.persen)).join('/') })], [['Batal', ''], ['Simpan', 'utama', async f => {
  master.pola = (await api('POST', '/api/master/pola', { nama: f.elements.nama.value, termin: co.isi.termin })).pola;
  gambarPola();
}]]);

const opsi = $('opsiJabatan');
let disorot = -1;
const tutupOpsi = () => { opsi.hidden = true; disorot = -1; kolom.jabatan.setAttribute('aria-expanded', 'false'); };
const bukaOpsi = saring => {
  const teks = kolom.jabatan.value.trim();
  const sama = m => m.nama.toLowerCase() === teks.toLowerCase();
  const pilih = v => { kolom.jabatan.value = v; kolom.jabatan.dispatchEvent(new Event('input', { bubbles: true })); tutupOpsi(); };
  const tambah = async () => {
    pilih(teks);
    try {
      master.jabatan = (await api('POST', '/api/master/jabatan', { nama: teks })).jabatan;
      kabar(`${teks} ditambahkan`);
    } catch (e) {
      kabar(e.message);
    }
  };
  opsi.replaceChildren(...master.jabatan.filter(m => !saring || m.nama.toLowerCase().includes(teks.toLowerCase())).map(m =>
    el('button', { type: 'button', tabIndex: -1, role: 'option', 'aria-selected': sama(m), textContent: m.nama, onclick: () => pilih(m.nama) })),
  ...(teks && !master.jabatan.some(sama) ? [el('button', { type: 'button', tabIndex: -1, role: 'option', className: 'tambah', textContent: `Tambah “${teks}”`, onclick: tambah })] : []));
  disorot = -1;
  opsi.hidden = !opsi.children.length;
  opsi.scrollIntoView({ block: 'nearest' });
  kolom.jabatan.setAttribute('aria-expanded', String(!opsi.hidden));
};
opsi.onmousedown = e => e.preventDefault();
form.querySelector('.kombo .buka').onmousedown = e => {
  e.preventDefault();
  if (!opsi.hidden) return tutupOpsi();
  kolom.jabatan.focus();
  bukaOpsi();
};
kolom.jabatan.addEventListener('click', () => { if (opsi.hidden) bukaOpsi(); });
kolom.jabatan.addEventListener('input', e => { if (e.isTrusted) bukaOpsi(true); });
kolom.jabatan.addEventListener('blur', tutupOpsi);
kolom.jabatan.addEventListener('keydown', e => {
  if (e.key === 'Escape') return tutupOpsi();
  if (e.key === 'Enter' && !opsi.hidden) { e.preventDefault(); return disorot >= 0 ? opsi.children[disorot].click() : tutupOpsi(); }
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
  e.preventDefault();
  if (opsi.hidden) bukaOpsi();
  const n = opsi.children.length;
  disorot = e.key === 'ArrowDown' ? (disorot + 1) % n : (disorot <= 0 ? n : disorot) - 1;
  [...opsi.children].forEach((x, i) => x.classList.toggle('sorot', i === disorot));
  opsi.children[disorot].scrollIntoView({ block: 'nearest' });
});

const ambilSo = async () => {
  const tempat = kolom.no_so.closest('.so');
  tempat.querySelector('.salah')?.remove();
  $('ambilSo').disabled = true;
  try {
    await simpan();
    const h = await api('POST', `/api/co/${co.id}/so`, { no_so: kolom.no_so.value });
    master.sales = h.sales;
    terima(h.co, true);
    kabar(h.berubah.length ? `Diperbarui: ${h.berubah.join(', ')}` : 'Data BC sudah sama');
    lihat();
  } catch (e) {
    tempat.append(el('span', { className: 'salah', role: 'alert', textContent: e.message }));
  } finally {
    $('ambilSo').disabled = false;
  }
};
$('ambilSo').onclick = ambilSo;
kolom.no_so.onkeydown = e => { if (e.key === 'Enter') ambilSo(); };

const lompat = () => {
  setTab('isian');
  const x = masukan(co.kurang[0]);
  if (!x) return $('tambahTermin').focus();
  x.focus({ preventScroll: true });
  (x.closest('.field, .pilah, .baris') ?? x).scrollIntoView({ block: 'center', behavior: 'smooth' });
};

const unduh = async (tombol, jenis) => {
  tombol.disabled = true;
  try {
    await simpan();
    if (co.kurang.length) return lompat();
    const tadi = co.no_spk;
    $('status').textContent = 'Menyiapkan file';
    const r = await fetch(`/co/${co.id}/unduh.${jenis}`);
    if (!r.ok || r.redirected) throw new Error('File belum bisa dibuat. Coba lagi.');
    const nama = decodeURIComponent(r.headers.get('Content-Disposition').match(/filename\*=UTF-8''([^;]+)/)?.[1] ?? r.headers.get('Content-Disposition').match(/filename="?([^";]+)/)[1]);
    const a = el('a', { href: URL.createObjectURL(await r.blob()), download: nama });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    terima(await api('PATCH', '/api/co/' + co.id, {}));
    if (co.isi.jabatan && !master.jabatan.some(m => m.nama.toLowerCase() === co.isi.jabatan.toLowerCase())) master.jabatan.push({ nama: co.isi.jabatan });
    if (co.no_spk !== tadi) { kabar(`No. SPK menjadi ${co.no_spk}`); lihat(); }
    $('status').textContent = 'Tersimpan';
  } catch (e) {
    $('status').textContent = '';
    if (!e.field) kabar(e.message);
  } finally {
    tombol.disabled = false;
  }
};
$('unduhWord').onclick = e => co.kurang.length ? lompat() : unduh(e.target, 'docx');
$('unduhPdf').onclick = e => unduh(e.target, 'pdf');

$('hapus').onclick = async () => {
  const ya = await tanya(`Hapus ${co.isi.no_co || 'CO ini'}?`, [], [['Batal', ''], ['Hapus', 'utama bahaya', () => api('DELETE', '/api/co/' + co.id)]]);
  if (!ya) return;
  antre = {};
  sessionStorage.setItem('kabar', `${co.isi.no_co || 'CO'} dihapus`);
  location.href = '/co';
};

const setTab = tab => {
  document.querySelector('.meja').dataset.tab = tab;
  document.querySelectorAll('.tab button').forEach(x => x.setAttribute('aria-pressed', x.dataset.tab === tab));
  if (tab === 'isian') form.querySelectorAll('textarea').forEach(tinggi);
};
document.querySelectorAll('.tab button').forEach(x => { x.onclick = () => setTab(x.dataset.tab); });
document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); simpan().catch(() => {}); }
});
window.addEventListener('beforeunload', e => { if (Object.keys(antre).length || kirim) e.preventDefault(); });

const layar = $('lihat');
const lembar = $('halaman');
let pdfjs;
let nomor = 0;
let batal;
let dok;
let pengamat;
let aktif = '';

const lihat = async () => {
  const urut = ++nomor;
  batal?.abort();
  batal = new AbortController();
  $('proses').classList.add('jalan');
  const mulai = performance.now();
  try {
    pdfjs ??= import('./vendor/pdf.min.mjs').then(m => { m.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdf.worker.min.mjs', import.meta.url).href; return m; });
    const awal = window.pratinjauAwal;
    window.pratinjauAwal = null;
    const [m, r] = await Promise.all([pdfjs, awal?.then(x => x ?? Promise.reject(new Error('pratinjau'))) ?? fetch(`/api/co/${co.id}/pratinjau`, { signal: batal.signal })]);
    if (urut !== nomor || r.status === 409) return;
    if (!r.ok) throw new Error('pratinjau ' + r.status);
    const data = new Uint8Array(await r.arrayBuffer());
    if (urut !== nomor) return;
    const baru = await m.getDocument({ data, isEvalSupported: false }).promise;
    if (urut !== nomor) return baru.destroy();
    const lama = dok;
    dok = baru;
    await susun(baru, urut);
    setTimeout(() => lama?.destroy(), 1500);
    jejak('pratinjau', { halaman: baru.numPages, ms: Math.round(performance.now() - mulai) });
  } catch (e) {
    if (e.name === 'AbortError' || urut !== nomor) return;
    console.error('[dataco] pratinjau', e);
    pdfjs = null;
    kabar('Pratinjau gagal dimuat');
  } finally {
    if (urut === nomor) $('proses').classList.remove('jalan');
  }
};

const susun = async (pdf, urut) => {
  pengamat?.disconnect();
  pengamat = new IntersectionObserver(daftar => {
    for (const x of daftar) {
      if (!x.isIntersecting) continue;
      pengamat.unobserve(x.target);
      cat(pdf, x.target, urut).catch(e => { if (urut === nomor) console.error('[dataco] halaman', e); });
    }
  }, { root: layar, rootMargin: '1200px' });
  const hal = await Promise.all(Array.from({ length: pdf.numPages }, (_, i) => pdf.getPage(i + 1)));
  const tanda = await Promise.all(hal.map(h => h.getAnnotations()));
  if (urut !== nomor) return;
  while (lembar.children.length > hal.length) lembar.lastElementChild.remove();
  hal.forEach((h, i) => {
    const [, , w, t] = h.view;
    const x = lembar.children[i] ?? lembar.appendChild(el('div', { className: 'lembar', data: { hal: i + 1 } }));
    x.style.aspectRatio = `${w} / ${t}`;
    x.querySelectorAll('.titik, .hidup').forEach(k => k.remove());
    x.append(...tanda[i].filter(a => (a.url ?? a.unsafeUrl)?.startsWith('https://isian/')).map(a => {
      const nama = (a.url ?? a.unsafeUrl).slice(14).replace(/\/$/, '');
      const [x1, y1, x2, y2] = a.rect;
      const k = el('button', { type: 'button', tabIndex: -1, className: 'titik' + (nama === aktif ? ' aktif' : ''), 'aria-label': 'Ubah', data: { nama }, onclick: () => tuju(nama) });
      Object.assign(k.style, { left: (x1 - 1.5) / w * 100 + '%', top: (t - y2 - .5) / t * 100 + '%', width: (x2 - x1 + 3) / w * 100 + '%', height: (y2 - y1 + 1) / t * 100 + '%' });
      return k;
    }));
    pengamat.observe(x);
  });
};

const TEKS_LANGSUNG = {
  nama: v => v, perusahaan: v => `${co.isi.jenis}. ${v}`, alamat: v => v, proyek: v => v, lokasi: v => v.replace(/[. ]+$/, ''), no_co: v => v,
  hp: v => v || '-', phone: v => v || '-', fax: v => v || '-', email: v => v || '-', up: v => v || '-'
};
const tampilLangsung = (nama, nilai) => {
  const teks = TEKS_LANGSUNG[nama]?.(nilai.replace(/\s+/g, ' ').trim());
  if (!teks) return;
  const letak = x => ['left', 'top', 'width', 'height'].map(k => parseFloat(x.style[k]));
  for (const x of lembar.children) {
    const titik = [...x.querySelectorAll(`.titik[data-nama="${nama}"]`)].map(k => ({ k, p: letak(k) }));
    if (!titik.length) continue;
    x.querySelectorAll('.hidup').forEach(k => k.remove());
    for (const sisi of [titik.filter(t => t.p[0] < 48.5), titik.filter(t => t.p[0] >= 48.5)]) {
      sisi.sort((a, b) => a.p[1] - b.p[1] || a.p[0] - b.p[0]);
      const kelompok = [];
      for (const t of sisi) {
        const akhir = kelompok.at(-1)?.at(-1);
        if (akhir && t.p[1] - akhir.p[1] < 2.2) kelompok.at(-1).push(t);
        else kelompok.push([t]);
      }
      for (const g of kelompok) {
        const kiri = Math.min(...g.map(t => t.p[0]));
        const [x0, y0, , t0] = g[0].p;
        g.forEach(t => t.k.classList.add('tutup'));
        const kotak = el('div', { className: 'hidup' }, el('span', { textContent: teks }));
        const tinggiHal = x.clientHeight;
        const garis = 11 * 1.2207;
        Object.assign(kotak.style, {
          left: kiri + '%', top: y0 + (t0 - garis / 7.92) / 2 + '%', width: (x0 < 48.5 ? 48.6 : 90) - kiri + '%',
          textIndent: (x0 - kiri) / 100 * x.clientWidth + 'px', fontSize: tinggiHal * 11 / 792 + 'px', lineHeight: tinggiHal * garis / 792 + 'px'
        });
        x.append(kotak);
      }
    }
  }
};

const cat = async (pdf, x, urut) => {
  const h = await pdf.getPage(Number(x.dataset.hal));
  const lebar = Math.max(x.clientWidth, 500) * Math.min(devicePixelRatio || 1, 2);
  const viewport = h.getViewport({ scale: lebar / h.view[2] });
  const kanvas = el('canvas', { width: viewport.width, height: viewport.height });
  await h.render({ canvasContext: kanvas.getContext('2d'), viewport, annotationMode: 0 }).promise;
  if (urut !== nomor) return;
  x.querySelector('canvas')?.remove();
  x.prepend(kanvas);
};

const sorot = nama => {
  if (nama === 'jenis') nama = 'perusahaan';
  if (nama === 'sales_jabatan') nama = 'sales';
  aktif = nama;
  lembar.querySelectorAll('.titik').forEach(x => x.classList.toggle('aktif', x.dataset.nama === nama));
  if (!layar.offsetParent) return;
  const daftar = [...lembar.querySelectorAll('.titik.aktif')];
  if (!daftar.length) return;
  const atas = layar.getBoundingClientRect().top;
  const letak = daftar.map(x => x.getBoundingClientRect().top - atas);
  if (letak.some(y => y > 20 && y < layar.clientHeight - 60)) return;
  const dekat = letak.reduce((a, b) => Math.abs(b) < Math.abs(a) ? b : a);
  layar.scrollBy({ top: dekat - layar.clientHeight / 3, behavior: 'smooth' });
};

const tuju = nama => {
  setTab('isian');
  if (nama === 'kedudukan' && $('kedudukan').hidden) nama = 'rekening';
  const x = masukan(nama);
  if (!x) return;
  x.focus({ preventScroll: true });
  (x.closest('.field, .pilah, .baris') ?? x).scrollIntoView({ block: 'center', behavior: 'smooth' });
  x.select?.();
};

const cariBc = async () => {
  if (co.bc || !(co.no_so || co.isi.no_co)) return;
  $('status').textContent = 'Mengambil data BC';
  try {
    const h = await api('POST', `/api/co/${co.id}/bc`);
    if (h.co) {
      const termin = JSON.stringify(co.isi.termin);
      master.sales = h.sales;
      terima(h.co);
      kolom.no_so.value = co.no_so;
      pilihanMaster();
      if (JSON.stringify(co.isi.termin) !== termin && !$('termin').contains(document.activeElement)) gambarTermin();
      if (h.berubah.length) kabar(`Diperbarui: ${h.berubah.join(', ')}`);
      lihat();
    }
  } catch (e) {
    kabar(e.message);
  }
  if ($('status').textContent === 'Mengambil data BC') $('status').textContent = '';
};

let dipilih = -1;
const bagian = [...form.querySelectorAll('section')];
$('bagian').append(...bagian.map((x, i) => el('button', { type: 'button', textContent: x.querySelector('h2').textContent, onclick: () => { dipilih = i; tandaiBagian(); form.scrollTo({ top: x.offsetTop - 2, behavior: 'smooth' }); } })));
const tandaiBagian = () => {
  const ujung = form.scrollTop + form.clientHeight >= form.scrollHeight - 4;
  const di = dipilih >= 0 ? dipilih : ujung ? bagian.length - 1 : bagian.findLastIndex(x => x.offsetTop - 60 <= form.scrollTop);
  [...$('bagian').children].forEach((x, i) => (i === Math.max(di, 0) ? x.setAttribute('aria-current', 'true') : x.removeAttribute('aria-current')));
};
form.addEventListener('scroll', tandaiBagian, { passive: true });
for (const e of ['wheel', 'touchmove']) form.addEventListener(e, () => { dipilih = -1; }, { passive: true });
form.addEventListener('focusin', e => { const i = bagian.findIndex(x => x.contains(e.target)); if (i >= 0) { dipilih = i; tandaiBagian(); } });
tandaiBagian();

isiForm();
gambarSaran();
gambarStatus();
lihat();
cariBc();
window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
document.fonts?.ready.then(() => form.querySelectorAll('textarea').forEach(tinggi));
window.addEventListener('resize', () => form.querySelectorAll('textarea').forEach(tinggi));