# Enhetsfiler og drift

Se [README](../README.md) for oppsett og [jobb-PC-veiledningen](../JOBBS-PC.md) for oppgradering og feilsøking.

Enhetsfilen er JSON med schema_version=1, key, label, profile, statistics og valgfritt backlog. statistics har rapportroller med job_key, fetch_report_id, report_id og analysis_codes. Patolog har kun workflow med laboratory og process_codes. Hemato og Solide har antall, resultater og ekstraksjon; Flow/FISH har antall og resultater; Preanalyse har resultater.

Restanseinnhold består av report, analyses og columns. En separat valgt restansefil erstatter backlog-innholdet i enhetsfilen for den kjøringen. Filene leses og valideres ved jobbstart og endrer ikke en jobb som allerede kjører. Brukeren eier filplasseringen og filinnholdet; MolStat skriver dem ikke om.

Appinnstillinger lagres som schema_version=3. Eldre schema_version=2 kan leses; gamle statistics_lookup_path-felt ignoreres og eksporteres ikke videre. Innstillinger og LVMS-tilkobling ligger i LocalAppData/MolStat, uavhengig av valgt datarot. Ingen analyseoppslag eller standardenhetsfiler er med i installasjonspakken.

Statistikkens henteperiode styres av råarkivet for hver rapport, også etter manuell import. Hemato, Solide, Flow og Preanalyse starter to dager før siste arkiverte sluttdato. FISH bruker én kalendermåneds overlapp. Uten arkiv starter innlastingen 01.01.2024. Restanse bruker hele perioden fra 01.01.2024.

Patolog starter ordinære uttrekk på siste arkiverte sluttdato, inkludert selve sluttdagen. Uten dekkende arkiv for det valgte lab- og prosessfilteret henter MolStat historikken i perioder på 12 måneder. Ved forbigående LVMS-feil prøver appen 6, deretter 3 og til slutt 1 måned om gangen. Bekreftede delperioder lagres underveis, og en avbrutt innlasting fortsetter der den kom til. Hvert nytt uttrekk erstatter radene i sitt ankomstintervall. Nye svar og rettelser for prøver med tidligere ankomstdato kan oppdateres ved å importere ønsket periode manuelt.

Oversikt viser fremdrift mens jobben går: aktiv enhet, statistikk/restanse, henting med datoer, behandling, publisering og Excel-søk. Enhetskort oppdateres straks hver funksjon er ferdig eller har feilet. Fremdriftslinjen teller ferdigbehandlede oppgaver (statistikk og restanse hver for seg); den anslår ikke tidsbruk eller prosent av innleste rader. Aktivitet og medgått tid vises også under lange uttrekk. Ved feil fortsetter «Kjør aktive enheter» med neste funksjon/enhet; ved Stopp avsluttes kjøringen etter trygg opprydding.

Fremdriftskontrollen bruker Qt sin [QProgressBar](https://doc.qt.io/qt-6/qprogressbar.html), med ubestemt aktivitetsvisning under pågående arbeid og oppgaveteller for total fremdrift.
