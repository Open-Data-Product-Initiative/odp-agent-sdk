# Ongelmaraportti: sanastopalvelun `/search`-pyynnöt aikakatkaisevat

**Testipäivä:** 8.12.2026

**Testijakso:** noin 07.34–07.46 UTC (11.34–11.46 UTC+4)

**Testaaja:** Open Data Products SDK:n Semantics-laajennus

**Vaikutus:** JSON-payloadin attribuuttien semanttinen analyysi jää osittaiseksi

## Tiivistelmä

Laajemman sanastohaun `/search`-päätepisteeseen muodostui HTTPS-yhteys, mutta testatuissa pyynnöissä vastaus ei saapunut ennen asiakkaan aikakatkaisua. Erillisessä 30 sekunnin testissä ei vastaanotettu lainkaan vastaustavuja eikä HTTP-statuskoodia.

Vertailun vuoksi erillinen SPARQL-päätepiste vastasi samana testijaksona. Tämä havainto ei yksin osoita ongelman sijaintia: syy voi olla hakupalvelussa, sen käyttämässä taustapalvelussa tai verkkopolulla.

## Testatut palveluosoitteet

- Laajempi sanastohaku: `https://skosmosapi-git-skosmos.2.rahtiapp.fi/search`
- SPARQL: `https://fuseki-skosmos.2.rahtiapp.fi/ds/sparql`

Testiyhteydessä ei käytetty API-tunnusta. Ylläpitäjä voi tarkistaa, onko kyseisille päätepisteille tai testikäytölle asetettu todennus- tai muita käyttövaatimuksia.

## Mitä tehtiin

1. Analysoitiin sääaseman esimerkki-JSON, josta tunnistettiin 68 erillistä hakutermiä. Sanastopalveluihin lähetettiin kenttien nimistä muodostettuja hakutermejä, ei payloadin arvoja.
2. Kokeiltiin kaksivaiheista hakua: ensin tarkka SKOS-käsitteen haku SPARQLilla ja tarvittaessa laajempi `/search`-haku.
3. Ensimmäinen tavallinen SDK-ajo sai tuloksia, mutta pysähtyi analyysin 30 sekunnin hakuaikarajaan. Kenttien haut täydennettiin erillisellä testiohjelmalla, joka käytti enintään kolmea samanaikaista hakua ja hyödynsi saman testin aikana kertynyttä paikallista välimuistia.
4. Toistettiin neljä laajaa hakua erillisessä diagnostiikkatestissä SDK:n kautta. Lopuksi testattiin yksi laaja haku `curl`-komennolla 30 sekunnin aikakatkaisulla ja SPARQL-päätepiste erillisellä vertailupyynnöllä.

## Havaitut tulokset

Koko 68 kentän koostetussa analyysissa:

| Tulos | Kenttiä |
| --- | ---: |
| Ehdokkaita, jotka vaativat tarkistusta | 5 |
| Onnistunut haku, ei ehdokkaita | 2 |
| Haku epäonnistui | 61 |

Tarkka SPARQL-vaihe valmistui kaikkien 68 kentän osalta. Tulokset koostettiin myös aiemmin välimuistiin tallennetuista hauista; kyse ei siis ollut yhdestä 68 kentän CLI-ajosta. Epäonnistumiset eivät tarkoita, ettei käsitteitä olisi sanastossa.

### SDK:n virheilmoitus

Laajaa hakua toistettiin termeillä `temp in`, `wind speed 10 min avg`, `rain day mm` ja `wheat`. Kaikissa neljässä testissä saatiin sama poikkeusketju:

```text
ValueError: Vocabulary service request failed
  caused by:
TimeoutError: The read operation timed out
```

Haut päättyivät noin 10–11 sekunnissa. SDK:n yksittäisen palvelupyynnön aikakatkaisuraja on 10 sekuntia. Aiemman 61 virheen tarkkoja poikkeuksia ei tallennettu, joten yllä oleva tarkka virhe perustuu näihin neljään uusintatestiin.

### Erillinen HTTP-testi

```bash
curl --silent --show-error --max-time 30 \
  --output /dev/null \
  --write-out 'http_status=%{http_code} dns=%{time_namelookup} connect=%{time_connect} tls=%{time_appconnect} first_byte=%{time_starttransfer} total=%{time_total}\n' \
  'https://skosmosapi-git-skosmos.2.rahtiapp.fi/search?term=temp%20in'
```

Testin tulos:

```text
curl: (28) Operation timed out after 30001 milliseconds with 0 bytes received
http_status=000 dns=0.002172 connect=0.182233 tls=0.376261 first_byte=0.000000 total=30.001492
```

`http_status=000` on curlin merkintä siitä, ettei HTTP-vastausta saatu. Se ei ole palvelimen palauttama HTTP-statuskoodi. Koska vastausta ei saatu, käytettävissä ei ole palvelimen virhetekstiä tai vastausrunkoa.

### SPARQL-vertailu

```bash
curl --silent --show-error --max-time 12 \
  --output /dev/null \
  --write-out 'http_status=%{http_code} total=%{time_total}\n' \
  'https://fuseki-skosmos.2.rahtiapp.fi/ds/sparql?query=ASK%20%7B%7D'
```

Vertailupyynnön tulos oli `http_status=200` ja kokonaisaika noin 1,25 sekuntia. Kyseinen kevyt ASK-kysely ei vastaa kaikkia varsinaisia käsitteiden hakukyselyjä, mutta osoittaa, että tämä SPARQL-pyyntö sai vastauksen testiajankohtana.

## Odotettu toiminta

`/search`-päätepiste palauttaa kohtuullisessa ajassa HTTP-vastauksen: joko hakutulokset, onnistuneen tyhjän tuloksen tai virhetilanteessa HTTP-virheen ja mahdollisen virhekuvauksen. Testissä käytetty SDK odottaa onnistuneelta haulta JSON-taulukkoa.

## Pyyntö palvelun ylläpitäjälle

Voisitteko tarkistaa yllä mainitulta testijaksolta `/search`-päätepisteen ja sen taustariippuvuuksien lokit sekä selvittää, miksi pyynnöt eivät palauttaneet vastausta? Erityisen hyödyllistä olisi tietää:

- Ovatko ilmoitetut päätepisteet ja `/search?term=...` oikea tapa käyttää palvelua?
- Vaaditaanko pyyntöihin tunnus, muita otsakkeita tai tiettyjä kyselyparametreja?
- Näkyikö testijaksolla hitaita pyyntöjä, ruuhkaa, taustapalvelun odotusta tai virheitä?
- Mikä on palvelun suositeltu asiakaspuolen aikakatkaisu ja sallittu samanaikaisten pyyntöjen määrä?
- Onko palvelun tilalle, häiriöille tai käyttörajoille dokumentaatiota?

Tässä raportissa ei ole esimerkkipayloadin arvoja eikä tunnuksia. Tarvittaessa voimme toimittaa erikseen asiakkaan diagnostiikkatiedot ja sopia uudesta yhteisestä testistä.
