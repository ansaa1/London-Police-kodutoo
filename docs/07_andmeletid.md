# Etapp 7: andmeletid ja seosekontrollide vaated

Vaated on failis [`sql/005_marts.sql`](../sql/005_marts.sql). `init-db` loob need. Ingliskeelsed definitsioonid on vaadete ja veergude kommentaarides (`\d+ mart_1_crimes`). Mõisted on failis [03_andmeleping.md](03_andmeleping.md) jaotises 1. Andmelettide tõlgendused ja reeglid on allpool iga andmeleti juures.

Kõik vaated on tavalised vaated. Need näitavad päringu hetke seisu ja ükski neist ei ole materialiseeritud: materialiseerimine oleks põhjendatud ainult mõõdetud jõudlusprobleemi korral.

## Vaated

| Vaade | Küsimus | Loendusühik | Read |
|---|---|---|---|
| `mart_1_crimes` | 1. Kuritegude arv kuu, piirkonna ja liigi lõikes | kuriteokirje | kuu × politseiüksus × linnaosa × LSOA (kood, nimi) × liik, ainult esinevad kombinatsioonid |
| `mart_2_year_over_year` | 2. Muutus eelmise aasta sama kuuga: Londoni politseiüksuste lähtefailides registreeritud kuritegude aastavõrdlus | kuriteokirje | üks rida iga kaetud kuu kohta, kõik Londoni politseiüksuste kirjed, et andmelettide 1 ja 2 kuusummad klapiksid |
| `mart_3_charge_share` | 3. Süüdistuse osakaal identifikaatoriga kuritegudest | kuritegu (eristuv `Crime ID`) | kohort (kuriteo kuu) |
| `mart_4_time_to_first_outcome` | 4. Aeg esimese menetlustulemuseni | kuritegu | kohort |
| `mart_5_arrest_share` | 5. Vahistamise osakaal eesmärgi lõikes | läbiotsimine | läbiotsimise eesmärk (NULL = teadmata), kõik kuud kokku |
| `crime_outcome_summary` | abivaade andmelettidele 3 ja 4 ning vaatele `quality_negative_time_to_first_outcome` | kuritegu | üks rida `Crime ID` kohta: kuriteo kuu, seisund, esimese tulemuse kuu, ajavahe kuudes |
| `quality_unlinked_outcome` | `unlinked_outcome` seoseta tulemused (WARN) | tulemuse kuu × `Crime ID` | põhiloendur `count(DISTINCT crime_id)`, kõrval `sum(outcome_rows)` |
| `quality_negative_time_to_first_outcome` | `negative_time_to_first_outcome` negatiivsed ajavahed (WARN) | kuritegu | üks rida vastuolulise kuriteo kohta |

### Reeglid lühidalt

