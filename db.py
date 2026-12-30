import json
import logging
import os
import re
import time
from contextlib import contextmanager

import pymysql
from flask import g
from werkzeug.security import generate_password_hash

import co

log = logging.getLogger('dataco.db')
TABEL = [
    '''CREATE TABLE IF NOT EXISTS pengguna (
        id INT AUTO_INCREMENT PRIMARY KEY, nama VARCHAR(100) NOT NULL, username VARCHAR(60) NOT NULL UNIQUE, sandi VARCHAR(255) NOT NULL,
        admin TINYINT NOT NULL DEFAULT 0, aktif TINYINT NOT NULL DEFAULT 1, dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP) CHARACTER SET utf8mb4''',
    '''CREATE TABLE IF NOT EXISTS master (
        id INT AUTO_INCREMENT PRIMARY KEY, jenis VARCHAR(30) NOT NULL, data TEXT NOT NULL, utama TINYINT NOT NULL DEFAULT 0,
        aktif TINYINT NOT NULL DEFAULT 1, KEY jenis (jenis, aktif)) CHARACTER SET utf8mb4''',
    '''CREATE TABLE IF NOT EXISTS co (
        id INT AUTO_INCREMENT PRIMARY KEY, kunci VARCHAR(80) NOT NULL UNIQUE, no_co VARCHAR(80) NOT NULL DEFAULT '', no_so VARCHAR(30) NOT NULL DEFAULT '',
        pihak VARCHAR(200) NOT NULL DEFAULT '', proyek VARCHAR(255) NOT NULL DEFAULT '', nilai BIGINT NULL, kurang VARCHAR(255) NULL, isi MEDIUMTEXT NOT NULL, dasar MEDIUMTEXT NOT NULL,
        pdf MEDIUMTEXT NULL, so MEDIUMTEXT NULL, pci_cek DATETIME NULL, spk_tahun SMALLINT NULL, spk_bulan TINYINT NULL, spk_kode VARCHAR(12) NULL, spk_urut INT NULL,
        dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, diubah DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        diubah_oleh VARCHAR(100) NOT NULL DEFAULT '', UNIQUE KEY nomor (spk_tahun, spk_bulan, spk_kode, spk_urut), KEY diubah (diubah), KEY no_so (no_so), KEY kurang (kurang)) CHARACTER SET utf8mb4''',
    '''CREATE TABLE IF NOT EXISTS berkas (
        co_id INT NOT NULL, revisi SMALLINT NOT NULL DEFAULT 0, no_co VARCHAR(80) NOT NULL DEFAULT '', nama VARCHAR(255) NOT NULL, hash CHAR(64) NOT NULL, data MEDIUMBLOB NOT NULL,
        drive VARCHAR(100) NULL, drive_nama VARCHAR(400) NULL, diunggah DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, pdf MEDIUMTEXT NULL, PRIMARY KEY (co_id, revisi), CONSTRAINT berkas_co FOREIGN KEY (co_id) REFERENCES co (id) ON DELETE CASCADE) CHARACTER SET utf8mb4''',
    '''CREATE TABLE IF NOT EXISTS nomor (
        tahun SMALLINT NOT NULL, bulan TINYINT NOT NULL, kode VARCHAR(12) NOT NULL, urut INT NOT NULL, kunci VARCHAR(80) NOT NULL, dipakai TINYINT NOT NULL DEFAULT 0,
        dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (tahun, bulan, kode, urut), KEY kunci (kunci)) CHARACTER SET utf8mb4'''
]
JBV = {'perusahaan': 'PT. Jaira Bracha Victorino',
       'kedudukan': 'Wisma Kodel Lantai 9 Jalan H.R. Rasuna Said No. 9 Setia Budi Setiabudi Kota Adm. Jakarta Selatan DKI Jakarta 12910',
       'alamat': 'Jln. Mandala Utara 5 No. 2, Kel. Tomang, Kec Grogol Petamburan, Jakarta Barat',
       'phone': '021-45878758', 'fax': '021-45878758', 'email': 'support@jbvictorino.com'}
