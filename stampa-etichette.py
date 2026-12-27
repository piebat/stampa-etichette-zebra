#!/usr/bin/env python3
"""
Stampa etichette su Zebra GK420t (203 dpi) inviando comandi ZPL.

USO RAPIDO
  python stampa_etichette.py                      modalita' guidata (fa le domande)
  python stampa_etichette.py --lista              mostra le stampanti installate
  python stampa_etichette.py -t "Vite M6" "Scaffale B3" -b 8001234567890 -n 5
  python stampa_etichette.py -t "Sito web" -q https://www.example.com
  python stampa_etichette.py --csv etichette.csv  una etichetta per ogni riga
  Aggiungi --prova per vedere i comandi ZPL senza stampare.

FILE CSV (separatore ; oppure ,) - intestazioni riconosciute:
  riga1;riga2;riga3;riga4;barcode;qr;copie

REQUISITI
  Windows: pip install pywin32 pyreadline3
  macOS / Linux: niente da installare (usa il comando di sistema "lp")
"""

import argparse
import csv
import platform
import socket
import subprocess
import sys

try:
    import readline  # abilita le frecce (sinistra/destra, storico) nell'input da terminale
except ImportError:
    try:
        import pyreadline3 as readline  # Windows: pip install pyreadline3
    except ImportError:
        readline = None

# ------------------------- IMPOSTAZIONI DA ADATTARE -------------------------
STAMPANTE = "GK420t"     # basta una parte del nome della stampante
LARGHEZZA_MM = 26       # larghezza etichetta (massimo stampabile: 104 mm)
ALTEZZA_MM = 18          # altezza etichetta
NASTRO = True            # True = con ribbon, False = carta termica diretta
MARGINE_MM = 2
# ----------------------------------------------------------------------------

PUNTI_PER_MM = 8         # 203 dpi
FONT_MIN = 18            # circa 2,2 mm: sotto diventa illeggibile
FONT_MAX = 90
MAX_RIGHE = 4

# Byte massimi per versione di QR (correzione errori M), versioni 1-20
CAPACITA_QR = [14, 26, 42, 62, 84, 106, 122, 152, 180, 213,
               251, 287, 331, 362, 412, 450, 504, 560, 624, 666]


class ErroreEtichetta(Exception):
    """Errore spiegabile all'utente senza mostrare il traceback."""


# ------------------------------ CREAZIONE ZPL -------------------------------

def punti(mm):
    return round(mm * PUNTI_PER_MM)


def proteggi(testo):
    """Codifica i caratteri che la stampante leggerebbe come comandi."""
    testo = " ".join(str(testo).split())
    return testo.replace("_", "_5F").replace("^", "_5E").replace("~", "_7E")


def larghezza_testo(testo, corpo):
    """Stima prudente della larghezza in punti con il font 0 della Zebra."""
    unita = 0.0
    for c in testo:
        if c in "MWmw@%":
            unita += 0.85
        elif c in " .,;:!|'ijlI":
            unita += 0.32
        elif c.isupper():
            unita += 0.66
        else:
            unita += 0.55
    return unita * corpo


def corpo_adatto(testo, corpo, spazio):
    while corpo > FONT_MIN and larghezza_testo(testo, corpo) > spazio:
        corpo -= 1
    if larghezza_testo(testo, corpo) > spazio:
        raise ErroreEtichetta(f'Testo troppo lungo per l\'etichetta: "{testo}"')
    return corpo


def moduli_code128(dati):
    if dati.isdigit():
        simboli = len(dati) // 2 + (2 if len(dati) % 2 else 0)
    else:
        simboli = len(dati)
    return 11 * simboli + 35


def moduli_qr(dati):
    lunghezza = len(dati.encode("utf-8"))
    for versione, capacita in enumerate(CAPACITA_QR, start=1):
        if lunghezza <= capacita:
            return 17 + 4 * versione
    raise ErroreEtichetta("Contenuto del QR troppo lungo (massimo 666 byte).")


