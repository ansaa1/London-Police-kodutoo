# Etapp 3: andmeleping

Andmeleping tuleb enne mudelit. Esmalt pannakse paika mõisted (3.1), seejärel väljade leping (3.2) ja kvaliteedikataloog (3.3). DDL (3.4) järgib neid. Olulisemate valikute põhjendused on README jaotises [„Tehnilised valikud”](../README.md#tehnilised-valikud) ja ADR-ides ([ADR-0001](adr/0001-kihid-ilma-vahetabelita.md), [ADR-0002](adr/0002-asendusvotmed.md)). Viited L/S/V/P on leidudele failis [02_profileerimine.md](02_profileerimine.md).

## 1. Mõisted

Sõnastik on ühtne keel dokumentides, koodis ja andmelettides. Igal mõistel on üks nimi. _Vältida_ loetleb sõnad, mida selle mõiste kohta ei kasutata.

### Kuriteod

**Kuriteokirje**:
Üks kuritegude faili rida, mis ei ole ASB-juhtum. Igal kuriteokirjel on `Crime ID`.
_Vältida_: kuritegu (kui mõeldakse rida)

**Kuritegu**:
Üks eristuv `Crime ID`. Ühel kuriteol võib olla mitu kuriteokirjet. Need on alati samas kuus ja samas LSOA-s, aga võivad erineda liigi poolest (P2).
_Vältida_: juhtum, kirje

**ASB-juhtum**:
Antisotsiaalse käitumise rida kuritegude failis. See ei ole kuritegu ja tal ei ole `Crime ID`-d (P1).
_Vältida_: kuritegu

**Kuriteoliik**:
Kuriteokirje `Crime type`.

**Kuriteo kuu**:
Kuu, mil kuritegu registreeriti (`Month` kuritegude failis). Kuriteo kohta on see üheselt määratud.
_Vältida_: toimumise kuu, sest toimumise aega andmetes ei ole

**Kohort**:
Kuriteod, millel on sama kuriteo kuu. Andmeletid 3 ja 4 näitavad tulemusi kohordi kaupa.

### Piirkond

**Politseiüksus**:
Asutus, mis kirje registreeris (`Reported by`). Kõrgeim piirkonna tase, olemas igal real.
_Vältida_: piirkond, jõud

**Linnaosa**:
Londoni 33 linnaosast üks (sh City of London). Tuletatakse LSOA nimest.
_Vältida_: borough, omavalitsus

**Outside London**:
Linnaosa tasandi grupp kirjetele, mille LSOA asub väljaspool Londonit. Asukoht on teada, aga see ei ole Londoni linnaosa (V8, P8).
_Vältida_: teadmata

**LSOA**:
Väikseim piirkonna tase: statistiline väikeala (`LSOA code`, `LSOA name`).

**Teadmata asukoht**:
Kirje, millel puuduvad koordinaadid, LSOA ja linnaosa korraga (V7). Politseiüksus on siiski teada.
_Vältida_: `No location`, väljaspool Londonit

### Menetlus

**Menetlustulemus**:
Üks tulemuste faili rida: kuriteoga juhtunu ja selle kuu. Ühel kuriteol võib olla mitu menetlustulemust. Andmelettide 3 ja 4 ainus tulemuse allikas.
_Vältida_: viimane seis, staatus

**Tulemuse kuu**:
Kuu, mil menetlustulemus registreeriti (`Month` tulemuste failis).

**Viimane seis**:
Kuritegude faili `Last outcome category`: üks hetkeseis ilma kuupäevata. See ei ole menetlustulemus ega näita süüdistuse esitamist (V10, P10).
_Vältida_: tulemus, menetlustulemus

**Süüdistus esitatud**:
Kuriteo seisund: kuriteol on vähemalt üks menetlustulemus süüdistuse kategooriast (vt allpool). Süüdistus ei tähenda süüdimõistmist ega lahendatud kuritegu (N5).
_Vältida_: süüdi mõistetud, lahendatud

**Muu tulemus registreeritud**:
Kuriteo seisund: menetlustulemus on olemas, aga ükski neist pole süüdistuse kategoorias.

**Tulemus registreerimata**:
Kuriteo seisund: kuriteol pole ühtegi teadaoleva kategooriaga menetlustulemust. Tähendab „teadmata”, mitte „süüdistust pole”.
_Vältida_: süüdistust pole, lõpetatud

**Esimene menetlustulemus**:
Kuriteo teadaoleva kategooriaga menetlustulemustest see, mille tulemuse kuu on varaseim. Tundmatu väärtusega rida ei loe, sest pole teada, kas see on üldse tulemus (N5).

**Aeg esimese tulemuseni**:
Esimese menetlustulemuse kuu miinus kuriteo kuu, täisarv kuudes. 0 tähendab „samas kuus”.
_Vältida_: menetluse kestus, lahendamise aeg

**Vastuoluline ajavahe**:
Aeg esimese tulemuseni on negatiivne, st tulemus on registreeritud enne kuritegu. Selline kuritegu ei lähe keskmisesse ega mediaani, vaid loetakse eraldi (P11).

### Läbiotsimised

**Läbiotsimine**:
Üks läbiotsimiste faili rida. Failis pole identifikaatorit (P5).

**Läbiotsimise eesmärk**:
Mida otsiti (`Object of search`). Puuduv eesmärk on eraldi grupp „teadmata” (N5).
_Vältida_: põhjus, alus (`Legislation`)

**Vahistamine**:
Läbiotsimise tulemus `Suspect arrested`, ükskõik kas see on eesmärgiga seotud või mitte (N5). Kohtukutse (`Suspect summonsed to court`) ei ole vahistamine, vaid selle alternatiiv.
_Vältida_: kinnipidamine, kohtukutse

**Teadmata tulemus (läbiotsimine)**:
Tulemus puudub või ütleb, et täpne tulemus pole teada (`Article found - Detailed outcome unavailable`). Ei ole „ei vahistatud”.

**Teadmata**:
Info, mida pole registreeritud. Teadmata ei ole kunagi vaikimisi seisund („ei”, „süüdistust pole”) (N5).

## Süüdistuse kategooria

`Outcome type` väärtused, mis tähendavad süüdistuse esitamist. Kohtutulemus eeldab süüdistust, seega kuulub ka see siia (ka õigeksmõistmine). Kõik ülejäänud teadaolevad väärtused on „muu tulemus”. Tundmatu väärtus logitakse ja seda arvestatakse teadmatana (N5).

| Rühm | `Outcome type` |
|---|---|
| Otsene süüdistus | `Suspect charged`, `Suspect charged as part of another case` |
| Kohtutulemus | `Offender sent to prison`, `Defendant found not guilty`, `Offender given community sentence`, `Offender fined`, `Offender given suspended prison sentence`, `Offender given conditional discharge`, `Court case unable to proceed`, `Offender otherwise dealt with`, `Offender ordered to pay compensation`, `Offender deprived of property`, `Offender given absolute discharge`, `Defendant sent to Crown Court` |

Praeguste andmetega on igal kohtutulemusega kuriteol ka otsene süüdistuse rida, seega kohtutulemused süüdistuste arvu ei muuda (P9).

## Loendusühik andmeleti kaupa

| Andmelett | Loendusühik | Märkus |
|---|---|---|
| 1. Kuritegude arv kuu × piirkond × liik | kuriteokirje | Igal kirjel on üks liik |
| 2. Muutus eelmise aasta sama kuuga | kuriteokirje | Sama ühik mis andmeletis 1, et ristkontroll 1 ↔ 2 klapiks |
| 3. Süüdistuse osakaal | kuritegu | Menetlustulemus seotakse `Crime ID`-ga |
| 4. Aeg esimese menetlustulemuseni | kuritegu | Samuti |
| 5. Vahistamise osakaal | läbiotsimine | Identsed read säilitatakse. Eeldus: üks rida = üks läbiotsitud isik või sõiduk (P5) |

Andmeleti 1 kogusumma ei võrdu andmeleti 3 nimetajaga. Vahe tuleneb korduvatest `Crime ID`-dest (P2).

## 2. Väljade leping

Igal lähteveerul on kirjas:
- kas see laaditakse ja miks;
- sihttüüp ja kohustuslikkus;
- reegel;
- mis juhtub, kui väärtus **puudub** (tühi väli);
- mis juhtub, kui väärtus on **vigane** (on olemas, aga ei vasta reeglile).

**Kohustuslik** tähendab, et lähteväärtus peab impordikontrollis olemas olema. Laaditava veeru puhul järgneb sellest andmebaasis `NOT NULL`. Laadimata veergu, mida ainult kontrollitakse, andmebaasi ei tule. Logimine otsustatakse eraldi. Andmebaasi laaditakse ainult read ja veerud, mida on vaja andmelettide, seoste või kontrollide jaoks. Identsuse kontroll toimub kõigi lähteveergude järgi, enne kui midagi muudetakse.

### Kuritegude fail (`london-street.csv`)

**Read:**
- `Crime type` = `Anti-social behaviour` on ASB-rida, mida ei laadita. Read loendatakse ja kontrollitakse, et ASB ⇔ `Crime ID` puudub (P1).
- Kui sama `Crime ID`-ga read on kõigis lähteveergudes peale `Last outcome category` samad, on see sama kuriteokirje. Korduvad read eemaldatakse ja alles jääb esimene. Allikas kordab kirjet vanema või uuema seisuga (sageli `Status update unavailable` või `Under investigation`), aga seda veergu ei laadita. Võrdlus tehakse enne igasugust muutmist. Sama ID-ga, aga teise kuriteoliigi või asukohaga read ning ID-ta read jäävad alles (P2). Profileerimisel loendati ainult täiesti identseid ridu: 27 951. Uue reegliga eemaldatakse kokku 77 457 rida.

| # | Lähteveerg | Laaditakse | Tüüp | Kohustuslik | Reegel | Kui puudub | Kui vigane |
|---|---|---|---|---|---|---|---|
| 1 | `Crime ID` | jah: seos menetlustulemustega, andmeletid 3–4 | `text` | ei (kuriteol oodatud) | 64 hex-märki (P1) | Kirje laaditakse, ID on NULL. Loeb andmelettides 1–2, mitte 3–4 | Laaditakse muutmata (ID on läbipaistmatu tunnus) |
| 2 | `Month` | jah: kuriteo kuu, kohort | `date` (kuu 1. päev) | jah | `YYYY-MM`, võrdne faili perioodiga (L5, V4) | Kirje lükatakse tagasi | Kirje lükatakse tagasi |
| 3 | `Reported by` | jah: politseiüksus (N5) | `text` | ei | vaba nimi, praegu 2 väärtust (V6) | Laaditakse, politseiüksus teadmata (NULL) | Ei rakendu, uus nimi laaditakse muutmata |
| 4 | `Falls within` | ei: sama info mis `Reported by` (V6) | | | | | |
| 5 | `Longitude` | ei: andmeletid ja seosed ei kasuta | | | | | |
| 6 | `Latitude` | ei: andmeletid ja seosed ei kasuta | | | | | |
| 7 | `Location` | ei: andmeletid ja seosed ei kasuta (L11) | | | | | |
| 8 | `LSOA code` | jah: LSOA tase | `text` | ei | `[EW]01` + 6 numbrit (V9) | NULL, teadmata asukoht (V7) | NULL, teadmata asukoht |
| 9 | `LSOA name` | jah: LSOA nimi, linnaosa allikas | `text` | ei | `<piirkond> <3 numbrit><täht>` (P8) | NULL | Laaditakse muutmata, linnaosa on teadmata |
| + | linnaosa (tuletatud impordil Pythonis) | jah: andmelett 1 | `text` | ei | üks 33 linnaosast või „Outside London” (P8). „Outside London” ainult siis, kui piirkond on teadaolev mitte-Londoni piirkond (279 piirkonda, `areas.py`) | NULL, kui LSOA nimi puudub | NULL, kui nimest ei saa piirkonda (`invalid_lsoa_name`) või piirkond on tundmatu (`unknown_area`, näiteks kirjaviga). LSOA nimi laaditakse muutmata, nii et kirjaviga on uuritav |
| 10 | `Crime type` | jah: andmeletid 1–2 | `text` | ei | väärtus vastavustabelist (N5) | Laaditakse, liik teadmata (NULL) | Tundmatu väärtus laaditakse muutmata, kategooria on teadmata (N5) |
| 11 | `Last outcome category` | ei: andmeletid ei kasuta (V10) | | | | | |
| 12 | `Context` | ei: 100% tühi (V5) | | | | | |

Asukohaveergude kooskõla (koordinaadid, LSOA kood ja nimi on kõik täidetud või kõik tühjad, V7) kontrollitakse enne laadimist, kuigi koordinaate ei laadita.

### Menetlustulemuste fail (`london-outcomes.csv`)

**Read:**
- Identsed read (kõik 10 lähteveergu samad) säilitatakse (P3).
- Laaditakse ka tulemused, mille kuritegu andmebaasis ei leidu. Seos kontrollitakse pärast laadimist, sest kuritegu võib saabuda hiljem (P4, P11).

| # | Lähteveerg | Laaditakse | Tüüp | Kohustuslik | Reegel | Kui puudub | Kui vigane |
|---|---|---|---|---|---|---|---|
| 1 | `Crime ID` | jah: seos kuriteoga | `text` | jah | 64 hex-märki | Kirje lükatakse tagasi (ei saa siduda) | Laaditakse muutmata |
| 2 | `Month` | jah: tulemuse kuu (andmelett 4) | `date` (kuu 1. päev) | jah | `YYYY-MM`, võrdne faili perioodiga | Kirje lükatakse tagasi | Kirje lükatakse tagasi |
| 3 | `Reported by` | ei: andmeletid 3–4 ei vaja piirkonda | | | | | |
| 4 | `Falls within` | ei | | | | | |
| 5 | `Longitude` | ei | | | | | |
| 6 | `Latitude` | ei | | | | | |
| 7 | `Location` | ei | | | | | |
| 8 | `LSOA code` | ei | | | | | |
| 9 | `LSOA name` | ei | | | | | |
| 10 | `Outcome type` | jah: andmeletid 3–4 | `text` | jah | väärtus vastavustabelist (N5) | Kirje lükatakse tagasi (liigita tulemust ei kasuta ükski andmelett: esimene tulemus on varaseim teadaoleva liigiga tulemus) | Tundmatu väärtus laaditakse muutmata. Kategooria on teadmata ega loe esimeseks tulemuseks |

### Läbiotsimiste fail (`london-stop-and-search.csv`)

**Read:** identsed read (kõik 15 lähteveergu samad) säilitatakse. Üks rida on üks läbiotsimine (P5).

| # | Lähteveerg | Laaditakse | Tüüp | Kohustuslik | Reegel | Kui puudub | Kui vigane |
|---|---|---|---|---|---|---|---|
| 1 | `Type` | ei: andmelett ei kasuta | | | | | |
| 2 | `Date` | ei: ainult kontroll enne laadimist. Rea periood tuleb impordi metaandmetest, andmelett ajalist lõiget ei vaja (N5) | | jah: ainult impordikontrollis, andmebaasi veergu ei tule | ISO ajatempel, kuu võrdne faili perioodiga (L5) | Kirje lükatakse tagasi | Kirje lükatakse tagasi |
| 3 | `Part of a policing operation` | ei (V5) | | | | | |
| 4 | `Policing operation` | ei: 100% tühi (V5) | | | | | |
| 5 | `Latitude` | ei | | | | | |
| 6 | `Longitude` | ei | | | | | |
| 7 | `Gender` | ei | | | | | |
| 8 | `Age range` | ei | | | | | |
| 9 | `Self-defined ethnicity` | ei | | | | | |
| 10 | `Officer-defined ethnicity` | ei | | | | | |
| 11 | `Legislation` | ei | | | | | |
| 12 | `Object of search` | jah: eesmärk (andmelett 5) | `text` | ei | väärtus on ise grupp, vastavustabelit ei kasutata | Laaditakse, eesmärk on teadmata ja läheb eraldi gruppi (N5) | Ei rakendu, iga väärtus laaditakse muutmata (V14) |
| 13 | `Outcome` | jah: vahistamine (andmelett 5) | `text` | ei | väärtus vastavustabelist (N5) | Laaditakse, tulemus on teadmata ja läheb eraldi gruppi (N5) | Tundmatu väärtus laaditakse muutmata, kategooria on teadmata |
| 14 | `Outcome linked to object of search` | ei: vahistamine loeb ükskõik mis põhjusel (N5) | | | | | |
| 15 | `Removal of more than just outer clothing` | ei | | | | | |

Tulemuse puudumine käib siin teisiti kui menetlustulemuste failis. Andmelett 5 loendab läbiotsimisi ja tulemuseta läbiotsimine kuulub nimetajasse gruppi „teadmata”.

## 3. Kvaliteedikataloog

### Kontrollirühmad

| Rühm | Tasand | Mida kontrollib | Kui kontroll ebaõnnestub |
|---|---|---|---|
| Faili tuvastus | fail, enne lugemist | Fail on olemas ja pole tühi. Sama sisuga faili (SHA-256) pole varem imporditud. Periood on failinimest tuvastatav | Faili ei impordita |
| Faili struktuur | fail, struktuur | Kodeering, päis vastab oodatud veergudele, CSV on parsitav (L1, L2, S1) | Faili import katkeb |
| Kirjed | kirje, Pythonis | Väljade lepingu reeglid, ASB tuvastus, kuu = faili periood | Kirje kohta tehakse otsus lepingu järgi |
| Ridade arvestus | fail, koondotsus | Loetud = laaditud + tagasi lükatud + ASB + eemaldatud korduvkirjed. Tagasilükatute osakaal jääb alla läve. Asendusfail ei tohi olla järsult väiksem kui sama kuu aktiivne import | Kogu fail lükatakse tagasi, andmeid ei muudeta |
| Seosed | seos, SQL pärast laadimist | Seoseta tulemused (P4) ja negatiivsed ajavahed (P11), kumbki **eraldi loendurina** | Ei blokeeri, ainult loendatakse |

Korduvkirjete tuvastamine (P2) vajab kogu faili, seega toimub see kirjekontrollide ja ridade arvestuse vahel. Mahu võrdlus aktiivse impordiga (`sharp_drop_in_rows`) toimub pärast valideerimist ja enne vana perioodi kustutamist.

### Tasemed

| Tase | Tähendus | Näide |
|---|---|---|
| INFO | Oodatud olukord, kirje laaditakse või jäetakse lepingu järgi välja | ASB-rida, eemaldatud korduvkirje, asukohata kuritegu |
| WARN | Kirje laaditakse muutmata, aga midagi on ootamatut | Tundmatu `Crime type`, vigane `Crime ID`, seoseta tulemus |
| FIX | Väärtus asendatakse NULL-iga, kirje laaditakse | Vigane `LSOA code` → NULL |
| REJECT | Kirjet ei laadita | Puuduv `Month`, kuu ≠ faili periood |
| FATAL | Faili import ebaõnnestub | Vale päis, tagasilükkamise lävi ületatud, asendusfailis järsult vähem ridu |

### Kontrollid

Kontrolli nimi on sama koodis, kvaliteedilogi veerus `check_id` ja aruande kvaliteedijaotises.

#### Failitasand (faili tuvastus ja struktuur) ja ridade arvestus

| Nimi | Kontroll | Tase | Viide |
|---|---|---|---|
| `file_missing_or_empty` | Fail on olemas ja selle suurus on > 0 | FATAL | N3 |
| `same_content_already_loaded` | Sama sisuga fail (SHA-256) on **selle failitüübi ja perioodi kohta juba aktiivselt laaditud**. Faili ei impordita uuesti, staatus on `SKIPPED` | INFO | N3 |
| `unrecognized_file_name` | Failitüüp ja periood on failinimest tuvastatavad | FATAL | N3 |
| `file_not_utf8` | Kodeering on UTF-8 | FATAL | L1 |
| `unexpected_header` | Päis vastab oodatud veergudele (nimed ja järjekord) | FATAL | L3, N5 |
| `malformed_csv_line` | Igal kirjel on sama arv välju kui päises ja CSV on parsitav | FATAL | S1, S2 |
| `no_records` | Failis on vähemalt üks kirje. Ainult päisega fail võib tähendada puudulikku väljavõtet ega tohi olemasolevat perioodi tühjaks teha. Kui allikas kinnitab, et tühi periood on lubatud, vaadatakse reegel üle | FATAL | N3 |
| `row_balance` | Loetud = ASB + tagasi lükatud + eemaldatud korduvkirjed + laaditud. Iga lähterida läheb täpselt ühte arvestusrühma, valik käib selles järjekorras. `Crime type` = ASB tähendab alati rühma ASB, ka siis, kui real on ootamatult `Crime ID` (vastuolu läheb eraldi hoiatuste loendurisse, `asb_row_with_crime_id`). Tagasi lükatud rida loetakse üks kord ka mitme vea korral. Säilitatud koopiad (outcomes, läbiotsimised) on rühmas „laaditud”. Probleemide loendurid on arvestusrühmast eraldi ja käivad kontrolli kaupa | FATAL (programmiviga) | – |
| `too_many_rejected_rows` | Tagasi lükatud / (loetud − ASB) on üle **1%** | FATAL | [Tagasilükkamise lävi](#tagasilükkamise-lävi) |
| `sharp_drop_in_rows` | Laaditavaid ridu on alla **50%** sama failitüübi ja kuu aktiivse (viimase eduka) impordi laaditud ridadest. Vana kuu jääb alles | FATAL | [Asendusfaili mahukontroll](#asendusfaili-mahukontroll) |

#### Kirjetasand

| Nimi | Fail | Kontroll | Tase | Viide |
|---|---|---|---|---|
| `whitespace_trimmed` | kõik | Algus- ja lõputühikud eemaldatakse **ainult vorminguga väljadel**: `Month` (street ja outcomes), `LSOA code` ja kontrollitav `Date`. Võrdlus identsete lähteridadega tehakse enne seda. `Crime ID` jääb mõlemas failis muutmata. Nimed ja kategooriaväärtused jäävad samaks (tühikuga väärtus jõuab `invalid_crime_id` või `unknown_category` kontrolli) | FIX | V12 |
| `asb_not_loaded` | street | ASB-rida ei laadita | INFO | P1 |
| `missing_crime_id` | street | Mitte-ASB rida ilma `Crime ID`-ta laaditakse, ID on NULL | WARN | väljade leping |
| `asb_row_with_crime_id` | street | ASB-real on `Crime ID`. Rida ei laadita (nagu ASB) | WARN | P1 |
| `invalid_crime_id` | street, outcomes | `Crime ID` ei ole 64 hex-märki. Laaditakse muutmata | WARN | P1 |
| `invalid_month` | street, outcomes | `Month` puudub, on vigane või ≠ faili periood | REJECT | L5, V4 |
| `missing_police_force` | street | `Reported by` puudub → NULL | WARN | V6 |
| `invalid_lsoa_code` | street | `LSOA code` on vigane → NULL | FIX | V9 |
| `invalid_lsoa_name` | street | `LSOA name` ei vasta mustrile → linnaosa NULL | WARN | P8 |
| `partial_location` | street | Asukohaveerud (koordinaadid, LSOA kood, nimi) on osaliselt täidetud. Laaditakse nii, nagu on | WARN | V7 |
| `missing_crime_type` | street | `Crime type` puudub → NULL | WARN | N5 |
| `unknown_category` | kõik | **Mittetühi** kategooria väärtus (`Crime type`, `Outcome type`, `Outcome`) puudub vastavustabelist. Laaditakse muutmata, kategooria on teadmata. Tühja väärtust käsitlevad `missing_crime_type`, `missing_outcome_type` ja `missing_search_outcome` | WARN | N5 |
| `duplicate_record_removed` | street | Sama `Crime ID`-ga rida, mis on kõigis lähteveergudes peale `Last outcome category` sama mis varasem rida, eemaldatakse | INFO | P2 |
| `no_location` | street | Kuriteol pole ühtegi asukohaveergu (koordinaadid, LSOA kood ja nimi). Laaditakse teadmata asukohaga ja loendatakse, et maht oleks aruandes näha | INFO | V7 |
| `outcome_without_crime_id` | outcomes | `Crime ID` puudub | REJECT | outcomes-leping |
| `missing_outcome_type` | outcomes | `Outcome type` puudub | REJECT | väljade leping |
| `exact_copy_kept` | outcomes, läbiotsimised | Täpne koopia säilitatakse ja loendatakse | INFO | P3, P5 |
| `invalid_search_date` | läbiotsimised | `Date` puudub, ei ole ISO ajatempel, sellel puudub kellaaeg (ainult kuupäev ei ole ajatempel) või selle kuu ≠ faili periood. Kuu on ajatemplis kirjas olev kuu, ajavööndit ei teisendata | REJECT | S1 |
| `missing_search_purpose` | läbiotsimised | `Object of search` puudub → teadmata grupp | INFO (oodatud) | N5, V11 |
| `missing_search_outcome` | läbiotsimised | `Outcome` puudub → teadmata grupp | WARN | N5 |
| `unknown_area` | street | `LSOA name` vastab mustrile, aga piirkond ei ole ei Londoni linnaosa ega teadaolev mitte-Londoni piirkond → linnaosa NULL, nimi laaditakse muutmata | WARN | P8 |

Tekstilise tühja väärtuse tähise kontroll (nt `NA` → NULL) jäeti välja: ühtegi tähist ei tõlgendata vaikimisi. Selline väärtus jõuab `invalid_month`, `unknown_category` või `invalid_search_date` kontrolli juurde. Kontroll `Reported by` = `Falls within` (V6) jäeti välja, sest see ei muuda laadimisotsust.

#### Seosed

| Nimi | Kontroll | Tase | Viide |
|---|---|---|---|
| `unlinked_outcome` | Seoseta tulemus: kuritegu ei leidu. Põhiloendur on eristuvad `Crime ID`-d. Kõrval näidatakse seoseta tulemuse ridade arvu, et võrrelda P4-ga (33 556 rida, 24 032 ID-d) | WARN, eraldi loendur | P4 |
| `negative_time_to_first_outcome` | Negatiivne ajavahe. Loendatakse `Crime ID` kaupa pärast esimese menetlustulemuse (varaseim teadaoleva liigiga tulemus) valimist, sama loogikaga nagu andmelett 4 | WARN, eraldi loendur | P11 |

### Tagasilükkamise lävi

Fail ebaõnnestub, kui tagasi lükatud ridu on üle **1%** loetud ridadest, millest on maha arvatud ASB. Lävi on kõigil failitüüpidel sama. Profileerimise järgi oleks praegustes andmetes tagasi lükatud 0 rida, nii et 1% on selge kõrvalekalle. Üksikud vigased read importi siiski ei peata. ASB-ridu nimetajas ei ole, sest neid ei laadita kunagi.

### Asendusfaili mahukontroll

Kui sama failitüübi ja kuu kohta on juba aktiivne import, võrreldakse uue faili laaditavate ridade arvu selle impordi laaditud ridadega. Kui uusi ridu on alla 50%, import ebaõnnestub enne vana perioodi kustutamist ja kuu andmed jäävad muutmata. Täpselt 50% on lubatud. Esimesel laadimisel võrdlust ei tehta. Logisse ja veateatesse lähevad uus ja varasem ridade arv, võrreldud impordi id ja kuu ning põhjus.

50% on kaitselävi kärbitud või poolikult tarnitud faili vastu, mitte statistiline piir. Kui allikas on mahtu põhjendatult vähendanud, tuleb kõigepealt lähtefail üle kontrollida. Alles siis saab muuta läve ja faili uuesti importida. 1% tagasilükkamise lävi kehtib edasi eraldi.

### Logimine

| Olukord | Mis salvestatakse |
|---|---|
| Edukas import, REJECT | Iga tagasi lükatud rea kohta faili viide, reanumber ja põhjus |
| Edukas import, WARN ja FIX | Koguarv ja kuni 5 näidet kontrolli kohta |
| Edukas import, INFO | Koguarv |
| Fail ebaõnnestub (FATAL) | Katkestamise põhjus, saadaolevad koondarvud ja kuni 5 näidet kontrolli kohta |

Kõik loendurid on faili ja kontrolli kaupa. Need on igakuise impordi aruande sisend (N4).

## 4. Vastavustabelid

Vastavustabelid on andmebaasis. Igas tabelis on lähteväärtus primaarvõti, nii et igal väärtusel on täpselt üks vaste. Import loeb teadaolevad väärtused andmebaasist (`unknown_category`). Vaated seovad kategooria `LEFT JOIN`-iga, sest tundmatu väärtus on andmetes olemas, aga vastavustabelis mitte. `init-db` lisab puuduvad algväärtused (`ON CONFLICT DO NOTHING`). Hiljem andmebaasis muudetud vasted jäävad korduskäivitusel alles.

| Tabel | Lähteväärtus (PK) | Kategooria | Kasutus |
|---|---|---|---|
| kuriteoliigid | `Crime type` | teadaolev liik (13) | Andmeletid 1–2. Tundmatu liik on teadmata |
| tulemuse liigid | `Outcome type` | `charged` (14 väärtust, vt „Süüdistuse kategooria”) või `other` (9) | **Andmelett 3:** süüdistus on olemas, kui kuriteol on vähemalt üks `charged`-tulemus. Seda näitab nii otsene süüdistuse rida kui ka kohtutulemus, näiteks õigeksmõistmine. **Andmelett 4:** esimene tulemus on varaseim **teadaoleva liigiga** tulemus. Loevad nii `charged`- kui ka `other`-tulemused |
| läbiotsimise tulemused | `Outcome` | `arrest` (`Suspect arrested`), `other` (6) või `unknown` (`Article found - Detailed outcome unavailable`) | **Andmelett 5.** `Article found - Detailed outcome unavailable` on teadaolev väärtus, mis ütleb, et vahistamise kohta infot pole, seega läheb see rühma „teadmata”. Puuduv tulemus läheb samuti rühma „teadmata” (`missing_search_outcome`) |

## 5. Kooskõla: piirangud ja kontrollid

Iga andmebaasi piirang on viimane turvavõrk. Kui väärtus tuleb lähteandmetest, peab piirangu tagama kataloogi kontroll juba enne laadimist. Siis ei jõua piiranguni ükski rida ja ühtegi faili ei peata andmebaasi erind. Koodi enda genereeritud väärtused (võtmed, staatused, loendurid, algandmed) ei saa lähteandmetega vastuollu minna. Need tagab kood ja neid kontrollivad testid.

### Lähteandmetest tulevad väärtused

| Tabel | Piirang | Kataloogi kontroll |
|---|---|---|
| `crime` | `month NOT NULL`, `CHECK` (kuu 1. päev) | `invalid_month`: puuduv või vigane `Month` → REJECT. `YYYY-MM` teisendatakse kuu 1. päevaks |
| `crime` | FK (`import_run_id`, `month`) → `import_run` (`id`, `period`) | `invalid_month`: `Month` ≠ faili periood → REJECT |
| `outcome` | `month NOT NULL`, `CHECK`, FK (`import_run_id`, `month`) | `invalid_month` |
| `outcome` | `crime_id NOT NULL` | `outcome_without_crime_id`: puuduv `Crime ID` → REJECT |
| `outcome` | `outcome_type NOT NULL` | `missing_outcome_type`: puuduv `Outcome type` → REJECT |
| `stop_search` | `period NOT NULL`, `CHECK`, FK (`import_run_id`, `period`) | `period` tuleb impordist (`unrecognized_file_name`). `invalid_search_date`: `Date` kuu ≠ faili periood → REJECT |
| `import_run` | `file_type` ja `period` `CHECK` | `unrecognized_file_name`: failitüüp ja periood on failinimest tuvastatavad, muidu FATAL |
| `import_run` | `SUCCESS` ja `SKIPPED` nõuavad failitüüpi, perioodi ja SHA-256 | Faili tuvastuse kontrollid peavad olema läbitud |
| `import_run` | `SUCCESS` nõuab kõiki viit loendurit ja tasakaalu | `row_balance`. Rühm, mida failis ei esine, kirjutatakse 0-na |

Laaditavatel veergudel, mille puudumine on lepingu järgi lubatud (`crime.crime_id`, `police_force`, `lsoa_code`, `lsoa_name`, `borough`, `crime_type`, `stop_search.object_of_search`, `outcome`), piiranguid ei ole. Nende kontrollid on WARN või FIX.

### Koodi genereeritud väärtused

| Tabel | Piirangud | Kes tagab |
|---|---|---|
| kõik | asendusvõtmed (`GENERATED ALWAYS AS IDENTITY`) | andmebaas |
| `monthly_run`, `import_run` | `status` `CHECK`, `file_name NOT NULL`, `file_sha256` vorming, loendurid ≥ 0, `monthly_run_id` FK | impordi kood, testid (etapp 8) |
| andmetabelid | `import_run_id NOT NULL` | impordi kood |
| `quality_count`, `quality_example` | `check_id` vorming, `severity` `CHECK`, PK (`import_run_id`, `check_id`), `line_number` ≥ 1 | impordi kood. Kontrolli ID-d ja tasemed tulevad kataloogist |
| vastavustabelid | PK lähteväärtusel, `category` `CHECK` | algandmed (`002_reference.sql`), test `tests/test_schema.py` |

**Tulemus:** lähteandmetest tuleval piirangul on alati kataloogis vaste. Piiranguid, millel vastet pole, ei leitud. Kontrolle ei olnud vaja lisada ega piiranguid eemaldada.

### Tehingud

Edukas import salvestab staatuse `SUCCESS` ja kvaliteedilogi samas tehingus andmete asendamisega, nii et need jõuavad andmebaasi koos. Kui import ebaõnnestub, tehakse `ROLLBACK` ning staatus `FAILED` ja vealogi salvestatakse pärast seda eraldi tehingus, nii et need säilivad.
