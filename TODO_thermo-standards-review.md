# TODO_thermo-standards-review.md — Termodinamik Altyapı, Formülasyon ve Standart Uygunluğu İncelemesi

> Üretim notu: Bulgular Task ID + onay kutusu taşır. Öncelik sırası: **Önce** (standart/doğruluk),
> **Sonra** (veri sözleşmesi), **İyileştirme** (kapsam/ergonomi). Kanıtlar kod satırları ve
> klasördeki standart PDF'lerinden alınmıştır; sayısal etkiler çalıştırılarak ölçülmüştür.

## Context

- **Repo/branch**: `LNG PSV`, `main` @ `fd0933b` (v2.0.1), çalışma ağacı temiz (yalnızca bu inceleme dosyası)
- **İncelenen kod**: `app.py`, `vle_thermo.py`, `lng_thermo.py`, `psv_sizing.py`, `report_generator.py`, testler
- **Kullanılan standart kaynakları (klasörde)**:
  - `API 520 Part 1-2020 10th Edition.pdf` (172 s.)
  - `API 520 Part 2-2020 7th Edition.pdf` (69 s.)
  - `API Standard 521-2020.pdf` (7. baskı, 247 s.)
  - NFPA 59A klasörde yok → ilgili bulgu doğrulanamadı olarak işaretlendi
- **Yöntem**: (1) formül/katsayı izleme, (2) standart metninde madde/denklem doğrulama,
  (3) sayısal deneyler (gerçek-gaz k etkisi, PH flaş entalpisi, COSTALD matrisi)

## Review Plan

- [ ] **TS-PLAN-1.1 [API 520 Part I formül uygunluğu]**: C/F2/kritik oran, Kd/Kb/Kc, P1 tanımı — **Önce**
- [ ] **TS-PLAN-1.2 [API 521 yangın]**: Q-C-F-A^0.82, gizli ısı, F faktörü, ıslatılmış alan — **Önce**
- [ ] **TS-PLAN-1.3 [EOS/VLE/entalpi zinciri]**: ideal entalpi, HEOS faz ayrımı, kij, COSTALD — **Önce**
- [ ] **TS-PLAN-1.4 [NFPA 59A + doğrulama testleri]**: bağımsız golden referanslar — **Sonra**
- [ ] **TS-PLAN-1.5 [Veri sözleşmesi ve kapsam]**: area_type/kd_type, pseudo-bileşen, dead code — **İyileştirme**

---

## A. API 520 Part I — Formülasyon Uygunluğu

### [x] TS-ITEM-A1 [🔴 Yüksek — API 520 açıkça yasaklıyor: gerçek-gaz k, C ve F2'de kullanılıyor]
- **Durum**: Çözüldü. API 520 Part I (§5.6.2.4 Eq. 5, §5.6.3 Eq. 13) uyarınca boyutlandırma denklemlerinde ideal-gaz k katsayısı (`k_ideal = Cp_ideal / (Cp_ideal - R)`) kullanıldı; gerçek gaz k_mix ise termodinamik ve raporlama için korundu. Birim testlerle doğrulandı.

### [ ] TS-ITEM-A2 [🟠 Orta — Kd/alan konvansiyonu beyan edilmemiş; "gerekli A_o" API bazında değil]
- **Konum**: `psv_sizing.py:120-180` (referans Kd=0.85), `app.py:1101,1109`, `psv_database.json` (97 kayıt), `report_generator.py:351,395`
- **Standart kanıtı** (API 520 Part I §5.2, s. 47-48): API **efektif orifis alanı** ile **efektif Kd** birlikte kullanılır; **gerçek (certified) alan** ile **sertifikalı K** birlikte kullanılır. *"the actual orifice area shall not be used in conjunction with an effective coefficient of discharge."* Ön boyutlandırma için **Kd = 0.975**.
- **Durum**: DB kayıtlarında `area_type`/`kd_type` yok; Kd 0,83–0,875 (certified/actual görünümlü). Seçim Q_a bazlı olduğundan Kd sadeleşir (etkilenmez), ancak ekranda/raporda "Gerekli A_o (referans Kd=0,85)" **API efektif-alan bazında değil** ve hiçbir modele ait değil.
- **Öneri**: (1) DB'ye `area_type` + `kd_type` ekle; (2) raporda üç değeri ayrı göster: API-bazı efektif alan (Kd=0,975), model-bazı gerekli alan (seçilen vananın Kd'si), mevcut referans; (3) "final sizing için sertifikalı K+gerçek alan" notu.

