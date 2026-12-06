# Etapp 2: profileerimine

_Alustatud 2026-12-05. Faktid etapi 3 otsuste jaoks (andmeleping, kvaliteedikataloog, DDL). Iga leid on kujul **leid → mõju → otsus/sisend**._

**Jälg:** kõik numbrid tulevad märkmikust [`notebooks/02_profiling.ipynb`](../notebooks/02_profiling.ipynb), kus on kood ja väljundid koos. Leiud on seal kontrollitud `assert`-lausetena, nii et uuesti käivitamine kas kinnitab need või kukub läbi.

## Samm 1: failide füüsiline kuju

**Kood ja väljundid:** märkmiku jaotis „Samm 1: failide füüsiline kuju” (baidiskaneerimine, päised, näidisread, leidude kontroll).

**Meetod:** kogu fail loetakse baitide kaupa rida rea haaval ilma dekodeerimise ja CSV-parsimiseta, et ükski parser ei teeks varjatud eeldusi. Päis loetakse moodulis `csv`. Esimene läbivaatus tehti shellis (`file`, `xxd`, `grep`, `wc -l`). See andis samad numbrid, aga jälge ei jätnud, seega tehti sama uuesti märkmikus.

| Omadus | `london-street.csv` | `london-outcomes.csv` | `london-stop-and-search.csv` |
|---|---|---|---|
| Suurus | 680,5 MB | 463,9 MB | 61,8 MB |
| Füüsilisi ridu (`wc -l`, koos päisega) | 2 946 480 | 1 947 051 | 302 624 |
| Kodeering | ASCII (0 mitte-ASCII baiti kogu failis) | ASCII | ASCII |
| BOM | puudub | puudub | puudub |
| Reavahetus | `\n` (LF), CRLF puudub | LF | LF |
| Eraldaja | koma | koma | koma |
| Jutumärkidega välju | 54 rida (`"On or near High Road, Ickenham"`) | 24 rida | 0 |
| Viimane rida lõpeb reavahetusega | jah | jah | jah |
| Veerge | 12 | 10 | 15 |

**Päised:**

- **street:** `Crime ID, Month, Reported by, Falls within, Longitude, Latitude, Location, LSOA code, LSOA name, Crime type, Last outcome category, Context`
- **outcomes:** `Crime ID, Month, Reported by, Falls within, Longitude, Latitude, Location, LSOA code, LSOA name, Outcome type`
- **stop-and-search:** `Type, Date, Part of a policing operation, Policing operation, Latitude, Longitude, Gender, Age range, Self-defined ethnicity, Officer-defined ethnicity, Legislation, Object of search, Outcome, Outcome linked to object of search, Removal of more than just outer clothing`

### Leiud

| # | Leid | Mõju | Sisend etapile 3 |
|---|---|---|---|
| L1 | Kõik kolm faili on puhas ASCII, BOM-i ja CRLF-i ei ole | Kodeeringuprobleeme praegustes andmetes ei ole | Struktuurikontroll: oota UTF-8 (ASCII on selle alamhulk). Muu kodeering on `FATAL`. Kontroll jääb alles, sest tulevane fail võib erineda |
| L2 | Eraldaja on koma ja asukohtades on jutumärkides komasid | Lihtne `split(',')` annaks vale tulemuse | Lugeda ainult korraliku CSV-parseriga (pandas). `wc -l` ei pruugi võrduda kirjete arvuga, kui jutumärkides on reavahetusi. Seda kontrollib samm 2 |
| L3 | street ja outcomes jagavad 9 veergu (`Crime ID` … `LSOA name`) | Ühine asukohamudel ja ühine päisekontrolli loogika | Kaaluda ühist asukoha käsitlust (N5) |
| L4 | outcomes: kirjel `No location` on koordinaadid ja LSOA tühjad | Asukoht võib puududa | Mõõdetakse sammus 3 (P8) |
| L5 | street: `Month` on kujul `YYYY-MM`, s&s: `Date` on ISO-ajatempel ajavööndiga (`2015-03-02T16:40:00+00:00`) | Kuriteod ja tulemused on kuu täpsusega, läbiotsimised sekundi täpsusega | Tüübid: `date` (kuu 1. päev) ja `timestamptz`. Kinnitab N5 „täpsus on kuu” |
| L6 | street: `Reported by` sisaldab ka `City of London Police`, mitte ainult Met-i | Piirkonnas on kaks politseiüksust | P8, N5: politseiüksus kui piirkonna tase |
| L7 | s&s failis pole politseiüksuse ega LSOA veergu, on ainult koordinaadid | Läbiotsimisi ei saa ilma geokodeerimiseta piirkonnaga siduda | Andmelett 5 seda ei vaja. Kirja piirangutesse |
| L8 | s&s: kaks järjestikust rida on peaaegu identsed ja erinevad ainult veeru `Outcome linked to object of search` poolest | Võimalikud duplikaadid või ühe sündmuse mitu isikut | P5 |
| L9 | street: `Context` on näidistes tühi | Võimalik, et veerg on täiesti tühi | Sammus 3 tühjade osakaal |
| L10 | street: tühja `Crime ID`-ga näidisrida on `Anti-social behaviour` | Toetab eeldust, et ID puudumine langeb kokku ASB-ga | P1, P7 |
| L11 | `Location` kirjapilt on ebaühtlane (`On or near LOWER THAMES STREET` ja `On or near Parking Area`) | N5 vastuseid see ei mõjuta (piirkond tuleb LSOA-st või politseiüksusest) | Kandidaat: säilitada nagu on, normaliseerimist ei tehta. Otsus etapis 3 |

