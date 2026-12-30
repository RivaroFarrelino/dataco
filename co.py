import datetime as dt
import logging
import re
import time

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

log = logging.getLogger('dataco.co')
POLA_CO = re.compile(r'^JBV/\d+/[A-Z]/\d{1,2}/\d{4}/[A-Z]+(?:/R\.?\d+)?$', re.I)
POLA_SO = re.compile(r'(?<![A-Z0-9])(S[A-Z]\d{2}[A-L]\d{3,4})(?![A-Z0-9])', re.I)
POLA_QUO = re.compile(r'(\d+)[./_ -]([A-Z]+)[./_ -]([A-Z0-9]+)[./_ -](\d{1,2})[./_ -](\d{4})(?:[./_ -]+R\.?(\d+))?', re.I)
POLA_NAMA = re.compile(r'^Co\W*No\b.*?-\s*Quo\W*No\W*(.+?)\s*-\s*(.+?)\s*-\s*(.+)$', re.I)
BADAN_AWAL = re.compile(r'^(PT|CV)\b\.?\s*', re.I)
BADAN_AKHIR = re.compile(r'[,\s]+\(?(PT|CV)\.?\)?$', re.I)
SAPAAN = re.compile(r'^(Bapak|Bpk|Ibu|Mr|Mrs|Ms)\b\.?\s*', re.I)
UANG = re.compile(r'\d{1,3}(?:\.\d{3})+|\d+')
BULAN = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'mei': 5, 'may': 5, 'jun': 6, 'jul': 7, 'agu': 8, 'aug': 8, 'ags': 8, 'sep': 9, 'okt': 10,
         'oct': 10, 'nov': 11, 'des': 12, 'dec': 12}
BESAR = {'RT', 'RW', 'PT', 'CV', 'DKI', 'DIY', 'NTB', 'NTT', 'BSD', 'PIK', 'KM', 'HR', 'TB', 'UD', 'TBK', 'II', 'III', 'IV', 'VI', 'VII', 'VIII', 'IX', 'XI', 'XII'}
TERMIN_BC = {'DP30B': [30, 20, 50]}
KOSONG = {'jenis': 'perorangan', 'perusahaan': '', 'nama': '', 'jabatan': '', 'alamat': '', 'no_co': '', 'tgl_co': '', 'proyek': '',
          'lokasi': '', 'nilai': None, 'tgl_spk': '', 'termin': [], 'phone': '', 'fax': '', 'hp': '', 'email': '', 'up': ''}
NAMA_FIELD = {'jenis': 'Jenis', 'perusahaan': 'Nama PT/CV', 'nama': 'Nama', 'jabatan': 'Jabatan', 'alamat': 'Alamat',
              'no_co': 'No. CO', 'tgl_co': 'Tanggal CO', 'proyek': 'Proyek', 'lokasi': 'Lokasi', 'nilai': 'Nilai kontrak', 'termin': 'Termin',
              'tgl_spk': 'Tanggal SPK', 'phone': 'Phone', 'fax': 'Fax', 'hp': 'HP', 'email': 'Email', 'up': 'UP',
              'penandatangan': 'Penanda tangan', 'rekening': 'Rekening', 'sales': 'Sales', 'kedudukan': 'Alamat pihak kedua'}


class TidakTerbaca(Exception):
    pass