AWAL = {
    'penandatangan': [{'nama': 'Jimmy Angelo', 'jabatan': 'Direktur'}],
    'rekening': [{'kode': kode, 'nama': nama, 'nomor': nomor, 'bank': 'BCA', 'cabang': 'Kelapa Gading', 'perusahaan': '',
                  **{k: '' for k in ('kedudukan', 'alamat', 'phone', 'fax', 'email')}, **(JBV if kode == 'JBV' else {})} for kode, nama, nomor in (
        ('JBV', 'PT. JAIRA BRACHA VICTORINO', '065 – 677 – 7855'),
        ('BGY', 'CV. BAGYA SADIA THATATSU', '065 – 915 – 1717'),
        ('SVA', 'CV. SVAHA RAHAJENG ASTUNGKARA', '065 – 923 – 1818'),
        ('BLQ', 'CV. BALQIS CHANA DURIYA', '065 – 380 – 2525'),
        ('AFN', 'CV. AFNAN DANIYA SEJAHTERA', '065 – 170 – 0808'),
        ('KZN', 'CV. KHAZANAH MAKMUR ABADI', '065 – 171 – 3535'),
        ('GZL', 'CV. GHAZALAH HANANIA INAYAH', '065 – 179 – 3636'),
        ('FLH', 'CV. FALIHAH EIJAZ LESTARI', '065 – 170 – 8787'),
        ('SBW', 'CV. SEBAWOTI MAGHAN SENTOSA', '065 – 505 – 5288'),
        ('MRK', 'CV. MERAKI PENUMA EZER', '065 – 656 – 5335'),
        ('EVD', 'CV. ELVIDI TATHASTU ABIKA', '065 – 656 – 5165'))],
    'sales': [{'kode': 'SALES-NATANAEL', 'nama': 'Nathanael'},
              {'kode': 'SALES-HENDRA', 'nama': 'Hendra'}],
    'termin': [
        {'nama': 'DP', 'kata': 'dp, down payment, uang muka, full payment, pembayaran penuh', 'id': 'pada saat Perjanjian ini ditandatangani', 'en': 'when the Agreement was signed', 'dp': True},
        {'nama': 'Sebelum produksi', 'kata': 'sebelum produksi, sebelum diproduksi, sebelum barang diproduksi', 'id': 'sebelum barang diproduksi', 'en': 'before goods are produced'},
        {'nama': 'Sebelum dikirim', 'kata': 'sebelum barang dikirim, sebelum dikirim, sebelum pengiriman, sebelum kirim', 'id': 'sebelum barang dikirim', 'en': 'before goods delivered at site'},
        {'nama': 'Setelah pemasangan', 'kata': 'retensi, setelah pemasangan, setelah selesai pemasangan, setelah terpasang, setelah instalasi', 'id': 'setelah selesai pemasangan', 'en': 'upon installation of the goods'},
        {'nama': 'Barang tiba', 'kata': 'setelah barang tiba, setelah barang sampai, setelah barang dikirim, setelah pengiriman', 'id': 'setelah barang tiba di lokasi', 'en': 'after goods arrived at site'},
        {'nama': 'Shopdrawing', 'kata': 'setelah shopdrawing, setelah shop drawing', 'id': 'setelah shopdrawing disetujui', 'en': 'after shopdrawing is approved'},
        {'nama': 'Serah terima', 'kata': 'setelah serah terima, setelah bast, saat serah terima, saat bast', 'id': 'setelah serah terima pekerjaan', 'en': 'after the handover of work'}],
    'pola': [{'nama': 'Full Payment', 'persen': [100]}, {'nama': '50/50', 'persen': [50, 50]}, {'nama': '75/25', 'persen': [75, 25]}, {'nama': '95/5', 'persen': [95, 5]},
             {'nama': '50/45/5', 'persen': [50, 45, 5]}, {'nama': '30/20/50', 'persen': [30, 20, 50]}],
    'jabatan': [{'nama': n, 'en': e} for n, e in (('Direktur', 'Director'), ('Direktur Utama', 'President Director'), ('Komisaris', 'Commissioner'),
                ('Kuasa Direksi', 'Authorized Representative'), ('General Manager', 'General Manager'), ('Project Manager', 'Project Manager'), ('Pemilik', 'Owner'))]
}


def sambung(database=True):
    return pymysql.connect(
        host=os.environ.get('DB_HOST', '127.0.0.1'), port=int(os.environ.get('DB_PORT') or 3306), user=os.environ.get('DB_USER', 'root'),
        password=os.environ.get('DB_PASSWORD', ''), database=(os.environ.get('DB_NAME') or 'dataco') if database else None,
        charset='utf8mb4', autocommit=True, connect_timeout=6, read_timeout=30, write_timeout=30, cursorclass=pymysql.cursors.DictCursor,
        init_command="SET time_zone = '+07:00'")


def koneksi():
    if 'db' not in g:
        g.db = sambung()
    return g.db


def tutup(_=None):
    db = g.pop('db', None)
    if db:
        db.close()


def semua(sql, *nilai):
    with koneksi().cursor() as c:
        c.execute(sql, nilai)
        return c.fetchall()


def satu(sql, *nilai):
    with koneksi().cursor() as c:
        c.execute(sql, nilai)
        return c.fetchone()


def jalan(sql, *nilai):
    with koneksi().cursor() as c:
        c.execute(sql, nilai)
        return c.lastrowid or c.rowcount


