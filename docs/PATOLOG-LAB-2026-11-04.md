# Patologdata for RA, RH og UL – 4. november 2026

Oppdateringsstrategien nedenfor beskriver leveransen 4. november. Se
[enhetsfiler og drift](APP-OPPSETT.md) for gjeldende henteperiode.

Patolog bruker rapporten `PAT-TID-STØP-SNITT-OU`. Råfilen er en semikolondelt
Windows-1252-fil med blant annet `Prøvenummer`, `Lab`, `Prosess`, `Ankomsttid`,
`GlassId`, `Ferdig farget`, `Godkjent dato` og signeringer. Excel-innpakning som
`=T("OU-PAT-HIST-RH")` fjernes under behandling.

Lab-filteret i `lege.json` er
`OU-PAT-HIST-RA,OU-PAT-HIST-RH,OU-PAT-HIST-UL`: Radiumhospitalet,
Rikshospitalet og Ullevål. `Lab` beholdes i `Prøver.csv`. Glass og signeringer
kobles til prøven med `Prøvenummer`; Power BI bruker denne koblingen ved
filtrering på sykehus. Manglende rader for et sykehus i en periode betyr ikke
at appen kan anta at filteret var feil.

## Rettet oppdatering av eldre prøver

Rapporten filtrerer på **ankomstdato**, ikke på dato for siste endring.
To dagers overlapp alene oppdaget derfor ikke at en eldre åpen prøve var
godkjent, eller at eldre glass var ferdig farget.

Hver patologkjøring henter nå:

- Nye ankomster med eksisterende to dagers overlapp.
- Ankomstmånedene som fortsatt har åpne prøver eller uferdige glass, også
  etterbestilte glass på godkjente prøver.
- Historiske perioder der den gjeldende arkivkopien er minst 30 dager gammel.
  Dette fanger også senere korrigeringer og nye etterbestillinger i tidligere
  avsluttede perioder.

Overlappende perioder slås sammen. Valgt historikkstart og dagens dato
avgrenser uttrekkene. Eksisterende oppdeling ved LVMS-feil og kontrollpunkter
etter avbrudd beholdes. Oppdatering av historikk kan øke kjøretiden.

Planleggingen bruker siste bekreftede snapshot for det aktive lab- og
prosessfilteret. En eldre åpen versjon holder ikke en senere avsluttet prøve
i oppdateringskøen. Nyeste snapshot erstatter hele sin ankomstperiode, også
når den er tom. Tomme, bekreftede uttrekk kan nå også publiseres dersom hele
det gjeldende datagrunnlaget er tomt.

## Leveranse og kontroll

Appen leverer fortsatt de samme sju tabellene: `Prøver.csv`, `Glass.csv`,
`Signeringer.csv`, `Grupper.csv`, `Periode.csv`, `Leger.csv` og
`Prioriteter.csv`. De lagres både under `data/processed/lege/powerbi/` i valgt
datarot og i `lege/` i valgt SharePoint-mappe. Power BI-filveiene trenger
ingen endring på grunn av denne apprettelsen. Ingen nye rapportvisninger
eller oppslagsfiler er påkrevd.

Testene følger RA, RH og UL fra simulert LVMS-uttrekk via arkivering og
behandling til identiske lokale/publiserte tabeller. De dekker eldre prøver
som godkjennes, glass og signeringer, etterbestillinger, endrede filtre,
30-dagers gjenhenting, periodegrenser og tomme korrigerte uttrekk.

Lokale råfiler må undersøkes separat for å bekrefte hvilke labber som faktisk
er hentet. Tester med syntetiske RH-/UL-rader bekrefter programflyten, men
erstatter ikke en kjøring mot LVMS med det valgte tre-lab-filteret.
