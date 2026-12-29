export const $ = id => document.getElementById(id);
export const jejak = (langkah, info = {}) => console.debug('[dataco]', langkah, info);

export const el = (tag, isi = {}, ...anak) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(isi)) {
    if (k === 'data') Object.assign(node.dataset, v);
    else if (k.startsWith('aria-') || k === 'role' || k === 'list') node.setAttribute(k, v);
    else node[k] = v;
  }
  node.append(...anak.filter(x => x != null && x !== false));
  return node;
};

export class Gagal extends Error {
  constructor(pesan, field, kode) {
    super(pesan);
    this.field = field;
    this.kode = kode;
  }
}

export const api = async (cara, alamat, isi) => {
  const form = isi instanceof FormData;
  let r;
  try {
    r = await fetch(alamat, {
      method: cara,
      headers: { 'X-Dataco': '1', ...(isi && !form ? { 'Content-Type': 'application/json' } : {}) },
      body: form ? isi : isi ? JSON.stringify(isi) : undefined
    });
  } catch (e) {
    console.error('[dataco]', cara, alamat, e);
    throw new Gagal('Koneksi terputus. Coba lagi.');
  }
  if (r.status === 401) {
    location.href = '/masuk?ke=' + encodeURIComponent(location.pathname);
    throw new Gagal('Sesi habis, masuk lagi');
  }
  const data = await r.json().catch(() => ({}));
  jejak(`${cara} ${alamat}`, { status: r.status });
  if (!r.ok) throw new Gagal(data.pesan || 'Terjadi kendala. Coba lagi.', data.field, r.status);
  return data;
};

let jamKabar;
export const kabar = teks => {
  $('kabar').textContent = teks;
  $('kabar').hidden = false;
  clearTimeout(jamKabar);
  jamKabar = setTimeout(() => { $('kabar').hidden = true; }, 4200);
};

export const tanya = (judul, isi, tombol) => new Promise(selesai => {
  const kotak = $('dialog');
  const form = kotak.querySelector('form');
  const tutup = nilai => { kotak.close(); selesai(nilai); };
  form.replaceChildren(el('h2', { textContent: judul }), ...isi, el('div', { className: 'aksi' }, ...tombol.map(([teks, gaya, aksi]) =>
    el('button', { type: gaya.includes('utama') ? 'submit' : 'button', className: 'btn ' + gaya, textContent: teks, onclick: aksi ? async e => {
      e.preventDefault();
      form.querySelectorAll('.salah').forEach(x => x.remove());
      e.target.disabled = true;
      try {
        const hasil = await aksi(form);
        if (hasil !== false) tutup(hasil ?? true);
      } catch (err) {
        const input = err.field && form.elements[err.field];
        (input?.closest?.('.field') ?? form.querySelector('.aksi').previousElementSibling).append(el('span', { className: 'salah', role: 'alert', textContent: err.message }));
        input?.focus?.();
      } finally {
        e.target.disabled = false;
      }
    } : () => tutup(null) }))));
  form.onsubmit = e => e.preventDefault();
  form.oninput = e => e.target.closest('.field')?.querySelector('.salah')?.remove();
  kotak.oncancel = () => selesai(null);
  kotak.showModal();
  (form.querySelector('input:not([type=radio], [type=checkbox]), textarea') ?? form.querySelector('.aksi .btn:last-child')).focus();
});

let jamTunggu;
const tunggu = teks => {
  clearTimeout(jamTunggu);
  if (!teks) $('tunggu').hidden = true;
  else if ($('tunggu').hidden) jamTunggu = setTimeout(() => { $('tunggu').hidden = false; }, 250);
  $('tunggu').querySelector('span').textContent = teks || '';
};

const pesanMasuk = h => h.pesan ? h.pesan : h.baru ? '' : h.berubah.length ? `Diperbarui: ${h.berubah.join(', ')}` : 'CO sudah ada, tidak ada perubahan';
const titip = teks => { if (teks) sessionStorage.setItem('kabar', teks); };

