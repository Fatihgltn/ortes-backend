import os
import json
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import FastAPI
from pydantic import BaseModel
from typing import List
from datetime import datetime

app = FastAPI(title="ORTES Sistem")

# --- VERİTABANI BAĞLANTISI ---
# Render'daki 'Environment Variable'dan okuyacak
def get_db_connection():
    # Buraya Supabase Linkini Render ayarlarından vereceğiz
    db_url = os.environ.get("postgresql://postgres:ortesdoğalgaz@db.rbxmpuxfwkvwvueqdzul.supabase.co:5432/postgres") 
    conn = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
    return conn

def init_db():
    conn = get_db_connection()
    c = conn.cursor()
    
    # Tabloları oluştur (PostgreSQL uyumlu)
    c.execute('''CREATE TABLE IF NOT EXISTS stok (
                 id SERIAL PRIMARY KEY,
                 ad TEXT, alis_fiyati REAL DEFAULT 0, stok_adedi REAL DEFAULT 0, birim TEXT DEFAULT 'Adet')''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS teklifler (
                 id SERIAL PRIMARY KEY,
                 musteriAdi TEXT, musteriTelefon TEXT, adres TEXT, referans TEXT,
                 odemeYontemi TEXT,
                 sonFiyat REAL, 
                 fiyatPesin REAL, fiyatKK REAL, fiyatTaksit REAL, taksitSayisi INTEGER,
                 durum TEXT, odemeDurumu TEXT DEFAULT 'Bekliyor', 
                 tarih TEXT, kabul_tarihi TEXT, 
                 kalemler_json TEXT)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS ayarlar (key TEXT PRIMARY KEY, value REAL, tip TEXT DEFAULT 'yuzde')''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS admin (key TEXT PRIMARY KEY, value TEXT)''')
    
    # Varsayılanlar
    c.execute("SELECT count(*) FROM ayarlar WHERE key='sabit_iscilik'")
    if c.fetchone()['count'] == 0:
        c.execute("INSERT INTO ayarlar (key, value, tip) VALUES (%s, %s, %s)", ('sabit_iscilik', 3000.0, 'tl'))
        c.execute("INSERT INTO ayarlar (key, value, tip) VALUES (%s, %s, %s)", ('kar_pesin', 20.0, 'yuzde'))
        c.execute("INSERT INTO ayarlar (key, value, tip) VALUES (%s, %s, %s)", ('kar_kk', 30.0, 'yuzde'))
        c.execute("INSERT INTO ayarlar (key, value, tip) VALUES (%s, %s, %s)", ('kar_taksit', 40.0, 'yuzde'))
        
    c.execute("SELECT count(*) FROM admin")
    if c.fetchone()['count'] == 0: c.execute("INSERT INTO admin VALUES (%s, %s)", ('pin', '1234'))
    
    conn.commit()
    conn.close()

# Sunucu başlarken tabloyu kur
@app.on_event("startup")
def startup_event():
    try:
        init_db()
    except Exception as e:
        print(f"Veritabanı başlatma hatası: {e}")

# --- MODELLER ---
class AyarModel(BaseModel):
    key: str; value: float; tip: str
class StokUrunu(BaseModel):
    id: int = 0; ad: str; alis_fiyati: float = 0; stok_adedi: float = 0; birim: str = "Adet"
class StokGuncelleme(BaseModel):
    id: int; yeni_adet: float
class FiyatGuncelleme(BaseModel):
    id: int; yeni_fiyat: float
class Malzeme(BaseModel):
    ad: str; adetVeyaMetraj: float; birimMaliyet: float; birim: str = "Adet"
class Teklif(BaseModel):
    id: int = 0
    musteriAdi: str; musteriTelefon: str; adres: str = ""; referans: str = ""
    odemeYontemi: str = "Belirsiz"
    sonFiyat: float = 0
    fiyatPesin: float = 0; fiyatKK: float = 0; fiyatTaksit: float = 0; taksitSayisi: int = 1
    durum: str = "Bekliyor"; odemeDurumu: str = "Bekliyor"; 
    tarih: str = ""; kabul_tarihi: str = ""
    kalemler: List[Malzeme]
