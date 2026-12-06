# ADR-0002: andmetabelitel on asendusvõtmed, tulemustelt kuritegudele välisvõtit pole

**Staatus:** vastu võetud
**Kuupäev:** 2026-12-06
**Otsustaja:** autor (andmemudeli koostamisel)

## Kontekst

N1 nõuab andmetüüpe ja võtmeid. Ühelgi kolmest andmetabelist ei ole looduslikku unikaalset võtit:

| Tabel | Kandidaat | Miks ei sobi |
|---|---|---|
| kuriteod | `Crime ID` | Kordub ka pärast korduvkirjete eemaldamist: 18 588 ID-l on mitu liiki (P2). Read, mis erinesid ainult laadimata veeru `Last outcome category` poolest, eemaldatakse korduvkirjetena enne laadimist (2026-12-07) |
| menetlustulemused | (`Crime ID`, kuu, liik) | Kordub, sest identsed read säilitatakse (P3) |
| läbiotsimised | puudub | ID-d pole ja identsed read säilitatakse (P5) |

Lisaks laaditakse ka tulemused, mille kuritegu andmebaasis ei leidu (33 556 rida, P4). Kuritegu võib saabuda hiljem.

## Otsus

1. Igal andmetabelil on **asendusvõti** (`bigint GENERATED ALWAYS AS IDENTITY`). Looduslikku unikaalsust ei nõuta.
2. **Välisvõti on ainult seal, kus seose puudumine on viga:** andmerida → `import_run`.
3. **Tulemuselt kuriteole välisvõtit ei ole.** Seose puudumist loendab kontroll `unlinked_outcome`.
4. **Kategoorialt vastavustabelile välisvõtit ei ole.** Tundmatu väärtus laaditakse muutmata (N5, `unknown_category`), vaated kasutavad `LEFT JOIN`-i.
5. Perioodi veerg: kuritegudel ja tulemustel on see `month` (alati võrdne faili perioodiga, `invalid_month`), läbiotsimistel eraldi `period`. Kõigil andmeridadel on `import_run_id`.
6. **Perioodi vastavus on andmebaasis tagatud liitvälisvõtmega.** `import_run` tabelil on unikaalsus (`import_run_id`, `period`). Kuriteo ja tulemuse rida viitab sellele paarina (`import_run_id`, `month`), läbiotsimise rida paarina (`import_run_id`, `period`). Laadimine tagab vastavuse juba Pythonis (`invalid_month`, `invalid_search_date`). Liitvälisvõti on viimane turvavõrk: perioodi asendamine sõltub täielikult sellest, et rea kuu = impordi periood, ja vale kuuga rida kustutaks järgmisel impordil valesid andmeid.

## Kaalutud variandid

### A: asendusvõti igal andmetabelil (valitud)

| Mõõde | Hinnang |
|---|---|
| Keerukus | madal |
| N1 | täidetud: igal real on primaarvõti |

**Plussid:** iga rida on üheselt viidatav, näiteks logist. Lihtne.
**Miinused:** perioodi uuesti laadimisel saavad read uued võtmed, nii et väljastpoolt neile viidata ei tohi.

### B: primaarvõtmeta tabelid

| Mõõde | Hinnang |
|---|---|
| Keerukus | madalaim |
| N1 | ei ole täidetud |

**Plussid:** kõige lihtsam.
**Miinused:** üksikut rida ei saa üheselt viidata.

### C: kuriteo olem eraldi tabelis

Tabel `crime` (`Crime ID` PK, kuu, LSOA) ja kuriteokirjete tabel liigiga. P2 järgi on kuu ja LSOA ID kohta alati samad.

| Mõõde | Hinnang |
|---|---|
| Keerukus | kõrge |
| N1 | täidetud |

**Plussid:** normaliseeritud mudel. Andmeletid 3–4 loendavad otse olemeid.
**Miinused:** P2 on vaatlus, mitte garantii, nii et selle tagamiseks oleks vaja lisakontrolli. ID-ta kuritegu (`missing_crime_id`) ei mahu sellesse mudelisse. Välisvõtit tulemustelt ei saaks ikkagi kasutada (P4).

## Kompromissid

Looduslik võti tähendaks kas andmete kaotamist (koopiate või liikide eemaldamist) või oletust, mida andmed ei garanteeri. Asendusvõti täidab N1 ilma andmeid muutmata. Selle hind on, et võtmed ei ole impordist importi püsivad.

## Tagajärjed

- **Lihtsamaks läheb:** laadimine. Perioodi asendamine on lihtsalt kustutamine ja `COPY`.
- **Raskemaks läheb:** andmebaas ise ei taga kuriteo ega tulemuse unikaalsust. Seda tagavad lepingu reeglid (`duplicate_record_removed`) ja seosekontrollide loendurid.
- **Hiljem üle vaadata:** kui allikas hakkab andma unikaalset tulemuse või läbiotsimise ID-d, saab lisada loodusliku unikaalsuse.

## Tegevused

1. DDL: asendusvõtmed, liitvälisvõti (`import_run_id`, periood) ja indeksid perioodile ning `Crime ID`-le (3.4).
2. Dokumentatsioon: asendusvõtmed ei ole püsivad identifikaatorid (etapp 9).