## Samm 2: struktuur

**Tööriist:** alates sellest sammust kasutatakse **DuckDB**-d. See on ainult märkmikus kasutatav SQL-mootor, mis teeb koondpäringuid ja failidevahelisi ühendamisi ligi 5 miljoni rea peal. Alternatiivid olid pandas (mitu GB mälu või käsitsi tükkhaaval koondamine) ja toorkiht PostgreSQL-is (teadlikult välja jäetud, [ADR-0001](adr/0001-kihid-ilma-vahetabelita.md)). DuckDB on ainult arendussõltuvus (`requirements-dev.txt`), Docker-pildis seda pole ja pipeline seda ei kasuta.

**Kood ja väljundid:** märkmiku jaotis „struktuur”, kus on neli koodilahtrit:
1. andmete laadimine DuckDB-sse;
2. kirjete ja väljade arv kahe parseriga;
3. reavahetuste otsing väljades;
4. leidude kontroll `assert`-lausetega.

Rea tähenduse ja veergude liikide tabelid on samas jaotises.

**Meetod:** kirjeid loevad kaks sõltumatut parserit:
- DuckDB (`all_varchar`, `strict_mode`);
- Pythoni `csv`-moodul.

Mõlema tulemust võrreldakse füüsiliste ridade arvuga sammust 1. Andmed on edasiste sammude jaoks DuckDB-s mälutabelitena, kõik väärtused tekstina. Laadimine võtab ~2 s.

| | street | outcomes | stop_search |
|---|---|---|---|
| Füüsilisi ridu miinus päis | 2 946 479 | 1 947 050 | 302 623 |
| DuckDB kirjeid | 2 946 479 | 1 947 050 | 302 623 |
| `csv`-mooduli kirjeid | 2 946 479 | 1 947 050 | 302 623 |
| Väljade arv real | alati 12 | alati 10 | alati 15 |
| Reavahetusega välju | 0 | 0 | 0 |

### Leiud

| # | Leid | Mõju | Sisend etapile 3 |
|---|---|---|---|
| S1 | Kaks parserit ja füüsiliste ridade arv klapivad täpselt. Mitmerealisi kirjeid pole | Praegustes failides on üks füüsiline rida = üks kirje | Struktuurikontroll: „loetud kirjete arv” tuleb parserist, mitte `wc -l`-st. Tulevases failis võib mitmerealine väli tekkida, seega ridade arvu ei eeldata |
| S2 | Igal kirjel on täpselt nii mitu välja kui päises | Katkiseid ridu ei ole | Struktuuri- või kirjekontroll: vale väljade arvuga rida on kontroll. Kandidaat on `REJECT` (kirje), läve ületamisel `FATAL` (ridade arvestus) |
| S3 | Numbrilisi mõõdikuid pole. Andmelettide arvud tekivad ridade loendamisest | Rea tähendus määrab kõik loendused | Hüpoteesid allpool, kontroll sammus 4 |

