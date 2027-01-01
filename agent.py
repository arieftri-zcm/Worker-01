import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

if not all([GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID]):
    raise ValueError("Pastikan GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, dan TELEGRAM_CHAT_ID sudah ada di GitHub Secrets.")

MODEL_LIST = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]

KATEGORI_PIXABAY_VALID = {
    "backgrounds", "fashion", "nature", "science", "education", "feelings",
    "health", "people", "religion", "places", "animals", "industry",
    "computer", "food", "sports", "transportation", "travel", "buildings",
    "business", "music",
}

CONFIG_FILE = "pengaturan.json"
HISTORY_FILE = "riwayat_topik.txt"
ACTIVE_FILE = "naskah_aktif.json"

pengaturan = {
    "tema": "fakta unik sehari-hari",
    "durasi_detik": 30,
    "gaya_bahasa": "santai kayak ngobrol sama teman, hangat, tidak kaku, tidak pakai bahasa iklan berlebihan",
    "kata_kunci_cadangan": [],
    "suara": "id-ID-ArdiNeural",
}

if os.path.exists(CONFIG_FILE):
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        pengaturan.update(json.load(f))

tema = str(pengaturan["tema"]).strip()
durasi_detik = int(pengaturan["durasi_detik"])
gaya_bahasa = str(pengaturan["gaya_bahasa"]).strip()
cadangan_keywords = pengaturan.get("kata_kunci_cadangan", [])

kata_min = max(25, round(durasi_detik * 2.3))
kata_max = max(kata_min + 10, round(durasi_detik * 2.7))

wib = timezone(timedelta(hours=7))
hari_ini = datetime.now(wib).strftime("%d/%m/%Y")

riwayat_list = []
if os.path.exists(HISTORY_FILE):
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        riwayat_list = [baris.strip() for baris in f if baris.strip()]

riwayat_terakhir = riwayat_list[-50:]
teks_riwayat = "\n".join(f"- {item}" for item in riwayat_terakhir) if riwayat_terakhir else "(Belum ada riwayat)"

prompt = f"""
Kamu adalah penulis naskah TikTok/Reels khusus topik: {tema}.
Tanggal hari ini: {hari_ini}.

Daftar judul/topik yang SUDAH PERNAH dibahas (JANGAN ulangi topik atau bahasan yang sama atau terlalu mirip):
{teks_riwayat}

Tugasmu dalam 1 respons JSON valid (tanpa teks tambahan di luar JSON):
1. Buat 1 naskah voiceover durasi sekitar {durasi_detik} detik ({kata_min}-{kata_max} kata).
2. Gaya bahasa: {gaya_bahasa}.
3. Naskah WAJIB polos: hanya kalimat yang diucapkan (tanpa tanda bintang, tanpa judul, tanpa keterangan HOOK/ISI/CTA).
4. Tentukan "subjek_utama": 1 kata benda bahasa Inggris paling spesifik untuk obyek visual utama (hindari kata terlalu umum seperti "thing", "pet", "animal", "item").
5. Tentukan "sinonim_tags": 3 sampai 5 kata bahasa Inggris (huruf kecil) yang pasti relevan muncul di tag video stok Pixabay untuk tema ini (termasuk subjek_utama).
6. Tentukan "tags_dilarang": 4 sampai 6 kata bahasa Inggris (huruf kecil) untuk obyek/hal lain yang sering nyasar di hasil pencarian Pixabay tapi TIDAK sesuai dengan tema ini.
7. Pilih "kategori_pixabay" yang paling cocok dari daftar ini (atau "" jika tidak ada yang pas):
   animals, food, nature, people, places, buildings, science, education, feelings, health, industry, computer, sports, transportation, travel, music, business, fashion, backgrounds.
8. Berikan 4 kata kunci pencarian video stok Pixabay dalam bahasa Inggris (2-3 kata per item). WAJIB spesifik dan memuat "subjek_utama" atau salah satu dari "sinonim_tags" di SETIAP kata kunci.
9. Buat 1 caption media sosial siap salin (2-3 kalimat pendek, memancing komentar/save, gaya bahasa sama dengan di atas, tanpa hashtag di dalamnya).
10. Buat maksimal 5 hashtag yang paling relevan (diawali tanda # dan tanpa spasi di dalam satu hashtag).

Format JSON wajib persis seperti ini:
{{
  "judul": "Judul singkat ide konten",
  "subjek_utama": "coffee",
  "sinonim_tags": ["coffee", "espresso", "latte", "cafe"],
  "tags_dilarang": ["tea", "beer", "wine", "soda", "milkshake"],
  "kategori_pixabay": "food",
  "naskah": "Kalimat voiceover utuh dari pembuka sampai ajakan komentar.",
  "keywords": ["coffee pouring", "hot espresso", "latte art", "coffee beans"],
  "caption": "Caption siap salin untuk TikTok, Reels, atau Facebook.",
  "hashtags": ["#hashtag1", "#hashtag2", "#hashtag3", "#hashtag4", "#hashtag5"]
}}
"""


