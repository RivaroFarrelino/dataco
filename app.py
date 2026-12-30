import datetime as dt
import glob
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
from functools import wraps
from io import BytesIO

import pymysql
from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import arsip
import bc
import co as pembaca
import db
import pindai
import spk

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
log = logging.getLogger('dataco')

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    SECRET_KEY=os.environ.get('SECRET_KEY') or os.urandom(32), MAX_CONTENT_LENGTH=60 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.environ.get('COOKIE_HTTPS', '1') == '1',
    PERMANENT_SESSION_LIFETIME=dt.timedelta(days=14), SEND_FILE_MAX_AGE_DEFAULT=31536000)
app.json.ensure_ascii = False
app.teardown_appcontext(db.tutup)
if not os.environ.get('SECRET_KEY'):
    log.error('SECRET_KEY kosong, user harus login ulang tiap restart')

FOLDER_PDF = os.path.join(tempfile.gettempdir(), 'dataco-pdf')
os.makedirs(FOLDER_PDF, exist_ok=True)
VERSI = hashlib.sha1(b''.join(open(f, 'rb').read() for f in sorted(
    glob.glob(os.path.join(app.root_path, 'static', '*.*')) + glob.glob(os.path.join(app.root_path, 'dokumen', '*.docx')) + [spk.__file__]))).hexdigest()[:10]
PER_HALAMAN = 50
JEDA_PCI = int(os.environ.get('PCI_JEDA') or 600)
TEKS = ('perusahaan', 'nama', 'jabatan', 'alamat', 'no_co', 'proyek', 'lokasi', 'phone', 'fax', 'hp', 'email', 'up')
MASTER = {
    'penandatangan': (('nama', 'jabatan'), ('nama', 'jabatan')),
    'rekening': (('kode', 'nama', 'perusahaan', 'nomor', 'bank', 'cabang', 'kedudukan', 'alamat', 'phone', 'fax', 'email'), ('kode', 'nama', 'nomor', 'bank', 'cabang')),
    'sales': (('nama', 'kode'), ('nama',)),
    'jabatan': (('nama', 'en'), ('nama',)),
    'pola': (('nama',), ('nama',)),
    'termin': (('nama', 'kata', 'id', 'en', 'dp'), ('nama', 'id', 'en'))
}
gagal_masuk = {}
_isyarat = threading.Event()


class Tolak(Exception):
    def __init__(self, pesan, field='', kode=400):
        super().__init__(pesan)
        self.pesan, self.field, self.kode = pesan, field, kode


@app.before_request
def jaga():
    g.mulai = time.monotonic()
    if request.endpoint in ('masuk', 'sehat', 'static'):
        return None
    if request.path.startswith('/api/') and request.method != 'GET' and request.headers.get('X-Dataco') != '1':
        abort(400)
    g.user = db.satu('SELECT id, nama, username, admin, sandi FROM pengguna WHERE id = %s AND aktif = 1', session.get('id', 0))
    if not g.user or session.get('cap') != g.user['sandi'][-12:]:
        session.clear()
        if request.path.startswith('/api/'):
            return jsonify(pesan='Sesi habis, masuk lagi'), 401
        return redirect(url_for('masuk', ke=request.full_path.rstrip('?') if request.method == 'GET' and request.path != '/' else None))
    return None


@app.after_request
def catat(r):
    r.headers['X-Content-Type-Options'] = 'nosniff'
    r.headers['X-Frame-Options'] = 'SAMEORIGIN'
    r.headers['X-Robots-Tag'] = 'noindex, nofollow'
    if request.endpoint != 'static':
        r.headers.setdefault('Cache-Control', 'private, no-cache' if r.mimetype == 'text/html' else 'no-store')
        if request.endpoint != 'sehat':
            log.info('%s %s %d %d ms', request.method, request.path, r.status_code, (time.monotonic() - g.get('mulai', time.monotonic())) * 1000)
    return r


@app.errorhandler(Exception)
def salah(e):
    if isinstance(e, Tolak):
        return jsonify(pesan=e.pesan, field=e.field), e.kode
    kode = e.code if isinstance(e, HTTPException) else 500
    if kode >= 500:
        log.exception('gagal %s %s', request.method, request.path)
    pesan = {404: 'Tidak ditemukan', 413: 'File terlalu besar'}.get(kode, 'Terjadi kendala. Coba lagi.')
    if request.path.startswith('/api/'):
        return jsonify(pesan=pesan), kode
    return render_template('pesan.html', pesan=pesan), kode


@app.context_processor
def umum():
    return {'versi': VERSI, 'user': g.get('user'), 'angka': spk.angka}


@app.template_filter('waktu')
def waktu(t):
    return f'{t.day} {spk.BULAN[t.month - 1][:3]} {t.year}' if t else ''


def khusus_super(f):
    @wraps(f)
    def bungkus(*a, **k):
        if not g.user['admin']:
            raise Tolak('Khusus super', kode=403)
        return f(*a, **k)
    return bungkus


@app.get('/health')
def sehat():
    try:
        db.satu('SELECT 1')
        return jsonify(status='ok')
    except pymysql.err.MySQLError as e:
        log.error('health: %s', e)
        return jsonify(status='db_error'), 503