**Rea tähenduse hüpoteesid ja tulemus sammust 4:**

| Fail | Hüpotees | Tulemus |
|---|---|---|
| street | üks rida = üks juhtum kuus (kuritegu või ASB) | **Osaliselt ümber lükatud.** ASB-real ID puudub (P1). ID-ga real võib sama `Crime ID` olla mitmel real: samas kuus ja LSOA-s, aga eri `Crime type` või `Last outcome category` väärtusega. 27 951 rida on identsed koopiad (P2). Seega üks rida = üks kuriteokirje, mitte tingimata üks eraldi juhtum. Loendusühik (rida või eri ID) on etapi 3 otsus |
| outcomes | üks rida = üks menetlustulemus, kuriteol võib neid olla mitu | **Kinnitatud.** Kuriteol on 1 kuni ≥6 tulemust (P3). 154 644 rida on identsed koopiad |
| stop_search | üks rida = üks läbiotsimine; sama aja ja kohaga read on eri isikud | **Ei saa kontrollida**, sest ID puudub. 11 765 identset koopiat (P5) võivad olla eri isikud või duplikaadid. Jääb eelduseks, mille kinnitab etapp 3 |

**Veergude liigid:**

| Liik | street | outcomes | stop_search |
|---|---|---|---|
| Identifikaator | `Crime ID` | `Crime ID` (seos kuriteoga) | puudub |
| Aeg | `Month` (YYYY-MM) | `Month` (tulemuse kuu) | `Date` (ajatempel ajavööndiga) |
| Piirkond / asukoht | `Reported by`, `Falls within`, `Longitude`, `Latitude`, `Location`, `LSOA code`, `LSOA name` | samad | `Latitude`, `Longitude` |
| Kategooria | `Crime type`, `Last outcome category` | `Outcome type` | `Type`, `Object of search`, `Outcome`, `Legislation`, `Gender`, `Age range`, kaks etnilisuse veergu |
| Tõeväärtus (tekstina) | – | – | `Part of a policing operation`, `Outcome linked to object of search`, `Removal of more than just outer clothing` |
| Vabatekst | `Context` | – | `Policing operation` |

## Samm 3: veergude profiil

**Kood ja väljundid:** märkmiku jaotis „Veergude profiil”. Seal on:
- üldprofiil iga veeru kohta: tühjad, eri väärtused, tühikud, tekstilised tühja väärtuse tähised;
- väärtuste sagedused kategooriaveergudes (väärtus ja arv);
- formaadikontrollid;
- kõrvalekallete lähem vaade;
- leidude kontroll `assert`-lausetega.

### Põhiarvud

| Veerg | Tühjad | Eri väärtusi | Märkus |
|---|---|---|---|
| street `Crime ID` | 708 264 (24,04%) | 2 141 607 | Täidetud 2 238 215, seega **96 608 kordust** |
| street `Last outcome category` | 708 264 (24,04%) | 26 | |
| street `Crime type` | 0 | 14 | ASB 708 264 |
| street koordinaadid, LSOA | 34 678 (1,18%) | | Alati koos, `Location` = `No Location` |
| street `Context` | 100% | 0 | |
| outcomes `Crime ID` | 0 | 1 470 227 | 1 947 050 rida |
| outcomes `Outcome type` | 0 | 23 | `Suspect charged` 246 443 |
| outcomes koordinaadid, LSOA | 31 940 (1,64%) | | Alati koos, `Location` = `No location` |
| s&s `Outcome` | 0 | 8 | `Suspect arrested` 59 130 (19,54%) |
| s&s `Object of search` | 86 467 (28,57%) | 9 | |
| s&s koordinaadid | 192 008 (63,45%) | | |
| s&s `Outcome linked to object of search` | 99,60% | 2 | |
| s&s `Removal of more than just outer clothing` | 99,08% | 2 | |
| s&s `Part of a policing operation` | 60,08% | 1 (`False`) | |
| s&s `Policing operation` | 100% | 0 | |

### Leiud

