# Episode 001 — Panda ve Kırmızı Top / Panda and the Red Ball

15 saniyelik (360 kare, 24 FPS), 1920×1080 çocuk animasyonu. Özgün tasarımlı
sevimli bir panda çayırda duruyor, önüne kırmızı bir top yuvarlanıyor, panda
topu iki patisiyle hafifçe itiyor, iki kez zıplayıp seviniyor ve kameraya el
sallıyor. Ses, konuşma ve müzik yok.

Bu klasördeki her şey `scripts/build_episode.py` tarafından prosedürel olarak
üretilir: indirilen model, doku, HDRI veya ücretli/harici API yoktur.

## Klasör düzeni

| Yol | İçerik | Git |
| --- | --- | --- |
| `scripts/build_episode.py` | Sahneyi, karakteri, rig'i, animasyonu, kameraları, ışıkları ve render ayarlarını sıfırdan kurar, `.blend` kaydeder | izlenir |
| `scripts/check_scene.py` | 360 karenin sayısal kontrolleri (temas, içe geçme, kadraj, top görünürlüğü, sıçrama) | izlenir |
| `scripts/render_sequence.py` | `preview` / `final` ön ayarıyla PNG dizisi render eder (yarıda kalırsa devam eder) | izlenir |
| `scripts/encode_video.sh` | FFmpeg ile H.264 MP4 + kritik kare kontak sayfası | izlenir |
| `notes/brief_and_shots.md` | Brief, teslim sözleşmesi, plan listesi, kritik kareler | izlenir |
| `notes/review_log.md` | Bulunan hatalar, nedenleri ve düzeltmeler | izlenir |
| `notes/motion_review.md` | Hareket sözleşmesi, fazlar, ölçülen sonuçlar | izlenir |
| `notes/work_state.md` | Çalışma durumu ve kanıt yolları | izlenir |
| `notes/build_report.json`, `notes/check_report.json` | Son derleme ve kontrol çıktıları | izlenir |
| `blend/panda_episode_001.blend` | Düzenlenebilir sahne (Blender 5.2 LTS) | yerel (`*.blend` repo'da yok sayılır) |
| `blend/panda_character_only.blend` | Sadece panda + rig (model kontrolü için) | yerel |
| `renders/preview/frames`, `renders/final/frames` | PNG kare dizileri | yerel |
| `evidence/` | Çok açılı model görselleri, test kareleri, kontak sayfaları | yerel |
| `output/*.mp4` | Ön izleme ve nihai video | yerel |

Depo talimatları (AGENTS.md) üretilmiş `.blend`, render ve video dosyalarının
commit edilmemesini istediği için bunlar `.gitignore` ile dışarıda tutulur;
script'lerden birebir yeniden üretilebilirler.

## Yeniden üretme

```bash
export BLENDER=~/blender-5.2.5-linux-x64/blender   # Blender 5.2 LTS
cd kids-3d/episode-001

# 1) sahneyi kur
$BLENDER --background --factory-startup --python-exit-code 1 \
  --python scripts/build_episode.py -- --output blend/panda_episode_001.blend \
  --report notes/build_report.json

# 2) sayısal kontroller
$BLENDER --background --factory-startup --disable-autoexec --python-exit-code 1 \
  --python scripts/check_scene.py -- --input blend/panda_episode_001.blend \
  --output notes/check_report.json

# 3) ön izleme (640×360) ve nihai (1920×1080) kare dizileri
$BLENDER --background --factory-startup --disable-autoexec --python-exit-code 1 \
  --python scripts/render_sequence.py -- --input blend/panda_episode_001.blend \
  --preset final --output-dir renders/final/frames

# 4) MP4
scripts/encode_video.sh renders/final/frames output/panda_episode_001_1080p.mp4 16 \
  evidence/final_contact_sheet.png
```

## Karakteri düzenleme

- Koleksiyonlar: `CH_Panda_Geo` (gövde, kafa, kollar, bacaklar, kuyruk, atkı,
  pati yastıkları), `CH_Panda_Face` (göz lekeleri, gözler, parıltılar, burun,
  ağız, yanaklar, kulaklar), `CH_Panda_Rig` (`Panda_Rig`).
- Kemikler: `root` (zıplama/dönüş), `hips` (squash & stretch), `chest`
  (eğilme/nefes), `head`, `ear.L/R`, `eye.L/R` (göz kırpma = Z ölçeği),
  `mouth` (açık ağız = ölçek), `upper_arm/forearm/hand.L/R`, `thigh.L/R`, `tail`.
- Gövde ve kollar armature ile deforme edilir (yumuşak ağırlıklar); kafa, yüz
  parçaları, bacaklar ve atkı ilgili kemiğe rijit bağlıdır. Tüm parçalar ayrı,
  adlandırılmış ve Subdivision modifier'ı uygulanmamış (non-destructive) haldedir.
- Malzemeler `MAT_Panda_*`; renkler script başındaki palet sabitlerinden gelir.

## Kameralar

Zaman çizelgesindeki marker'lar kamerayı değiştirir: `Shot1_Wide` (1–100),
`Shot2_Push` (101–216), `Shot3_Wave` (217–360). Her kamera bir `*_Target`
boşluğuna Track-To ile bakar ve odak, pandanın kafasındaki `CAM_Focus_Panda`
boşluğunu izler.

## Sahne ve görünüm

- Çevre koleksiyonları: `ENV_Ground` (Geometry Nodes ile çimen yamaları ve
  çiçek dağıtımı; yoğunluk zemin öznitelikleri `grass_density`,
  `grass_height`, `flower_density` ile kontrol edilir), `ENV_Trees`,
  `ENV_Bushes`, `ENV_Bamboo`, `ENV_Rocks`, `ENV_Hills`, `ENV_Clouds`,
  `ENV_Butterflies` (pandanın arkasında uçan iki kelebek; `BFLY_*` boşluğunun
  ölçeği = `BUTTERFLY_SCALE`).
- Işıklar: `LGT_Sun_Key` (sıcak güneş), `LGT_Area_Fill`, `LGT_Area_Rim`,
  `LGT_Area_FaceFill`; gökyüzü `WORLD_PastelSky` gradyanı.
- Renk yönetimi: **Khronos PBR Neutral**, pozlama −0.5 (`VIEW_TRANSFORM`,
  `EXPOSURE`). AgX pastel yeşilleri soldurduğu için ön izleme incelemesinden
  sonra değiştirildi (`notes/review_log.md`, P2).
- Render: Cycles CPU, 12 örnek (adaptif 0.05) + OpenImageDenoise, Fast GI,
  hareket bulanıklığı 0.45. 4 çekirdekli CPU'da 1080p ≈ 24–34 sn/kare; iki
  süreç (`--start 1 --end 180 --threads 2` ve `--start 181 --end 360
  --threads 2`) paralel çalıştırılabilir.
