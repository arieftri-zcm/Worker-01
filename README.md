# Worker-01 — AI Pembuat Naskah & Video TikTok/Reels Otomatis

Automasi harian berbasis **GitHub Actions** untuk membuat naskah voiceover, caption + hashtag siap salin, audio narasi Bahasa Indonesia, dan video vertikal **9:16 (1080×1920)** lengkap dengan subtitle — lalu mengirimkannya langsung ke **Telegram**.

Dirancang **hemat kuota & cepat**: Gemini API hanya dipanggil **1× per hari**, sementara audio menggunakan `edge-tts` (gratis) dan perakitan video menggunakan **Pixabay + FFmpeg**.

---

## Alur Kerja Otomatis

Berjalan setiap hari sekitar pukul **05.07 WIB** (`22:07 UTC`) atau kapan saja secara manual lewat tombol **Run workflow**:

1. **`agent.py`** membaca setelan dari `pengaturan.json` dan daftar topik lama dari `riwayat_topik.txt`.
2. Memanggil **Gemini API** (dengan *fallback* otomatis: `gemini-3.8-flash` → `gemini-3.5-flash-lite` → `gemini-3.1-flash-lite`) untuk menghasilkan:
   - Naskah voiceover polos
   - 4 kata kunci pencarian video stok Pixabay (bahasa Inggris)
   - Caption & hashtag siap salin
3. Menyimpan hasilnya ke `naskah_aktif.json`, mencatat judul baru ke `riwayat_topik.txt`, dan mengirim draf ke Telegram.
4. Workflow menyimpan (`commit & push`) perubahan `riwayat_topik.txt` dan `naskah_aktif.json` ke repositori agar topik berikutnya tidak berulang.
5. Menyiapkan **FFmpeg**, font subtitle (`fonts-dejavu-core`), dan **`edge-tts`**.
6. **`buat_video.py`** membuat audio narasi, mengunduh klip video dari **Pixabay**, membuat subtitle gaya TikTok (`teks.ass`), merakit `video.mp4` rasio **9:16**, lalu mengirim video beserta caption & hashtag siap salin ke Telegram.

---

## Struktur File

| File | Fungsi |
| :--- | :--- |
| `pengaturan.json` | **Pusat setelan** (tema, durasi, gaya bahasa, kata kunci cadangan, dan suara narator). |
| `agent.py` | Pembuat naskah, caption, hashtag, pencatat riwayat, dan pengirim draf ke Telegram. |
| `buat_video.py` | Pembuat audio `edge-tts`, pengunduh klip Pixabay, perakit video FFmpeg 9:16, dan pengirim `video.mp4` ke Telegram. |
| `riwayat_topik.txt` | Catatan otomatis judul topik yang sudah pernah dibuat agar tidak berulang. |
| `naskah_aktif.json` | Penyimpanan otomatis draf naskah, kata kunci, caption, dan hashtag terbaru. |
| `.github/workflows/kirim-naskah.yml` | Jadwal otomatis dan alur eksekusi **Pekerja Konten Harian**. |

---

## Pengaturan (GitHub Secrets)

Simpan 4 kunci berikut di **Settings → Secrets and variables → Actions → New repository secret**:

- `GEMINI_API_KEY` — API key dari [Google AI Studio](https://aistudio.google.com/apikey)
- `TELEGRAM_BOT_TOKEN` — Token bot dari `@BotFather`
- `TELEGRAM_CHAT_ID` — ID angka akun Telegram dari `@userinfobot`
- `PIXABAY_API_KEY` — API key dari [Pixabay API Docs](https://pixabay.com/api/docs/)

Pastikan juga di **Settings → Actions → General → Workflow permissions**, opsi **Read and write permissions** sudah aktif agar bot bisa menyimpan `riwayat_topik.txt` dan `naskah_aktif.json`.

---

## Cara Mengubah Tema, Durasi, atau Suara

Cukup edit file **`pengaturan.json`** lewat browser — tidak perlu mengubah `agent.py` atau `buat_video.py`.

```json
{
  "tema": "kuliner Indonesia",
  "durasi_detik": 30,
  "gaya_bahasa": "santai kayak ngobrol sama teman, hangat, tidak kaku, tidak pakai bahasa iklan berlebihan",
  "kata_kunci_cadangan": [
    "indonesian street food",
    "delicious food cooking",
    "hot noodle bowl",
    "asian food dining"
  ],
  "suara": "id-ID-ArdiNeural"
}
```

- **`tema`**: Ganti dengan niche apa saja.
- **`durasi_detik`**: Target durasi naskah dalam detik (misalnya `15`, `30`, `45`, atau `60`).
- **`kata_kunci_cadangan`**: Kata kunci bahasa Inggris untuk berjaga-jaga jika kata kunci dari AI tidak menemukan klip di Pixabay.
- **`suara`**: Gunakan `id-ID-ArdiNeural` (pria) atau `id-ID-GadisNeural` (wanita).

---

## Menjalankan Secara Manual

1. Buka tab **Actions**.
2. Pilih workflow **Pekerja Konten Harian**.
3. Klik **Run workflow** → pilih branch `main` → klik tombol hijau **Run workflow**.

---

## Catatan

- Jadwal `cron: '7 22 * * *'` (`05.07 WIB`) sengaja tidak memakai menit `:00` untuk menghindari antrean padat di server GitHub Actions.
- Jika repositori menggunakan **Public**, jangan pernah menaruh API key atau token langsung di dalam kode — selalu gunakan **GitHub Secrets**.
- Klip video stok disediakan oleh **Pixabay**; selalu cek hasil video sebelum diunggah ke media sosial.
