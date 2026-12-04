"""Parole en flux : ATLAS commence a parler des que la premiere phrase est ecrite.

Avant, la voix attendait la fin de toute la reponse du modele (1 a 3 s de silence en
plus). Le modele local envoie son texte morceau par morceau ; on le decoupe en phrases
et une file les prononce l'une apres l'autre, pendant que la suite s'ecrit.

Un filtre peut bloquer une phrase (action pretendue sans outil, appel d'outil ecrit en
texte...) : elle et toutes les suivantes ne sont alors pas prononcees, et la reponse
complete repasse par les garde-fous habituels.
"""
import queue
import re
import threading

# Fin de phrase : . ! ? … suivis d'un espace. Pas « 7.5 », « 18 h 30 » ni « M. ».
_FIN = re.compile(r"(?<=[^\s.]{2}[.!?…])\s+|(?<=[!?…])\s+")
_FIN_FILE = object()   # marque la fin de la file (distinct d'une phrase vide)
_MIN = 25          # une phrase trop courte (« Oui. ») est regroupee avec la suivante


class Decoupeur:
    """Accumule des morceaux de texte et rend les phrases completes."""

    def __init__(self):
        self.tampon = ""

    def ajouter(self, morceau):
        self.tampon += morceau
        phrases = []
        while True:
            m = None
            for candidat in _FIN.finditer(self.tampon):
                if candidat.start() >= _MIN:
                    m = candidat
                    break
            if m is None:
                return phrases
            phrases.append(self.tampon[:m.start()].strip())
            self.tampon = self.tampon[m.end():]

    def vider(self):
        reste, self.tampon = self.tampon.strip(), ""
        return reste


class ParoleEnFlux:
    """File de phrases prononcees dans l'ordre par un fil dedie.

    dire_phrase(texte) : prononce une phrase (bloquant).
    filtre(texte) -> bool : vrai = bloquer cette phrase et les suivantes.
    avant() : appele une fois avant la premiere phrase (ex. attendre l'accuse
    « je regarde... » qui parle encore).
    """

    def __init__(self, dire_phrase, filtre=None, avant=None, preparer=None):
        self._dire = dire_phrase
        self._filtre = filtre
        self._avant = avant
        # preparer(texte) -> objet donne a dire_phrase (ex. l'audio deja synthetise) :
        # la phrase suivante se prepare pendant que la precedente est prononcee.
        self._preparer = preparer
        self._file = queue.Queue()
        self._prets = queue.Queue()
        self._fil = None
        self._fil_prep = None
        self.phrases = []          # phrases acceptees (prononcees ou en attente)
        self.bloque = False

    @property
    def parle(self):
        return bool(self.phrases)

    def phrase(self, texte):
        texte = " ".join(str(texte or "").split())
        if not texte or self.bloque:
            return
        if self._filtre and self._filtre(texte):
            self.bloque = True
            return
        self.phrases.append(texte)
        if self._fil is None:
            if self._preparer:
                self._fil_prep = threading.Thread(target=self._preparation, daemon=True,
                                                  name="parole-flux-prep")
                self._fil_prep.start()
            self._fil = threading.Thread(target=self._boucle, daemon=True, name="parole-flux")
            self._fil.start()
        self._file.put(texte)

    def _preparation(self):
        while True:
            texte = self._file.get()
            if texte is _FIN_FILE:
                self._prets.put(_FIN_FILE)
                return
            try:
                self._prets.put(self._preparer(texte))
            except Exception:
                pass            # phrase perdue, on passe a la suivante

    def _boucle(self):
        if self._avant:
            try:
                self._avant()
            except Exception:
                pass
        file = self._prets if self._preparer else self._file
        while True:
            element = file.get()
            if element is _FIN_FILE:
                return
            try:
                self._dire(element)
            except Exception:
                pass

    def finir(self, timeout=120):
        """Attend que tout soit prononce."""
        if self._fil is not None:
            self._file.put(_FIN_FILE)
            self._fil.join(timeout)
