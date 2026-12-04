"""Teste le mot d'activation avec TA voix et TON micro (~1 minute).

Lancer (ATLAS arrete, sinon le micro est deja pris) :
    distrobox enter atlas -- sh -c 'cd ~/Bureau/ATLAS/jarvis && uv run python scripts/tester_reveil.py'

Etape 1 : dire le mot d'activation 8 fois (une fois toutes les 2-3 s).
Etape 2 : parler normalement 20 s SANS le dire (faux reveils).
Affiche ce que Vosk a compris : utile pour ajuster les leurres (core/reveil.py).
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import reveil  # noqa: E402

TAUX, BLOC = 16000, 1280


def ecouter(detecteur, secondes, consigne):
    print(f"\n>>> {consigne} ({secondes} s)")
    for i in (3, 2, 1):
        print(f"    {i}...", end=" ", flush=True)
        time.sleep(1)
    print("C'EST A TOI\n")
    detections, dernier = 0, -10.0
    entendu = []
    debut = time.time()
    with sd.InputStream(samplerate=TAUX, channels=1, dtype="float32", blocksize=BLOC) as flux:
        while time.time() - debut < secondes:
            bloc, _ = flux.read(BLOC)
            score = max(detecteur.predict((bloc[:, 0] * 32767).astype(np.int16)).values())
            rec = getattr(detecteur, "_rec", None)
            if rec is not None:
                partiel = json.loads(rec.PartialResult()).get("partial", "")
                if partiel and (not entendu or entendu[-1] != partiel):
                    entendu.append(partiel)
            t = time.time() - debut
            if score >= 0.7 and t - dernier > 1.5:
                detections += 1
                dernier = t
                print(f"    [{t:4.1f} s] ATLAS DETECTE ({detections})")
                detecteur.reset()
    return detections, entendu


def main():
    detecteur, phrase = reveil.charger()
    print(f"Mot d'activation charge : « {phrase} »")
    n, entendu1 = ecouter(detecteur, 25, f"Dis « {phrase} » 8 fois, une fois toutes les 2-3 secondes")
    faux, entendu2 = ecouter(detecteur, 20, f"Parle normalement SANS dire « {phrase} »")
    print("\n================ RESULTAT ================")
    print(f"  Detections : {n}/8   (ideal : 8)")
    print(f"  Faux reveils : {faux}   (ideal : 0)")
    if entendu1 or entendu2:
        print("\n  Ce que Vosk a compris (etape 1) :", " | ".join(entendu1[-12:]))
        print("  Ce que Vosk a compris (etape 2) :", " | ".join(entendu2[-12:]))
    if n < 6:
        print("\n  -> Peu de detections : prononce bien « at-lass », ou reviens a « Hey Jarvis »")
        print("     (config.yaml : reveil: moteur: openwakeword).")
    if faux > 1:
        print("\n  -> Trop de faux reveils : envoie-moi les mots compris ci-dessus,")
        print("     je les ajouterai comme leurres.")


if __name__ == "__main__":
    main()
