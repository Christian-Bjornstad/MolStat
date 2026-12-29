# MolStat TEST

Bruk en egen, tom programmappe. Pakk ut hele ZIP-filen. Behold
produksjonsinstallasjonen og eksisterende Python FELLES-avhengigheter.
Ikke kjør installasjonsskript. Bruk separate Python-prosesser for de to
vinduene, også via VPM/Citrix. Kontroller at Ivanti åpner en ny prosess.

## Før første start

1. Velg et godkjent, tilgangsstyrt område for sensitive testdata utenfor
   produksjon, synkronisert SharePoint og programmappen. Opprett mappen
   MolStat_TEST med to tomme undermapper, Datarot og Publisering.
2. Skriv den absolutte stien til MolStat_TEST på én linje i TESTROT.txt
   ved siden av startfilen. Bruk UTF-8 uten anførselstegn. En tilordnet
   nettverksdisk kan brukes. Selve MolStat_TEST og innholdet må ligge
   direkte på området uten koblinger eller omdirigeringer.
3. Kopier ved behov godkjente råarkiver med tilhørende metadata til
   Datarot\data\raw\statistics\<enhet>. Behold mappestruktur, filnavn og
   revisjoner. Bruk fysiske kopier. Utelat databaser, arbeidsfiler,
   innstillinger og tidligere publiseringer. En delvis kjøring krever
   historikk for hver manglende rapporttype.
4. Start MOLSTAT_TEST_START.cmd og lim inn kommandoen i en egen Python
   FELLES 3.14-prosess via Ivanti. Kontroller det gule MolStat TEST-merket,
   faste mapper og deaktivert automatikk. Angi LVMS-adresse og velg godkjente
   enhetsfiler under Innstillinger. Lagre. Kjør ønsket statistikk manuelt.

## Test «Ingen rader»

Bruk vanlige kjøreknapper for normal innhenting. Velg «Test «Ingen rader»»
i sidemenyen for en enkelt statistikkjøring uten restanse. Valget lagres ikke.

- **Test dato i LVMS** henter én rapport for én dag. Velg gjerne en dato
  hvor du tidligere har sett dialogen. En eventuell CSV slettes uten
  arkivering eller publisering. Bare en faktisk gjenkjent dialog gir
  bekreftelsen «LVMS viste «Ingen rader»». LVMS kan avvise fremtidige datoer.
- **Simuler alle tomme** tester tom innhenting uten å kontakte LVMS.
- **Simuler én tom** utelater valgt rapport og henter de øvrige fra LVMS.
  Ved treff brukes historikken for den utelatte rapporten. Dette oppdaterer
  testarkivet og testpubliseringen. Manglende historikk gir feil. Valget
  krever minst to rapporter, for eksempel FISH eller Solide.

## Kontroll

Kontroller at bare testområdet får database, arbeidsfiler, Excel og
publiseringer. Lokale innstillinger, logger og Edge-profil ligger i
%LOCALAPPDATA%\MolStat_TEST. En helt tom innhenting skal la publiserte
filer stå urørt. Ved delvis treff skal historikken fortsatt være med.
Ved feil sti eller overlapp med kjente produksjonsmapper stopper oppstart
eller kjøring. Kontroller TESTROT.txt og tilganger i aktuell sesjon.

Testutgaven bruker den LVMS-adressen du oppgir. Kjøringer henter reelle
rapporter. Følg lokale regler for tilgang og sletting av testdata.
