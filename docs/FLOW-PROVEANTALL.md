# FLOW – daglig prøveantall

Rapporten PAT-DIT-ANTALL-FLOW-TAKST-OU teller SampleId per ankomstdato. Den kjøres etter eksisterende funksjoner ved Kjør aktive enheter, inkludert den planlagte daglige kjøringen. Ingen endring i eksisterende rapporter eller databaseskjema.

## Før første produksjonskjøring

1. Fullfør historisk innhenting fra 2024-01-01 til og med gårsdagen. Kontroller dekning, feil og CSV-validering i utviklingskonsollen.
2. Stopp utviklingsinnhentingen og lukk MolStat på produksjons-PC-en. Behold originalfilen som sikkerhetskopi.
3. Kopier validert master.csv fra den lokale MolStat-Dev/runtime/flow-sample-pilot-mappen til <sensitive_root>/data/processed/flow/sample_counts/master.csv. Ikke overskriv en eksisterende produksjonsmaster. Bruk godkjent intern filoverføring. Ikke legg driftsdata i GitHub.
4. Kontroller at den separate Edge-profilen flow-sample-profile har tilgang til LVMS under den ordinære brukeren.
5. Kjør en kontrollert manuell Kjør aktive enheter og sammenlign prøveantallet med LVMS. Kontroller at eksisterende rapporter fortsatt publiseres og at FLOW_SampleCounts.csv finnes i den konfigurerte FLOW-mappen i SharePoint.

## Daglig drift

Maksimalt sju manglende datoer per kjøring, eldste først. Dagens dato utelates. To sekunder mellom forsøk, 180 sekunders tidsgrense for eksportfasen, stopp etter tre påfølgende feil. OK og NO_ROWS er ferdige datoer; ERROR og TIMEOUT forsøkes på nytt ved senere kjøring. Ingen automatisk historisk innhenting hvis masterfilen mangler.

Masterfilen oppdateres atomisk etter hvert forsøk. attempts.jsonl inneholder lokal forsøkshistorikk. Bare den validerte, komplette CSV-filen publiseres; ved ufullstendig dekning beholdes forrige publisering. Kolonner: Date, SampleCount, Weekday, IsWeekend, Status.

## Gjenoppretting

Ved unormal nettleseravslutning kan .flow-browser-active ligge igjen i den separate FLOW-nedlastingsmappen. Stopp MolStat, kontroller at den eide FLOW-nettleserøkten faktisk er avsluttet, og fjern først da markøren. Ikke avslutt andre Edge-prosesser ukritisk. Kontakt driftsansvarlig hvis eierskap eller tilstand er uklar. Ikke slett masterfilen for å løse nettleserproblemer.

Ved publiseringsfeil: kontroller tilgang og synkronisering. Neste Kjør aktive enheter forsøker publisering på nytt uten å hente allerede fullførte datoer. Den generelle knappen Prøv publisering igjen omfatter foreløpig ikke prøveantall.

## Godkjenning

Før ordinær drift: bekreft GUI-status etter omstart, LVMS-autentisering, korrekt datodekning, SharePoint-synkronisering og Power BI-innlesing. Behold forrige godkjente eMolPat-release for rollback.