| # | Leid | Mõju | Sisend etapile 3 |
|---|---|---|---|
| V1 | street: tühja `Crime ID`-ga ridu on 708 264. Täpselt sama palju on ASB-ridu ja tühja `Last outcome category`-ga ridu | Tugev vihje, et ID puudub just ASB-l ja ASB-l ei ole menetlustulemust | Sammus 4 kontrollitakse, kas need on samad read (P1, P7). Kui jah, siis „kuritegu = rida ID-ga” ja ASB on kuriteo definitsioonist väljas |
| V2 | street: täidetud `Crime ID` **ei ole unikaalne**, kordusi on 96 608 | `Crime ID` ei saa olla PK ilma lisaotsuseta | **Tähtis.** Sammus 4: kas kordused on identsed read või sama ID eri kuudel/sisuga (P2). Mõjutab võtmete varianti A–D |
| V3 | outcomes: `Crime ID` on alati täidetud ja kordub (1,95 mln rida, 1,47 mln eri ID-d) | Ühel kuriteol on mitu tulemust | P3, P4. Tulemuste tabelil peab olema asendusvõti või liitvõti |
| V4 | `Month` on alati `YYYY-MM`. street ja outcomes katavad 36 kuud (2014-06…2017-05). s&s katab ainult 26 kuud (2015-03…2017-04) | **Failide ajaline kaetus erineb** | Eeldus „algus 2014-06” kehtib ainult street/outcomes kohta. Andmeleti 2 aastavõrdlus: esimene võrreldav kuu on 2015-06. Lünkade kontroll sammus 4 (P6) |
| V5 | street `Context` ja s&s `Policing operation` on 100% tühjad. `Part of a policing operation` on ainult `False` või tühi | Info puudub | Kandidaat: laadida NULL-lubavana (formaat võib tulevikus muutuda) või jätta välja. Otsus etapis 3 |
| V6 | `Reported by` = `Falls within` igal real. Väärtusi on kaks: Met 99,3% ja City of London Police 0,7% | Kaks veergu kannavad sama infot | Piirkonna kõrgeim tase on politseiüksus (N5). Kirjekontrolli kandidaat: `WARN`, kui veerud erinevad |
| V7 | Koordinaadid, LSOA kood ja LSOA nimi puuduvad alati korraga. Siis on `Location` street-failis `No Location`, outcomes-failis `No location` | Asukoha puudumine on terviklik, mitte osaline. **Puudumise tähis on failides eri kirjapildiga** | Tähis `No Location`/`No location` → NULL (`FIX`), tõstutundetu võrdlus. Kontroll: kas asukohaveerud on kõik täidetud või kõik tühjad |
| V8 | Koordinaadid väljaspool Londoni ümbrust: street 1 801, outcomes 992 rida (Crawley, Uttlesford, Luton, Leeds, Walesi linnad) | Met on registreerinud ka väljaspool Londonit toimunud juhtumeid. Need ei ole vead | Andmed säilitada. N5: LSOA nimest tuletatud linnaosa ei ole alati Londoni linnaosa. Kirja piirangutesse |
| V9 | LSOA kood on `E01` või `W01` ja 6 numbrit (Inglise ja Walesi koodid). Esialgne reegel `E0…` oli liiga kitsas | Formaadireegel peab lubama mõlemat | Kirjekontroll: `[EW]01[0-9]{6}`. Vale formaat on `WARN` või `FIX` → NULL. Otsus etapis 3 |
| V10 | street `Last outcome category` (26 väärtust) sisaldab staatuseid, mida outcomes-failis pole (`Status update unavailable` 21%, `Under investigation`, `Awaiting court outcome`). Väärtust `Suspect charged` seal **ei esine** | `Last outcome category` ei näita süüdistuse esitamist. See on viimane seis, mitte tulemuste ajalugu | **Tähtis N5 jaoks:** süüdistuse osakaalu allikas peab olema outcomes-fail. P10 ristkontroll sammus 4 |
| V11 | s&s: koordinaadid puuduvad 63%-l, `Object of search` 29%-l. `Outcome` on alati täidetud (8 väärtust, `Suspect arrested` 19,5%) | Andmelett 5 saab vahistamise iga rea kohta. Eesmärgi lõige on 29% ulatuses teadmata | N5: tühi eesmärk on eraldi grupp „teadmata” (juba otsustatud). P13–P14 sammus 4 |
| V12 | Tühikuprobleeme ega tekstilisi tühja väärtuse tähiseid (`NA`, `NULL`, `-` jne) ei ole üheski veerus. Tühi väärtus on alati tühi väli | Puhastamist ei ole vaja | Kirjekontrollid jäävad alles (`FIX`: trim, tähis → NULL), sest tulevased failid võivad erineda |
| V13 | s&s `Date`: kõik ajatemplid on `+00:00`, ka suveajal | Võimalik, et kellaaeg on tegelikult kohalik aeg, mis on märgitud UTC-ks | N5 kasutab ainult kuud, seega mõju puudub. Kirja piirangutesse |
| V14 | Harvad, kuid kehtivad kategooriad: `Object of search = Fireworks` (2 rida), `Evidence of offences under the Act` (3) | Need ei ole vead | Lubatud väärtuste loend tuleb profiilist, mitte eeldusest. Tundmatu väärtus → `WARN` (N5) |
| V15 | s&s tõeväärtusveerud on tekstina `True`/`False` | | Tüüp `boolean`, tühi = NULL („teadmata”, N5) |

