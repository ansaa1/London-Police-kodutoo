# Etapp 8: testimine

Kõigepealt on lühike nõuete kaart: kus iga nõue on täidetud. Seejärel kaetuse kaart: iga nõude tõend on seotud testi või kontrolliga, mis seda näitab. Etapis 8 leitud lüngad on kaardi lõpus.

## Nõuete kaart N1–N7

| Nõue | Fail või käsk |
|---|---|
| **N1** Andmestruktuur (tüübid, võtmed) ja import CSV-st Pythonis | `sql/001_runs.sql`–`004_quality.sql`, `crime-pipeline init-db`; `src/crime_pipeline/importer.py`, `store.py`; käsud `import`, `run-monthly`. Võtmed: [ADR-0002](adr/0002-asendusvotmed.md) |
| **N2** Andmekvaliteet Pythonis, faili ja kirje tasandil | `src/crime_pipeline/validate.py`, `areas.py`; kataloog [03_andmeleping.md](03_andmeleping.md#3-kvaliteedikataloog); leiud [02_profileerimine.md](02_profileerimine.md) ja `notebooks/02_profiling.ipynb`; logid `quality_count`, `quality_example` |
| **N3** Igakuine automaatne import, korduvad impordid, tõrked | `src/crime_pipeline/monthly.py`, `lock.py`, `schedule.py`; Compose teenus `scheduler`; käsk `run-monthly` |
| **N4** Impordi aruanne: maht, kvaliteet, vead | `sql/006_report.sql`, `src/crime_pipeline/report.py`; käsk `report --run ID` / `--month YYYY-MM`; failid `data/reports/` |
| **N5** Viis SQL-andmeletti | `sql/005_marts.sql` (`mart_1…mart_5`), [07_andmeletid.md](07_andmeletid.md), ristkontroll `sql/checks/marts_crosscheck.sql` |
| **N6** Dokumentatsioon | [README.md](../README.md), [arhitektuur.md](arhitektuur.md), ADR-id |
| **N7** AI kasutus | README jaotis [„AI kasutus”](../README.md#ai-kasutus) |
| **T1–T4, E1** PostgreSQL, Python, korratav käivitus, esitatavad failid | `docker-compose.yml`, `Dockerfile`, `.env.example`, `requirements*.txt`; README [„Käivitamine”](../README.md#käivitamine) |

## Kaetuse kaart

**Testikomplekt 2026-12-07:** 111 testi, kõik rohelised: 49 ühiktesti (`pytest`) ja 62 integratsioonitesti (`pytest -m integration`, vajab `docker compose up -d db`). Kogu komplekt jookseb ~10 s. Integratsioonitestid loovad iga testi jaoks tühja andmebaasi ja kustutavad selle pärast.

**Kohe roheliseks läinud testid** kontrolliti ajutise koodirikkega: kood muudeti, test pidi punaseks minema, kood taastati ja taastamist kontrolliti `cmp`-ga. Seda põhimõtet on kasutatud etappides 4–8. Kui samas repos töötab paralleelselt teine sessioon, tehakse rike ajutises koopias, et teine sessioon ei kasutaks vahepeal muudetud koodi.

| Nõue ja tõend | Test või kontroll |
|---|---|
| **N1** DDL, võtmed, `init-db` korduvalt | `test_schema.py`: kaks `init-db`-d, skeem ja algandmed samad, hiljem muudetud vaste säilib; liitvälisvõti lükkab teise perioodi rea tagasi |
| **N1** loetud = laaditud + põhjendatult tagasi lükatud (`row_balance`) | `test_schema.py::test_success_needs_all_counters_and_balance`, `test_import.py::test_broken_balance_rolls_back_the_whole_import`, `test_validate.py` (tasakaal igas failitüübis). Päris andmetel: aruande kooskõla 98/98 |
| **N2** vigased failid, failitasand | `file_missing_or_empty` puuduv ja tühi fail (`test_import.py`), `unrecognized_file_name` vale nimi (`test_monthly.py`), `file_not_utf8` mitte-UTF-8, `unexpected_header` vale päis, `malformed_csv_line` vale väljade arv, tühi rida (veateade „0 fields”) ja sulgemata jutumärk, CSV lugemise kiirtee (jutumärkideta ja jutumärkides komaga väli loetakse samamoodi), `no_records` ainult päis, `too_many_rejected_rows` üle 1% ja täpselt 1% (`test_validate.py`) |
| **N2** vigased kirjed | Kõik 21 kirjekontrolli `test_validate.py`-s tmp-failidega: street (kõik 15 street-faili kontrolli; `duplicate_record_removed` eraldi testiga: ainult `Last outcome category` poolest erinev rida eemaldatakse, teise liigi või asukohaga rida jääb; `no_location` eraldi testiga), outcomes (`whitespace_trimmed`, `invalid_crime_id`, **`invalid_month`**, `unknown_category`, `outcome_without_crime_id`, `missing_outcome_type`, `exact_copy_kept`), läbiotsimised (`whitespace_trimmed`, `unknown_category`, `exact_copy_kept`, `invalid_search_date`, `missing_search_purpose`, `missing_search_outcome`, kuupäev ilma kellaajata) |
| **N2** kvaliteedilogi andmebaasis | `test_import.py`: eduka impordi logi koos näidetega, ebaõnnestunud impordi logi, failikontrolli tõrge ainult FATAL-kontrolliga |
| **N2** seosed | `test_marts.py`: `unlinked_outcome` kaob, kui kuritegu saabub; `negative_time_to_first_outcome` = andmeleti 4 vastuolulised |
| **N3** sama fail uuesti → vahele | `test_import.py::test_same_file_again_is_skipped`, `test_monthly.py::test_unchanged_folder_gives_no_new_data_and_imports_nothing` |
| **N3** parandatud fail asendab kuu | `test_import.py::test_changed_file_for_the_same_month_replaces_the_period`, `test_outcomes_replace_only_the_outcomes_of_the_period`, `test_monthly.py::test_changed_file_of_a_loaded_month_is_imported_again` |
| **N3** idempotentsus andmete sisule | **uus:** `test_import.py::test_earlier_content_delivered_again_replaces_the_newer_one` (A → B → A annab A read). Päris andmetel: teine `run-monthly` → `NO_NEW_DATA`, ridade arvud samad |
| **N3** rikutud fail ebaõnnestub, teised imporditakse | `test_monthly.py::test_failed_file_does_not_stop_the_others_and_gets_a_new_chance`, `test_only_visible_csv_files_are_read_and_a_bad_name_fails_without_stopping_the_run`, `test_import.py::test_cli_imports_every_file_and_fails_if_one_failed`; tulemused laaditakse ka siis, kui kuu kuritegude fail ebaõnnestus: `test_outcomes_are_imported_although_the_street_file_of_the_month_failed` |
| **N3** kärbitud asendusfail ei tühjenda kuud | `test_import.py::test_much_smaller_file_fails_and_keeps_the_loaded_month` (10 → 4 rida: `FAILED`, `sharp_drop_in_rows`, kuriteod ja andmeleti 2 muutus samad), `test_file_with_half_of_the_rows_of_the_active_import_is_loaded` (täpselt 50% laaditakse) |
| **N3** tõrge pärast kustutamist jätab eelmised andmed | `test_import.py::test_failure_after_delete_rolls_back_to_the_previous_import` (päästik `COPY` ajal, võrdlus väärtuste järgi), `test_file_rejected_before_loading_fails_and_keeps_the_period` |
| **N3** katkestus ja taastumine | `test_monthly.py::test_lost_connection_during_an_import_reaches_the_retry_of_the_run` (PostgreSQL lõpetab sessiooni `COPY` ajal, käivitus korratakse), `test_rows_left_started_by_a_crash_are_closed_and_the_file_is_imported`, `test_scheduler_retries_a_crashed_run_but_not_a_finished_run_with_failed_files`, `test_retry.py` |
| **N3** tühi käivitus → `NO_NEW_DATA` | `test_monthly.py::test_empty_folder_gives_no_new_data`, `test_unchanged_folder_gives_no_new_data_and_imports_nothing`; puuduv kaust → `FAILED` |
| **N3** kaks käivitust ei jookse korraga | `test_monthly.py::test_second_run_while_one_is_running_is_refused`, `test_manual_import_is_refused_during_a_run`, `test_every_write_of_a_run_comes_from_the_session_that_holds_the_lock` |
| **N3** tarne ja ajastus | `test_split_monthly.py` (3 testi), `test_schedule.py`, `test_monthly.py::test_scheduler_runs_once_for_a_due_month_and_catches_up_after_downtime` |
| **N4** aruande vaated, käsk, kooskõla | `test_report.py` (15 testi): hoiatus, kui eelmises kuus laaditud failitüüp sellel kuul puudub (käivitus jääb `SUCCESS`-iks, läbiotsimiste kohta enne nende algust ei hoiatata), impordi ajalugu ja aktiivne import, kooskõla ja selle rikkumine, käivituste logi, kvaliteet koos näidetega, kuu ja käivituse aruanne terminalis ja failis, märge ebaõnnestunud kuritegude faili kohta, `FAILED` ja `NO_NEW_DATA` aruanne, aruande tõrge → kood 2 |
| **N5** andmeletid ja ristkontroll 1 ↔ 2 | `test_marts.py` (9 testi). Päris andmetel `sql/checks/marts_crosscheck.sql` 36/36 ([07_andmeletid.md](07_andmeletid.md)) |
| **T4** korratav käivitus, konfiguratsioon | `test_config.py`, `test_cli.py` (puuduv seadistus, kättesaamatu andmebaas → väljumiskood 1) |
| **N6** puhta keskkonna test README järgi | Tehtud 2026-12-06: kõik README käsud töötasid. Leitud üks lünk, mis parandati ja kontrolliti uuesti, vt [Puhta keskkonna test](#puhta-keskkonna-test-readme-järgi) |

## Etapis 8 leitud lüngad

| Lünk | Miks see oli lünk | Test | Kontroll |
|---|---|---|---|
| L1: sisu idempotentsus A → B → A | `same_content_already_loaded` peab vahele jätma ainult **aktiivse** impordiga sama sisu. Ükski test ei kontrollinud, et varem nähtud, aga hiljem asendatud sisu imporditakse uuesti | `test_earlier_content_delivered_again_replaces_the_newer_one` | Kui `same_content_already_loaded` võrreldi vanima, mitte viimase eduka impordiga, läks punaseks ainult see test |
| L2: outcomes-faili rida teisest kuust (`invalid_month`) | `invalid_month` oli testitud ainult street-failil. Outcomes-faili kontrolli eemaldamisel ei läinud ükski test punaseks | `test_outcome_row_with_a_missing_wrong_or_other_month_is_rejected` | Kontrolli eemaldamisel läks punaseks ainult see test |

Ei ole lünk: `unexpected_header` päisekontroll on kõigi failitüüpide puhul sama (`validate.py`), erinevad ainult päisekonstandid. Korrektse faili laadimine tõendab iga failitüübi puhul, et õige päis võetakse vastu. Vale päise tagasilükkamist tõendab olemasolev `unexpected_header` negatiivne test. Päris protsessi tapmise testi ei lisatud, sest sessiooni katkestamine `COPY` ajal, maha jäänud `STARTED` read ja lukk on testitud ning kaart konkreetset lünka ei näidanud.

## Puhta keskkonna test README järgi

Tehtud 2026-12-06. Eesmärk oli kontrollida, et esitatavate failide põhjal saab lahenduse käivitada ainult README juhiseid järgides.

**Keskkond**
- Ajutisse kausta kopeeriti ainult esitatavad 51 faili (`git ls-files --others --exclude-standard`): ilma `.env`-i, `data/`-ta ja töö arhiivifailideta.
- `.env` loodi käsuga `cp .env.example .env`. Muudeti ainult parool (juhuslik) ja port.
- Compose projekti nimi oli `smit84` (`COMPOSE_PROJECT_NAME`), port 55484, andmemaht `smit84_pgdata`. Olemasolev projekt `smit` ja selle andmebaasid jäid puutumata.
- Sisend: päris algfailide päis ja read kuudest 2015-03 ja 2015-04 (kuni 300 rida kuus, muutmata kujul) samade failinimedega kaustas `data/raw/`. Kõik kolm failitüüpi, kokku 1623 rida. Läbiotsimiste andmestik algab 2015-03 keskelt, sellest kuust on 123 rida. Kuu 2015-05 (900 rida) jäeti kõrvale uue kuufaili kontrolliks.

**Tulemus README sammude kaupa**

| README samm | Tulemus |
|---|---|
| 1 `cp .env.example .env` | Fail loodud, parool muudetud |
| 2 `docker compose up -d db` | Andmemaht ja konteiner loodud, andmebaas `healthy` |
| `db-check` | Ühendus olemas, PostgreSQL 18.7, väljumiskood 0 |
| 3 `init-db`, kaks korda | 6 SQL-faili, mõlemad korrad väljumiskoodiga 0 |
| 4 jagamiskäsk (`--entrypoint python -v "$PWD/scripts:…"`) | 6 kuufaili: street 600, outcomes 600, stop-and-search 423 rida |
| 5 `run-monthly` | `SUCCESS`, 6 faili, loetud 1623, ASB 117, tagasi lükatud 0, laaditud 1506. Aruanne trükiti ja kirjutati faili `run-1.md`. Kooskõla 6/6, väljumiskood 0 |
| Teine `run-monthly` | `NO_NEW_DATA`, aruanne `run-2.md` |
| `report --run 1`, `report --month 2015-04` | Mõlemad väljumiskoodiga 0, kuu aruanne kirjutati faili `month-2015-04.md` |
| Andmeletid (`psql`) | Kõik viis vaadet annavad ridu, `mart_5_arrest_share` 6 eesmärgigruppi |
| Igakuine automaatne import: `docker compose up -d`, `logs scheduler` | Ajastaja käivitus („scheduler started: run-monthly on day 1 at 03:00 UTC”) ega teinud uut käivitust, sest pärast viimast tähtaega oli lõpetatud käivitus olemas |
| Uus kuufail `incoming/`-i + `run-monthly` | Kuu 2015-05 kolm faili: `SUCCESS`, 3 uut faili, laaditud 849. Varasemaid faile uuesti ei imporditud |
| Peatamine `docker compose down`, uuesti `up -d` | Andmemaht jäi alles, ridade arvud samad (732 / 900 / 723), järgmine `run-monthly` → `NO_NEW_DATA` |
| Arendus ilma Dockerita | venv Python 3.14-ga, jagamine, `run-monthly` hostilt (`NO_NEW_DATA`), `pytest` 45 ja `pytest -m integration` 60 testi rohelised |
| `docker compose down -v` | Konteinerid, võrk, andmemaht `smit84_pgdata` ja ehitatud kujutised eemaldati (`--rmi local`). Olemasolevad andmebaasid jäid alles |

**Leitud lünk ja parandus**

| Lünk | Parandus | Uus kontroll |
|---|---|---|
| L3: README ütles, millistes vaadetes analüüsiküsimuste vastused on, aga mitte seda, kuidas neid vaadata | Lisatud käsk `docker compose exec db psql -U politsei -d politsei -c 'SELECT * FROM mart_5_arrest_share'` (jaotis „Esmane käivitus”) | Käsk käivitati uuendatud README-st puhtas keskkonnas: 6 rida, väljumiskood 0 |

**Ühenduse kordustest pärast pordi sidumist aadressiga 127.0.0.1**

Pärast testi muudeti `docker-compose.yml`: andmebaasi hostiport on seotud ainult aadressiga `127.0.0.1` (varem kõigi liidestega, `0.0.0.0` ja `[::]`). Ühenduse osa korrati eraldi Compose projektis `smit84b` (51 esitatavat faili, `.env` näidisest, port 55484). Täisimporti ei korratud.

| Kontroll | Tulemus |
|---|---|
| `docker port` | `5432/tcp -> 127.0.0.1:55484`, muid seoseid pole |
| `db-check` hostilt (`localhost:55484`) | Ühendus olemas, väljumiskood 0 |
| `db-check` Compose'i seest (`docker compose run --rm app db-check`, `db:5432`) | Ühendus olemas, väljumiskood 0 |
| `pytest -m integration` hostilt | 60 testi rohelised |
| Ühendus masina võrguaadressilt | Keelatud (pordile `127.0.0.1` ühendus õnnestub) |
| Koristus | `smit84b` konteinerid, võrk, andmemaht ja kujutis eemaldatud, olemasolevad andmebaasid alles |

Muus osas ei olnud vaja juhendist kõrvale kalduda. Ainus erinevus on projekti nimi, mis anti keskkonnamuutujaga, et test ei läheks olemasoleva projektiga segi. README käske selleks ei muudetud. Väikese sisendiga ei kontrollitud README väiteid, mis käivad täisandmete kohta (98 faili, kestus „mõni minut”). Need on kontrollitud pärisandmetel, vt allpool.

## Pärisandmete kontroll 2026-12-07 (eraldatud Compose projekt)

Kõik 98 kuufaili imporditi kahte ajutisse andmebaasi: üks enne ja teine pärast ülevaatuse parandusi. Arendusandmebaase ei muudetud.

| Kontroll | Enne | Pärast |
|---|---|---|
| Kuriteod tabelis = andmelett 1 kokku | 2 210 264 | 2 160 758 |
| Eemaldatud korduvkirjed (`duplicate_record_removed`, varem `exact_copy_removed`) | 27 951 | 77 457 |
| Andmelett 2, 2017-05 muutus | +5,94% | +7,52% |
| Andmelett 1 = andmelett 2 kuude kaupa | 0 erinevat kuud | 0 erinevat kuud |
| Andmeletid 3 ja 4 kokku | 10,39%, 1,20 kuud | samad |
| Asukohata kuriteod (`no_location`) | – (ei loendatud) | 33 205 |
| Ristkontroll `marts_crosscheck.sql` | 36/36 (vanad oodatud väärtused) | 36/36 (uued oodatud väärtused) |
| Esimene `run-monthly`, 98 faili | 328 s | 309 s |
| `report --run 1` / `report --month 2016-03` hiljem | 0,4–0,7 s / 0,4 s | 0,4–0,5 s / 0,4–0,5 s |
| `report_import` aktiivsete importide loendus | sama tulemus kahe alampäringuga impordi kohta | 0 erinevat rida, üks loendus impordi kohta |

Hosti koormus oli 3–7 ja korraga muutus mitu asja, seega ajad (sh 328 → 309 s) on suunavad. Mõõdetud kiirenemine on CSV lugemise kiirtee oma (vt [07_andmeletid.md](07_andmeletid.md#mõõtmine-2026-12-07-kitsaskohad-ja-võimalused)). Aruandehoiatus tabab andmetes päris juhtumit: 2017-05 läbiotsimiste fail puudub.

## Pärisandmete kontroll (`check_stage7`, enne korduvkirjete reegli muutmist)

| Kontroll | Tulemus |
|---|---|
| Teine `run-monthly` (98 faili kaustas) | `NO_NEW_DATA`, 3 s, väljumiskood 0, aruanne `run-2.md`. Ridade arvud samad: 2 210 264 / 1 947 050 / 302 623, `import_run` 98 rida |
| Esmalaadimise aruanne `report --run 1` ilma muu koormuseta | 35 s külma vahemäluga, 17 s sooja vahemäluga. Kooskõla 98/98 |
| Kuu aruanne `report --month 2016-03` | 1 s |
| Andmelettide ristkontroll | 36/36 (etapp 7) |

Teadaolev piirang (katvad indeksid): pärast kuuimporte loetakse uute lehtede ridu tabelist, kuni autovacuum uuendab visibility map'i. Seda ei mõõdetud.
