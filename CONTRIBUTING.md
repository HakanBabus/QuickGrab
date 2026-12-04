# QuickGrab'a Katkıda Bulunma

QuickGrab'ı geliştirmeye katkıda bulunduğunuz için teşekkürler!

## Geliştirme Ortamı Kurulumu

```powershell
git clone https://github.com/HakanBabus/QuickGrab.git
cd QuickGrab
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Testleri Çalıştırma

Her değişiklikten önce mevcut birim testlerinin geçtiğinden emin olun:

```powershell
.\.venv\Scripts\python.exe -m compileall -q app.py config.py downloader.py ui.py tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Pull Request Kuralları

- Değişiklikleri küçük, odaklı ve anlaşılır tutun.
- Yeni bir yardımcı fonksiyon veya davranış ekliyorsanız `tests/test_core.py` içine birim testi ekleyin.
- `config.json`, `history.json` veya `quickgrab.log` gibi yerel dosyaları commit'lemeyin (`.gitignore` bunları zaten hariç tutar).
- UI değişikliklerinde açılış/kapanış akıcılığına ve karanlık tema tutarlılığına dikkat edin.