- **Andmelett 1.** Lugeda ridu, kus `crime_records` on kirjete arv. Kõrgem tase saadakse `SUM`-iga üle teiste veergude. Linnaosa on üks 33-st, `Outside London` või NULL (asukoht teadmata). Kuriteoliik tuleb vastavustabelist `crime_type`: tundmatu või puuduv liik on NULL (N5). Read, kus kuriteo kombinatsiooni ei esinenud, puuduvad. Kas kuu on üldse kaetud, näitab andmelett 2.
- **Andmelett 2** on Londoni politseiüksuste (Metropolitan Police Service, City of London Police) lähtefailides registreeritud kuritegude aastavõrdlus. „Kogu London” tähendab siin kõiki nende üksuste kirjeid: koguarvus on ka väljaspool Londonit (`Outside London`, 3 570) ja teadmata asukohaga (33 205) kirjed. Nii klapivad andmelettide 1 ja 2 kuusummad. Kuu on kaetud, kui selle street-fail on edukalt imporditud (`import_run`). `FAILED` import kaetust ei anna. Muutuse reeglid: mullune > 0 → muutus ja protsent; mullune kaetud, aga 0 → muutus = tänavune, protsent NULL; mullune katmata → mõlemad NULL. Protsendid on × 100 ja kahe komakohaga.
- **Andmelett 3.** Süüdistus loeb ka siis, kui see on registreeritud enne kuriteo kuud (832 kuritegu). Kuude vastuolu mõjutab ainult andmeleti 4 ajavahet. Kolm seisundit annavad kokku `crimes_with_id`: `charged` (vähemalt üks `charged`-kategooria tulemus: otsene süüdistus või kohtutulemus), `other_outcome` ja `not_recorded` (teadmata, mitte „süüdistust pole”). Tundmatu tulemuse liik ei loe tulemuseks. `charged_pct` = `charged` / `crimes_with_id` × 100. Süüdistus ≠ süüdimõistmine ≠ lahendatud.
- **Andmelett 4.** Esimene tulemus on varaseim teadaoleva liigiga tulemus. Ajavahe on täisarv kuudes, 0 = samas kuus. Keskmisse ja mediaani lähevad ainult mitte-negatiivsed ajavahed: negatiivne ajavahe on vastuolu ja loetakse eraldi. `contradictory` ja `no_outcome_recorded` on eraldi arvud. `crimes_with_outcome + contradictory + no_outcome_recorded = crimes_with_id`. Kohortide liitmiseks kasutada `months_sum / crimes_with_outcome`, mitte keskmiste keskmist. Mediaan on pidev (paarisarvu korral kahe keskmise väärtuse keskmine).
- **Andmelett 5.** Vahistamine = `Suspect arrested` (ükskõik mis põhjusel; kohtukutse ei ole vahistamine). `outcome_unknown` = tulemus puudub, `Article found - Detailed outcome unavailable` või väärtus, mida vastavustabelis pole (formaati ei eeldata). `arrest_pct` = `arrests` / `searches` × 100. Nimetaja on kõik läbiotsimised, ka teadmata tulemusega (väljade leping). Praegu annab teadaoleva tulemusega nimetaja kahe komakohani ümardatult sama tulemuse (19,54%), sest teadmata tulemusi on 57.
- **`unlinked_outcome`.** Tulemus, mille `Crime ID`-d kuritegude tabelis pole. Kui kuritegu hiljem laaditakse, kaob rida vaatest.
- **`negative_time_to_first_outcome`.** Sama loogika mis andmeletis 4 (abivaade). `count(*)` = andmeleti 4 `contradictory` summa.

## Ristkontrollid (7.8)

Fail [`sql/checks/marts_crosscheck.sql`](../sql/checks/marts_crosscheck.sql). `init-db` seda ei rakenda. Iga rida on üks kontroll, kus oodatud ja tegelik väärtus peavad võrduma. Osa 1 kehtib iga andmestiku korral, sest iga arv arvutatakse teist, sõltumatut teed pidi. Osa 2 võrdleb profileerimise arvudega ([02_profileerimine.md](02_profileerimine.md)).

**Tulemus 2026-12-07** (eraldi Compose projekti ajutine andmebaas, kõik 98 kuufaili korduvkirjete reegli parandusega koodiga imporditud): **36/36 klapivad.** Varasem tulemus 2026-12-06 (`check_stage7`, vana koopiareegel) oli samuti 36/36, andmeleti 1 kogusumma oli siis 2 210 264.

Päring töötab järjestikuselt (`SET max_parallel_workers_per_gather = 0`). Paralleelsete töötajatega ületab see Dockeri vaikimisi 64 MB `/dev/shm`-i. 256 MB-ga see töötas, aga samades tingimustes oli aeglasem: paralleelselt 201 s ja 237 s, järjestikuselt 129 s (Docker Desktop macOS-il, hosti koormus 4–5). Lõplik käivitus repo failiga, mis töötab järjestikuselt: 36/36, 81 s. Seepärast jäi `shm_size` Compose'i lisamata.

