# Stampa Etichette Zebra

![Licenza MIT](https://img.shields.io/badge/licenza-MIT-blue.svg)
![Python 3](https://img.shields.io/badge/python-3-blue.svg)
![Piattaforme](https://img.shields.io/badge/piattaforme-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)

Script Python per stampare etichette su stampanti termiche Zebra (es. GK420t, 203 dpi) inviando comandi ZPL direttamente alla stampante. Supporta testo (fino a 4 righe, centrato automaticamente), codice a barre Code 128, QR code e stampa in serie da file CSV.

## Requisiti

- Python 3
- **Windows**: `pip install pywin32 pyreadline3`
- **macOS / Linux**: nessuna dipendenza aggiuntiva (usa il comando di sistema `lp`)

## Uso rapido

```bash
# Modalità guidata (fa le domande a schermo)
python stampa-etichette.py

# Elenca le stampanti installate
python stampa-etichette.py --lista

# Etichetta con testo e codice a barre, 5 copie
python stampa-etichette.py -t "Vite M6" "Scaffale B3" -b 8001234567890 -n 5

# Etichetta con un QR code
python stampa-etichette.py -t "Sito web" -q https://www.example.com

# Una etichetta per ogni riga di un file CSV
python stampa-etichette.py --csv etichette.csv

# Aggiungi --prova per vedere i comandi ZPL generati senza stampare
python stampa-etichette.py -t "Prova" --prova
```

## Opzioni principali

| Opzione | Descrizione |
|---|---|
| `-t`, `--testo` | Righe di testo tra virgolette (massimo 4) |
| `-b`, `--barcode` | Codice a barre Code 128 |
| `-q`, `--qr` | Contenuto del QR code |
| `-n`, `--copie` | Numero di copie (default 1) |
| `--csv` | File CSV con una etichetta per riga |
| `-s`, `--stampante` | Nome della stampante, anche parziale (default `GK420t`) |
| `--ip` | Indirizzo IP, se la stampante è in rete (porta 9100) |
| `--larghezza` | Larghezza etichetta in mm (20–104, default 26) |
| `--altezza` | Altezza etichetta in mm (default 18) |
| `--prova` | Mostra lo ZPL generato senza stampare |
| `--lista` | Elenca le stampanti ed esce |

## File CSV

Separatore `;` oppure `,`. Intestazioni riconosciute:

```
riga1;riga2;riga3;riga4;barcode;qr;copie
```

Ogni riga del file produce una etichetta; i campi non necessari possono restare vuoti.

## Impostazioni predefinite

Le impostazioni di base si trovano all'inizio dello script e possono essere modificate secondo le proprie necessità:

```python
STAMPANTE = "GK420t"     # basta una parte del nome della stampante
LARGHEZZA_MM = 26         # larghezza etichetta (massimo stampabile: 104 mm)
ALTEZZA_MM = 18           # altezza etichetta
NASTRO = True             # True = con ribbon, False = carta termica diretta
MARGINE_MM = 2
```

## Note

- Il testo viene centrato automaticamente sia in orizzontale che in altezza, con la prima riga più grande delle altre (titolo).
- La modalità guidata (`input()`) supporta la correzione con le frecce sinistra/destra grazie a `readline` (nativo su macOS/Linux, `pyreadline3` su Windows).
- Usare `--prova` prima di stampare per verificare il risultato senza sprecare etichette.

## Licenza

Distribuito con licenza [MIT](LICENSE).