@contextmanager
def sekaligus():
    k = koneksi()
    k.begin()
    try:
        yield
        k.commit()
    except BaseException:
        k.rollback()
        raise


def naikkan(c):
    c.execute("SELECT COUNT(*) n FROM pengguna WHERE username = 'super'")
    if not c.fetchone()['n']:
        c.execute("UPDATE pengguna SET username = 'super', nama = IF(nama = 'Admin', 'Super', nama) WHERE username = 'admin' AND admin = 1")
    c.execute("SELECT COUNT(*) n FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'co' AND column_name = 'spk_kode'")
    if not c.fetchone()['n']:
        c.execute('ALTER TABLE co ADD spk_kode VARCHAR(12) NULL AFTER spk_bulan')
        c.execute("UPDATE co SET spk_kode = 'JBV' WHERE spk_urut IS NOT NULL")
        c.execute('ALTER TABLE co DROP INDEX nomor, ADD UNIQUE KEY nomor (spk_tahun, spk_bulan, spk_kode, spk_urut)')
        log.info('kolom spk_kode ditambahkan')
    c.execute("SELECT COUNT(*) n FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'berkas' AND column_name = 'drive'")
    if not c.fetchone()['n']:
        c.execute('ALTER TABLE berkas ADD drive VARCHAR(100) NULL AFTER data')
        log.info('kolom drive ditambahkan')
    c.execute("SELECT COUNT(*) n FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'berkas' AND column_name = 'drive_nama'")
    if not c.fetchone()['n']:
        c.execute('ALTER TABLE berkas ADD drive_nama VARCHAR(400) NULL AFTER drive')
        log.info('kolom drive_nama ditambahkan')
    c.execute("UPDATE berkas b JOIN co c ON c.id = b.co_id SET b.drive_nama = NULL WHERE c.no_so <> '' AND b.drive_nama NOT LIKE 'Nomor SO %'")
    c.execute("SELECT COUNT(*) n FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'nomor' AND column_name = 'dipakai'")
    if not c.fetchone()['n']:
        c.execute('ALTER TABLE nomor ADD dipakai TINYINT NOT NULL DEFAULT 1 AFTER kunci')
        c.execute('ALTER TABLE nomor ALTER dipakai SET DEFAULT 0')
        log.info('kolom dipakai ditambahkan')
    c.execute('INSERT IGNORE INTO nomor (tahun, bulan, kode, urut, kunci, dipakai) SELECT spk_tahun, spk_bulan, spk_kode, spk_urut, kunci, 1 FROM co WHERE spk_urut IS NOT NULL')
    c.execute("SELECT COUNT(*) n FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'berkas' AND column_name = 'revisi'")
    if not c.fetchone()['n']:
        c.execute("ALTER TABLE berkas ADD revisi SMALLINT NOT NULL DEFAULT 0 AFTER co_id, ADD no_co VARCHAR(80) NOT NULL DEFAULT '' AFTER revisi, ADD pdf MEDIUMTEXT NULL, "
                  'DROP PRIMARY KEY, ADD PRIMARY KEY (co_id, revisi)')
        c.execute('SELECT c.id, c.pdf FROM co c JOIN berkas b ON b.co_id = c.id WHERE c.pdf IS NOT NULL')
        for r in c.fetchall():
            nomor = json.loads(r['pdf']).get('no_co') or ''
            c.execute('UPDATE berkas SET revisi = %s, no_co = %s, pdf = %s WHERE co_id = %s', (co.revisi(nomor), nomor[:80], r['pdf'], r['id']))
        log.info('berkas per revisi')
    c.execute("SELECT COUNT(*) n FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'co' AND column_name = 'kurang'")
    if not c.fetchone()['n']:
        c.execute('ALTER TABLE co ADD kurang VARCHAR(255) NULL AFTER nilai, ADD pci_cek DATETIME NULL AFTER so, ADD KEY kurang (kurang)')
        log.info('kolom kurang dan pci_cek ditambahkan')
    c.execute('SELECT id, isi, dasar, pdf, spk_urut, dibuat FROM co WHERE dasar NOT LIKE \'%"tgl_spk"%\'')
    for r in c.fetchall():
        isi, dasar, pdf = (json.loads(r[k]) if r[k] else {} for k in ('isi', 'dasar', 'pdf'))
        for k in ('nilai', 'no_co') if not r['spk_urut'] else ():
            if pdf.get(k) and dasar.get(k) != pdf[k] and (k == 'nilai' or co.POLA_CO.match(pdf[k])):
                isi[k] = pdf[k] if isi.get(k) == dasar.get(k) else isi.get(k)
                dasar[k] = pdf[k]
        if not r['spk_urut'] and isi.get('tgl_spk') == r['dibuat'].date().isoformat():
            isi['tgl_spk'] = ''
        dasar['tgl_spk'] = ''
        c.execute('UPDATE co SET isi = %s, dasar = %s, nilai = %s, no_co = %s, diubah = diubah WHERE id = %s',
                  (json.dumps(isi, ensure_ascii=False), json.dumps(dasar, ensure_ascii=False), isi.get('nilai'), isi.get('no_co') or '', r['id']))
        c.execute('UPDATE berkas SET drive_nama = NULL WHERE co_id = %s', (r['id'],))
        log.info('co %d ikut aturan baru', r['id'])
    c.execute("SELECT data FROM master WHERE jenis = 'perusahaan' AND aktif = 1 ORDER BY utama DESC, id LIMIT 1")
    lama = c.fetchone()
    if lama:
        bawaan = {re.sub(r'\D', '', r['nomor']): r for r in AWAL['rekening']}
        c.execute("SELECT id, data FROM master WHERE jenis = 'rekening'")
        for b in c.fetchall():
            data = json.loads(b['data'])
            awal = bawaan.get(re.sub(r'\D', '', data['nomor']), {**dict.fromkeys(AWAL['rekening'][0], ''), 'kode': ''})
            tambahan = json.loads(lama['data']) if awal['kode'] == 'JBV' else {}
            c.execute('UPDATE master SET data = %s WHERE id = %s', (json.dumps({**awal, **tambahan, **data}, ensure_ascii=False), b['id']))
        c.execute("UPDATE master SET aktif = 0 WHERE jenis = 'perusahaan'")
        log.info('data perusahaan digabung ke rekening')

    c.execute("SELECT id, data FROM master WHERE jenis = 'termin'")
    ada = {json.loads(b['data'])['nama']: b for b in c.fetchall()}
    for baru in AWAL['termin'] if ada else []:
        lama = ada.get(baru['nama'])
        if not lama:
            c.execute("INSERT INTO master (jenis, data) VALUES ('termin', %s)", (json.dumps(baru, ensure_ascii=False),))
        elif baru['nama'] == 'DP' and json.loads(lama['data'])['kata'] == 'dp, down payment, uang muka':
            c.execute('UPDATE master SET data = %s WHERE id = %s', (json.dumps({**json.loads(lama['data']), 'kata': baru['kata']}, ensure_ascii=False), lama['id']))


