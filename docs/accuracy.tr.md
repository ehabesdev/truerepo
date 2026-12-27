# TrueRepo ne kadar doğru sonuç veriyor?

[English](accuracy.md)

Yapay zekâ ajanları, 100 projelik bir taramadan 151 çifti değerlendirdi. TrueRepo'nun
listelediği sonuçların yaklaşık %90'ı doğruydu (%95 güven aralığı: %77 ile %95). Zayıf yanı,
kodu çok değiştirilmiş kopyalar: TrueRepo bunları çoğu zaman kaçırıyor.

Testten sonra TrueRepo'ya iki arama daha eklendi. Aynı 100 proje için [commit'lere göre
arama](#commitlere-göre-arama) 318, [koda göre arama](#koda-göre-arama) 399 sonuç daha getirdi.
TrueRepo bu 399 sonucun 175'ini işaretliyor, çünkü dosyaları daha eski bir projeden gelmiş
olabilir. Yeni sonuçlardan örnekler de değerlendirildi. Testtekinden kötü çıkan tek grup "Kopya,
yeni indirme bağlantısı" oldu: Orada değerlendirilen 43 sonucun 26'sı doğruydu. Öteki 17'si
projeyi, sahibini ya da yazarını anıyor, ama TrueRepo'nun kaynak belirtme saymadığı bir biçimde.

## Test

TrueRepo, 26 Kasım 2026'dan beri açılan projelerden en çok yıldız alan 100'ünü 26 Aralık
2026'da kontrol etti. Aramalar 4.584 aday getirdi, TrueRepo bunların 832'sini benzer diye
listeledi.

Ardından bir proje ile bir adaydan oluşan 151 çift değerlendirildi:

- ilk üç grubun bütün sonuçları ve TrueRepo'nun karar veremediği bütün sonuçlar
- öteki gruplardan ve TrueRepo'nun listelemediği adaylardan rastgele örnekler

Çiftleri insanlar değil, yapay zekâ ajanları değerlendirdi: Claude Opus 5.6, kısmen Claude Opus
4.8. TrueRepo'nun kendisi sabit kurallarla çalışır, yapay zekâ kullanmaz. Her çiftte iki ajan,
TrueRepo'nun ne dediğini bilmeden iki depoyu da okudu. Farklı sonuca vardıkları veya emin
olamadıkları 17 çiftte üçüncü bir ajan karar verdi. Ajanlar için kopya, projeyle ortak
commit'leri, aynı kalmış veya düzenlenmiş on kadar dosyası ya da birkaç ortak README cümlesi
olan depoydu. Bu, TrueRepo'nun kendi kopya anlayışına yakındır.

TrueRepo'nun kuralları ilk cevap okunmadan önce kesinleşti ve sonra değiştirilmedi.

## Sonuç

| Grup | Toplam | Değerlendirilen | Yeni | Doğru |
|---|---:|---:|---:|---:|
| Az kaynak dosyası, kendi indirme bağlantısı | 5 | 5 | 0 | 5 |
| Kopya, yeni indirme bağlantısı | 29 | 29 | 2 | 27 |
| Kaynağını belirten kopya, yeni indirme bağlantısı | 39 | 39 | 4 | 39 |
| Hangisi asıl, belli değil | 22 | 8 | 8 | 8 |
| Kopya | 504 | 20 | 20 | 19 |
| Karar verilemedi | 10 | 10 | 0 | – |
| Ortak dosya az veya yok | 223 | 15 | 15 | 11 |
| Listelenmeyen, adı aynı | 661 | 15 | 15 | 15 |
| Listelenmeyen, adı başka | 3.091 | 10 | 10 | 9 |

- **Yeni** çiftler, kuralları geliştirmek için kullanılmayan projelerden geliyor ve onlara daha
  önce hiç bakılmamıştı. TrueRepo bu 74 çiftin 68'inde doğru sonuç verdi.
- **Doğru**, grubun söylediği her şeyin tutması demektir. Son üç satırda ise deponun kopya
  olmaması demektir.
- Dört kopya grubundaki sonuçlar 100 projenin 72'sine ait. "Kopya, yeni indirme bağlantısı"
  grubundaki 27 doğru sonuç ise 17 projeye ait.
- Ajanlar kaynak bilgisini yalnızca README'de ve açıklamada aradı. Bu 27 deponun 16'sı, projeyi
  ya da telif hakkı sahibini lisans dosyalarında anıyor. TrueRepo bunu da gösterir, ama grubu
  değiştirmez.
- Dört kopya grubunda değerlendirilen 96 çiftin hepsinde iki deponun önemli bir bölümü
  gerçekten ortak. "Hangisi asıl, belli değil" grubundaki 8 deponun 7'sinde bu içerik projeden
  önce vardı. Bu gruplardaki üç hata, indirme bağlantısı veya kaynak bilgisiyle ilgili.
- TrueRepo'nun karar veremediği 10 sonuçtan 8'i projeyle ilgisizdi, 2'si artık yoktu.
- TrueRepo son üç satırdaki 40 çiftte 5 kopyayı kaçırdı. Dördünün kodu düzenlenmiş, paketlenmiş
  veya uyarlanmıştı, biri ise projenin yalnızca küçük bir bölümünü kopyalamıştı. Bütün adaylara
  oranlanırsa bu, bulunan yaklaşık 590 kopyaya karşı birkaç yüz kaçırılmış kopya eder; ama 40
  çift yalnızca kaba bir tahmine yeter.
- %90'lık değer, grupların büyüklüğüne göre ağırlıklandırıldı; TrueRepo'nun karar veremediği
  sonuçları içermez. En çok, en büyük iki gruptaki 35 çifte dayanıyor.

## Commit'lere göre arama

Testte TrueRepo adayları ada göre ve açıklama ile README'deki cümlelere göre buluyordu. Adı
farklı, README'si kendine ait bir kopya gözden kaçıyordu. 27 Aralık 2026'dan beri TrueRepo,
projenin iki commit'ini hangi depoların taşıdığını da GitHub'a soruyor: projenin GitHub'a
geldiği andaki en yeni commit'ini ve en eski commit'ini. Bunları taşıyan bir depo, adı ne olursa
olsun karşılaştırılıyor.

Aynı 100 projenin taraması 27 Aralık'ta bu aramayla yinelendi:

- GitHub, projelerin 70'i için 654 depo bildirdi. Bunların 293'ü daha önce aday değildi.
- TrueRepo 832 yerine 1.150 depo listeledi. Yeni 318 deponun hepsinin projeyle ortak commit'i
  var; 270'inin adında, büyük-küçük harf ve noktalama farkı gözetilmese bile projenin adı
  geçmiyor.
- 318 deponun 269'unda en az 20 ortak commit ve en az 20 aynı dosya var. 3'ünde yalnızca tek bir
  ortak commit ve en çok bir aynı dosya var.
- Yeni sonuçlar 46 projeye ait; 82'si tek bir projeye. En az bir kopyası olan proje sayısı
  72'den 76'ya çıktı. Bu sayıya "Hangisi asıl, belli değil" grubu katılmadı, çünkü orada
  kontrol edilen projenin kendisi kopya olabilir. O grupla birlikte 77 olurdu; önceki sayı
  yine 72'ydi.
- Önceki 832 sonucun hepsi yine listede ve hepsi aynı grupta.

| Grup | Önce | Şimdi |
|---|---:|---:|
| Az kaynak dosyası, kendi indirme bağlantısı | 5 | 5 |
| Kopya, yeni indirme bağlantısı | 29 | 45 |
| Kaynağını belirten kopya, yeni indirme bağlantısı | 39 | 125 |
| Hangisi asıl, belli değil | 22 | 56 |
| Kopya | 504 | 686 |
| Karar verilemedi | 10 | 10 |
| Ortak dosya az veya yok | 223 | 223 |

Yeni 318 sonucun 52'si değerlendirildi: "Kopya, yeni indirme bağlantısı" grubundaki 16'sının
hepsi ve öteki üç gruptan rastgele örnekler. Her çifti iki ajan (Claude Fable 5.2), TrueRepo'nun
grubunu bilmeden okudu. Üç soruyu yanıtladılar: İki deponun kayda değer bir ortak bölümü var mı?
README kendine ait bir indirme sunuyor mu? Depo, README'sinde ya da açıklamasında projeyi kaynağı
olarak anıyor mu? İki ajan 52 çiftin hepsinde aynı yanıtları verdi.

| Grup | Yeni | Değerlendirilen | Doğru |
|---|---:|---:|---:|
| Kopya, yeni indirme bağlantısı | 16 | 16 | 6 |
| Kaynağını belirten kopya, yeni indirme bağlantısı | 86 | 14 | 14 |
| Hangisi asıl, belli değil | 34 | 8 | 8 |
| Kopya | 182 | 14 | 13 |

- 52 deponun hepsinin projeyle kayda değer bir ortak bölümü var.
- "Kopya, yeni indirme bağlantısı" grubunda 6 depo, ne README'sinde ne de açıklamasında projeyi
  kaynak olarak anıyor. Öteki 10'u README'sinde ya da açıklamasında projeyi veya yazarını
  anıyor, ama TrueRepo'nun kaynak belirtme saymadığı bir biçimde: 8'i yalnızca sözle (bunların
  2'si yalnızca açıklamada), 1'i yazarın hesabına, 1'i de projenin eski adına bağlantıyla.
  TrueRepo yalnızca bağlantıyı ya da `sahip/ad` yazımını sayar; README'de onu da yalnızca
  kopyanın kendi eklediği bir satırdaysa: 8'in 1'inde projeye giden bağlantılar da var, ama
  projenin kendi README'sinden kalan satırlarda. Test böyle bir sonucu hata saymıştı; bu tablo
  da öyle sayıyor. Yalnızca commit'leriyle bulunan bir kopyanın çoğu zaman kendine ait bir
  README'si olur ve kodun nereden geldiğini orada sözle söyler; bu yüzden bu hata burada
  testtekinden çok daha sık.
- Doğru olan 6 sonuç, bu grupta doğru bir sonucu zaten bulunan iki projeye ait. Böyle
  projelerin sayısı 17 olarak kalıyor.
- "Kopya" grubundaki yanlış sonucun projeyle tek bir ortak commit'i var, ortak dosyası yok.
  README'si kendi lisans metnine bağlantı veriyor; ajanlar bunu indirme saydı.
- "Hangisi asıl, belli değil" grubunda ortak bölümün önce kimde bulunduğu sorulmadı.

Yalnızca en eski commit'i taşıyan bir depo, projenin türetildiği kaynak ya da aynı kaynaktan
türemiş başka bir proje olabilir. Commit araması böyle bir depoyu ancak daha eskiyse ya da daha
çok yıldızı varsa aday yapar, bunların da en çok yıldızlı 15'ini tutar. Depo o zaman çoğunlukla
"Hangisi asıl, belli değil" grubunda listelenir.

Sonuçlardan biri kontrol edilen projeden hem daha eski hem de daha çok yıldızlıysa TrueRepo,
projeyle ortak commit'lerinin hepsi o depoda da bulunan öteki sonuçları işaretler; çıktıda
"every shared commit is also in …" yazar. Böyle bir sonuç, kontrol edilen projeden değil o
depodan gelmiş olabilir. Böyle birden çok eski sonuç varsa yalnızca projeyle en çok commit'i
ortak olanı esas alınır. "Hangisi asıl, belli değil" grubundaki bir sonuç asıl projenin kendisi
olabilir; bu yüzden ancak o deponun yıldızı kendisininkinden çoksa işaretlenir. Taramada
"Hangisi asıl, belli değil" grubundaki 34 yeni sonucun 20'si bu notu taşıyor. Bunlar, daha eski
ve daha çok yıldızlı bir projeden türetilmiş iki projeye ait.

## Koda göre arama

Geçmişi alınmadan yalnızca dosyaları yüklenmiş bir kopyanın projeyle ortak commit'i yoktur. Bu
yüzden TrueRepo, `GITHUB_TOKEN` ile bir [erişim anahtarı
(token)](../README.tr.md#kod-içinde-arama) tanımlıysa GitHub'ın kod aramasını da kullanır.
Projenin kendi kaynak dosyalarından seçtiği, beş ila sekiz sözcüklük iki parçayı arar. Bunlar
çoğunlukla bir yorum satırından, programın bir iletisinden ya da bir testin adından gelir.
Parçalar, projede ilk günlerinden beri bulunan dosyalardan alınır, çünkü sonradan alınmış bir
kopyada da bunların bulunması beklenir. Lisans satırları, projenin adının geçtiği parçalar, bu
dosyaların birkaçında birden geçen parçalar ve GitHub'ın 300'den çok dosyada bulduğu parçalar
kullanılmaz.

Tarama 27 Aralık'ta bu aramayla sürdürüldü:

- 100 projenin 93'ünde böyle parçalar içeren kaynak dosyaları var; bunların 4'ünde yalnızca tek
  bir parça bulundu. GitHub, projelerin 70'i için 736 depo bildirdi. Bunların 558'i daha önce
  aday değildi.
- TrueRepo 1.150 yerine 1.549 sonuç listeledi; iki projeye benzeyen bir depo iki kez sayılır.
  Yeni 399 sonucun 391'inde projeyle ortak commit yok; 373'ünde en az 20 aynı dosya var.
- 558 deponun 383'ü yeni sonuçlar arasında. Öteki 16 yeni sonuç daha önce de adaydı, ama
  karşılaştırılmamıştı. 558 deponun kalan 175'inin projeyle ortak yanı çok az; bunlar
  listelenmez, `report.json` dosyasına da yazılmaz. Böyle bir depo yalnızca bir satırı
  alıntılamış ya da projede de bulunan bir kitaplığı içeriyor olabilir; ama çok değiştirilmiş
  bir kopya da olabilir.
- Yeni sonuçlar 45 projeye ait; 130'u tek bir projeye. En az bir kopyası olan proje sayısı
  76'dan 84'e çıktı; "Hangisi asıl, belli değil" grubu yine sayılmadı.
- Önceki 1.150 sonucun hepsi yine listede ve hepsi aynı grupta.
- Bu arama kopyaların çoğunu kaçırıyor. Önceki 1.150 sonucun 683'ünde, bu parçaların alındığı
  dosyalardan en az biri değişmeden duruyor; GitHub ise bunların yalnızca 139'unu, yaklaşık
  beşte birini getirdi.

| Grup | Önce | Şimdi |
|---|---:|---:|
| Az kaynak dosyası, kendi indirme bağlantısı | 5 | 5 |
| Kopya, yeni indirme bağlantısı | 45 | 109 |
| Kaynağını belirten kopya, yeni indirme bağlantısı | 125 | 158 |
| Hangisi asıl, belli değil | 56 | 214 |
| Kopya | 686 | 829 |
| Karar verilemedi | 10 | 11 |
| Ortak dosya az veya yok | 223 | 223 |

Bazı projeler daha eski bir projeden türetilmiştir. Böyle bir projede koda göre arama, aynı eski
projeden türetilmiş öteki depoları da bulur. TrueRepo böyle sonuçları işaretler; çıktıda "every
identical file is also in …, which had most of them first" yazar. Adı geçen depo, "Hangisi asıl,
belli değil" grubundaki başka bir sonuçtur. Kontrol edilen projeden eskidir, aynı dosyaların
hepsini bugün ya da geçmişinde taşır ve commit tarihlerine göre bunların yarısından çoğu
projeden önce oradaydı. Böyle birden çok depo varsa en çok yıldızlısının adı verilir. Yukarıdaki
gibi, "Hangisi asıl, belli değil" grubundaki bir sonuç burada da ancak adı verilen deponun
yıldızı kendisininkinden çoksa işaretlenir. Not yalnızca ortak commit yoksa ve yalnızca "Kopya,
yeni indirme bağlantısı" grubundan "Kopya" grubuna kadar olan dört grupta verilir. Projenin
dosyalarını yalnızca geçmişinde taşıyan bir sonuç da not almaz, çünkü bugün hâlâ aynı olan
birkaç dosya pek bir şey söylemez. Taramada 399 yeni sonucun 175'i bu notu taşıyor; bunların
165'i iki projeye ait. Böyle sonuçlar sayılmazsa kopyası olan proje sayısı 84 değil 82'dir.

Yeni 399 sonucun 69'u değerlendirildi: "Kopya, yeni indirme bağlantısı" grubunda notu taşımayan
27 sonucun hepsi, öteki üç gruptan rastgele örnekler ve notu taşıyan 8 sonuç. Her çifti iki ajan
(Claude Opus 5.6), TrueRepo'nun grubunu ve notunu bilmeden okudu; farklı yanıt verdikleri tek
çiftte üçüncü bir ajan karar verdi. Ajanlar [yukarıdaki](#commitlere-göre-arama) üç sorunun
yanında iki soruyu daha yanıtladı: Ortak bölüm projenin kendi işi mi, yoksa bir kitaplıktan ya
da daha eski bir projeden mi geliyor? Bu bölüm önce kimdeydi?

Bundan sonra iki notun kuralı da değişti, çünkü [aşağıdaki deneme](#kopyanın-adını-yazarsanız)
asıl projenin kendisinin de işaretlenebildiğini gösterdi: O zamana kadar bir sonuç, kendi
yıldızı ne olursa olsun işaretleniyordu. Taramada 10 yeni sonuçtan aynı dosyalarla ilgili not
kalktı; ortak commit'lerle ilgili not ise hiçbir sonuçtan kalkmadı. O 10 sonuçtan biri
değerlendirilmişti; tablo onu "Hangisi asıl, belli değil" satırında sayıyor.

| Grup, not taşımayan sonuçlar | Yeni | Değerlendirilen | Doğru | Projenin kendi işi |
|---|---:|---:|---:|---:|
| Kopya, yeni indirme bağlantısı | 27 | 27 | 20 | 27 |
| Kaynağını belirten kopya, yeni indirme bağlantısı | 27 | 10 | 10 | 10 |
| Hangisi asıl, belli değil | 69 | 9 | 9 | 7 |
| Kopya | 100 | 16 | 16 | 16 |

- Yeni 399 sonucun kalan 176'sı, notu taşıyan 175 sonuç ile okunamayan bir depodur.
- 69 deponun hepsinin projeyle kayda değer bir ortak bölümü var. Bu bazen projenin yalnızca bir
  parçası, bazen de öteki deponun küçük bir bölümü.
- Tablonun "Hangisi asıl, belli değil" dışındaki 53 çiftinin hepsinde ortak bölüm projenin kendi
  işi ve önce projedeydi.
- "Hangisi asıl, belli değil" grubundaki 9 deponun hepsi projeden eski, ama 7'si projenin işini
  sonradan almış. Öteki iki çiftte iki taraf da ortak bölümü üçüncü bir projeden almış.
- "Kopya, yeni indirme bağlantısı" grubundaki 7 hata, commit'lere göre aramadakilerle aynı
  türden: Bu depolar projeyi, sahibini ya da yazarını anıyor, ama yalnızca sözle.
- Doğru olan 20 sonuç beş projeye ait; 17'si yalnızca iki projeden. Öteki üç projenin birer
  sonucu var ve daha önce bu grupta doğru bir sonuçları yoktu; böylece bu projelerin sayısı
  17'den 20'ye çıkıyor.
- Bu 20 deponun 12'si, projeyi ya da telif hakkı sahibini lisans dosyalarında anıyor.
- Notu hâlâ taşıyan 7 sonucun hepsinde ajanlar da ortak bölümün başka yerden geldiğini saptadı:
  daha eski bir projeden, bazılarında ise büyük ölçüde kitaplıklardan. Bu zayıf bir kanıttır:
  Ajanlara aynı dosyaları taşıyan daha eski depolar da gösterildi, notun kuralı aynı projelerin
  verilerine bakılarak seçildi ve 7 çiftin 5'i tek bir projeye ait.
- 69 çift 21 projeye ait; 29'u yalnızca iki projeden.

Notu taşıyan sonuçlar sayılmasa da daha önce hiç kopyası bulunmayan altı projenin artık bir
kopyası var. Her birinin böyle bir kopyası değerlendirildi; üçününki 69 çifte ek olarak.
Altısında da ortak bölüm projenin kendi işi.

## Kopyanın adını yazarsanız

Test her seferinde popüler projeden başladı. Bunun yerine bir kopyanın adını yazarsanız TrueRepo
önce onun hangi projeden geldiğini bulmak zorundadır. Bu, 27 Aralık 2026'da taramadaki kopyalarla
denendi:

- Rastgele 20 proje seçildi ve `truerepo check` komutuna her birinin rastgele bir kopyasının adı
  verildi. 15'inde asıl proje çıktıda ilk sırada geldi. Öteki 5'inde bulunamadı: Bu kopyaların
  adı asıl projeninkinden uzundu ya da README'leri kendilerine aitti; bu yüzden ne ad araması ne
  de cümle araması asıl projeyi getirdi.
- Bunun üzerine TrueRepo'ya bağlantıları izleme eklendi. 1.000'den az yıldızlı bir projenin
  README'si daha eski ve daha çok yıldızlı bir depoya bağlantı veriyorsa o depo da aday oluyor.
  Yalnızca README'nin en çok bağlantı verdiği, başka hesaplara ait üç depoya bakılıyor. Bu
  değişiklikle 5'inin hepsinde asıl proje ilk sırada geldi; başka 20 projenin 20 kopyasının da
  hepsinde ilk sıradaydı.
- Commit'lere göre arama da eklendikten sonra başka 20 projenin her birinden rastgele bir
  kopyanın adı verildi. 20'sinin hepsinde asıl proje ilk sırada geldi. Bu kontrollerin yarısı
  bir buçuk dakikadan kısa sürdü. En uzunu 343 depoyu karşılaştırdı ve yedi dakika sürdü: Asıl
  projenin 200'den fazla kopyası var ve bunların adı verilen kopyayla ortak commit'leri var.
- Asıl projenin öteki kopyaları da listelenir, çünkü adı verilen kopyayla ortak commit'leri
  vardır. Böyle üç kontrolün benzetimi taramanın git verileriyle yapıldı. 332 sonucun 328'i,
  [yukarıda](#commitlere-göre-arama) anlatılan, ortak commit'lerle ilgili notu taşıdı; hepsinde
  not asıl projeyi gösteriyordu ve 328'in hiçbiri yalnızca adı verilen kopyada bulunan bir
  commit taşımıyor.
- Yalnızca koda göre aramanın bulduğu kopyalarda asıl projeyi bulmak daha zor. 42 projenin böyle
  kopyaları var. Bunların 20'sinde, böyle kopyalardan rastgele birinin adı `GITHUB_TOKEN`
  tanımlıyken verildi. Asıl proje 11'inde ilk, 3'ünde ikinci sırada geldi; öteki 6'sında çıktıda
  yoktu.
- Bunun üzerine iki şey değişti. Bir denemede asıl proje, yalnızca aynı dosyalarla ilgili notu
  kendisi taşıdığı için ikinci sıraya düşmüştü; bu yüzden notların kuralları
  [yukarıda](#koda-göre-arama) anlatıldığı gibi değiştirildi. Çıktıda olmayan asıl projelerin
  ikisine kopyanın README'si bağlantı veriyordu, ama TrueRepo onları karşılaştırmamıştı, çünkü ne
  adları ne de README'leri benziyordu. Artık böyle bir bağlantı sayesinde aday olan her projeyi
  karşılaştırıyor. Bu üç kopya yeniden denendiğinde asıl proje ikisinde ilk sırada geldi. Üçüncü
  kopya daha popüler başka bir projenin kodunu da taşıyor. Orada asıl proje, o projenin ve aynı
  kodu taşıyan iki projenin ardından dördüncü sırada. Bu yüzden adı yalnızca listede yazıyor;
  listenin üstündeki "Older and with more stars" satırı ise ilk üç projeyi veriyor.
- Bu değişiklikler yapıldıktan sonra öteki 22 projenin 20'si aynı biçimde denendi. Asıl proje
  13'ünde ilk, 1'inde ikinci sırada geldi; 6'sında çıktıda yoktu. Bu kontrollerin yarısı 45
  saniyeden kısa sürdü, en uzunu iki dakikayı biraz geçti.
- Bu 40 projenin 18'inde asıl proje, koda göre arama olmasaydı aday bile olmazdı. Bu arama 18'in
  8'ini buldu.
- Bu 40 kopyanın 3'ü taramada aynı dosyalarla ilgili notu taşıyor. Üçünde de ilk sırada notun
  gösterdiği eski proje geldi. Bu projenin kopyayla ortak yanı, taramanın yola çıktığı ve burada
  asıl proje denen projeninkinden daha çok; gerçek kaynak o olabilir. Yukarıdaki sayılar bu 3
  kopyayı da ötekiler gibi sayıyor: Asıl proje ikisinde ikinci sıradaydı, birinde çıktıda yoktu.

Bu denemeleri ajanlar değerlendirmedi. Yalnızca taramadaki projenin adının ilk sırada çıkıp
çıkmadığı sayıldı. Tarama bu kopyaların hepsini asıl projeden yola çıkarak bulmuştu; taramanın
kaçırdığı kopyalar aralarında yok.

## Testin sınırları

- Ajanlar, ikisi aynı şeyi söylese bile yanılabilir, çünkü aynı ailenin modelleridir. %77 ile
  %95 aralığı bunu kapsamaz.
- İlk üç gruptaki 73 sonucun yalnızca 6'sı yeni. Ötekiler daha önce incelenmişti veya kuralları
  geliştirmek için kullanılan 43 projeye ait. Bu yüzden bir sonraki tarama için pek bir şey
  söylemezler.
- Rastgele örnekler yalnızca daha az popüler olan 57 projeden geliyor, çünkü öteki 43 proje
  kuralları geliştirmek için kullanılmıştı.
- 151 çift 47 projeden geliyor. 24'ü tek bir projeden; "Hangisi asıl, belli değil" grubundaki 8
  çiftin hepsi de başka bir projeden.
- Aramanın getirmediği benzer depolar bu sayılarda yok. 100 projenin 19'unda GitHub'da
  TrueRepo'nun okuduğundan fazla sonuç vardı.
- Projelerin hepsi yeni ve çok popülerdi. Başka projelerde sayılar farklı olabilir.
- Tarama Windows'ta yapıldı.
- TrueRepo, geçmişi fazla büyük olan depoların en azından son sürümünü okumaya testten sonra
  başladı. Testte bu yalnızca bir depoyu ilgilendiriyordu; o da karar verilemeyen 10 sonuçtan
  biriydi.
- TrueRepo, değiştirilmeden kopyalanmış eski README'leri de testten sonra tanımaya başladı.
  Kontrol edilen projenin 1.000'den az yıldızı varsa daha eski ve daha çok yıldızlı projeleri de
  arıyor: aynı adı taşıyanları ve README'sinin en çok bağlantı verdiği, başka hesaplara ait üç
  depo arasında olanları. Bağlantı verilen proje ters yönde de karşılaştırılıyor: Kontrol edilen
  projenin dosyaları onun geçmişinde var mı? Testteki projelerin hepsinin 1.000'den çok yıldızı
  vardı. Tarama, testin verileriyle, ama commit'lere ve koda göre aramalar olmadan
  yinelendiğinde 832 sonucun hiçbirinin grubu değişmiyor.
- Commit'lere ve koda göre aramalar yeni adaylar getirir. Bu aramaların bulduğu bir deponun
  dosyaları, adı ve README'si ne olursa olsun karşılaştırılır. Depo daha eskiyse ya da daha çok
  yıldızlıysa ters yönde de karşılaştırılır; taramada bu, hiçbir sonucun grubunu değiştirmedi.
  Bu aramaların getirdiği sonuçlar testin parçası değildi. Yayımlanan sürüm, 27 Aralık'ın
  verileriyle, ama erişim anahtarı olmadan yeniden çalıştırıldığında [commit'lere göre
  aramada](#commitlere-göre-arama) anlatılan 1.150 sonucun aynısını aynı gruplarda listeliyor.

Değerlendirilen çiftler yayımlanmadı, çünkü başkalarının depolarının adını içeriyor.

## Bilinen eksikler

- Adı yeni, README'si uzun ve baştan yazılmış bir kopya, ancak TrueRepo'nun GitHub'a sorduğu iki
  commit'ten birini ya da `GITHUB_TOKEN` tanımlıysa kodda aranan iki parçadan birini hâlâ
  taşıyorsa bulunur. Böyle bir kopya, yalnızca dosyaları yüklenmişse ya da geçmişi yeniden
  yazılmışsa o commit'leri taşımaz; erişim anahtarı da yoksa gözden kaçar.
- GitHub'ın kod araması yalnızca ana dala ve 384 KB'tan küçük dosyalara bakar, her depoyu da
  bilmez.
- Koda göre arama için başka dosyalarda pek geçmeyen parçalar gerekir. 100 projenin 7'sinde
  kaynak dosyası olmadığı için aranacak bir şey de yok. Çince, Japonca ve Korece yorum
  satırlarından ise neredeyse hiç parça çıkmaz; çünkü TrueRepo, aralarında boşluk bulunan birkaç
  uzun sözcük arar.
- GitHub'ın commit araması bir deponun yalnızca ana dalına bakar. Geçmişi okunamayacak kadar
  büyük olan ya da indirilmesi çok uzun süren projelerde commit araması hiç yapılmaz.
- GitHub'ın commit araması her depoyu bilmez. Commit'lere göre taramada, sorulan commit'i
  taşıyan ve listelenen 661 deponun 8'ini getirmedi; 100 projenin 3'ünde projenin kendisini bile
  getirmedi. Bu 8 depoyu öteki aramalar buldu, koda göre arama da sonradan bir depo daha buldu.
  Hiçbir aramanın bulamadığı kaç depoyu kaçırdığı bilinmiyor.
- En eski commit'i taşıyan, ama projenin GitHub'a geldiği andaki en yeni commit'ini taşımayan bir
  depo, daha eski değilse ve yıldızı daha çok değilse listeye alınmaz; çünkü projenin kaynağından
  gelmiş olabilir. Projenin daha eski bir hâlinden alınmış bir kopya da aynı biçimde dışarıda
  kalır. Bunun tek istisnası, başka bir aramanın da bulduğu depolardır. Koda göre aramanın
  bulduğu bir depo her durumda karşılaştırılır. Öteki aramaların bulduğu ise adı aynıysa,
  README'si projeninkine benziyorsa ya da karşılaştırılamayacak kadar kısaysa veya hem adı hem
  konusu benziyorsa karşılaştırılır; adında projenin adının geçmesi tek başına yetmez. Commit'lere
  göre taramada bu kural 3 depoyu dışarıda bıraktı; birinin adında projenin adı geçiyordu.
- Projeyle tek bir ortak commit'i olan bir depo, hiçbir dosyası aynı olmasa da içerik paylaşıyor
  diye listelenir.
- Bir kopyanın adını yazarsanız asıl proje şu durumlarda bulunabilir: adı aynıysa,
  açıklamasındaki ya da README'sindeki bir cümle ortaksa, o iki commit'ten birini ya da
  `GITHUB_TOKEN` tanımlıysa kodda aranan iki parçadan birini taşıyorsa veya kopyanın
  README'sinin en çok bağlantı verdiği, başka hesaplara ait üç depodan biriyse (koşulları
  [yukarıda](#kopyanın-adını-yazarsanız)). O zaman bile gözden kaçabilir, çünkü GitHub araması
  her şeyi getirmez.
- README'nin böyle bağlantı verdiği projelerin dosyaları her zaman karşılaştırılır. Benzerliği
  gösteren tek şey bağlantıysa ya da bağlantıyla birlikte ortak bir cümleyse iki kural daha
  geçerlidir: Ortak dosyası az olan veya hiç olmayan proje listelenmez. Bağlantı verilen projenin
  geçmişi yaklaşık 10 MB'tan çok yer tutuyorsa yalnızca son sürümündeki dosyalar okunur;
  README'si karşılaştırılamayacak kadar kısaysa bu sınır uygulanmaz. Bu yüzden kontrol edilen
  proje onun eski bir sürümünden kopyalanmışsa asıl proje çıktıda yer almayabilir. Adı farklı bir
  projeye yalnızca ortak bir cümle götürüyorsa dosyaları ancak iki README benziyorsa, onun
  README'si karşılaştırılamayacak kadar kısaysa ya da hem adı hem konusu benziyorsa
  karşılaştırılır. Öteki durumlarda projenin adı çıktıda geçmez.
- Projenin eski adıyla verilen bir kaynak bağlantısı, projeye bağlantı olarak tanınmaz.
- Ortak commit'lerin hepsinin daha eski bir projede de bulunduğu notu, ancak o projenin yıldızı
  kontrol edilen projeninkinden de çoksa verilir; çünkü eski bir depo sonradan daha yeni bir
  projeyle doldurulmuş olabilir. Bu yüzden kontrol edilen proje, yıldızı daha az olan eski bir
  projeden türetilmişse o eski projeden türetilen öteki depolar not düşülmeden, kontrol edilen
  projenin kopyası gibi listelenir. Taramadaki 100 projenin 5'inde TrueRepo'nun sorduğu commit
  daha eski bir depoda da vardı.
- Ortak commit'lerle ilgili not tek bir depoyu gösterir. Daha eski ve daha çok yıldızlı birden
  çok sonuç varsa bu, projeyle en çok commit'i ortak olanıdır; bunlar eşitse en çok yıldızlı
  olanı. Ortak commit'lerinin hepsi o depoda bulunmayan bir sonuç, hepsi bunlardan bir
  başkasında bulunsa bile not almaz. Yıldız sayısı yanıltabilir de: Sonradan doldurulmuş bir
  deponun yıldızı gerçek kaynağınkinden çok olabilir. Projeyle ortak commit sayıları eşitse not
  doldurulmuş depoyu gösterir ve gerçek kaynağa da düşülür. Projenin ya da sonucun geçmişi
  yalnızca kısmen okunabildiyse de not verilmez.
- Aynı dosyalarla ilgili not, commit tarihlerine dayanır; bu tarihler ise istendiği gibi
  yazılabilir. Bir projenin geçmişi yeniden yazılmışsa dosyaları olduğundan yeni görünür. O
  zaman not, dosyaları önce taşıyan depo olarak erken alınmış bir kopyayı gösterebilir; bunun
  için kopyanın deposunun projeninkinden önce açılmış olması gerekir. Aynı dosyalarından tek
  biri bile o eski depoda yoksa ya da projenin veya eski deponun geçmişi yalnızca kısmen
  okunabildiyse sonuç not almaz ve kontrol edilen projenin kopyası gibi listelenir.
- Bu not yalnızca dosyaların kontrol edilen projeden önce kimde bulunduğunu söyler, ilk nerede
  bulunduklarını söylemez. Uyan birden çok eski depo varsa en çok yıldızlı olanı gösterir. Bu
  yüzden bir kopyanın adını yazdığınızda, ondan eski başka bir kopyanın yıldızı asıl
  projeninkinden çoksa notu asıl proje de alabilir. Ortak commit'lerle ilgili not için de aynısı
  geçerlidir.
- Kontrol edilen projenin gerçek bir kopyası da aynı dosyalarla ilgili notu alabilir. Örneğin
  projenin kendi dosyalarından hiçbirini olduğu gibi bırakmamışsa bire bir aynı kalanlar,
  yalnızca projenin eski depodan aldığı dosyalardır. Eski depo, projenin kendi dosyalarını
  sonradan almış da olabilir.
- "Older and with more stars" satırında en çok üç projenin adı yazar. Kontrol edilen projenin
  içinde birkaç popüler kitaplık varsa asıl projenin adı yalnızca bu satırın altındaki listede
  çıkabilir.
- Ters yöndeki karşılaştırma, README'nin bağlantı verdiği proje ile commit'leri ya da koduyla
  bulunan, daha eski veya daha çok yıldızlı projeler için yapılır. Yalnızca adıyla bulunan eski
  bir proje bu yönde karşılaştırılmaz. Kontrol edilen projenin dosyalarını sadece geçmişinde
  taşıyorsa "Ortak dosya az veya yok" grubunda listelenir; ne README'si ne de konusu benziyorsa
  hiç listelenmez. Taramada bu, listelenen tek bir sonucu ilgilendiriyor.
- Yalnızca birkaç dosyası değişmeden kalmış bir kopya çoğu zaman tanınmaz.
- Asıl projeyi bağlantı veya `sahip/ad` yazmadan anan bir README, kaynak belirtmiş sayılmaz.
- Bir kopya eski bir README'den başlayıp onu değiştirmiş olabilir. TrueRepo genellikle kopyanın
  tarihlerine uyan en çok üç eski sürümü okur. Başka bir sürümden kalan satırlar yeni görünebilir.
- Kopyalanan bir README'deki göreli bağlantı, kopyanın kendi dosyalarına gider; ama asıl
  README'de de bulunduğu için yeni indirme bağlantısı sayılmaz.
- Google Drive, Dropbox, kısa bağlantılar ve adresinde projenin adı geçmeyen sitelerdeki dosyalar
  gösterilir, ama deponun kendi indirme bağlantısı sayılmaz. Doğrudan bir dosyaya değil de bir
  sitenin indirme sayfasına giden bağlantılar ise gösterilmez.