@app.route('/masuk', methods=['GET', 'POST'])
def masuk():
    pesan = nama = ''
    ke = request.values.get('ke', '')
    ke = ke if re.match(r'^/(?![/\\])', ke) else '/'
    if request.method == 'POST':
        nama = request.form.get('username', '').strip().lower()
        kunci = f'{request.remote_addr}|{nama}'
        coba = [t for t in gagal_masuk.get(kunci, []) if time.time() - t < 600]
        user = db.satu('SELECT * FROM pengguna WHERE username = %s AND aktif = 1', nama)
        if len(coba) >= 8:
            pesan = 'Terlalu banyak percobaan. Coba lagi 10 menit lagi.'
        elif user and check_password_hash(user['sandi'], request.form.get('sandi', '')):
            gagal_masuk.pop(kunci, None)
            session.clear()
            session.permanent = True
            session.update(id=user['id'], cap=user['sandi'][-12:])
            return redirect(ke)
        else:
            gagal_masuk[kunci] = coba + [time.time()]
            pesan = 'Username atau kata sandi salah'
    return render_template('masuk.html', pesan=pesan, nama=nama, ke=ke)


@app.post('/keluar')
def keluar():
    session.clear()
    return redirect(url_for('masuk'))


@app.get('/')
def beranda():
    return render_template('beranda.html', halaman='upload', baris=db.semua('SELECT id, no_co, no_so, pihak FROM co ORDER BY diubah DESC, id DESC LIMIT 8'))


@app.get('/co')
def daftar():
    cari = request.args.get('cari', '').strip()
    hal = max(request.args.get('hal', 1, type=int), 1)
    syarat, nilai = '', []
    for kata in cari.split()[:6]:
        syarat += " AND CONCAT_WS(' ', no_co, no_so, pihak, proyek, IF(spk_urut IS NULL, '', CONCAT(LPAD(spk_urut, 3, '0'), '/', spk_kode, '/SPK/A'))) LIKE %s"
        nilai.append('%' + re.sub(r'([%_\\])', r'\\\1', kata) + '%')
    n = db.satu(f"SELECT COUNT(*) semua, COALESCE(SUM(kurang = ''), 0) ready FROM co WHERE 1 = 1{syarat}", *nilai)
    jumlah = {'pending': int(n['semua'] - n['ready']), 'ready': int(n['ready'])}
    status = request.args.get('status')
    if status not in jumlah or (cari and not jumlah[status]):
        status = 'pending' if jumlah['pending'] else 'ready'
    pilah = "kurang = ''" if status == 'ready' else "(kurang IS NULL OR kurang <> '')"
    baris = db.semua('SELECT id, no_co, no_so, pihak, proyek, nilai, kurang, isi, spk_tahun, spk_bulan, spk_kode, spk_urut, diubah FROM co '
                     f'WHERE {pilah}{syarat} ORDER BY diubah DESC, id DESC LIMIT %s OFFSET %s',
                     *nilai, PER_HALAMAN + 1, (hal - 1) * PER_HALAMAN)
    for b in baris:
        b['spk'] = spk.no_spk(b['spk_urut'], dt.date(b['spk_tahun'], b['spk_bulan'], 1), b['spk_kode']) if b['spk_urut'] else ''
        b['perlu'] = ', '.join(pembaca.nama_kurang([k for k in (b['kurang'] or '').split(',') if k], json.loads(b.pop('isi'))))
    return render_template('daftar.html', halaman='daftar', baris=baris[:PER_HALAMAN], cari=cari, hal=hal, lanjut=len(baris) > PER_HALAMAN, status=status, jumlah=jumlah)


def ambil(co_id):
    r = db.satu('SELECT * FROM co WHERE id = %s', co_id)
    if not r:
        abort(404)
    for k in ('isi', 'dasar', 'pdf', 'so'):
        r[k] = json.loads(r[k]) if r[k] else None
    return r


def simpan(r, ganti_kode=False):
    isi = r['isi']
    pihak = f"{isi['jenis']}. {isi['perusahaan']}" if isi['jenis'] != 'perorangan' else isi['nama']
    nilai = dict(kunci=r['kunci'], no_co=isi['no_co'][:80], no_so=r['no_so'], pihak=pihak[:200], proyek=isi['proyek'][:255], nilai=isi['nilai'],
                 kurang=','.join(pembaca.kurang(isi, master_co(isi))),
                 isi=json.dumps(isi, ensure_ascii=False), dasar=json.dumps(r['dasar'], ensure_ascii=False),
                 pdf=json.dumps(r['pdf'], ensure_ascii=False) if r['pdf'] else None, so=json.dumps(r['so'], ensure_ascii=False) if r['so'] else None,
                 spk_tahun=r.get('spk_tahun'), spk_bulan=r.get('spk_bulan'), spk_kode=r.get('spk_kode'), spk_urut=r.get('spk_urut'), diubah_oleh=g.user['nama'])
    if r.get('id'):
        if db.jalan('UPDATE berkas b JOIN co c ON c.id = b.co_id SET b.drive_nama = NULL WHERE c.id = %s AND (c.no_co <> %s OR c.no_so <> %s)', r['id'], nilai['no_co'], nilai['no_so']):
            arsip.colek()
        if r.get('spk_urut'):
            db.jalan('UPDATE nomor SET kunci = %s WHERE tahun = %s AND bulan = %s AND kode = %s AND urut = %s', r['kunci'], r['spk_tahun'], r['spk_bulan'], r['spk_kode'], r['spk_urut'])
        db.jalan(f"UPDATE co SET {', '.join(f'{k} = %s' for k in nilai)} WHERE id = %s", *nilai.values(), r['id'])
    else:
        r['id'] = db.jalan(f"INSERT INTO co ({', '.join(nilai)}) VALUES ({', '.join(['%s'] * len(nilai))})", *nilai.values())
    atur_nomor(r, not nilai['kurang'], ganti_kode)
    return r


