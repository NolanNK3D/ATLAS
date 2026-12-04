"""Fin de phrase « intelligente » : Smart Turn v3 (Pipecat, BSD-2, francais inclus).

Sans lui, Jarvis attend toujours assistant.silence_fin (1,2 s) de silence avant de
repondre. Smart Turn juge a l'intonation si la phrase est finie (~80 ms sur CPU) :
apres un court silence, s'il est tres sur que c'est fini, on n'attend pas le reste.
Sinon (hesitation, phrase en suspens) on garde l'attente normale : au pire, le
comportement d'avant.

Reglages (config.yaml) :
  assistant:
    fin_intelligente: true     # false = attente fixe d'avant
    fin_silence_min: 0.5       # silence (s) avant de consulter le modele
    fin_seuil: 0.9             # probabilite « phrase finie » exigee
Modele : reveil/smart-turn-v3.2-cpu.onnx (8,7 Mo, huggingface.co/pipecat-ai/smart-turn-v3).
"""
import logging
from pathlib import Path

import numpy as np

from core.config import reglage

LOG = logging.getLogger("jarvis.fin_de_phrase")
MODELE = Path(__file__).resolve().parent.parent / "reveil" / "smart-turn-v3.2-cpu.onnx"
_SESSION = None
_INDISPONIBLE = False


def _session():
    global _SESSION, _INDISPONIBLE
    if _SESSION is None and not _INDISPONIBLE:
        try:
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.inter_op_num_threads = 1
            options.intra_op_num_threads = 2
            _SESSION = ort.InferenceSession(str(MODELE), sess_options=options,
                                            providers=["CPUExecutionProvider"])
        except Exception:
            _INDISPONIBLE = True
            LOG.warning("Smart Turn indisponible (%s) : attente fixe.", MODELE)
    return _SESSION


def actif():
    return bool(reglage("assistant.fin_intelligente", True)) and _session() is not None


def probabilite_fin(audio):
    """Probabilite (0..1) que la phrase soit terminee. audio : float32 16 kHz."""
    from core._whisper_features import compute_whisper_log_mel_features
    session = _session()
    if session is None:
        return 0.0
    a = np.asarray(audio, dtype=np.float32)[-8 * 16000:]
    a = np.pad(a, (8 * 16000 - len(a), 0))        # 8 s, silence au debut (comme Pipecat)
    caracteristiques = compute_whisper_log_mel_features(a, do_normalize=True)
    sortie = session.run(None, {"input_features": caracteristiques[None].astype(np.float32)})
    return float(np.ravel(sortie[0])[0])


def seuils(silence_fin=3.0):
    """(silence minimal avant de juger, seuil de probabilite).

    Le silence minimal suit la « pause de reflexion » (assistant.silence_fin) : 80 %
    de celle-ci (2,4 s pour 3 s). A 0,5 s puis 1,5 s, une hesitation de l'utilisateur apres un
    debut de phrase qui avait l'air complet (« qu'est-ce que j'ai dans mon agenda... »)
    coupait sa phrase (mesure : p=0,96 a 1,5 s). assistant.fin_silence_min le fixe."""
    fixe = reglage("assistant.fin_silence_min", None)
    minimum = float(fixe) if fixe not in (None, "") else round(0.8 * float(silence_fin), 2)
    return minimum, float(reglage("assistant.fin_seuil", 0.9))