def crea_zpl(righe=(), barcode="", qr="", copie=1,
             larghezza_mm=LARGHEZZA_MM, altezza_mm=ALTEZZA_MM, nastro=NASTRO):
    """Restituisce i comandi ZPL di una etichetta."""
    righe = [r.strip() for r in righe if r and r.strip()]
    barcode, qr = (barcode or "").strip(), (qr or "").strip()

    if not (righe or barcode or qr):
        raise ErroreEtichetta("Etichetta vuota: serve un testo, un barcode o un QR.")
    if len(righe) > MAX_RIGHE:
        raise ErroreEtichetta(f"Massimo {MAX_RIGHE} righe di testo per etichetta.")
    if not 20 <= larghezza_mm <= 104:
        raise ErroreEtichetta("La larghezza deve essere tra 20 e 104 mm.")
    if not 10 <= altezza_mm <= 990:
        raise ErroreEtichetta("L'altezza deve essere tra 10 e 990 mm.")
    if not 1 <= copie <= 9999:
        raise ErroreEtichetta("Le copie devono essere tra 1 e 9999.")

    larghezza, altezza = punti(larghezza_mm), punti(altezza_mm)
    margine = punti(MARGINE_MM)
    spazio_l = larghezza - 2 * margine      # spazio libero in larghezza
    spazio_a = altezza - 2 * margine        # spazio libero in altezza
    campi = []

    # Codice a barre Code 128: in basso (a meta' altezza se e' da solo)
    if barcode:
        if not all(32 <= ord(c) <= 126 and c != ">" for c in barcode):
            raise ErroreEtichetta(
                f'Barcode "{barcode}": usa solo lettere non accentate, numeri e simboli comuni.')
        moduli = moduli_code128(barcode)
        # +20 moduli: zona bianca obbligatoria ai due lati del codice
        modulo = min(4, larghezza // (moduli + 20))
        if modulo < 2:
            raise ErroreEtichetta(
                f'Barcode "{barcode}" troppo lungo per {larghezza_mm} mm: '
                "accorcialo, usa un'etichetta piu' larga oppure un QR.")
        testo_sotto = 24 + 8
        blocco = spazio_a if not (righe or qr) else int(spazio_a * 0.5)
        alto = min(blocco - testo_sotto, punti(25))
        if alto < punti(5):
            raise ErroreEtichetta("Etichetta troppo bassa per il codice a barre.")
        x = (larghezza - moduli * modulo) // 2
        if righe or qr:
            y = altezza - margine - testo_sotto - alto
        else:
            y = (altezza - testo_sotto - alto) // 2
        campi.append(f"^FO{x},{y}^BY{modulo}^A0N,24^BCN,{alto},Y,N,N,A"
                     f"^FH_^FD{proteggi(barcode)}^FS")
        spazio_a = y - margine - punti(2)

    # QR: in alto a destra (centrato se e' da solo)
    if qr:
        moduli = moduli_qr(qr)
        lato_max = min(spazio_a, spazio_l // 2 if righe else spazio_l)
        scala = min(10, lato_max // moduli)
        if scala < 2:
            raise ErroreEtichetta("QR troppo grande per lo spazio disponibile: "
                                  "accorcia il contenuto o usa un'etichetta piu' grande.")
        lato = moduli * scala
        x = larghezza - margine - lato if righe else (larghezza - lato) // 2
        y = margine + (spazio_a - lato) // 2
        campi.append(f"^FO{x},{y}^BQN,2,{scala}^FH_^FDMA,{proteggi(qr)}^FS")
        spazio_l -= lato + punti(3)

    # Testo: la prima riga e' il titolo, piu' grande delle altre
    if righe:
        pesi = [1.5] + [1.0] * (len(righe) - 1)
        base = spazio_a / (sum(pesi) * 1.2)
        corpi = [corpo_adatto(r, min(FONT_MAX, int(base * p)), spazio_l)
                 for r, p in zip(righe, pesi)]
        if min(corpi) < FONT_MIN:
            raise ErroreEtichetta("Troppe righe per l'altezza dell'etichetta.")
        y = margine + max(0, (spazio_a - sum(int(c * 1.2) for c in corpi)) // 2)
        for riga, corpo in zip(righe, corpi):
            larghezza_riga = larghezza_testo(riga, corpo)
            x = margine + max(0, int((spazio_l - larghezza_riga) / 2))
            campi.append(f"^FO{x},{y}^A0N,{corpo}^FH_^FD{proteggi(riga)}^FS")
            y += int(corpo * 1.2)

    return "\n".join([
        "^XA",
        "^CI28",                              # testo in UTF-8 (lettere accentate)
        "^MTT" if nastro else "^MTD",
        f"^PW{larghezza}",
        f"^LL{altezza}",
        "^LH0,0",
        *campi,
        f"^PQ{copie}",
        "^XZ",
    ]) + "\n"


# --------------------------------- STAMPA -----------------------------------

def importa_win32print():
    try:
        import win32print
    except ImportError:
        raise ErroreEtichetta("Manca pywin32. Installalo con:  pip install pywin32")
    return win32print


def elenco_stampanti():
    if platform.system() == "Windows":
        w = importa_win32print()
        tipi = w.PRINTER_ENUM_LOCAL | w.PRINTER_ENUM_CONNECTIONS
        return [p[2] for p in w.EnumPrinters(tipi)]
    try:
        esito = subprocess.run(["lpstat", "-e"], capture_output=True, text=True)
    except FileNotFoundError:
        raise ErroreEtichetta("Sistema di stampa CUPS non trovato (manca lpstat).")
    return esito.stdout.split()


def trova_stampante(nome):
    def semplifica(s):
        return "".join(c for c in s.lower() if c.isalnum())

    stampanti = elenco_stampanti()
    if nome in stampanti:
        return nome
    trovate = [s for s in stampanti if semplifica(nome) in semplifica(s)]
    if len(trovate) == 1:
        return trovate[0]
    elenco = "\n".join(f"  - {s}" for s in (trovate or stampanti)) or "  (nessuna)"
    motivo = "Piu' stampanti corrispondono a" if trovate else "Non trovo la stampante"
    raise ErroreEtichetta(f'{motivo} "{nome}". Indica il nome con -s. Disponibili:\n{elenco}')


def invia(zpl, stampante=STAMPANTE, ip=None):
    """Invia i comandi alla stampante e restituisce dove sono stati inviati."""
    dati = zpl.encode("utf-8")

    if ip:
        try:
            with socket.create_connection((ip, 9100), timeout=10) as s:
                s.sendall(dati)
        except OSError as e:
            raise ErroreEtichetta(f"Stampante {ip} non raggiungibile: {e}")
        return ip

    nome = trova_stampante(stampante)
    if platform.system() == "Windows":
        w = importa_win32print()
        h = w.OpenPrinter(nome)
        try:
            w.StartDocPrinter(h, 1, ("Etichette", None, "RAW"))
            try:
                w.StartPagePrinter(h)
                w.WritePrinter(h, dati)
                w.EndPagePrinter(h)
            finally:
                w.EndDocPrinter(h)
        finally:
            w.ClosePrinter(h)
    else:
        esito = subprocess.run(["lp", "-d", nome, "-o", "raw", "-t", "Etichette"],
                               input=dati, capture_output=True)
        if esito.returncode:
            raise ErroreEtichetta("Errore di stampa: " + esito.stderr.decode(errors="replace"))
    return nome


# ------------------------------- DATI IN INGRESSO ---------------------------

def numero_copie(valore):
    valore = str(valore or "").strip() or "1"
    if not valore.isdigit():
        raise ErroreEtichetta(f'Numero di copie non valido: "{valore}"')
    return int(valore)


def leggi_csv(percorso):
    try:
        with open(percorso, "rb") as f:
            grezzo = f.read()
    except OSError as e:
        raise ErroreEtichetta(f"Non riesco ad aprire {percorso}: {e.strerror}")
    try:
        testo = grezzo.decode("utf-8-sig")
    except UnicodeDecodeError:
        testo = grezzo.decode("cp1252", errors="replace")   # CSV salvato da Excel

    linee = testo.splitlines()
    if not linee:
        raise ErroreEtichetta("Il file CSV e' vuoto.")
    separatore = ";" if ";" in linee[0] else ","
    lettore = csv.DictReader(linee, delimiter=separatore)
    lettore.fieldnames = [(c or "").strip().lower() for c in lettore.fieldnames]
    nomi_righe = [f"riga{i}" for i in range(1, MAX_RIGHE + 1)]
    if not set(lettore.fieldnames) & {*nomi_righe, "barcode", "qr"}:
        raise ErroreEtichetta("Intestazioni del CSV non riconosciute. "
                              "Usa: riga1;riga2;riga3;riga4;barcode;qr;copie")

    etichette = []
    for r in lettore:
        contenuto = {
            "righe": [r.get(n) or "" for n in nomi_righe],
            "barcode": r.get("barcode") or "",
            "qr": r.get("qr") or "",
        }
        if any(contenuto["righe"]) or contenuto["barcode"] or contenuto["qr"]:
            etichette.append((lettore.line_num, contenuto, r.get("copie")))
    return etichette


def chiedi_dati():
    print("Compila l'etichetta (Invio per saltare un campo).")
    righe = []
    for i in range(1, MAX_RIGHE + 1):
        riga = input(f"Riga di testo {i}: ").strip()
        if not riga:
            break
        righe.append(riga)
    return {"righe": righe,
            "barcode": input("Codice a barre: "),
            "qr": input("Contenuto QR: ")}, input("Copie [1]: ")


def main():
    p = argparse.ArgumentParser(description="Stampa etichette su Zebra GK420t")
    p.add_argument("-t", "--testo", nargs="+", default=[], metavar="RIGA",
                   help=f"righe di testo tra virgolette (massimo {MAX_RIGHE})")
    p.add_argument("-b", "--barcode", default="", help="codice a barre Code 128")
    p.add_argument("-q", "--qr", default="", help="contenuto del QR code")
    p.add_argument("-n", "--copie", default="1", help="numero di copie")
    p.add_argument("--csv", help="stampa una etichetta per ogni riga del file")
    p.add_argument("-s", "--stampante", default=STAMPANTE, help="nome, anche parziale")
    p.add_argument("--ip", help="indirizzo IP, se la stampante e' in rete")
    p.add_argument("--larghezza", type=float, default=LARGHEZZA_MM, metavar="MM")
    p.add_argument("--altezza", type=float, default=ALTEZZA_MM, metavar="MM")
    p.add_argument("--prova", action="store_true", help="mostra lo ZPL senza stampare")
    p.add_argument("--lista", action="store_true", help="elenca le stampanti ed esce")
    a = p.parse_args()

    if a.lista:
        print("\n".join(elenco_stampanti()) or "Nessuna stampante installata.")
        return

    misure = {"larghezza_mm": a.larghezza, "altezza_mm": a.altezza}
    if a.csv:
        # Crea tutto prima di stampare: un errore non lascia il lavoro a meta'
        blocchi, totale = [], 0
        for linea, contenuto, copie in leggi_csv(a.csv):
            try:
                n = numero_copie(copie)
                blocchi.append(crea_zpl(**contenuto, copie=n, **misure))
                totale += n
            except ErroreEtichetta as e:
                raise ErroreEtichetta(f"Riga {linea} del CSV: {e}")
        if not blocchi:
            raise ErroreEtichetta("Il CSV non contiene etichette.")
        zpl = "".join(blocchi)
    else:
        if a.testo or a.barcode or a.qr:
            contenuto, copie = {"righe": a.testo, "barcode": a.barcode, "qr": a.qr}, a.copie
        else:
            contenuto, copie = chiedi_dati()
        totale = numero_copie(copie)
        zpl = crea_zpl(**contenuto, copie=totale, **misure)

    if a.prova:
        print(zpl)
        return
    destinazione = invia(zpl, a.stampante, a.ip)
    print(f"Etichette inviate a {destinazione}: {totale}")


if __name__ == "__main__":
    try:
        main()
    except ErroreEtichetta as errore:
        sys.exit(f"ERRORE: {errore}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nAnnullato.")