| Kontroll | Oodatud | Tegelik |
|---|---|---|
| 1 ↔ 2: kuud, kus andmeleti 1 summa ≠ andmelett 2 | 0 | 0 |
| Andmelett 1 kokku = read tabelis `crime` = aktiivsete street-importide `rows_loaded` = P1 ID-ga read 2 238 215 − korduvkirjed 77 457 | 2 160 758 | 2 160 758 |
| Andmeleti 2 muutus = kuu ridade vahe, arvutatud otse tabelist | 0 erinevat kuud | 0 |
| Andmelett 3: kuriteod = eristuvad ID-d (P2) | 2 141 607 | 2 141 607 |
| Andmelett 3: süüdistus = `EXISTS` päring (P9) | 222 593 | 222 593 |
| Andmelettide 3 ja 4 nimetajad ja teadmata kohordi kaupa | 0 erinevust | 0 |
| Andmelett 4: tulemusega kuriteod (`DISTINCT ON`, sõltumatu) | 1 445 363 | 1 445 363 |
| Andmelett 4: kuude summa (`age()`, sõltumatu) | 1 736 940 | 1 736 940 |
| Andmelett 4: vastuolulised = `negative_time_to_first_outcome` = P11 | 832 | 832 |
| P11 jaotus: 0 / 1 / 2–3 / 4–6 / 7–12 / > 12 kuud | 606 523 / 451 862 / 280 767 / 79 795 / 21 382 / 5 034 | sama |
| P11: keskmine ja mediaan kõigi kohortide peale | 1,2 ja 1 | 1,2 ja 1 |
| P4: tulemusega kuriteod (sh vastuolulised) | 1 446 195 | 1 446 195 |
| `unlinked_outcome`: seoseta ID-d ja read (P4) | 24 032 ja 33 556 | 24 032 ja 33 556 |
| Andmelett 2: kuud, kus on muutus (alates 2015-06) | 24 | 24 |
| Andmelett 5: läbiotsimised, eesmärk teadmata (V11), `Article found` (P13) | 302 623, 86 467, 57 | sama |
| Kohordi mitmetähenduslikkus: ID mitmes kuus | 0 | 0 |
| Liitmine: seisundid (3), rühmad (4), tulemused (5) annavad kokku nimetaja | 0 erinevust | 0 |

## Näidisväljundid (2026-12-07, parandatud korduvkirjete reegliga)

**Andmelett 1:** 880 651 rida, 36 kuud, 6 907 LSOA-d. Linnaosa tasemel on Londoni linnaosades 2 123 983 kirjet, `Outside London` 3 570 ja teadmata asukohaga 33 205 kirjet.

| month | police_force | borough | lsoa_code | lsoa_name | crime_type | crime_records |
|---|---|---|---|---|---|---|
| 2017-05-01 | Metropolitan Police Service | Westminster | E01033595 | Westminster 013E | Other theft | 145 |
| 2017-05-01 | Metropolitan Police Service | Westminster | E01033595 | Westminster 013E | Shoplifting | 123 |

**Andmelett 2:**

| month | crime_records | prev_year_month | prev_year_crime_records | change | change_pct |
|---|---|---|---|---|---|
| 2015-05-01 | 58 956 | 2014-05-01 | NULL | NULL | NULL |
| 2015-06-01 | 60 418 | 2014-06-01 | 56 701 | 3 717 | 6,56 |
| 2017-05-01 | 68 485 | 2016-05-01 | 63 698 | 4 787 | 7,52 |

Enne parandust loeti kuriteokirjeid kaks korda, kui lähtefail kordas kirjet teise `Last outcome category` väärtusega. Siis oli 2017-05 näitaja 69 070 vs 65 196, muutus +5,94%.

**Andmelett 3** (andmelettide 3 ja 4 arvud parandusest ei muutunud, sest nende ühik on eristuv `Crime ID`):

| cohort_month | crimes_with_id | charged | other_outcome | not_recorded | charged_pct |
|---|---|---|---|---|---|
| 2014-06-01 | 56 320 | 6 764 | 32 512 | 17 044 | 12,01 |
| 2016-06-01 | 61 768 | 6 210 | 37 440 | 18 118 | 10,05 |
| 2017-05-01 | 67 587 | 3 172 | 15 320 | 49 095 | 4,69 |

**Andmelett 4:**

| cohort_month | crimes_with_id | crimes_with_outcome | months_sum | avg_months | median_months | contradictory | no_outcome_recorded |
|---|---|---|---|---|---|---|---|
| 2014-06-01 | 56 320 | 39 276 | 43 914 | 1,12 | 1 | 0 | 17 044 |
| 2016-06-01 | 61 768 | 43 624 | 56 142 | 1,29 | 1 | 26 | 18 118 |
| 2017-05-01 | 67 587 | 18 492 | 0 | 0,00 | 0 | 0 | 49 095 |

**Andmelett 5** (kõik 10 gruppi):

