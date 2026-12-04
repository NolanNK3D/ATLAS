/**
 * ATLAS <-> Google Agenda (gratuit, dans TON compte Google, sans cle d'API).
 *
 * Installation (5 minutes, une seule fois) :
 *  1. Ouvre https://script.google.com > « Nouveau projet », nomme-le « ATLAS Agenda ».
 *  2. Efface tout et colle ce fichier. Remplace CLE ci-dessous par un mot secret
 *     long (ex. 30 lettres et chiffres au hasard) ; garde-le pour config.yaml.
 *  3. « Deployer » > « Nouveau deploiement » > type « Application Web » :
 *       Executer en tant que : Moi ; Qui a acces : Tout le monde.
 *     Autorise l'acces a ton agenda quand Google le demande.
 *  4. Copie l'URL qui finit par /exec, puis dans config.yaml :
 *       agenda:
 *         script_url: "https://script.google.com/macros/s/.../exec"
 *         script_cle: "le-meme-mot-secret"
 * Sans la cle, le script ne repond rien : l'URL seule ne donne acces a rien.
 */
var CLE = "REMPLACE-MOI-PAR-UN-MOT-SECRET-LONG";

function doPost(e) {
  var r;
  try {
    var q = JSON.parse(e.postData.contents);
    if (!q || q.cle !== CLE || CLE.indexOf("REMPLACE") === 0) {
      r = { ok: false, erreur: "cle invalide" };
    } else if (q.action === "lister") {
      r = { ok: true, evenements: lister(new Date(q.debut), new Date(q.fin)) };
    } else if (q.action === "creer") {
      var ev = q.tout_jour
        ? CalendarApp.getDefaultCalendar().createAllDayEvent(q.titre, new Date(q.debut))
        : CalendarApp.getDefaultCalendar().createEvent(q.titre, new Date(q.debut), new Date(q.fin),
                                                        { description: q.description || "" });
      r = { ok: true, id: ev.getId() };
    } else if (q.action === "supprimer") {
      // On retrouve l'occurrence exacte (id + heure de debut). Un evenement
      // recurrent n'est jamais supprime : ce serait toute la serie.
      var cible = trouver(q.id, new Date(q.debut));
      if (!cible) { r = { ok: false, erreur: "evenement introuvable" }; }
      else if (cible.isRecurringEvent()) { r = { ok: false, erreur: "recurrent" }; }
      else { cible.deleteEvent(); r = { ok: true }; }
    } else {
      r = { ok: false, erreur: "action inconnue" };
    }
  } catch (err) {
    r = { ok: false, erreur: String(err) };
  }
  return ContentService.createTextOutput(JSON.stringify(r))
    .setMimeType(ContentService.MimeType.JSON);
}

function trouver(id, debut) {
  var avant = new Date(debut.getTime() - 60000), apres = new Date(debut.getTime() + 60000);
  var cals = CalendarApp.getAllCalendars();
  for (var i = 0; i < cals.length; i++) {
    if (!cals[i].isOwnedByMe()) continue;
    var evs = cals[i].getEvents(avant, apres);
    for (var j = 0; j < evs.length; j++) if (evs[j].getId() === id) return evs[j];
  }
  return null;
}

function lister(debut, fin) {
  var sortie = [];
  CalendarApp.getAllCalendars().forEach(function (cal) {
    if (cal.isHidden()) return;
    var modifiable = cal.isOwnedByMe();
    cal.getEvents(debut, fin).forEach(function (ev) {
      sortie.push({
        id: ev.getId(), titre: ev.getTitle(), agenda: cal.getName(),
        debut: ev.getStartTime().toISOString(), fin: ev.getEndTime().toISOString(),
        tout_jour: ev.isAllDayEvent(), modifiable: modifiable,
        recurrent: ev.isRecurringEvent()
      });
    });
  });
  return sortie;
}
