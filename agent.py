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

# Inisialisasi Gemini
client = genai.Client(api_key=GEMINI_API_KEY)

prompt = f"""
Kamu adalah penulis naskah TikTok khusus topik kuliner Indonesia.
Tanggal hari ini: {hari_ini}.

Buatkan 1 naskah video TikTok durasi sekitar 30 detik (sekitar 70-85 kata untuk voiceover).
Gaya bahasa: santai kayak ngobrol sama teman, hangat, tidak kaku, tidak pakai bahasa iklan berlebihan.

Pilih 1 ide kuliner yang bervariasi setiap hari (misalnya jajanan pinggir jalan, makanan rumahan, rekomendasi menu sarapan/makan siang, atau tips makan enak).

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

print("Berhasil membuat naskah dan mengirim ke Telegram.")
