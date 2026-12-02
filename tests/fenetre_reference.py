"""Test de référence de la fenêtre principale (tablemontage/fenetre.py), avant / après un remaniement.

    python tests/fenetre_reference.py capturer <ancien fenetre.py | -> <résultats.json> [scripts…]
    python tests/fenetre_reference.py comparer <avant.json> <après.json>

« capturer » ouvre des scripts dans la vraie fenêtre (hors écran) et note, à chaque étape : tout ce que la fenêtre
demande à ses éléments (panneau, timeline, aperçu, éditeur, onglet Fichiers, transport, son, lecteur : appels et
arguments), son journal, ses messages, son état (titre, barre d'état, progression, onglets Graphe / Commande /
Fichiers, boutons), les tâches qu'elle lance (arguments de ffmpeg et du lanceur) et les fichiers qu'elle écrit.
Les processus d'aperçu et d'export sont remplacés par des espions qui jouent des lignes de progression et un code
de fin choisis par le test ; les boîtes de dialogue (enregistrer, exporter, confirmer) répondent selon le scénario.
La lecture des scripts (le lanceur) est réelle. Scénarios : les films donnés (ouverture, tête de lecture, aperçu de
chaque durée, export de chaque format) et des scripts fabriqués pour chaque branche : commandes préparatoires,
entrée standard, erreur du script, compteurs d'images, textes à positions, enregistrements (réglages, lignes,
fichiers ouverts, échec), aperçu périmé, ouverture d'un autre script avec des fichiers ouverts.
Pour l'ancienne version : git show HEAD:tablemontage/fenetre.py > ancien.py. Tout se passe dans un dossier temporaire :
ni vos préférences, ni vos scripts ne sont touchés. Les résultats contiennent des noms de fichiers de vos films :
tests/sorties/ (exclu du dépôt).
"""
import ast
import dataclasses
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import types

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
BASE = os.path.join(tempfile.gettempdir(), "fenetre_reference")
DONNEES, TRAVAIL = os.path.join(BASE, "donnees"), os.path.join(BASE, "projets")
os.environ["TABLEMONTAGE_DONNEES"] = DONNEES

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QColor, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

