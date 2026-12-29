import { $, api, el, isian, kabar, tanya } from 'umum';

let data = JSON.parse($('data').textContent);
const pilahSapaan = nilai => el('fieldset', { className: 'pilah' }, el('legend', { textContent: 'Sapaan' }), ...[['Bpk.', 'Bapak'], ['Ibu.', 'Ibu']].map(([v, t]) =>
  el('label', {}, el('input', { type: 'radio', name: 'sapaan', value: v, checked: (nilai || 'Bpk.') === v }), t)));
const centang = (nama, label, nilai) => el('label', { className: 'centang' }, el('input', { type: 'checkbox', name: nama, checked: !!nilai }), label);

const rapi = nama => (nama ?? '').toLowerCase().replace(/(^|\s)\S/g, x => x.toUpperCase()).replace(/^(Pt|Cv)\b/, x => x.toUpperCase());

const BAGIAN = {
  penandatangan: {
    judul: 'Penanda tangan', tambah: 'Tambah nama', utama: true, nama: m => `${m.sapaan} ${m.nama}`,
    kolom: [['Nama', m => `${m.sapaan} ${m.nama}`], ['Jabatan', m => m.jabatan]],
    isi: m => [pilahSapaan(m.sapaan), isian('nama', 'Nama', { value: m.nama }), isian('jabatan', 'Jabatan', { value: m.jabatan ?? 'Direktur' })]
  },
  rekening: {
    judul: 'Perusahaan', tambah: 'Tambah perusahaan', utama: true, nama: m => m.nama,
    kolom: [['Atas nama', m => m.nama], ['Kode SPK', m => m.kode], ['No. rekening', m => m.nomor], ['Bank', m => m.bank], ['Cabang', m => m.cabang]],
    isi: m => {
      const u = m.utama ? {} : data.rekening.find(x => x.utama) ?? {};
      return [
        el('div', { className: 'kolom kode' }, isian('nama', 'Atas nama', { value: m.nama, placeholder: 'CV. NAMA PERUSAHAAN' }), isian('kode', 'Kode SPK', { value: m.kode })),
        isian('perusahaan', 'Nama di SPK', { value: m.perusahaan, placeholder: rapi(m.nama) }),
        isian('nomor', 'No. rekening', { value: m.nomor }),
        el('div', { className: 'kolom' }, isian('bank', 'Nama bank', { value: m.bank ?? 'BCA' }), isian('cabang', 'Cabang', { value: m.cabang ?? 'Kelapa Gading' })),
        isian('kedudukan', 'Alamat kedudukan', { value: m.kedudukan, placeholder: u.kedudukan, panjang: true }),
        isian('alamat', 'Alamat pemberitahuan', { value: m.alamat, placeholder: u.alamat, panjang: true }),
        el('div', { className: 'kolom' }, isian('phone', 'Phone', { value: m.phone, placeholder: u.phone }), isian('fax', 'No. Fax', { value: m.fax, placeholder: u.fax })),
        isian('email', 'Email', { value: m.email, placeholder: u.email })];
    }
  },
  sales: {
    judul: 'Sales', tambah: 'Tambah sales', nama: m => m.nama,
    kolom: [['Nama', m => `${m.sapaan} ${m.nama}`], ['Jabatan', m => m.jabatan], ['Kode BC', m => m.kode]],
    isi: m => [pilahSapaan(m.sapaan), isian('nama', 'Nama', { value: m.nama }), isian('jabatan', 'Jabatan', { value: m.jabatan ?? 'Senior Sales' }), isian('kode', 'Kode BC', { value: m.kode, placeholder: 'SALES-NAMA' })]
  },
  jabatan: {
    judul: 'Jabatan', tambah: 'Tambah jabatan', nama: m => m.nama,
    kolom: [['Indonesia', m => m.nama], ['Inggris', m => m.en || m.nama]],
    isi: m => [isian('nama', 'Indonesia', { value: m.nama }), isian('en', 'Inggris', { value: m.en })]
  },
  pola: {
    judul: 'Opsi termin', nama: m => m.nama,
    kolom: [['Nama', m => m.nama], ['Isi', m => m.termin.map(t => `${String(t.persen).replace('.', ',')}% ${t.id}`).join('; ')]],
    isi: m => [isian('nama', 'Nama', { value: m.nama })]
  },
  termin: {
    judul: 'Kalimat termin', tambah: 'Tambah kalimat', nama: m => m.nama,
    kolom: [['Nama', m => m.nama], ['Indonesia', m => m.id], ['Inggris', m => m.en]],
    isi: m => [isian('nama', 'Nama', { value: m.nama }), isian('id', 'Yang dibayarkan ...', { value: m.id, panjang: true }), isian('en', 'Which shall be paid ...', { value: m.en, panjang: true }),
      isian('kata', 'Kata di CO, pisahkan dengan koma', { value: m.kata, panjang: true }), centang('dp', 'Uang muka (Down Payment)', m.dp)]
  },
  pengguna: {
    judul: 'Pengguna', tambah: 'Tambah pengguna', nama: m => m.nama, tanpaHapus: true,
    kolom: [['Nama', m => m.nama], ['Username', m => m.username], ['Akses', m => !m.aktif ? 'Nonaktif' : m.admin ? 'Super' : 'Pengguna']],
    isi: m => [isian('nama', 'Nama', { value: m.nama }), isian('username', 'Username', { value: m.username }),
      isian('sandi', m.id_master ? 'Kata sandi baru' : 'Kata sandi', { type: 'password', autocomplete: 'new-password' }),
      centang('admin', 'Super', m.admin), m.id_master && centang('aktif', 'Aktif', m.aktif)]
  }
};
let kini = BAGIAN[location.hash.slice(1)] && data[location.hash.slice(1)] ? location.hash.slice(1) : 'penandatangan';

