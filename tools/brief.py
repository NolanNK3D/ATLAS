"""Brief de la journee en un seul outil : heure, meteo, soleil, agenda du jour, rappels,
deadlines et apercu des mails. Chaque morceau est facultatif (un connecteur absent ou
en panne n'empeche pas le reste)."""
from core.registre import outil
from tools.mail import _mail_configure, lire_mails
from tools.meteo import meteo
from tools.temps import heure_et_date


def _deadlines():
    from tools.loopstr import deadlines_brief
    return deadlines_brief()


def _contenus():
    from tools.suivi import contenus_du_brief
    return contenus_du_brief()


@outil(
    nom="faire_brief",
    description="Fait le brief de la journee : heure, meteo, coucher du soleil, agenda du "
                "jour, rappels, mails. Pour 'fais-moi un brief', 'mon briefing', 'ma "
                "journee', 'qu'est-ce qui m'attend aujourd'hui'. Resume en quelques phrases "
                "parlees, puis propose de lire un mail.",
    lent=True,
    phrase_attente="D'accord, je te prepare ton brief, un instant.",
)
def faire_brief() -> str:
    """Brief du moment. Les sources sont interrogees EN PARALLELE (en serie : 35 s,
    surtout l'agenda Google et la boite mail) ; l'ordre de lecture reste fixe."""
    from concurrent.futures import ThreadPoolExecutor

    from tools.agenda import get_events
    from tools.meteo import soleil
    from tools.rappels import lister_rappels
    sources = [heure_et_date, meteo, soleil, lambda: get_events("aujourd'hui"),
               lister_rappels, _deadlines, _contenus]
    if _mail_configure():
        sources.append(lambda: lire_mails(5))

    def sur(appel):
        try:
            return appel()
        except Exception:
            return ""

    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        textes = list(pool.map(sur, sources))
    # Un connecteur non configure ne merite pas une phrase dans le brief.
    return " ".join(t for t in textes
                    if t and "configure" not in t and "n'accede pas" not in t)
