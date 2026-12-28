import json
import os
import random
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()

CONFIG_FILE = "pengaturan.json"
ACTIVE_FILE = "naskah_aktif.json"
AUDIO_FILE = "suara.mp3"
SUBTITLE_FILE = "teks.ass"
OUTPUT_VIDEO = "video.mp4"

# Pengaturan bawaan jika pengaturan.json belum ada
DEFAULT_VOICE = "id-ID-ArdiNeural"
DEFAULT_FALLBACK_KEYWORDS = [
    "indonesian street food",
    "delicious food cooking",
    "hot noodle bowl",
    "asian food dining",
]


def berhenti(pesan):
    print("\n=== BERHENTI ===\n" + pesan)
    sys.exit(1)


def muat_pengaturan():
    suara = DEFAULT_VOICE
    cadangan = list(DEFAULT_FALLBACK_KEYWORDS)
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if isinstance(cfg, dict):
                suara = str(cfg.get("suara") or suara).strip()
                cfg_kw = cfg.get("kata_kunci_cadangan")
                if isinstance(cfg_kw, list):
                    bersih = [str(k).strip() for k in cfg_kw if str(k).strip()]
                    if bersih:
                        cadangan = bersih
        except Exception as e:
            print(f"Peringatan: gagal membaca {CONFIG_FILE} ({e}), pakai pengaturan bawaan.")
    return suara, cadangan