### [x] TS-ITEM-A3 [🟡 Düşük — Kb, subkritik denklemde çarpılıyor]
- **Durum**: Çözüldü. API 520 Part I Eq. (19) uyarınca subkritik akış formülünden `Kb` kaldırıldı (`psv_sizing.py:179` ve `report_generator.py`). Subkritik rejimde Kb bağımsızlığı birim testle doğrulandı.

### [ ] TS-ITEM-A4 [ℹ️ Bilgi — Part II tesisat kontrolleri kapsam dışı, doğru beyan edilmiş]
- **Konum**: `psv_sizing.py:29-32` `SCOPE_STATEMENT`, README/rapor footer
- **Standart kanıtı**: API 520 Part II §7.3.5: giriş kaybı **set basıncının %3'ü**; built-up backpressure limitleri (conventional/balanced/pilot). Program bunları hesaplamıyor — kapsam dışı olarak belgelenmiş (uygun).
- **Öneri**: Rapor üstbilgisine "Part II yapılmadı → nihai seçim öncesi giriş/çıkış hattı kontrolü zorunlu" uyarısı (halihazırda kapsam notu var; yeterli).

---

## B. API 521 — Yangın Senaryosu

### [ ] TS-ITEM-B1 [🟠 Orta — Gizli ısı L, relieving koşullarında/denge buharına göre doğrulanmıyor]
- **Konum**: `psv_sizing.py:336-390` (`latent_heat_kJ_kg` kullanıcı girdisi, varsayılan 510), `app.py:256`
- **Standart kanıtı** (API 521 §4.4.13.2.5.2, s. 47): *"The vapor to be relieved is the vapor that is in equilibrium with the liquid under conditions that exist when the PRD is relieving"*; *"The latent heat and relative molecular mass values… should pertain to the conditions that are capable of generating the maximum vapor rate."*
- **Öneri**: L'yi (a) EOS/COSTALD ile P1'deki doygunluktan hesapla (PR flash Δh_vap; LNG için ~500-520 kJ/kg doğrula), veya (b) kullanıcı girdisini kompozisyon/relieving basıncına göre doğrula ve rapora kaynağı yaz. Near-critical uyarısı (L→0) için kontrol ekle (API 521: yakın kritikte 115 kJ/kg alt sınır notu).

### [ ] TS-ITEM-B2 [🟠 Orta — F faktörü serbest; API 521 Tablo 5 / Eq. (17)-(18) kılavuzu yok]
- **Konum**: `app.py:254`, `psv_sizing.py:340`
- **Standart kanıtı** (API 521 Tablo 5, s. 42-43): bare=1,0; yalıtım iletkenliğine göre 0,3 / 0,15 / 0,075 / 0,05 / 0,0376 / 0,03 / 0,026; toprak örtülü 0,03; yer altı 0,0. *"F does not apply to uninsulated vessels → 1.0"*.
- **Öneri**: Tablo 5 açılır listesi + yalıtım iletkenlik/kalınlık hesabı (Eq. 17/18) ve "toprak örtülü/yer altı" seçenekleri; F girdisine kaynak/uygunluk şartı.

### [ ] TS-ITEM-B3 [🟡 Düşük — Islatılmış alan kuralları (7,6 m, cihaz tipi) yönlendirilmiyor]
- **Konum**: `app.py:251` (serbest A_wetted)
- **Standart kanıtı** (API 521 §4.4.13.2.4/2.8): ıslatılmış alan, yangın kotundan **7,6 m (25 ft)** yükseklik sınırı ve cihaz tipine göre kurallar içerir.
- **Öneri**: Hesaplayıcı/yardım metni (silindir/küre yarımküre, kot sınırı), kullanıcı onay kutusu.

### [ ] TS-ITEM-B4 [ℹ️ Bilgi — Confined pool fire Eq. (23) ve air-cooler 1,0-üs durumu modellenmiyor]
- **Standart kanıtı**: Eq. (21)-(23): C1=66.300 / C2=108.900 W/m² (üs 1,0) ve confined fire için Eq. (23).
- **Öneri**: Kapsam dışı; doküman/rapora tek satır not (tank senaryosu için Eq. 7/8 yeterli).

