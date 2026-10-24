# Test → Google Form

Düz metin olarak yapıştırdığın bir testi, **quiz modunda, cevap anahtarı ve puanlarıyla** birlikte Google Form'a çeviren yerel bir web uygulaması.

Formu kendi Google hesabında oluşturur, doldurma ve düzenleme linklerini verir. Kimlik bilgileri bilgisayarında kalır; test içeriği yalnızca formu oluşturmak için Google Forms'a gönderilir.

## Neler yapıyor?

- `1. Soru...` / `A) ...` / `Cevap: B` biçimindeki metni ayrıştırır.
- **Otomatik formatla** ile numarasız/dağınık metni standart biçime çevirir (satır içi seçenekler ve tek satıra sıkışmış metinler dahil).
- Soruları ve seçenekleri **düzenlenebilir kartlar** hâlinde önizler.
- Formu **quiz modunda** oluşturur: doğru cevap, puan, doğru/yanlış geri bildirimi.
- Birden fazla doğru cevabı otomatik olarak "onay kutuları" sorusuna çevirir (`Cevap: A, C`).
- İstersen formu "linke sahip olan herkes doldurabilir" olarak paylaşır.

## Hızlı başlangıç

En kolayı: **`baslat.bat`** dosyasına çift tıkla. İlk çalıştırmada gerekli paketleri kurar, sonra tarayıcıyı açar.

Elle çalıştırmak istersen:

```powershell
cd "C:\Users\Yusuf Topal\Desktop\former"

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python app.py
```

Tarayıcı `http://127.0.0.1:5000` adresinde açılır. Açılmazsa terminalde yazan adrese git. Python 3.10 veya üzeri gerekir.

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

## Kullanım

1. Test metnini sol panele yapıştır (veya **Örnek doldur**).
2. Metin dağınıksa **Otomatik formatla**'ya bas; uygulama satırları numaralandırıp standart biçime çevirir ve önizler.
3. Değilse doğrudan **Ayrıştır** (veya `Ctrl + Enter`).
4. Sağ tarafta soruları kontrol et:
   - Metinleri düzenle, doğru şıkkı işaretle, puanı değiştir.
   - Seçenek ekle/sil, soru ekle/sil, sıralamayı değiştir.
   - Form başlığını ve açıklamasını düzenle.
5. **Google Form Oluştur** → doldurma ve düzenleme linkleri hazır.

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
```

Kabul edilen yazımlar:

| Alan | Kabul edilen |
|---|---|
| Soru | `1.` · `1)` · `Soru 1:` · numarasız (sorular arasında boş satır) |
| Seçenek | `A)` · `B.` · `(C)` · `D -` |
| Cevap | `Cevap: B` · `Doğru Cevap: B` · çoklu: `Cevap: A, C` |
| Puan | `Puan: 10` · pozitif tam sayı (yoksa varsayılan puan) |
| Açıklama | `Açıklama: ...` · `Çözüm: ...` (opsiyonel, geri bildirim) |

- Şık harfleri büyük/küçük fark etmez.
- `**kalın**` ve markdown işaretleri temizlenir.
- İlk satır başlık sayılır; `Başlık:` / `Test:` / `Sınav:` ile de verilebilir.
- Sorular numarasız yapıştırılırsa aralarında **boş satır** bırakılmalıdır.
- Soru metni ve seçenek metni alt satıra taşabilir.
- Puanlar **tam sayı** olmalıdır; Google Forms ondalık puan kabul etmez.
- En fazla 200 soru desteklenir.

## NotebookLM ile soru üretme

NotebookLM çıktısı bazen tek satıra sıkışık, tablolu veya seçenekleri yan yana verebiliyor. Uygulamadaki **NotebookLM promptu** düğmesinden hazır promptu kopyalayıp NotebookLM'in özel talimat alanına (veya sohbetin başına) yapıştır.

Prompt; her seçeneğin ayrı satırda olmasını, `Cevap: B` / `Puan: 10` / `Açıklama: ...` alanlarının ayrı satırlara yazılmasını ve tablo/markdown kullanılmamasını ister. Böylece çıktı doğrudan uygulamaya yapıştırılabilir.

- Üst çubuk → **NotebookLM promptu** → **Promptu kopyala**
- Metin yine dağınık gelirse **Otomatik formatla** düğmesi toparlar.

## Sık karşılaşılanlar

| Belirti | Çözüm |
|---|---|
| "Google bu uygulamayı doğrulamadı" | Advanced → Go to ... (unsafe). Kendi projen olduğu için güvenli. |
| `access_denied` / "uygulama yapılandırılmamış" | OAuth consent screen'de kendi e-postanı **Test users**'a ekle; aynı hesapla giriş yap. |
| "API etkin değil" hatası | Forms API ve Drive API'yi etkinleştir, 1-2 dakika bekle. |
| Form oluştu ama link açılmıyor | Paylaşım otomatik yapılamamıştır. Formu Drive'dan "bağlantıya sahip olan herkes" olarak paylaş. Kurumsal (Workspace) hesaplarda dış paylaşım kapalı olabilir. Drive iznini onaylamadıysan da form oluşur, sadece otomatik paylaşım atlanır. |
| "Puan tam sayı olmalı" hatası | Google Forms API ondalık puan desteklemez; `Puan: 10` gibi tam sayı kullan. |
| "Bu bir Web uygulaması istemcisi" | Credentials'tan **Desktop app** tipinde yeni istemci oluştur. |
| Bağlantıyı sıfırlamak | Sağ üstteki **Google bağlı** rozetine tıkla veya `token.json` dosyasını sil. |
| `credentials.json` değiştirmek | `http://127.0.0.1:5000/?setup=1` adresini aç, yeni dosyayı yükle. |
| Port dolu | Uygulama otomatik boş port seçer; sabitlemek için `$env:PORT=5010; python app.py` |

## Güvenlik

- `credentials.json` ve `token.json` sadece bu klasörde tutulur, `.gitignore` ile hariç tutulur. **Commit etme.**
- İzin kapsamı: `forms.body` (form oluşturma/düzenleme) ve `drive.file` (yalnızca uygulamanın oluşturduğu dosyalar).
- Uygulama yalnızca `127.0.0.1` üzerinde dinler; başka bilgisayarlardan erişilemez.
- Google Cloud projesini kullanmadığın zamanlarda OAuth istemcisini silerek erişimi tamamen kapatabilirsin.

## Proje yapısı

```text
former/
├── app.py                 # Flask rotaları, yerel sunucu
├── parser.py              # metin → soru ayrıştırıcı + doğrulama
├── forms_client.py        # OAuth, Forms API, Drive paylaşımı
├── templates/index.html   # arayüz
├── templates/auth_result.html
├── static/app.js          # arayüz mantığı
├── static/style.css
├── ornek_test.txt         # örnek test
├── baslat.bat             # Windows başlatıcı (venv + bağımlılıklar)
├── tests/                 # ayrıştırıcı, API ve arayüz testleri
└── requirements.txt
```

## Testler

```powershell
python -m unittest discover -s tests -v
```
