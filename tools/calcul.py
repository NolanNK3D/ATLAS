"""Calculs exacts et conversions (le petit modele local se trompe en calcul mental).

- calculer : expression arithmetique evaluee sans eval() (arbre syntaxique filtre),
  avec « 20 % de 150 », « racine de 2 », « 3 fois 4 », virgules decimales.
- convertir : unites courantes (distance, vitesse, masse, temperature, volume) et
  devises (taux du jour de la Banque centrale europeenne via frankfurter.app,
  gratuit, sans cle).
"""
import ast
import json
import math
import operator
import re
import urllib.request

from core.registre import outil
from core.util import sans_accents

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
        ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FONCTIONS = {"sqrt": math.sqrt, "racine": math.sqrt, "abs": abs, "round": round,
              "arrondi": round, "sin": math.sin, "cos": math.cos, "tan": math.tan,
              "log": math.log10, "ln": math.log}
_CONSTANTES = {"pi": math.pi, "e": math.e}


def _evaluer(noeud):
    if isinstance(noeud, ast.Expression):
        return _evaluer(noeud.body)
    if isinstance(noeud, ast.Constant) and isinstance(noeud.value, (int, float)):
        return noeud.value
    if isinstance(noeud, ast.BinOp) and type(noeud.op) in _OPS:
        gauche, droite = _evaluer(noeud.left), _evaluer(noeud.right)
        if isinstance(noeud.op, ast.Pow) and abs(droite) > 100:
            raise ValueError("puissance trop grande")
        return _OPS[type(noeud.op)](gauche, droite)
    if isinstance(noeud, ast.UnaryOp) and type(noeud.op) in _OPS:
        return _OPS[type(noeud.op)](_evaluer(noeud.operand))
    if isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Name) \
            and noeud.func.id in _FONCTIONS and len(noeud.args) in (1, 2):
        return _FONCTIONS[noeud.func.id](*[_evaluer(a) for a in noeud.args])
    if isinstance(noeud, ast.Name) and noeud.id in _CONSTANTES:
        return _CONSTANTES[noeud.id]
    raise ValueError("expression non autorisee")


