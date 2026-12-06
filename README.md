# Londoni politsei andmete igakuine import

Lahendus impordib Londoni politsei kolm CSV-andmestikku PostgreSQL-i: registreeritud kuriteod, menetlustulemused ja isikute läbiotsimised. Andmekvaliteeti kontrollitakse Pythonis nii faili kui ka kirje tasandil. Import käivitub kord kuus ise, impordib ainult uued või muutunud kuufailid ja koostab iga käivituse kohta aruande. Analüüsiks on viis SQL-andmeletti.

[Käivitamine](#käivitamine)

Täpsem kirjeldus (andmevoog, kihid, riskid ja privaatsus) on failis [`docs/arhitektuur.md`](docs/arhitektuur.md).

## Ülesanne

Andmeinseneri kodutöö (SMIT). On antud kolm CSV-faili Londoni politsei andmetega. Eesmärk on automatiseeritud lahendus, mis impordib andmed regulaarselt, töötleb neid ja valmistab analüüsiks ette.

| Nõue | Sisu | Kus täidetud |
|---|---|---|
| N1 | PostgreSQL-i andmestruktuur (andmetüübid, võtmed), import CSV-st Pythonis | [Andmemudel](#andmemudel), `sql/`, `src/crime_pipeline/importer.py` |
| N2 | Andmekvaliteedi probleemid tuvastatakse ja käsitletakse Pythonis faili ja kirje tasandil, valikud on põhjendatud | [Andmekvaliteet](#andmekvaliteet), `src/crime_pipeline/validate.py` |
| N3 | Automaatne import: kontrollib iga kuu uusi andmeid, arvestab korduvate importide ja tõrgetega | [Igakuise impordi töövoog](#igakuise-impordi-töövoog) |
| N4 | Igakuine impordi aruanne: andmete maht, kvaliteediprobleemid ja vead | [Impordiaruanne](#impordiaruanne) |
| N5 | SQL-andmeletid viiele küsimusele | [Analüüsiküsimused ja andmeletid](#analüüsiküsimused-ja-andmeletid) |
| N6 | Dokumentatsioon: kirjeldus, paigaldus ja käivitus, tehnilised valikud, piirangud | see README, [`docs/`](docs/) |
| N7 | AI kasutuse kirjeldus | [AI kasutus](#ai-kasutus) |

Tehnilised nõuded: PostgreSQL; import, kvaliteet ja automaatika Pythonis; lahendus on korratavalt käivitatav. Nõuete ja testide täpsem kaart on failis [`docs/08_testimine.md`](docs/08_testimine.md).

## Analüüsiküsimused ja andmeletid

| # | Küsimus | Vaade |
|---|---|---|
| 1 | Kuritegude arv kuude, piirkondade ja kuriteoliikide lõikes | `mart_1_crimes` |
| 2 | Muutus võrreldes eelmise aasta sama kuuga | `mart_2_year_over_year` |
| 3 | Kui suur osa identifikaatoriga kuritegudest on viinud süüdistuse esitamiseni | `mart_3_charge_share` |
| 4 | Keskmine aeg kuriteo registreerimisest esimese menetlustulemuseni | `mart_4_time_to_first_outcome` |
| 5 | Kui suur osa läbiotsimistest lõpeb vahistamisega, eesmärgi lõikes | `mart_5_arrest_share` |

Definitsioonid, reeglid, ristkontrollid ja piirangud on failis [`docs/07_andmeletid.md`](docs/07_andmeletid.md). Ingliskeelsed definitsioonid on ka vaadete kommentaarides (`\d+ mart_1_crimes`). Läbivad põhimõtted:
- ASB (antisotsiaalne käitumine) ei ole kuritegu.
- Registreerimata tähendab teadmata (NULL), mitte „ei toimunud”.
- Süüdistus ei ole süüdimõistmine.

Andmeletid 3 ja 4 on kohordi (kuriteo kuu) kaupa. Kogu perioodi arvu saamiseks liida lugejad ja nimetajad. Kuu protsentide või keskmiste keskmine annaks väikestele kuudele liiga suure kaalu:

```sql
-- Süüdistuse osakaal kogu perioodil: lugejate summa / nimetajate summa
SELECT round(100.0 * sum(charged) / sum(crimes_with_id), 2) AS charged_pct
FROM mart_3_charge_share;                      -- 10.39

-- Keskmine aeg esimese tulemuseni: kuude summa / tulemusega kuritegude arv
SELECT round(sum(months_sum)::numeric / sum(crimes_with_outcome), 2) AS avg_months
FROM mart_4_time_to_first_outcome;             -- 1.20
```

Kuude vaated jäävad alles. Seoseta tulemuste arv on eraldi vaates `quality_unlinked_outcome`, mitte andmeletis.

## Arhitektuur

```mermaid
flowchart LR
    subgraph FILES["Failikiht: data/"]
        RAW["raw/<br/>3 ajaloolist CSV-faili"] -->|"split_monthly.py"| INC["incoming/<br/>kuufailid YYYY-MM-london-*.csv"]
        REP["reports/<br/>impordiaruanded .md"]
    end
    SCH["Ajastaja<br/>Compose teenus scheduler"] -->|"kord kuus"| RUN
    MAN["Käsitsi<br/>docker compose run app"] --> RUN
    INC --> RUN["run-monthly, Python<br/>faili tuvastus, struktuur,<br/>kirjed, ridade arvestus"]
    subgraph DB["PostgreSQL 18"]
        T["Põhitabelid<br/>crime, outcome, stop_search<br/>ja vastavustabelid"]
        LOG["Meta- ja kvaliteedilogid<br/>monthly_run, import_run,<br/>quality_count, quality_example"]
        V["Vaated<br/>andmeletid mart_1 kuni mart_5,<br/>seosekontrollid, aruandevaated report_*"]
        T --> V
        LOG --> V
    end
    RUN -->|"üks tehing faili kohta"| T
    RUN --> LOG
    V -->|"report"| REP
```

Andmebaasis on ainult kontrollitud read, logid ja vaated. Vaated näitavad alati tabelite praegust seisu. Vahetabelit ega toorkihti ei ole ([ADR-0001](docs/adr/0001-kihid-ilma-vahetabelita.md)).

## Andmestik

| Algfail | Suurus | Andmeridu | Periood | Kuufaile |
|---|---|---|---|---|
| `london-street.csv`: registreeritud kuriteod ja ASB | 680 MB | 2 946 479 | 2014-06 … 2017-05 | 36 |
| `london-outcomes.csv`: menetlustulemused | 464 MB | 1 947 050 | 2014-06 … 2017-05 | 36 |
| `london-stop-and-search.csv`: isikute läbiotsimised | 62 MB | 302 623 | 2015-03 … 2017-04 | 26 |

Ülesandes on ainult ajaloolised failid. Igakuist tarnet simuleerib skript `scripts/split_monthly.py`, mis jagab algfailid kuufailideks. Lahendus näeb ainult kuufaile, nagu päris kuutarne puhul. Veergude ülevaade on [arhitektuuridokumendis](docs/arhitektuur.md#algandmed). Laadimise ja valideerimise reeglid on [väljade lepingus](docs/03_andmeleping.md#2-väljade-leping).

## Stack

| Komponent | Tööriist |
|---|---|
| Andmebaas | PostgreSQL 18 (Docker) |
| Import ja kvaliteet | Python 3.14, pandas, psycopg 3 |
| Ajastus | Compose teenus `scheduler`. Orkestraatorit ei kasutata (vt [Tehnilised valikud](#tehnilised-valikud)) |
| Käivituskeskkond | Docker Compose |
| Testid | pytest |

## Käivitamine

**Eeldused:** Docker koos Docker Compose'iga ja kolm algfaili. Andmed ei ole repos (~1,1 GB).

Pane algfailid täpselt nende nimedega kausta `data/raw/`:

```
data/raw/london-street.csv
data/raw/london-outcomes.csv
data/raw/london-stop-and-search.csv
```

### Esmane käivitus (käsitsi)

```bash
# 1. Seadistus: kopeeri näidis ja muuda failis .env vähemalt POSTGRES_PASSWORD
cp .env.example .env

# 2. Andmebaas (host-port 55432, ainult 127.0.0.1)
docker compose up -d db

# 3. Tabelid, vastavustabelid ja vaated (korduvkäivitus on ohutu)
docker compose run --rm app init-db

# 4. Algfailid kuufailideks: data/raw/ → data/incoming/ (98 faili)
docker compose run --rm --entrypoint python -v "$PWD/scripts:/app/scripts:ro" app scripts/split_monthly.py

# 5. Import: kõik uued kuufailid, lõpus impordiaruanne
docker compose run --rm app run-monthly
```

**Linuxis** peab konteineri kasutaja `app` (uid 1000) saama kausta `data/` kirjutada: `split_monthly.py` kirjutab kausta `incoming/` ning aruanded lähevad kausta `reports/`. Kui `data/` kuulub teisele kasutajale, lõpeb aruande kirjutamine veaga `PermissionError: [Errno 13] Permission denied: '/data/reports'`. Töötavad lahendused:

```bash
sudo chown -R 1000:1000 data                                   # data/ konteineri kasutajale
docker compose run --rm --user "$(id -u):$(id -g)" app run-monthly   # või käsk oma uid-ga
```

Kontrollitud 2026-12-07 Docker Desktopis macOS-il: nimelises Dockeri andmemahus kehtivad Linuxi failiõigused. Juurkasutaja või muu uid omanduses kaustaga tekkis ülaltoodud viga. Mõlema lahendusega kirjutati aruanne. Päris Linuxi hostil ei ole seda kontrollitud. macOS-i Docker Desktop seotud kausta omanikku ei kontrolli.

Ühenduse kontrollimiseks: `docker compose run --rm app db-check`.

Esimene import laadib kõik 98 kuufaili ja võtab mõne minuti. Õnnestunud käivitus trükib aruande, kus on `Status: **SUCCESS**` ja 98 faili, ning lõpeb väljumiskoodiga 0. Teine `run-monthly` annab tulemuse `NO_NEW_DATA`, sest uusi faile ei ole.

Andmeletid pärast importi (kasutaja ja andmebaas on failist `.env`, vaikimisi `politsei`):

```bash
docker compose exec db psql -U politsei -d politsei -c 'SELECT * FROM mart_5_arrest_share'
```

### Igakuine automaatne import

```bash
docker compose up -d                 # andmebaas ja ajastaja
docker compose logs -f scheduler     # ajastaja logi
```

Ajastaja salvestab iga käivituse aruande faili `data/reports/run-<id>.md`.

- Uus kuufail pannakse kausta `data/incoming/` nimega `YYYY-MM-london-street.csv`, `…-outcomes.csv` või `…-stop-and-search.csv`.
- Ajastaja käivitab `run-monthly` iga kuu päeval `SCHEDULE_DAY` kell `SCHEDULE_TIME` (UTC). Vaikimisi on see 1. kuupäev kell 03:00.
- Kui ajastaja oli tähtajal maas, teeb see käivitamisel puuduva kuu järele.
- Kui fail jõuab kohale pärast kuu käivitust, ei pea järgmist kuud ootama: `docker compose run --rm app run-monthly` töötleb selle kohe. Ajastus jääb igakuiseks.

### Käsud

Iga käsk käivitatakse kujul `docker compose run --rm app <käsk>`.

| Käsk | Mida teeb |
|---|---|
| `db-check` | Kontrollib andmebaasiühendust |
| `init-db` | Käivitab kausta `sql/` failid nimede järjekorras ühes tehingus. Seadistab tühja andmebaasi ja on sama skeemiga andmebaasis korduvalt käivitatav |
| `run-monthly` | Impordib kaustast `incoming/` uued ja muutunud kuufailid. Tulemus on `SUCCESS`, `NO_NEW_DATA` või `FAILED` |
| `import PATH…` | Impordib antud failid käsitsi |
| `report --run ID` | Käivituse aruanne uuesti |
| `report --month YYYY-MM` | Ühe andmekuu detailne aruanne |
| `schedule` | Ajastaja. Seda käivitab Compose teenus `scheduler` |

Väljumiskoodid:
- **0:** õnnestus.
- **1:** viga, sh vähemalt ühe faili `FAILED`.
- **2:** käivitus õnnestus, aga aruandefaili ei saanud kirjutada.

Logid lähevad stderr-i (UTC), aruanded stdout-i.

### Peatamine

```bash
docker compose down       # peatab konteinerid, andmebaas jääb alles
```

`docker compose down -v` **kustutab ka andmebaasi andmemahu** (`pgdata`): kõik imporditud andmed ja logid kaovad. Kaust `data/` jääb alles ja pärast seda tuleb alustada uuesti sammust 2.

## Saladused ja konfiguratsioon

Kõik seaded tulevad failist `.env`. Repos on ainult [`.env.example`](.env.example), päris `.env` on failis `.gitignore`.

| Muutuja | Tähendus | Vaikimisi |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Andmebaasi kasutaja, parool ja nimi | `politsei`, `change-me` (muuda), `politsei` |
| `DB_HOST`, `DB_PORT` | Ühendus hostilt. Compose'is asendatakse need väärtusega `db:5432` | `localhost`, `55432` |
| `DATA_DIR` | Andmekaust: `raw/`, `incoming/`, `reports/`. Compose'is on see `/data` (= `./data`) | `data` |
| `SQL_DIR` | DDL-failide kaust | `sql` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` või `ERROR` | `INFO` |
| `SCHEDULE_DAY`, `SCHEDULE_TIME` | Ajastaja päev (1–28) ja kellaaeg (UTC) | `1`, `03:00` |

## Igakuise impordi töövoog

`run-monthly` (ajastajalt või käsitsi) teeb järgmised sammud:

1. **Lukk.** Võtab PostgreSQL-i advisory locki. Kui teine käivitus või käsitsi import juba käib, keeldub ootamata. Eelmise katkenud käivituse `STARTED` read märgitakse `FAILED`-iks.
2. **Uued failid.** Vaatab läbi kausta `incoming/` nähtavad `.csv`-failid. Fail on uus, kui selle tüübi ja kuu aktiivse impordi SHA-256 on teine või aktiivset importi pole. Kui uusi faile pole, on tulemus `NO_NEW_DATA`.
3. **Järjekord.** Kuude kaupa, kuu sees kuriteod → tulemused → läbiotsimised.
4. **Iga fail eraldi:**
   - Faili tuvastus: fail on olemas, tüüp ja kuu on nimest tuvastatavad.
   - Faili struktuur: UTF-8, õige päis, korrektne CSV.
   - Kirjed: kirjete reeglid.
   - Ridade arvestus: loetud = laaditud + ASB + tagasi lükatud + eemaldatud korduvkirjed, tagasi lükatud ≤ 1%.
   - Mahukontroll: kui kuul on juba aktiivne import ja uues failis on alla 50% selle laaditud ridadest, lõpeb import `FAILED`-iga enne kustutamist ja vana kuu jääb alles (`sharp_drop_in_rows`).
   - Seejärel asendatakse **ühes tehingus** selle kuu read ja kirjutatakse logid.
   - Tõrke korral tehakse tagasipööramine: eelmine seis jääb alles ja fail saab staatuse `FAILED` koos põhjusega.
5. **Tulemus.** Ebaõnnestunud fail teisi ei peata ja järgmine käivitus proovib seda uuesti. Iga `FAILED` fail teeb käivituse `FAILED`-iks.
6. **Korduskatse.** Kui andmebaasiühendus kaob, korratakse kogu käivitust kuni 3 korda (pausid 60 s ja 300 s).
7. **Aruanne.** Kirjutatakse pärast tulemuse salvestamist (vt allpool).

Korduskäivitus on ohutu (idempotentne):
- sama fail jääb vahele (`SKIPPED`);
- parandatud fail asendab ainult oma tüübi ja kuu read.

## Andmemudel

| Kiht | Objektid |
|---|---|
| Põhitabelid | `crime` (kuriteod ilma ASB-ta), `outcome` (menetlustulemused), `stop_search` (läbiotsimised) |
| Vastavustabelid | `crime_type`, `outcome_type`, `search_outcome`: lähteväärtus → kategooria. Tundmatu väärtus on teadmata ja logitakse |
| Meta- ja kvaliteedilogid | `monthly_run` (käivitused), `import_run` (failid, SHA-256, loendurid, staatus), `quality_count` ja `quality_example` (leiud kontrolli kaupa) |
| Vaated | `mart_1…mart_5`, abivaade `crime_outcome_summary`, seosekontrollide vaated `quality_unlinked_outcome` ja `quality_negative_time_to_first_outcome`, aruandevaated `report_*` |

Andmetabelitel on asendusvõtmed ja tulemustelt kuritegudele välisvõtit ei ole ([ADR-0002](docs/adr/0002-asendusvotmed.md)). DDL on kaustas [`sql/`](sql/).

## Andmekvaliteet

Kontrollikataloog (kontrollide nimed, tasemed INFO, WARN, FIX, REJECT, FATAL) on [andmelepingus](docs/03_andmeleping.md#3-kvaliteedikataloog). Leiud on kirjas [profileerimise dokumendis](docs/02_profileerimine.md) ja märkmikus [`notebooks/02_profiling.ipynb`](notebooks/02_profiling.ipynb). Olulisemad leiud kogu ajaloo impordist:

| Leid | Arv | Käsitlus |
|---|---|---|
| ASB-read (ilma `Crime ID`-ta, ei ole kuriteod) | 708 264 | Ei laadita, loendatakse (`asb_not_loaded`) |
| Kuritegude failis korduvkirjed: sama `Crime ID` ja kõik veerud peale `Last outcome category` samad | 77 457 (neist täiesti identseid 27 951) | Eemaldatakse, esimene rida jääb (`duplicate_record_removed`) |
| Tulemuste failis identsed read | 154 644 | Säilitatakse kui eraldi sündmused, loendatakse (`exact_copy_kept`) |
| Läbiotsimiste failis identsed read | 11 765 | Säilitatakse kui eri isikud, loendatakse (`exact_copy_kept`) |
| Läbiotsimise eesmärk puudub | 86 467 | Eraldi grupp „teadmata” (`missing_search_purpose`) |
| Laaditud kuriteol pole ühtegi asukohaveergu | 33 205 | Laaditakse teadmata asukohaga, loendatakse (`no_location`) |
| Tulemused, mille kuritegu andmetes puudub (`unlinked_outcome`) | 24 032 ID-d, 33 556 rida | Laaditakse, loendatakse vaates |
| Tulemus registreeritud enne kuriteo kuud (`negative_time_to_first_outcome`) | 832 kuritegu | Andmeleti 4 keskmisest väljas, eraldi arvuna |
| Tagasi lükatud read | 0 | Üle 1% tagasi lükatud ridu muudab faili `FAILED`-iks (`too_many_rejected_rows`) |

Laaditud: kuriteod 2 160 758, tulemused 1 947 050, läbiotsimised 302 623. Iga aktiivse impordi „laaditud” võrdub ridade arvuga tabelis (98/98).

**Testid:** 111 testi, kõik rohelised (2026-12-07). Neist 49 on ühiktestid (`pytest`) ja 62 integratsioonitestid (`pytest -m integration`). Nõuete ja testide kaart on failis [`docs/08_testimine.md`](docs/08_testimine.md).

## Impordiaruanne

Iga `run-monthly` (ka ajastaja oma) koostab lõpus käivituse aruande:
- staatus ja failid staatuse kaupa;
- edukate importide maht;
- kvaliteedileiud kontrolli kaupa koos kuni viie näitega, sh asukohata kuritegude arv (`no_location`);
- vead;
- kooskõla tabelitega;
- hoiatus võimaliku tarnepuudujäägi kohta: failitüübil oli eelmises kuus edukas import, aga sellel kuul mitte. Käivituse staatus jääb `SUCCESS`-iks. Läbiotsimiste kohta hoiatatakse alles pärast nende esimest kuud (2015-03). Praegustes andmetes puudub 2017-05 läbiotsimiste fail ja selle kuu aruanne hoiatab.

Aruanne trükitakse terminali ja salvestatakse faili `data/reports/run-<id>.md`.

```bash
docker compose run --rm app report --month 2016-03   # → data/reports/month-2016-03.md
docker compose run --rm app report --run 1           # käivituse aruanne uuesti
```

- Kuu aruandes on iga impordikatse eraldi real: kas import on aktiivne ja kas see asendas varasema.
- Kui käivitus katkeb ootamatu veaga, salvestatakse see `FAILED`-ina ja aruanne kirjutatakse ikkagi faili. Kui andmebaas ei olnud kättesaadav, koosta aruanne hiljem käsuga `report --run ID`.
- Aruanne loeb ainult vaateid `report_import`, `report_run`, `report_quality`, `report_quality_example` ja `report_missing_file` ([`sql/006_report.sql`](sql/006_report.sql)).
- Seosekontrollide arve aruandes teadlikult ei ole. Need on eraldi vaadetes `quality_unlinked_outcome` ja `quality_negative_time_to_first_outcome`.

## Tehnilised valikud

| Valik | Põhjus | Viide |
|---|---|---|
| Orkestraatorit pole, ajastaja on väike Compose teenus | Töö on üks igakuine käivitus. Lukk, korduskatse ja vahelejäänud kuu järeletegemine on lahenduses endas. Airflow lisaks teenuseid, mida ülesanne ei vaja | `src/crime_pipeline/schedule.py` |
| CSV → kontroll Pythonis → põhitabelid, vahetabelit pole | Kvaliteet käsitletakse Pythonis enne andmebaasi. Algfailid ja kuufailid jäävad failikihti arhiiviks | [ADR-0001](docs/adr/0001-kihid-ilma-vahetabelita.md) |
| Asendusvõtmed, tulemustelt kuritegudele välisvõtit pole | `Crime ID` kordub (76 198 ID-l mitu kirjet) ja tulemus võib olla andmetes enne kuritegu või ilma selleta (33 556 rida) | [ADR-0002](docs/adr/0002-asendusvotmed.md) |
| Korduv `Crime ID`: korduvkirjed eemaldatakse, teise liigi või asukohaga kirjed jäävad | Korduv ID on alati samas kuus ja samas LSOA-s. Read, mis erinevad ainult laadimata veeru `Last outcome category` poolest, on sama kirje eri seisuga (77 457 rida). Nende alles jätmine loendaks andmelettides 1–2 sama kuritegu mitu korda. Andmelett 1 loendab kirjeid, andmeletid 3–4 eristuvaid ID-sid | [02_profileerimine.md](docs/02_profileerimine.md) (P2) |
| Tulemuste ja läbiotsimiste identsed read säilitatakse | Neil failidel pole rea ID-d. Identne tulemus võib olla eri sündmus (nt mitu kahtlustatavat), identne läbiotsimine eri isik samal ajal ja kohas. Eemaldamiseks pole alust, koopiad loendatakse | [03_andmeleping.md](docs/03_andmeleping.md#2-väljade-leping) |
| ASB-ridu ei laadita | ASB ei ole kuritegu: ridadel pole `Crime ID`-d ega menetlustulemust. Need loendatakse aruandes | [03_andmeleping.md](docs/03_andmeleping.md#kuritegude-fail-london-streetcsv) |
| Kuu andmed asendatakse ühes tehingus | Vt [töövoog](#igakuise-impordi-töövoog). `FAILED` kirjutatakse pärast tagasipööramist eraldi tehingus | [03_andmeleping.md](docs/03_andmeleping.md#tehingud) |
| Asendusfail, milles on alla 50% aktiivse impordi ridadest, lükatakse tagasi | Kaitse kärbitud tarne vastu, mis muidu tühjendaks osa kuust. Põhjendatud mahulanguse korral tuleb kõigepealt kontrollida lähtefaili | [03_andmeleping.md](docs/03_andmeleping.md#asendusfaili-mahukontroll) |
| Fail lükatakse tagasi, kui üle 1% kirjetest on vigased | Üksik vigane kirje ei peata importi (kirje lükatakse tagasi koos põhjusega), aga süsteemne viga peatab | [03_andmeleping.md](docs/03_andmeleping.md#tagasilükkamise-lävi) |
| Kuufail loetakse korraga mällu | Korduvkirjete otsing ja 1% lävi vajavad tervet faili. Kuufail on ~13–19 MB | – |
| Tavalised vaated ja katvad indeksid, materialiseerimist pole | Vaated näitavad alati praegust seisu. Lihtsa `crime_id` indeksiga võtsid vaade `quality_negative_time_to_first_outcome` ning andmeletid 3–4 23–29 s, katva indeksiga 3–4 s | [07_andmeletid.md](docs/07_andmeletid.md#jõudlus) |
| Kategooriad vastavustabelitest | Formaati ei eeldata: tundmatu väärtus on teadmata ja logitakse (WARN) | [03_andmeleping.md](docs/03_andmeleping.md#4-vastavustabelid) |

## Piirangud ja edasiarendused

**Teadaolevad piirangud:**
- Kuufail loetakse korraga mällu: ootamatult suur fail võib mälu täita.
- Esimene import (98 faili) võtab mõõdetud keskkonnas ~5 minutit, millest umbes 80% on laadimine (`crime_id` indeksite uuendamine). Mõõtmised ja võimalused on failis [`docs/07_andmeletid.md`](docs/07_andmeletid.md#mõõtmine-2026-12-07-kitsaskohad-ja-võimalused).
- Vahetult pärast importi võivad päringud lugeda uusi ridu ka põhitabelist, kuni PostgreSQL-i automaathooldus (autovacuum) uuendab nähtavuskaarti. Selle uuendamise aega ei mõõdetud.
- Andmelett 2 on Londoni politseiüksuste registreeritud kuritegude võrdlus, mitte geograafilise Londoni oma. Sinna kuuluvad ka `Outside London` (3 570) ja teadmata asukohaga (33 205) kirjed.
- Andmeletid 3 ja 4: hilistel kohortidel on olnud vähem aega tulemuse saamiseks.
- Andmelett 5: väikestes gruppides (2–3 läbiotsimist) ei ole osakaal usaldusväärne. Identsed read on eeldatavalt eri isikud.
- Läbiotsimistel ei ole piirkonda ja kõik ajatemplid on märgitud `+00:00` (ka suveajal). Andmelett 5 kasutab ainult eesmärki ja tulemust.
- Tarned on simuleeritud ajaloolistest failidest.

Kõik andmelettide piirangud on failis [`docs/07_andmeletid.md`](docs/07_andmeletid.md#teadaolevad-piirangud).

**Edasiarendused:**
- päris allikas data.police.uk (sama mehhanism, ees on allalaadimise samm);
- tõrketeavitused;
- visuaalne töölaud;
- andmeletis 5 eraldi need vahistamised, mis on seotud läbiotsimise eesmärgiga.

## AI kasutus

**Tööriistad ja mudel:** Claude Code (töölauarakendus ja VS Code laiendus), mudel Claude Opus 5.5.

Lähtusin algsest ülesandetekstist, täpsustasin nõuete tõlgenduse ja panin paika töö ulatuse. AI-d kasutasin arutelupartnerina: palusin tal juhtida tähelepanu lahtistele küsimustele, võrrelda lahendusvariante ja aidata tööplaani sõnastada. Etappide järjekorra ja sisulised valikud kinnitasin ise.

**Milles AI aitas:**
- profileerimise päringud;
- andmelepingu ja kvaliteedikataloogi mustandid;
- koodi, SQL-i ja testide kirjutamine;
- ristkontrollid ja dokumentatsioon.

Iga sisulise valiku juures pakkus AI variante koos plusside ja miinustega. Otsuse tegi autor, sageli muudetud kujul.

**Kuidas tulemusi kontrolliti:**
- Autor kinnitas või muutis iga AI pakutud valiku. AI enda tehtud valikud märgiti eraldi ja vaadati hiljem üle.
- Kood on kirjutatud testidest lähtudes (punane → roheline). Kui test läks kohe roheliseks, rikuti koodi ajutiselt ja kontrolliti, et test läheb punaseks.
- Profileerimise leiud on märkmikus `assert`-kontrollidega.
- Kogu ajalugu imporditi päris andmetel ning tulemus võrreldi profileerimisega: aruanne ja tabelid 98/98, andmelettide ristkontroll 36/36.
- Puhta keskkonna testi tegi AI autori juhiste järgi. Esitatavate failide koopias, eraldi Compose projekti, pordi ja andmemahuga käidi README läbi algusest lõpuni. Leitud lünk parandati ja kontrolliti uuesti ([tulemus](docs/08_testimine.md#puhta-keskkonna-test-readme-järgi)).

Kasutatud skillid:
- `mattpocock-skills:grilling`: nõuete läbiküsimine;
- `data:explore-data`: profileerimine;
- `mattpocock-skills:domain-modeling` ja `engineering:architecture`: andmeleping ja ADR-id;
- `mattpocock-skills:codebase-design`: vundament ja pipeline'i moodulid;
- `mattpocock-skills:tdd`: pipeline, automaatika ja aruanne testidest lähtudes;
- `data:sql-queries` ja `data:validate-data`: andmeletid ja nende ristkontroll;
- `engineering:testing-strategy`: testimine;
- `engineering:documentation`: dokumentatsioon.

## Arendus ilma Dockerita

Vaja on Python 3.14 ja andmebaasi konteinerit (`docker compose up -d db`):

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt -e . --no-deps
.venv/bin/python scripts/split_monthly.py           # data/raw → data/incoming
.venv/bin/crime-pipeline run-monthly                # loeb .env-i töökaustast
.venv/bin/pytest                                    # ühiktestid
.venv/bin/pytest -m integration                     # vajab töötavat andmebaasi
```

## Projekti struktuur

```
src/crime_pipeline/
  cli.py            käsud ja väljumiskoodid (õhuke adapter)
  config.py         seaded .env-ist
  importer.py       ühe faili import: tuvastus → kontrollid → üks tehing
  validate.py       faili ja kirjete kvaliteedikontrollid (street, outcomes, stop-and-search)
  areas.py          LSOA nimest linnaosa
  store.py          andmete ja logide kirjutamine
  monthly.py        run-monthly: uued failid, järjekord, korduskatse, aruanne
  lock.py           lukk ja katkenud käivituste sulgemine
  schedule.py       igakuine ajastaja
  report.py         impordiaruanne Markdownina
  db.py, log.py     ühendus ja logimine
sql/
  001_runs.sql      käivituste ja failide logi
  002_reference.sql vastavustabelid ja algväärtused
  003_facts.sql     põhitabelid ja indeksid
  004_quality.sql   kvaliteedilogi
  005_marts.sql     andmeletid ja seosekontrollide vaated
  006_report.sql    aruandevaated
  checks/           andmelettide ristkontroll päris andmetel
scripts/split_monthly.py   algfailid → kuufailid (kuutarne simulatsioon)
tests/              pytest: ühik- ja integratsioonitestid
notebooks/          profileerimine (Jupyter)
docs/               arhitektuur, profileerimine, andmeleping, andmeletid, testimine, ADR-id
data/               raw/, incoming/, reports/ (ei ole repos)
```
