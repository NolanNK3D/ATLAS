"""Cours de bourse et des cryptomonnaies (gratuit, sans cle).

- Actions et indices : Yahoo Finance (recherche par nom puis cours du jour).
- Cryptomonnaies : CoinGecko.
Informatif seulement : jamais de conseil d'achat ou de vente.
"""
import json
import urllib.parse
import urllib.request

from core.registre import outil
from core.util import sans_accents

UA = "Mozilla/5.0 (X11; Linux x86_64) ATLAS/1.0"
_CRYPTOS = {"bitcoin": "bitcoin", "btc": "bitcoin", "ethereum": "ethereum", "eth": "ethereum",
            "solana": "solana", "sol": "solana", "dogecoin": "dogecoin", "doge": "dogecoin",
            "ripple": "ripple", "xrp": "ripple", "cardano": "cardano", "ada": "cardano",
            "litecoin": "litecoin", "ltc": "litecoin", "bnb": "binancecoin",
            "tether": "tether", "usdt": "tether"}
_INDICES = {"cac 40": "^FCHI", "cac40": "^FCHI", "cac": "^FCHI", "dow jones": "^DJI",
            "nasdaq": "^IXIC", "s&p 500": "^GSPC", "s p 500": "^GSPC", "sp500": "^GSPC",
            "dax": "^GDAXI", "nikkei": "^N225", "euro stoxx 50": "^STOXX50E"}


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def _nombre(x, decimales=2):
    texte = f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",")
    return texte[:-3] if texte.endswith(",00") else texte


def _crypto(cle):
    ident = _CRYPTOS[cle]
    d = _get("https://api.coingecko.com/api/v3/simple/price?" + urllib.parse.urlencode(
        {"ids": ident, "vs_currencies": "eur", "include_24hr_change": "true"}))[ident]
    variation = d.get("eur_24h_change") or 0
    return (f"{ident.capitalize()} : {_nombre(d['eur'])} euros, "
            f"{'+' if variation >= 0 else ''}{_nombre(variation, 1)} % sur 24 h.")


def _symbole(nom):
    t = sans_accents(nom.lower()).strip()
    if t in _INDICES:
        return _INDICES[t]
    quotes = _get("https://query1.finance.yahoo.com/v1/finance/search?" + urllib.parse.urlencode(
        {"q": nom, "quotesCount": 5, "newsCount": 0})).get("quotes", [])
    actions = [q for q in quotes if q.get("quoteType") in ("EQUITY", "INDEX", "ETF")]
    # Une action francaise (Paris) passe devant sa cotation americaine.
    paris = [q for q in actions if q.get("symbol", "").endswith(".PA")]
    choix = (paris or actions or quotes)
    return choix[0]["symbol"] if choix else None


def _action(nom):
    symbole = _symbole(nom)
    if not symbole:
        return f"Je ne trouve pas « {nom} » en bourse."
    meta = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbole)}"
                "?range=1d&interval=1d")["chart"]["result"][0]["meta"]
    prix, veille = meta["regularMarketPrice"], meta.get("chartPreviousClose") or 0
    variation = (prix - veille) / veille * 100 if veille else 0
    nom_long = meta.get("longName") or meta.get("shortName") or symbole
    devise = "points" if symbole.startswith("^") else \
        {"EUR": "euros", "USD": "dollars", "GBp": "pence"}.get(meta.get("currency"),
                                                              meta.get("currency", ""))
    return (f"{nom_long} : {_nombre(prix)} {devise}, {'+' if variation >= 0 else ''}"
            f"{_nombre(variation, 1)} % par rapport a la cloture precedente.")


@outil(
    nom="cours_bourse",
    description="Cours actuel d'une action, d'un indice (CAC 40, Nasdaq...) ou d'une "
                "cryptomonnaie (bitcoin, ethereum...) avec sa variation. Pour 'combien vaut "
                "le bitcoin', 'le CAC 40 aujourd'hui', 'le cours de TotalEnergies'. "
                "Information seulement, jamais de conseil d'investissement.",
    parametres={
        "type": "object",
        "properties": {"nom": {"type": "string", "description": "Action, indice ou crypto."}},
        "required": ["nom"],
    },
    lent=True,
    phrase_attente="Je regarde les cours.",
)
def cours_bourse(nom: str) -> str:
    nom = " ".join(str(nom or "").split())
    if not nom:
        return "Quel cours veux-tu ?"
    cle = sans_accents(nom.lower())
    try:
        if cle in _CRYPTOS:
            return _crypto(cle)
        return _action(nom)
    except Exception as e:
        return f"Les cours ne repondent pas ({str(e)[:80]})."
