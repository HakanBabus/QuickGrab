<div align="center">

# ⚡ QuickGrab

### **Tek Kısayolla 1000+ Siteden Video & Ses İndiren Modern Windows Masaüstü Uygulaması**

Reklamlı indirme sitelerine, yavaş tarayıcı eklentilerine ve karmaşık terminal komutlarına veda edin.<br/>
Linki kopyalayın, **`Ctrl + Alt + D`** yapın ve saniyeler içinde indirin.

<p>
  <a href="https://github.com/HakanBabus/QuickGrab/actions/workflows/ci.yml">
    <img src="https://img.shields.io/github/actions/workflow/status/HakanBabus/QuickGrab/ci.yml?style=for-the-badge&label=CI" alt="CI" />
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Motor-yt--dlp%20%2B%20FFmpeg-EF4444?style=for-the-badge&logo=ffmpeg&logoColor=white" alt="yt-dlp + FFmpeg" />
  <img src="https://img.shields.io/badge/Lisans-MIT-22C55E?style=for-the-badge" alt="MIT License" />
</p>

[✨ Özellikler](#-özellikler) •
[🌐 Platformlar](#-desteklenen-platformlar) •
[🚀 Hızlı Kurulum](#-hızlı-kurulum) •
[⌨️ Kısayollar](#️-klavye-kısayolları) •
[🧩 Mimari](#-mimari-ve-çalışma-akışı) •
[❓ SSS](#-sıkça-sorulan-sorular)

</div>

---

## ✨ Özellikler

<table>
  <tr>
    <td width="50%">
      <h3>⚡ Anında Açılış & Akıcı Arayüz</h3>
      Pencere arka planda önceden hazırlanır (pre-warm) ve tüm bileşenler çizildikten sonra yumuşak fade-in ile ekrana gelir — bekleme veya takılma hissi yok.
    </td>
    <td width="50%">
      <h3>🎯 Global Kısayollar & Sistem Tepsisi</h3>
      Hangi uygulamada olursanız olun <code>Ctrl + Alt + D</code> veya <code>Alt + Shift + D</code> ile pencereyi anında çağırın. Arka planda sessizce çalışır.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>🎬 4K Video & 320k Ses Formatları</h3>
      <b>Video:</b> <code>MP4</code>, <code>MKV</code>, <code>WebM</code> (360p → 4K 2160p)<br/>
      <b>Ses:</b> <code>MP3 (320 kbps)</code>, <code>M4A</code>, <code>WAV</code>
    </td>
    <td width="50%">
      <h3>✂️ Kesit (Trim) & Altyazı & Playlist</h3>
      <code>00:15 - 01:30</code> aralığı vererek videonun sadece istediğiniz kısmını indirin; gömülü altyazı ve oynatma listesi (playlist) desteği dahil.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>📋 Toplu Kuyruk & İndirme Geçmişi</h3>
      Onlarca linki tek seferde sıraya ekleyin, geçmişteki indirmeleri tek tıkla Windows Gezgini'nde gösterin veya yeniden indirin.
    </td>
    <td width="50%">
      <h3>🍪 Tarayıcı Çerezi & Otomatik Pano</h3>
      Giriş gerektiren içerikler için Firefox, Edge, Chrome, Brave, Opera ve Vivaldi çerezlerini kullanın; dilerseniz kopyalanan linkleri otomatik yakalayın.
    </td>
  </tr>
</table>

---

## 🌐 Desteklenen Platformlar

QuickGrab aşağıdaki **20+ popüler platformu** renkli rozetlerle doğrudan tanır ve `yt-dlp` motoru sayesinde **1000'den fazla** diğer web sitesini otomatik olarak destekler:

<div align="center">

![YouTube](https://img.shields.io/badge/YouTube-FF0000?style=flat-square&logo=youtube&logoColor=white)
![Instagram](https://img.shields.io/badge/Instagram-E1306C?style=flat-square&logo=instagram&logoColor=white)
![TikTok](https://img.shields.io/badge/TikTok-000000?style=flat-square&logo=tiktok&logoColor=white)
![X](https://img.shields.io/badge/X%20%2F%20Twitter-111827?style=flat-square&logo=x&logoColor=white)
![Reddit](https://img.shields.io/badge/Reddit-FF4500?style=flat-square&logo=reddit&logoColor=white)
![Twitch](https://img.shields.io/badge/Twitch-9146FF?style=flat-square&logo=twitch&logoColor=white)
![Kick](https://img.shields.io/badge/Kick-22C55E?style=flat-square&logo=kick&logoColor=black)
![Facebook](https://img.shields.io/badge/Facebook-1877F2?style=flat-square&logo=facebook&logoColor=white)
![Threads](https://img.shields.io/badge/Threads-374151?style=flat-square&logo=threads&logoColor=white)
![Pinterest](https://img.shields.io/badge/Pinterest-E60023?style=flat-square&logo=pinterest&logoColor=white)
![Vimeo](https://img.shields.io/badge/Vimeo-1AB7EA?style=flat-square&logo=vimeo&logoColor=white)
![Dailymotion](https://img.shields.io/badge/Dailymotion-0066DC?style=flat-square&logo=dailymotion&logoColor=white)
![SoundCloud](https://img.shields.io/badge/SoundCloud-FF5500?style=flat-square&logo=soundcloud&logoColor=white)
![Bandcamp](https://img.shields.io/badge/Bandcamp-1DA0C3?style=flat-square&logo=bandcamp&logoColor=white)
![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=flat-square&logo=linkedin&logoColor=white)
![Snapchat](https://img.shields.io/badge/Snapchat-CA8A04?style=flat-square&logo=snapchat&logoColor=white)
![Bilibili](https://img.shields.io/badge/Bilibili-00A1D6?style=flat-square&logo=bilibili&logoColor=white)
![Loom](https://img.shields.io/badge/Loom-625DF5?style=flat-square&logo=loom&logoColor=white)
![Streamable](https://img.shields.io/badge/Streamable-0F90FA?style=flat-square)
![VK](https://img.shields.io/badge/VK-0077FF?style=flat-square&logo=vk&logoColor=white)

</div>

---

## 🚀 Hızlı Kurulum

### Gereksinimler

- **İşletim Sistemi:** Windows 10 / 11
- **Python:** 3.11 veya üzeri
- **FFmpeg:** Video/ses birleştirme, kesit alma ve MP3 dönüşümü için önerilir:
  ```powershell
  winget install Gyan.FFmpeg
  ```

### Kurulum Adımları

```powershell
# 1. Depoyu klonlayın
git clone https://github.com/HakanBabus/QuickGrab.git
cd QuickGrab

# 2. Sanal ortam oluşturun ve bağımlılıkları yükleyin
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. (Opsiyonel) Windows Başlangıç ve Başlat Menüsü kısayollarını ekleyin
powershell -ExecutionPolicy Bypass -File .\Install-Startup.ps1
```

> **Kısayolları kaldırmak için:** `powershell -ExecutionPolicy Bypass -File .\Install-Startup.ps1 -Uninstall`

### Çalıştırma

| Mod | Nasıl Başlatılır? |
| :--- | :--- |
| **Sessiz / Günlük Kullanım** | `Start-QuickGrab.vbs` dosyasına çift tıklayın veya Başlat Menüsü'nden **QuickGrab**'ı açın. |
| **Geliştirme / Terminal** | `.\.venv\Scripts\python.exe app.py` |
| **Birim Testleri** | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` |

---

## ⌨️ Klavye Kısayolları

| Kısayol | İşlev |
| :--- | :--- |
| `Ctrl + Alt + D` | QuickGrab penceresini her yerden aç / öne getir |
| `Alt + Shift + D` | Alternatif global açma kısayolu |
| `Enter` | Link alanında anında indirmeyi başlat |
| `Esc` | Boştayken pencereyi yumuşak biçimde gizle |

---

## 🧩 Mimari ve Çalışma Akışı

```mermaid
flowchart LR
    A["Global Kısayol / Tepsi / Pano"] --> B["app.py (Tek-Örnek Sunucu & Tepsi)"]
    B --> C["ui.py (Önceden Hazırlanan CTk Arayüzü)"]
    C --> D["downloader.py (yt-dlp + FFmpeg)"]
    C --> E["config.py (Atomik Ayar & Geçmiş)"]
    D --> F["İndirilen Medya + Windows Bildirimi"]
```

### Proje Yapısı

```text
QuickGrab/
├── app.py                     # Sistem tepsisi, global kısayollar, tek-örnek dinleyici, pre-warm
├── ui.py                      # 3 sekmeli modern karanlık tema arayüz (İndir • Kuyruk • Ayarlar)
├── downloader.py              # yt-dlp + FFmpeg indirme, kesit alma, önizleme ve güncelleme motoru
├── updater.py                 # GitHub Releases / Git üzerinden otomatik kendini güncelleme sistemi
├── config.py                  # Atomik ayar/geçmiş yönetimi ve 20+ platform algılama
├── Start-QuickGrab.vbs        # Konsol penceresi olmadan Windows başlatıcısı
├── Install-Startup.ps1        # Windows Başlangıç & Başlat Menüsü kısayol kurulum/kaldırma betiği
├── requirements.txt           # Python bağımlılıkları
├── tests/
│   └── test_core.py           # Birim testleri
├── .github/
│   ├── workflows/ci.yml       # Windows üzerinde otomatik test & sözdizimi doğrulama CI
│   └── ISSUE_TEMPLATE/        # Hata bildirimi ve özellik isteği şablonları
├── CHANGELOG.md               # Sürüm geçmişi
├── CONTRIBUTING.md            # Katkı rehberi
└── LICENSE                    # MIT Lisansı
```

---

## ❓ Sıkça Sorulan Sorular

<details>
<summary><b>Instagram, X veya yaş kısıtlamalı YouTube videoları inmiyor, ne yapmalıyım?</b></summary>

Arayüzdeki **Tarayıcı Çerezi** menüsünden oturumunuzun açık olduğu tarayıcıyı (`Firefox`, `Edge`, `Chrome`, `Brave`, `Opera`, `Vivaldi`) seçin ve `↻` butonuna basın. QuickGrab mevcut oturumunuzu kullanarak içeriği indirecektir.

</details>

<details>
<summary><b>"FFmpeg: Bulunamadı" uyarısı alıyorum</b></summary>

PowerShell üzerinden `winget install Gyan.FFmpeg` komutunu çalıştırın. QuickGrab hem sistem `PATH` değişkenini hem de WinGet paket klasörünü otomatik olarak tarar.

</details>

<details>
<summary><b>Bazı siteler artık çalışmıyor — yt-dlp nasıl güncellenir?</b></summary>

Sistem tepsisi simgesine sağ tıklayıp **yt-dlp Güncelle** seçeneğine veya uygulama içindeki **Ayarlar & Destek → yt-dlp Güncelle** butonuna tıklamanız yeterlidir.

</details>

---

## 🤝 Katkıda Bulunma

Katkılarınızı memnuniyetle karşılıyoruz! Hata bildirimleri, özellik önerileri ve Pull Request'ler için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına göz atabilirsiniz.

## 📄 Lisans

Bu proje [MIT Lisansı](LICENSE) altında lisanslanmıştır.
