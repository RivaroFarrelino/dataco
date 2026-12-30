import json
import logging
import os
import threading
import time
from urllib.parse import urlparse

import requests

import co
import db

log = logging.getLogger('dataco.arsip')
ALAMAT = os.environ.get('DRIVE_WEBHOOK_URL') or (
    os.environ['SO_WEBHOOK_URL'].replace('dataco-so', 'dataco-drive') if 'dataco-so' in os.environ.get('SO_WEBHOOK_URL', '') else '')
HOST = os.environ.get('DRIVE_HOST', 'https://www.googleapis.com')
JEDA = int(os.environ.get('DRIVE_JEDA') or 600)
_isyarat = threading.Event()
_tunda = {}


class ArsipGagal(Exception):
    pass


def kirim(nama, cap, data):
    r = requests.post(ALAMAT, json={'nama': nama, 'hash': cap, 'ukuran': len(data)}, headers={'X-Token': os.environ.get('SO_WEBHOOK_TOKEN', '')}, timeout=90)
    r.raise_for_status()
    sesi = r.json()
    if not sesi.get('ok'):
        raise ArsipGagal(sesi.get('pesan') or 'n8n gagal')
    if sesi.get('id'):
        return sesi['id']
    tuju, izin = urlparse(sesi['url']), urlparse(HOST)
    if (tuju.scheme, tuju.netloc) != (izin.scheme, izin.netloc):
        raise ArsipGagal('alamat upload bukan Google')
    r = requests.put(sesi['url'], data=data, headers={'Content-Type': 'application/pdf'}, timeout=120, allow_redirects=False)
    r.raise_for_status()
    return r.json()['id']


def putaran():
    koneksi, gagal = db.sambung(), 0
    try:
        with koneksi.cursor() as c:
            c.execute("SELECT GET_LOCK('dataco-arsip', 20) k")
            if not c.fetchone()['k']:
                return 5
            while gagal < 2:
                lewati = [k for k, t in _tunda.items() if t > time.time()] or [(0, 0)]
                c.execute("SELECT b.co_id, b.revisi, b.nama, b.hash, b.data, b.pdf, c.no_so, c.no_co, IF(b.revisi = (SELECT MIN(x.revisi) FROM berkas x WHERE x.co_id = b.co_id), c.no_co, b.no_co) AS nomor "
                          "FROM berkas b JOIN co c ON c.id = b.co_id WHERE b.drive_nama IS NULL AND c.no_co LIKE 'JBV/%%' "
                          f"AND (b.co_id, b.revisi) NOT IN ({', '.join(['(%s, %s)'] * len(lewati))}) ORDER BY b.co_id, b.revisi LIMIT 1", [x for k in lewati for x in k])
                b = c.fetchone()
                if not b:
                    break
                mulai = time.monotonic()
                nama = co.nama_arsip(b['no_so'], b['nomor'], b['nama'], json.loads(b['pdf']) if b['pdf'] else {})
                try:
                    drive = kirim(nama, b['hash'], b['data'])
                    c.execute('UPDATE berkas b JOIN co c ON c.id = b.co_id SET b.drive = %s, b.drive_nama = IF(c.no_so = %s AND c.no_co = %s, %s, NULL) WHERE b.co_id = %s AND b.revisi = %s AND b.hash = %s',
                              (drive, b['no_so'], b['no_co'], nama, b['co_id'], b['revisi'], b['hash']))
                    _tunda.pop((b['co_id'], b['revisi']), None)
                    gagal = 0
                    log.info('drive co %d %s: %s, %d ms', b['co_id'], nama, drive, (time.monotonic() - mulai) * 1000)
                except (requests.RequestException, ValueError, KeyError, ArsipGagal) as e:
                    _tunda[(b['co_id'], b['revisi'])] = time.time() + JEDA - 1
                    gagal += 1
                    log.error('drive co %d %s gagal: %s', b['co_id'], nama, e)
        return JEDA
    finally:
        koneksi.close()


def jaga():
    while True:
        _isyarat.clear()
        try:
            jeda = putaran()
        except Exception:
            log.exception('arsip berhenti sementara')
            jeda = JEDA
        _isyarat.wait(jeda)


def colek():
    _isyarat.set()


def mulai():
    if not ALAMAT:
        log.error('DRIVE_WEBHOOK_URL kosong, CO tidak diarsipkan ke Drive')
        return
    threading.Thread(target=jaga, name='arsip', daemon=True).start()