class AdminPin(BaseModel):
    yeni_pin: str

# --- API UÇLARI (Postgres %s Syntax) ---

@app.get("/stok/")
def stok_getir():
    conn = get_db_connection(); c=conn.cursor(); c.execute("SELECT * FROM stok ORDER BY ad ASC"); res=c.fetchall(); conn.close()
    return res

@app.post("/stok-ekle/")
def stok_ekle(u: StokUrunu):
    conn = get_db_connection(); c=conn.cursor()
    c.execute("INSERT INTO stok (ad, alis_fiyati, stok_adedi, birim) VALUES (%s, %s, %s, %s)", (u.ad, 0, u.stok_adedi, u.birim))
    conn.commit(); conn.close()
    return {"mesaj": "Eklendi"}

@app.put("/stok-adet-guncelle/")
def stok_adet(v: StokGuncelleme):
    conn = get_db_connection(); c=conn.cursor()
    c.execute("UPDATE stok SET stok_adedi=%s WHERE id=%s", (v.yeni_adet, v.id))
    conn.commit(); conn.close()
    return {"mesaj": "OK"}

@app.put("/stok-fiyat-guncelle/")
def stok_fiyat(v: FiyatGuncelleme):
    conn = get_db_connection(); c=conn.cursor()
    c.execute("UPDATE stok SET alis_fiyati=%s WHERE id=%s", (v.yeni_fiyat, v.id))
    conn.commit(); conn.close()
    return {"mesaj": "OK"}

@app.delete("/stok-sil/{id}")
def stok_sil(id: int):
    conn = get_db_connection(); c=conn.cursor(); c.execute("DELETE FROM stok WHERE id=%s", (id,)); conn.commit(); conn.close()
    return {"mesaj": "OK"}

@app.post("/teklif-ver/")
def teklif_ver(t: Teklif):
    conn = get_db_connection(); c=conn.cursor()
    m_json = json.dumps([m.dict() for m in t.kalemler])
    tarih_tam = datetime.now().strftime("%d-%m-%Y %H:%M")
    
    c.execute('''INSERT INTO teklifler 
             (musteriAdi, musteriTelefon, adres, referans, odemeYontemi, sonFiyat, 
              fiyatPesin, fiyatKK, fiyatTaksit, taksitSayisi,
              durum, odemeDurumu, tarih, kabul_tarihi, kalemler_json) 
             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id''',
             (t.musteriAdi, t.musteriTelefon, t.adres, t.referans, 
              t.odemeYontemi, t.sonFiyat, 
              t.fiyatPesin, t.fiyatKK, t.fiyatTaksit, t.taksitSayisi,
              "Bekliyor", "Bekliyor", tarih_tam, "", m_json))
    nid = c.fetchone()['id']
    conn.commit(); conn.close()
    return {"mesaj": "Kaydedildi", "id": nid}

@app.get("/saha-is-listesi/")
def is_listesi():
    conn = get_db_connection(); c=conn.cursor(); c.execute("SELECT * FROM teklifler ORDER BY id DESC"); res=c.fetchall(); conn.close()
    for d in res:
        d['kalemler'] = json.loads(d['kalemler_json']) if d['kalemler_json'] else []
    return res

@app.put("/teklif-durum-guncelle/{id}")
def durum_guncelle(id: int, durum: str, fiyat: float, odeme: str, kabul_tarihi: str):
    conn = get_db_connection(); c=conn.cursor()
    c.execute("UPDATE teklifler SET durum=%s, sonFiyat=%s, odemeYontemi=%s, kabul_tarihi=%s WHERE id=%s", (durum, fiyat, odeme, kabul_tarihi, id))
    
    if durum == "Onaylandi":
        c.execute("SELECT kalemler_json FROM teklifler WHERE id=%s", (id,))
        row = c.fetchone()
        if row and row['kalemler_json']:
            for m in json.loads(row['kalemler_json']):
                c.execute("UPDATE stok SET stok_adedi = stok_adedi - %s WHERE ad = %s", (m['adetVeyaMetraj'], m['ad']))
    conn.commit(); conn.close()
    return {"mesaj": "Güncellendi"}

