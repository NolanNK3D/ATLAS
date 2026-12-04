"""Statistiques systeme : GPU (temperature, usage, VRAM), CPU, RAM, disque.

GPU via pynvml (nvidia-ml-py) pour la carte NVIDIA ; le reste via psutil.
Le resultat complet est renvoye au LLM, qui repond de facon courte et
naturelle selon la question ("ma temperature GPU ?" -> juste le GPU).
"""
from core.registre import outil


def _temperature_cpu(psutil):
    """Temperature du processeur (capteur coretemp / k10temp), sinon None."""
    try:
        capteurs = psutil.sensors_temperatures()
    except Exception:
        return None
    for nom in ("coretemp", "k10temp", "cpu_thermal", "zenpower"):
        if capteurs.get(nom):
            return round(capteurs[nom][0].current)
    return None


@outil(
    nom="get_system_stats",
    mcp_expose=True,
    description="Donne l'etat de la machine : temperature et usage du GPU, VRAM, "
                "usage CPU, RAM, espace disque. A utiliser pour 'ma temperature GPU', "
                "'ca va niveau perfs', 'combien de RAM utilisee', 'il reste combien "
                "de disque'. Reponds de facon courte selon ce qui est demande.",
)
def get_system_stats() -> str:
    parties = []

    try:
        import pynvml
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        temp = pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)
        util = pynvml.nvmlDeviceGetUtilizationRates(h).gpu
        mem = pynvml.nvmlDeviceGetMemoryInfo(h)
        vram = round(mem.used / mem.total * 100) if mem.total else 0
        pynvml.nvmlShutdown()
        parties.append(f"GPU {temp} degres, {util}% d'utilisation, VRAM a {vram}%")
    except Exception:
        parties.append("GPU indisponible (pilote NVIDIA ou pynvml absent)")

    try:
        import os
        import psutil
        from pathlib import Path
        cpu = round(psutil.cpu_percent(interval=0.3))
        memoire = psutil.virtual_memory()
        ram = round(memoire.percent)
        libre_ram = round(memoire.available / (1024 ** 3), 1)
        # Windows : disque C ; Linux : la partition du dossier personnel.
        disque = psutil.disk_usage("C:\\" if os.name == "nt" else str(Path.home()))
        libre = round(disque.free / (1024 ** 3))
        texte = f"CPU {cpu}%"
        temp_cpu = _temperature_cpu(psutil)
        if temp_cpu:
            texte += f" a {temp_cpu} degres"
        texte += f", RAM {ram}% ({libre_ram} Go disponibles), disque {libre} Go libres"
        parties.append(texte)
        batterie = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        if batterie is not None:
            etat = "sur secteur" if batterie.power_plugged else "sur batterie"
            parties.append(f"batterie {round(batterie.percent)}%, {etat}")
    except Exception:
        parties.append("stats systeme indisponibles")

    return ". ".join(parties) + "."