def deret(r):
    tgl = spk.tanggal(r['isi']['tgl_spk'])
    kode = db.master_satu('rekening', r['isi'].get('rekening')).get('kode') or 'JBV'
    return (tgl.year, tgl.month, kode) if tgl else None


def milik(r, d):
    n = db.satu('SELECT n.urut FROM nomor n LEFT JOIN co c ON c.spk_tahun = n.tahun AND c.spk_bulan = n.bulan AND c.spk_kode = n.kode AND c.spk_urut = n.urut '
                'WHERE n.tahun = %s AND n.bulan = %s AND n.kode = %s AND n.kunci = %s AND (c.id IS NULL OR c.id = %s) ORDER BY n.urut DESC LIMIT 1', *d, r['kunci'], r['id'])
    return n['urut'] if n else None


def nomor(r):
    if not r.get('spk_urut') or not r['isi'].get('tgl_spk'):
        return ''
    return spk.no_spk(r['spk_urut'], dt.date(r['spk_tahun'], r['spk_bulan'], 1), r['spk_kode'])


def tetapkan_nomor(r):
    if r.get('spk_urut'):
        return nomor(r)
    d = deret(r)
    for _ in range(12):
        urut = milik(r, d)
        try:
            if not urut:
                terisi = {b['urut'] for b in db.semua('SELECT urut FROM nomor WHERE tahun = %s AND bulan = %s AND kode = %s FOR UPDATE', *d)}
                urut = next(n for n in range(1, len(terisi) + 2) if n not in terisi)
                db.jalan('INSERT INTO nomor (tahun, bulan, kode, urut, kunci) VALUES (%s, %s, %s, %s, %s)', *d, urut, r['kunci'])
            db.jalan('UPDATE co SET spk_tahun = %s, spk_bulan = %s, spk_kode = %s, spk_urut = %s, diubah = diubah WHERE id = %s', *d, urut, r['id'])
            r.update(spk_tahun=d[0], spk_bulan=d[1], spk_kode=d[2], spk_urut=urut)
            log.info('nomor %s untuk co %d', nomor(r), r['id'])
            return nomor(r)
        except pymysql.err.IntegrityError:
            continue
    raise Tolak('No. SPK belum bisa dibuat. Coba lagi.', 'no_spk')


def lepas_nomor(r):
    lama = r['spk_tahun'], r['spk_bulan'], r['spk_kode'], r['spk_urut']
    db.jalan('UPDATE co SET spk_tahun = NULL, spk_bulan = NULL, spk_kode = NULL, spk_urut = NULL WHERE id = %s', r['id'])
    db.jalan('DELETE FROM nomor WHERE tahun = %s AND bulan = %s AND kode = %s AND urut = %s AND dipakai = 0', *lama)
    r.update(spk_tahun=None, spk_bulan=None, spk_kode=None, spk_urut=None)


def atur_nomor(r, lengkap, ganti_kode=False):
    d = deret(r)
    if r.get('spk_urut') and d and ((r['spk_tahun'], r['spk_bulan']) != d[:2] or ganti_kode and r['spk_kode'] != d[2]):
        lepas_nomor(r)
    if lengkap and d:
        tetapkan_nomor(r)


def master_co(isi):
    hasil = {k: db.master_satu(k, isi.get(k)) for k in ('penandatangan', 'rekening', 'sales')}
    rek = hasil['rekening']
    utama = next((m for m in db.master('rekening') if m['utama']), {})
    hasil['perusahaan'] = {'nama': rek.get('perusahaan') or pembaca.rapikan(rek.get('nama', '')),
                           **{k: rek.get(k) or utama.get(k, '') for k in ('kedudukan', 'alamat', 'phone', 'fax', 'email')}}
    hasil['jabatan'] = {m['nama'].lower(): m['en'] for m in db.master('jabatan') if m.get('en')}
    return hasil


def tampil(r):
    isi = r['isi']
    master = master_co(isi)
    return {'id': r['id'], 'no_so': r['no_so'], 'isi': isi, 'no_spk': nomor(r), 'kedudukan': master['perusahaan']['kedudukan'],
            'bc': bool(r['so']) and not r['so'].get('_ulang'), 'pci': bool((r['so'] or {}).get('_pci')), 'kurang': pembaca.kurang(isi, master),
            'pilihan': pembaca.pilihan(isi, r['pdf'], r['so'])}