## Samm 4: kohustuslikud küsimused P1–P14

**Kood ja väljundid:** märkmiku jaotis „Kohustuslikud küsimused P1–P14”, igal küsimusel oma lahter. Lõpus on leidude kontroll `assert`-lausetega.

| # | Vastus | Mõju | Sisend etapile 3 |
|---|---|---|---|
| P1, P7 | **Erandeid pole:** ASB ⇔ `Crime ID` puudub ⇔ `Last outcome category` puudub. ID-ga ridu on 2 238 215, ASB-ridu 708 264 | ASB-d ei saa siduda menetlustulemustega. „Identifikaatoriga kuritegu” = kõik mitte-ASB read | Kinnitab eeldust „ASB ei ole kuritegu”. Kirjekontroll: ID olemasolu ja ASB peavad kokku langema, vastasel juhul `WARN` |
| P2 | Korduvaid ID-sid on 76 198 (172 806 rida, 96 608 lisarida, kuni 37 rida ühe ID kohta). **Korduv ID jääb alati samasse kuusse ja samasse LSOA-sse.** 9 495 ID puhul on read täiesti identsed (27 951 lisarida). Ülejäänutel erineb `Crime type` (18 588 ID-d) või `Last outcome category` (64 933 ID-d) | `Crime ID` ei sobi street-faili primaarvõtmeks. Kuriteo kuu ja asukoht on ID kohta siiski üheselt määratud, seega seos tulemustega toimib | **Otsused:** (1) asendusvõti, (2) identsete ridade käsitlus (eemaldada või säilitada), (3) andmelettides loendada **ridu** või **eri ID-sid**. Mõjutab andmelette 1–3 |
| P3 | Tulemusi kuriteo kohta: 1 → 1 104 840, 2 → 301 229, 3 → 36 506, 4 → 19 185, 5 → 3 054, ≥6 → 5 413 kuritegu. **154 644 rida on identsed koopiad**, mis kordavad sama kuriteo, kuu ja tulemuse liiki | Tulemuste tabeli loomulik võti oleks (kuritegu, kuu, liik), aga see kordub | Asendusvõti. Identsete ridade käsitlus. Andmelette 3 (EXISTS) ja 4 (MIN) duplikaadid ei mõjuta |
| P4 | 33 556 tulemuse rida (24 032 ID-d) ei leia vastet kuritegude failis. Osakaal aastate kaupa: 2014 9,2% (30 279), 2015 0,4%, 2016 0,1%, 2017 110 rida. 2 141 607 kuriteost on tulemus 1 446 195-l | Seoseta tulemused on peamiselt enne 2014-06 toimunud kuritegude tulemused (andmete algusest varasemad) | **FK-d tulemuste ja kuritegude vahel ei saa jõustada** (N1). Seosekontroll: `WARN`, säilitada. Kirja piirangutesse |
| P5 | Läbiotsimistes on 302 623 rida, eri ridu 290 858, seega **11 765 identset lisakoopiat** 9 881 grupis (kuni 21 koopiat) | ID puudub, seega ei saa eristada duplikaati sama aja ja kohaga eri isikutest | Otsus: säilitada (eeldus: eri isikud) või eemaldada. Mõjutab andmeleti 5 nimetajat |
| P6 | Lünki ei ole. street ja outcomes: 2014-06…2017-05 (36 kuud). s&s: 2015-03…2017-04 (26 kuud). **s&s 2015-03 on ainult 123 rida**, tavaline kuu on 10 000+ | Kuud on järjest olemas. s&s esimene kuu on osaline | Kirja piirangutesse: s&s esimene kuu on osaline |
| P8 | `LSOA name` on alati kujul „<piirkond> <3 numbrit><täht>”. Piirkondi on 312, neist 33 Londoni linnaosad (kõik esinevad). Väljaspool Londonit: street 3 948 rida, outcomes 2 378 | **Linnaosa saab LSOA nimest tuletada** | N5 tasemed: politseiüksus → linnaosa (tuletatud) → LSOA. Väljaspool Londonit olevad read on eraldi grupp või säilitatakse oma piirkonnaga. Otsus etapis 3 |
| P9, P13 | Kõigi väärtuste kohta on esimene ja viimane kuu, kuude arv ja koguarv. Kuu kaupa sagedused on süüdistuse ja vahistamise **kandidaatkategooriate** kohta (kandidaadid, mitte lõplik valik). Kõik 14 kuriteoliiki esinevad kõigis 36 kuus. Kaks tulemuse liiki tekivad hiljem (2016-05, 2016-08). Läbiotsimistes tekivad `Firearms` (2015-11) ja `Anything to threaten or harm anyone` (2015-08) hiljem. **Kuu kaupa:** `Suspect charged` on igas kuus stabiilselt 5 400–7 700 rida, ka kahel viimasel kuul. `Suspect charged as part of another case` on väike (2–81 kuus). 12 kohtutulemust on kuni 2017-03-ni stabiilselt 2 600–5 700 kuus, aga 2017-04 ja 2017-05 on **järsult 0**. See on avaldamise katkestus, mitte järkjärguline vähenemine. `Suspect arrested` on igas 26 kuus 1 970–2 880 rida (esimene kuu on osaline, 38). `Suspect summonsed to court` on 0–97 kuus. **Süüdistus vs kohtutulemus (sisend süüdistuse definitsioonile):** 2 141 607 kuriteost on `Suspect charged` 221 911-l. Koos `…as part of another case`-ga on süüdistus 222 593-l (+682). Kohtutulemus on 151 485 kuriteol ja **igaühel neist on ka otsene süüdistuse rida** (0 erandit). Kohtutulemuste lisamine süüdistuse arvu ei muuda | Kategooriate loend muutub ajas. Kui süüdistuseks loetakse ka kohtutulemusi, siis kahes viimases kuus see allikas puudub. `Suspect charged` ise viivitust tulemuse kuu järgi ei näita | Vastavustabel on vajalik (N5 kinnitatud). Süüdistuse kategooriate otsuse (etapp 3) sisend: kohtutulemused katkevad 2017-03-ga. Andmeleti 3 piirang tuleb kirjeldada |
| P10 | Kuritegudest, millel tulemusi pole, on `Last outcome category` alati `Status update unavailable` või `Under investigation`. Tulemustega paaridest langeb kokku 1 318 238, erineb 133 227 ja 59 663 on mitmetähenduslikud (mitu liiki viimases kuus). Sagedasim erinevus: street ütleb `Court result unavailable` või `Awaiting court outcome`, outcomes ütleb `Suspect charged` | `Last outcome category` on teistsugune ja hilisem hetkeseis, mis süüdistust ei näita | **Andmeleti 3 ja 4 tulemuse allikas on outcomes-fail.** Kinnitab V10 |
| P11 | Kuriteost esimese tulemuseni: 0 kuud 606 523, 1 kuu 451 862, 2–3 kuud 280 767, 4–6 kuud 79 795, 7–12 kuud 21 382, >12 kuud 5 034. **Negatiivseid on 832 (kuni −13 kuud).** Mitte-negatiivsete keskmine on 1,2 kuud, mediaan 1 kuu | Negatiivne vahe on loogiline vastuolu | Otsus: negatiivsed jätta andmeletist 4 välja ja loendada eraldi (seosekontroll, `WARN`). Täpsus on kuu, seega 0 tähendab „samas kuus” |
| P12 | Läbiotsimise tüüp: 3 väärtust (sammu 3 sagedused) | | Lubatud väärtuste loend |
| P14 | `Object of search` on tühi 28,57%, `Outcome` 0%, `Outcome linked to object of search` 99,6% (sammu 3 üldprofiil) | Eesmärgi lõikes on suur „teadmata” grupp | N5: tühi eesmärk on eraldi grupp (juba otsustatud) |