@contextmanager
def kunci(co_id):
    satu('SELECT GET_LOCK(%s, 10) k', f'dataco-co-{co_id}')
    try:
        yield
    finally:
        satu('SELECT RELEASE_LOCK(%s) k', f'dataco-co-{co_id}')


def siapkan():
    for percobaan in range(1, 6):
        try:
            db = sambung()
            break
        except pymysql.err.OperationalError as e:
            log.error('database belum siap (%d/5): %s', percobaan, e)
            if percobaan == 5:
                return
            time.sleep(3)
    try:
        with db.cursor() as c:
            c.execute("SELECT GET_LOCK('dataco_siapkan', 30)")
            for sql in TABEL:
                c.execute(sql)
            naikkan(c)
            for jenis, daftar in AWAL.items():
                c.execute('SELECT COUNT(*) n FROM master WHERE jenis = %s', (jenis,))
                if not c.fetchone()['n']:
                    for i, data in enumerate(daftar):
                        c.execute('INSERT INTO master (jenis, data, utama) VALUES (%s, %s, %s)',
                                  (jenis, json.dumps(data, ensure_ascii=False), int(i == 0 and jenis in ('penandatangan', 'rekening'))))
            c.execute('SELECT COUNT(*) n FROM pengguna')
            if not c.fetchone()['n']:
                sandi = os.environ.get('SUPER_PASSWORD') or os.environ.get('ADMIN_PASSWORD', '')
                if sandi:
                    c.execute("INSERT INTO pengguna (nama, username, sandi, admin) VALUES ('Super', 'super', %s, 1)", (generate_password_hash(sandi),))
                    log.info('akun super dibuat')
                else:
                    log.error('SUPER_PASSWORD kosong, akun super belum dibuat')
            c.execute("SELECT RELEASE_LOCK('dataco_siapkan')")
        log.info('database siap')
    finally:
        db.close()


def master(jenis, semua_status=False):
    baris = semua(f"SELECT * FROM master WHERE jenis = %s {'' if semua_status else 'AND aktif = 1'} ORDER BY utama DESC, id", jenis)
    return [{**json.loads(b['data']), 'id_master': b['id'], 'utama': bool(b['utama'])} for b in baris]


def master_satu(jenis, id_master):
    b = satu('SELECT * FROM master WHERE jenis = %s AND id = %s', jenis, id_master) if id_master else None
    return {**json.loads(b['data']), 'id_master': b['id']} if b else {}