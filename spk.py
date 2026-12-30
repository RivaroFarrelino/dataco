import copy
import datetime as dt
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

import docx
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

log = logging.getLogger('dataco.spk')
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dokumen')
HARI = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
BULAN = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember']
HARI_EN = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
BULAN_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
BATAS_KAKI = 68
ROMAWI = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII']
TAHAP = ['pertama', 'kedua', 'ketiga', 'keempat', 'kelima', 'keenam', 'ketujuh', 'kedelapan']
TAHAP_EN = ['The first', 'Second', 'Third', 'Fourth', 'Fifth', 'Sixth', 'Seventh', 'Eighth']
JABATAN_EN = {
    'pemilik': 'Owner', 'direktur': 'Director', 'direktur utama': 'President Director', 'wakil direktur': 'Vice Director',
    'komisaris': 'Commissioner', 'komisaris utama': 'President Commissioner', 'manajer': 'Manager', 'manager': 'Manager',
    'general manager': 'General Manager', 'kuasa direksi': 'Authorized Representative', 'kuasa pemilik': 'Authorized Representative',
    'project manager': 'Project Manager', 'kepala cabang': 'Branch Manager', 'pengurus': 'Board Member', 'ketua': 'Chairman',
    'wakil direktur utama': 'Vice President Director', 'sekretaris': 'Secretary', 'bendahara': 'Treasurer', 'direktur operasional': 'Operational Director',
    'direktur keuangan': 'Finance Director', 'manajer proyek': 'Project Manager', 'kepala proyek': 'Project Manager', 'pimpinan': 'Head',
    'pemegang saham': 'Shareholder', 'sekutu aktif': 'Managing Partner', 'sekutu komplementer': 'Managing Partner', 'pemilik proyek': 'Project Owner',
    'kepala divisi': 'Division Head', 'kepala bagian': 'Department Head', 'pimpinan proyek': 'Project Manager'
}
LABEL = {
    'nama': 'Nama pihak pertama', 'perusahaan': 'Nama PT/CV', 'jabatan': 'Jabatan', 'alamat': 'Alamat', 'proyek': 'Nama proyek',
    'lokasi': 'Lokasi proyek', 'no_co': 'No. CO', 'tgl_co': 'Tanggal CO', 'nilai': 'Nilai kontrak', 'termin': 'Termin',
    'sales': 'Sales', 'rekening': 'Rekening', 'kedudukan': 'Alamat pihak kedua', 'penandatangan': 'Pihak kedua', 'tgl_spk': 'Tanggal SPK', 'no_spk': 'No. SPK'
}
ASAL = {
    'spk_tanggal': 'tgl_spk', 'spk_tanggal_en': 'tgl_spk', 'spk_ord': 'tgl_spk', 'spk_tahun': 'tgl_spk',
    'co_tanggal': 'tgl_co', 'co_tanggal_en': 'tgl_co', 'co_ord': 'tgl_co', 'co_tahun': 'tgl_co',
    'terbilang': 'nilai', 'terbilang_en': 'nilai', 'pk_nama': 'penandatangan',
    'pk_jabatan': 'penandatangan', 'pk_jabatan_en': 'penandatangan', 'rek_nomor': 'rekening', 'rek_bank': 'rekening',
    'rek_cabang': 'rekening', 'rek_nama': 'rekening', 'pk_pt': 'rekening', 'pk_pt_titik': 'rekening', 'pk_kedudukan': 'kedudukan', 'sales_en': 'sales', 'sales_jabatan': 'sales',
    't_ke': 'termin', 't_ke_en': 'termin', 't_persen': 'termin', 't_persen_en': 'termin', 't_id': 'termin', 't_en': 'termin',
    'jabatan_en': 'jabatan', 'proyek_en': 'proyek', 'lokasi_en': 'lokasi', 'hp_en': 'hp', 'up_en': 'up'
}
TETAP = {'t_no', 'p1', 'p2', 'p3', 'p4', 'pk_alamat', 'pk_phone', 'pk_fax', 'pk_email'}

SATUAN = ['', 'Satu', 'Dua', 'Tiga', 'Empat', 'Lima', 'Enam', 'Tujuh', 'Delapan', 'Sembilan', 'Sepuluh', 'Sebelas']
ONES = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen',
        'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen']
TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']