# ───── les scripts fabriqués
FILM = '''import os
import subprocess

ICI = os.path.dirname(os.path.abspath(__file__))
# ── RÉGLAGES ─────────────────────
NOM = "essai"                   # le film @nom=Nom_du_fichier
IPS = 25                        # [1..60] @apercu=5
DUREE = 4.0                     # s · durée du bloc @Bloc.duree
DEBUT = 1.0                     # @Bloc.debut
CLAP = 12.0                     # @Repères.marque
PLANS = [(0.0, 2.0), (2.5, 4.0)]    # @Plans.intervalles
TEXTE = "Bonjour"               # @Titre.texte
POS = (640, 360)                # @Titre.position
# ── FIN RÉGLAGES ─────────────────
VERS = open(os.path.join(ICI, "vers.txt"), encoding="utf-8").read()
NOTES = open(os.path.join(ICI, "notes.txt"), encoding="utf-8").read()
subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=d={DUREE + DEBUT}:r={IPS}:s=64x64",
                "-t", f"{DUREE + DEBUT}", os.path.join(ICI, "film.mp4")])
'''
SCRIPTS_FABRIQUES = {
    "film.py": FILM,
    "bom.py": FILM,        # écrit avec BOM et fins de ligne Windows
    "prep.py": ('import subprocess\nsubprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=d=2", "piste.wav"])\n'
                'subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=3", "-i", "piste.wav", "-t", "3", '
                '"film.mp4"])\n'),
    "stdin.py": ('import subprocess\nsubprocess.run(["ffmpeg", "-i", "-", "-f", "wav", "prep.wav"])\n'
                 'subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=3", "-t", "3", "film.mp4"])\n'),
    "existe.py": ('import subprocess\nopen("prep.wav", "wb").close()\n'
                  'subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=d=2", "prep.wav"])\n'
                  'subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=3", "-t", "3", "film.mp4"])\n'),
    "sansffmpeg.py": 'print("rien à monter")\n',
    "sansortie.py": 'import subprocess\nsubprocess.run(["ffmpeg", "-version"])\n',
    "erreur.py": ('import subprocess\nsubprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=3", "film.mp4"])\n'
                  'raise RuntimeError("le script plante")\n'),
    "compteurs1.py": ('import subprocess\nIPS = 30\nPAS_IMAGES = 2\nNB_IMAGES = 100\nNUMEROS_IMAGES = [1, 3, 5]\n'
                      'DEBUT_IMAGES = 2.5\nsubprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=3", "f.mp4"])\n'),
    "compteurs2.py": ('import subprocess\nIPS = 0\nPAS_IMAGES = 0\nNB_IMAGES = -4\nNUMEROS_IMAGES = [1, "a"]\n'
                      'DEBUT_IMAGES = True\nsubprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=3", "f.mp4"])\n'),
    "compteurs3.py": ('import subprocess\nIPS = 29.97\nPAS_IMAGES = True\nNB_IMAGES = 7\nNUMEROS_IMAGES = []\n'
                      'DEBUT_IMAGES = -1\nsubprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=3", "f.mp4"])\n'),
    "textes.py": ('import subprocess\n# ── RÉGLAGES\nW, H = 1280, 720\nTITRE = "T"  # @Titre.texte\nPOLICE = "Arial"  '
                  '# @Titre.police @Autre.police\nTAILLE = 40  # @Titre.taille\nCOULEUR = "#ffffff"  # @Titre.couleur\n'
                  'POS_TITRE = (100, 200)  # @Titre.position\nTITRE_DEBUT = 1.0  # @Titre.debut\nTITRE_FIN = 4.0  '
                  '# @Titre.fin\nPOS_AUTRE = [300.5, 400]  # @Autre.position\nAUTRE_DEBUT = 5.0  # @Autre.debut\n'
                  'POS_CALCULEE = (POS_TITRE[0] + 1, 5)  # @Calc.position\nPOS_SEULE = (7, 8)  # @position\n'
                  'POS_BOOL = (True, 2)  # @Bool.position\nPOS_TROIS = (1, 2, 3)  # @Trois.position\n'
                  'SANS_TEMPS = (9, 9)  # @Seul.position\n# ── FIN\n'
                  'subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=10:s=64x64", "o.mp4"])\n'),
    "tailles.py": ('import subprocess\n# ── RÉGLAGES\nW, H = True, 720\nP = (1, 2)  # @Un.position\n# ── FIN\n'
                   'subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=2", "o.mp4"])\n'),
    "tailles2.py": ('import subprocess\n# ── RÉGLAGES\nW, H = 640.0, 360\nP = (1, 2)  # @Un.position\n# ── FIN\n'
                    'subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=d=2", "o.mp4"])\n'),
}
ETAT = {}      # les réponses des boîtes de dialogue, choisies par le scénario


def ecrire_projets():
    shutil.rmtree(TRAVAIL, ignore_errors=True)
    os.makedirs(TRAVAIL)
    with open(os.path.join(TRAVAIL, "vers.txt"), "w", encoding="utf-8") as f:
        f.write("Frères humains\nqui après nous vivez\n")
    with open(os.path.join(TRAVAIL, "notes.txt"), "w", encoding="utf-8") as f:
        f.write("notes\n")
    for nom, texte in SCRIPTS_FABRIQUES.items():
        with open(os.path.join(TRAVAIL, nom), "wb") as f:
            if nom == "bom.py":
                f.write(b"\xef\xbb\xbf" + texte.replace("\n", "\r\n").encode("utf-8"))
            else:
                f.write(texte.encode("utf-8"))


# ───── ce qui est noté
def _lecteur_majuscule(s):
    return re.sub(r"(?<![A-Za-z0-9_])([a-zA-Z]):([\\/])", lambda m: m.group(1).upper() + ":" + m.group(2), s)


def masquer(s):
    """Ce qui change d'une exécution à l'autre sans être un écart : dossiers temporaires, heures, durées."""
    s = _lecteur_majuscule(s)               # « c:\… » et « C:\… » : le même dossier, selon d'où part le lancement
    for chemin in (_lecteur_majuscule(DONNEES), _lecteur_majuscule(TRAVAIL)):
        s = s.replace(chemin, "<>").replace(chemin.replace("\\", "/"), "<>")
    s = re.sub(r"\d{2}:\d{2}:\d{2}", "HH:MM:SS", s)
    s = re.sub(r"\d{2}/\d{2} \d{2}:\d{2}", "JJ/MM HH:MM", s)
    return re.sub(r"(?<=en )\d+(\.\d+)?(?= s)", "N", s)