**P2 hilisem täpsustus (2026-12-07).** Profileerimine loendas eraldi ainult täiesti identseid ridu (27 951 lisarida). Etapis 4 eemaldati ainult need. Välisülevaatus leidis, et read, mis erinevad ainult laadimata veeru `Last outcome category` poolest, on andmelettides 1–2 sama kuriteokirje topelt. Kontrollisin seda algfailidest (2 238 215 ID-ga rida):

| Võrdlus | Mõjutatud `Crime ID`-d | Eemaldatavad lisaread |
|---|---|---|
| Kõik 12 veergu samad (profileerimise reegel) | 19 955 | 27 951 |
| Kõik veerud peale `Last outcome category` samad (uus reegel) | 60 533 | 77 457 |
| Ainult uue reegli lisandus | – | 49 506 |

Kõigis 49 506 lisandunud grupis on üks väärtustest `Status update unavailable` või `Under investigation`. Pärast uut reeglit on mitu rida veel 18 589 ID-l, sest neil on mitu kuriteoliiki või asukohta. Uus reegel (`duplicate_record_removed`) eemaldab kõik 77 457 lisarida. Ülaltoodud profileerimistulemus jääb tolleaegse päringu tulemusena muutmata.

## Etapi 2 tulemus: andmelettide väljad

