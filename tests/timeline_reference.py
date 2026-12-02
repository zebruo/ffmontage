"""Test de référence de la timeline (avant / après un remaniement de timeline.py).

    python tests/timeline_reference.py figer <script.py> <dossier d'état>
        ouvre le script dans la table (variable TABLEMONTAGE_DONNEES obligatoire : préférences séparées), attend que
        la timeline soit remplie et enregistre ce que la fenêtre lui a donné (bloc, analyse, sons, médias, vignettes)
    python tests/timeline_reference.py capturer <dossier d'état> <dossier de sortie>
        recharge cet état dans une timeline seule et enregistre ses dessins (PNG) et ses réponses (resultats.json) :
        survol de toute la surface (bulle d'aide, curseur), gestes de glissement (sans touche, Maj, Alt), clics,
        touches de la tête, blocs actifs
    python tests/timeline_reference.py comparer <sortie avant> <sortie après>
        dessins identiques au pixel près, réponses identiques ; code de sortie 1 sinon

Seules les fonctions publiques de la timeline sont utilisées (set_bloc, set_analyse, set_sons, set_medias…, souris et
clavier) : les noms internes peuvent changer sans casser le test. Les états figés contiennent des données des films
(noms, vignettes) : ils restent en local (.gitignore), jamais dans le dépôt.
"""
import json
import os
import pickle
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

LARGEUR, HAUTEUR_VUE = 1400, 700


# ───── figer
def figer(script, dossier):
    if not os.environ.get("TABLEMONTAGE_DONNEES"):
        sys.exit("TABLEMONTAGE_DONNEES doit pointer vers un dossier de test (les préférences de l'utilisateur ne "
                 "doivent pas être touchées)")
    from tablemontage import timeline as module_timeline
    appels = {}
    for nom in ("set_bloc", "set_analyse", "set_sons", "set_medias"):
        origine = getattr(module_timeline.Timeline, nom)

        def espion(self, *args, _origine=origine, _nom=nom):
            appels[_nom] = args
            return _origine(self, *args)
        setattr(module_timeline.Timeline, nom, espion)

    from tablemontage.application import _palette_sombre
    from tablemontage.fenetre import Fenetre
    app = QApplication([])
    app.setStyle("Fusion")
    app.setPalette(_palette_sombre())
    fenetre = Fenetre(os.path.abspath(script))
    fenetre.resize(1920, 1035)
    fenetre.show()
    attente = {"n": 0}

    def verifier():
        attente["n"] += 1
        sons = appels.get("set_sons", ([],))[0]
        complet = {"set_bloc", "set_analyse", "set_medias"} <= set(appels) and sons
        if complet or attente["n"] > 120:
            QTimer.singleShot(1500, terminer)       # un dernier set_* éventuel
        else:
            QTimer.singleShot(500, verifier)

    def terminer():
        os.makedirs(os.path.join(dossier, "vignettes"), exist_ok=True)
        medias, courbes, transitions = appels.get("set_medias", ([], [], []))
        for k, m in enumerate(medias):
            if m.get("vignette") and os.path.exists(m["vignette"]):
                copie = os.path.join(dossier, "vignettes", f"{k}.png")
                shutil.copyfile(m["vignette"], copie)
                m["vignette"] = os.path.abspath(copie)
        etat = {"bloc": appels["set_bloc"][0], "analyse": appels.get("set_analyse", ([], None, {})),
                "sons": appels.get("set_sons", ([],))[0], "medias": (medias, courbes, transitions),
                "pas_image": fenetre.timeline.pas_image, "script": os.path.basename(script)}
        with open(os.path.join(dossier, "etat.pickle"), "wb") as f:
            pickle.dump(etat, f)
        print(f"figé : {len(etat['bloc'].tous)} réglages, {len(etat['sons'])} sons, {len(medias)} médias, "
              f"{len(courbes)} courbes, {len(transitions)} transitions → {dossier}")
        app.quit()
    QTimer.singleShot(2000, verifier)
    app.exec()


# ───── capturer
class Bulles:
    """Remplace QToolTip dans timeline.py : on note le texte au lieu de l'afficher."""
    dernier = None

    @classmethod
    def showText(cls, pos, texte, widget=None, *args):
        cls.dernier = texte

    @classmethod
    def hideText(cls):
        cls.dernier = None