def _txt(v):
    if isinstance(v, ast.AST):
        return "ast:" + ast.dump(v)
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        return type(v).__name__ + "(" + ", ".join(f"{c.name}={_txt(getattr(v, c.name))}"
                                                  for c in dataclasses.fields(v)) + ")"
    if isinstance(v, QColor):
        return "QColor" + v.name()
    if isinstance(v, float):
        return repr(round(v, 9))
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_txt(x) for x in v) + "]"
    if isinstance(v, (set, frozenset)):
        return "{" + ", ".join(sorted(_txt(x) for x in v)) + "}"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_txt(k)}: {_txt(x)}" for k, x in v.items()) + "}"
    if isinstance(v, str):
        return masquer(repr(v))
    return masquer(repr(v)) if not callable(v) else "<fonction>"


def _court(texte):
    """Un long texte devient son début et son empreinte (les écarts se voient par l'empreinte)."""
    return texte if len(texte) <= 300 else texte[:120] + "…#" + hashlib.sha1(texte.encode("utf-8")).hexdigest()[:12]


def empreinte(octets):
    return f"{len(octets)}:{hashlib.sha1(octets).hexdigest()[:16]}"


class Enregistreur:
    def __init__(self):
        self.log, self.pas = [], {}

    def noter(self, f, nom, **extra):
        self.pas[nom] = {"log": self.log, "etat": etat(f), **{k: _txt(v) for k, v in extra.items()}}
        self.log = []

    def appel(self, nom, *args, **kw):
        if nom == "timeline.set_sons":  # calculé dans un fil : l'ordre d'arrivée varie
            return
        self.log.append(_court(f"{nom} {_txt(args)} {_txt(kw) if kw else ''}"))


REC = Enregistreur()


def arbre_txt(arbre):
    lignes = []

    def visite(item, niveau):
        n = arbre.columnCount()
        lignes.append(masquer(f"{'  ' * niveau}{[item.text(c) for c in range(n)]} "
                              f"{[item.toolTip(c) for c in range(n)]} {item.isExpanded()}"))
        for k in range(item.childCount()):
            visite(item.child(k), niveau + 1)
    for i in range(arbre.topLevelItemCount()):
        visite(arbre.topLevelItem(i), 0)
    return lignes


def etat(f):
    p = f.progression
    return {"titre": masquer(f.windowTitle()), "barre": masquer(f.l_etat.text()), "apercu": masquer(f.l_apercu.text()),
            "progression": [p.isVisibleTo(f), p.minimum(), p.maximum(), p.value()],
            "actions": [f.a_enregistrer.isEnabled(), f.a_arreter.isEnabled(), f.a_exporter.isEnabled()],
            "onglets": [f.onglets.tabText(i) for i in range(f.onglets.count())], "courant": f.onglets.currentIndex(),
            "journal": masquer(f.journal.toPlainText()).split("\n"),
            "commande": masquer(f.texte_commande.toPlainText()).split("\n"),
            "graphe": arbre_txt(f.arbre), "fichiers": arbre_txt(f.fichiers),
            "editeur": empreinte(f.editeur.texte().encode("utf-8")), "tete": round(f.timeline.tete(), 6),
            "pas_image": round(f.timeline.pas_image, 9), "script": masquer(f.chemin or ""),
            "bulle": masquer(f._bulle.text()) if hasattr(f, "_bulle") else None, "mode": f.mode_apercu.currentIndex()}


# ───── les espions
def espionner(objet, prefixe, noms, remplacer=False):
    for nom in noms:
        origine = getattr(objet, nom)

        def enveloppe(*a, _o=origine, _n=f"{prefixe}.{nom}", **k):
            REC.appel(_n, *a, **k)
            return None if remplacer else _o(*a, **k)
        setattr(objet, nom, enveloppe)


