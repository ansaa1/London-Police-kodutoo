# ADR-0001: andmed laaditakse otse põhitabelitesse, vahetabelit ega toorkihti ei ole

**Staatus:** vastu võetud
**Kuupäev:** 2026-12-06
**Otsustaja:** autor (andmemudeli koostamisel)

## Kontekst

Lahendus impordib igakuiseid CSV-faile PostgreSQL-i ja valmistab need ette viie andmeleti jaoks. Kihtide valikut piiravad varasemad otsused:

- Kvaliteet kontrollitakse Pythonis enne laadimist (N2, kirjekontrollid).
- Täpsete koopiate eemaldamine ja linnaosa tuletamine toimuvad Pythonis (väljade lepingu kirjekontrollid).
- Andmebaasi laaditakse ainult read ja veerud, mida on vaja andmelettide, seoste või kontrollide jaoks.
- Andmeletid on vaated (N5).
- Import asendab perioodi andmed ühes transaktsioonis (N3).
- Algfail jääb arhiivi.

## Otsus

Kihid on **CSV arhiiv → põhitabelid → vaated**. Faili ja kirjete kontrollid toimuvad Pythonis enne laadimist. Seejärel ühes transaktsioonis:

1. kustutatakse sama failitüübi ja perioodi read;
2. `COPY` laadib valiidsed read otse põhitabelisse;
3. kirjutatakse kvaliteedilogi ja eduka impordi staatus `SUCCESS`;
4. tehakse `COMMIT`.

Tõrke korral tühistab `ROLLBACK` kustutamise, laadimise ja logi. Seejärel kirjutatakse eraldi tehingus staatus `FAILED` koos senini leitud kvaliteedileidudega. Seoste kontrollid on SQL-vaated: need näitavad seisu päringu hetkel ega ole impordi osa.

## Kaalutud variandid

### A: CSV arhiiv → ajutine tabel → põhitabelid → vaated (tööplaani ettepanek)

| Mõõde | Hinnang |
|---|---|
| Keerukus | keskmine: lisatabel ja üks lisasamm |
| Kasu | võimaldab enne põhitabelit SQL-poolset töötlust |

**Plussid:** SQL-is saab enne põhitabelisse viimist andmeid veel teisendada või ühendada.
**Miinused:** meil ei ole SQL-is midagi töödelda, kogu töötlus on Pythonis. Lisasammul pole kasu.

### B: CSV arhiiv → põhitabelid → vaated (valitud)

| Mõõde | Hinnang |
|---|---|
| Keerukus | madal |
| Kasu | atomaarsus tuleb transaktsioonist |

**Plussid:** lihtsaim lahendus. Andmed jäävad terviklikuks ka tõrke korral.
**Miinused:** kui hiljem on vaja SQL-poolset töötlust, tuleb lisada vahekiht.

### C: toorkiht andmebaasis (kõik veerud tekstina) → põhitabelid → vaated

| Mõõde | Hinnang |
|---|---|
| Keerukus | kõrge: kaks tabelikomplekti |
| Kasu | kõik lähteandmed on andmebaasis |

**Plussid:** lähteandmeid saab SQL-iga uurida.
**Miinused:** on vastuolus põhimõttega laadida ainult vajalik, dubleerib arhiivi ja kahekordistab andmemahu.

## Kompromissid

Vahetabeli või toorkihi kasu tekib ainult siis, kui töötlus toimub SQL-is. Kogu töötlus on Pythonis (N2), seega annab lihtsaim variant sama atomaarsuse väiksema keerukusega.

## Tagajärjed

- **Lihtsamaks läheb:** üks laadimise samm, vähem tabeleid ja vähem DDL-i.
- **Raskemaks läheb:** lähteandmete uurimine andmebaasis. Selleks tuleb kasutada arhiveeritud algfaili.
- **Hiljem üle vaadata:** kui mõni kontroll või teisendus kolib SQL-i, tuleb lisada vahetabel.

## Tegevused

1. DDL-is on ainult põhitabelid, metaandmete ja logi tabelid, vastavustabelid ja vaated (3.4).
2. Impordi transaktsiooni järjekord on kustutamine → `COPY` → kvaliteedilogi ja `SUCCESS` → `COMMIT` (etapp 4). Seoste kontrollid on vaated (etapp 7).