const baca = form => {
  const isi = {};
  for (const x of form.elements) {
    if (!x.name) continue;
    if (x.type === 'checkbox') isi[x.name] = x.checked;
    else if (x.type !== 'radio' || x.checked) isi[x.name] = x.value;
  }
  return isi;
};

const kirim = async (form, tambahan) => {
  data = await api('POST', '/api/master/' + kini, { ...baca(form), ...tambahan });
  gambar();
};

const buka = async (m = {}) => {
  const b = BAGIAN[kini];
  const ada = m.id_master;
  const hasil = await tanya(ada ? b.nama(m) : b.tambah, [...b.isi(m).filter(Boolean), b.utama && !m.utama && centang('utama', 'Jadikan utama')].filter(Boolean), [
    ...(ada && !b.tanpaHapus && !m.utama ? [['Hapus', 'polos bahaya', async () => { data = await api('DELETE', `/api/master/${kini}/${m.id_master}`); gambar(); }]] : []),
    ['Batal', ''],
    ['Simpan', 'utama', form => kirim(form, { id_master: m.id_master, ...(m.utama ? { utama: true } : {}) })]
  ]);
  if (hasil) kabar('Tersimpan');
};

const gambar = () => {
  $('bagian').replaceChildren(...Object.keys(BAGIAN).filter(k => data[k]).map(k => el('button', {
    type: 'button', textContent: BAGIAN[k].judul, ...(k === kini ? { 'aria-current': 'true' } : {}),
    onclick: () => { kini = k; history.replaceState(null, '', '#' + k); gambar(); }
  })));
  const b = BAGIAN[kini];
  $('aksi').replaceChildren(...(b.tambah ? [el('button', { type: 'button', className: 'btn utama', textContent: b.tambah, onclick: () => buka() })] : []));
  const kolom = b.utama && data[kini].length > 1 ? [...b.kolom, ['', m => m.utama ? 'Utama' : '']] : b.kolom;
  $('isi').replaceChildren(el('table', { className: 'tabel' },
    el('thead', {}, el('tr', {}, ...kolom.map(([t]) => el('th', { textContent: t })))),
    el('tbody', {}, ...data[kini].map(m => el('tr', { onclick: () => buka(m) }, ...kolom.map(([, isi], i) =>
      el('td', { className: i && i === kolom.length - 1 && kolom !== b.kolom ? 'redup rapat' : '' }, i ? isi(m) || '' : el('button', { type: 'button', className: 'tajuk nama', textContent: isi(m), onclick: e => { e.stopPropagation(); buka(m); } }))))))));
};
gambar();