class TacheEspion:
    """Une tâche. La lecture du script (lanceur, « capture ») est réelle ; les autres (aperçu, export) ne lancent rien :
    elles jouent les lignes et le code de fin du scénario. « arreter » termine comme un processus tué."""
    vivantes = 0
    comportements = []         # [(lignes [(texte, erreur)], code ou None : reste en cours)]

    @staticmethod
    def creer(vraie):
        class Espion(vraie):
            def __init__(self, args, cwd=None, env=None, parent=None):
                super().__init__(args, cwd=cwd, env=env, parent=parent)
                self._faux, self._vivante = False, False

            def lancer(self):
                args = [str(a) for a in self.args]
                if "capture" in args[:6]:
                    return super().lancer()
                self._faux, self._vivante = True, True
                TacheEspion.vivantes += 1
                REC.appel("tâche", args, cwd=str(self.cwd))
                comportement = TacheEspion.comportements.pop(0) if TacheEspion.comportements else ([], 0)
                QTimer.singleShot(0, lambda: self._jouer(comportement))
                return None

            def _jouer(self, comportement):
                lignes, code = comportement
                for texte, err in lignes:
                    self.ligne.emit(texte, err)
                if code is not None:
                    self._terminer(code)

            def _terminer(self, code):
                if self._vivante:
                    self._vivante = False
                    TacheEspion.vivantes -= 1
                    self.fini.emit(code)

            def arreter(self):
                if not self._faux:
                    return super().arreter()
                self.arretee = True
                if self._vivante:
                    QTimer.singleShot(0, lambda: self._terminer(1))
                return None

            def en_cours(self):
                return self._vivante if self._faux else super().en_cours()
        return Espion


def patcher_qt(module):
    def question(*a, **k):
        REC.appel("QMessageBox.question", a[1:3])
        return ETAT.get("question", QMessageBox.Discard)

    def avertir(*a, **k):
        REC.appel("QMessageBox.warning", a[1:3])
        return QMessageBox.Ok

    def executer(self):
        REC.appel("QMessageBox.exec", self.windowTitle(), self.text(), [b.text() for b in self.buttons()])
        return 0

    def bouton(self):
        return next((b for b in self.buttons() if b.text() == ETAT.get("boite")), None)

    def enregistrer_sous(parent, titre, depart, filtres, initial):
        REC.appel("QFileDialog.getSaveFileName", titre, depart, filtres.split(";;"), initial)
        cle, chemin = ETAT["export"]
        if chemin is None:
            return "", ""
        return chemin, next(f for f in filtres.split(";;") if f.startswith(module.ffmpeg_analyse.FORMATS[cle][0]))
    QMessageBox.question = staticmethod(question)
    QMessageBox.warning = staticmethod(avertir)
    QMessageBox.exec = executer
    QMessageBox.clickedButton = bouton
    QFileDialog.getSaveFileName = staticmethod(enregistrer_sous)


def ouvrir_session(module, chemin=None):
    shutil.rmtree(DONNEES, ignore_errors=True)
    os.makedirs(DONNEES)
    TacheEspion.comportements.clear()
    f = module.Fenetre(None)
    f.resize(1500, 920)
    f.show()
    espionner(f, "fenetre", ("_journal", "_etat", "_message", "_progresser"))
    espionner(f.timeline, "timeline", ("set_bloc", "set_analyse", "set_sons", "set_medias", "set_apercu", "set_calcul"))
    espionner(f.vue, "vue", ("set_textes", "set_taille_film", "set_apercu_present"))
    espionner(f.panneau, "panneau", ("afficher",))
    espionner(f.editeur, "editeur", ("charger", "set_reglages", "suivre", "set_erreur", "remplacer_valeurs"))
    espionner(f.fichiers, "fichiers", ("afficher",))
    espionner(f.transport, "transport", ("set_ips", "set_temps"))
    espionner(f.calcul_son, "son", ("lancer",))
    espionner(f.surveillant_fichiers, "surveillant", ("addPaths", "addPath", "removePath"))
    espionner(f.lecteur, "lecteur", ("setSource", "setPosition", "play", "pause", "stop"), remplacer=True)
    if chemin:
        f.ouvrir(chemin)
    return f


def fermer(f):
    ETAT["question"] = QMessageBox.Discard
    f.close()
    f.deleteLater()
    QTest.qWait(40)


# ───── attendre
def attendre(condition, secondes=90):
    fin = time.time() + secondes
    while time.time() < fin:
        QTest.qWait(25)
        if condition():
            return
    raise TimeoutError("la fenêtre n'a pas fini")


def repos(f):
    """Plus de minuteur actif, de lecture de script ni de tâche en cours."""
    QTest.qWait(60)
    attendre(lambda: not any(t.isActive() for t in (f._t_ecriture, f._t_analyse, f._t_capture, f._t_rechargement))
             and not any(f._captures.values()) and TacheEspion.vivantes == 0)
    QTest.qWait(60)