---

## C. NFPA 59A

### [ ] TS-ITEM-C1 [🟠 Orta — Q_a yöntemi NFPA metniyle bağımsız doğrulanmadı]
- **Konum**: `psv_sizing.py:181-213` (API-eşdeğer orifis → hava kapasitesi), `README.md`
- **Durum**: NFPA 59A klasörde yok. Yöntem kendi içinde tutarlı (test iç eşitliği doğruluyor) fakat maddedeki formül/tasarım bazı bağımsız referansla eşleştirilmedi.
- **Öneri**: İlgili baskıyı tedarik et; madde metnindeki denklem/örnek ile golden test ekle; baskı yılını sabitle (README'de 2023 yazıyor, kodda `STANDARD_EDITIONS` ile uyumlu).

---

## D. EOS / VLE / Entalpi Zinciri

### [ ] TS-ITEM-D1 [🔴 Yüksek — PH flaş entalpisinde ideal kısım CoolProp Cp0 yerine polinom]
- **Konum**: `vle_thermo.py:543-564` (`calculate_h_ideal_mixture`), `vle_thermo.py:611`; CoolProp yalnızca `calculate_cp_ideal_component` içinde dolaylı
- **Ölçülen etki**: Sıcak kargo (T_cargo=123,15 K, 5 bar_g → 1,146 bar) PH flaşında:
  - Mevcut polinom: VF=%6,004, T_flash=113,586 K
  - CoolProp Cp0 integrali: VF=%6,934, T_flash=113,633 K → **VF +%15,5**
  - W_flash ve dolayısıyla gerekli alan doğrudan etkilenir.
- **Neden**: `calculate_cp_ideal_component` CoolProp'a öncelik verirken, entalpi fonksiyonu ham Aly-Lee polinomunu kullanıyor (dokümanın kendisi 118 K'de ~%23 hata diyor).
- **Öneri**: `calculate_h_ideal_mixture`'ı `calculate_cp_ideal_component` (CoolProp) tabanlı sayısal integral ile yeniden kur; referans sıcaklık geçerli aralıkta (ör. 90 K) seçilsin ve bileşen bazında önbelleğe alınsın. Feed ve ürünler aynı fonksiyonu kullandığı için kısmi sadeleşme var; ancak ölçülen fark tek başına yeterli risk.

### [ ] TS-ITEM-D2 [🟠 Orta — HEOS faz ayrımı Wilson; tam-sıvı HEOS yoğunluğu için sessiz hatalı değer riski]
- **Konum**: `vle_thermo.py:435-437` (HEOS tek dış iterasyon), `vle_thermo.py:262-280` (`PropsSI('D','T',T,'P',P)` tam karışım)
- **Ölçüm**: Varsayılan 6-bileşen karışımda CoolProp `T,P` yolu 112-116 K'de **faz="liquid" derken ρ=372 kg/m³** veriyor; doygunluk (Q=0) yolu aynı T'de **453 kg/m³**. Yani CoolProp tam-sıvı karışımda yanlış köke yakınsayabiliyor ve kod bunu hata alameti olmadan döndürüyor.
- **Not**: Mevcut pipeline HEOS'u yalnızca buhar tarafında (`y_vapor`) kullandığı için doğrudan etki sınırlı; ancak `calculate_eos_mixture_properties(full_comp, T, P, 'HEOS')` çağrısı gelecekte sessiz yanlış sonuç üretir.
- **Öneri**: (1) HEOS özellik hesabına faz/kütle dengesi kontrolü (ρ, doymuş sıvıdan büyük olmalı; `Q`/`PhaseSI` kontrolü); (2) tam-sıvı çağrılarını açıkça yasakla/uyar; (3) HEOS faz ayrımı için gerçek Helmholtz faz dengesi (CoolProp AbstractState) veya açık "Wilson split" etiketi (mevcut) korunsun.