Tööplaani tingimus „iga andmeleti küsimuse väljad on teada”.

| Andmelett | Vajalikud väljad | Olemas ja täpsus | Piirangud | Leiud |
|---|---|---|---|---|
| 1. Kuritegude arv kuu × piirkond × liik | street: `Month`, `Reported by`, `LSOA code`, `LSOA name`, `Crime type` | Kõigil ridadel on kuu (`YYYY-MM`, 36 kuud) ja liik (14 väärtust, stabiilne ajas). Politseiüksus on alati olemas. LSOA ja tuletatud linnaosa puuduvad 1,18% ridadel | Kuritegu = mitte-ASB rida. Loendusühik (rida või eri ID) on lahtine. Väljaspool Londonit on ~4 000 rida | V4, V6, V7, V8, P1, P2, P8, P9 |
| 2. Muutus eelmise aasta sama kuuga | street: `Month`, `Crime type` | 36 kuud, lünkadeta | Esimene võrreldav kuu on 2015-06 | V4, P1, P6 |
| 3. Süüdistuse osakaal identifikaatoriga kuritegudest | street: `Crime ID`, `Month`; outcomes: `Crime ID`, `Outcome type` | ID on olemas kõigil mitte-ASB ridadel. `Outcome type` on alati olemas (23 väärtust, muutub ajas). 67,5% kuritegudest on vähemalt üks tulemus | `Last outcome category` ei sobi allikaks. Hiljutiste kuude tulemused on puudulikud: kohtutulemused puuduvad 2017-04 ja 2017-05. Süüdistuse kategooriad on lahtised | V10, P1, P2, P3, P4, P9, P10 |
| 4. Keskmine aeg esimese tulemuseni | street: `Crime ID`, `Month`; outcomes: `Crime ID`, `Month` | Mõlemal kuu täpsus. Korduval ID-l on alati üks kuu | 832 negatiivset vahet. Täpsus on kuu | P2, P4, P11 |
| 5. Vahistamise osakaal läbiotsimise eesmärgi lõikes | s&s: `Object of search`, `Outcome` | `Outcome` on alati olemas (8 väärtust). `Object of search` puudub 28,57% ridadel | 26 kuud, esimene kuu osaline. Identsete ridade tähendus on teadmata. Vahistamise kategooriad on lahtised | V11, P5, P6, P13, P14 |
