import datetime
import math
import io
import base64
import os
import re
import unicodedata
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import streamlit as st

# ════════════════════════════════════════════════════════════════
# PDF EXPORT – reportlab
# ════════════════════════════════════════════════════════════════
from reportlab.lib.pagesizes import A4, landscape as rl_landscape
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, PageBreak,
    Paragraph, Spacer, Table, TableStyle, Image as RLImage,
)
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pypdf import PdfReader, PdfWriter

# Verzia desktopového skriptu „01_Denný report Cigeľ“, ktorej výpočty a kontroly web preberá
VERZIA = "5.1"

# ── Registrácia fontu s podporou diakritiky ──
# Hľadá sa: pri skripte, v systéme (Streamlit Cloud, packages.txt) a v matplotlibe,
# ktorý DejaVuSans dodáva vždy (aplikácia sa tak spustí aj lokálne na Windows).
_FONT_NAME = "DejaVuSans"
_FONT_NAME_BOLD = "DejaVuSans-Bold"


def _registruj_font():
    chyba = None
    for priecinok in ("", "/usr/share/fonts/truetype/dejavu",
                      os.path.join(matplotlib.get_data_path(), "fonts", "ttf")):
        try:
            pdfmetrics.registerFont(TTFont(_FONT_NAME, os.path.join(priecinok, "DejaVuSans.ttf")))
            pdfmetrics.registerFont(TTFont(_FONT_NAME_BOLD, os.path.join(priecinok, "DejaVuSans-Bold.ttf")))
            return None
        except Exception as e:
            chyba = e
    return chyba


_font_err = _registruj_font()
if _font_err is not None:
    st.error(f"❌ Nepodarilo sa načítať font DejaVuSans: {_font_err}\n\nUistite sa, že DejaVuSans.ttf je dostupný.")
    st.stop()

# ════════════════════════════════════════════════════════════════
# LOGO – načítanie a base64 pre HTML
# ════════════════════════════════════════════════════════════════
LOGO_PATH = "logo.jpg"   # ← uisti sa, že logo.jpg je v rovnakom adresári ako skript

