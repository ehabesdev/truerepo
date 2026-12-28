<h1 align="center">TrueRepo</h1>

<p align="center">
  <b>Bulduğunuz GitHub projesi asıl proje mi?</b><br>
  TrueRepo benzer depoları bulur ve kanıtlarıyla gösterir.
</p>

<p align="center">
  <a href="https://github.com/ehabesdev/truerepo/actions/workflows/tests.yml"><img alt="Testler" src="https://github.com/ehabesdev/truerepo/actions/workflows/tests.yml/badge.svg"></a>
  <a href="pyproject.toml"><img alt="Python 3.10 veya üstü" src="https://img.shields.io/badge/python-3.10%2B-3776ab"></a>
  <a href="LICENSE"><img alt="MIT lisansı" src="https://img.shields.io/badge/lisans-MIT-2ea44f"></a>
  <a href="https://hits.sh/github.com/ehabesdev/truerepo/"><img alt="Bu sayfanın görüntülenme sayısı" src="https://hits.sh/github.com/ehabesdev/truerepo.svg?label=g%C3%B6r%C3%BCnt%C3%BClenme&amp;color=3776ab"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>Türkçe</b></p>

<p align="center">
  <img src="docs/check.tr.gif" width="820" alt="Terminalde bir proje için truerepo check komutu çalışıyor. TrueRepo aynı adı taşıyan bir depo buluyor: 480 yerine 3 kaynak dosyası var, kontrol edilen projeyle ortak dosyası veya geçmişi yok ve kendi indirme bağlantısını sunuyor.">
  <br>
  <sub>Kurgusal depolarla programın gerçek çıktısı. Bekleme süresi kısaltıldı.</sub>
</p>

