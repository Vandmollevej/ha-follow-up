# Installér Follow Up på Raspberry Pi og test fra telefonen

## Version 0.1.2: vælg kun, hvad der skal ske ved fejl

Åbn automationens **Follow up**. Vælg **Gennemfør handlingen** eller
**Bring back state — rul tilbage**, vælg interval og antal forsøg, og afkryds
eventuelt fejlbesked. Gennemgå de læsbare forslag, aktivér Follow Up, og gem.
Detaljerne er foldet sammen under **Tilpas denne opfølgning**. Hvis HA bruger
engelsk, hedder valgene **Complete the action** og **Bring back state — roll back**.

Tilbagerulning gemmer enhedernes tilstand før kørslen og kontrollerer gendannelsen.
Den berører kun understøttede enheder i det valgte forløb. Notifikationer, scripts
og andre handlinger uden en sikker omvendt handling kan ikke fortrydes. Sådanne
forløb afvises ved valg af tilbagerulning. En manglende historisk tilstand efter
nedetid bliver aldrig gættet. En ny trigger afbryder den gamle kørsel.

Eksisterende gemte kontroller bevares ved opdatering. Visningen får automatisk
læsbare navne. Nye forslag analyserer den sidste forventede tilstand for hver
berørt enhed. Brug kun **Flere muligheder → Generér igen fra automationen**,
hvis du vil erstatte dine eksisterende kontroller med den udvidede analyse.

Follow Up installeres på **Home Assistant**, ikke som en selvstændig telefon-app.
Derefter virker brugerfladen både i HA-appen på telefonen og i browseren.

Testversionen er lavet til **Home Assistant Core 2026.12.1 eller nyere**.
Den er kontrolleret lokalt mod 2026.12.1. En nyere HA-version kan ændre interne
frontend-komponenter; se afsnittet om menuen i README.

## Åbn og installér direkte fra telefonen

[Åbn Follow Up i din Home Assistant via HACS / Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=Vandmollevej&repository=ha-follow-up&category=integration)

1. Åbn linket på telefonen. Angiv første gang den adresse, du normalt bruger til
   din Home Assistant, hvis My Home Assistant beder om den.
2. Linket åbner Follow Up som et brugerdefineret integrationsrepository i din HA.
   Vælg at tilføje repositoryet, og download integrationen dér.
3. Hvis testversionen ikke vises, vælg at vise beta-/prerelease-versioner i
   repositoryets versionsvalg, og vælg `v0.1.2-test.1`.
4. Genstart **Home Assistant Core**. Tilføj derefter **Follow Up** under
   **Indstillinger → Enheder og tjenester → Tilføj integration**.
5. Genindlæs HA-appen/browseren, og åbn **Follow up** fra automationens tre prikker.

Linket installerer på HA-værten/Raspberry Pi'en. Telefonen betjener installationen.
En ZIP-fil fra GitHub er kun alternativet til manuel installation og kan ikke
selv åbnes som en integration i HA.

## Alternativ: manuel installation med ZIP

1. Pak `Follow-Up-test.zip` ud på din pc eller telefon.
2. Find Home Assistants konfigurationsmappe på Raspberry Pi'en — den mappe,
   der indeholder `configuration.yaml`. På HA OS ses den normalt som `/config`.
   I nyere filværktøjer kan den også være vist som `/homeassistant`.
3. Kopiér den udpakkede mappe `custom_components/follow_up` ind i den eksisterende
   konfigurationsmappe. Opret `custom_components`, hvis den ikke allerede findes.
   Slutresultatet skal være `…/custom_components/follow_up/manifest.json`;
   der må ikke komme en ekstra `Follow-Up-test`-mappe imellem.
   Brug fx en eksisterende Samba-forbindelse, SSH/SFTP eller Studio Code Server.
   Det er de samme filer for Raspberry Pi og andre HA-installationer.
4. Genstart **Home Assistant Core** via **Indstillinger → System → Genstart**.
   En genindlæsning af automationer er ikke nok til at installere en integration.
