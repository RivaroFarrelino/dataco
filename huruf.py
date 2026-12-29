import glob
import struct


def tanpa_ligatur(jalur):
    with open(jalur, 'rb') as f:
        data = bytearray(f.read())
    tabel = {bytes(data[i:i + 4]): struct.unpack('>I', data[i + 8:i + 12])[0] for i in range(12, 12 + 16 * struct.unpack('>H', data[4:6])[0], 16)}
    gsub = tabel.get(b'GSUB')
    if gsub is None:
        return 0
    daftar = gsub + struct.unpack('>H', data[gsub + 6:gsub + 8])[0]
    jumlah = 0
    for i in range(struct.unpack('>H', data[daftar:daftar + 2])[0]):
        di = daftar + 2 + 6 * i
        if data[di:di + 4] == b'liga':
            data[di:di + 4] = b'zzzz'
            jumlah += 1
    with open(jalur, 'wb') as f:
        f.write(data)
    return jumlah


if __name__ == '__main__':
    fon = glob.glob('/usr/share/fonts/**/Carlito*.ttf', recursive=True)
    if not fon:
        raise SystemExit('font Carlito tidak ada')
    for x in fon:
        print(x, tanpa_ligatur(x), 'ligatur dimatikan')