Bir proje popüler olunca aynı adla başka depolar da açılır. Çoğu sıradan bir kopyadır ya da
yalnızca aynı adı taşır. Birkaçı ise neredeyse hiç kod içermez, ama kendi indirme bağlantısını
sunar. Bilinen yazılımların benzerleri
[zararlı yazılım yaymak](https://arcticwolf.com/resources/blog/fake-github-repositories-deliver-boryptgrab-lineage-infostealer/)
için de kullanıldı. TrueRepo bulguları yan yana koyar; böylece bir şey çalıştırmadan önce
depoları birbirinden ayırt edebilirsiniz.

TrueRepo Aralık 2026'nın sonunda, 26 Kasım'dan beri açılan ve en çok yıldız alan 100 projeyi
[kontrol etti](docs/accuracy.tr.md):

- 82 projeyi en az bir başka depo bütünüyle ya da kısmen kopyalamıştı; çatallar (fork)
  sayılmadı.
- 20 projenin böyle bir kopyası kendi indirme bağlantısını sunuyor, ama README'sinde ya da
  açıklamasında asıl projeyi kaynak olarak belirtmiyordu.
- 5 projenin aynı adı taşıyan, neredeyse boş ve kendi indirme bağlantısını sunan bir benzeri
  vardı.

## Hızlı başlangıç

Python 3.10 veya üstü ile git 2.34 veya üstü gerekir. Başka bir şey kurmanız gerekmez.

```sh
pip install git+https://github.com/ehabesdev/truerepo
truerepo check sahip/ad
```

Emin olmadığınız projenin adını yazın. Çıktı, o projenin kendi bilgileriyle başlar. Ona
benzeyen, ama daha eski ve daha çok yıldızlı projeler varsa en çok üçünün adı sonuçlardan önce
yazar: Asıl proje bunlardan biri olabilir.

Bir kontrol birkaç dakika, çok büyük veya çok kopyalanmış projelerde on dakikaya kadar sürer.
Bütün verileri JSON olarak almak için `--json` ekleyin. Programın çıktısı İngilizcedir.

`truerepo` komutu bulunamazsa `python -m truerepo` yazın. pip, Debian'da, Ubuntu'da veya
Homebrew ile `externally-managed-environment` hatası verirse yerine
[pipx](https://pipx.pypa.io/stable/) kullanın:
`pipx install git+https://github.com/ehabesdev/truerepo`.

TrueRepo, PyPI'de yayımlanmıyor. Orada bu adla bir paket görürseniz bizim değildir.

### Kod içinde arama

Bazı kopyaların adı, README'si ve geçmişi yenidir. TrueRepo bunların bir kısmını kodlarında
geçen sözcüklerden bulabilir; ancak GitHub, kod aramasına yalnızca oturum açmış kullanıcılar
için izin verir. Bunun için [bir erişim anahtarı (token)
oluşturun](https://github.com/settings/personal-access-tokens/new); anahtara hiçbir izin
vermeniz gerekmez. TrueRepo'yu başlatmadan önce anahtarı aynı terminalde tanımlayın. Linux ve
macOS'te:

```sh
export GITHUB_TOKEN=github_pat_...
```

PowerShell'de:

```powershell
$env:GITHUB_TOKEN = "github_pat_..."
```

TrueRepo, anahtarı yalnızca GitHub'ın API'sine gönderir. Anahtar yoksa bu aramayı atlar ve bunu
belirtir.

## Neleri karşılaştırır?

- **Dosyalar:** eski sürümler dâhil bire bir aynı içerikler ve eşleşen dosya adları
- **Geçmiş:** ortak commit'ler, en eski commit ve geçmişi farklı olan eski etiketler (tag)
- **README:** ortak metin, yeni indirme ve iletişim bağlantıları, kontrol ettiğiniz projeye
  verilen bağlantılar
- **Lisans dosyaları:** kontrol ettiğiniz projeyi veya telif hakkı sahibini belirtip
  belirtmedikleri
- **Açılış tarihi:** GitHub belirler, ama yalnızca bir ipucudur; projeler taşınır, eski depolar
  yeniden kullanılır

<p align="center">
  <img src="docs/copy.tr.gif" width="820" alt="Terminalde, kendi indirme bağlantısını sunan bir proje için truerepo check komutu çalışıyor. TrueRepo daha eski ve daha çok yıldızlı başka bir projenin adını veriyor. 470 dosya bire bir aynı ve commit tarihlerine göre dosyalar önce öteki projedeydi.">
  <br>
  <sub>Kurgusal bir örnek daha: Bu kez kontrol edilen proje kopya.</sub>
</p>

TrueRepo hiçbir deponun kodunu çalıştırmaz, hiçbir indirme bağlantısını açmaz ve yalnızca
GitHub'a bağlanır.

## Sonuç grupları

Her benzer depo aşağıdaki gruplardan yalnızca birine girer; en önemli grup en üsttedir.
Program bu grupları İngilizce ve daha uzun başlıklarla yazar, kontrol ettiğiniz projeye de
"the checked project" der.

| Grup | Anlamı |
|---|---|
| Az kaynak dosyası, kendi indirme bağlantısı | Adı aynı ve kendi indirme bağlantısı var, ama kaynak dosyası en çok beş |
| Kopya, yeni indirme bağlantısı | İndirme bağlantısı eklemiş, ama kontrol ettiğiniz projeye bağlantı eklememiş |
| Kaynağını belirten kopya, yeni indirme bağlantısı | İndirme bağlantısı eklemiş ve kontrol ettiğiniz projeyi belirtmiş |
| Hangisi asıl, belli değil | Ortak içeriği var, ama daha eski veya daha çok yıldızlı; kopya olan, kontrol ettiğiniz proje olabilir |
| Kopya | Dosyaları, geçmişi veya README metni ortak; kendine ait bir indirme bağlantısı bulunamadı |
| Karar verilemedi | Bulgular çelişkiliydi veya okunamadı; program nedenini yazar |
| Ortak dosya az veya yok | Adı veya konusu benziyor; yine de çok değiştirilmiş bir kopya olabilir |

Bazı sonuçlar kontrol ettiğiniz projeden değil, daha eski bir projeden gelmiş olabilir. TrueRepo
bunları işaretler ve kendi gruplarının sonunda gösterir. İki durum vardır:

- Ortak commit'lerin hepsi, kontrol ettiğiniz projeden daha eski ve daha çok yıldızlı başka bir
  sonuçta da bulunur. Böyle birden çok sonuç varsa projeyle en çok ortak commit'i olan esas
  alınır.
- Ortak commit yoktur, ama bire bir aynı dosyaların hepsi, kontrol ettiğiniz projeden daha eski
  başka bir sonuçta da bulunur ve commit tarihlerine göre bu dosyaların çoğu projeden önce
  oradaydı.

"Hangisi asıl, belli değil" grubundaki bir sonuç asıl projenin kendisi olabilir. Bu yüzden ancak
öteki sonucun yıldızı ondan çoksa işaretlenir.

Bu sonuçlar suçlama değildir. Lisanslar kopyalamaya çoğu zaman izin verir; çatallar (fork),
uyarlamalar ve ad benzerlikleri olağandır. Karar vermeden önce kanıtlara bakın. Bir depo
zararlı görünüyorsa sunduğu dosyayı çalıştırmayın ve depoyu
[GitHub'a bildirin](https://docs.github.com/en/communities/maintaining-your-safety-on-github/reporting-abuse-or-spam).

## Toplu tarama

```sh
truerepo scan --since 2026-11-26 --limit 100 --out data
```

Bu komut, o günden beri açılan ve en çok yıldız alan 100 projeyi kontrol eder; sonuçları
`report.md` ve `report.json` dosyalarına yazar. Farklı projelerin benzerleri aynı iletişim
bağlantısını, README metnini veya commit başlıklarını paylaşıyorsa bunu da gösterir. 26 Aralık
taramasında neredeyse boş beş benzerin birbiriyle ilgisi böyle ortaya çıktı: Her biri başka bir
projeye benziyor, ama beşinde de aynı 11 commit başlığı var; yalnızca başlıklarda geçen proje adı
değişiyor. Dördünün README'sinde ortak satırlar da var ve dördü de aynı Telegram adresini veriyor.

<p align="center">
  <img src="docs/scan.tr.gif" width="820" alt="TrueRepo dört projeyi tarayıp bir rapor yazıyor. Rapordaki tablo her gruptaki depoları sayıyor. Altında, üç ayrı projenin neredeyse boş üç benzerinin kendi indirme bağlantısını sunduğu ve aynı iletişim adresini verdiği görülüyor.">
  <br>
  <sub>Dört projelik kurgusal bir tarama. Bekleme süresi kısaltıldı.</sub>
</p>

100 projeyi kontrol etmek üç dört saat sürer. İstediğiniz zaman durdurabilirsiniz: Aynı komut
kaldığı yerden devam eder. Tarama bittikten sonra aynı komut yalnızca raporda "Not fully read"
diye yazan depoları yeniden okur; yeni bir tarama için başka bir `--out` klasörü seçin. Taramayı
anahtarsız yaptıysanız anahtarı tanımlayıp aynı komutu yeniden çalıştırın: Kod araması sonuçlara
eklenir.

`GITHUB_TOKEN` tanımlıysa GitHub dakikada on yerine otuz aramaya izin verir; kod aramasında ise
sınır yine ondur.

## Sınırları ve doğruluğu

- TrueRepo bir aramada en çok 300 sonuç okur, GitHub araması da her şeyi getirmez. Sonuç
  çıkmaması, benzer depo olmadığını kanıtlamaz.
- TrueRepo adayları beş yoldan bulur: ada göre, açıklama ve README'deki cümlelere göre,
  projeyle ortak commit'lere göre, erişim anahtarı varsa kodda geçen sözcüklere göre ve az
  bilinen bir projede README'deki bağlantılara göre. Bunların hiçbirini taşımayan bir kopya
  gözden kaçar; böyle bir kopyanın adını yazarsanız asıl proje de bulunamaz.
- Daha eski ve daha çok yıldızlı bir proje her zaman asıl proje değildir. Kontrol ettiğiniz
  projenin içindeki bir kitaplık, projeden dosya almış bir koleksiyon ya da aynı şablonla
  başlatılmış başka bir proje de olabilir. Bire bir aynı dosyaların sayısı ve tarihler size daha
  çok şey söyler.
- Kodu çok değiştirilmiş kopyalar çoğu zaman kopya olarak tanınmaz.
- Yalnızca sözle belirtilen kaynak tanınmaz. README'sinde bağlantı ya da `sahip/ad` olmadan
  "X'in çatalı" yazan bir depo, X'e bağlantı vermemiş sayılır.
- Neredeyse boş bir benzer, ancak kontrol ettiğiniz projenin en az 50 kaynak dosyası varsa ve bu
  sayı benzerdekinin 20 katını aşıyorsa kendi grubunda gösterilir. Öteki durumlarda `--json`
  çıktısına bakın.
- TrueRepo indirme bağlantılarını açmadığı için oradaki dosyaların güvenli olup olmadığını
  söyleyemez.
- GitHub'ın çatal (fork) olarak işaretlediği depolar sonuçlarda yer almaz; nereden geldiklerini
  GitHub zaten gösterir.
- VS Code gibi bazı projelerin geçmişi, tamamı okunamayacak kadar uzundur. Bunların yalnızca en
  son sürümü ile GitHub'dan alınabilen eski README'leri karşılaştırılır; commit'leri aranmaz.
  Adını yazdığınız proje böyleyse `truerepo check` bunu sonuçların altına yazar.
- Yavaş bir bağlantıda aynısı her depoda olabilir, çünkü TrueRepo takılan ya da üç dakikada
  bitmeyen bir indirmeyi durdurur. Böyle bir depoyu "Not fully read" diye bildirir ve bir sonraki
  çalıştırmada yeniden okur.
- macOS'te git'in bellek kullanımı sınırlanamadığı için uzun geçmişler yalnızca kısmen okunur.

Ne kadar doğru sonuç veriyor? Sayılar, yöntem ve zayıf yanlar için
[151 depo çiftiyle yapılan teste](docs/accuracy.tr.md) bakın.

## Katkı

TrueRepo benzer bir depoyu kaçırdı mı ya da yanlış bir sonuç mu verdi? Komutu, depoyu ve ne
beklediğinizi yazarak bir issue açın. Lütfen yalnızca gördüklerinizi anlatın, kimseyi
suçlamayın.

Testleri çalıştırmak için:

```sh
git clone https://github.com/ehabesdev/truerepo
cd truerepo
pip install -e .
python -m unittest discover -s tests -t .
```

## Lisans

[MIT](LICENSE)