def baris_pdf(data):
    try:
        dokumen = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise TidakTerbaca from e
    hasil = []
    for nomor in range(min(len(dokumen), 60)):
        halaman = dokumen[nomor].get_textpage()
        baris = []
        for i in range(halaman.count_chars()):
            huruf = chr(pdfium_c.FPDFText_GetUnicode(halaman, i))
            if huruf.isspace() or ord(huruf) < 32 or pdfium_c.FPDFText_IsGenerated(halaman, i) == 1:
                continue
            kiri, _, kanan, _ = halaman.get_charbox(i, loose=True)
            x, y = pdfium_c.c_double(), pdfium_c.c_double()
            pdfium_c.FPDFText_GetCharOrigin(halaman, i, x, y)
            wadah = next((b for b in reversed(baris[-40:]) if abs(b['y'] - y.value) < 1.8), None)
            if not wadah:
                wadah = {'hal': nomor + 1, 'y': y.value, 'huruf': []}
                baris.append(wadah)
            wadah['huruf'].append((kiri, kanan, huruf, pdfium_c.FPDFText_GetFontSize(halaman, i) or 10))
        for b in sorted(baris, key=lambda b: -b['y']):
            b['huruf'].sort(key=lambda h: h[0])
            kata, akhir = [], None
            for kiri, kanan, huruf, ukuran in b['huruf']:
                if akhir is None or kiri - akhir > ukuran * .14:
                    kata.append([kiri, kanan, huruf])
                else:
                    kata[-1][1], kata[-1][2] = kanan, kata[-1][2] + huruf
                akhir = kanan
            b['kata'] = kata
            b['teks'] = ' '.join(k[2] for k in kata)
            del b['huruf']
            if not re.match(r'Made By\s+Checked', b['teks'], re.I):
                hasil.append(b)
    dokumen.close()
    return hasil


def baca_tanggal(teks):
    m = re.search(r'(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})', teks)
    bulan = m and BULAN.get(m.group(2)[:3].lower())
    try:
        return dt.date(int(m.group(3)), bulan, int(m.group(1))).isoformat() if bulan else ''
    except ValueError:
        return ''


def baca_co(data):
    mulai = time.monotonic()
    baris = baris_pdf(data)
    teks = [b['teks'] for b in baris]
    cari = lambda pola, dari=0: next((i for i in range(dari, len(teks)) if re.search(pola, teks[i], re.I)), -1)
    pdf = {'no_co': '', 'tgl_co': '', 'customer': '', 'alamat': '', 'proyek': '', 'lokasi': '', 'nilai': None, 'termin': [], 'sales': '', 'no_so': '', 'no_quo': ''}
    tabel = cari(r'\bDescription\b.*\bQty\b')
    kepala = teks[:tabel if tabel > 0 else 25]

    di_tanggal = next((i for i, t in enumerate(kepala) if re.search(r',\s*\d{1,2}\s+[A-Za-z]+\s+\d{4}$', t)), -1)
    di_proyek = next((i for i, t in enumerate(kepala) if re.match(r'(Project|Proyek)\s*:', t, re.I)), -1)
    di_co = next((i for i, t in enumerate(kepala) if re.match(r'CO\s*No\b', t, re.I)), -1)
    if di_tanggal >= 0:
        pdf['tgl_co'] = baca_tanggal(kepala[di_tanggal])
    pihak = kepala[di_tanggal + 1:di_proyek if di_proyek >= 0 else max(di_co, 0)]
    if pihak:
        pdf['customer'], pdf['alamat'] = pihak[0], ' '.join(pihak[1:])
    if di_proyek >= 0:
        pdf['proyek'] = re.sub(r'^[^:]*:\s*', '', kepala[di_proyek]).strip()
        pdf['lokasi'] = ' '.join(kepala[di_proyek + 1:di_co if di_co > di_proyek else di_proyek + 2]).strip()
    if di_co >= 0:
        m = re.search(r'JBV/\S+', kepala[di_co], re.I)
        pdf['no_co'] = m.group(0).rstrip('.,').upper() if m else ''
    pdf['no_quo'] = next((q for q in (rapikan_quo(t) for t in kepala if re.match(r'Quo\s*No\b', t, re.I)) if q), '')
    m = POLA_SO.search(' '.join(kepala)) or POLA_SO.search(' '.join(teks))
    pdf['no_so'] = m.group(1).upper() if m else ''

    di_total = cari(r'^Total Price\b.*\d$')
    if di_total >= 0:
        pdf['nilai'] = int(UANG.findall(teks[di_total])[-1].replace('.', ''))
    di_bayar = cari(r'Cara Pembayaran\s*:')
    if di_bayar >= 0:
        for t in teks[di_bayar + 1:]:
            m = re.match(r'^\W*(\d+(?:[.,]\d+)?)\s*%\s*(.*)$', t)
            if m:
                pdf['termin'].append([float(m.group(1).replace(',', '.')), m.group(2).strip()])
            elif re.match(r'[a-z]\.\s', t) or re.match(r'Terima\s*kasih|Hormat', t, re.I) or not pdf['termin']:
                break
            else:
                pdf['termin'][-1][1] += ' ' + t
    di_hormat = cari(r'^Hormat Kami')
    if di_hormat >= 0:
        batas = next((k[0] for k in baris[di_hormat]['kata'] if k[2].lower().startswith('menyetujui')), 580) - 120
        for b in baris[di_hormat + 1:]:
            nama = ' '.join(k[2] for k in b['kata'] if k[0] < batas)
            if nama:
                pdf['sales'] = nama
                break
    log.info('baca CO %s: %d baris, termin %d, %d ms', pdf['no_co'] or '-', len(baris), len(pdf['termin']), (time.monotonic() - mulai) * 1000)
    return pdf