@app.put("/tahsilat-yap/{id}")
def tahsilat(id: int):
    conn = get_db_connection(); c=conn.cursor(); c.execute("UPDATE teklifler SET odemeDurumu='Odendi' WHERE id=%s", (id,)); conn.commit(); conn.close()
    return {"mesaj": "OK"}

@app.get("/ayarlar/")
def ayarlar_get():
    conn = get_db_connection(); c=conn.cursor(); c.execute("SELECT * FROM ayarlar"); rows=c.fetchall(); conn.close()
    res = {}; 
    for r in rows: res[r['key']] = {'value': r['value'], 'tip': r['tip']}
    return res

@app.post("/ayarlar-guncelle/")
def ayarlar_set(liste: List[AyarModel]):
    conn = get_db_connection(); c=conn.cursor()
    for a in liste: c.execute("UPDATE ayarlar SET value=%s, tip=%s WHERE key=%s", (a.value, a.tip, a.key))
    conn.commit(); conn.close()
    return {"mesaj": "OK"}

@app.get("/muhasebe-ozeti/")
def rapor(donem: str = "aylik"):
    conn = get_db_connection(); c=conn.cursor()
    
    # Postgres'te tarih dönüşümü farklıdır ama Python içinde yapıyoruz, sorun yok.
    format_str = "%Y-%m"
    if donem == "gunluk": format_str = "%Y-%m-%d"
    if donem == "yillik": format_str = "%Y"
    
    c.execute("SELECT * FROM teklifler WHERE odemeDurumu='Odendi' AND kabul_tarihi != ''")
    satislar = c.fetchall()
    
    c.execute("SELECT value FROM ayarlar WHERE key='sabit_iscilik'")
    row_iscilik = c.fetchone()
    sabit_iscilik = row_iscilik['value'] if row_iscilik else 3000.0

    toplam_ciro = 0; toplam_maliyet = 0; gruplanmis = {}

    for s in satislar:
        try:
            tarih_obj = datetime.strptime(s['kabul_tarihi'], "%Y-%m-%d")
            key = tarih_obj.strftime(format_str)
        except: continue

        ciro = s['sonFiyat']
        malzemeler = json.loads(s['kalemler_json']) if s['kalemler_json'] else []
        malzeme_mal = sum([(m['birimMaliyet'] * m['adetVeyaMetraj']) for m in malzemeler])
        is_maliyeti = malzeme_mal + sabit_iscilik
        
        if key not in gruplanmis: gruplanmis[key] = {"ciro": 0, "maliyet": 0, "isler": []}
        gruplanmis[key]['ciro'] += ciro
        gruplanmis[key]['maliyet'] += is_maliyeti
        gruplanmis[key]['isler'].append({"musteri": s['musteriAdi'], "kar": ciro - is_maliyeti})
        
        toplam_ciro += ciro; toplam_maliyet += is_maliyeti

    conn.close()
    return {"toplam_ciro": toplam_ciro, "toplam_maliyet": toplam_maliyet, "net_kar": toplam_ciro - toplam_maliyet, "detaylar": gruplanmis}

@app.get("/admin-pin/")
def pin_get():
    conn = get_db_connection(); c=conn.cursor(); c.execute("SELECT value FROM admin WHERE key='pin'"); r=c.fetchone(); conn.close()
    return {"pin": r['value'] if r else "1234"}

@app.put("/admin-pin-guncelle/")
def pin_set(p: AdminPin):
    conn = get_db_connection(); c=conn.cursor(); c.execute("UPDATE admin SET value=%s WHERE key='pin'", (p.yeni_pin,)); conn.commit(); conn.close()
    return {"mesaj": "OK"}

@app.delete("/sistemi-sifirla/")
def reset():
    # PostgreSQL'de tabloyu silmek daha güvenli
    conn = get_db_connection(); c=conn.cursor()
    c.execute("DROP TABLE IF EXISTS teklifler"); 
    c.execute("DROP TABLE IF EXISTS stok");
    c.execute("DROP TABLE IF EXISTS ayarlar");
    c.execute("DROP TABLE IF EXISTS admin");
    conn.commit(); conn.close()
    init_db() # Tekrar oluştur
    return {"mesaj": "OK"}