def capturer(dossier_etat, sortie):
    from tablemontage import reglages
    from tablemontage import timeline as module_timeline
    module_timeline.QToolTip = Bulles
    with open(os.path.join(dossier_etat, "etat.pickle"), "rb") as f:
        etat = pickle.load(f)
    os.makedirs(sortie, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    zone = QScrollArea()
    zone.setWidgetResizable(True)
    zone.resize(LARGEUR, HAUTEUR_VUE)
    t = module_timeline.Timeline()
    zone.setWidget(t)
    zone.show()
    bloc = etat["bloc"]
    t.set_recalcul(lambda rempl: reglages.recalculer(bloc, rempl))
    emis = []
    # repr en plus du JSON : le JSON écrit pareil un tuple et une liste, repr les distingue
    t.modifie.connect(lambda d: emis.append(["modifie", _json(d), repr(dict(sorted(d.items())))]))
    t.choisi.connect(lambda nom, k: emis.append(["choisi", nom, k]))
    t.deplacement.connect(lambda v: emis.append(["deplacement", round(v, 6)]))
    res = {"script": etat["script"]}

    def charger():
        t.set_bloc(bloc)
        t.set_analyse(*etat["analyse"])
        t.set_sons(etat["sons"])
        t.set_medias(*etat["medias"])
        t.pas_image = etat["pas_image"]
        t.set_tete(0.0)
        t.set_surbrillance([])
        t.set_calcul(None, None, None)
        t.set_apercu(None, None)
        app.processEvents()

    def image(nom):
        app.processEvents()
        t.grab().save(os.path.join(sortie, nom + ".png"))

    def souris(genre, x, y, bouton=Qt.NoButton, boutons=Qt.NoButton, mods=Qt.NoModifier):
        pos = QPointF(x, y)
        QApplication.sendEvent(t, QMouseEvent(genre, pos, t.mapToGlobal(pos), bouton, boutons, mods))

    charger()
    duree = t.duree()
    res["duree"] = round(duree, 6)
    res["couleurs"] = {n: c.name() for n, c in sorted(t.couleurs_reglages().items())}
    res["taille"] = [t.width(), t.height(), t.minimumHeight()]

    # 1. dessins
    for k, f in enumerate((0.0, 0.37, 0.81)):
        t.set_tete(round(duree * f, 3))
        image(f"dessin_tete_{k}")
    noms = [r.nom for r in bloc.reglages][:3]
    t.set_surbrillance(noms)
    t.set_apercu(duree * 0.2, duree * 0.3)
    t.set_calcul(duree * 0.25, duree * 0.6, 0.42, "Export")
    image("dessin_surbrillance_apercu_calcul")
    charger()
    t.setMinimumWidth(LARGEUR * 3)                  # zoom ×3, défilé au milieu (en-têtes au bord visible)
    t.resize(LARGEUR * 3, t.height())
    zone.horizontalScrollBar().setValue(LARGEUR)
    image("dessin_zoom_defile")
    t.setMinimumWidth(0)
    zone.horizontalScrollBar().setValue(0)
    t.resize(zone.viewport().width(), t.height())
    charger()

    # 2. survol de toute la surface : bulle d'aide et curseur
    survol, cibles = [], []
    for y in range(2, t.height(), 5):
        ligne, prec = [], None
        for x in range(2, t.width(), 7):
            Bulles.dernier = None
            souris(QEvent.MouseMove, x, y)
            forme = int(t.cursor().shape().value) if t.testAttribute(Qt.WA_SetCursor) else -1
            cle = (Bulles.dernier, forme)
            ligne.append([x, Bulles.dernier, forme])
            if forme in (int(Qt.SizeHorCursor.value), int(Qt.OpenHandCursor.value)) and cle != prec:
                cibles.append((x, y))
            prec = cle
        survol.append([y, ligne])
    res["survol"] = survol

    # 3. gestes : un glissement depuis chaque début de zone déplaçable (une sur trois si elles sont nombreuses)
    gestes = []
    pas_cible = max(1, len(cibles) // 60)
    for k, (x, y) in enumerate(cibles[::pas_cible]):
        for dx, mods, nom_mods in ((23, Qt.NoModifier, ""), (-41, Qt.ShiftModifier, "Maj"),
                                   (67, Qt.AltModifier, "Alt"), (4, Qt.NoModifier, "petit")):
            charger()
            emis.clear()
            souris(QEvent.MouseButtonPress, x, y, Qt.LeftButton, Qt.LeftButton, mods)
            for etape in range(1, 6):
                souris(QEvent.MouseMove, x + dx * etape / 5, y, Qt.NoButton, Qt.LeftButton, mods)
            bulle_milieu = Bulles.dernier
            if k < 6 and nom_mods == "":
                image(f"glisse_{k}")
            souris(QEvent.MouseButtonRelease, x + dx, y, Qt.LeftButton, Qt.NoButton, mods)
            gestes.append({"x": x, "y": y, "dx": dx, "mods": nom_mods, "bulle": bulle_milieu, "emis": list(emis)})
    res["gestes"] = gestes

    # 4. clics hors des blocs (la tête suit), sur la règle et dans les rangées
    charger()
    clics = []
    for x, y in ((300, 5), (900, 12), (1200, 140), (700, t.height() - 8)):
        emis.clear()
        souris(QEvent.MouseButtonPress, x, y, Qt.LeftButton, Qt.LeftButton)
        souris(QEvent.MouseMove, x + 30, y, Qt.NoButton, Qt.LeftButton)
        souris(QEvent.MouseButtonRelease, x + 30, y, Qt.LeftButton, Qt.NoButton)
        clics.append({"x": x, "y": y, "emis": list(emis), "tete": round(t.tete(), 6)})
    res["clics"] = clics

    # 5. touches de la tête
    touches = []
    t.set_tete(10.0)
    for touche, mods in ((Qt.Key_Right, Qt.NoModifier), (Qt.Key_Right, Qt.ShiftModifier),
                         (Qt.Key_Left, Qt.ControlModifier), (Qt.Key_End, Qt.NoModifier), (Qt.Key_Home, Qt.NoModifier),
                         (Qt.Key_Left, Qt.NoModifier), (Qt.Key_A, Qt.NoModifier)):
        e = QKeyEvent(QEvent.KeyPress, touche, mods)
        touches.append([int(touche.value) if hasattr(touche, "value") else int(touche), t.touche_tete(e),
                        round(t.tete(), 6)])
    res["touches"] = touches

    # 6. blocs actifs et pistes à quelques instants
    pistes = sorted({nom for r in bloc.tous for nom, _ in r.etiquettes})
    instants = [round(duree * f, 3) for f in (0.01, 0.1, 0.33, 0.5, 0.77, 0.95)]
    res["actifs"] = {str(i): [[r.nom, k, c.name()] for r, k, c in t.actifs(i)] for i in instants}
    res["pistes_actives"] = {p: [t.piste_active(p, i) for i in instants] for p in pistes}

    with open(os.path.join(sortie, "resultats.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=0)
    print(f"capturé : {len(os.listdir(sortie)) - 1} dessins, {sum(len(l) for _, l in survol)} points de survol, "
          f"{len(gestes)} gestes → {sortie}")


def _json(v):
    return json.loads(json.dumps(v, default=lambda o: list(o) if isinstance(o, tuple) else str(o)))


# ───── comparer
def comparer(avant, apres):
    ecarts = []
    for nom in sorted(set(os.listdir(avant)) | set(os.listdir(apres))):
        a, b = os.path.join(avant, nom), os.path.join(apres, nom)
        if not (os.path.exists(a) and os.path.exists(b)):
            ecarts.append(f"{nom} : présent d'un seul côté")
        elif nom.endswith(".png"):
            ia, ib = QImage(a), QImage(b)
            if ia.size() != ib.size():
                ecarts.append(f"{nom} : taille {ia.width()}×{ia.height()} → {ib.width()}×{ib.height()}")
            elif ia != ib:
                n = sum(ia.pixel(x, y) != ib.pixel(x, y) for y in range(ia.height()) for x in range(ia.width()))
                ecarts.append(f"{nom} : {n} pixel(s) différent(s)")
        elif nom.endswith(".json"):
            ra, rb = (json.load(open(c, encoding="utf-8")) for c in (a, b))
            for cle in sorted(set(ra) | set(rb)):
                if ra.get(cle) != rb.get(cle):
                    ecarts.append(f"{nom} : « {cle} » diffère" + _premier_ecart(ra.get(cle), rb.get(cle)))
    print("\n".join(ecarts) if ecarts else "IDENTIQUE : dessins et réponses")
    return 1 if ecarts else 0


def _premier_ecart(a, b, chemin=""):
    if isinstance(a, list) and isinstance(b, list):
        for k, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return _premier_ecart(x, y, f"{chemin}[{k}]")
        return f" (longueur {len(a)} → {len(b)})"
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                return _premier_ecart(a.get(k), b.get(k), f"{chemin}.{k}")
    return f" ; {chemin} : {str(a)[:120]!r} → {str(b)[:120]!r}"


if __name__ == "__main__":
    commande, *args = sys.argv[1:] or [""]
    if commande == "figer" and len(args) == 2:
        figer(*args)
    elif commande == "capturer" and len(args) == 2:
        capturer(*args)
    elif commande == "comparer" and len(args) == 2:
        sys.exit(comparer(*args))
    else:
        sys.exit(__doc__)