def _normaliser(expression):
    """Francais parle -> expression Python : « 20 % de 150 », « 3 fois 4 », « 2,5 »."""
    t = sans_accents(str(expression or "").lower()).strip().rstrip("?.! =")
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*(?:de|du|des|d')\s*", r"(\1/100)*", t)
    remplacements = (
        (r"\bmultiplie par\b|\bfois\b|×|x(?=\s*\d)", "*"), (r"\bdivise par\b|\bsur\b|÷", "/"),
        (r"\bplus\b", "+"), (r"\bmoins\b", "-"), (r"\bau carre\b", "**2"),
        (r"\bau cube\b", "**3"), (r"\bpuissance\b", "**"), (r"\^", "**"),
        (r"\bracine (?:carree )?de\s*(\d+(?:\.\d+)?)", r"sqrt(\1)"),
        (r"\b(combien font|combien fait|calcule|ca fait|c'est|egal|egale)\b", ""),
    )
    for motif, remplacement in remplacements:
        t = re.sub(motif, remplacement, t)
    return " ".join(t.split())


def _joli(nombre):
    """7006652 -> « 7 006 652 », 1024 -> « 1024 », 1.5 -> « 1,5 » (relu juste par le modele)."""
    if isinstance(nombre, float) and nombre.is_integer() and abs(nombre) < 1e15:
        nombre = int(nombre)
    if isinstance(nombre, float):
        nombre = round(nombre, 6)
    entier, _, decimales = str(nombre).partition(".")
    signe = "-" if entier.startswith("-") else ""
    entier = entier.lstrip("-")
    groupes = []
    while len(entier) > 3 and len(entier) + 3 * len(groupes) >= 5:   # 1024, mais 10 000
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    texte = signe + " ".join([entier] + groupes)
    return texte + ("," + decimales if decimales else "")


@outil(
    nom="calculer",
    description="Calcule EXACTEMENT une expression (ne calcule jamais de tete) : "
                "'17 fois 23', '20 % de 150', 'racine de 2', '(45+12)/3', '2 puissance 10'.",
    parametres={
        "type": "object",
        "properties": {"expression": {"type": "string",
                                      "description": "Le calcul, en chiffres ou en mots."}},
        "required": ["expression"],
    },
)
def calculer(expression: str) -> str:
    texte = _normaliser(expression)
    try:
        resultat = _evaluer(ast.parse(texte, mode="eval"))
    except ZeroDivisionError:
        return "Division par zero : ce calcul n'a pas de resultat."
    except Exception:
        return f"Je n'arrive pas a calculer « {expression} »."
    return (f"{expression.strip().rstrip('?= ')} = {_joli(resultat)} "
            "(resultat exact : repete ce nombre tel quel, en chiffres)")


# ------------------------------------------------------------------ conversions

# Facteurs vers l'unite de base de chaque famille.
_UNITES = {
    "m": ("distance", 1), "metre": ("distance", 1), "metres": ("distance", 1),
    "km": ("distance", 1000), "kilometre": ("distance", 1000), "kilometres": ("distance", 1000),
    "cm": ("distance", 0.01), "mm": ("distance", 0.001), "mile": ("distance", 1609.344),
    "miles": ("distance", 1609.344), "pied": ("distance", 0.3048), "pieds": ("distance", 0.3048),
    "ft": ("distance", 0.3048), "pouce": ("distance", 0.0254), "pouces": ("distance", 0.0254),
    "inch": ("distance", 0.0254), "yard": ("distance", 0.9144),
    "km/h": ("vitesse", 1 / 3.6), "kmh": ("vitesse", 1 / 3.6), "m/s": ("vitesse", 1),
    "mph": ("vitesse", 0.44704), "noeud": ("vitesse", 0.514444), "noeuds": ("vitesse", 0.514444),
    "kg": ("masse", 1), "kilo": ("masse", 1), "kilos": ("masse", 1), "g": ("masse", 0.001),
    "gramme": ("masse", 0.001), "grammes": ("masse", 0.001), "livre": ("masse", 0.45359237),
    "livres": ("masse", 0.45359237), "lb": ("masse", 0.45359237), "lbs": ("masse", 0.45359237),
    "once": ("masse", 0.0283495), "onces": ("masse", 0.0283495), "oz": ("masse", 0.0283495),
    "tonne": ("masse", 1000), "tonnes": ("masse", 1000),
    "l": ("volume", 1), "litre": ("volume", 1), "litres": ("volume", 1), "ml": ("volume", 0.001),
    "cl": ("volume", 0.01), "gallon": ("volume", 3.78541), "gallons": ("volume", 3.78541),
    "bar": ("pression", 1), "psi": ("pression", 0.0689476), "kpa": ("pression", 0.01),
    "c": ("temperature", None), "celsius": ("temperature", None), "degres": ("temperature", None),
    "f": ("temperature", None), "fahrenheit": ("temperature", None),
}
_DEVISES = {"euro": "EUR", "euros": "EUR", "eur": "EUR", "€": "EUR", "dollar": "USD",
            "dollars": "USD", "usd": "USD", "$": "USD", "livre sterling": "GBP", "gbp": "GBP",
            "franc suisse": "CHF", "francs suisses": "CHF", "chf": "CHF", "yen": "JPY",
            "yens": "JPY", "jpy": "JPY", "dollar canadien": "CAD", "cad": "CAD",
            "yuan": "CNY", "cny": "CNY"}


def _cle(unite):
    """« Kilomètres » -> « kilometres » ; repli sans le s final (« pouces » -> « pouce »)."""
    t = sans_accents(str(unite or "").lower()).strip()
    if t in _UNITES or t in _DEVISES or not t.endswith("s"):
        return t
    return t[:-1] if t[:-1] in _UNITES or t[:-1] in _DEVISES else t


def _temperature(valeur, de, vers):
    de_f = de.startswith("f")
    vers_f = vers.startswith("f")
    celsius = (valeur - 32) * 5 / 9 if de_f else valeur
    return celsius * 9 / 5 + 32 if vers_f else celsius


def _taux(de, vers):
    url = f"https://api.frankfurter.app/latest?from={de}&to={vers}"
    req = urllib.request.Request(url, headers={"User-Agent": "ATLAS"})
    with urllib.request.urlopen(req, timeout=10) as r:
        donnees = json.loads(r.read())
    return donnees["rates"][vers], donnees.get("date", "")


@outil(
    nom="convertir",
    description="Convertit une valeur entre unites (km/miles, km/h/mph, kg/livres, "
                "litres/gallons, bar/psi, Celsius/Fahrenheit) ou entre devises au taux du "
                "jour (euros, dollars, livres sterling, francs suisses, yens...). Pour "
                "'combien font 50 dollars en euros', '26 pouces en cm', '2 bars en psi'.",
    parametres={
        "type": "object",
        "properties": {
            "valeur": {"type": "number"},
            "de": {"type": "string", "description": "Unite ou devise de depart (ex. dollars, km)."},
            "vers": {"type": "string", "description": "Unite ou devise d'arrivee (ex. euros, miles)."},
        },
        "required": ["valeur", "de", "vers"],
    },
)
def convertir(valeur: float, de: str, vers: str) -> str:
    try:
        valeur = float(str(valeur).replace(",", "."))
    except ValueError:
        return "Donne-moi un nombre a convertir."
    a, b = _cle(de), _cle(vers)
    if a in _DEVISES or b in _DEVISES or (len(a) == 3 and len(b) == 3 and a.isalpha()
                                          and a not in _UNITES and b not in _UNITES):
        code_a, code_b = _DEVISES.get(a, a.upper()), _DEVISES.get(b, b.upper())
        if code_a == code_b:
            return f"{_joli(valeur)} {code_a}."
        try:
            taux, date = _taux(code_a, code_b)
        except Exception as e:
            return f"Le taux de change ne repond pas ({str(e)[:60]})."
        return (f"{_joli(valeur)} {code_a} = {_joli(round(valeur * taux, 2))} {code_b} "
                f"(taux BCE du {date}).")
    if a not in _UNITES or b not in _UNITES:
        return f"Je ne connais pas l'unite « {de if a not in _UNITES else vers} »."
    famille_a, facteur_a = _UNITES[a]
    famille_b, facteur_b = _UNITES[b]
    if famille_a != famille_b:
        return f"On ne peut pas convertir des {famille_a}s en {famille_b}s."
    if famille_a == "temperature":
        resultat = _temperature(valeur, a, b)
    else:
        resultat = valeur * facteur_a / facteur_b
    return f"{_joli(valeur)} {de} = {_joli(round(resultat, 3))} {vers}."
