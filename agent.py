import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from google import genai

# Ambil semua kunci dari GitHub Secrets
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

if not all([GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID]):
    raise ValueError("Pastikan GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, dan TELEGRAM_CHAT_ID sudah ada di GitHub Secrets.")

# Tanggal hari ini dalam WIB (UTC+7)
wib = timezone(timedelta(hours=7))
hari_ini = datetime.now(wib).strftime("%d/%m/%Y")

# Baca riwayat topik sebelumnya (maksimal 100 topik terakhir agar prompt tetap ringan)
HISTORY_FILE = "riwayat_topik.txt"
riwayat_list = []

if os.path.exists(HISTORY_FILE):
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        riwayat_list = [baris.strip() for baris in f if baris.strip()]

riwayat_terakhir = riwayat_list[-100:]
teks_riwayat = "\n".join(f"- {item}" for item in riwayat_terakhir) if riwayat_terakhir else "(Belum ada riwayat)"

# Inisialisasi Gemini
client = genai.Client(api_key=GEMINI_API_KEY)

prompt = f"""
Kamu adalah penulis naskah TikTok khusus topik kuliner Indonesia.
Tanggal hari ini: {hari_ini}.

Daftar judul/topik yang SUDAH PERNAH dibahas (JANGAN ulangi topik atau menu yang sama atau terlalu mirip):
{teks_riwayat}

Buatkan 1 naskah video TikTok BARU durasi sekitar 30 detik (sekitar 70-85 kata untuk voiceover).
Gaya bahasa: santai kayak ngobrol sama teman, hangat, tidak kaku, tidak pakai bahasa iklan berlebihan.

Pilih 1 ide kuliner yang bervariasi dan berbeda dari daftar riwayat di atas (misalnya jajanan pinggir jalan, makanan rumahan, rekomendasi menu sarapan/makan siang, atau tips makan enak).

Tulis hasilnya dalam format rapi dan polos (tanpa tanda bintang ** atau simbol markdown):
JUDUL IDE:
[judul singkat]

HOOK (0-3 detik):
[kalimat pembuka yang bikin orang berhenti scroll]

ISI (3-25 detik):
[naskah voiceover santai]

CTA (25-30 detik):
[ajakan komentar/save yang natural]

IDE VISUAL SINGKAT:
[2-3 saran shot kamera]
"""

response = client.models.generate_content(
    model="gemini-3.8-flash",
    contents=prompt,
)

naskah = response.text.strip()
pesan = f"Naskah TikTok Kuliner - {hari_ini}\n\n{naskah}"

# Kirim ke Telegram lewat Bot API
url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
payload = json.dumps({
    "chat_id": TELEGRAM_CHAT_ID,
    "text": pesan,
}).encode("utf-8")

req = urllib.request.Request(
    url,
    data=payload,
    headers={"Content-Type": "application/json"},
    method="POST",
)

with urllib.request.urlopen(req) as res:
    hasil = json.loads(res.read().decode("utf-8"))
    if not hasil.get("ok"):
        raise RuntimeError(f"Gagal kirim ke Telegram: {hasil}")

# Ambil judul ide baru untuk disimpan ke riwayat
judul_baru = ""
baris_naskah = [b.strip() for b in naskah.splitlines() if b.strip()]
for i, baris in enumerate(baris_naskah):
    if baris.upper().startswith("JUDUL IDE:"):
        sisa = baris.split(":", 1)[1].strip()
        if sisa:
            judul_baru = sisa
        elif i + 1 < len(baris_naskah):
            judul_baru = baris_naskah[i + 1]
        break

if not judul_baru:
    judul_baru = baris_naskah[0][:80] if baris_naskah else "Tanpa judul"

with open(HISTORY_FILE, "a", encoding="utf-8") as f:
    f.write(f"[{hari_ini}] {judul_baru}\n")

print(f"Berhasil kirim ke Telegram & mencatat riwayat: {judul_baru}")