# ───── les scénarios
def apercu(f, nom, mode, tete, comportements, arreter=False):
    f.timeline.deplacement.emit(tete)
    f.mode_apercu.setCurrentIndex(mode)
    TacheEspion.comportements = list(comportements)
    f.lancer_apercu()
    if arreter:                             # on attend que l'aperçu soit lancé, puis on l'arrête
        attendre(lambda: TacheEspion.vivantes > 0)
        QTest.qWait(80)
        f.arreter()
    repos(f)
    REC.noter(f, nom)


PROGRES = [("frame=3", False), ("out_time_us=1500000", False), ("out_time_us=N/A", False), ("speed=2x", False),
           ("[libx264] avertissement", True), ("out_time_us=4000000", False), ("progress=end", False)]


def scenario_film(module, chemin, nom):
    f = ouvrir_session(module, chemin)
    repos(f)
    REC.noter(f, f"{nom} / ouvert")
    duree = f.timeline.duree()
    for k, fraction in enumerate((0.0, 0.2, 0.5, 0.97, 1.5)):
        f.timeline.deplacement.emit(duree * fraction)
        QTest.qWait(30)
        REC.noter(f, f"{nom} / tête {k}")
    for mode, fraction in ((0, 0.0), (3, 0.8)):
        apercu(f, f"{nom} / aperçu mode {mode} à {fraction}", mode, duree * fraction, [(PROGRES, 0)])
    apercu(f, f"{nom} / aperçu en échec", 1, duree * 0.1, [(PROGRES[:3], 1)])
    apercu(f, f"{nom} / aperçu arrêté", 2, duree * 0.1, [(PROGRES[:2], None)], arreter=True)
    scenario_export(module, f, nom)
    fermer(f)


def exporter(f, nom, cle, chemin, comportements, boite=None):
    ETAT["export"], ETAT["boite"] = (cle, chemin), boite
    TacheEspion.comportements = list(comportements)
    f.lancer_export()
    repos(f)
    REC.noter(f, nom)


def scenario_export(module, f, nom, avec_modif=False):
    dossier = os.path.join(TRAVAIL, "exports")
    for cle in module.ffmpeg_analyse.FORMATS:
        exporter(f, f"{nom} / export {cle}", cle, os.path.join(dossier, f"film_{cle}.mp4"), [(PROGRES, 0)])
    exporter(f, f"{nom} / export annulé", "script", None, [])
    exporter(f, f"{nom} / export en échec", "mkv", os.path.join(dossier, "echec"), [(PROGRES[:2], 1)])
    exporter(f, f"{nom} / export sans extension", "webm", os.path.join(dossier, "autre.mp4"), [(PROGRES[:1], 0)])
    ETAT["export"], ETAT["boite"] = ("h265", os.path.join(dossier, "arrete.mp4")), None
    TacheEspion.comportements = [(PROGRES[:2], None)]
    f.lancer_export()
    QTest.qWait(150)
    REC.noter(f, f"{nom} / export en cours")
    f.lancer_export()                      # un export est en cours : rien ne se passe
    f.arreter()
    repos(f)
    REC.noter(f, f"{nom} / export arrêté")
    if avec_modif:
        for boite in ("Enregistrer et exporter", "Exporter sans enregistrer", "Annuler"):
            curseur = f.editeur.textCursor()
            curseur.movePosition(QTextCursor.End)
            curseur.insertText(f"\n# modif {boite}\n")
            exporter(f, f"{nom} / export avec modification : {boite}", "script",
                     os.path.join(dossier, "modif.mp4"), [(PROGRES[:3], 0)], boite)
            repos(f)


def scenario_simple(module, nom, comportements=None, mode=0):
    """Un script fabriqué : ouverture, tête, aperçu."""
    f = ouvrir_session(module, os.path.join(TRAVAIL, nom))
    repos(f)
    REC.noter(f, f"{nom} / ouvert")
    for k, t in enumerate((0.0, 1.5, 2.5, 5.0, 9.0)):
        f.timeline.deplacement.emit(t)
        QTest.qWait(30)
        REC.noter(f, f"{nom} / tête {k}")
    apercu(f, f"{nom} / aperçu", mode, 1.0, comportements or [(PROGRES[:2], 0), (PROGRES, 0)])
    apercu(f, f"{nom} / aperçu en fin de film", 1, 10000.0, [(PROGRES[:2], 0), (PROGRES, 0)])
    apercu(f, f"{nom} / aperçu en échec", mode, 0.0, [(PROGRES[:2], 3), (PROGRES, 0)])
    apercu(f, f"{nom} / aperçu étape 2 en échec", mode, 0.0, [(PROGRES[:2], 0), (PROGRES[:1], 7)])
    ETAT["export"], ETAT["boite"] = ("script", os.path.join(TRAVAIL, "exports", f"{nom}.mp4")), None
    TacheEspion.comportements = [(PROGRES[:2], 0)]
    f.lancer_export()
    repos(f)
    REC.noter(f, f"{nom} / export")
    fermer(f)