def terbilang(n):
    n = int(n)
    if n == 0:
        return 'Nol'

    def ucap(x):
        if x < 12:
            return SATUAN[x]
        if x < 20:
            return SATUAN[x - 10] + ' Belas'
        if x < 100:
            return f'{SATUAN[x // 10]} Puluh {SATUAN[x % 10]}'
        if x < 200:
            return 'Seratus ' + ucap(x - 100)
        if x < 1000:
            return f'{SATUAN[x // 100]} Ratus {ucap(x % 100)}'
        if x < 2000:
            return 'Seribu ' + ucap(x - 1000)
        for batas, nama in ((10 ** 12, 'Triliun'), (10 ** 9, 'Milyar'), (10 ** 6, 'Juta'), (10 ** 3, 'Ribu')):
            if x >= batas:
                return f'{ucap(x // batas)} {nama} {ucap(x % batas)}'
        return ''
    return ' '.join(ucap(n).split())


def terbilang_en(n):
    n = int(n)
    if n == 0:
        return 'Zero'

    def tiga(x):
        kata = []
        if x >= 100:
            kata += [ONES[x // 100], 'Hundred']
            x %= 100
        if x >= 20:
            kata.append(TENS[x // 10] + (f'-{ONES[x % 10]}' if x % 10 else ''))
        elif x:
            kata.append(ONES[x])
        return kata
    kata = []
    for batas, nama in ((10 ** 12, 'Trillion'), (10 ** 9, 'Billion'), (10 ** 6, 'Million'), (10 ** 3, 'Thousand')):
        if n >= batas:
            kata += tiga(n // batas) + [nama]
            n %= batas
    return ' '.join(kata + tiga(n))


def angka(n):
    return f'{int(n):,}'.replace(',', '.')


def persen_teks(p):
    p = float(p or 0)
    return f'{int(p)}' if p == int(p) else f'{p:g}'.replace('.', ',')


def persen_en(p):
    p = float(p or 0)
    if p == int(p):
        return terbilang_en(p)
    utuh, pecah = f'{p:g}'.split('.')
    return f"{terbilang_en(utuh)} Point {' '.join(ONES[int(d)] or 'Zero' for d in pecah)}"


def urutan_en(hari):
    return 'th' if 10 < hari < 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(hari % 10, 'th')


def tanggal(iso):
    try:
        return dt.date.fromisoformat(iso or '')
    except ValueError:
        return None


def tanggal_id(t):
    return f'{t.day:02d} {BULAN[t.month - 1]} {t.year}'


def no_spk(urut, t, kode='JBV'):
    return f'{urut:03d}/{kode}/SPK/A/{ROMAWI[t.month - 1]}/{t.year}'


def nama_file(nomor, isi):
    pihak = f"{isi['jenis']}. {isi['perusahaan']}" if isi['jenis'] != 'perorangan' else isi['nama']
    return re.sub(r'[\\/:*?"<>|]+', '', f"{nomor.replace('/', '.')} - {pihak}").strip()


def inggris(teks):
    teks = re.sub(r'\b(Bapak|Bpk)\b\.?', 'Mr.', teks or '')
    return re.sub(r'\b(Ibu)\b\.?', 'Mrs.', teks)


def nilai_isian(isi, nomor, master):
    pk, rek, sales, pt = master['penandatangan'], master['rekening'], master['sales'], master['perusahaan']
    spk, co = tanggal(isi['tgl_spk']), tanggal(isi['tgl_co'])
    v = {k: (isi.get(k) or '').strip() for k in ('nama', 'jabatan', 'alamat', 'no_co', 'proyek', 'lokasi')}
    v.update({k: (isi.get(k) or '').strip() or '-' for k in ('phone', 'fax', 'hp', 'email', 'up')})
    v['lokasi'] = v['lokasi'].rstrip('. ')
    v['proyek'] = re.sub(r'^(proyek|project)\s+', '', v['proyek'], flags=re.I)
    v['proyek_en'], v['lokasi_en'] = inggris(v['proyek']), v['lokasi']
    v['hp_en'], v['up_en'] = inggris(v['hp']), inggris(v['up'])
    jabatan_en = {**JABATAN_EN, **master.get('jabatan', {})}
    v['jabatan_en'] = jabatan_en.get(v['jabatan'].lower(), v['jabatan'])
    v['perusahaan'] = f"{isi['jenis']}. {isi['perusahaan'].strip()}" if (isi.get('perusahaan') or '').strip() else ''
    v['no_spk'] = nomor
    v['spk_tanggal'] = f'{HARI[spk.weekday()]}, {tanggal_id(spk)}' if spk else ''
    v['spk_tanggal_en'] = f'{HARI_EN[spk.weekday()]}, {BULAN_EN[spk.month - 1]} {spk.day:02d}' if spk else ''
    v['spk_ord'], v['spk_tahun'] = (urutan_en(spk.day), str(spk.year)) if spk else (' ', ' ')
    v['co_tanggal'] = tanggal_id(co) if co else ''
    v['co_tanggal_en'] = f'{BULAN_EN[co.month - 1]}, {co.day:02d}' if co else ''
    v['co_ord'], v['co_tahun'] = (urutan_en(co.day), str(co.year)) if co else (' ', ' ')
    nilai = int(isi.get('nilai') or 0)
    v['nilai'] = angka(nilai) if nilai else ''
    v['terbilang'] = f'{terbilang(nilai)} Rupiah' if nilai else ' '
    v['terbilang_en'] = f'{terbilang_en(nilai)} Rupiah' if nilai else ' '
    v['pk_nama'], v['pk_jabatan'] = pk.get('nama', ''), pk.get('jabatan', '')
    v['pk_jabatan_en'] = jabatan_en.get(v['pk_jabatan'].lower(), v['pk_jabatan'])
    for k in ('nomor', 'bank', 'cabang', 'nama'):
        v['rek_' + k] = rek.get(k, '')
    v['sales'] = v['sales_en'] = sales.get('nama') or ''
    v['sales_jabatan'] = 'Sales'
    for k in ('alamat', 'phone', 'fax', 'email'):
        v['pk_' + k] = pt.get(k) or '-'
    v['pk_kedudukan'] = (pt.get('kedudukan') or '').rstrip('., ')
    v['pk_pt_titik'] = pt.get('nama', '')
    v['pk_pt'] = re.sub(r'^PT\.\s*', 'PT ', v['pk_pt_titik'])
    termin = isi.get('termin') or [{'persen': 0, 'id': '', 'en': '', 'dp': True}]
    v.update({f'p{i}': str(len(termin) + i) for i in range(1, 5)})
    baris = []
    for i, t in enumerate(termin):
        p = persen_teks(t.get('persen'))
        baris.append({
            'pola': 'penuh' if len(termin) == 1 and float(t.get('persen') or 0) >= 100 else 'dp' if t.get('dp') and i == 0 else 'tahap', 't_no': str(i + 1),
            't_ke': TAHAP[i] if i < len(TAHAP) else f'ke-{i + 1}', 't_ke_en': TAHAP_EN[i] if i < len(TAHAP_EN) else f'{i + 1}th',
            't_persen': f'{p}%' if p != '0' else '', 't_persen_en': f"{p}% ({persen_en(t.get('persen'))})" if p != '0' else '',
            't_id': (t.get('id') or '').strip(), 't_en': (t.get('en') or '').strip()
        })
    return v, baris


def teks_run(run):
    return ''.join((x.text or '') if x.tag == qn('w:t') else '\t' if x.tag == qn('w:tab') else '' for x in run)


def isi_run(run, teks):
    for x in list(run):
        if x.tag != qn('w:rPr'):
            run.remove(x)
    for bagian in re.split(r'(\t)', teks):
        if bagian == '\t':
            run.append(OxmlElement('w:tab'))
        elif bagian:
            t = OxmlElement('w:t')
            t.text = bagian
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
            run.append(t)


def isi_paragraf(p, nilai, tandai):
    runs = p.findall(qn('w:r'))
    penuh = ''.join(teks_run(r) for r in runs)
    if '{{' not in penuh:
        return
    potong = [(m.start(), m.end(), m.group(1)) for m in re.finditer(r'\{\{(.*?)\}\}', penuh)]
    batas = sorted({x for a, b, _ in potong for x in (a, b)})
    pos = 0
    for run in runs:
        teks = teks_run(run)
        awal, akhir = pos, pos + len(teks)
        pos = akhir
        if not teks:
            continue
        titik = [awal] + [b for b in batas if awal < b < akhir] + [akhir]
        for a, b in zip(titik, titik[1:]):
            kunci = next((k for s, e, k in potong if s <= a and b <= e), None)
            mulai = kunci is not None and any(s == a for s, _, _ in potong)
            if kunci is not None and not mulai:
                continue
            baru = copy.deepcopy(run)
            if kunci is None:
                isi_run(baru, teks[a - awal:b - awal])
                run.addprevious(baru)
                continue
            if kunci.startswith('#'):
                continue
            isi = nilai.get(kunci, '')
            field = ASAL.get(kunci, kunci)
            kosong = not isi
            isi_run(baru, isi if not kosong else f"[{LABEL.get(field, field)}]" if tandai else '')
            if not tandai or kunci in TETAP:
                run.addprevious(baru)
                continue
            if kosong:
                sorot(baru)
            run.addprevious(tandai(baru, field))
        run.getparent().remove(run)


def sorot(run):
    pr = run.find(qn('w:rPr'))
    if pr is None:
        pr = OxmlElement('w:rPr')
        run.insert(0, pr)
    h = OxmlElement('w:shd')
    for k, v in (('val', 'clear'), ('color', 'auto'), ('fill', 'FDECC8')):
        h.set(qn('w:' + k), v)
    sesudah = {qn('w:' + k) for k in ('fitText', 'vertAlign', 'rtl', 'cs', 'em', 'lang')}
    pr.insert(next((i for i, x in enumerate(pr) if x.tag in sesudah), len(pr)), h)


def pasang_kop(dokumen, nama, tandai):
    p = dokumen.paragraphs[0]
    for blip in list(p._p.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}blip')):
        dokumen.part.drop_rel(blip.get(qn('r:embed')))
    for r in p._p.findall(qn('w:r')):
        p._p.remove(r)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(0), Pt(42)
    run = p.add_run(nama)
    run.bold, run.font.size = True, Pt(20)
    if tandai:
        p._p.append(tandai(run._r, 'rekening'))


def tanpa_paraf(kaki):
    for r in list(kaki.iter(qn('w:r'))):
        if r.getparent() is not None and r.find('.//{http://schemas.microsoft.com/office/word/2010/wordprocessingGroup}wgp') is not None:
            r.getparent().remove(r)


def baris_akhir(pdf, tabel):
    dokumen = pdfium.PdfDocument(pdf)
    rapat = lambda t: re.sub(r'\W+', '', t).lower()
    kiri = [rapat(dokumen[i].get_textpage().get_text_bounded(right=dokumen[i].get_width() / 2)) for i in range(max(len(dokumen) - 2, 0), len(dokumen))]
    dokumen.close()
    if len(kiri) < 2:
        return None
    sebelum = []
    for tr in reversed(tabel.findall(qn('w:tr'))):
        awal = rapat(''.join(t.text or '' for t in tr.find(qn('w:tc')).iter(qn('w:t'))))[:22]
        if not awal or (awal in kiri[1] and not sebelum):
            continue
        if awal not in kiri[0]:
            break
        if awal[0].isdigit():
            sebelum.append(tr)
    return sebelum[len(sebelum) // 2] if sebelum else None


def pisah_akhir(dokumen, tr):
    tabel, badan = tr.getparent(), dokumen.element.body
    lanjut = OxmlElement('w:tbl')
    for k in ('w:tblPr', 'w:tblGrid'):
        lanjut.append(copy.deepcopy(tabel.find(qn(k))))
    baris = tabel.findall(qn('w:tr'))
    for x in baris[baris.index(tr):]:
        lanjut.append(x)
    p = OxmlElement('w:p')
    tabel.addnext(p)
    p.addnext(lanjut)
    akhir = badan.find(qn('w:sectPr'))
    pr = p.get_or_add_pPr()
    jarak = OxmlElement('w:spacing')
    for k, v in (('before', '0'), ('after', '0'), ('line', '20'), ('lineRule', 'exact')):
        jarak.set(qn('w:' + k), v)
    pr.append(jarak)
    pr.append(copy.deepcopy(akhir))
    jenis = OxmlElement('w:type')
    jenis.set(qn('w:val'), 'continuous')
    akhir.insert([x.tag for x in akhir].index(qn('w:pgSz')), jenis)
    asal, baru = dokumen.sections[0].footer, dokumen.sections[-1].footer
    akhir.remove(akhir.find(qn('w:footerReference')))
    baru.is_linked_to_previous = False
    baru.part._element = copy.deepcopy(asal.part._element)
    tanpa_paraf(baru.part._element)


def buat_docx(isi, nomor, master, pratinjau=False, pdf=None):
    dokumen = docx.Document(os.path.join(FOLDER, 'perorangan.docx' if isi['jenis'] == 'perorangan' else 'badan.docx'))
    nilai, termin = nilai_isian(isi, nomor, master)
    tandai = None
    if pratinjau:
        rel = {}

        def tandai(run, field):
            rid = rel.get(field)
            if not rid:
                rid = rel[field] = dokumen.part.relate_to(f'https://isian/{field}', RT.HYPERLINK, is_external=True)
            a = OxmlElement('w:hyperlink')
            a.set(qn('r:id'), rid)
            a.append(run)
            return a

    if master['rekening'].get('kode', 'JBV') != 'JBV':
        pasang_kop(dokumen, master['perusahaan']['nama'].upper(), tandai)
    contoh = {}
    for tr in dokumen.tables[0]._tbl.findall(qn('w:tr')):
        teks = ''.join(t.text or '' for t in tr.iter(qn('w:t')))
        for k in ('penuh', 'dp', 'tahap'):
            if '{{#%s}}' % k in teks:
                contoh[k] = tr
    for t in termin:
        baris = copy.deepcopy(contoh[t['pola']])
        for p in baris.iter(qn('w:p')):
            isi_paragraf(p, t, tandai)
        contoh['dp'].addprevious(baris)
    for tr in contoh.values():
        tr.getparent().remove(tr)
    for p in list(dokumen.element.body.iter(qn('w:p'))):
        isi_paragraf(p, nilai, tandai)
    tr = baris_akhir(pdf, dokumen.tables[0]._tbl) if pdf else None
    if tr is not None:
        pisah_akhir(dokumen, tr)
    berkas = io.BytesIO()
    dokumen.save(berkas)
    return berkas.getvalue()


def gambar_kotak(halaman, kiri, bawah, kanan, atas, warna):
    x = pdfium_c.FPDFPageObj_CreateNewRect(kiri, bawah, kanan - kiri, atas - bawah)
    pdfium_c.FPDFPageObj_SetFillColor(x, *warna, 255)
    pdfium_c.FPDFPath_SetDrawMode(x, pdfium_c.FPDF_FILLMODE_WINDING, 0)
    pdfium_c.FPDFPage_InsertObject(halaman, x)


def tanpa_kaki(pdf):
    dokumen = pdfium.PdfDocument(pdf)
    halaman = dokumen[len(dokumen) - 1]
    gambar = halaman.render(scale=1).to_pil()
    isi = halaman.get_textpage().get_text_bounded(bottom=BATAS_KAKI), gambar.crop((0, 0, gambar.width, gambar.height - BATAS_KAKI - 1)).tobytes()
    dokumen.close()
    return isi


def hapus_paraf(pdf):
    dokumen = pdfium.PdfDocument(pdf)
    halaman = dokumen[len(dokumen) - 1]
    kotak = [x.get_bounds() for x in halaman.get_objects(max_depth=1) if x.get_bounds()[3] < BATAS_KAKI]
    garis = next((k for k in kotak if k[3] - k[1] < 3 and k[2] - k[0] > 150), None)
    if not garis:
        dokumen.close()
        log.error('garis halaman terakhir tidak ketemu')
        return pdf
    gambar_kotak(halaman, min(k[0] for k in kotak) - 1, min(k[1] for k in kotak) - 1, max(k[2] for k in kotak) + 1, max(k[3] for k in kotak) + 1, (255, 255, 255))
    tengah = (garis[1] + garis[3]) / 2
    gambar_kotak(halaman, garis[0], tengah - .25, garis[2], tengah + .25, (0, 0, 0))
    halaman.gen_content()
    berkas = io.BytesIO()
    dokumen.save(berkas)
    dokumen.close()
    hasil = berkas.getvalue()
    if tanpa_kaki(hasil) != tanpa_kaki(pdf):
        log.error('halaman terakhir berubah saat paraf dihapus, dipakai PDF asli')
        return pdf
    return hasil


_antre = threading.Semaphore(1)
RINGAN = 'pdf:writer_pdf_Export:{"UseTaggedPDF":{"type":"boolean","value":"false"},"ExportBookmarks":{"type":"boolean","value":"false"}}'


class Usang(Exception):
    pass


def ke_pdf(data, masih=None):
    mulai = time.monotonic()
    folder = tempfile.mkdtemp(prefix='spk')
    profil = os.path.join(tempfile.gettempdir(), f'lo-{os.getpid()}')
    try:
        asal = os.path.join(folder, 'spk.docx')
        with open(asal, 'wb') as f:
            f.write(data)
        with _antre:
            if masih and not masih():
                raise Usang
            hasil = subprocess.run(
                ['soffice', f'-env:UserInstallation=file://{profil}', '--headless', '--norestore', '--convert-to', RINGAN if masih else 'pdf', '--outdir', folder, asal],
                capture_output=True, timeout=60)
        tujuan = os.path.join(folder, 'spk.pdf')
        if not os.path.exists(tujuan):
            shutil.rmtree(profil, ignore_errors=True)
            raise RuntimeError(f"soffice {hasil.returncode}: {hasil.stderr.decode(errors='replace')[:400]}")
        with open(tujuan, 'rb') as f:
            pdf = hapus_paraf(f.read())
        log.info('pdf %d ms, %d KB', (time.monotonic() - mulai) * 1000, len(pdf) // 1024)
        return pdf
    finally:
        shutil.rmtree(folder, ignore_errors=True)