# Değişiklik Günlüğü (Changelog)

Bu projedeki tüm önemli değişiklikler bu dosyada belgelenir.

## [1.2.1] - 2026-12-04

### İyileştirmeler
- Pencere başlığı, üst başlık rozeti, Ayarlar sekmesi ve sistem tepsisi ipucunda güncel uygulama sürümü (`v1.2.1`) belirgin biçimde gösterilir.

## [1.2.0] - 2026-12-04

### Yeni Özellikler & İyileştirmeler
- **Kendini Güncelleme (Self-Updater):** `updater.py` ile GitHub Releases ve Git `main` dalı üzerinden otomatik güncelleme kontrolü, tek tıkla güncelleme ve otomatik yeniden başlatma eklendi.
- **Yeni Modern Arayüz & İkon:** Gece siyahı (Midnight Obsidian) tema, özel pill navigasyon barı ve 512×512 supersampling ile üretilmiş yeni indigo–camgöbeği indirme ikonu eklendi.
- **Windows Görev Çubuğu & Bildirim Düzeltmesi:** Python simgesi sorunu ve bildirim gönderici adı (`QuickGrab`) düzeltildi.
- **Thread-Safe Video Bilgisi Alma:** `StringVar.trace_add` + `queue.Queue` tabanlı callback dağıtıcısı ve `socket_timeout` ile bilgi alma takılmaları giderildi.
- **Kapsamlı Test Paketi:** `test_core.py`, `test_downloader.py`, `test_app_and_ui.py` ve `test_updater.py` test dosyaları eklendi.

## [1.1.0] - 2026-12-04

### İyileştirmeler
- **Anında & Akıcı Pencere Açılışı:** Pencere arka planda önceden hazırlanır (pre-warm) ve tüm CustomTkinter bileşenleri görünmez katmanda çizildikten sonra yumuşak fade-in ile açılır; elementlerin tek tek yüklenme/takılma hissi tamamen giderildi.
- **Daha Hızlı Video Önizleme:** Küçük resim (thumbnail) indirmesi video başlığı ve kalite bilgisinden ayrıldı; **İndir** butonu artık çok daha hızlı aktif olur.
- **Tembel Yükleme & Önbellekleme:** FFmpeg tespiti önbelleğe alındı ve arka planda çalıştırıldı; indirme geçmişi yalnızca ilgili sekme açıldığında yüklenir.
- **Klavye Kısayolu:** Boştayken `Esc` tuşuyla pencereyi yumuşak biçimde gizleme desteği eklendi.
- **Daha Güvenli Depolama & Loglama:** `config.json` ve `history.json` için atomik yazma, `quickgrab.log` için boyut sınırlı döndürme (`RotatingFileHandler`) eklendi.
- **Başlatıcı & Kurulum Betikleri:** `Start-QuickGrab.vbs` için eksik `.venv` kontrolü ve `Install-Startup.ps1` için `-Uninstall` parametresi eklendi.
- **GitHub Hazırlığı:** GitHub Actions CI, issue şablonları, `CONTRIBUTING.md` ve yenilenmiş `README.md` eklendi.

## [1.0.0]

### İlk Sürüm
- Global kısayollar (`Ctrl+Alt+D` / `Alt+Shift+D`), sistem tepsisi ve tek-örnek (single-instance) mimarisi.
- YouTube, Instagram, TikTok, X, Reddit, Twitch, Kick ve `yt-dlp` destekli 1000+ site desteği.
- Video (`MP4`, `MKV`, `WebM`) ve ses (`MP3`, `M4A`, `WAV`) formatları, kesit (trim) indirme, altyazı, playlist, toplu kuyruk, geçmiş ve tarayıcı çerezi desteği.