| object_of_search | searches | arrests | other_outcome | outcome_unknown | arrest_pct |
|---|---|---|---|---|---|
| Controlled drugs | 134 843 | 22 036 | 112 774 | 33 | 16,34 |
| NULL (eesmärk teadmata) | 86 467 | 16 917 | 69 550 | 0 | 19,56 |
| Articles for use in criminal damage | 77 222 | 19 103 | 58 097 | 22 | 24,74 |
| Firearms | 2 136 | 542 | 1 594 | 0 | 25,37 |
| Stolen goods | 968 | 315 | 651 | 2 | 32,54 |
| Anything to threaten or harm anyone | 588 | 82 | 506 | 0 | 13,95 |
| Article for use in theft | 287 | 107 | 180 | 0 | 37,28 |
| Offensive weapons | 107 | 27 | 80 | 0 | 25,23 |
| Evidence of offences under the Act | 3 | 0 | 3 | 0 | 0,00 |
| Fireworks | 2 | 1 | 1 | 0 | 50,00 |

**Seosekontrollid:** seoseta tulemusi on 24 032 ID-d ja 33 556 rida (tulemuse kuud 2014-06…2017-05). Negatiivse ajavahega kuritegusid on 832 (kuni −13 kuud). Kõik 832 on andmeletis 3 seisundis `charged`.

## Jõudlus

Mõõdetud `check_stage7`-s, täisandmetel, ilma muu koormuseta, `EXPLAIN ANALYZE SELECT * FROM <vaade>`:

| Vaade | Lihtsa `crime_id` indeksiga | Katva indeksiga |
|---|---|---|
| `mart_1_crimes` | 5,8 s | 5,2–7,2 s |
| `mart_2_year_over_year` | 0,4 s | 0,4 s |
| `mart_3_charge_share` | 28,7 s | 3,0–3,2 s |
| `mart_4_time_to_first_outcome` | 25,9 s | 3,9–4,1 s |
| `mart_5_arrest_share` | 0,06 s | 0,03–0,09 s |
| `quality_unlinked_outcome` | 1,3 s | 1,2–1,4 s |
| `quality_negative_time_to_first_outcome` | 23,5 s (paralleelse koormuse ajal 160 s kuni üle 37 min) | 3,5–3,9 s |

Põhjus: abivaate ühendus loeb mõlemat tabelit `crime_id` järjekorras. Lihtsa indeksi korral tähendas see 742 MB tabeli lugemist juhuslikus järjekorras. Katvas indeksis on ka `month` (tulemustel lisaks `outcome_type`), nii et piisab ainult indeksi lugemisest (`Heap Fetches: 0`). Märkus: `count(*)` vaatest ei ole sobiv mõõtmisviis, sest planeerija jätab siis kasutamata `LEFT JOIN`-i ära.

### Mõõtmine 2026-12-07: kitsaskohad ja võimalused

Tingimused: Docker Desktop macOS-il (8 CPU, Dockeril 3,8 GB mälu), PostgreSQL 18 vaikeseadetega (`shared_buffers` 128 MB). Samad 98 faili mõlemas eraldatud ajutises andmebaasis. Hosti koormus 3–7, seega ajad on mürarikkad. Võrdlesin korduskäivitusi ja ootasin enne mõõtmist, kuni autovacuum lõpetab.

| Mõõdetud | Tulemus | Põhjus (`EXPLAIN (ANALYZE, BUFFERS)`) |
|---|---|---|
| Esimene import, 98 faili | 328 s enne, 309 s pärast parandusi (suunav: hosti koormus kõikus ja korraga muutus mitu asja) | Laadimine võtab umbes 80% ajast. Ühe kuufaili COPY võttis `crime_id` indeksiga 5,5 s, ilma selleta 0,99 s. Indeks (263–349 MB) on palju suurem kui `shared_buffers`, juhusliku järjekorraga võtmete lisamine loeb lehti kettalt. Võõrvõti ei olnud põhjus |
| Lugemine ja valideerimine, 36 street-faili | lugemine ~10,5 s, valideerimine ~16 s, enne ja pärast sama | CSV lugemise kiirtee (jutumärkideta rida jagatakse komadest) kiirendas ühe faili ridade lugemist 1,7–5 korda, kogu impordis paar sekundit |
| Aruanne (`report --run`, `report --month`) | 0,4–0,7 s | Kitsaskohta pole. `report_import` loeb iga aktiivse impordi read ühe korra |
| Andmelett 1 linnaosa kaupa vaate kaudu (`GROUP BY month, borough`) | 5,8–7,8 s | Vaade arvutab kõigepealt kõik 880 651 detailrida (sorteerimine osaliselt kettale) ja liidab need seejärel 1 260 reaks. Otse tabelist `crime` võtab sama päring 0,1–0,3 s |
| Andmeletid 3 ja 4 ühe kohordi kohta (`WHERE cohort_month = …`) | 3–16 s (mürarikas), plaanis ~3,5–4,8 s | Kuu filter rakendub alles pärast grupeerimist: loetakse kõik 2 160 758 kuriteo ja 1 947 046 tulemuse indeksikirjet ning 2 083 265 grupeeritud rida visatakse filtriga ära |