def id_sales(so, pdf):
    daftar = db.master('sales')
    kode = ((so or {}).get('Salesperson_Code') or '').strip().upper()
    nama = ((pdf or {}).get('sales') or '').strip()
    for s in daftar:
        if kode and (s.get('kode') or '').upper() == kode:
            return s['id_master']
    for s in daftar:
        if nama and s['nama'].lower() == nama.lower() and not (kode and s.get('kode')):
            if kode:
                isi = {k: v for k, v in s.items() if k not in ('id_master', 'utama')}
                db.jalan('UPDATE master SET data = %s WHERE id = %s', json.dumps({**isi, 'kode': kode}, ensure_ascii=False), s['id_master'])
            return s['id_master']
    nama = nama or re.sub(r'^SALES[-_ ]*', '', kode).replace('-', ' ').title()
    if not nama or len(nama) > 60:
        return None
    return db.jalan("INSERT INTO master (jenis, data) VALUES ('sales', %s)",
                    json.dumps({'kode': kode, 'nama': nama}, ensure_ascii=False))


def cari_so(no_so, no_co):
    if no_so:
        hasil = bc.cari(so=no_so)
        if hasil:
            return hasil[0]
    if pembaca.POLA_CO.match(no_co or ''):
        hasil = bc.cari(co=pembaca.kunci(no_co))
        sama = [s for s in hasil if (s['External_Document_No'] or '').strip().upper() == no_co.upper()] or hasil
        if len({s['No'] for s in sama}) == 1:
            return sama[0]
    return None


def masukkan(pdf, so, no_so='', r=None, jaga=False):
    dasar = pembaca.usulan(pdf, so, db.master('termin'))
    kunci = pembaca.kunci(dasar['no_co'], (so or {}).get('No') or no_so)
    if not r:
        lama = db.satu('SELECT id FROM co WHERE kunci = %s', kunci) if kunci else None
        r = ambil(lama['id']) if lama else None
    if r:
        pdf, lama = pdf or r['pdf'], r['so'] or {}
        if so and so['No'] == lama.get('No') and lama.get('_pci'):
            so['_pci'] = lama['_pci']
        elif so and lama and r['isi'].get('tgl_spk') == lama.get('_pci'):
            r['isi']['tgl_spk'] = ''
        so = so or r['so']
        dasar = pembaca.usulan(pdf, so, db.master('termin'))
        r['isi'], berubah = pembaca.gabung(r['isi'], r['dasar'], dasar, jaga)
        sales = id_sales(so, pdf)
        if sales and (not r['isi'].get('sales') or (so and (r['so'] or {}).get('Salesperson_Code') != so.get('Salesperson_Code'))):
            r['isi']['sales'] = sales
        r.update(dasar=dasar, pdf=pdf, so=so, no_so=(so or {}).get('No') or r['no_so'] or no_so)
        baru = pembaca.kunci(dasar['no_co'], r['no_so'])
        if r['kunci'].startswith(('SO:', 'FILE:')) and baru and not db.satu('SELECT id FROM co WHERE kunci = %s', baru):
            r['kunci'] = baru
        simpan(r)
        return r, [pembaca.NAMA_FIELD[k] for k in berubah], False
    utama = {k: next((m['id_master'] for m in db.master(k) if m['utama']), None) for k in ('penandatangan', 'rekening')}
    isi = {**dasar, **utama, 'sales': id_sales(so, pdf)}
    r = {'kunci': kunci or f'FILE:{os.urandom(8).hex()}', 'no_so': (so or {}).get('No') or no_so, 'isi': isi, 'dasar': dasar, 'pdf': pdf, 'so': so}
    return simpan(r), [], True


def baca_scan(data, cap, pdf):
    lama = db.satu('SELECT pdf FROM berkas WHERE hash = %s LIMIT 1', cap)
    lama = json.loads(lama['pdf']) if lama and lama['pdf'] else {}
    if lama.get('scan'):
        return lama, ''
    if not pindai.aktif():
        log.error('OPENAI_API_KEY kosong, scan tidak dibaca')
        return pdf, 'PDF hasil scan, isi datanya manual'
    try:
        return pindai.baca_scan(data), 'Dibaca dari scan, cek lagi isiannya'
    except pindai.PindaiGagal as e:
        log.error('scan gagal: %s', e)
        return pdf, 'Scan belum terbaca, isi datanya manual'


@app.post('/api/unggah')
def unggah():
    berkas = request.files.get('berkas')
    if not berkas:
        raise Tolak('Pilih file PDF')
    data, nama = berkas.read(), os.path.basename(berkas.filename or 'CO.pdf')[:255]
    if not data.startswith(b'%PDF'):
        raise Tolak(f'{nama} bukan PDF')
    try:
        pdf = pembaca.baca_co(data)
    except pembaca.TidakTerbaca:
        raise Tolak(f'{nama} rusak atau terkunci') from None
    cap, pesan = hashlib.sha256(data).hexdigest(), ''
    if pindai.perlu(pdf):
        pdf, pesan = baca_scan(data, cap, pdf)
    if not pdf['no_co'] or pdf.get('scan'):
        m = re.search(r'JBV[./_-](\d+)[./_-]([A-Z])[./_-](\d{1,2})[./_-](\d{4})[./_-]([A-Z]+)', nama, re.I)
        pdf['no_co'] = '/'.join(('JBV',) + m.groups()).upper() if m and not pembaca.kunci(pdf['no_co']).endswith('/'.join(m.groups()).upper()) else pdf['no_co']
    m = pembaca.POLA_SO.search(nama)
    no_so = m.group(1).upper() if m else pdf['no_so']
    with db.kunci('unggah'), db.sekaligus():
        r, berubah, baru = catat_unggah(pdf, no_so, cap, nama, data)
    arsip.colek()
    if berubah is None:
        berubah, pesan = [], f"R.{pembaca.revisi(pdf['no_co']):02d} diarsipkan, SPK tetap ikut CO pertama"
    return jsonify(id=r['id'], no_co=r['isi']['no_co'] or nama, baru=baru, berubah=berubah, pesan=pesan)