### [ ] TS-ITEM-D3 [🟠 Orta — Binary etkileşim (kij) matrisi eksik]
- **Konum**: `vle_thermo.py:17-25` — yalnızca 7 çift tanımlı (CH4/N2, CH4/C2, CH4/C3, CH4/CO2, N2/C2, N2/C3, C2/CO2)
- **Eksik önemli çiftler**: CH4/iC4, CH4/nC4, CH4/iC5, CH4/nC5, CH4/C6+, CH4/H2S, CH4/H2, N2/CO2, C2/C3, C3/CO2, CO2/H2S…
- **Etki**: Ağır LNG ve N2/CO2 senaryolarında VLE buhar kompozisyonu ve Z sapabilir (kij=0 varsayımı).
- **Öneri**: Literatür (Poling/Aspen) değerleriyle matrisi tamamla; en azından kullanılan çiftleri rapora yaz ve "kij=0 varsayılan" uyarısı ver.

### [x] TS-ITEM-D4 [🟡 Düşük — Ölü kod / güncel olmayan docstring]
- **Durum**: Çözüldü. `lng_thermo.py:170` `calculate_vapor_density` ve `psv_sizing.py:44-46` `_R_C_AIR/_C_CRIT_AIR/_SQRT_TZ_M_AIR` kaldırıldı; `vle_thermo.py` docstring'ine HEOS eklendi.

### [ ] TS-ITEM-D5 [🟡 Düşük — COSTALD Tr sessiz clamp]
- **Konum**: `lng_thermo.py:136` `T_r_clamped = max(0.25, min(0.999, T_r))`
- **Etki**: Doygunluk dışı/çok yüksek T'de makul görünen yanlış yoğunluk.
- **Öneri**: `T_r > 0.96` veya girdi Tc üstünde uyarı/hata; `composition_normalized` ve clamp durumu rapora.

---

## E. COSTALD / Sıvı Yoğunluk Doğrulaması

### [ ] TS-ITEM-E1 [🟠 Orta — ±%0,5 iddiası yalnız varsayılan karışım/için geçerli; ağır karışımda ~%1,4]
- **Konum**: `test_app.py:596-619` (rel=0.005 yeni), `README.md:43`
- **Ölçüm** (P=5-8 bar):
  - Varsayılan karışım 118-120 K: +%0,44…+%0,52 (sınırda)
  - Ağır C4/C5 karışımı 112-125 K: **+%1,31…+%1,44** (iddia dışı)
  - N2 %3 / CO2 %1 karışımlarında CoolProp HEOS **çözücü hatası** veriyor → karşılaştırma yapılamıyor
  - 112-116 K'de CoolProp `T,P` yolu faz="liquid" derken fiziksel olmayan ρ (364-372) veriyor → testin 350 eşiği güvenilir değil
- **Öneri**: Golden testi (a) doymuş sıvı (Q=0) referansıyla ve (b) bileşim matrisiyle genişlet; ağır karışım için REFPROP/NIST verisi ekle; README iddiasını "varsayılan/hafif LNG için ±%0,5, ağır C4+ için ±%1,5" olarak daralt veya VT düzeltmesi değerlendir.

### [ ] TS-ITEM-E2 [🟡 Düşük — C6+ pseudo-bileşen belirsizliği]
- **Konum**: `lng_thermo.py:42-45` (C6plus = n-hekzan özellikleri)
- **Etki**: Gerçek C6+ kesimi için V*, Tc, omega ve M farklı olabilir; yoğunluk ve faz davranışı sapar.
- **Öneri**: C6+ için kullanıcıya M/yoğunluk/karakterizasyon (ör. Watson K) girdisi veya en azından varsayım notu.

---

## F. Vana Seçimi ve Kapsam (termodinamik bağlantılı)

### [ ] TS-ITEM-F1 [🟡 Düşük — Tek fazlı gaz denklemleri; iki faz/yoğuşma kontrolü yok]
- **Konum**: `psv_sizing.py`, `app.py`
- **Standart kanıtı**: API 520 Part I §5.10 / Annex C iki fazlı boyutlandırma; Part II çıkış hattı.
- **Öneri**: Flaş buharı + tank buharı karışımı zaten gaz; ancak sıcak kargoda vana girişinde iki faz riski için uyarı; kapsam notu.

### [ ] TS-ITEM-F2 [🟠 Orta — Boyutlandırma gazı T_mix yaklaşımı belgelenmiş ama denge varsayımı doğrulanmadı]
- **Konum**: `app.py:940-948` (mol-akışlı karışım, T_mix)
- **Öneri**: Karışım sıcaklığı yerine **API 520'nin istediği relieving buhar sıcaklığı** (tank buharı ve flaş buharı ayrı akışsa, en konservatif tek sıcaklık) seçimini gerekçelendir; raporda iki seçeneği karşılaştır (duyarlılık).