Võimalused, rakendamata (materialiseerimine välja arvatud):

- **Laadimine:** suurem `shared_buffers` Compose'is, et `crime_id` indeksid mahuksid mällu. Või esimesel massilaadimisel indeksid eemaldada ja pärast uuesti luua. Katvad indeksid on vajalikud andmelettide 3–4 jaoks, seega neid päriselt eemaldada ei saa.
- **Andmelett 1 linnaosa tasemel:** eraldi vaade, mis grupeerib otse tabelist `crime` kuu, politseiüksuse, linnaosa ja liigi järgi.
- **Andmeletid 3–4 ühe kuu kohta:** kuu filter enne grupeerimist. Võimalik, sest ID on alati ühes kuus. Näiteks parameetriga funktsioon või päring, mis filtreerib kuriteod enne seostamist.
- **Viitetabelite `ANALYZE`:** `init-db` analüüsib nüüd viitetabeleid (`crime_type`, `outcome_type`, `search_outcome`), sest autovacuum ei analüüsi nii väikeseid ja harva muutuvaid tabeleid kunagi. Mõju päringuplaanidele ei ole mõõdetud.

## Teadaolevad piirangud

- **Hilised kohordid (andmeletid 3 ja 4).** Hiljutistel kohortidel on olnud vähem aega tulemuse saamiseks. Nende väiksemat süüdistuse osakaalu ja lühemat keskmist aega tuleb tõlgendada koos jälgimisaja erinevusega (2017-05: 4,69% ja 0,00 kuud; tavaline kuu 10–12% ja 1,1–1,4 kuud). Kohtutulemused puuduvad 2017-04 ja 2017-05 (P9), aga süüdistuse arvu see ei mõjuta, sest igal kohtutulemusega kuriteol on ka otsene süüdistuse rida.
- **Andmeleti 1 kogusumma ≠ andmeleti 3 nimetaja**, sest loendusühikud on erinevad (kirje vs kuritegu, P2). 2 160 758 vs 2 141 607.
- **Andmelett 2 ei ole geograafilise Londoni arv.** See on Londoni politseiüksuste lähtefailides registreeritud kuritegude aastavõrdlus. Koguarv sisaldab ka väljaspool Londonit (3 570) ja teadmata asukohaga (33 205) kirjeid, kokku 1,7%. Nii klapivad andmelettide 1 ja 2 kuusummad. Geograafilise Londoni arvu saab andmeletist 1, kui jätta välja `Outside London` ja vajadusel ka NULL-linnaosa.
- **Andmelett 5:** väikestes gruppides (Fireworks 2, Evidence 3 läbiotsimist) ei ole osakaal usaldusväärne. Identsed read on eraldi läbiotsimised (eeldus: rea ID-d pole, P5). Esimene kuu (2015-03) on osaline, aga andmelett ei jaga kuude kaupa.
- **Kohort:** kui sama `Crime ID` peaks kunagi esinema mitmes kuus, on kuriteo kuu varaseim. Praegu on selliseid ID-sid 0 (ristkontroll).
- **Jõudlus pärast kuuimporte:** index-only scan vajab visibility map'i. Seni, kuni autovacuum seda pole uuendanud, loetakse uute kuude lehti tabelist (ainult neid, mitte kogu tabelit). **Hinnang, mitte mõõtmine:** PostgreSQL-i vaikeseadete järgi käivitub autovacuum pärast umbes 20% uute ridade lisandumist, mis praeguse keskmise kuumahu juures teeks ~7 kuuimporti. Hinnang põhineb neil eeldustel ega kirjelda kindlat hooldusgraafikut. Uuendamise tegelikku aega ei mõõdetud.
