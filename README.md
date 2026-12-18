# Kilowatt e Banane per Home Assistant

Integrazione Home Assistant (installabile via HACS) che porta in casa il **costo reale dell'energia elettrica in €/kWh**, tutto compreso, e i **prezzi zonali a 15 minuti di oggi e domani**.

Sito: [kilowattebanane.it](https://www.kilowattebanane.it) · Dati: [endpoint pubblico per Home Assistant](https://www.kilowattebanane.it/api/ha/electricity?zone=NORD)

## Cosa risolve

La Dashboard Energia di Home Assistant sa quanti kWh consumi (Shelly, pinze, inverter), ma per trasformarli in euro le serve il prezzo reale del kWh. Il solo PUN è meno della metà della bolletta: mancano perdite di rete, dispacciamento, trasporto, oneri di sistema, accise e IVA. Le integrazioni esistenti chiedono di inserire e aggiornare a mano queste voci ogni trimestre.

Con Kilowatt e Banane:

- inserisci solo i **parametri commerciali del tuo contratto** (tipo di tariffa, prezzo o spread, quota fissa), presi dalla bolletta;
- **tutte le componenti regolate ARERA** (dispacciamento, trasporto, oneri ASOS + ARIM, accise, IVA, perdite di rete) arrivano da Kilowatt e Banane e vengono **aggiornate in automatico**;
- se vuoi, inserisci il **codice offerta ARERA**: se l'offerta è tra quelle attive sul Portale Offerte, i parametri vengono precompilati. Se non c'è (contratto vecchio, Servizio a Tutele Graduali, Maggior Tutela), inserisci i parametri a mano: funziona per qualsiasi contratto.

Nessuna API key, nessun dato personale inviato: l'integrazione scarica solo i dati pubblici (zona, tipo cliente, potenza) e fa il calcolo dentro Home Assistant.

## Sensori

| Sensore | Unità | Descrizione |
| --- | --- | --- |
| Costo reale attuale | €/kWh | Costo tutto compreso del kWh in questo momento, pronto per la Dashboard Energia. Negli attributi il dettaglio: prezzo energia, perdite, dispacciamento, rete, oneri, accisa, IVA. |
| Quota fissa mensile | €/mese | Quote fisse annue (venditore + rete + oneri + dispacciamento fisso) divise per 12. Attributi: €/giorno e €/anno. |
| Dispacciamento ARERA | €/kWh | Componente di dispacciamento `cdisp` aggiornata. Attributo: quota fissa `dispbt`. |
| Trasporto e oneri ARERA | €/kWh | `rete_per_kwh` + `oneri_per_kwh`, con le due voci separate negli attributi. |
| Prezzo zonale | €/kWh | Prezzo zonale day-ahead del quarto d'ora corrente. Attributi: slot a 15 minuti di oggi e domani, medie giornaliere, zona. |
| Fascia attuale | F1 / F2 / F3 | Fascia oraria ARERA corrente. |

### Come viene calcolato il costo reale

```
energia        = prezzo del contratto  (fisso, fisso della fascia corrente, prezzo zonale + spread, oppure sensore PUN + spread)
energia_lorda  = energia × (1 + perdite di rete)
dispacciamento = dispacciamento del venditore, se indicato, altrimenti cdisp ARERA
netto          = energia_lorda + dispacciamento + rete_per_kwh + oneri_per_kwh + accisa
costo reale    = netto × (1 + IVA)
```

È il costo marginale del kWh: le quote fisse sono nel sensore dedicato. L'eventuale esenzione accise per i residenti fino a 3 kW non viene applicata al singolo kWh.

## Installazione con HACS

1. In HACS apri il menu ⋮ in alto a destra → **Repository personalizzati**.
2. Repository: `https://github.com/Poldin/ha-kilowattebanane`, categoria: **Integrazione** → Aggiungi.
3. Cerca **Kilowatt e Banane**, installa e riavvia Home Assistant.
4. Vai in **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Kilowatt e Banane**.

Installazione manuale: copia la cartella `custom_components/kilowattebanane` in `config/custom_components/` e riavvia.

## Configurazione

**Passo 1 – fornitura**

| Campo | Valori |
| --- | --- |
| Zona di mercato | Nord, Centro-Nord, Centro-Sud, Sud, Sicilia, Sardegna, Calabria |
| Tipo di cliente | Domestico residente / Domestico non residente |
| Potenza impegnata | kW (default 3) |
| Codice offerta ARERA | facoltativo, per precompilare il passo 2 |

**Passo 2 – contratto**

| Campo | Note |
| --- | --- |
| Tipo di tariffa | Prezzo fisso monorario · Prezzo fisso a fasce (F1/F2/F3) · Variabile: prezzo zonale + spread · Variabile: sensore PUN esterno + spread |
| Prezzo fisso monorario | €/kWh, prima delle perdite di rete |
| Prezzi F1, F2, F3 | €/kWh, per le tariffe fisse a fasce |
| Spread | €/kWh, per le tariffe variabili |
| Quota fissa del venditore | €/anno |
| Dispacciamento del venditore | €/kWh; lascia 0 per usare il dispacciamento ARERA |
| Sensore PUN esterno | solo per "Variabile: sensore PUN esterno + spread" |
| Includi accise / Includi IVA | default sì |
| Coefficiente PUN | di solito 1 |
| Quota potenza del venditore | €/kW/anno, di solito 0 |

Tutti i parametri si possono modificare dopo da **Configura** sulla scheda dell'integrazione, senza rimuoverla.

### Tariffa indicizzata al PUN

Kilowatt e Banane non ridistribuisce il PUN Index del GME. Per le tariffe variabili hai due possibilità:

- **Variabile: sensore PUN esterno + spread** (consigliata se hai già un sensore del PUN, per esempio quello di `pun_sensor`): il costo reale usa il valore di quel sensore e si aggiorna appena cambia. Sono accettati sensori in €/kWh, €/MWh o c€/kWh.
- **Variabile: prezzo zonale + spread**: usa il prezzo zonale day-ahead della tua zona come approssimazione del PUN.

Il prezzo zonale è invece quello giusto per chi vende l'energia del fotovoltaico al prezzo zonale (ritiro dedicato).

## Dashboard Energia

1. **Impostazioni → Dashboard → Energia**.
2. Nella sezione **Rete elettrica**, sul consumo dalla rete, scegli **Usa un'entità che monitora il prezzo corrente**.
3. Seleziona **Costo reale attuale**.

## Grafico dei prezzi di domani (ApexCharts)

Con [apexcharts-card](https://github.com/RomRider/apexcharts-card) (HACS):

```yaml
type: custom:apexcharts-card
header:
  title: Prezzo zonale oggi e domani
  show: true
graph_span: 48h
span:
  start: day
now:
  show: true
  label: Adesso
series:
  - entity: sensor.kilowatt_e_banane_nord_prezzo_zonale
    name: Oggi
    unit: €/kWh
    type: column
    data_generator: |
      return entity.attributes.today_slots.map(s => [new Date(s.start).getTime(), s.eur_kwh]);
  - entity: sensor.kilowatt_e_banane_nord_prezzo_zonale
    name: Domani
    unit: €/kWh
    type: column
    data_generator: |
      return entity.attributes.tomorrow_slots.map(s => [new Date(s.start).getTime(), s.eur_kwh]);
```

Sostituisci l'entity_id con quello del tuo sensore **Prezzo zonale**. I prezzi di domani sono pubblicati nel pomeriggio: prima `tomorrow_available` è `false` e la lista è vuota.

## Collegare l'MCP di Kilowatt e Banane a Home Assistant Assist / Claude

Oltre ai sensori, Kilowatt e Banane espone un server **MCP** con i dati di offerte luce, prezzi e mercato:

```
https://www.kilowattebanane.it/api/mcp
```

Con il client MCP di Home Assistant puoi fare domande a voce o in chat ad Assist, per esempio *"con i miei consumi quanto risparmierei cambiando offerta?"*.

1. In Home Assistant vai in **Impostazioni → Dispositivi e servizi → Aggiungi integrazione** e cerca **Model Context Protocol**.
2. Come URL del server inserisci `https://www.kilowattebanane.it/api/mcp`.
3. In **Impostazioni → Assistenti vocali**, apri il tuo assistente e attiva **Model Context Protocol** tra gli strumenti LLM.

In alternativa puoi collegare lo stesso URL a **Claude** (connettori personalizzati) o ad altri client MCP, anche insieme ai dati della tua casa in Home Assistant.

## Fonte dati e note

- Componenti regolate: ARERA, Portale Offerte, aggiornate ogni notte da Kilowatt e Banane.
- Prezzi zonali day-ahead a 15 minuti: ENTSO-E / Energy-Charts.
- Solo energia elettrica (niente gas nella versione 0.1.0).
- L'integrazione aggiorna i dati ogni 15 minuti e ricalcola ogni minuto il quarto d'ora e la fascia correnti.

## Licenza

[MIT](LICENSE)

