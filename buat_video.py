import base64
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
BUFFER_API_KEY = os.environ.get("BUFFER_API_KEY", "").strip()
BUFFER_CHANNEL_IDS = [
    cid.strip()
    for cid in os.environ.get("BUFFER_CHANNEL_IDS", "").split(",")
    if cid.strip()
]

BUFFER_GRAPHQL_URL = "https://api.buffer.com"
BUFFER_UPLOAD_URL = "https://uploads.buffer.com/uploads"

CONFIG_FILE = "pengaturan.json"
ACTIVE_FILE = "naskah_aktif.json"
AUDIO_FILE = "suara.mp3"
SUBTITLE_FILE = "teks.ass"
OUTPUT_VIDEO = "video.mp4"

DEFAULT_VOICE = "id-ID-ArdiNeural"


def berhenti(pesan):
    print("\n=== BERHENTI ===\n" + pesan)
    sys.exit(1)


def muat_pengaturan():
    suara = DEFAULT_VOICE
    cadangan = []
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if isinstance(cfg, dict):
                suara = str(cfg.get("suara") or suara).strip()
                cfg_kw = cfg.get("kata_kunci_cadangan")
                if isinstance(cfg_kw, list):
                    cadangan = [str(k).strip() for k in cfg_kw if str(k).strip()]
        except Exception as e:
            print(f"Peringatan: gagal membaca {CONFIG_FILE} ({e}), pakai pengaturan bawaan.")
    return suara, cadangan