def catat_unggah(pdf, no_so, cap, nama, data):
    revisi, kunci = pembaca.revisi(pdf['no_co']), pembaca.kunci(pdf['no_co'], no_so)
    ada = db.satu('SELECT id, pdf FROM co WHERE kunci = %s', kunci) if kunci else None
    if ada and ada['pdf'] and revisi > pembaca.revisi(json.loads(ada['pdf'])['no_co']):
        r, berubah, baru = ambil(ada['id']), None, False
    else:
        lama = None if ada else db.satu("SELECT c.id FROM berkas b JOIN co c ON c.id = b.co_id WHERE b.hash = %s AND c.kunci LIKE 'FILE:%%' LIMIT 1", cap)
        r, berubah, baru = masukkan(pdf, None, no_so, ambil(lama['id']) if lama else None)
        if r['so']:
            r['so']['_ulang'] = True
            simpan(r)
    db.jalan('UPDATE berkas SET drive_nama = NULL WHERE co_id = %s', r['id'])
    db.jalan('INSERT INTO berkas (co_id, revisi, no_co, nama, hash, data, pdf) VALUES (%s, %s, %s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE drive = IF(hash = VALUES(hash), drive, NULL), '
             'no_co = VALUES(no_co), nama = VALUES(nama), hash = VALUES(hash), data = VALUES(data), pdf = VALUES(pdf), diunggah = NOW()',
             r['id'], revisi, pdf['no_co'][:80], nama, cap, data, json.dumps(pdf, ensure_ascii=False))
    return r, berubah, baru


def gabung_bc(co_id):
    r = ambil(co_id)
    if r['so'] and not r['so'].get('_ulang'):
        return None, []
    so = cari_so(r['no_so'], r['isi']['no_co'])
    if not so:
        return None, []
    with db.kunci(co_id):
        r = ambil(co_id)
        pertama = not r['so']
        r, berubah, _ = masukkan(None, so, '', r, jaga=pertama)
    _isyarat.set()
    return r, [] if pertama else berubah


def gabung_pci(co_id, tanggal):
    with db.kunci(co_id):
        r = ambil(co_id)
        if not r['so'] or r['so'].get('_pci') == tanggal:
            return r
        r['so']['_pci'] = tanggal
        return masukkan(None, None, '', r, jaga=True)[0]


@app.post('/api/co/<int:co_id>/bc')
def ambil_bc(co_id):
    try:
        r, berubah = gabung_bc(co_id)
    except bc.BcGagal:
        raise Tolak('Data BC belum terambil', kode=502) from None
    return jsonify(co=tampil(r), sales=db.master('sales'), berubah=berubah) if r else jsonify(co=None)


@app.post('/api/co/<int:co_id>/pci')
def ambil_pci(co_id):
    r = ambil(co_id)
    if not r['so'] or r['so'].get('_pci'):
        return jsonify(co=None)
    try:
        tanggal = bc.cari_pci([r['no_so']]).get(r['no_so'])
    except bc.BcGagal:
        raise Tolak('Tanggal PCI belum terambil', kode=502) from None
    db.jalan('UPDATE co SET pci_cek = NOW(), diubah = diubah WHERE id = %s', co_id)
    return jsonify(co=tampil(gabung_pci(co_id, tanggal)) if tanggal else None)


def periksa():
    if not db.satu("SELECT GET_LOCK('dataco-periksa', 0) k")['k']:
        return
    try:
        for b in db.semua("SELECT id FROM co WHERE so IS NULL AND NOT EXISTS (SELECT 1 FROM nomor n WHERE n.kunci = co.kunci AND n.dipakai = 1) AND (no_co LIKE 'JBV/%%' OR no_so <> '') AND dibuat BETWEEN NOW() - INTERVAL 90 DAY AND NOW() - INTERVAL 2 MINUTE "
                          'AND (pci_cek IS NULL OR pci_cek < NOW() - INTERVAL 3 HOUR) ORDER BY pci_cek LIMIT 10'):
            db.jalan('UPDATE co SET pci_cek = NOW(), diubah = diubah WHERE id = %s', b['id'])
            if gabung_bc(b['id'])[0]:
                db.jalan('UPDATE co SET pci_cek = NULL, diubah = diubah WHERE id = %s', b['id'])
        for _ in range(20):
            daftar = db.semua("SELECT id, no_so FROM co WHERE so IS NOT NULL AND no_so <> '' AND FIND_IN_SET('tgl_spk', kurang) AND (pci_cek IS NULL OR pci_cek < NOW() - INTERVAL 1 HOUR) ORDER BY pci_cek LIMIT 10")
            if not daftar:
                break
            db.jalan(f"UPDATE co SET pci_cek = NOW(), diubah = diubah WHERE id IN ({', '.join(['%s'] * len(daftar))})", *[b['id'] for b in daftar])
            hasil = bc.cari_pci([b['no_so'] for b in daftar])
            for b in daftar:
                if hasil.get(b['no_so']):
                    gabung_pci(b['id'], hasil[b['no_so']])
    except bc.BcGagal as e:
        log.error('periksa berhenti sementara: %s', e)
    finally:
        db.satu("SELECT RELEASE_LOCK('dataco-periksa') k")


