# Hemato: bestilte analyser og MolStat-ID

## Hva statistikken teller

Analyselisten i valgt JSON bruker eksakt analysekode. Tekst som inneholder
`BCR-ABL1-OU` som del av en lengre tekst er ikke samme kode. En rad i
resultatuttrekket er likevel ikke alene bevis på en separat analysebestilling:
et panel kan ha parameterrader med egne, eksakte analysekoder.

For Hemato kontrolleres derfor resultatkoder som også hentes i ANTALL mot
hele den tilgjengelige bestillingshistorikken. Prøve og analysekode må
stemme. Dersom uttrekkene har eksplisitt `WorkItem`/`Workitem`/`WorkItem ID`,
må samme bestillings-ID finnes i begge rapportene. Ellers brukes eksakt
analysebestillingstidspunkt som reserveidentitet. Den samme prøven kan ha
både Hemavision og en separat bestilt fusjonsanalyse; slike bestillinger
beholdes hver for seg.

Kontrollen bruker råhistorikken, før prøvenummer fjernes fra publiserte
tabeller. Eksisterende CSV-kolonner og rapportfilveier er uendret. Egne
resultatkoder som ikke er valgt i ANTALL beholder tidligere behandling;
velg samme kode i begge rapportroller for bestillingskontroll. Standard
Hemato-oppsett har de samme analysekodene i begge roller.

Dette forutsetter at ANTALL viser reelle bestillinger. Hvis også ANTALL
presenterer panelparametere som selvstendige bestillinger, kan dagens
råkolonner ikke skille dem sikkert. Da må LVMS-uttrekket gi den faktisk
bestilte overordnede analysekoden og en entydig bestillings-ID. Det er ikke
korrekt å fjerne alle fusjonsanalyser bare fordi samme prøve har Hemavision.
Prøveregisteret beholder kildens observasjoner; denne endringen avgrenser
statistikken, ikke historiske registerobservasjoner.

## Stabile ID-koblinger

MolStat-ID kommer fra det vedvarende SQLite-registeret og leses også derfra
til Prøvesøk. Nye prøver, endret sortering og historikkinnlasting skal ikke
endre ID-ene som allerede er tildelt. Power BI skal lese `MolStat-ID` fra
resultatfilen, uten å lage ny indeks eller rangering.

Før Hemato-/Solide-kjøringer sammenligner appen nå eksisterende
`Prøvesøk.xlsx` i valgt datarot med databasens koblinger. Registeret kan ha
flere nye prøver enn arbeidsboken, men hver gammel ID må fortsatt peke til
samme prøvenummer. En tom gjenskapt database, byttede koblinger eller en
arbeidsbok med uleselige/tvetydige ID-er stopper kjøringen før publisering.
Direkte Excel-oppdatering har samme kontroll. Feilmeldingene inneholder
ikke prøvenumre.

Ved `REGISTRY_IDENTITY_CONFLICT`: behold databasen, arbeidsboken og
rapportfilene. Gjenopprett en korrekt database fra datarotens sikkerhetskopi,
eller undersøk koblingene før videre publisering. Ikke løs konflikten ved
å slette Prøvesøk eller la appen nummerere hele historikken på nytt.

Kontrollen gjelder arbeidsboken i den valgte dataroten. Den kan ikke alene
oppdage at noen åpner en annen Excel-kopi, eller at Power BI fortsatt viser
en eldre publisert versjon. Bruk samme register/datarot over tid, og oppdater
Power BI etter en fullført appkjøring. Ingen historiske ID-er remappes
automatisk.

## Hva som er verifisert

Testene gjenskaper panelparametere uten separat bestilling, reelle
fusjonsbestillinger på samme prøve, gjentatte bestillinger, eksplisitte
bestillings-ID-er, gjenskapt/byttet database, bevart Excel ved konflikt og
nye prøver uten omnummerering. De lokale oktoberuttrekkene har samsvar
mellom ANTALL og RESULTATER for alle 80 091 resultatrader.

E-posten fra november beskriver et annet publisert datagrunnlag enn de
tilgjengelige oktoberkopiene. Den konkrete feilkilden der er derfor ikke
bekreftet. Oppdateringen tetter de testede svakhetene; en endelig avstemming
av de meldte radene krever aktuelle råfiler, database/Prøvesøk og rapport fra
jobb-PC-en.