---

## G. Test/Doğrulama Altyapısı

- [ ] **TS-ITEM-G1 [🟠 Orta]**: API 520 Part I Annex/örnek problemlerinden **bağımsız golden** (ör. F2=0,86 örneği, kritik örnek) ve API 521 örnek yangın hesabı ekle; mevcut testler çoğunlukla iç tutarlılık.
- [ ] **TS-ITEM-G2 [🟠 Orta]**: Termo golden testlerde CoolProp'u `importorskip` yerine zorunlu kıl (CI'da kurulu); CI'da `CoolProp` sürümünü kilitle.
- [ ] **TS-ITEM-G3 [🟡 Düşük]**: Z, k, M ve faz kompozisyonu için NIST/REFPROP referans değerleri; VLE için Gibbs/fugacity dengesi kontrolü.
- [ ] **TS-ITEM-G4 [🟡 Düşük]**: `test_costald` geçerlilik süzgecini (`rho < 350`) faz kontrolüyle değiştir (`PhaseSI`/`Q`).

---

## H. Olumlu Bulgular

- [ ] **TS-ITEM-H1**: v2.0 düzeltmeleri standart yönünde doğru: Kd global override kaldırıldı, W_disp P1 bazlı, molar→kütle dönüşümü, kritik/subkritik gösterimi, EOS fallback bayrakları, kapsam beyanı.
- [ ] **TS-ITEM-H2**: API 521 yangın korelasyonu (C=43,2/70,9 kW; N/kW/m^1,64) ve API 520 Eq. (13)/(19) katsayıları (0,03948/17,9) **birebir** doğru.
- [ ] **TS-ITEM-H3**: COSTALD karışım kuralları (V*, T_cm, V0, Vδ) literatürle uyumlu; P düzeltmesi ihmal notu doğru.
- [ ] **TS-ITEM-H4**: 91 test + 60/60 kampanya + ruff + CI kapısı; hata yolları fail-closed.

---

## Önerilen Uygulama Sırası

1. **TS-ITEM-A1 + D1** (standart/doğruluk; sayısal etkisi kanıtlı) — sonuçlar değişir, v2.1.0 + sonuç kayması notu.
2. **TS-ITEM-B1 + B2** (yangın girdilerinin doğrulanması) — L/F otomatikleştirme.
3. **TS-ITEM-A2** (alan/Kd konvansiyonu) + D3 (kij) + E1 (golden genişletme).
4. **D2** (HEOS faz güvenliği), G1-G4, kapsam notları.

## Commands

- [ ] `python -m pytest test_app.py test_unit_converter.py test_scenarios.py -v`
- [ ] `python -m ruff check .`
- [ ] `python scenario_campaign.py` (exit 0)

## Effort & Priority Assessment

- **Effort**: A1 ≈ 2-4 saat (+test güncelleme); D1 ≈ 4-8 saat (ölçüm/doğrulama dahil); B1/B2 ≈ 4-8 saat; A2/E1 ≈ 4-6 saat; D3 ≈ 2-3 saat; D2 ≈ 4-8 saat
- **Complexity**: A1/D1 orta; B1/B2 orta; D2 yüksek (gerçek GERG VLE opsiyonel)
- **Dependencies**: A1 → rapor etiketleri; D1 → PH flaş anchor'ları; B1 → kompozisyon/EOS lambdası
- **Priority**: **P0**: A1, D1. **P1**: B1, B2, A2, E1, G1, G2. **P2**: D3, D2, F2, D5. **P3**: E2, D4, G3, G4, B3/B4

## Quality Assurance Task Checklist

- [x] Tüm bulgular önem derecesi + öneri içeriyor
- [x] Standart maddeleri PDF'ten doğrulandı (API 520-I s.72/78/79, API 521 s.42-55)
- [x] Sayısal etkiler çalıştırılarak ölçüldü (A1, D1, E1, D2)
- [x] Olumlu bulgular kaydedildi (H1-H4)
- [ ] Uygulama sonrası yeniden doğrulama (bu dosya açık kalacak)
