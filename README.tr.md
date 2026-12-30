# Canlı Çeviri

Sen Türkçe konuşursun, Teams, Zoom ya da Meet'teki kişi seni İngilizce duyar.

[English](README.md)

<img src="docs/screenshot-tr.png" width="420" alt="Uygulama penceresi: üstte senin konuşman ve çevirisi, altta karşı tarafın konuşması senin dilinde">

Uygulama mikrofonunu dinler, sen konuşurken çevirir ve çeviriyi sanal bir mikrofona çalar. Toplantıda kendi mikrofonunun yerine onu seçersin. Karşı taraf isteğe bağlıdır: **Onları çevir** dersen söylediklerini kendi dilinde okursun, **Sesli oku** kutusunu işaretlersen duyarsın.

Çeviriyi Google'ın `gemini-4-live-translate` modeli, senin API anahtarınla yapar. Arada bize ait bir sunucu yoktur. 20 dil seçilebilir.

## Gerekenler

- Windows 11 ya da Windows 10 (derleme 20348 ve sonrası)
- Python 3.11 veya üstü
- Gemini API anahtarı. Ücretsiz katman yeter: [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys)
- Sanal ses kablosu. [VB-CABLE](https://vb-audio.com/Cable/) ücretsizdir. ASUS anakartınla "Sonic Studio Virtual Mixer" geldiyse uygulama onu kullanır, bir şey kurman gerekmez.

## Başlangıç

1. Bu depoyu indir, `start.bat` dosyasına çift tıkla. İlk açılışta gerekenleri kurar.
2. Ayarlar'a Gemini anahtarını yapıştır, **Tamam**'a bas.
3. **Başlat**'a bas.
4. Toplantı uygulamasında, pencerede adı yazan mikrofonu seç (örneğin `CABLE Output`).

Kulaklık kullan. Hoparlörde mikrofonun karşı tarafı da duyar.

VB-CABLE kurulunca varsayılan mikrofonun değiştiyse Windows ses ayarlarından kendi mikrofonunu yeniden varsayılan yap.

## Görüşme sırasında

| Düğme | Karşı taraf ne duyar |
| --- | --- |
| Çevir | Söylediklerini kendi dilinde |
| Kendi sesim | Seni, çevirisiz |
| Mikrofonu kapat | Hiçbir şey |

Ölçtüğümüz bir denemede çevrilen ses, konuşma başladıktan 1,8 saniye sonra başladı ve konuşma bittikten yaklaşık 5 saniye sonra tamamlandı. Cümleni söyle, kısa bir ara ver. Model bazen ilk kelimeyi kaçırıyor; söze selam vererek başla.

## Ücretsiz katman

Aralık 2026 sonunda bu modelin ücretsiz katmanı dakikada 20.000 giriş token'ına izin veriyordu, günlük istek sınırı yoktu. Tek yön bunun yaklaşık %7,5'ini, iki yön %15'ini kullanır. O anki payın pencerede yazar. Google bu sınırları değiştirebilir; seninkini [bu sayfa](https://aistudio.google.com/rate-limit) gösterir.

## Gizlilik

- Sesin Google'a gider. Karşı tarafın çevirisi açıkken onların sesi ve bilgisayarının çaldığı diğer sesler de gider. Ücretsiz katmanda Google bu veriyi ürünlerini geliştirmek için kullanabilir; gizli görüşmelerde kullanma. Konuştuğun kişilere haber ver.
- Anahtar Windows Kimlik Bilgileri Yöneticisi'nde durur. Uygulama ses ya da konuşma dökümü kaydetmez.

## Şimdiye kadar denenenler

İki yön de kayıtlı konuşmayla, gerçek model ve ASUS sanal mikrofonu üzerinden denendi. VB-CABLE desteği yazıldı ama gerçek bir bilgisayarda henüz denenmedi. Bir saatlik toplantı da denenmedi. Bir şey bozulursa issue aç.

MIT lisansı. Google, Microsoft, Zoom, ASUS ve VB-Audio ile bağlantısı yoktur.