def rapikan_quo(teks):
    m = POLA_QUO.search(teks or '')
    return '/'.join(m.groups()[:5]).upper() + (f'/R.{m.group(6)}' if m.group(6) else '') if m else ''


def nama_arsip(no_so, no_co, nama, pdf):
    pdf = pdf or {}
    nama = re.sub(r'(\s*\(\d+\))?\.pdf$', '', nama or '', flags=re.I)
    m = POLA_NAMA.match(nama if ' ' in nama else nama.replace('_', ' '))
    quo, customer, alamat = m.groups() if m else ('', '', '')
    bagian = [f'CO No {no_co}', rapikan_quo(quo) or pdf.get('no_quo') or '', customer or SAPAAN.sub('', pdf.get('customer') or ''), alamat or pdf.get('lokasi') or '']
    bagian[1] = bagian[1] and f'Quo No {bagian[1]}'
    bagian.insert(0, no_so and f'Nomor SO {no_so}')
    return ' - '.join(re.sub(r'\s+', ' ', re.sub(r',\s*', ', ', x)).strip(' .,-')[:90] for x in bagian if x) + '.pdf'


def kunci(no_co, no_so=''):
    if POLA_CO.match(no_co or ''):
        return re.sub(r'/R\.?\d+$', '', no_co.upper())
    return f"SO:{no_so}" if no_so else (no_co or '').upper()


def revisi(no_co):
    m = re.search(r'/R\.?(\d+)$', no_co or '', re.I)
    return int(m.group(1)) if m else 0


def rapikan(teks, *contoh):
    teks = re.sub(r'\s+', ' ', teks or '').strip(' ,')
    if not teks or teks != teks.upper():
        return teks
    kamus = {}
    for c in contoh:
        for k in re.findall(r"[^\W_]+", c or ''):
            if k.upper() != k or len(k) <= 3:
                kamus.setdefault(k.upper(), k)

    def ubah(m):
        k = m.group(0)
        if k in kamus:
            return kamus[k]
        if k in BESAR or any(c.isdigit() for c in k):
            return k
        return k.capitalize()
    return re.sub(r"[^\W_]+(?:'[^\W_]+)?", ubah, teks)


def pisah_badan(nama):
    nama = (nama or '').strip()
    for pola in (BADAN_AWAL, BADAN_AKHIR):
        m = pola.search(nama)
        if m:
            return m.group(1).upper(), pola.sub('', nama).strip(' .,')
    return '', nama


def alamat_so(so):
    bagian = []
    for k in ('Sell_to_Address', 'Sell_to_Address_2', 'Sell_to_Address_3', 'Sell_to_City', 'Sell_to_County'):
        isi = (so.get(k) or '').strip(' ,')
        if isi and isi.lower() not in ', '.join(bagian).lower():
            bagian.append(isi)
    return ', '.join(bagian)