def _get_logo_base64() -> str:
    """Vráti base64 reťazec loga pre vkladanie do HTML."""
    try:
        with open(LOGO_PATH, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except Exception:
        return ""

# ════════════════════════════════════════════════════════════════
# NASTAVENIE STRÁNKY A DIZAJNU (Skrytie menu a pätky)
# ════════════════════════════════════════════════════════════════
st.set_page_config(page_title="Generátor reportov", page_icon="🏭", layout="centered")

hide_streamlit_style = """
<style>
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
header {visibility: hidden;}
</style>
"""
st.markdown(hide_streamlit_style, unsafe_allow_html=True)

# ════════════════════════════════════════════════════════════════
# KONFIGURÁCIA GOOGLE SHEETS
# IDs sú načítavané zo Streamlit Secrets alebo z env. premenných.
# Formát secrets.toml:
#   DODAVKY_SHEET_ID = "..."
#   [prevadzka_2]
#   sheet_id = "..."
# ════════════════════════════════════════════════════════════════
def _secret(key: str) -> str:
    """Načíta hodnotu zo st.secrets alebo z env. premennej. Ak chýba, vyhodí chybu."""
    try:
        val = st.secrets[key]
        if val is not None and str(val).strip():
            return str(val).strip()
    except KeyError:
        pass
    except Exception as _e:
        st.warning(f"⚠️ Chyba pri čítaní secrets['{key}']: {_e}")
    val = os.environ.get(key)
    if val and val.strip():
        return val.strip()
    st.error(
        f"❌ Chýba povinná konfigurácia: `{key}`\n\n"
        f"V Streamlit Cloud Secrets (Settings → Secrets) pridajte:\n"
        f"```\n{key} = \"sem_vloz_id\"\n```\n"
        f"Dostupné kľúče v secrets: `{list(st.secrets.keys()) if hasattr(st, 'secrets') else 'N/A'}`"
    )
    st.stop()

def _secret_nested(section: str, key: str) -> str:
    """Načíta hodnotu z nested sekcie st.secrets (napr. [prevadzka_2] → sheet_id)."""
    try:
        sec = st.secrets[section]
        val = sec[key]
        if val is not None and str(val).strip():
            return str(val).strip()
    except KeyError:
        pass
    except Exception as _e:
        st.warning(f"⚠️ Chyba pri čítaní secrets['{section}']['{key}']: {_e}")
    env_key = f"{section.upper()}_{key.upper()}"
    val = os.environ.get(env_key)
    if val and val.strip():
        return val.strip()
    st.error(
        f"❌ Chýba povinná konfigurácia: sekcia `[{section}]`, kľúč `{key}`\n\n"
        f"V Streamlit Cloud Secrets pridajte:\n"
        f"```\n[{section}]\n{key} = \"sem_vloz_id\"\n```"
    )
    st.stop()

# ── Dodávky štiepky (BC = Baňa Cigeľ) ──
DODAVKY_SHEET_ID = _secret("DODAVKY_SHEET_ID")

DODAVKY_GIDS = {
    1:  "2041175941", 2:  "996148749", 3:  "1052948469", 4:  "1742234642",
    5:  "1522704266", 6:  "318756165", 7:  "174620779",  8:  "1714534272",
    9:  "2141494448", 10: "953926717", 11: "1911464342", 12: "33776211",
}

# Dodávatelia štiepky: (kľúč hľadaný v hlavičke stĺpca, názov v reporte)
# Stĺpce sa hľadajú podľa hlavičky v riadku 1 (BC časť = od stĺpca B po prvý prázdny),
# lebo skladba dodávateľov sa mení – od 10/2026 je v stĺpci C Worldwood namiesto z dreva HBP.
DODAVATELIA = [
    ("bodos",     "Bodos"),
    ("hbp",       "z dreva HBP"),
    ("worldwood", "Worldwood"),
    ("recykl",    "Recyklácia"),
    ("jankula",   "Jankula"),
]

# Počiatočný stav skladu = súčet skládok v riadku „Poč. stav“ (riadok 72).
# Skládky sú stĺpce s názvom v hlavičke rozpisu spotreby (riadok „Spotreba“, riadok 37).
# Od 10/2026 skládky pribúdajú (Veľká štiepka 10, Jankula, ...) a súčet sa posúva
# doprava (E72 → F72), preto sa nečíta z pevnej bunky.

# Od 10/2026 má hárok dodávok inú štruktúru (rozpis skládok, Worldwood) – staršie dni
# táto verzia nevie spracovať.
MIN_DATUM_REPORTU = datetime.date(2026, 10, 1)

# ── Prevádzkový záznam (hárky „Mesiac“ a „Denný záznam K 6 a K 7“) ──
PREVADZKA_SHEETS = {
    2: {
        "sheet_id":   _secret_nested("prevadzka_2", "sheet_id"),
        "mesiac_gid": "1425398749",
        "denny_gid":  "759527346",
    },
    3: {
        "sheet_id":   _secret_nested("prevadzka_3", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    4: {
        "sheet_id":   _secret_nested("prevadzka_4", "sheet_id"),
        "mesiac_gid": "1081996655",   # mesačný hárok (rovnaký template ako marec)
        "denny_gid":  "737601644",    # denný K6/K7 hárok (rovnaký template ako marec)
    },
    5: {
        "sheet_id":   _secret_nested("prevadzka_5", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    6: {
        "sheet_id":   _secret_nested("prevadzka_6", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    7: {
        "sheet_id":   _secret_nested("prevadzka_7", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    8: {
        "sheet_id":   _secret_nested("prevadzka_8", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    9: {
        "sheet_id":   _secret_nested("prevadzka_9", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    10: {
        "sheet_id":   _secret_nested("prevadzka_10", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    11: {
        "sheet_id":   _secret_nested("prevadzka_11", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
    12: {
        "sheet_id":   _secret_nested("prevadzka_12", "sheet_id"),
        "mesiac_gid": "1081996655",
        "denny_gid":  "737601644",
    },
}

# Stĺpce v hárku "Mesiac" (pandas 0-index = Excel stĺpec − 1)
MC_VYROBA       = 17   # stĺpec R – výroba (= Q − Q predchádzajúceho dňa)
MC_STIEPKA      = 9    # stĺpec J – spotreba štiepky
MC_T_VYSTUP     = 10   # stĺpec K – priem. výstupná teplota
MC_T_VRATNA     = 11   # stĺpec L – vratná teplota
MC_T_K6         = 4    # stĺpec E – teplota spaľ. komory K6
MC_T_K7         = 23   # stĺpec X – teplota spaľ. komory K7
MC_T_SPALINY_K6 = 6    # stĺpec G – teplota spalín K6 („Spaliny – Výstup“)
MC_T_SPALINY_K7 = 25   # stĺpec Z – teplota spalín K7 („Spaliny – Výstup“)
MC_PRIETOK      = 13   # stĺpec N – priem. prietok
MC_STAV_MERACA  = 16   # stĺpec Q – vyplnený = deň je v Google uzavretý

# Stĺpce v hárku "Denný záznam K 6 a K 7" (pandas 0-index)
DZ_K6 = 13             # stĺpec N  – výkon K6
DZ_K7 = 30             # stĺpec AE – výkon K7
DZ_K6_PRIETOK  = 14    # stĺpec O  – prietok K6 (m³/h)
DZ_K7_PRIETOK  = 31    # stĺpec AF – prietok K7 (m³/h)
DZ_K6_VYSTUP   = 2     # stĺpec C  – výstupná teplota K6 (°C)
DZ_K6_VRATNA   = 3     # stĺpec D  – vratná teplota K6 (°C)
DZ_K6_OHNISKO  = 5     # stĺpec F  – teplota ohniska K6 (°C)
DZ_K7_VYSTUP   = 19    # stĺpec T  – výstupná teplota K7 (°C)
DZ_K7_VRATNA   = 20    # stĺpec U  – vratná teplota K7 (°C)
DZ_K7_OHNISKO  = 22    # stĺpec W  – teplota ohniska K7 (°C)
DZ_K6_SPALINY  = 7     # stĺpec H  – teplota spalín K6 (°C)
DZ_K7_SPALINY  = 24    # stĺpec Y  – teplota spalín K7 (°C)

# Odkaz „Opraviť v Google“ vedie do Denného záznamu. Hodnoty hárku Mesiac sú priemery 24 hodín
# z Denného záznamu, preto sa aj anomália z Mesiaca opravuje tam: otvoria sa hodiny dňa
# v zodpovedajúcom stĺpci, pri výrobe stav merača.
DZ_VYVOD_VYSTUP      = 11   # stĺpec L – vývod tepla, výstup (°C); priemer = Mesiac K
DZ_VYVOD_SPIATOCKA   = 12   # stĺpec M – vývod tepla, spiatočka (°C); priemer = Mesiac L
DZ_STAV_MERACA       = 12   # stĺpec M – stav merača (MWh) pod „Výroba v kotolni“ = Mesiac Q
DZ_STAV_MERACA_POSUN = 28   # riadok stavu merača od 1. hodiny bloku (deň 1: riadok 6 → 34)
MESIAC_DO_DENNEHO = {
    MC_T_VYSTUP:     DZ_VYVOD_VYSTUP,
    MC_T_VRATNA:     DZ_VYVOD_SPIATOCKA,
    MC_T_K6:         DZ_K6_OHNISKO,
    MC_T_K7:         DZ_K7_OHNISKO,
    MC_T_SPALINY_K6: DZ_K6_SPALINY,
    MC_T_SPALINY_K7: DZ_K7_SPALINY,
    MC_PRIETOK:      DZ_K6_PRIETOK,
}

# ════════════════════════════════════════════════════════════════
# WATCHDOG – KONTROLOVANÉ PARAMETRE
# ════════════════════════════════════════════════════════════════
# Formát: (pandas_col_idx, názov_parametra, kotol, jednotka)
WATCHDOG_DENNY = [          # hodinové hodnoty v Dennom zázname
    (DZ_K6,          "Výkon",           "K6", "MW"),
    (DZ_K6_PRIETOK,  "Prietok",         "K6", "m³/h"),
    (DZ_K6_VYSTUP,   "Výstupná teplota","K6", "°C"),
    (DZ_K6_VRATNA,   "Vratná teplota",  "K6", "°C"),
    (DZ_K6_OHNISKO,  "Teplota ohniska", "K6", "°C"),
    (DZ_K7,          "Výkon",           "K7", "MW"),
    (DZ_K7_PRIETOK,  "Prietok",         "K7", "m³/h"),
    (DZ_K7_VYSTUP,   "Výstupná teplota","K7", "°C"),
    (DZ_K7_VRATNA,   "Vratná teplota",  "K7", "°C"),
    (DZ_K7_OHNISKO,  "Teplota ohniska", "K7", "°C"),
    (DZ_K6_SPALINY,  "Teplota spalín",  "K6", "°C"),
    (DZ_K7_SPALINY,  "Teplota spalín",  "K7", "°C"),
]

WATCHDOG_MESIAC = [         # denné priemery v hárku Mesiac
    (MC_VYROBA,       "Výroba",           "—",  "MWh"),
    (MC_T_VYSTUP,     "Výstupná teplota", "—",  "°C"),
    (MC_T_VRATNA,     "Vratná teplota",   "—",  "°C"),
    (MC_T_K6,         "Teplota ohniska",  "K6", "°C"),
    (MC_T_K7,         "Teplota ohniska",  "K7", "°C"),
    (MC_PRIETOK,      "Prietok",          "—",  "m³/h"),
    (MC_T_SPALINY_K6, "Teplota spalín",   "K6", "°C"),
    (MC_T_SPALINY_K7, "Teplota spalín",   "K7", "°C"),
]

# IQR multiplikátor (1.5 = štandard, 2.0 = miernejší, 3.0 = len zjavné preklepy)
WATCHDOG_IQR_MULT = 3.1

# Pevné maximá podľa názvu parametra – hodnota nad maximom je anomália vždy,
# bez ohľadu na IQR (platí pre hodinové hodnoty aj denné priemery, K6 aj K7)
WATCHDOG_LIMIT_MAX = {
    "Teplota spalín": 250.0,   # °C
}

# ════════════════════════════════════════════════════════════════
# POMOCNÉ FUNKCIE (Dáta a výpočty)
# ════════════════════════════════════════════════════════════════
def nacitaj_gs(sheet_id: str, gid: str, nazov: str = "") -> pd.DataFrame | None:
    """Stiahne hárok z Google Sheets ako DataFrame (bez hlavičky). Pri chybe vráti None.

    Bez cache: po oprave v Google musí ďalší report hneď vidieť nové hodnoty.
    """
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"
    try:
        return pd.read_csv(url, header=None, dtype=str)
    except Exception as e:
        st.error(f"Chyba pri načítaní dát z Google Sheets ({nazov or 'GID ' + gid}): {e}")
        return None

def safe_float(df: pd.DataFrame, row_idx: int, col_idx: int) -> float | None:
    try:
        if row_idx >= len(df) or col_idx >= len(df.columns): return None
        val = df.iloc[row_idx, col_idx]
        if pd.isna(val) or str(val).strip() in ("", "-", "—"): return None
        return float(str(val).replace(",", ".").replace("\xa0", "").strip())
    except Exception:
        return None

def sum_column_do_dna(df: pd.DataFrame, col_idx: int, den: int) -> float:
    total = 0.0
    for row_idx in range(1, den + 1):
        val = safe_float(df, row_idx, col_idx)
        if val is not None and val > 0: total += val
    return total

def fmt(val, jednotka=""):
    return str(round(val, 2)).replace('.', ',') + (f" {jednotka}" if jednotka else "")

def _cislo(val) -> str:
    """Číslo do textu anomálie: bez zbytočných núl, s desatinnou čiarkou."""
    return f"{val:g}".replace(".", ",")

def pismeno_stlpca(idx: int) -> str:
    """Pandas index stĺpca → písmeno v Exceli/Google (0 → A, 24 → Y, 30 → AE)."""
    pismena, idx = "", idx + 1
    while idx:
        idx, zvysok = divmod(idx - 1, 26)
        pismena = chr(ord("A") + zvysok) + pismena
    return pismena

def index_stlpca(pismena: str) -> int:
    """Písmeno stĺpca → pandas index (A → 0, Y → 24, AE → 30)."""
    idx = 0
    for znak in pismena:
        idx = idx * 26 + ord(znak) - ord("A") + 1
    return idx - 1

# ════════════════════════════════════════════════════════════════
# DODÁVKY ŠTIEPKY
# ════════════════════════════════════════════════════════════════
def normalizuj_text(text) -> str:
    """Malé písmená bez diakritiky a nadbytočných medzier (na porovnanie popisov v hárku)."""
    text = unicodedata.normalize("NFKD", str(text).strip().lower())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())

def najdi_pociatocny_stav(df: pd.DataFrame):
    """
    Počiatočný stav skladu ako súčet skládok v riadku „Poč. stav“.

    Skládky = stĺpce s názvom v hlavičke rozpisu spotreby (riadok so „Spotreba“ v stĺpci A),
    len v časti BC (po stĺpec „BH“ v riadku 1 alebo druhé „Spotreba“ v hlavičke rozpisu).
    Číslo pod prázdnou hlavičkou sa nezapočíta; ak to nie je súčet skládok, vráti sa
    ako nezaradené (stĺpec, hodnota), aby sa dalo upozorniť.
    Vracia (súčet, {názov skládky: t}, [nezaradené]) alebo (None, {}, []).
    """
    popisy = ["" if pd.isna(v) else normalizuj_text(v) for v in df.iloc[:, 0]]
    hlavicka = next((i for i, p in enumerate(popisy) if p == "spotreba"), None)
    if hlavicka is None:
        return None, {}, []
    riadok = next((i for i in range(hlavicka + 1, len(popisy))
                   if popisy[i].startswith(("poc. stav", "pociat. stav", "pociatocny stav"))), None)
    if riadok is None:
        return None, {}, []

    def bunka(r, c):
        v = df.iloc[r, c]
        return "" if pd.isna(v) else normalizuj_text(v)
    # Časť BH je v tých istých riadkoch vpravo (BH v riadku 1, vlastná „Spotreba“ a skládky BH
    # v hlavičke rozpisu, napr. H37:J37); skládky BC končia pred ňou. Inak by prázdna I72
    # (Stará v BH) prepísala Starú z BC.
    koniec_bc = next((c for c in range(1, len(df.columns))
                      if bunka(0, c) == "bh" or bunka(hlavicka, c) == "spotreba"), len(df.columns))
    skladky, bez_nazvu = {}, []
    for col_idx in range(1, koniec_bc):
        nazov = df.iloc[hlavicka, col_idx]
        hodnota = safe_float(df, riadok, col_idx)
        if not pd.isna(nazov) and str(nazov).strip():
            skladky[str(nazov).strip()] = hodnota or 0.0
        elif hodnota:
            bez_nazvu.append((pismeno_stlpca(col_idx), hodnota))
    if not skladky:
        return None, {}, []
    sucet = sum(skladky.values())
    # Súčet skládok vo vlastnom stĺpci (napr. F72 = SUM(B72:E72)) je v poriadku.
    nezaradene = [(stlpec, hodnota) for stlpec, hodnota in bez_nazvu if abs(hodnota - sucet) > 0.01]
    return sucet, skladky, nezaradene

def najdi_stlpce_dodavatelov(df: pd.DataFrame) -> dict:
    """
    Nájde stĺpce dodávateľov podľa hlavičky (riadok 1) v BC časti hárku,
    t. j. od stĺpca B po prvý prázdny stĺpec (za ním nasleduje časť BH).
    Vracia {názov dodávateľa: pandas col index} v poradí ako v hárku.
    """
    stlpce = {}
    for col_idx in range(1, len(df.columns)):
        hlavicka = df.iloc[0, col_idx]
        if pd.isna(hlavicka) or not str(hlavicka).strip():
            break
        h = str(hlavicka).lower().replace(" ", "")
        for kluc, nazov in DODAVATELIA:
            if kluc in h:
                stlpce[nazov] = col_idx
                break
    return stlpce

def nacitaj_dodavky_stiepky(mesiac: int, den: int, upozornenia: list) -> dict:
    """
    Dodávky štiepky (BC) pre daný mesiac do daného dňa.
    Vracia {"pociatocny_stav": t, "dodavky": {názov dodávateľa: t}}.
    Problémy s hárkom pridá do `upozornenia`.
    """
    vysledok = {"dodavky": {}, "pociatocny_stav": 800.0}   # 800 t = predvolená hodnota pri chybe

    gid = DODAVKY_GIDS.get(mesiac)
    if not gid:
        upozornenia.append(f"GID dodávok pre mesiac {mesiac} chýba – počiatočný stav 800 t, dodávky 0")
        return vysledok
    df = nacitaj_gs(DODAVKY_SHEET_ID, gid, f"dodávky štiepky, mesiac {mesiac}")
    if df is None:
        upozornenia.append("hárok dodávok štiepky sa nenačítal – počiatočný stav 800 t, dodávky 0")
        return vysledok

    pc_stav, _skladky, nezaradene = najdi_pociatocny_stav(df)
    if pc_stav is not None:
        vysledok["pociatocny_stav"] = pc_stav
        for stlpec, hodnota in nezaradene:
            upozornenia.append(f"Poč. stav: v stĺpci {stlpec} je {_cislo(hodnota)} bez názvu skládky – nezapočítané")
    else:
        upozornenia.append("rozpis skládok s riadkom „Poč. stav“ sa nenašiel – počiatočný stav 800 t")

    stlpce = najdi_stlpce_dodavatelov(df)
    if not stlpce:
        upozornenia.append("v hlavičke hárku dodávok sa nenašiel žiadny známy dodávateľ")
    for nazov, col_idx in stlpce.items():
        vysledok["dodavky"][nazov] = sum_column_do_dna(df, col_idx, den)
    return vysledok

# ════════════════════════════════════════════════════════════════
# WATCHDOG – DETEKCIA ANOMÁLIÍ
# ════════════════════════════════════════════════════════════════
def watchdog_iqr_check(values: list, labels: list, nazov: str, kotol: str, jednotka: str,
                       zdroj: str, anomalie: list, target_index: int | None = None,
                       limit_max: float | None = None, adresy: list | None = None) -> int:
    """
    IQR metóda na detekciu outlierov v zozname hodnôt.
    values  – zoznam float hodnôt (napr. 24 hodinových meraní)
    labels  – zoznam popisov (napr. ["Hod. 1", ...] alebo ["Deň 1", ...])
    target_index – ak je zadaný, kontroluje LEN hodnotu na tomto indexe
                   (ostatné sa použijú len na výpočet IQR rozsahu)
    limit_max – pevné maximum; hodnota nad ním je anomália vždy, aj keď je na IQR
                málo dát (a druhýkrát sa už ako IQR outlier nehlási)
    adresy  – adresa bunky v hárku `zdroj` pre každú hodnotu (napr. "Y273")
    Anomálie pridá do `anomalie` ako {"text", "harok", "bunka"}; vráti ich počet.
    """
    check_indices = [target_index] if target_index is not None else range(len(values))
    kotol_str = f" [{kotol}]" if kotol and kotol != "—" else ""

    def nahlas(i, hodnota, dovod):
        lokacia = labels[i] if i < len(labels) else f"Index {i}"
        anomalie.append({
            "text": f"{nazov}{kotol_str} = {_cislo(hodnota)} {jednotka} ({zdroj}, {lokacia}), {dovod}",
            "harok": zdroj,
            "bunka": adresy[i] if adresy and i < len(adresy) else None,
        })
        return 1

    pocet = 0
    nad_limitom = set()
    if limit_max is not None:
        for i in check_indices:
            val = values[i]
            if val is None or val <= limit_max:
                continue
            pocet += nahlas(i, round(val, 2), f"nad maximom {_cislo(limit_max)}")
            nad_limitom.add(i)

    # Filtruj len nenulové platné hodnoty pre výpočet IQR
    valid = [v for v in values if v is not None and v > 0]
    if len(valid) < 4:
        return pocet  # Nedostatok dát na štatistiku

    valid_sorted = sorted(valid)
    n = len(valid_sorted)
    q1 = valid_sorted[n // 4]
    q3 = valid_sorted[(3 * n) // 4]
    iqr = q3 - q1

    # Pre veľmi uniformné dáta (IQR ≈ 0) použij 5% mediánu ako minimum
    median = valid_sorted[n // 2]
    if iqr < median * 0.02:
        iqr = median * 0.05

    lower = q1 - WATCHDOG_IQR_MULT * iqr
    upper = q3 + WATCHDOG_IQR_MULT * iqr

    for i in check_indices:
        val = values[i]
        if val is None or val == 0 or i in nad_limitom:
            continue
        if val < lower or val > upper:
            pocet += nahlas(i, val, f"očakávané {lower:.1f}–{upper:.1f}".replace(".", ","))
    return pocet

def watchdog_kontrola_denny(df_d: pd.DataFrame, start_idx: int, anomalie: list) -> int:
    """IQR kontrola 24 hodinových hodnôt dňa vo všetkých sledovaných stĺpcoch Denného záznamu."""
    end_idx = start_idx + 24
    hour_labels = [f"Hod. {h}" for h in range(1, 25)]
    celkom = 0
    for col_idx, nazov, kotol, jednotka in WATCHDOG_DENNY:
        values = [safe_float(df_d, ri, col_idx) or 0.0 for ri in range(start_idx, end_idx)]
        adresy = [f"{pismeno_stlpca(col_idx)}{ri + 1}" for ri in range(start_idx, end_idx)]
        celkom += watchdog_iqr_check(values, hour_labels, nazov, kotol, jednotka,
                                     "Denný záznam", anomalie,
                                     limit_max=WATCHDOG_LIMIT_MAX.get(nazov), adresy=adresy)
    return celkom

def watchdog_kontrola_mesiac(df_m: pd.DataFrame, den: int, anomalie: list) -> int:
    """
    IQR kontrola denných priemerov v hárku Mesiac: hodnota dňa reportu oproti doterajším dňom
    mesiaca. Pri menej ako 4 dňoch sa IQR nepočíta, pevné maximá sa kontrolujú od 1. dňa.
    """
    day_labels = [f"Deň {d}" for d in range(1, den + 1)]
    celkom = 0
    for col_idx, nazov, kotol, jednotka in WATCHDOG_MESIAC:
        values = [safe_float(df_m, d + 4, col_idx) or 0.0 for d in range(1, den + 1)]   # deň 1 → pandas 5
        adresy = [f"{pismeno_stlpca(col_idx)}{d + 5}" for d in range(1, den + 1)]       # deň 1 = riadok 6
        celkom += watchdog_iqr_check(values, day_labels, nazov, kotol, jednotka,
                                     "Mesiac", anomalie, target_index=den - 1,
                                     limit_max=WATCHDOG_LIMIT_MAX.get(nazov), adresy=adresy)
    return celkom

def miesto_opravy(anomalia) -> str | None:
    """Rozsah v Dennom zázname, kde sa anomália opravuje (napr. „Y273“ alebo „H237:H260“).

    Anomália z Denného záznamu → jej bunka. Anomália z Mesiaca → hodiny toho dňa v stĺpci
    Denného záznamu, z ktorého je priemer (MESIAC_DO_DENNEHO); výroba → stav merača dňa.
    """
    zhoda = re.fullmatch(r"([A-Z]+)(\d+)", anomalia.get("bunka") or "")
    if not zhoda:
        return None
    if anomalia.get("harok") == "Denný záznam":
        return anomalia["bunka"]
    if anomalia.get("harok") != "Mesiac":
        return None
    stlpec, den = index_stlpca(zhoda.group(1)), int(zhoda.group(2)) - 5   # deň 1 = riadok 6
    prva_hodina = 6 + (den - 1) * 35                                     # Excel riadok bloku dňa
    if stlpec == MC_VYROBA:
        return f"{pismeno_stlpca(DZ_STAV_MERACA)}{prva_hodina + DZ_STAV_MERACA_POSUN}"
    if stlpec in MESIAC_DO_DENNEHO:
        pismeno = pismeno_stlpca(MESIAC_DO_DENNEHO[stlpec])
        return f"{pismeno}{prva_hodina}:{pismeno}{prva_hodina + 23}"
    return None

def odkaz_na_opravu(datum, anomalia) -> str | None:
    """Odkaz do Google Sheets (hárok Denný záznam mesiaca reportu) s vyznačeným miestom opravy."""
    cfg = PREVADZKA_SHEETS.get(datum.month)
    rozsah = miesto_opravy(anomalia)
    if not cfg or not cfg.get("denny_gid") or not rozsah:
        return None
    return (f"https://docs.google.com/spreadsheets/d/{cfg['sheet_id']}/edit"
            f"#gid={cfg['denny_gid']}&range={rozsah}")

# ════════════════════════════════════════════════════════════════
# PREVÁDZKOVÉ ÚDAJE
# ════════════════════════════════════════════════════════════════
def nacitaj_prevadzkove_udaje(mesiac: int, den: int, anomalie: list, upozornenia: list) -> dict | None:
    """
    Prevádzkové údaje pre daný mesiac a deň; None, keď mesiac nie je nakonfigurovaný
    alebo sa hárok Mesiac nenačítal.

    Hárok "Mesiac": riadok dňa = den + 5 (Excel) → pandas index den + 4.
    Hárok "Denný záznam K 6 a K 7": blok dňa od riadku 6 + (den − 1) · 35 (Excel).
    Popri tom spustí watchdog (do `anomalie`) a problémy pridá do `upozornenia`.
    """
    cfg = PREVADZKA_SHEETS.get(mesiac)
    if cfg is None: return None

    df_m = nacitaj_gs(cfg["sheet_id"], cfg["mesiac_gid"], "Mesiac")
    if df_m is None: return None

    ci = den + 4   # pandas index (cielovy_riadok = den + 5, Excel)
    udaje = {}

    def get_m(col_idx):
        v = safe_float(df_m, ci, col_idx)
        return v if v is not None else 0.0

    udaje["vyroba_val"] = get_m(MC_VYROBA)
    udaje["priem_teplota_val"] = get_m(MC_T_VYSTUP)
    udaje["vratna_teplota_val"] = get_m(MC_T_VRATNA)
    udaje["teplota_k6_val"] = max(0.0, get_m(MC_T_K6))
    udaje["teplota_k7_val"] = max(0.0, get_m(MC_T_K7))
    udaje["spaliny_k6_val"] = max(0.0, get_m(MC_T_SPALINY_K6))
    udaje["spaliny_k7_val"] = max(0.0, get_m(MC_T_SPALINY_K7))
    udaje["priem_prietok_val"] = get_m(MC_PRIETOK)

    # Deň je v Google uzavretý, keď je v hárku Mesiac vyplnený stav merača (stĺpec Q).
    # Kým nie je, výroba v stĺpci R vychádza záporná (R = Q − Q predchádzajúceho dňa).
    vyroba = safe_float(df_m, ci, MC_VYROBA)
    if safe_float(df_m, ci, MC_STAV_MERACA) is None:
        udaje["neuzavrety"] = f"chýba stav merača (hárok Mesiac, bunka Q{ci + 1})"
    elif vyroba is None or vyroba < 0:
        udaje["neuzavrety"] = (f"výroba v hárku Mesiac (bunka R{ci + 1}) je "
                               f"{'prázdna' if vyroba is None else fmt(vyroba, 'MWh')}")
    else:
        udaje["neuzavrety"] = None

    monthly_sum, stiepka_monthly_sum = 0.0, 0.0
    for row_idx in range(5, ci + 1):   # Excel riadky 6..cielovy_riadok → pandas 5..ci
        v_vyr = safe_float(df_m, row_idx, MC_VYROBA)
        if v_vyr and v_vyr > 0: monthly_sum += v_vyr
        v_st = safe_float(df_m, row_idx, MC_STIEPKA)
        if v_st and v_st > 0: stiepka_monthly_sum += v_st

    udaje["monthly_sum"] = monthly_sum
    udaje["stiepka_monthly_sum"] = stiepka_monthly_sum

    aktualna = safe_float(df_m, ci, MC_STIEPKA)
    if not aktualna or aktualna <= 0:
        aktualna = 0.0
        for prev_day in range(1, 5):
            if ci - prev_day >= 5:
                prev_val = safe_float(df_m, ci - prev_day, MC_STIEPKA)
                if prev_val and prev_val > 0:
                    aktualna = prev_val
                    break
        if aktualna == 0.0 and (ci - 4) > 0:
            aktualna = stiepka_monthly_sum / (ci - 4)
    udaje["aktualna_denna_spotreba"] = aktualna

    hours_data_k6, hours_data_k7 = [0.0] * 24, [0.0] * 24
    if not cfg.get("denny_gid"):
        upozornenia.append("GID denného záznamu chýba – grafy výkonu K6/K7 sú prázdne")
    else:
        df_d = nacitaj_gs(cfg["sheet_id"], cfg["denny_gid"], "Denný záznam K6 K7")
        if df_d is None:
            upozornenia.append("Denný záznam K6/K7 sa nenačítal – grafy výkonu sú prázdne")
        else:
            start_idx = 5 + (den - 1) * 35   # pandas index (Excel row = 6 + (den-1)*35)
            end_idx = start_idx + 24
            def process_hourly(col_idx):
                vals = [safe_float(df_d, ri, col_idx) or 0.0 for ri in range(start_idx, end_idx)]
                return (vals + [0.0] * 24)[:24]
            hours_data_k6 = process_hourly(DZ_K6)
            hours_data_k7 = process_hourly(DZ_K7)
            watchdog_kontrola_denny(df_d, start_idx, anomalie)

    udaje["hours_data_k6"] = hours_data_k6
    udaje["hours_data_k7"] = hours_data_k7

    watchdog_kontrola_mesiac(df_m, den, anomalie)
    return udaje

def vykony_dna(hours_k6: list, hours_k7: list) -> dict:
    """Hodinové výkony po korekcii a ich priemery – rovnako ako desktopový report.

    Keď bežali oba kotly a výkon je nad 3,3 MW, hodnota sa delí dvomi.
    Priemer kotla = len z prevádzkových hodín. Výkon spolu = energia K6 + K7 delená počtom
    hodín kotla, ktorý bežal dlhšie (nie vážený priemer oboch kotlov).
    """
    k6, k7 = list(hours_k6), list(hours_k7)
    for i in range(24):
        if k6[i] > 0 and k7[i] > 0:
            if k6[i] > 3.3: k6[i] /= 2
            if k7[i] > 3.3: k7[i] /= 2

    prev_h_k6 = [v for v in k6 if v > 0]
    prev_h_k7 = [v for v in k7 if v > 0]
    priem_k6 = sum(prev_h_k6) / len(prev_h_k6) if prev_h_k6 else 0.0
    priem_k7 = sum(prev_h_k7) / len(prev_h_k7) if prev_h_k7 else 0.0
    h6, h7 = len(prev_h_k6), len(prev_h_k7)
    spolu = (priem_k6 * h6 + priem_k7 * h7) / max(h6, h7) if (h6 + h7 > 0) else 0.0
    return {"k6": k6, "k7": k7, "priem_k6": priem_k6, "priem_k7": priem_k7,
            "h6": h6, "h7": h7, "spolu": spolu}

def vypocitaj_vydrz_zasoby(pociatocny_stav, spotreba_doteraz, aktualna_denna_spotreba, aktualny_datum):
    zostatok = pociatocny_stav - spotreba_doteraz
    if aktualna_denna_spotreba <= 0: return aktualny_datum + datetime.timedelta(days=9999), 9999
    dni = math.floor(zostatok / aktualna_denna_spotreba)
    return aktualny_datum + datetime.timedelta(days=dni), dni

# ════════════════════════════════════════════════════════════════
# POMOCNÉ FUNKCIE PRE GRAFY A STIAHNUTIE
# ════════════════════════════════════════════════════════════════
def graf_do_pamate(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format='png', bbox_inches='tight', dpi=150)
    buf.seek(0)
    return buf

def create_bar_chart(vyroba: float, priem_teplota: float, teplota_k6: float, teplota_k7: float):
    fig, ax = plt.subplots(figsize=(8, 4))
    bars = ax.bar(['Výroba\n(MWh)', 'Priem. teplota\n(°C)', 'Teplota K6\n(°C)', 'Teplota K7\n(°C)'],
                  [vyroba, priem_teplota, teplota_k6, teplota_k7],
                  color=['#8CC63F', '#2B2B2B', '#5A5A5A', '#7A7A7A'])

    for bar in bars:
        ax.text(bar.get_x() + bar.get_width()/2., bar.get_height(), f'{bar.get_height():.1f}',
                ha='center', va='bottom')
    ax.grid(True, linestyle='--', alpha=0.3, axis='y')
    ax.set_title('Prevádzkové hodnoty', pad=20, fontsize=12, fontweight='bold')

    fig.subplots_adjust(left=0.12, right=0.95, top=0.88, bottom=0.20)
    return fig

def create_line_chart(values, chart_title, line_color):
    fig, ax = plt.subplots(figsize=(8, 4))
    x = range(1, 25)
    ax.plot(x, values, marker='o', color=line_color, linewidth=1.5)
    ax.axhline(y=3.0, color='red', linestyle='--', linewidth=2)

    ax.text(24, 3.85, 'MAX výkon (3 MW)', color='red', fontweight='bold', va='top', ha='right', fontsize=10)

    ax.grid(True, linestyle='--', alpha=0.3)
    ax.set_title(chart_title, pad=20, fontsize=12, fontweight='bold')
    ax.set_xlabel("Hodina")
    ax.set_ylabel("Výkon (MW)")
    ax.set_xlim(1, 24)
    ax.set_ylim(0, 4)
    ax.set_xticks(range(1, 25))

    for i, val in enumerate(values):
        if val is not None and val > 0:
            ax.text(x[i], val, f"{val:.1f}", ha='center', va='bottom', fontsize=8)

    fig.subplots_adjust(left=0.12, right=0.95, top=0.88, bottom=0.20)
    return fig

# ════════════════════════════════════════════════════════════════
# HTML TABUĽKY REPORTU
# ════════════════════════════════════════════════════════════════
def html_tabulka(riadky, farba, nadpis=None) -> str:
    """Tabuľka [(parameter, hodnota)] na skopírovanie do mailu.

    Bez nadpisu má hlavičku Parameter | Hodnota, s nadpisom jeden riadok cez oba stĺpce.
    """
    if nadpis:
        hlavicka = (f"<tr style='background:{farba};color:white;'>"
                    f"<th colspan='2' style='padding:10px;text-align:left;'>{nadpis}</th></tr>")
        okraj = " border:1px solid #ddd;"
    else:
        hlavicka = (f"<tr style='background:{farba};color:white;'>"
                    f"<th style='padding:10px;text-align:left;'>Parameter</th>"
                    f"<th style='padding:10px;text-align:right;'>Hodnota</th></tr>")
        okraj = ""
    telo = "".join(
        f"<tr style='background: {'#f8f9fa' if i % 2 else '#ffffff'};'>"
        f"<td style='padding:10px;border-left:4px solid {farba}; color:#2B2B2B;'>{label}</td>"
        f"<td style='padding:10px;text-align:right;font-weight:bold; color:#2B2B2B;'>{hodnota}</td></tr>"
        for i, (label, hodnota) in enumerate(riadky)
    )
    return (f"<table style='width:100%; border-collapse:collapse; font-family:sans-serif;{okraj}'>"
            f"{hlavicka}{telo}</table><br>")

# ════════════════════════════════════════════════════════════════
# PDF GENEROVANIE
# ════════════════════════════════════════════════════════════════
def _fig_to_rl_image(fig, width_mm=170, max_height_mm=None):
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=150, bbox_inches='tight')
    buf.seek(0)
    orig_w, orig_h = fig.get_size_inches()
    ratio = orig_h / orig_w
    target_w = width_mm * mm
    target_h = target_w * ratio
    if max_height_mm and target_h > max_height_mm * mm:
        target_h = max_height_mm * mm
    return RLImage(buf, width=target_w, height=target_h)

def _get_pdf_styles():
    styles = getSampleStyleSheet()
    s = {}
    s['title'] = ParagraphStyle(
        'ReportTitle', parent=styles['Title'],
        fontName=_FONT_NAME_BOLD,
        fontSize=16, spaceAfter=4 * mm, textColor=colors.HexColor("#2B2B2B"),
    )
    s['subtitle'] = ParagraphStyle(
        'ReportSubtitle', parent=styles['Normal'],
        fontName=_FONT_NAME,
        fontSize=10, spaceAfter=6 * mm, textColor=colors.HexColor("#666666"),
    )
    s['section'] = ParagraphStyle(
        'SectionHeader', parent=styles['Heading2'],
        fontName=_FONT_NAME_BOLD,
        fontSize=12, spaceBefore=6 * mm, spaceAfter=3 * mm,
        textColor=colors.white, backColor=colors.HexColor("#8CC63F"),
        borderPadding=(4, 6, 4, 6),
    )
    s['section_dark'] = ParagraphStyle(
        'SectionHeaderDark', parent=s['section'],
        backColor=colors.HexColor("#5A5A5A"),
    )
    s['note'] = ParagraphStyle(
        'NoteStyle', parent=styles['Normal'],
        fontName=_FONT_NAME_BOLD,
        fontSize=9, textColor=colors.red, spaceBefore=4 * mm,
    )
    s['podpis'] = ParagraphStyle(
        'Podpis', parent=styles['Normal'],
        fontName=_FONT_NAME,
        fontSize=9, textColor=colors.HexColor("#333333"), spaceBefore=6 * mm,
    )
    return s

def _pdf_tabulka(riadky, farba):
    """PDF tabuľka [(parameter, hodnota)] s hlavičkou Parameter | Hodnota."""
    LIGHT_BG = colors.HexColor("#f8f9fa")
    data = [["Parameter", "Hodnota"]] + [list(r) for r in riadky]
    tabulka = Table(data, colWidths=[100*mm, 70*mm])
    styl = [
        ('BACKGROUND', (0,0), (-1,0), farba), ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('FONTNAME', (0,0), (-1,0), _FONT_NAME_BOLD),
        ('FONTNAME', (0,1), (0,-1), _FONT_NAME), ('FONTNAME', (1,1), (1,-1), _FONT_NAME_BOLD),
        ('FONTSIZE', (0,0), (-1,-1), 9), ('ALIGN', (1,0), (1,-1), 'RIGHT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#dddddd")),
        ('TOPPADDING', (0,0), (-1,-1), 4), ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6), ('RIGHTPADDING', (0,0), (-1,-1), 6),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0: styl.append(('BACKGROUND', (0,i), (-1,i), LIGHT_BG))
        styl.append(('LINEBEFORESTROKEWIDTH', (0,i), (0,i), 3))
        styl.append(('LINEBEFORECOLOR', (0,i), (0,i), farba))
    tabulka.setStyle(TableStyle(styl))
    return tabulka

def _build_portrait_pdf(vybrany_datum, riadky_prevadzka, riadky_stiepka):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=15*mm, rightMargin=15*mm,
                            topMargin=15*mm, bottomMargin=15*mm)
    s = _get_pdf_styles()
    GREEN = colors.HexColor("#8CC63F")
    GREY = colors.HexColor("#5A5A5A")

    story = []

    # ── LOGO HLAVIČKA ──
    try:
        logo_img = RLImage(LOGO_PATH, width=40*mm, height=16*mm)
        # Hlavička s logom vľavo a názvom vpravo
        header_data = [[
            logo_img,
            Paragraph(
                "Prevádzkový report – Cigeľ<br/>"
                f"<font size='9' color='#666666'>"
                f"Prevádzkový záznam – hodnoty za {vybrany_datum.strftime('%d.%m.%Y')}"
                f"</font>",
                ParagraphStyle(
                    'HeaderText',
                    fontName=_FONT_NAME_BOLD,
                    fontSize=14,
                    textColor=colors.HexColor("#2B2B2B"),
                    alignment=TA_RIGHT,
                )
            )
        ]]
        header_table = Table(header_data, colWidths=[45*mm, 125*mm])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('LINEBELOW', (0, 0), (-1, 0), 1.5, GREEN),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4*mm),
        ]))
        story.append(header_table)
        story.append(Spacer(1, 4*mm))
    except Exception:
        # Fallback – bez loga
        story.append(Paragraph("Prevádzkový report – Cigeľ", s['title']))
        story.append(Paragraph(
            f"Prevádzkový záznam – hodnoty za {vybrany_datum.strftime('%d.%m.%Y')}", s['subtitle']))

    story.append(Paragraph("Prevádzkové údaje", s['section']))
    story.append(_pdf_tabulka(riadky_prevadzka, GREEN))
    story.append(Spacer(1, 4*mm))

    story.append(Paragraph("Informácie o zásobe štiepky", s['section_dark']))
    story.append(_pdf_tabulka(riadky_stiepka, GREY))

    doc.build(story)
    buf.seek(0)
    return buf

def _build_landscape_pdf(vybrany_datum, fig_prevadzka, fig_k6, fig_k7):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=rl_landscape(A4),
                            leftMargin=15*mm, rightMargin=15*mm,
                            topMargin=15*mm, bottomMargin=15*mm)
    s = _get_pdf_styles()
    IMG_W = 255
    IMG_MAX_H = 140

    story = []

    story.append(Paragraph("Prevádzkové hodnoty", s['section']))
    story.append(_fig_to_rl_image(fig_prevadzka, width_mm=IMG_W, max_height_mm=IMG_MAX_H))

    story.append(PageBreak())
    story.append(Paragraph("Výkon kotla K6", s['section']))
    story.append(_fig_to_rl_image(fig_k6, width_mm=IMG_W, max_height_mm=IMG_MAX_H))

    story.append(PageBreak())
    story.append(Paragraph("Výkon kotla K7", s['section']))
    story.append(_fig_to_rl_image(fig_k7, width_mm=IMG_W, max_height_mm=IMG_MAX_H))
    story.append(Paragraph(
        "<b>Dodávka štiepky od p. Ing. Jankulu je stanovená len odhadom. "
        "Skutočné dodané množstvo bude uvedené na faktúre.</b>",
        s['note'],
    ))

    doc.build(story)
    buf.seek(0)
    return buf

def generuj_pdf(vybrany_datum, riadky_prevadzka, riadky_stiepka, fig_prevadzka, fig_k6, fig_k7):
    portrait_buf = _build_portrait_pdf(vybrany_datum, riadky_prevadzka, riadky_stiepka)
    landscape_buf = _build_landscape_pdf(vybrany_datum, fig_prevadzka, fig_k6, fig_k7)

    writer = PdfWriter()
    for page in PdfReader(portrait_buf).pages:
        writer.add_page(page)
    for page in PdfReader(landscape_buf).pages:
        writer.add_page(page)

    buf = io.BytesIO()
    writer.write(buf)
    buf.seek(0)
    return buf

# ════════════════════════════════════════════════════════════════
# KONTROLA PRED ODOSLANÍM (watchdog a upozornenia)
# ════════════════════════════════════════════════════════════════
def zobraz_kontrolu(vybrany_datum, prev, anomalie, upozornenia):
    """Neuzavretý deň, anomálie watchdogu a upozornenia nad reportom.

    Pri anomálii je odkaz, ktorý otvorí miesto opravy v Dennom zázname v Google.
    """
    if prev.get("neuzavrety"):
        st.error(f"❌ Deň {vybrany_datum.strftime('%d.%m.%Y')} ešte nie je v Google uzavretý: "
                 f"{prev['neuzavrety']}. Hodnoty reportu nemusia byť úplné.")
    if not anomalie and not upozornenia:
        st.success("✓ Watchdog: žiadne anomálie.")
        return

    casti = ["**⚠️ Pred odoslaním reportu skontrolujte:**"]
    if anomalie:
        riadky = []
        for anomalia in anomalie:
            riadok = f"- {anomalia['text']}"
            odkaz = odkaz_na_opravu(vybrany_datum, anomalia)
            if odkaz:
                riadok += f" – [Opraviť v Google]({odkaz}) (Denný záznam {miesto_opravy(anomalia)})"
            riadky.append(riadok)
        casti.append(f"**Anomálie watchdogu ({len(anomalie)})**\n\n" + "\n".join(riadky))
    if upozornenia:
        casti.append(f"**Upozornenia ({len(upozornenia)})**\n\n" + "\n".join(f"- {u}" for u in upozornenia))
    if anomalie:
        casti.append("Po oprave v Google vygenerujte report znova – report má ešte pôvodné hodnoty.")
    st.warning("\n\n".join(casti))

# ════════════════════════════════════════════════════════════════
# STREAMLIT APLIKÁCIA
# ════════════════════════════════════════════════════════════════

# ── LOGO v Streamlit hlavičke ──
logo_b64_header = _get_logo_base64()
if logo_b64_header:
    st.markdown(f"""
    <div style="display:flex; align-items:center; gap:20px; margin-bottom:10px;">
        <img src="data:image/jpeg;base64,{logo_b64_header}"
             style="height:60px; width:auto; object-fit:contain; flex-shrink:0;"
             alt="Handlovská Energetika"/>
        <div>
            <div style="font-size:2rem; font-weight:700; line-height:1.2; color:inherit;">
                Prevádzkový report - Cigeľ
            </div>
            <div style="font-size:1rem; color:#888; margin-top:4px;">
                Vyberte dátum a vygenerujte report, ktorý si môžete skopírovať do mailu.
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)
else:
    st.title("🏭 Prevádzkový report - Cigeľ")
    st.write("Vyberte dátum a vygenerujte report, ktorý si môžete skopírovať do mailu.")
st.caption(f"Verzia {VERZIA}")

dnes = datetime.datetime.today().date()
vcera = dnes - datetime.timedelta(days=1)

vybrany_datum = st.date_input("Dátum reportu:", value=vcera, min_value=MIN_DATUM_REPORTU,
                              max_value=vcera, format="DD/MM/YYYY")

if st.button("🚀 Generuj report", type="primary"):
    if vybrany_datum < MIN_DATUM_REPORTU:
        st.error(f"❌ Reporty za dni pred {MIN_DATUM_REPORTU.strftime('%d.%m.%Y')} táto verzia nevie "
                 f"vytvoriť – hárok dodávok štiepky mal vtedy iné rozloženie.")
        st.stop()

    mesiac = vybrany_datum.month
    den = vybrany_datum.day
    if mesiac not in PREVADZKA_SHEETS:
        st.error(f"❌ Mesiac {mesiac} nie je nakonfigurovaný v `PREVADZKA_SHEETS`. "
                 f"Doplňte `sheet_id` a GIDs pre tento mesiac do konfigurácie.")
        st.stop()

    anomalie, upozornenia = [], []
    with st.spinner('Načítavam a spracúvam dáta z Google Sheets...'):
        dodavky = nacitaj_dodavky_stiepky(mesiac, den, upozornenia)
        prev = nacitaj_prevadzkove_udaje(mesiac, den, anomalie, upozornenia)

    if prev is None:
        st.error("❌ Hárok „Mesiac“ sa nepodarilo načítať z Google Sheets. Skúste to znova o chvíľu.")
        st.stop()

    pociatocny_stav = dodavky["pociatocny_stav"]
    dodavky_t = dodavky["dodavky"]   # {názov dodávateľa: t}
    celkove_dodavky = sum(dodavky_t.values())
    datum_vycerpania, pocet_zostavajucich_dni = vypocitaj_vydrz_zasoby(
        pociatocny_stav + celkove_dodavky,
        prev["stiepka_monthly_sum"],
        prev["aktualna_denna_spotreba"],
        vybrany_datum
    )
    zostatok_stiepky = pociatocny_stav + celkove_dodavky - prev["stiepka_monthly_sum"]

    vykony = vykony_dna(prev["hours_data_k6"], prev["hours_data_k7"])
    hours_data_k6, hours_data_k7 = vykony["k6"], vykony["k7"]

    # ── Riadky reportu (rovnaké pre web aj PDF) ──
    riadky_prevadzka = [
        ("Výroba", fmt(prev["vyroba_val"], "MWh")),
        ("Kumulatívna výroba od začiatku mesiaca", fmt(prev["monthly_sum"], "MWh")),
        ("Priemerný hod. výkon kotla K6", fmt(vykony["priem_k6"], f"MW ({vykony['h6']}h)")),
        ("Priemerný hod. výkon kotla K7", fmt(vykony["priem_k7"], f"MW ({vykony['h7']}h)")),
        ("Priemerný hod. výkon spolu", fmt(vykony["spolu"], "MW")),
        ("Priem. výstupná teplota vody", fmt(prev["priem_teplota_val"], "°C")),
        ("Priem. vratná teplota vody", fmt(prev["vratna_teplota_val"], "°C")),
        ("Teplota spaľ. komory K6", fmt(prev["teplota_k6_val"], "°C")),
        ("Teplota spaľ. komory K7", fmt(prev["teplota_k7_val"], "°C")),
        ("Teplota spalín K6", fmt(prev["spaliny_k6_val"], "°C")),
        ("Teplota spalín K7", fmt(prev["spaliny_k7_val"], "°C")),
        ("Priemerný prietok", fmt(prev["priem_prietok_val"], "m³/h")),
    ]
    # Dodávatelia podľa hlavičky hárku dodávok daného mesiaca
    riadky_stiepka = [("Počiatočný stav skladu", fmt(pociatocny_stav, "t"))]
    riadky_stiepka += [(f"Dodávka – {nazov}", fmt(t, "t")) for nazov, t in dodavky_t.items()]
    riadky_stiepka += [
        ("Spotreba od začiatku mesiaca", fmt(prev["stiepka_monthly_sum"], "t")),
        (f"Zostatok na skládke k {vybrany_datum.strftime('%d.%m.%Y')}", fmt(zostatok_stiepky, "t")),
        ("Aktuálna denná spotreba", fmt(prev["aktualna_denna_spotreba"], "t")),
        ("Predpokladaná výdrž zásoby",
         "0 dní" if pocet_zostavajucich_dni <= 0 else f"{pocet_zostavajucich_dni} dní"),
        ("Predpokladaný dátum vyčerpania",
         "Dnes" if pocet_zostavajucich_dni <= 0 else datum_vycerpania.strftime('%d.%m.%Y')),
    ]

    # ── HTML e-mail s logom ──
    logo_html = (
        f"<img src='data:image/jpeg;base64,{logo_b64_header}' "
        f"style='height:40px; margin-bottom:8px;' alt='Handlovská Energetika'/>"
        if logo_b64_header else ""
    )
    html_table = logo_html + html_tabulka(riadky_prevadzka, "#8CC63F")
    html_stiepka_info = html_tabulka(riadky_stiepka, "#5A5A5A", nadpis="Informácie o zásobe štiepky")

    st.success("Report bol úspešne vygenerovaný! Skopírujte si ho nižšie.")
    zobraz_kontrolu(vybrany_datum, prev, anomalie, upozornenia)
    st.divider()

    st.markdown("**Predmet e-mailu (skopírujte text nižšie):**")
    st.code(f"Prevádzkový záznam - hodnoty za {vybrany_datum.strftime('%d.%m.%Y')}", language="text")
    st.write("")

    st.markdown(f"Dobrý deň,\n\nZasielam Vám hodnoty z prevádzkového záznamu za deň {vybrany_datum.strftime('%d.%m.%Y')}:")
    st.markdown(html_table, unsafe_allow_html=True)
    st.markdown(html_stiepka_info, unsafe_allow_html=True)

    st.markdown("### Prevádzkové hodnoty")
    fig_prevadzka = create_bar_chart(prev["vyroba_val"], prev["priem_teplota_val"],
                                     prev["teplota_k6_val"], prev["teplota_k7_val"])
    st.pyplot(fig_prevadzka, width="stretch")
    st.download_button(
        label="💾 Stiahnuť graf prevádzkových hodnôt",
        data=graf_do_pamate(fig_prevadzka),
        file_name=f"Prevadzkove_hodnoty_{vybrany_datum.strftime('%d_%m_%Y')}.png",
        mime="image/png"
    )

    st.markdown("### Výkon kotla K6")
    fig_k6 = create_line_chart(hours_data_k6, "Výkon kotla K6", "#8CC63F")
    st.pyplot(fig_k6, width="stretch")
    st.download_button(
        label="💾 Stiahnuť graf K6",
        data=graf_do_pamate(fig_k6),
        file_name=f"Vykon_K6_{vybrany_datum.strftime('%d_%m_%Y')}.png",
        mime="image/png"
    )

    st.markdown("### Výkon kotla K7")
    fig_k7 = create_line_chart(hours_data_k7, "Výkon kotla K7", "#2B2B2B")
    st.pyplot(fig_k7, width="stretch")
    st.download_button(
        label="💾 Stiahnuť graf K7",
        data=graf_do_pamate(fig_k7),
        file_name=f"Vykon_K7_{vybrany_datum.strftime('%d_%m_%Y')}.png",
        mime="image/png"
    )

    st.divider()
    pdf_buf = generuj_pdf(vybrany_datum, riadky_prevadzka, riadky_stiepka,
                          fig_prevadzka, fig_k6, fig_k7)
    plt.close("all")   # grafy sú už vo webe aj v PDF; bez zatvárania by sa na serveri hromadili
    st.download_button(
        label="📄 Stiahnuť kompletný report (PDF)",
        data=pdf_buf,
        file_name=f"Report_Cigel_{vybrany_datum.strftime('%d_%m_%Y')}.pdf",
        mime="application/pdf",
        type="primary",
    )

    st.markdown("""
    <br>
    <p style="color:red;"><b>Dodávka štiepky od p. Ing. Jankulu je stanovená len odhadom.
    Skutočné dodané množstvo bude uvedené na faktúre.</b></p>
    """, unsafe_allow_html=True)