def pantau():
    while True:
        _isyarat.wait(JEDA_PCI)
        _isyarat.clear()
        try:
            with app.app_context():
                g.user = {'nama': 'Sistem'}
                periksa()
        except Exception:
            log.exception('pantau PCI berhenti sementara')
        time.sleep(5)


def hitung_kurang():
    master = {}
    for r in db.semua('SELECT id, isi, kurang, spk_urut FROM co ORDER BY id'):
        isi = json.loads(r['isi'])
        kunci = tuple(isi.get(k) for k in ('penandatangan', 'rekening', 'sales'))
        if kunci not in master:
            master[kunci] = master_co(isi)
        kurang = ','.join(pembaca.kurang(isi, master[kunci]))
        if kurang != r['kurang']:
            db.jalan('UPDATE co SET kurang = %s, diubah = diubah WHERE id = %s', kurang, r['id'])
        if not kurang and not r['spk_urut']:
            with db.kunci(r['id']):
                tetapkan_nomor(ambil(r['id']))


@app.post('/api/co/<int:co_id>/so')
def lewat_so(co_id):
    no_so = re.sub(r'[^A-Z0-9]', '', str((request.get_json(silent=True) or {}).get('no_so', '')).upper())
    r = ambil(co_id)
    if not no_so:
        raise Tolak('Isi No. SO', 'no_so')
    try:
        hasil = bc.cari(so=no_so)
    except bc.BcGagal:
        raise Tolak('Business Central belum bisa dihubungi. Coba lagi.', 'no_so', 502) from None
    if not hasil:
        raise Tolak(f'{no_so} tidak ada di Business Central', 'no_so', 404)
    r, berubah, baru = masukkan(r['pdf'], hasil[0], no_so, r)
    return jsonify(id=r['id'], no_co=r['isi']['no_co'], baru=baru, berubah=berubah, co=tampil(r), sales=db.master('sales'))


@app.get('/co/<int:co_id>')
def editor(co_id):
    r = ambil(co_id)
    pilih = {k: db.master(k, True) for k in ('penandatangan', 'rekening', 'sales')}
    for k, daftar in pilih.items():
        aktif = {m['id_master'] for m in db.master(k)}
        pilih[k] = [m for m in daftar if m['id_master'] in aktif or m['id_master'] == r['isi'].get(k)]
    berkas = db.satu('SELECT nama FROM berkas WHERE co_id = %s ORDER BY revisi LIMIT 1', co_id)
    return render_template('co.html', halaman='daftar', data=tampil(r), master={**pilih, 'termin': db.master('termin'), 'jabatan': db.master('jabatan'), 'pola': daftar_pola()}, berkas=berkas)


def daftar_pola():
    kalimat = db.master('termin')
    return [{'id_master': p['id_master'], 'utama': False, 'nama': p['nama'], 'termin': p.get('termin') or pembaca.susun_termin(
        list(zip(p['persen'], pembaca.pola_termin(p['persen']))), kalimat)} for p in db.master('pola')]


def catat_jabatan(nama):
    nama = re.sub(r'\s+', ' ', nama or '').strip()[:80]
    if nama and nama.lower() not in [m['nama'].lower() for m in db.master('jabatan')]:
        db.jalan("INSERT INTO master (jenis, data) VALUES ('jabatan', %s)", json.dumps({'nama': nama, 'en': spk.JABATAN_EN.get(nama.lower(), '')}, ensure_ascii=False))
        log.info('jabatan baru: %s', nama)


def bersih_termin(daftar):
    hasil = []
    for t in (daftar if isinstance(daftar, list) else [])[:8]:
        try:
            persen = round(min(max(float(t.get('persen') or 0), 0), 100), 2)
        except (TypeError, ValueError):
            persen = 0
        hasil.append({'persen': persen, 'kalimat': t.get('kalimat') if isinstance(t.get('kalimat'), int) else None,
                      'id': str(t.get('id') or '').strip()[:300], 'en': str(t.get('en') or '').strip()[:300], 'dp': bool(t.get('dp'))})
    return hasil


@app.patch('/api/co/<int:co_id>')
def ubah(co_id):
    with db.kunci(co_id):
        return ubah_isi(co_id)