def kota_so(so, *contoh):
    kota, prov = ((so.get(k) or '').strip() for k in ('Ship_to_City', 'Ship_to_County'))
    return rapikan(', '.join(x for x in (kota, prov) if x), *contoh)


def pola_termin(persen):
    akhir = 'setelah pemasangan' if len(persen) > 1 and persen[-1] <= 10 else 'sebelum barang dikirim'
    tengah = {1: ['DP'], 2: ['DP', akhir], 3: ['DP', 'sebelum barang dikirim' if akhir == 'setelah pemasangan' else 'sebelum produksi', akhir],
              4: ['DP', 'sebelum produksi', 'sebelum barang dikirim', 'setelah pemasangan']}
    return tengah.get(len(persen), [''] * len(persen))


def termin_bc(kode):
    kode = (kode or '').upper()
    persen = TERMIN_BC.get(kode) or [int(x) for x in re.findall(r'\d+', kode)] or ([100] if 'FULL' in kode else [])
    return [[p, t] for p, t in zip(persen, pola_termin(persen))] if persen and sum(persen) == 100 and all(persen) else []


def susun_termin(daftar, kalimat):
    hasil = []
    pola = pola_termin([p for p, _ in daftar])
    for i, (persen, teks) in enumerate(daftar):
        teks = re.sub(r'\s+', ' ', teks).strip(' .;,')
        if not teks or re.fullmatch(r'(pelunasan|sisa|sisanya|balance)', teks, re.I):
            teks = pola[i]
        cocok = next((k for k in kalimat if any(re.search(rf'\b{re.escape(x.strip().lower())}\b', teks.lower()) for x in k['kata'].split(',') if x.strip())), None)
        if cocok:
            isi = 'setelah pemasangan selesai' if len(daftar) == 2 and cocok['id'] == 'setelah selesai pemasangan' else cocok['id']
            hasil.append({'persen': persen, 'kalimat': cocok['id_master'], 'id': isi, 'en': cocok['en'], 'dp': bool(cocok.get('dp'))})
        else:
            hasil.append({'persen': persen, 'kalimat': None, 'id': teks[:1].lower() + teks[1:], 'en': '', 'dp': False})
    return hasil


def usulan(pdf, so, kalimat):
    pdf, so = pdf or {}, so or {}
    u = {**KOSONG, 'termin': []}
    nama_bc = (so.get('Sell_to_Customer_Name') or '').strip()
    badan, bersih = pisah_badan(nama_bc)
    badan_pdf, bersih_pdf = pisah_badan(SAPAAN.sub('', pdf.get('customer') or ''))
    nama = rapikan(SAPAAN.sub('', bersih), pdf.get('customer')) or bersih_pdf
    u['jenis'] = badan or badan_pdf or 'perorangan'
    if u['jenis'] == 'perorangan':
        u['nama'], u['jabatan'] = nama, 'Pemilik'
    else:
        u['perusahaan'], u['jabatan'] = nama, 'Direktur'
    u['alamat'] = rapikan(alamat_so(so), pdf.get('alamat')) or pdf.get('alamat') or ''
    luar = (so.get('External_Document_No') or '').strip().upper()
    u['no_co'] = next((x for x in (pdf.get('no_co') or '', luar) if POLA_CO.match(x) and (x != luar or not revisi(x))), pdf.get('no_co') or '')
    tgl = so.get('Document_Date') or ''
    u['tgl_co'] = pdf.get('tgl_co') or (tgl if tgl > '0001-01-01' else '')
    u['proyek'] = pdf.get('proyek') or ''
    u['lokasi'] = (pdf.get('lokasi') or '').rstrip('. ') or kota_so(so, pdf.get('alamat'))
    u['nilai'] = pdf.get('nilai') or None
    u['tgl_spk'] = so.get('_pci') or ''
    u['termin'] = susun_termin(pdf.get('termin') or termin_bc(so.get('Payment_Terms_Code')), kalimat)
    u['phone'] = (so.get('Sell_to_Phone_No') or '').strip()
    u['hp'] = (so.get('SellToMobilePhoneNo') or '').strip()
    u['email'] = (so.get('Sell_to_E_Mail') or '').strip()
    return u


