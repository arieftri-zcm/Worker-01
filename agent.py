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

# Dicoba berurutan jika model utama sedang padat (503) atau batas sementara (429)
MODEL_LIST = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]

wib = timezone(timedelta(hours=7))
hari_ini = datetime.now(wib).strftime("%d/%m/%Y")

HISTORY_FILE = "riwayat_topik.txt"
ACTIVE_FILE = "naskah_aktif.json"

riwayat_list = []
if os.path.exists(HISTORY_FILE):
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        riwayat_list = [baris.strip() for baris in f if baris.strip()]

riwayat_terakhir = riwayat_list[-50:]
teks_riwayat = "\n".join(f"- {item}" for item in riwayat_terakhir) if riwayat_terakhir else "(Belum ada riwayat)"

prompt = f"""
Kamu adalah penulis naskah TikTok khusus topik kuliner Indonesia.
Tanggal hari ini: {hari_ini}.

Daftar judul/topik yang SUDAH PERNAH dibahas (JANGAN ulangi topik atau menu yang sama atau terlalu mirip):
{teks_riwayat}

Tugasmu dalam 1 respons JSON valid (tanpa teks tambahan di luar JSON):
1. Buat 1 naskah voiceover TikTok durasi sekitar 30 detik (70-85 kata), gaya bahasa santai kayak ngobrol sama teman, hangat, tidak kaku, tidak pakai bahasa iklan berlebihan.
2. Naskah WAJIB polos: hanya kalimat yang diucapkan (tanpa tanda bintang, tanpa judul, tanpa keterangan HOOK/ISI/CTA).
3. Berikan 4 kata kunci pencarian video stok Pixabay dalam bahasa Inggris (2-3 kata per item, visual kuliner yang jelas dan mudah dicari, misalnya "street food cooking", "spicy noodle bowl").

Format JSON wajib persis seperti ini:
{{
  "judul": "Judul singkat ide kuliner",
  "naskah": "Kalimat voiceover utuh dari pembuka sampai ajakan komentar.",
  "keywords": ["keyword 1", "keyword 2", "keyword 3", "keyword 4"]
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
                    break  # Langsung pindah ke model berikutnya
            except (urllib.error.URLError, TimeoutError) as e:
                catatan_error.append(f"{model} (percobaan {coba + 1}): {e}")
            time.sleep(4)

    raise RuntimeError("Semua model Gemini gagal merespons:\n" + "\n".join(catatan_error))


resp_data = panggil_gemini(prompt)
raw_text = resp_data["candidates"][0]["content"]["parts"][0]["text"].strip()
raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
data = json.loads(raw_text)

judul = data["judul"].strip()
naskah = " ".join(data["naskah"].split())
keywords = [k.strip() for k in data.get("keywords", []) if k.strip()][:4]

if not keywords:
    keywords = ["indonesian street food", "delicious food cooking", "hot noodle bowl", "asian food dining"]

# Simpan naskah aktif untuk diproses menjadi video di workflow ke-2
with open(ACTIVE_FILE, "w", encoding="utf-8") as f:
    json.dump({
        "tanggal": hari_ini,
        "judul": judul,
        "naskah": naskah,
        "keywords": keywords,
    }, f, ensure_ascii=False, indent=2)

# Catat riwayat agar besok topik tidak berulang
with open(HISTORY_FILE, "a", encoding="utf-8") as f:
    f.write(f"[{hari_ini}] {judul}\n")

# Kirim draf naskah ke Telegram untuk dicek dulu
pesan = (
    f"Draf Naskah TikTok Kuliner ({hari_ini})\n"
    f"Judul: {judul}\n\n"
    f"{naskah}\n\n"
    f"Kata kunci Pixabay: {', '.join(keywords)}\n\n"
    "Kalau sudah oke, buka GitHub > Actions > Buat Video > Run workflow."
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

print(f"Berhasil kirim draf & simpan {ACTIVE_FILE}: {judul}")
