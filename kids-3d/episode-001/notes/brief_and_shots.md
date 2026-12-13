# Episode 001 — "Panda ve Kırmızı Top" / "Panda and the Red Ball"

## Brief (kullanıcı isteği)

Sevimli, özgün tasarımlı bir panda yeşil bir çayırda duruyor. Önüne kırmızı bir
top yuvarlanarak geliyor. Panda topu hafifçe itiyor, ardından seviniyor ve
kameraya el sallıyor. Çocuklara yönelik, renkli, yumuşak, modern 3D animasyon
stili; pastel renkler, kaliteli materyaller, yumuşak sinematik ışık.

## Teslim sözleşmesi

| Gereksinim | Değer | Kabul kanıtı |
| --- | --- | --- |
| Süre / FPS | 15 s, 24 FPS → kare 1–360 | `scene.frame_start/end`, ffprobe |
| Çözünürlük | 1920×1080, yatay | ffprobe |
| Kamera planı | 3 ayrı kamera, marker ile kesme | Marker → kamera bağları, kamera başına render |
| Düzenlenebilir karakter | Ayrı adlandırılmış parçalar + armature (Panda_Rig) | Koleksiyonlar, kemik listesi |
| Kaynak | `.blend` + Python kaynak | `blend/`, `scripts/` |
| Ön izleme | Düşük çözünürlük, düşük örnek | `output/*_preview_*.mp4` |
| Kontrol | Kamera, hareket, model hataları | `scripts/check_scene.py`, evidence görselleri, `notes/review_log.md` |
| Nihai | MP4 (H.264, yuv420p) | `output/*_1080p.mp4` |
| Ses | Yok (konuşma, seslendirme, müzik eklenmedi) | ffprobe: ses akışı yok |

## Varsayımlar

- Birim: metre. Panda ≈ 1.12 m (chibi oranlar: büyük kafa, kısa uzuvlar).
- Panda −Y yönüne bakar; karakterin solu +X.
- Özgünlük için kendi tasarımımız: nane yeşili atkı, pembe yanaklar, pati yastıkları,
  damla biçimli göz lekeleri. Belirli bir mevcut karaktere dayanmaz.
- Top: Ø 34 cm, mercan kırmızısı parlak plastik, dönüşü okunabilsin diye krem ve
  pastel sarı şeritler.
- Render motoru: Cycles (CPU; bu ortamda GPU yok). EEVEE yalnızca çok açılı model
  kanıtı (render_evidence) için kullanılır.
- Ücretli/harici API kullanılmaz; tüm geometri ve dokular prosedüreldir.

## Plan listesi (shot list)

| Plan | Kareler | Süre | Kamera | İçerik |
| --- | --- | --- | --- | --- |
| 1 — Geniş açılış | 1–100 | 4.2 s | `CAM_Shot1_Wide` (35 mm, yavaş dolly-in) | Çayır, panda nefes alıyor/etrafa bakıyor; top soldan yuvarlanıp pandanın önünde duruyor; panda topu fark ediyor. |
| 2 — İtme | 101–216 | 4.8 s | `CAM_Shot2_Push` (¾ yan, hafif yay) | Panda başını eğip topa bakıyor, hazırlık, iki patisiyle hafifçe itiyor; top kadrajdan çıkıyor, panda arkasından bakıyor. |
| 3 — Sevinç + el sallama | 217–360 | 6.0 s | `CAM_Shot3_Wave` (önden, yavaş push-in) | Panda kameraya dönüyor, iki kez zıplayıp kollarını kaldırıyor, sonra sağ patisiyle kameraya el sallıyor. |

## Kritik kareler

| Olay | Kare |
| --- | --- |
| Top kadraja girmeye başlar | 12 |
| Panda topu fark eder (baş döner, kulaklar dikilir) | 44–52 |
| Top durur | 88 |
| Kesme 1→2 | 101 |
| Hazırlık (geri yaslanma, patiler kalkar) | 126–140 |
| Temas | 148 |
| Bırakma | 154 |
| Kesme 2→3 | 217 |
| Zıplama tepe noktaları | ~234, ~255 |
| El sallama | 282–352 |
