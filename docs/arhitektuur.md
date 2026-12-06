# Arhitektuur

Lahendus impordib Londoni politsei kolm CSV-andmestikku kord kuus PostgreSQL-i, kontrollib andmekvaliteeti Pythonis ja valmistab andmed viie analüüsiküsimuse jaoks ette. Käivitamine ja üldpilt on failis [README](../README.md). Siin on andmevoog ühe faili tasemel, kihid, algandmed, riskid ning privaatsus ja turve.

## Andmevoog

Üldskeem (failikiht → Python → PostgreSQL → vaated) on [README-s](../README.md#arhitektuur). Ühe kuufaili import käib nii:

```mermaid
flowchart TD
    A["Kuufail data/incoming/"] --> ID{"Faili tuvastus: olemas, mittetühi,<br/>tüüp ja kuu nimest"}
    ID -->|"sama sisu on juba aktiivne"| SK["SKIPPED"]
    ID -->|"viga"| F["FAILED<br/>põhjus logisse"]
    ID -->|"uus sisu"| STRUCT{"Faili struktuur: UTF-8, päis,<br/>CSV struktuur, kirjeid on"}
    STRUCT -->|"viga"| F
    STRUCT --> REC["Kirjed: kirjete reeglid<br/>ASB, korduvkirjed, kuu = faili kuu,<br/>LSOA ja linnaosa, kategooriad"]
    REC --> BAL{"Ridade arvestus klapib,<br/>tagasi lükatud kuni 1%"}
    BAL -->|"ei"| F
    BAL --> VOL{"Asendusfailis vähemalt 50%<br/>aktiivse impordi ridadest"}
    VOL -->|"ei"| F
    VOL --> TX["Üks tehing: kuu vanad read maha,<br/>uued COPY-ga sisse,<br/>loendurid ja leiud logisse"]
    TX -->|"tõrge: ROLLBACK,<br/>eelmine seis jääb"| F
    TX --> OK["SUCCESS<br/>aktiivne import"]
```

`run-monthly` teeb seda iga uue faili kohta kindlas järjekorras: kuude kaupa, kuu sees kuriteod → tulemused → läbiotsimised. Ebaõnnestunud fail teisi ei peata. Pärast laadimist kontrollivad seoseid SQL-vaated: seoseta tulemusi ja negatiivseid ajavahesid loendatakse, aga laadimist need ei blokeeri. Kontrollid ja tasemed on [andmelepingu kvaliteedikataloogis](03_andmeleping.md#3-kvaliteedikataloog).

## Kihid

| Kiht | Kus | Sisu |
|---|---|---|
| Failikiht | `data/` (ei ole repos) | `raw/`: algfailid. `incoming/`: kuufailid (sisendkaust, jääb arhiiviks). `reports/`: impordiaruanded |
| Põhitabelid | PostgreSQL | Kontrollitud read: `crime`, `outcome`, `stop_search`. Vastavustabelid: `crime_type`, `outcome_type`, `search_outcome`. Logid: `monthly_run`, `import_run`, `quality_count`, `quality_example` |
| Vaated | PostgreSQL | Andmeletid `mart_1…mart_5` ja abivaade `crime_outcome_summary`. Seosekontrollide vaated `quality_unlinked_outcome` ja `quality_negative_time_to_first_outcome`. Aruandevaated `report_*`. Kõik on tavalised vaated ja näitavad alati praegust seisu |

Miks toorkihti ega vahetabelit pole: [ADR-0001](adr/0001-kihid-ilma-vahetabelita.md). Võtmed: [ADR-0002](adr/0002-asendusvotmed.md).

## Algandmed

Andmebaasi laaditakse ainult veerud, mida vajavad andmeletid, seosed või kontrollid. Iga veeru reegel (tüüp, kohustuslikkus, mis juhtub puuduva või vigase väärtusega) on [väljade lepingus](03_andmeleping.md#2-väljade-leping). Profileerimise leiud on failis [02_profileerimine.md](02_profileerimine.md).

**`london-street.csv`: kuriteod (12 veergu)**

| Veerg | Laaditakse | Roll |
|---|---|---|
| `Crime ID` | jah | Seos tulemustega, andmeletid 3–4. ASB-l puudub |
| `Month` | jah | Kuriteo kuu. Peab võrduma faili kuuga |
| `Reported by` | jah | Politseiüksus (piirkonna kõrgeim tase) |
| `LSOA code`, `LSOA name` | jah | LSOA tase. Nimest tuletatakse linnaosa (33 Londoni linnaosa või `Outside London`) |
| `Crime type` | jah | Kuriteoliik vastavustabelist. ASB-rida ei laadita |
| `Falls within`, `Longitude`, `Latitude`, `Location` | ei | `Falls within` kordab veergu `Reported by`. Koordinaate kontrollitakse, aga ei laadita |
| `Last outcome category`, `Context` | ei | Viimane seis, mitte tulemuste ajalugu. `Context` on tühi |

**`london-outcomes.csv`: menetlustulemused (10 veergu)**

| Veerg | Laaditakse | Roll |
|---|---|---|
| `Crime ID` | jah | Seos kuriteoga. Kohustuslik |
| `Month` | jah | Tulemuse kuu (andmelett 4) |
| `Outcome type` | jah | Tulemuse liik vastavustabelist. Määrab süüdistuse (andmelett 3) |
| Asukohaveerud (7) | ei | Andmeletid 3–4 piirkonda ei vaja |

**`london-stop-and-search.csv`: läbiotsimised (15 veergu)**

| Veerg | Laaditakse | Roll |
|---|---|---|
| `Object of search` | jah | Eesmärk (andmelett 5). Puuduv väärtus = grupp „teadmata” |
| `Outcome` | jah | Vahistamine (andmelett 5) vastavustabelist |
| `Date` | ei | Ainult kontroll: ajatempel, kuu = faili kuu. Periood tuleb impordi metaandmetest |
| Ülejäänud 12 veergu (koordinaadid, sugu, vanusegrupp, etniline päritolu, seadus jne) | ei | Andmelett ei kasuta |

## Riskid

| Risk | Mõju | Maandus lahenduses | Tõend |
|---|---|---|---|
| Vigane fail: kodeering, päis, struktuur, ainult päis | Vale või poolik kuu andmebaasis | Faili tuvastuse ja struktuuri kontrollid annavad `FAILED`-i enne laadimist. Kuu varasemad andmed jäävad alles, teised failid imporditakse | `test_validate.py`, `test_import.py` |
| Palju vigaseid kirjeid | Ebatäpsed andmeletid | Vigane kirje lükatakse tagasi koos reanumbri ja põhjusega. Üle 1% tagasi lükatud ridu muudab kogu faili `FAILED`-iks (`too_many_rejected_rows`) | `test_validate.py` |
| Sama fail tuleb uuesti | Topeltread | SHA-256: aktiivse impordiga sama sisu jääb vahele (`SKIPPED`). Kui uusi faile pole, on tulemus `NO_NEW_DATA` | `test_import.py`, `test_monthly.py` |
| Kuu fail parandatakse | Vanad ja uued read segamini | Uus sisu asendab ühes tehingus ainult oma tüübi ja kuu read | `test_import.py` |
| Asendusfail on kärbitud või poolik, aga muidu korrektne | Kuu andmed vähenevad märkamatult | Kui laaditavaid ridu on alla 50% sama kuu aktiivse impordi ridadest, saab fail `FAILED`-i enne kustutamist (`sharp_drop_in_rows`). Vana kuu jääb alles. Kärpimine üle 50% piiri jääb märkamata | `test_import.py` |
| Kuu fail jääb tarnimata | Kuu andmestik on osaline, käivitus on ikkagi `SUCCESS` | Kuu ja käivituse aruanne hoiatab, kui failitüübil oli eelmises kuus edukas import, aga sellel kuul mitte (`report_missing_file`) | `test_report.py` |
| Tõrge laadimise ajal | Poolik kuu | Andmed ja logid ühes tehingus. Tõrke korral tehakse tagasipööramine, `FAILED` kirjutatakse eraldi tehingus ja eelmine seis jääb | `test_import.py` |
| Andmebaasiühendus kaob | Käivitus katkeb | Kogu käivitust korratakse kuni 3 korda (60 s, 300 s). Uus katse impordib ainult selle, mis on veel uus | `test_monthly.py`, `test_retry.py` |
| Protsess kukub käivituse ajal | Read jäävad olekusse `STARTED` | Järgmine käivitus sulgeb need (`FAILED`, „interrupted”). Ajastaja proovib kuud uuesti | `test_monthly.py` |
| Kaks käivitust korraga | Samaaegsed kirjutamised | PostgreSQL-i advisory lock: teine käivitus või käsitsi import keeldub. Kõik kirjutamised käivad lukku hoidva sessiooni kaudu | `test_monthly.py` |
| Ajastaja on tähtajal maas | Kuu jääb vahele | Käivitamisel teeb ajastaja puuduva kuu järele. Katkenud käivitus ei loe kuud tehtuks | `test_monthly.py`, `test_schedule.py` |
| Kuu kuritegude fail ebaõnnestub, tulemused laaditakse | Tulemused ilma kuriteota | Aruanne näitab märget. Seoseta tulemusi loendab vaade `quality_unlinked_outcome` ja need kaovad, kui kuritegu laaditakse | `test_report.py`, `test_marts.py` |
| Aruannet ei saa kirjutada | Aruanne puudub | Andmed ja staatus jäävad kehtima, väljumiskood 2. Aruande saab hiljem käsuga `report --run ID` | `test_report.py` |
| Allika formaat muutub | Vale tõlgendus | Uus või muudetud veerg → `unexpected_header` `FATAL`. Uus kategooria väärtus laaditakse muutmata, see on teadmata ja logitakse (WARN) | `test_validate.py` |
| Väga suur kuufail | Mälu saab otsa | **Maandamata:** fail loetakse korraga mällu. Teadaolev piirang | Teadaolev piirang. Vt README jaotist [„Piirangud ja edasiarendused”](../README.md#piirangud-ja-edasiarendused). |
| `.env`-i sattumine reposse | Juurdepääs andmebaasile | Parool on ainult failis `.env`, mis on `.gitignore`-s. Repos on `.env.example` | Käsitsi kontroll 8.4 käigus: lähtekoopia ei sisaldanud `.env`-i. Fail on `.gitignore`-is. |

## Privaatsus ja turve

- Andmed on avalikud politsei andmed.
- **Läbiotsimiste andmestikus otsesed isikutunnused puuduvad:** nimesid, isikukoode ega aadresse ei ole. Täpne aeg (sekundini), koordinaadid ja demograafilised tunnused (sugu, vanusegrupp, etniline päritolu) võivad aga **koos olla tundlikud**, sest nende kombinatsioon võib väikeses piirkonnas kitsendada inimeste ringi.
- Lahendus laadib läbiotsimistest andmebaasi ainult eesmärgi, tulemuse ja perioodi (kuu). Aeg, koordinaadid ja demograafilised tunnused jäävad CSV-failidesse: algfailidesse (`data/raw/`) ja kuufailidesse (`data/incoming/`). Kaust `data/` ei ole repos.
- Kuritegude tabelis on asukoht LSOA täpsusega (väike statistiline piirkond). Koordinaate ei laadita.
- Menetlustulemuste tabelisse asukohavälju ei laadita.
- Andmebaasi parool on failis `.env`, mis ei lähe giti. Andmebaasi hostiport (vaikimisi 55432) on seotud ainult aadressiga `127.0.0.1`: ühenduda saab sama masina pealt, teistest masinatest mitte. Compose'i teenused ühenduvad aadressil `db:5432`.