def ubah_isi(co_id):
    r, masukan = ambil(co_id), request.get_json(silent=True) or {}
    isi = r['isi']
    if masukan.get('jenis') in ('perorangan', 'PT', 'CV'):
        isi = r['isi'] = pembaca.ganti_jenis(isi, masukan['jenis'], r['dasar'])
    for k, v in masukan.items():
        if k in TEKS:
            isi[k] = re.sub(r'\s+', ' ', str(v or '')).strip()[:500]
        elif k in ('tgl_co', 'tgl_spk'):
            isi[k] = v if spk.tanggal(str(v or '')) else ''
        elif k == 'nilai':
            angka = re.sub(r'\D', '', str(v or ''))[:15]
            isi[k] = int(angka) if angka else None
        elif k == 'termin':
            isi[k] = bersih_termin(v)
        elif k in ('penandatangan', 'rekening', 'sales'):
            isi[k] = v if isinstance(v, int) and db.master_satu(k, v) else isi.get(k)
    if 'no_co' in masukan and pembaca.POLA_CO.match(isi['no_co']):
        kunci = pembaca.kunci(isi['no_co'])
        if not db.satu('SELECT id FROM co WHERE kunci = %s', kunci):
            r['kunci'] = kunci
    if 'kedudukan' in masukan and db.master_satu('rekening', isi.get('rekening')):
        data = {k: v for k, v in db.master_satu('rekening', isi['rekening']).items() if k != 'id_master'}
        data['kedudukan'] = re.sub(r'\s+', ' ', str(masukan['kedudukan'] or '')).strip()[:400]
        db.jalan('UPDATE master SET data = %s WHERE id = %s', json.dumps(data, ensure_ascii=False), isi['rekening'])
    simpan(r, ganti_kode='rekening' in masukan)
    return jsonify(tampil(r))


@app.delete('/api/co/<int:co_id>')
def hapus(co_id):
    r = ambil(co_id)
    db.jalan('DELETE FROM co WHERE id = %s', co_id)
    db.jalan('DELETE FROM nomor WHERE kunci = %s AND dipakai = 0', r['kunci'])
    log.info('hapus co %d %s oleh %s', co_id, r['no_co'], g.user['username'])
    return jsonify(ok=True)


def buat_pdf(r, teks, pratinjau, masih=None):
    master = master_co(r['isi'])
    cap = hashlib.sha1(json.dumps([VERSI, r['isi'], teks, master, pratinjau], sort_keys=True).encode()).hexdigest()
    jalur = os.path.join(FOLDER_PDF, cap + '.pdf')
    if not os.path.exists(jalur):
        data = spk.ke_pdf(spk.buat_docx(r['isi'], teks, master, pratinjau), masih)
        sementara = f'{jalur}.{os.getpid()}.{time.monotonic_ns()}'
        with open(sementara, 'wb') as f:
            f.write(data)
        os.replace(sementara, jalur)
        lama = sorted(glob.glob(os.path.join(FOLDER_PDF, '*.pdf')), key=os.path.getmtime)[:-150]
        for x in lama:
            try:
                os.remove(x)
            except FileNotFoundError:
                pass
    with open(jalur, 'rb') as f:
        return f.read()


@app.get('/api/co/<int:co_id>/pratinjau')
def pratinjau(co_id):
    r = ambil(co_id)
    try:
        return Response(buat_pdf(r, nomor(r), True, lambda: ambil(co_id)['isi'] == r['isi']), mimetype='application/pdf')
    except spk.Usang:
        return jsonify(pesan='usang'), 409


@app.get('/co/<int:co_id>/unduh.<jenis>')
def unduh(co_id, jenis):
    if jenis not in ('docx', 'pdf'):
        abort(404)
    r = ambil(co_id)
    if pembaca.kurang(r['isi'], master_co(r['isi'])):
        return redirect(url_for('editor', co_id=co_id))
    with db.kunci(co_id):
        r = ambil(co_id)
        teks = tetapkan_nomor(r)
        db.jalan('UPDATE nomor SET dipakai = 1 WHERE tahun = %s AND bulan = %s AND kode = %s AND urut = %s', r['spk_tahun'], r['spk_bulan'], r['spk_kode'], r['spk_urut'])
    catat_jabatan(r['isi']['jabatan'])
    data = buat_pdf(r, teks, False) if jenis == 'pdf' else spk.buat_docx(r['isi'], teks, master_co(r['isi']), pdf=buat_pdf(r, teks, True))
    log.info('unduh %s %s oleh %s', teks, jenis, g.user['username'])
    return send_file(BytesIO(data), as_attachment=True, download_name=f"{spk.nama_file(teks, r['isi'])}.{jenis}", max_age=0)


@app.get('/co/<int:co_id>/berkas')
def lihat_berkas(co_id):
    b = db.satu('SELECT nama, data FROM berkas WHERE co_id = %s ORDER BY revisi LIMIT 1', co_id)
    if not b:
        abort(404)
    return send_file(BytesIO(b['data']), mimetype='application/pdf', download_name=b['nama'], max_age=0)


def isi_master():
    data = {**{k: db.master(k) for k in MASTER if k != 'pola'}, 'pola': daftar_pola()}
    if g.user['admin']:
        data['pengguna'] = [{**u, 'admin': bool(u['admin']), 'aktif': bool(u['aktif'])} for u in
                            db.semua('SELECT id AS id_master, nama, username, admin, aktif FROM pengguna ORDER BY aktif DESC, nama')]
    return data


@app.get('/master')
def halaman_master():
    return render_template('master.html', halaman='master', data=isi_master())