def modifier_texte(f, ajout):
    curseur = f.editeur.textCursor()
    curseur.movePosition(QTextCursor.End)
    curseur.insertText(ajout)


def scenario_enregistrements(module):
    dossier = os.path.join(TRAVAIL, "film.py")
    f = ouvrir_session(module, dossier)
    repos(f)
    REC.noter(f, "film / ouvert")
    f.timeline.deplacement.emit(1.5)
    REC.noter(f, "film / tête", retour=None)

    def enregistrer(nom):
        retour = f.enregistrer()
        QTest.qWait(40)
        with open(dossier, "rb") as fichier:
            REC.noter(f, f"enregistrer / {nom}", retour=retour, fichier=empreinte(fichier.read()))

    def changer(nom, changements):
        f.panneau.modifie.emit(changements)
        repos(f)

    enregistrer("rien à enregistrer")
    changer("un réglage", {"DUREE": 6.5})
    enregistrer("un réglage")
    changer("deux réglages", {"DEBUT": 2.0, "CLAP": 13.5})
    enregistrer("deux réglages")
    changer("liste et texte", {"PLANS": [(0.5, 2.0), (2.5, 4.5)], "TEXTE": "Salut « là »"})
    enregistrer("liste et texte")
    modifier_texte(f, "\n# une ligne ajoutée\n")
    repos(f)
    enregistrer("une autre ligne")
    texte = f.editeur.texte().replace("# une ligne ajoutée", "# deux\n# lignes\n# ajoutées").replace("CLAP = 13.5", "CLAP = 1")
    f.editeur.setPlainText(texte)
    repos(f)
    enregistrer("plusieurs lignes et un réglage tapé")
    f.editeur.setPlainText("\n".join(f.editeur.texte().split("\n")[:-3]) + "\n")
    repos(f)
    enregistrer("lignes supprimées")
    changer("réglage et ligne", {"IPS": 30})
    modifier_texte(f, "# fin\n")
    repos(f)
    enregistrer("réglage et ligne")
    f.panneau.modifie.emit({"IPS": "pas un nombre", "DEBUT": 3.0})
    repos(f)
    enregistrer("un texte à la place d'un nombre")
    changer("remise", {"IPS": 25})
    enregistrer("remise")

    # fichiers ouverts dans des onglets
    for nom in ("vers.txt", "notes.txt"):
        f._ouvrir_fichier(os.path.join(TRAVAIL, nom), True)
    REC.noter(f, "fichiers / ouverts")
    editeur_vers = f._editeurs_fichiers[os.path.join(TRAVAIL, "vers.txt")]
    editeur_notes = f._editeurs_fichiers[os.path.join(TRAVAIL, "notes.txt")]
    for ed in (editeur_vers,):
        curseur = ed.texte.textCursor()
        curseur.movePosition(QTextCursor.End)
        curseur.insertText("vers ajouté\n")
    enregistrer("un fichier modifié, script intact")
    apercu(f, "fichiers / aperçu puis périmé", 0, 0.0, [(PROGRES[:2], 0)])
    for ed in (editeur_vers, editeur_notes):
        curseur = ed.texte.textCursor()
        curseur.movePosition(QTextCursor.End)
        curseur.insertText("encore\n")
    modifier_texte(f, "# et le script\n")
    enregistrer("deux fichiers et le script")
    repos(f)
    REC.noter(f, "fichiers / après enregistrement")
    curseur = editeur_notes.texte.textCursor()
    curseur.movePosition(QTextCursor.End)
    curseur.insertText("échec\n")
    origine = module.EditeurFichier.enregistrer

    def echouer(self):
        if self.chemin.endswith("notes.txt"):
            raise OSError("disque plein (essai)")
        return origine(self)
    module.EditeurFichier.enregistrer = echouer
    curseur = editeur_vers.texte.textCursor()
    curseur.movePosition(QTextCursor.End)
    curseur.insertText("autre\n")
    try:
        enregistrer("un fichier en échec")
    finally:
        module.EditeurFichier.enregistrer = origine
    enregistrer("fichiers enfin enregistrés")

    # le premier fichier en échec : le second doit tout de même être enregistré
    for ed in (editeur_vers, editeur_notes):
        curseur = ed.texte.textCursor()
        curseur.movePosition(QTextCursor.End)
        curseur.insertText("premier en échec\n")

    def echouer_premier(self):
        if self.chemin.endswith("vers.txt"):
            raise OSError("disque plein (essai)")
        return origine(self)
    module.EditeurFichier.enregistrer = echouer_premier
    try:
        enregistrer("le premier fichier en échec")
    finally:
        module.EditeurFichier.enregistrer = origine
    enregistrer("fichiers enregistrés après l'échec du premier")

    # un fichier enregistré alors que l'aperçu est à jour : il devient périmé
    apercu(f, "périmé / aperçu avant l'enregistrement d'un fichier", 0, 0.0, [(PROGRES[:2], 0)])
    curseur = editeur_vers.texte.textCursor()
    curseur.movePosition(QTextCursor.End)
    curseur.insertText("après aperçu\n")
    enregistrer("périmé / un fichier enregistré après un aperçu")
    # la même chose, relevée aussitôt (avant que la surveillance des fichiers ne réécrive l'étiquette)
    apercu(f, "périmé / aperçu avant un second enregistrement", 0, 0.0, [(PROGRES[:2], 0)])
    curseur = editeur_vers.texte.textCursor()
    curseur.movePosition(QTextCursor.End)
    curseur.insertText("encore après aperçu\n")
    retour = f.enregistrer()
    REC.noter(f, "périmé / étiquette juste après l'enregistrement d'un fichier", retour=retour)

    # le script lui-même en échec
    modifier_texte(f, "# échec\n")
    ecrire = module.fichier_texte.ecrire

    def echouer_script(*a, **k):
        raise OSError("accès refusé (essai)")
    module.fichier_texte.ecrire = echouer_script
    try:
        enregistrer("écriture du script en échec")
    finally:
        module.fichier_texte.ecrire = ecrire
    enregistrer("script enregistré après l'échec")

    # aperçu périmé de quatre façons
    apercu(f, "périmé / aperçu", 0, 0.0, [(PROGRES[:2], 0)])
    f._fichier_ouvert_change(os.path.join(TRAVAIL, "vers.txt"))
    REC.noter(f, "périmé / fichier lu modifié ailleurs")
    apercu(f, "périmé / aperçu 2", 0, 0.0, [(PROGRES[:2], 0)])
    f.recharger(demander=False)
    repos(f)
    REC.noter(f, "périmé / rechargé")
    apercu(f, "périmé / aperçu 3", 0, 0.0, [(PROGRES[:2], 0)])
    f.panneau.modifie.emit({"DUREE": 7.0})
    repos(f)
    REC.noter(f, "périmé / réglage changé")
    f.a_auto.setChecked(True)
    TacheEspion.comportements = [(PROGRES[:2], 0)]
    f.panneau.modifie.emit({"DUREE": 7.5})
    repos(f)
    REC.noter(f, "périmé / aperçu automatique")
    f.a_auto.setChecked(False)
    scenario_export(module, f, "film", avec_modif=True)

    # ouvrir un autre script, des fichiers étant ouverts dans des onglets
    for nom in ("vers.txt", "notes.txt"):
        f._ouvrir_fichier(os.path.join(TRAVAIL, nom), True)
    REC.noter(f, "ouvrir un autre / avant")
    f.ouvrir(os.path.join(TRAVAIL, "prep.py"))
    repos(f)
    REC.noter(f, "ouvrir un autre / après")
    fermer(f)

    # le BOM et les fins de ligne sont gardés
    chemin = os.path.join(TRAVAIL, "bom.py")
    f = ouvrir_session(module, chemin)
    repos(f)
    f.panneau.modifie.emit({"DUREE": 9.25})
    repos(f)
    retour = f.enregistrer()
    with open(chemin, "rb") as fichier:
        octets = fichier.read()
    REC.noter(f, "bom / enregistré", retour=retour, fichier=empreinte(octets), bom=octets[:3], crlf=b"\r\n" in octets)
    fermer(f)
    f = ouvrir_session(module)
    REC.noter(f, "sans script / ouverture")
    REC.noter(f, "sans script / enregistrer", retour=f.enregistrer())
    f.lancer_apercu()
    f.lancer_export()
    REC.noter(f, "sans script / aperçu et export")
    fermer(f)