def format_waktu_ass(detik):
    jam = int(detik // 3600)
    menit = int((detik % 3600) // 60)
    sisa = detik % 60
    return f"{jam}:{menit:02d}:{sisa:05.2f}"


def buat_subtitle_ass(naskah, durasi_total):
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


def cocok_frasa(tags_lower, frasa):
    frasa = frasa.strip().lower()
    if not frasa:
        return False
    if " " not in frasa:
        return bool(re.search(rf"\b{re.escape(frasa)}(?:s|es)?\b", tags_lower))
    return bool(re.search(rf"\b{re.escape(frasa)}\b", tags_lower))


def tag_sesuai_tema(tags_str, sinonim_tags, tags_dilarang):
    if not sinonim_tags and not tags_dilarang:
        return True
    tags_lower = tags_str.lower()
    if not tags_lower.strip():
        return False

    if tags_dilarang and any(cocok_frasa(tags_lower, t) for t in tags_dilarang):
        return False

    if sinonim_tags and not any(cocok_frasa(tags_lower, s) for s in sinonim_tags):
        return False

    return True


def unduh_klip_pixabay(
    keywords,
    fallback_keywords,
    subjek_utama="",
    sinonim_tags=None,
    tags_dilarang=None,
    kategori="",
    target_jumlah=6,
):
    sinonim_tags = [str(s).strip().lower() for s in (sinonim_tags or []) if str(s).strip()]
    tags_dilarang = [str(t).strip().lower() for t in (tags_dilarang or []) if str(t).strip()]
    if subjek_utama and subjek_utama not in sinonim_tags:
        sinonim_tags.insert(0, subjek_utama)

    dasar = list(keywords) if keywords else list(fallback_keywords)
    if subjek_utama:
        dasar.extend([subjek_utama, f"{subjek_utama} close up"])
    for s in sinonim_tags[:2]:
        dasar.append(s)

    daftar_kata = list(dict.fromkeys(k.strip() for k in dasar if k.strip()))
    if not daftar_kata:
        berhenti("Tidak ada kata kunci pencarian Pixabay di naskah_aktif.json maupun pengaturan.json.")

    klip_terpakai = set()
    hasil_klip = []

    tahapan = [
        {"orientation": "vertical", "wajib_vertikal": True, "filter_sinonim": True, "pakai_kategori": bool(kategori)},
        {"orientation": "all", "wajib_vertikal": False, "filter_sinonim": True, "pakai_kategori": bool(kategori)},
        {"orientation": "all", "wajib_vertikal": False, "filter_sinonim": False, "pakai_kategori": bool(kategori)},
    ]

    for tahap in tahapan:
        if len(hasil_klip) >= target_jumlah:
            break

        for kata in daftar_kata:
            if len(hasil_klip) >= target_jumlah:
                break

            query_params = {
                "key": PIXABAY_API_KEY,
                "q": kata,
                "video_type": "film",
                "orientation": tahap["orientation"],
                "safesearch": "true",
                "per_page": 25,
            }
            if tahap["pakai_kategori"]:
                query_params["category"] = kategori

            url = f"https://pixabay.com/api/videos/?{urllib.parse.urlencode(query_params)}"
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

            kandidat = []
            for h in hasil.get("hits", []):
                if h["id"] in klip_terpakai or h.get("duration", 0) < 4:
                    continue
                tags_raw = h.get("tags", "")
                if re.search(r"green ?screen|chroma|animation|cartoon|3d render", tags_raw.lower()):
                    continue

                sinonim_cek = sinonim_tags if tahap["filter_sinonim"] else []
                if not tag_sesuai_tema(tags_raw, sinonim_cek, tags_dilarang):
                    continue

                v_info = (
                    h["videos"].get("medium")
                    or h["videos"].get("small")
                    or h["videos"].get("tiny")
                )
                if not v_info or not v_info.get("url"):
                    continue

                lebar = int(v_info.get("width", 0))
                tinggi = int(v_info.get("height", 0))
                is_vertikal = tinggi >= lebar and tinggi > 0

                if tahap["wajib_vertikal"] and not is_vertikal:
                    continue

                kandidat.append((h, v_info, is_vertikal))

            random.shuffle(kandidat)

            for h, video_info, is_vertikal in kandidat[:2]:
                if len(hasil_klip) >= target_jumlah:
                    break

                nama_file = f"klip_{len(hasil_klip)}.mp4"
                try:
                    req_vid = urllib.request.Request(video_info["url"], headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req_vid, timeout=60) as rv:
                        with open(nama_file, "wb") as f:
                            f.write(rv.read())
                    klip_terpakai.add(h["id"])
                    hasil_klip.append({"file": nama_file, "vertikal": is_vertikal})
                    orient_label = "Vertikal 9:16" if is_vertikal else "Landscape Fit+Blur"
                    print(
                        f"Berhasil unduh {nama_file} [{orient_label}] "
                        f"(kata: {kata} | tags: {h.get('tags', '')})"
                    )
                except (urllib.error.URLError, TimeoutError):
                    continue

    if not hasil_klip:
        berhenti(
            f"Tidak ada klip Pixabay yang cocok dengan tema '{subjek_utama}'. "
            "Coba cek tema di pengaturan.json atau kata kunci di naskah_aktif.json."
        )
    return hasil_klip


def kirim_video_telegram(caption):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendVideo"
    boundary = uuid.uuid4().hex
    caption_aman = caption[:1020]
    fields = {
        "chat_id": TELEGRAM_CHAT_ID,
        "caption": caption_aman,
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


def buffer_graphql(query, variables=None):
    payload = {"query": query}
    if variables:
        payload["variables"] = variables
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BUFFER_GRAPHQL_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {BUFFER_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        hasil = json.loads(res.read().decode("utf-8"))
    if hasil.get("errors"):
        raise RuntimeError(f"Buffer GraphQL error: {hasil['errors']}")
    return hasil.get("data", {})


def upload_video_ke_buffer(video_path, org_id):
    with open(video_path, "rb") as f:
        video_bytes = f.read()

    if len(video_bytes) > 100 * 1024 * 1024:
        raise RuntimeError("Ukuran video melebihi batas 100 MB untuk single-request upload Buffer.")

    filename_b64 = base64.b64encode(os.path.basename(video_path).encode("utf-8")).decode("ascii")
    org_b64 = base64.b64encode(org_id.encode("utf-8")).decode("ascii")

    req = urllib.request.Request(
        BUFFER_UPLOAD_URL,
        data=video_bytes,
        headers={
            "Authorization": f"Bearer {BUFFER_API_KEY}",
            "Tus-Resumable": "1.0.0",
            "Content-Type": "application/offset+octet-stream",
            "Upload-Length": str(len(video_bytes)),
            "Upload-Metadata": f"filename {filename_b64},organizationId {org_b64}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as res:
        hasil = json.loads(res.read().decode("utf-8"))

    asset_id = hasil.get("id")
    if not asset_id:
        raise RuntimeError(f"Upload video ke Buffer gagal, tidak ada asset id: {hasil}")
    return asset_id


def posting_video_buffer(video_path, caption_text):
    data_org = buffer_graphql("query { account { organizations { id } } }")
    orgs = data_org.get("account", {}).get("organizations", [])
    if not orgs:
        raise RuntimeError("Tidak ada organization ditemukan pada akun Buffer ini.")
    org_id = orgs[0]["id"]

    data_ch = buffer_graphql(
        """
        query GetChannels($input: ChannelsInput!) {
          channels(input: $input) {
            id
            name
            service
          }
        }
        """,
        {"input": {"organizationId": org_id}},
    )
    semua_channel = data_ch.get("channels", [])
    if BUFFER_CHANNEL_IDS:
        target_channels = [c for c in semua_channel if c["id"] in BUFFER_CHANNEL_IDS]
    else:
        target_channels = semua_channel

    if not target_channels:
        raise RuntimeError("Tidak ada channel Buffer yang cocok untuk diposting.")

    print("   - Mengunggah video.mp4 ke server Buffer...")
    asset_id = upload_video_ke_buffer(video_path, org_id)
    print(f"   - Upload selesai, asset ID: {asset_id}")

    hasil_sukses = []
    for ch in target_channels:
        service = str(ch.get("service", "")).lower()
        post_input = {
            "text": caption_text,
            "channelId": ch["id"],
            "schedulingType": "automatic",
            "mode": "addToQueue",
            "assets": [{"video": {"id": asset_id}}],
        }
        if service == "facebook":
            post_input["metadata"] = {"facebook": {"type": "reel"}}
        elif service == "instagram":
            post_input["metadata"] = {"instagram": {"type": "reel"}}

        data_post = buffer_graphql(
            """
            mutation CreatePost($input: CreatePostInput!) {
              createPost(input: $input) {
                ... on PostActionSuccess {
                  post {
                    id
                    status
                  }
                }
                ... on MutationError {
                  message
                }
              }
            }
            """,
            {"input": post_input},
        )
        res_post = data_post.get("createPost", {})
        if res_post.get("message"):
            print(f"   - Gagal di {ch.get('service')} ({ch.get('name')}): {res_post['message']}")
        else:
            post_id = res_post.get("post", {}).get("id", "-")
            print(f"   - Berhasil masuk antrean {ch.get('service')} ({ch.get('name')}) | Post ID: {post_id}")
            hasil_sukses.append(f"{ch.get('service')}: {ch.get('name')}")

    return hasil_sukses


def main():
    if not all([TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, PIXABAY_API_KEY]):
        berhenti("Pastikan TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, dan PIXABAY_API_KEY ada di Secrets.")

    if not os.path.exists(ACTIVE_FILE):
        berhenti(f"File {ACTIVE_FILE} belum ada. Jalankan agent.py terlebih dahulu.")

    suara, fallback_keywords = muat_pengaturan()

    with open(ACTIVE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    judul = data.get("judul", "Video TikTok")
    subjek_utama = str(data.get("subjek_utama", "")).strip().lower()
    sinonim_tags = data.get("sinonim_tags", [])
    tags_dilarang = data.get("tags_dilarang", [])
    kategori_pixabay = str(data.get("kategori_pixabay", "")).strip().lower()
    naskah = data.get("naskah", "").strip()
    keywords = data.get("keywords", [])
    caption_post = str(data.get("caption", "")).strip()
    hashtags = data.get("hashtags", [])

    if isinstance(hashtags, list):
        daftar_tag = [str(t).strip() for t in hashtags if str(t).strip()][:5]
    else:
        daftar_tag = [t.strip() for t in str(hashtags).split() if t.strip()][:5]
    teks_hashtags = " ".join(daftar_tag)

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

    print(
        f"2. Mengunduh klip Pixabay (subjek: '{subjek_utama or 'bebas'}', "
        f"kategori: '{kategori_pixabay or 'semua'}', "
        f"sinonim: {sinonim_tags}, tolak: {tags_dilarang})..."
    )
    jumlah_klip = max(3, min(12, round(durasi / 3.5)))
    klip_list = unduh_klip_pixabay(
        keywords,
        fallback_keywords,
        subjek_utama=subjek_utama,
        sinonim_tags=sinonim_tags,
        tags_dilarang=tags_dilarang,
        kategori=kategori_pixabay,
        target_jumlah=jumlah_klip,
    )

    print("3. Membuat subtitle TikTok...")
    buat_subtitle_ass(naskah, durasi)

    print("4. Merakit video 9:16 dengan FFmpeg...")
    dur_per_klip = durasi / len(klip_list)
    input_args = []
    filter_parts = []

    for i, item in enumerate(klip_list):
        nama_klip = item["file"]
        input_args += ["-t", f"{dur_per_klip + 0.2:.3f}", "-i", nama_klip]

        if item["vertikal"]:
            filter_parts.append(
                f"[{i}:v]fps=30,scale=1080:1920:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,setsar=1,format=yuv420p,"
                f"tpad=stop_mode=clone:stop_duration={dur_per_klip:.3f},"
                f"trim=duration={dur_per_klip:.3f},setpts=PTS-STARTPTS[v{i}];"
            )
        else:
            filter_parts.append(
                f"[{i}:v]fps=30,format=yuv420p,split=2[bg_raw{i}][fg_raw{i}];"
                f"[bg_raw{i}]scale=1080:1920:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,setsar=1,boxblur=25:5[bg{i}];"
                f"[fg_raw{i}]scale=1080:1920:force_original_aspect_ratio=decrease,setsar=1[fg{i}];"
                f"[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,"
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

    isi_caption = caption_post if caption_post else judul
    caption_final = f"{isi_caption}\n\n{teks_hashtags}" if teks_hashtags else isi_caption

    print("5. Mengirim video.mp4 beserta caption & hashtag (maks 5) ke Telegram...")
    kirim_video_telegram(caption_final)
    print("Selesai Telegram!")

    if BUFFER_API_KEY:
        print("6. Mengirim video + caption ke Buffer...")
        try:
            sukses_ch = posting_video_buffer(OUTPUT_VIDEO, caption_final)
            print(f"Selesai Buffer! Channel berhasil: {sukses_ch}")
        except Exception as e:
            print(f"Peringatan: gagal kirim ke Buffer ({e}). Video Telegram tetap aman terkirim.")
    else:
        print("6. Lewati Buffer (BUFFER_API_KEY belum diset di env/Secrets).")


if __name__ == "__main__":
    main()
