# Test → Google Form

Düz metin olarak yapıştırdığın (ya da Word'den açtığın) bir testi, **quiz modunda, cevap anahtarı ve puanlarıyla** birlikte Google Form'a çeviren uygulama.

Üç şekilde kullanılabilir:

| Sürüm | Nasıl açılır | Kime uygun |
|---|---|---|
| **Windows uygulaması** | `dist\Former.exe` (tek dosya, Python gerekmez) | Bilgisayarda kullanmak isteyen herkes |
| **Yerel web uygulaması** | `baslat.bat` → tarayıcı | Geliştirme ve Python kurulu bilgisayarlar |
| **Mobil (Apps Script)** | Google hesabında yayınlanan web adresi | Telefon/tablet; Google Cloud kurulumu gerekmez |

Formu kendi Google hesabında oluşturur, doldurma ve düzenleme linklerini verir. Kimlik bilgileri bilgisayarında kalır; test içeriği yalnızca formu oluşturmak için Google Forms'a gönderilir.

## Neler yapıyor?

- `1. Soru...` / `A) ...` / `Cevap: B` biçimindeki metni ayrıştırır.
- **Otomatik formatla** ile numarasız/dağınık metni standart biçime çevirir (satır içi seçenekler ve tek satıra sıkışmış metinler dahil).
- Soruları ve seçenekleri **düzenlenebilir kartlar** hâlinde önizler.
- Formu **quiz modunda** oluşturur: doğru cevap, puan, doğru/yanlış geri bildirimi.
- Birden fazla doğru cevabı otomatik olarak "onay kutuları" sorusuna çevirir (`Cevap: A, C`).
- **Kısa cevaplı** (`Cevap: Ankara | ankara`) ve **Doğru/Yanlış** (`Cevap: Doğru`) soruları destekler.
- **Word (.docx)** ve .txt dosyasından içe aktarır (otomatik numaralandırma dahil; görseller aktarılmaz).
- Formu açıkça **yayınlar** ve istersen "linke sahip olan herkes doldurabilir" olarak paylaşır.
- İstersen **şıkları her öğrenciye karışık sırayla** gösterir.
- **Formlarım**: oluşturduğun formları listeler; öğrenci yanıtlarını ve puanları **Excel (CSV)** olarak indirir.
- Yazdığın metin ve düzenlemeler **taslak** olarak saklanır; uygulama kapansa da kaybolmaz.
- İsteğe bağlı: çok dağınık metni **yapay zekâ (Claude) ile düzenleme**. Yalnızca kendi Anthropic API anahtarını girersen açılır.

## Hızlı başlangıç

En kolayı: **`baslat.bat`** dosyasına çift tıkla. İlk çalıştırmada gerekli paketleri kurar, sonra tarayıcıyı açar.

Elle çalıştırmak istersen:

```powershell
cd "C:\Users\Yusuf Topal\Desktop\masaya\former"

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python app.py
```

Tarayıcı `http://127.0.0.1:5000` adresinde açılır. Açılmazsa terminalde yazan adrese git. Python 3.10 veya üzeri gerekir.

### Verilerin yeri

`credentials.json`, `token.json`, form geçmişi ve ayarlar **`%APPDATA%\Former`** klasöründe tutulur (exe ve yerel sürüm aynı klasörü kullanır). Proje klasöründe eski `credentials.json`/`token.json` varsa `baslat.bat` / `python app.py` ilk açılışta oraya **kopyalar** (exe bunu yapmaz; exe'den önce `baslat.bat`'ı bir kez çalıştır ya da JSON'u exe'de yeniden yükle). Farklı bir klasör için `FORMER_DATA_DIR` ortam değişkenini ayarlayabilirsin.

> PowerShell betik çalıştırmayı engelliyorsa: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` ve `.\.venv\Scripts\python.exe app.py` komutlarını kullanabilirsin.

## Google kurulumu (bir kez)

Uygulama, senin adına form oluşturmak için OAuth istemcisi ister. Kurulum yaklaşık 5 dakika sürer:

1. **Proje oluştur** — [console.cloud.google.com/projectcreate](https://console.cloud.google.com/projectcreate)
2. **API'leri etkinleştir**
   - [Google Forms API](https://console.cloud.google.com/apis/library/forms.googleapis.com)
   - [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com) (paylaşım ayarı için)
3. **OAuth consent screen** — [buradan](https://console.cloud.google.com/apis/credentials/consent) doldur:
   - User type: **External**
   - Uygulama adı + destek e-postası yeterli.
   - **Test users** kısmına kendi Google e-postanı ekle.
4. **OAuth istemcisi** — [Credentials](https://console.cloud.google.com/apis/credentials) → *Create credentials* → *OAuth client ID* → **Desktop app** → oluştur → **JSON indir**.
5. Uygulamada sağ üstteki **Kurulumu başlat** → JSON dosyasını yükle → **Google'a bağlan** → tarayıcıda izin ver.

İlk bağlantıda "Google bu uygulamayı doğrulamadı" uyarısı çıkabilir: **Advanced → Go to ... (unsafe)** ile devam et. Uygulama senin kendi projen olduğu için bu normaldir.

### Not: 7 günlük oturum

OAuth consent screen "Testing" modundayken yenileme token'ı **7 günde bir** geçersiz olur. Bu durumda uygulama "Google hesabı bağlı değil" der; sağ üstteki rozete tıklayıp **bağlantıyı yenilemen** yeterli. Uygulamayı "Production" moduna alırsan bu süre uzar (kişisel kullanımda gerekmez).

## Windows uygulaması (Former.exe)

Derlemek için `build_exe.bat` dosyasına çift tıkla. Gerekli paketleri kurar, `dist\Former.exe` dosyasını üretir ve exe'nin içini kendi kendine dener (`--selftest`). Exe, uygulamayı kendi penceresinde açar (Windows'taki Edge WebView2 ile; Windows 10/11'de hazır gelir).

**Exe'yi başkalarına vermek:** Normalde exe'yi açan kişi de yukarıdaki Google kurulumunu yapıp kendi JSON dosyasını yükler. Bunu atlamak için kendi OAuth istemcini exe'ye gömebilirsin:

```powershell
build_exe.bat --gomulu-istemci "C:\yol\credentials.json"
```

Bu durumda exe'yi açan kişi doğrudan **Google'a bağlan** der. Bilmen gerekenler:

- Google, masaüstü istemcilerinin anahtarını gizli saymaz; yine de exe'yi yalnızca güvendiğin kişilere ver.
- Cloud projen **Testing** modundaysa her kişiyi *Test users* listesine eklemen gerekir ve oturum 7 günde bir düşer.
- **Production** moduna alırsan `forms.body` hassas izin sayıldığı için kullanıcılar "doğrulanmamış uygulama" uyarısı görür; Google doğrulaması yapılmadan en fazla 100 kullanıcıya açılabilir.
- Exe imzasız olduğu için Windows SmartScreen "bilinmeyen yayıncı" uyarısı gösterebilir: **Ek bilgi → Yine de çalıştır**.

## Mobil sürüm (Google Apps Script)

`mobil/dist` klasörü, telefonda da çalışan bir Google Apps Script web uygulamasıdır. Kendi Google hesabında çalışır; **Google Cloud kurulumu ve JSON dosyası gerekmez**.

Yayınlama (bir kez, bilgisayardan):

1. [script.google.com](https://script.google.com) → **Yeni proje**.
2. Sol menüden **Proje ayarları** → "appsscript.json manifest dosyasını düzenleyicide göster"i aç.
3. `mobil/dist` içindeki dosyaları aynı adlarla oluştur ve içeriklerini yapıştır: `Code.gs` (← `Code.js`), `Parser.gs` (← `Parser.js`), `Index.html`, `appsscript.json`.
4. **Dağıt → Yeni dağıtım → Web uygulaması**. "Erişimi olan kullanıcı" olarak çalışır; formlar açan kişinin Drive'ında oluşur.
5. Verilen web adresini telefonda aç (istersen tarayıcı menüsünden **Ana ekrana ekle**). İlk açılışta Google izin ekranı çıkar.

Başka öğretmenlerin de kullanması için en sorunsuz yol: her öğretmen bu adımları **kendi hesabında** yapsın (kendi kopyası). Senin dağıtımının adresini başkalarıyla paylaşırsan, onlar "Google bu uygulamayı doğrulamadı" ekranını görür ve Google'ın doğrulanmamış uygulamalar için koyduğu kullanıcı sınırı uygulanabilir.

`clasp` kullanıyorsan: `mobil/dist` içinde `clasp create --type webapp --rootDir .` ardından `clasp push` ve `clasp deploy`.

Mobil sürümün farkları (Google'ın FormApp sınırları):

- Kısa cevaplı sorulara **otomatik doğru cevap tanımlanamaz**; puanları formun Yanıtlar sekmesinden elle verirsin (uygulama bunu uyarır).
- Şık sırası karıştırılamaz; seçenek işaretliyse **soruların sırası** karıştırılır.
- Sonuçlar Excel yerine forma bağlanan bir **Google E-Tablosu**'nda toplanır.
- Word içe aktarma yoktur (yalnızca .txt); yapay zekâ düzenleme yoktur.
- Formlarım listesi son 30 formu tutar.

Kaynakları (arayüz, `mobil/*.js`) değiştirdikten sonra `node mobil/build.mjs` ile `mobil/dist`'i yeniden üret.

## Kullanım

1. Test metnini sol panele yapıştır, **Dosya aç** ile Word/.txt dosyası seç ya da dosyayı metin alanına sürükle (veya **Örnek doldur**).
2. Metin dağınıksa **Otomatik formatla**'ya bas; uygulama satırları numaralandırıp standart biçime çevirir ve önizler.
3. Değilse doğrudan **Ayrıştır** (veya `Ctrl + Enter`).
4. Sağ tarafta soruları kontrol et:
   - Metinleri düzenle, doğru şıkkı işaretle, puanı değiştir.
   - Seçenek ekle/sil, soru ekle/sil, sıralamayı değiştir.
   - Form başlığını ve açıklamasını düzenle.
5. **Google Form Oluştur** → doldurma ve düzenleme linkleri hazır.
6. Öğrenciler doldurduktan sonra **Formlarım → Sonuçlar (Excel)**. İlk seferde Google, yanıtları okuma izni için bir kez daha onay ister.

Soru silersen ekranın altındaki **Geri al** ile geri getirebilirsin. **Temizle** metni ve soruları siler.

## Metin formatı

```text
Başlık: 6. Sınıf Matematik Testi
Açıklama: 1. dönem tekrar testi

1. 12 x 8 işleminin sonucu kaçtır?
A) 86
B) 96
C) 104
D) 108
Cevap: B
Puan: 10
Açıklama: 12 x 8 = 96

2. Aşağıdakilerden hangileri noktalama işaretidir?
A) Virgül
B) Kitap
C) Nokta
D) Kalem
Cevap: A, C

3. Türkiye'nin başkenti neresidir?
Cevap: Ankara | ankara

4. Su 100 °C'de kaynar.
Cevap: Doğru
```

Kabul edilen yazımlar:

| Alan | Kabul edilen |
|---|---|
| Soru | `1.` · `1)` · `Soru 1:` · numarasız (sorular arasında boş satır) |
| Seçenek | `A)` · `B.` · `(C)` · `D -` |
| Cevap | `Cevap: B` · `Doğru Cevap: B` · çoklu: `Cevap: A, C` / `A ve C` / `A) Bir, C) Üç` |
| Kısa cevap | şıksız soru + `Cevap: Ankara` · birden fazla kabul: `Cevap: Ankara \| ankara` |
| Doğru/Yanlış | şıksız soru + `Cevap: Doğru` / `Cevap: Yanlış` |
| Puan | `Puan: 10` · pozitif tam sayı (yoksa varsayılan puan) |
| Açıklama | `Açıklama: ...` · `Çözüm: ...` (opsiyonel, geri bildirim) |

- Şık harfleri büyük/küçük fark etmez.
- `**kalın**` ve markdown işaretleri temizlenir.
- İlk satır başlık sayılır; `Başlık:` / `Test:` / `Sınav:` ile de verilebilir.
- Sorular numarasız yapıştırılırsa aralarında **boş satır** bırakılmalıdır.
- Soru metni ve seçenek metni alt satıra taşabilir.
- Puanlar **tam sayı** olmalıdır; Google Forms ondalık puan kabul etmez.
- Cevap satırında yalnızca baştaki şık listesi okunur: `Cevap: B, çünkü ağaç` → yalnızca **B**.
- Şıksız bir soruda cevap tek bir harfse (`Cevap: B`) şıklar okunamamış sayılır ve hata verilir.
- Kısa cevaplarda Google büyük/küçük harfi ayırt eder; farklı yazımları `|` ile ekle.
- En fazla 200 soru desteklenir.

## NotebookLM ile soru üretme

NotebookLM çıktısı bazen tek satıra sıkışık, tablolu veya seçenekleri yan yana verebiliyor. Uygulamadaki **NotebookLM promptu** düğmesinden hazır promptu kopyalayıp NotebookLM'in özel talimat alanına (veya sohbetin başına) yapıştır.

Prompt; her seçeneğin ayrı satırda olmasını, `Cevap: B` / `Puan: 10` / `Açıklama: ...` alanlarının ayrı satırlara yazılmasını ve tablo/markdown kullanılmamasını ister. Böylece çıktı doğrudan uygulamaya yapıştırılabilir.

- Üst çubuk → **NotebookLM promptu** → **Promptu kopyala**
- Metin yine dağınık gelirse **Otomatik formatla** düğmesi toparlar.

## Yapay zekâ ile düzenleme (isteğe bağlı)

**Ayarlar**'a bir [Anthropic API anahtarı](https://console.anthropic.com/settings/keys) girersen, **Yapay zekâ ile düzenle** düğmesi görünür ve ayrıştırılamayan metinlerde önerilir. Metin Claude'a (model: `claude-opus-5-5`) gönderilir, standart biçime çevrilir ve yine uygulamanın ayrıştırıcısından geçer; model cevap uydurmaz, cevabı olmayan soru hata olarak gösterilir. Anahtar yalnızca `%APPDATA%\Former\ayarlar.json` içinde saklanır; kullanım ücreti Anthropic hesabına yansır. Anahtar yerine `ANTHROPIC_API_KEY` ortam değişkeni de kullanılabilir.

## Sık karşılaşılanlar

| Belirti | Çözüm |
|---|---|
| "Google bu uygulamayı doğrulamadı" | Advanced → Go to ... (unsafe). Kendi projen olduğu için güvenli. |
| `access_denied` / "uygulama yapılandırılmamış" | OAuth consent screen'de kendi e-postanı **Test users**'a ekle; aynı hesapla giriş yap. |
| "API etkin değil" hatası | Forms API ve Drive API'yi etkinleştir, 1-2 dakika bekle. |
| Form oluştu ama link açılmıyor | Paylaşım otomatik yapılamamıştır. Formu Drive'dan "bağlantıya sahip olan herkes" olarak paylaş. Kurumsal (Workspace) hesaplarda dış paylaşım kapalı olabilir. Drive iznini onaylamadıysan da form oluşur, sadece otomatik paylaşım atlanır. |
| "Puan tam sayı olmalı" hatası | Google Forms API ondalık puan desteklemez; `Puan: 10` gibi tam sayı kullan. |
| "Bu bir Web uygulaması istemcisi" | Credentials'tan **Desktop app** tipinde yeni istemci oluştur. |
| Bağlantıyı sıfırlamak | Sağ üstteki **Google bağlı** rozetine tıkla veya `%APPDATA%\Former\token.json` dosyasını sil. |
| `credentials.json` değiştirmek | `http://127.0.0.1:5000/?setup=1` adresini aç, yeni dosyayı yükle. |
| Port dolu | Uygulama otomatik boş port seçer; sabitlemek için `$env:PORT=5010; python app.py` (exe için `FORMER_PORT`). |
| "Sonuçlar" ek izin istiyor | Yanıtları okumak için `forms.responses.readonly` izni gerekir; bir kez onaylaman yeterli. |
| Yayınlanmamış form uyarısı | Formu açıp sağ üstteki **Yayınla** düğmesine bas. |
| Exe açılmıyor | `Former.exe --selftest sonuc.txt` ile eksik parçayı gör; WebView2 yoksa Microsoft'tan "WebView2 Runtime" kur. |

## Güvenlik

- `credentials.json` ve `token.json` `%APPDATA%\Former` içinde tutulur; proje klasöründeki kopyalar `.gitignore` ile hariç tutulur. **Commit etme.**
- İzin kapsamı: `forms.body` (form oluşturma/düzenleme), `drive.file` (yalnızca uygulamanın oluşturduğu dosyalar) ve yalnızca sonuçları indirirken `forms.responses.readonly`.
- İndirilen CSV'de `=`, `+`, `-`, `@` ile başlayan hücreler Excel formülü olarak çalışmasın diye başına `'` eklenir.
- Uygulama yalnızca `127.0.0.1` üzerinde dinler; başka bilgisayarlardan erişilemez.
- Google Cloud projesini kullanmadığın zamanlarda OAuth istemcisini silerek erişimi tamamen kapatabilirsin.

## Proje yapısı

```text
former/
├── app.py                 # Flask rotaları, yerel sunucu
├── parser.py              # metin → soru ayrıştırıcı + doğrulama
├── forms_client.py        # OAuth, Forms API, yayınlama, sonuçları CSV'ye aktarma
├── importer.py            # Word (.docx) / .txt içe aktarma (ek bağımlılık yok)
├── storage.py             # %APPDATA%\Former: geçmiş, ayarlar, kimlik dosyaları
├── ai_format.py           # isteğe bağlı Claude ile düzenleme
├── masaustu.py            # Windows penceresi (pywebview) + --selftest
├── build_exe.py / .bat    # Former.exe derleme (PyInstaller)
├── templates/index.html   # arayüz (masaüstü ve mobil ortak)
├── static/app.js          # arayüz mantığı
├── static/style.css
├── mobil/                 # Apps Script sürümü: Code.js, parser.js, shim.js, build.mjs, dist/
├── ornek_test.txt         # örnek test
├── baslat.bat             # Windows başlatıcı (venv + bağımlılıklar)
├── tests/                 # Python testleri + fixtures/parser_cases.json (Python/JS ortak)
├── requirements.txt
└── requirements-desktop.txt
```

## Testler

```powershell
python -m unittest discover -s tests -v
node --test mobil/parser.test.mjs mobil/build.test.mjs
```

`parser.py`'yi değiştirirsen ortak vakaları yeniden üret ve JS sürümünü sına:

```powershell
python tests/fixtures/make_parser_cases.py
node --test mobil/parser.test.mjs
```
