# MolStat

MolStat henter statistikk og restanse fra LVMS og leverer behandlede CSV-filer til Power BI. Hemato og Solide har statistikk og restanse. Flow, FISH og Preanalyse har statistikk. Patologer bruker bare PAT-TID-STØP-SNITT-OU. Statistikk bygges fra januar 2024 når rapporten mangler dekkende arkivhistorikk. Senere kjøringer henter fra siste arkiverte sluttdato minus to dager til i dag, separat for hver rapport. FISH bruker én kalendermåneds overlapp for begge rapportene; nyeste uttrekk erstatter eldre rader i sin bestillingsperiode. Alle rapporter prøver hele den manglende perioden først. Ved forbigående LVMS-feil deles den feilede perioden i kalenderår, deretter kalendermåneder; bekreftede deluttrekk gir kontrollpunkter etter avbrudd. Patolog støtter flere labber i samme kommaseparerte Lab-felt. Utvidet labfilter bygger historikken på nytt med kontrollpunkter for det valgte filteret. Restanse henter fortsatt hele perioden fra januar 2024. Se [uttrekk og robust Prøvesøk 1. november](docs/UTTREKK-OG-PROVESOK-2026-11-01.md).

## Oppsett

Start med `MOLSTAT_INSTALL.cmd` og deretter `MOLSTAT_START.cmd`. På jobb-PC med Python FELLES brukes den medfølgende start-/installasjonsflyten. Se [JOBBS-PC.md](JOBBS-PC.md).

Velg datarot, SharePoint-mappe og LVMS-adresse i Innstillinger. Velg din egen enhetsfil (JSON) for hver aktivert enhet. For Hemato og Solide kan du velge en separat restansefil, eller bruke restanseinnholdet i enhetsfilen. Valgte filer brukes direkte, også etter omstart. Ingen config-kopier eller standardfiler opprettes.

La MolStat være åpent for automatisk oppdatering hver dag. Velg timer og minutter i **Innstillinger → Automatikk → Daglig kl.**, og trykk **Valider og lagre**. Standard er **07:00**. Alle aktiverte enheter kjøres med sine statistikk-/restanseoppgaver og publisering. Excel-søk oppdateres bare ved kjøring av Hemato og Solide. PC-ens lokale klokke brukes. Forsinkede kjøringer tas igjen etter valgt tidspunkt. Tidsstyringen krever ingen ekstra exe eller Windows-oppgave. Se [daglig automatikk](docs/AUTOMATIKK.md) og [oppsett på jobb-PC](JOBBS-PC.md).

Appen trenger ingen CSV-/Excel-oppslagsfiler eller legeregister. Gamle lookup-stier ignoreres. Analyseoppslag med grupper, navn, priser og normer kobles i Power BI. MolStat beholder tidsstempler og beregnbare intervaller; oppslagsavhengige verdier er tomme eller ikke beregnet.

Registeret importerer bare nye eller endrede statistikkarkiver etter første fullstendige kontrollpunkt. Historiske Power BI-filer og Excel-søket beholder hele datagrunnlaget. Ved samlet kjøring bygges Excel én gang til slutt. Se [ytelsesmålinger og oppgraderingsatferd](docs/YTELSE.md).

Solide eksporterer metodevalg fra analyseresultattidspunktet på `EKSTRAKSJON-OU` og ekstraksjonsslutt fra analyseresultattidspunktet etter den opprinnelige Solide-regelen. Interne datokontroller hindrer at manglende tidspunkter blir null dager. Myriad og Idylla inngår i PRE. Se [Solides tidsdefinisjoner](docs/SOLIDE-TIDSFORLOP.md) for de fire tidsleddene, forutsetninger og historiske databegrensninger. Grupper og 15-dagersfrister vedlikeholdes i `Analyse_lookup.xlsx` og hentes av begge Power BI-rapportene.

## Lagring

Hemato bekrefter resultatlinjer mot eksakte bestillinger for analysekoder
som hentes i begge rapportrollene. Hemato/Solide kontrollerer også at
eksisterende Prøvesøk og databasen fortsatt bruker samme ID-koblinger.
Se [analysebestillinger og MolStat-ID](docs/HEMATO-ANALYSE-ID-2026-11-05.md).

Patolog oppdaterer også eldre ankomstmåneder med åpne prøver eller uferdige
glass. Avsluttede perioder kontrolleres på nytt etter 30 dager for å fange
senere endringer. Se [patologdata for RA, RH og UL](docs/PATOLOG-LAB-2026-11-04.md).

```text
Valgt datarot/
  database/
    molstat.sqlite3
    backups/
  data/
    raw/
    processed/
  Prøvesøk.xlsx
```

Ved oppgradering flyttes den gamle databasen fra `data/molstat.sqlite3`, og gamle `raw/` og `processed/` flyttes under `data/`. En verifisert databasekopi beholdes før flytting. Lukk alle andre MolStat-vinduer før første oppstart med ny versjon. Ved låsing eller kollisjoner stoppes flyttingen; ingen tom erstatningsdatabase opprettes.

Eksisterende `config/` og `work/` på en annen PC slettes ikke blindt: velg først egne JSON-filer utenfor gammel config, og bevar eventuelle uavklarte nedlastinger. Ny versjon oppretter ingen av disse mappene. Midlertidige jobber ligger privat under data/raw og ryddes når nedlastingene er arkivert.

Rådata og databasen publiseres ikke. Bare avtalte rapportkolonner sendes til valgt SharePoint-mappe. Prøvesøk.xlsx kan genereres fra databasen. Formler, data og arkstruktur beskyttes mot utilsiktede endringer; bare de gule søkefeltene og søketypen kan redigeres. Excel anbefaler skrivebeskyttet åpning, og søket kan brukes i den modusen. Patolog publiserer `Prøver.csv`, `Glass.csv`, `Signeringer.csv`, `Grupper.csv`, `Periode.csv`, `Leger.csv` og `Prioriteter.csv` i SharePoint-mappen `lege/`. De samme tabellene beholdes lokalt under `data/processed/lege/powerbi/`. Patologtabellene beholder prøvenummer, glass-ID og legeidentitet som i den lokale modellen. Nye kjøringer lager og publiserer ikke `prosess.csv`.

## Utvikling

```powershell
python -m pip install -e ".[dev]"
python -m pytest
```

Tester bruker syntetiske data og egne JSON-fixtures under tests/. Repoet inneholder appkoden, tester og start-/installasjonsfiler. Power BI-prosjekter, oppslag, rådata, databaser og byggeartefakter inngår ikke.