def format_waktu_ass(detik):
    jam = int(detik // 3600)
    menit = int((detik % 3600) // 60)
    sisa = detik % 60
    return f"{jam}:{menit:02d}:{sisa:05.2f}"


def buat_subtitle_ass(naskah, durasi_total):
    """Membuat subtitle gaya TikTok (maksimal 3 kata per tampil) sesuai durasi audio."""
    kata_list = naskah.replace("{", "").replace("}", "").replace("\\", "").split()
    potongan = []
    for k in kata_list:
        if (
            potongan
            and len(potongan[-1].split()) < 3
            and len(potongan[-1] + " " + k) <= 22
            and potongan[-1][-1] not in ",.!?"
        ):
            potongan[-1] += " " + k
        else:
            potongan.append(k)

    if not potongan:
        return

    total_huruf = sum(len(p) for p in potongan) or 1
    waktu = 0.0
    baris = []
    for p in potongan:
        dur = durasi_total * (len(p) / total_huruf)
        t_akhir = min(durasi_total, waktu + dur)
        baris.append(
            f"Dialogue: 0,{format_waktu_ass(waktu)},{format_waktu_ass(t_akhir)},T,,0,0,0,,{p.upper()}"
        )
        waktu = t_akhir

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, "
        "Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
        "Style: T,DejaVu Sans,80,&H0000E5FF,&H00000000,&H00000000,-1,1,9,0,2,100,100,520\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    with open(SUBTITLE_FILE, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(baris) + "\n")


def unduh_klip_pixabay(keywords, fallback_keywords, target_jumlah=6):
    """Mengunduh klip video dari Pixabay berdasarkan kata kunci naskah & cadangan dari pengaturan.json."""
    gabungan = list(keywords) + list(fallback_keywords)
    daftar_kata = list(dict.fromkeys(k.strip() for k in gabungan if k.strip()))
    klip_terpakai = set()
    file_klip = []

    for kata in daftar_kata:
        if len(file_klip) >= target_jumlah:
            break
        params = urllib.parse.urlencode({
            "key": PIXABAY_API_KEY,
            "q": kata,
            "video_type": "film",
            "safesearch": "true",
            "per_page": 20,
        })
        url = f"https://pixabay.com/api/videos/?{params}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as res:
                hasil = json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            teks = e.read().decode("utf-8", errors="replace")[:200].replace(PIXABAY_API_KEY, "***")
            if e.code in (400, 401, 403):
                berhenti(f"Kunci Pixabay ditolak ({e.code}). Cek lagi PIXABAY_API_KEY di Secrets.\n{teks}")
            continue
        except (urllib.error.URLError, TimeoutError):
            continue

        kandidat = [
            h for h in hasil.get("hits", [])
            if h["id"] not in klip_terpakai
            and h.get("duration", 0) >= 4
            and not re.search(r"green ?screen|chroma", h.get("tags", "").lower())
        ]
        random.shuffle(kandidat)

        for h in kandidat[:2]:
            if len(file_klip) >= target_jumlah:
                break
            video_info = (
                h["videos"].get("medium")
                or h["videos"].get("small")
                or h["videos"].get("tiny")
            )
            if not video_info or not video_info.get("url"):
                continue

            nama_file = f"klip_{len(file_klip)}.mp4"
            try:
                req_vid = urllib.request.Request(video_info["url"], headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req_vid, timeout=60) as rv:
                    with open(nama_file, "wb") as f:
                        f.write(rv.read())
                klip_terpakai.add(h["id"])
                file_klip.append(nama_file)
                print(f"Berhasil unduh {nama_file} (kata kunci: {kata})")
            except (urllib.error.URLError, TimeoutError):
                continue

    if not file_klip:
        berhenti("Tidak ada klip yang berhasil diunduh dari Pixabay. Coba cek kata kunci di naskah_aktif.json atau pengaturan.json.")
    return file_klip


def kirim_video_telegram(caption):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendVideo"
    boundary = uuid.uuid4().hex
    fields = {
        "chat_id": TELEGRAM_CHAT_ID,
        "caption": caption,
        "width": "1080",
        "height": "1920",
        "supports_streaming": "true",
    }

    body = b""
    for k, v in fields.items():
        body += (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n"
        ).encode("utf-8")

    with open(OUTPUT_VIDEO, "rb") as f:
        video_bytes = f.read()

    body += (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="video"; filename="{OUTPUT_VIDEO}"\r\n'
        "Content-Type: video/mp4\r\n\r\n"
    ).encode("utf-8") + video_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as res:
        hasil = json.loads(res.read().decode("utf-8"))
        if not hasil.get("ok"):
            berhenti(f"Gagal kirim video ke Telegram: {hasil}")


def main():
    if not all([TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, PIXABAY_API_KEY]):
        berhenti("Pastikan TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, dan PIXABAY_API_KEY ada di Secrets.")

    if not os.path.exists(ACTIVE_FILE):
        berhenti(f"File {ACTIVE_FILE} belum ada. Jalankan workflow Kirim Naskah dulu.")

    suara, fallback_keywords = muat_pengaturan()

    with open(ACTIVE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    judul = data.get("judul", "Video TikTok")
    naskah = data.get("naskah", "").strip()
    keywords = data.get("keywords", [])

    if not naskah:
        berhenti("Isi naskah di naskah_aktif.json kosong.")

    print(f"1. Membuat audio narasi dengan edge-tts (suara: {suara})...")
    subprocess.run(
        ["edge-tts", "--voice", suara, "--text", naskah, "--write-media", AUDIO_FILE],
        check=True,
    )

    durasi = float(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", AUDIO_FILE],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )
    print(f"Durasi audio: {durasi:.2f} detik")

    print("2. Mengunduh klip video dari Pixabay...")
    jumlah_klip = max(3, min(12, round(durasi / 3.5)))
    klip_list = unduh_klip_pixabay(keywords, fallback_keywords, target_jumlah=jumlah_klip)

    print("3. Membuat subtitle TikTok...")
    buat_subtitle_ass(naskah, durasi)

    print("4. Merakit video 9:16 dengan FFmpeg...")
    dur_per_klip = durasi / len(klip_list)
    input_args = []
    filter_parts = []
    for i, nama_klip in enumerate(klip_list):
        input_args += ["-t", f"{dur_per_klip + 0.2:.3f}", "-i", nama_klip]
        filter_parts.append(
            f"[{i}:v]fps=30,scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1,format=yuv420p,"
            f"tpad=stop_mode=clone:stop_duration={dur_per_klip:.3f},"
            f"trim=duration={dur_per_klip:.3f},setpts=PTS-STARTPTS[v{i}];"
        )

    n = len(klip_list)
    concat_str = "".join(f"[v{i}]" for i in range(n))
    filter_complex = (
        "".join(filter_parts)
        + f"{concat_str}concat=n={n}:v=1:a=0,subtitles={SUBTITLE_FILE}[v];"
        + f"[{n}:a]loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    )

    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            *input_args,
            "-i", AUDIO_FILE,
            "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-maxrate", "5M", "-bufsize", "10M",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-shortest", "-movflags", "+faststart",
            OUTPUT_VIDEO,
        ],
        check=True,
    )

    print("5. Mengirim video.mp4 ke Telegram...")
    kirim_video_telegram(f"{judul}\n(Cek dulu sebelum diunggah. Klip: Pixabay)")
    print("Selesai! Video sudah dikirim ke Telegram.")


if __name__ == "__main__":
    main()