@app.post('/api/master/<jenis>')
def simpan_master(jenis):
    if jenis not in MASTER:
        abort(404)
    masukan = request.get_json(silent=True) or {}
    kolom, wajib = MASTER[jenis]
    data = {k: bool(masukan.get(k)) if k == 'dp' else str(masukan.get(k) or '').strip()[:400] for k in kolom}
    for k in wajib:
        if not data[k]:
            raise Tolak('Wajib diisi', k)
    if 'kode' in data:
        data['kode'] = data['kode'].upper()
    if jenis == 'jabatan' and not data['en']:
        data['en'] = spk.JABATAN_EN.get(data['nama'].lower(), '')
    if jenis in ('jabatan', 'pola') and any(m['nama'].lower() == data['nama'].lower() and m['id_master'] != masukan.get('id_master') for m in db.master(jenis)):
        raise Tolak(f"{data['nama']} sudah ada", 'nama')
    if jenis == 'pola':
        lama = {k: v for k, v in db.master_satu(jenis, masukan.get('id_master')).items() if k in ('persen', 'termin')}
        termin = bersih_termin(masukan.get('termin')) if not lama else []
        if not lama and (not termin or abs(sum(t['persen'] for t in termin) - 100) > .001 or any(not t['id'] or not t['en'] or t['persen'] <= 0 for t in termin)):
            raise Tolak('Lengkapi termin dulu', 'nama')
        data.update(lama or {'termin': termin})
    if jenis == 'rekening' and not re.fullmatch(r'[A-Z0-9]{2,8}', data['kode']):
        raise Tolak('Huruf atau angka, tanpa spasi', 'kode')
    teks, id_master = json.dumps(data, ensure_ascii=False), masukan.get('id_master')
    if id_master:
        if not db.master_satu(jenis, id_master):
            abort(404)
        db.jalan('UPDATE master SET data = %s WHERE id = %s', teks, id_master)
    else:
        id_master = db.jalan('INSERT INTO master (jenis, data) VALUES (%s, %s)', jenis, teks)
    if masukan.get('utama'):
        db.jalan('UPDATE master SET utama = (id = %s) WHERE jenis = %s', id_master, jenis)
    if jenis == 'rekening':
        hitung_kurang()
    return jsonify(isi_master())


@app.delete('/api/master/<jenis>/<int:id_master>')
def hapus_master(jenis, id_master):
    if jenis not in MASTER:
        abort(404)
    daftar = db.master(jenis)
    if len(daftar) < 2:
        raise Tolak('Sisakan minimal satu')
    if any(m['id_master'] == id_master and m['utama'] for m in daftar):
        raise Tolak('Pilih utama yang lain dulu')
    db.jalan('UPDATE master SET aktif = 0 WHERE id = %s AND jenis = %s', id_master, jenis)
    return jsonify(isi_master())


@app.post('/api/master/pengguna')
@khusus_super
def simpan_pengguna():
    m = request.get_json(silent=True) or {}
    nama, username, sandi = str(m.get('nama') or '').strip()[:100], str(m.get('username') or '').strip().lower()[:60], str(m.get('sandi') or '')
    if not nama:
        raise Tolak('Wajib diisi', 'nama')
    if not re.fullmatch(r'[a-z0-9._-]{3,60}', username):
        raise Tolak('Minimal 3 huruf atau angka, tanpa spasi', 'username')
    if (sandi or not m.get('id_master')) and len(sandi) < 8:
        raise Tolak('Minimal 8 karakter', 'sandi')
    try:
        if m.get('id_master'):
            sendiri = m['id_master'] == g.user['id']
            db.jalan('UPDATE pengguna SET nama = %s, username = %s, admin = %s, aktif = %s WHERE id = %s', nama, username,
                     1 if sendiri else int(bool(m.get('admin'))), 1 if sendiri else int(bool(m.get('aktif'))), m['id_master'])
            if sandi:
                ganti_sandi(m['id_master'], sandi)
        else:
            db.jalan('INSERT INTO pengguna (nama, username, sandi, admin) VALUES (%s, %s, %s, %s)', nama, username, generate_password_hash(sandi), int(bool(m.get('admin'))))
    except pymysql.err.IntegrityError:
        raise Tolak('Username sudah dipakai', 'username') from None
    return jsonify(isi_master())


def ganti_sandi(id_user, sandi):
    sandi = generate_password_hash(sandi)
    db.jalan('UPDATE pengguna SET sandi = %s WHERE id = %s', sandi, id_user)
    if id_user == g.user['id']:
        session['cap'] = sandi[-12:]


@app.post('/api/sandi')
def sandi_sendiri():
    m = request.get_json(silent=True) or {}
    if not check_password_hash(g.user['sandi'], str(m.get('lama') or '')):
        raise Tolak('Kata sandi salah', 'lama')
    if len(str(m.get('baru') or '')) < 8:
        raise Tolak('Minimal 8 karakter', 'baru')
    ganti_sandi(g.user['id'], m['baru'])
    return jsonify(ok=True)


db.siapkan()
with app.app_context():
    try:
        hitung_kurang()
    except pymysql.err.MySQLError as e:
        log.error('status CO belum dihitung: %s', e)
arsip.mulai()
if bc.ALAMAT_PCI:
    _isyarat.set()
    threading.Thread(target=pantau, name='pantau', daemon=True).start()
else:
    log.error('PCI_WEBHOOK_URL kosong, tanggal PCI tidak dicek')