export const unggah = async daftar => {
  const file = [...daftar].filter(f => f.type === 'application/pdf' || /\.pdf$/i.test(f.name));
  if (!file.length) return kabar('Pilih file PDF');
  const masuk = [];
  const gagal = [];
  let selesai = 0;
  const kabari = () => tunggu(file.length > 1 ? `Membaca CO ${Math.min(selesai + 1, file.length)} dari ${file.length}` : 'Membaca CO');
  const antrean = [...file];
  kabari();
  await Promise.all(Array.from({ length: Math.min(3, file.length) }, async () => {
    while (antrean.length) {
      const isi = new FormData();
      isi.append('berkas', antrean.shift());
      try {
        masuk.push(await api('POST', '/api/unggah', isi));
      } catch (e) {
        gagal.push(e.message);
      }
      selesai++;
      kabari();
    }
  }));
  tunggu('');
  if (!masuk.length) return kabar(gagal[0]);
  if (file.length === 1) {
    titip(pesanMasuk(masuk[0]));
    location.href = '/co/' + masuk[0].id;
  } else {
    new Set(masuk.map(m => m.id)).forEach(id => fetch(`/api/co/${id}/bc`, { method: 'POST', headers: { 'X-Dataco': '1' }, keepalive: true }).catch(() => {}));
    titip([`${masuk.length} CO masuk`, ...gagal].join('. '));
    location.href = '/co';
  }
};

const pesanTitipan = sessionStorage.getItem('kabar');
if (pesanTitipan) {
  sessionStorage.removeItem('kabar');
  kabar(pesanTitipan);
}

if (document.querySelector('.terakhir')) window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });

$('pilih')?.addEventListener('click', () => $('berkas').click());
$('berkas').onchange = e => {
  const daftar = [...e.target.files];
  e.target.value = '';
  if (daftar.length) unggah(daftar);
};
const bawaFile = e => e.dataTransfer?.types.includes('Files');
document.addEventListener('dragover', e => { if (bawaFile(e)) { e.preventDefault(); $('lepas').hidden = false; } });
document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('lepas').hidden = true; });
document.addEventListener('drop', e => {
  if (!bawaFile(e)) return;
  e.preventDefault();
  $('lepas').hidden = true;
  unggah(e.dataTransfer.files);
});

const formSo = $('formSo');
if (formSo) formSo.onsubmit = async e => {
  e.preventDefault();
  const salah = formSo.querySelector('.salah');
  salah.textContent = '';
  tunggu('Mengambil SO');
  try {
    const h = await api('POST', '/api/so', { no_so: $('noSo').value });
    titip(pesanMasuk(h));
    location.href = '/co/' + h.id;
  } catch (err) {
    tunggu('');
    salah.textContent = err.message;
    $('noSo').focus();
  }
};

document.addEventListener('click', e => {
  const akun = document.querySelector('.akun[open]');
  if (akun && !akun.contains(e.target)) akun.open = false;
  const baris = e.target.closest('tr[data-ke]');
  if (baris && !e.target.closest('a') && !getSelection().toString()) location.href = baris.dataset.ke;
});

const cari = $('cari');
if (cari) {
  let jam;
  let urut = 0;
  const muat = async () => {
    const nomor = ++urut;
    const alamat = '/co' + (cari.cari.value.trim() ? '?cari=' + encodeURIComponent(cari.cari.value.trim()) : '');
    const r = await fetch(alamat).catch(() => null);
    if (!r?.ok || nomor !== urut) return;
    const baru = new DOMParser().parseFromString(await r.text(), 'text/html').getElementById('hasil');
    if (!baru) return location.reload();
    $('hasil').replaceChildren(...baru.childNodes);
    history.replaceState(null, '', alamat);
  };
  cari.oninput = () => { clearTimeout(jam); jam = setTimeout(muat, 250); };
  window.addEventListener('pageshow', e => { if (e.persisted) muat(); });
  cari.onsubmit = e => { e.preventDefault(); clearTimeout(jam); muat(); };
}

export const isian = (nama, label, isi = {}) => el('label', { className: 'field' }, el('span', { textContent: label }), el(isi.panjang ? 'textarea' : 'input', { name: nama, value: isi.value ?? '', rows: 2, ...(isi.type ? { type: isi.type } : {}), ...(isi.placeholder ? { placeholder: isi.placeholder } : {}), autocomplete: isi.autocomplete ?? 'off' }));

const gantiSandi = $('gantiSandi');
if (gantiSandi) gantiSandi.onclick = async () => {
  document.querySelector('.akun').open = false;
  const hasil = await tanya('Ganti kata sandi', [
    isian('lama', 'Kata sandi sekarang', { type: 'password', autocomplete: 'current-password' }),
    isian('baru', 'Kata sandi baru', { type: 'password', autocomplete: 'new-password' })
  ], [['Batal', ''], ['Simpan', 'utama', form => api('POST', '/api/sandi', { lama: form.elements.lama.value, baru: form.elements.baru.value })]]);
  if (hasil) kabar('Kata sandi diganti');
};