5. Åbn **Indstillinger → Enheder og tjenester → Tilføj integration**.
   Søg efter **Follow Up**, vælg den, og gem standarderne.
6. Genindlæs telefonens HA-visning/browseren, så frontend-modulet bliver indlæst.
7. Åbn **Indstillinger → Automatiseringer og scener → Automationer**.
   Tryk på de tre prikker ved automationen og vælg **Follow up**.
   Det findes også i selve automationens redigeringsmenu.

Hvis menuen mangler efter en HA-opdatering, åbner du **Follow Up** i sidemenuen
og vælger automationen dér. Overvågningsmotoren er uafhængig af menutilføjelsen.

## Første test uden at ændre hele hjemmet

1. Brug én enkel testautomation og en ufarlig testlampe eller en HA-hjælper.
   Follow Up aktiveres ikke automatisk for alle dine automationer.
2. Gennemgå det genererede forslag: korrekt enhed, forventet resultat,
   PIR-betingelse, afkøling og tidligste forventede afslutning.
3. Brug **Kontrollér betingelser nu (ingen handlinger)**. Knappen sender ingen
   genforsøg til enhederne og viser, om vilkårene gælder lige nu.
4. Sæt fx interval til 10 sekunder og antal genforsøg til 2 under testen.
   Aktivér opfølgningen, aktivér Follow Up øverst, og tryk **Gem**.
5. Trigger automationen. Kontrollér en normal gennemførsel først. Ved PIR-test:
   lyset må aldrig blive håndhævet slukket, mens den angivne PIR-betingelse er falsk.
6. Prøv en fejlsituation på en testautomation. Den afsluttende handling gentages
   kun, når resultatet mangler og betingelserne stadig gælder. Allerede korrekt
   tilstand giver ingen ekstra handling.
7. Trigger igen, mens der ventes: den gamle kontrolrunde skal blive erstattet.
   Kontrollér også genstart af HA, deaktivering af automationen og fejlhistorikken.
8. Sæt interval og antal tilbage til de ønskede værdier. Standard er hvert
   120. sekund, højst 60 genforsøg — sidste forsøg ved cirka to timer for en
   opfølgning, der er klar fra begyndelsen. Den sidste tilbagemelding kontrolleres
   efter den valgte svartid.

Ventende betingelser og den oprindelige forsinkelse bruger ikke genforsøg.
Fysiske kontakter kan ikke altid genkendes som manuelle ændringer; afkrydsningen
om manuelt stop bruger den brugerkontekst, som HA medsender.

## Senere installation via HACS

Når du ønsker det, kan det offentlige repository tilføjes i HACS som et
**brugerdefineret repository** af typen **Integration**. Derefter downloades
Follow Up i HACS, HA genstartes, og samme tilføjelse under Enheder og tjenester bruges.
Det kræver ikke optagelse i HACS' standardliste. Denne testpakke melder sig ikke
selv til nogen liste og opretter ingen GitHub Actions.

## Opdatering og afinstallation

**Hvis Follow Up allerede er tilføjet, men menupunktet mangler:** Åbn Follow Up
i Marketplace/HACS, vælg version `v0.1.2-test.1`, og installér opdateringen.
Genstart Core, og luk derefter HA-appen helt og åbn den igen. Du skal ikke tilføje
integrationen en gang til. Version 0.1.1 understøtter flere af HA's menutyper og
ændrer frontend-modulets cache-id. Den manglende menu hos ejeren skal stadig
bekræftes på den faktiske telefon efter opdateringen.

Ved manuel opdatering erstattes kun `custom_components/follow_up` med den nye
version, hvorefter Core genstartes. Opsætning og historik ligger i HA's lokale
`.storage/follow_up`; den mappe skal ikke kopieres til GitHub.

Fjern først integrationen via Enheder og tjenester, fjern derefter dens
`custom_components/follow_up`-mappe, og genstart Core. De oprindelige automationer
er ikke omskrevet af Follow Up.
