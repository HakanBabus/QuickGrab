# Değişiklik Günlüğü (Changelog)

Bu projedeki tüm önemli değişiklikler bu dosyada belgelenir.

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