# ───── la capture
def charger(source):
    module = types.ModuleType("tablemontage.fenetre")
    module.__package__, module.__file__ = "tablemontage", source
    with open(source, encoding="utf-8") as fichier:
        exec(compile(fichier.read(), source, "exec"), module.__dict__)
    return module


def capturer(ancien, sortie, films):
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    if ancien == "-":
        from tablemontage import fenetre as module
    else:
        __import__("tablemontage")      # le paquet doit exister avant le module chargé à la main
        module = charger(ancien)
    from tablemontage.taches import Tache
    module.Tache = TacheEspion.creer(Tache)
    for nom in ("fenetre_apercu", "fenetre_export"):     # les parties de la fenêtre qui lancent des tâches
        if ancien == "-":
            __import__("tablemontage." + nom)
            sys.modules["tablemontage." + nom].Tache = module.Tache
    patcher_qt(module)
    ecrire_projets()
    REC.pas.clear()
    for chemin in films:
        scenario_film(module, chemin, os.path.splitext(os.path.basename(chemin))[0][:24])
    scenario_enregistrements(module)
    for nom in SCRIPTS_FABRIQUES:
        if nom not in ("film.py", "bom.py"):
            scenario_simple(module, nom, mode=1 if nom == "prep.py" else 0)
    with open(sortie, "w", encoding="utf-8") as f:
        json.dump(REC.pas, f, ensure_ascii=False, indent=0, sort_keys=True)
    print(f"capturé : {len(REC.pas)} étapes, {sum(len(p['log']) for p in REC.pas.values())} appels notés → {sortie}")


