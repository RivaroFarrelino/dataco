import logging
import os
import threading
import time
from urllib.parse import urlparse

import requests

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
                lewati = [k for k, t in _tunda.items() if t > time.time()] or [0]
                c.execute(f"SELECT b.co_id, b.nama, b.hash, b.data FROM berkas b JOIN co c ON c.id = b.co_id WHERE b.drive IS NULL AND c.no_co LIKE 'JBV/%%' "
                          f"AND b.co_id NOT IN ({', '.join(['%s'] * len(lewati))}) ORDER BY b.co_id LIMIT 1", lewati)
                b = c.fetchone()
                if not b:
                    break
                mulai = time.monotonic()
                try:
                    drive = kirim(b['nama'], b['hash'], b['data'])
                    c.execute('UPDATE berkas SET drive = %s WHERE co_id = %s AND hash = %s', (drive, b['co_id'], b['hash']))
                    _tunda.pop(b['co_id'], None)
                    gagal = 0
                    log.info('drive co %d %s: %s, %d ms', b['co_id'], b['nama'], drive, (time.monotonic() - mulai) * 1000)
                except (requests.RequestException, ValueError, KeyError, ArsipGagal) as e:
                    _tunda[b['co_id']] = time.time() + JEDA - 1
                    gagal += 1
                    log.error('drive co %d %s gagal: %s', b['co_id'], b['nama'], e)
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