def panggil_gemini(prompt_text):
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }).encode("utf-8")

    catatan_error = []
    for model in MODEL_LIST:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        for coba in range(2):
            req = urllib.request.Request(
                url,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as res:
                    print(f"Berhasil menggunakan model: {model}")
                    return json.loads(res.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", errors="replace")[:250]
                catatan_error.append(f"{model} (percobaan {coba + 1}): HTTP {e.code} {detail}")
                if e.code in (401, 403):
                    raise RuntimeError(f"API Key Gemini ditolak ({e.code}): {detail}")
                if e.code == 404:
                    break
            except (urllib.error.URLError, TimeoutError) as e:
                catatan_error.append(f"{model} (percobaan {coba + 1}): {e}")
            time.sleep(4)

    raise RuntimeError("Semua model Gemini gagal merespons:\n" + "\n".join(catatan_error))


def bersihkan_daftar_kata(nilai):
    if isinstance(nilai, str):
        nilai = nilai.split(",")
    if not isinstance(nilai, list):
        return []
    hasil = []
    for item in nilai:
        bersih = str(item).strip().lower()
        if bersih and bersih not in hasil:
            hasil.append(bersih)
    return hasil


resp_data = panggil_gemini(prompt)
raw_text = resp_data["candidates"][0]["content"]["parts"][0]["text"].strip()
raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
data = json.loads(raw_text)

judul = data["judul"].strip()
subjek_utama = str(data.get("subjek_utama", "")).strip().lower()
sinonim_tags = bersihkan_daftar_kata(data.get("sinonim_tags", []))
if subjek_utama and subjek_utama not in sinonim_tags:
    sinonim_tags.insert(0, subjek_utama)
tags_dilarang = bersihkan_daftar_kata(data.get("tags_dilarang", []))

kategori_pixabay = str(data.get("kategori_pixabay", "")).strip().lower()
if kategori_pixabay not in KATEGORI_PIXABAY_VALID:
    kategori_pixabay = ""

naskah = " ".join(data["naskah"].split())
keywords = [k.strip() for k in data.get("keywords", []) if k.strip()][:4]
caption = str(data.get("caption", "")).strip()

raw_hashtags = data.get("hashtags", [])
if isinstance(raw_hashtags, str):
    raw_hashtags = raw_hashtags.split()
hashtags = []
for tag in raw_hashtags:
    t = str(tag).strip()
    if not t:
        continue
    if not t.startswith("#"):
        t = "#" + t.replace(" ", "")
    hashtags.append(t)
hashtags = hashtags[:5]

if not keywords:
    keywords = [f"{subjek_utama} close up", subjek_utama] if subjek_utama else cadangan_keywords

if not caption:
    caption = judul

with open(ACTIVE_FILE, "w", encoding="utf-8") as f:
    json.dump({
        "tanggal": hari_ini,
        "tema": tema,
        "durasi_detik": durasi_detik,
        "judul": judul,
        "subjek_utama": subjek_utama,
        "sinonim_tags": sinonim_tags,
        "tags_dilarang": tags_dilarang,
        "kategori_pixabay": kategori_pixabay,
        "naskah": naskah,
        "keywords": keywords,
        "caption": caption,
        "hashtags": hashtags,
    }, f, ensure_ascii=False, indent=2)

with open(HISTORY_FILE, "a", encoding="utf-8") as f:
    f.write(f"[{hari_ini}] {judul}\n")

teks_hashtags = " ".join(hashtags)
pesan = (
    f"Draf Naskah TikTok ({hari_ini})\n"
    f"Tema: {tema} | Target: {durasi_detik} detik\n"
    f"Judul: {judul}\n\n"
    f"{naskah}\n\n"
    f"--- CAPTION SIAP SALIN ---\n"
    f"{caption}\n\n"
    f"{teks_hashtags}\n\n"
    f"Subjek & Kata Kunci Pixabay: [{subjek_utama or '-'}] {', '.join(keywords)}\n"
    "(Video sedang diproses otomatis, tunggu sebentar ya...)"
)

url_tg = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
payload_tg = json.dumps({
    "chat_id": TELEGRAM_CHAT_ID,
    "text": pesan,
}).encode("utf-8")

req_tg = urllib.request.Request(
    url_tg,
    data=payload_tg,
    headers={"Content-Type": "application/json"},
    method="POST",
)

with urllib.request.urlopen(req_tg, timeout=30) as res:
    hasil_tg = json.loads(res.read().decode("utf-8"))
    if not hasil_tg.get("ok"):
        raise RuntimeError(f"Gagal kirim ke Telegram: {hasil_tg}")

print(f"Berhasil kirim draf, caption & simpan {ACTIVE_FILE}: {judul}")