def comparer(avant, apres):
    with open(avant, encoding="utf-8") as f:
        a = json.load(f)
    with open(apres, encoding="utf-8") as f:
        b = json.load(f)
    ecarts = []
    for etape in sorted(set(a) | set(b)):
        x, y = a.get(etape), b.get(etape)
        if x == y:
            continue
        if x is None or y is None:
            ecarts.append(f"{etape} : étape présente d'un seul côté")
            continue
        for cle in sorted(set(x) | set(y)):
            if x.get(cle) == y.get(cle):
                continue
            u, v = x.get(cle), y.get(cle)
            if isinstance(u, dict) and isinstance(v, dict):
                for sous in sorted(set(u) | set(v)):
                    if u.get(sous) != v.get(sous):
                        ecarts.append(f"{etape} | {cle}.{sous} : {_premier(u.get(sous), v.get(sous))}")
            else:
                ecarts.append(f"{etape} | {cle} : {_premier(u, v)}")
    for e in ecarts[:25]:
        print("ÉCART", e)
    print(f"{len(a)} étapes comparées : " + ("IDENTIQUE" if not ecarts else f"{len(ecarts)} écart(s)"))
    return 1 if ecarts else 0


def _premier(u, v):
    if isinstance(u, list) and isinstance(v, list):
        for k in range(max(len(u), len(v))):
            if (u[k] if k < len(u) else None) != (v[k] if k < len(v) else None):
                return f"[{k}] avant {str(u[k] if k < len(u) else None)[:200]!r} / après {str(v[k] if k < len(v) else None)[:200]!r}"
    return f"avant {str(u)[:200]!r} / après {str(v)[:200]!r}"


FILMS = [
    os.path.join(RACINE, "tests", "scripts", "essai_timeline.py"),
    os.path.join(os.path.expanduser("~"), "OneDrive", "Documents", "sites web", "ffmpeg", "2009", "2009 film.py"),
    os.path.join(os.path.expanduser("~"), "tools", "ProjetsBlender", "pont_cartoon", "monter_film.py"),
    os.path.join(os.path.expanduser("~"), "OneDrive", "Documents", "sites web", "ffmpeg",
                 "Balade des pendus -- François Villon", "Balade des pendus contemporain film - table.py"),
]

if __name__ == "__main__":
    commande, *args = sys.argv[1:] or [""]
    if commande == "capturer" and len(args) >= 2:
        capturer(args[0], args[1], args[2:] or [c for c in FILMS if os.path.exists(c)])
    elif commande == "comparer" and len(args) == 2:
        sys.exit(comparer(*args))
    else:
        sys.exit(__doc__)
