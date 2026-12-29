import logging
import os
import re
import threading
import time
from urllib.parse import quote

import requests

log = logging.getLogger('dataco.bc')
TENANT = os.environ.get('BC_TENANT', '77f799ec-1818-473a-8c6a-62ce5f3b285f')
COMPANY = os.environ.get('BC_COMPANY', 'PT JAIRA BRACHA VICTORINO')
ALAMAT = f"https://api.businesscentral.dynamics.com/v2.0/{TENANT}/Production/ODataV4/Company('{quote(COMPANY)}')/SalesOrder"
SIMPAN = ('No', 'Sell_to_Customer_No', 'Sell_to_Customer_Name', 'Sell_to_Address', 'Sell_to_Address_2', 'Sell_to_Address_3', 'Sell_to_City', 'Sell_to_County',
          'Sell_to_Phone_No', 'SellToMobilePhoneNo', 'Sell_to_E_Mail', 'Sell_to_Contact', 'Document_Date', 'External_Document_No', 'Salesperson_Code',
          'Contract_Amount', 'Payment_Terms_Code', 'Shortcut_Dimension_1_Code', 'Shortcut_Dimension_2_Code', 'Ship_to_City', 'Ship_to_County', 'Status')
_token = {'isi': '', 'habis': 0}
_kunci = threading.Lock()


class BcGagal(Exception):
    pass


def token():
    with _kunci:
        if time.time() < _token['habis'] - 60:
            return _token['isi']
        r = requests.post(f'https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token', timeout=15, data={
            'grant_type': 'client_credentials', 'client_id': os.environ['BC_CLIENT_ID'], 'client_secret': os.environ['BC_CLIENT_SECRET'],
            'scope': 'https://api.businesscentral.dynamics.com/.default'})
        r.raise_for_status()
        isi = r.json()
        _token.update(isi=isi['access_token'], habis=time.time() + int(isi['expires_in']))
        return _token['isi']


def langsung(so, co):
    saring = f"No eq '{so}'" if so else f"startswith(External_Document_No,'{co}')"
    for percobaan in range(1, 4):
        r = requests.get(ALAMAT, params={'$filter': saring, '$top': 10}, headers={'Authorization': f'Bearer {token()}'}, timeout=20)
        if r.status_code not in (429, 503, 504) or percobaan == 3:
            break
        time.sleep(percobaan * 2)
    r.raise_for_status()
    return r.json().get('value', [])


def lewat_n8n(so, co):
    r = requests.post(os.environ['SO_WEBHOOK_URL'], json={'so': so, 'co': co}, headers={'X-Token': os.environ.get('SO_WEBHOOK_TOKEN', '')}, timeout=40)
    r.raise_for_status()
    isi = r.json()
    if not isi.get('ok'):
        raise BcGagal(isi.get('pesan') or 'n8n gagal')
    return isi.get('data') or []


def cari(so='', co=''):
    so = re.sub(r'[^A-Z0-9]', '', (so or '').upper())
    co = re.sub(r'[^A-Z0-9/.]', '', (co or '').upper())
    if not so and not co:
        return []
    mulai = time.monotonic()
    try:
        if os.environ.get('BC_CLIENT_ID'):
            daftar = langsung(so, co)
        elif os.environ.get('SO_WEBHOOK_URL'):
            daftar = lewat_n8n(so, co)
        else:
            raise BcGagal('SO_WEBHOOK_URL belum diisi')
    except (requests.RequestException, ValueError, KeyError) as e:
        log.error('cari SO so=%s co=%s: %s', so, co, e)
        raise BcGagal(str(e)) from e
    log.info('cari SO so=%s co=%s: %d hasil, %d ms', so, co, len(daftar), (time.monotonic() - mulai) * 1000)
    return [{k: s.get(k) for k in SIMPAN} for s in daftar if s.get('No')]