def ganti_jenis(isi, jenis, dasar):
    lama = isi['jenis']
    if jenis == lama:
        return isi
    isi = {**isi, 'jenis': jenis}
    pihak = dasar.get('nama') or dasar.get('perusahaan') or ''
    if jenis == 'perorangan':
        isi['nama'] = isi['nama'] or isi['perusahaan'] or pihak
        isi['jabatan'] = 'Pemilik'
    elif lama == 'perorangan':
        isi['perusahaan'] = isi['perusahaan'] or isi['nama'] or pihak
        if isi['nama'] == pihak or isi['nama'] == isi['perusahaan']:
            isi['nama'] = ''
        isi['jabatan'] = 'Direktur'
    return isi


def gabung(isi, dasar_lama, dasar_baru, jaga=False):
    berubah = []
    isi = dict(isi)
    awal = dict(isi)
    if (not jaga or isi['jenis'] == dasar_lama.get('jenis')) and dasar_baru['jenis'] != dasar_lama.get('jenis') and dasar_baru['jenis'] != isi['jenis']:
        isi = ganti_jenis(isi, dasar_baru['jenis'], dasar_baru)
        berubah.append('jenis')
    for k, baru in dasar_baru.items():
        if k == 'jenis' or baru in ('', None, []) or baru == dasar_lama.get(k) or baru == isi.get(k):
            continue
        if jaga and awal.get(k) and awal[k] != dasar_lama.get(k):
            continue
        if k in ('nama', 'perusahaan', 'jabatan') and dasar_baru['jenis'] != isi['jenis']:
            continue
        isi[k] = baru
        berubah.append(k)
    return isi, berubah


def kurang(isi, master):
    wajib = ['jenis', 'nama', 'jabatan', 'alamat', 'no_co', 'tgl_co', 'proyek', 'lokasi', 'nilai', 'tgl_spk']
    if isi['jenis'] != 'perorangan':
        wajib.insert(1, 'perusahaan')
    hasil = [k for k in wajib if not isi.get(k)]
    termin = isi.get('termin') or []
    if not termin or abs(sum(float(t.get('persen') or 0) for t in termin) - 100) > .001 or any(not t.get('id') or not t.get('en') or float(t.get('persen') or 0) <= 0 for t in termin):
        hasil.append('termin')
    hasil += [k for k in ('penandatangan', 'rekening', 'sales') if not master.get(k)]
    if master.get('rekening') and not master['rekening'].get('kode'):
        hasil.append('rekening')
    if master.get('rekening') and not master['perusahaan'].get('kedudukan'):
        hasil.append('kedudukan')
    return hasil


def nama_kurang(daftar, isi):
    badan = isi['jenis'] != 'perorangan'
    return [f"Nama {(isi.get('jabatan') or 'direktur').lower()}" if k == 'nama' and badan else NAMA_FIELD.get(k, k) for k in daftar]


def pilihan(isi, pdf, so):
    pdf, so, hasil = pdf or {}, so or {}, {}
    tgl = so.get('Document_Date') or ''
    for k, daftar in {
        'tgl_spk': [('PCI', so.get('_pci'))],
        'no_co': [('CO', pdf.get('no_co'))],
        'tgl_co': [('CO', pdf['tgl_co'])] if pdf.get('tgl_co') and not pdf.get('scan') else [('CO', pdf.get('tgl_co')), ('BC', tgl if tgl > '0001-01-01' else '')],
        'nilai': [('CO', pdf.get('nilai'))],
        'lokasi': [('CO', (pdf.get('lokasi') or '').rstrip('. '))],
        'proyek': [('CO', pdf.get('proyek'))]
    }.items():
        lain = []
        for asal, v in daftar:
            if v and v != isi.get(k) and v not in [x['nilai'] for x in lain]:
                lain.append({'asal': asal, 'nilai': v})
        if lain:
            hasil[k] = lain
    return hasil