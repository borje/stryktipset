# Stryktipset radgenerator

Webbsida som hämtar veckans Stryktipset från Svenska Spel (odds, svenska folket och
tio tidningars tips), genererar valfritt antal rader och laddar ner en fil för
*Externa systemspel* hos Svenska Spel.

```sh
uv sync
uv run stryktipset          # öppna http://127.0.0.1:8000
uv run pytest               # tester
```

### Docker

```sh
docker compose up -d --build   # http://127.0.0.1:8000
```

Imagen bygger på `python:3.12-alpine` (ca 70 MB) och kör som icke-root med skrivskyddat
filsystem. Porten exponeras bara på localhost. Lägg en reverse proxy (t.ex. Caddy) framför
för HTTPS och inloggning.

Anropen till Svenska Spel cachas i servern och delas av alla användare: öppen omgång 5 min,
pågående omgång 60 s och avgjord omgång 24 h. Om API:t inte svarar visas senast hämtade data.

## Så funkar det

- **Sannolikhet per match** = vägd mix av oddsens sannolikheter (bookmakermarginalen
  bortnormaliserad), tio tidningars tips (antal tidningar / 10, lätt utjämnat) och
  svenska folkets streck. Vikterna ställs med reglage och normaliseras över de källor
  som finns för matchen.
- **Värdespel:** förskjuter radvalet mot tecken som folket understreckar jämfört med
  modellen (p' ∝ p·(p/streck)^styrka). Chansen till 13 rätt visas fortfarande enligt
  den oförskjutna modellen. Strecken är osäkra tidigt i veckan.
- **Spikar och garderingar:** under *Spela* i matchtabellen väljer du vilka tecken som får
  förekomma per match (1 = spik, 2 = halvgardering). Uteslutna tecken kommer aldrig med.
- **Tidningstips:** visas automatiskt om Svenska Spels API har dem, annars kan de fyllas i
  för hand via *Fyll i tidningstips själv*.
- **Sparas i webbläsaren:** inställningar (antal rader, metod, vikter) samt spikar och
  manuella tips per omgång (localStorage).
- **Metoder:** *Slumpa enligt sannolikhet* (unika rader dragna enligt modellen),
  *De mest sannolika raderna* (exakt topp N) eller *Reducerat system med garanti*.
- **Reducerat system med garanti:** spikar och garderingar i *Spela* ger ett fullt system.
  Verktyget väljer få rader (girig mängdtäckning, sannolikhet som utslagsfråga, sedan
  rensning av överflödiga rader) så att minst en rad har 10–13 rätt (valbart) om alla
  resultat ligger inom garderingarna. Mycket stora system avvisas.
- **Rättning:** rader sparas i webbläsaren när filen laddas ner (senaste 12 omgångarna),
  eller så laddar du upp en fil. Under matcherna rättas mot aktuell ställning (uppdateras
  varje minut), efteråt mot slutresultat och utdelning från Svenska Spel.
- **Fil:** `Stryktipset` på första raden, sedan `E,1,X,2,…` per enkelrad (CRLF). Max 10 000 rader
  (2 200 för Spela tillsammans) och 20 000 kr. Formatet följer Svenska Spels filbeskrivning för
  Externa systemspel, se kopian i [etnt/stryktipset](https://github.com/etnt/stryktipset/blob/main/README-external-stryktipset-format.md).

## Datakälla

`https://api.spela.svenskaspel.se/draw/1/stryktipset/draws` är Svenska Spels inofficiella
JSON-API, samma som deras webbplats använder, och det kan ändras utan förvarning. Fältet
`tioTidningarsTips` har varit tomt sedan hösten 2026. Då kan tipsen fyllas i manuellt på sidan.
