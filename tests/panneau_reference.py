"""Test de référence du panneau des réglages (avant / après un remaniement de panneau.py).

    python tests/panneau_reference.py capturer <dossier de sortie> <script.py>…
    python tests/panneau_reference.py comparer <sortie avant> <sortie après>

Pour chaque script (lu par reglages.lire, sans l'exécuter) : le dessin du panneau (PNG), l'état de chaque ligne (nom,
bulle d'aide, champ : valeur, bornes, décimales, pas, suffixe…), et ses réponses : chaque nombre changé, chaque curseur
tiré, chaque case cochée, chaque texte tapé (et une valeur Python invalide), une police, une couleur, un fichier
choisis, une position changée ; la mise à jour quand les valeurs du script changent ; la molette (elle fait défiler,
ne change rien). Seules les fonctions publiques du panneau (afficher, signal modifie) et ses widgets Qt sont utilisés.
Pour capturer avec une ancienne version : la charger comme module tablemontage.panneau avant d'appeler capturer.
Les captures contiennent des données des films : tests/sorties/ (exclu du dépôt).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QWheelEvent  # noqa: E402
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QColorDialog, QDoubleSpinBox,  # noqa: E402
                               QFileDialog, QFontComboBox, QLabel, QLineEdit, QPushButton, QSlider, QSpinBox,
                               QToolButton, QWidget)

SCRIPT_FABRIQUE = '''"""Toutes les sortes de champs du panneau."""
# ── RÉGLAGES ─────────────────────
NOM = "essai"                   # le film @nom=Nom_du_fichier
W, H = 1280, 720                # taille de l'image @nom=Largeur,Hauteur
IPS = 25                        # images par seconde [1..60] @apercu=10
ACTIF = True                    # une case à cocher
# ── Temps (secondes depuis le début ; ceci va dans la bulle)
DEBUT = 1.5                     # s · le début [0..10] @Bloc.debut
FIN = 7.25                      # @Bloc.fin
DUREE = FIN - DEBUT             # calculé
PAS = 0.125                     # sans bornes
PRECIS = 0.123456               # six décimales [0..1]
GRAND = -40000                  # entier sans bornes
COMPTE = 3                      # entier borné [0..5]
REPERE = 4.0                    # @Repères.marque
# ── Apparence : couleur, police, position
TEXTE = "Bonjour « là »"        # @Titre.texte
POLICE = "Georgia"              # @Titre.police
COULEUR = "#E6C898"             # @Titre.couleur
FONCE = "#202020"               # @couleur
GRIS = "#A0A0A0"                # clarté 63 % : texte noir sur la pastille @couleur
POSITION = (640, 360)           # @Titre.position
POSITION_LISTE = [10.6, 20.4]   # @position
# ── Fichiers — choix
FICHIER = "sons/musique.mp3"    # @fichier
DOSSIER = r"C:\\Données\\rendus"  # @dossier
CHEMIN_BRUT = r"a\\b"            # chaîne brute
# ── Listes
PLANS = [(0.0, 2.0), (2.5, 4.0)] # @Plans.intervalles
DICO = {"a": 1}                 # un dictionnaire
VIDE = ""                       # un texte vide
# ── FIN RÉGLAGES ─────────────────
TOTAL = 42                      # @resultat @nom=Total_trouvé
LISTE_FIN = [1, 2]              # @resultat
'''


def _decrire_widget(w):
    """L'état d'un widget de champ, en texte."""
    d = [type(w).__name__, w.toolTip()]
    if isinstance(w, QDoubleSpinBox):
        d += [w.value(), w.minimum(), w.maximum(), w.decimals(), w.singleStep(), w.suffix(), w.prefix()]
    elif isinstance(w, QSpinBox):
        d += [w.value(), w.minimum(), w.maximum(), w.singleStep(), w.suffix(), w.prefix()]
    elif isinstance(w, QSlider):
        d += [w.value(), w.minimum(), w.maximum()]
    elif isinstance(w, QCheckBox):
        d += [w.isChecked()]
    elif isinstance(w, QLineEdit):
        d += [w.text(), w.styleSheet(), w.property("valeur") if w.property("valeur") is None
              else str(w.property("valeur"))]
    elif isinstance(w, QFontComboBox):
        d += [w.currentFont().family()]
    elif isinstance(w, (QPushButton, QToolButton)):
        d += [w.text(), w.styleSheet(), str(w.property("valeur"))]
    elif isinstance(w, QLabel):
        d += [w.text(), w.styleSheet(), int(w.textInteractionFlags().value)]
    if isinstance(w, (QAbstractSpinBox, QSlider)) or isinstance(w, QFontComboBox):
        d += [int(w.focusPolicy().value)]
    return repr(d)


class Panneau:
    """Le panneau sous test, et ce qu'il émet."""

    def __init__(self, module):
        self.p = module.PanneauReglages()
        self.p.resize(440, 900)
        self.p.show()
        self.emis = []
        self.p.modifie.connect(lambda d: self.emis.append(repr(dict(sorted(d.items())))))

    def lignes(self):
        """[(nom, bulle, [widgets du champ])] dans l'ordre de la grille ; une section : (titre, bulle, [])."""
        grille = self.p.widget().layout()
        sortie = []
        for rang in range(grille.rowCount()):
            a = grille.itemAtPosition(rang, 0)
            b = grille.itemAtPosition(rang, 1)
            if a is None or a.widget() is None:
                continue
            nom = a.widget()
            if b is None or b is a:
                sortie.append((nom, []))
                continue
            champ = b.widget()
            enfants = [champ] + [w for w in champ.findChildren(QWidget) if w.isVisibleTo(champ)
                                 and isinstance(w, (QAbstractSpinBox, QSlider, QCheckBox, QLineEdit, QFontComboBox,
                                                    QPushButton, QToolButton, QLabel))]
            enfants = sorted(set(enfants), key=lambda w: (w.mapTo(champ, QPoint(0, 0)).x(), type(w).__name__))
            sortie.append((nom, enfants))
        return sortie

    def etat(self):
        return [[n.text(), n.toolTip(), n.styleSheet()] + [_decrire_widget(w) for w in ws] for n, ws in self.lignes()]


def capturer(sortie, scripts):
    from tablemontage import panneau as module
    from tablemontage import reglages
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    os.makedirs(sortie, exist_ok=True)
    QColorDialog.getColor = staticmethod(lambda *a, **k: QColor("#123456"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (os.path.abspath("tests/scripts/essai_timeline.py"), ""))
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: os.path.abspath("tests"))
    textes = [("fabrique", SCRIPT_FABRIQUE)] + [(os.path.basename(s), open(s, encoding="utf-8-sig").read()
                                                 .replace("\r\n", "\n")) for s in scripts]
    res = {}
    for k, (nom, texte) in enumerate(textes):
        bloc = reglages.lire(texte)
        base = os.path.abspath(".")
        t = Panneau(module)
        t.p.afficher(bloc, base)
        app.processEvents()
        r = res[f"{k} {nom}"] = {"etat": t.etat()}
        t.p.widget().grab().save(os.path.join(sortie, f"panneau_{k}.png"))
        r["gestes"] = _gestes(t, bloc, base, app)
        # mise à jour : les valeurs du script changent (mêmes réglages)
        changements = {g.nom: reglages.formater(_autre(g.valeur), g.source) for g in bloc.reglages
                       if g.modifiable and _autre(g.valeur) is not None}
        try:
            t.p.afficher(reglages.lire(reglages.remplacer(texte, changements)), base)
            app.processEvents()
            r["apres_mise_a_jour"] = t.etat()
        except ValueError as e:
            r["apres_mise_a_jour"] = "erreur : " + str(e)
        t.p.close()
    with open(os.path.join(sortie, "resultats.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=0)
    n = sum(len(r["gestes"]) for r in res.values())
    print(f"capturé : {len(textes)} panneaux, {n} gestes → {sortie}")


def _autre(v):
    if isinstance(v, bool):
        return not v
    if isinstance(v, int):
        return v + 1
    if isinstance(v, float):
        return round(v + 0.5, 3)
    if isinstance(v, str):
        return v + "2" if not v.startswith("#") else "#00FF00"
    if isinstance(v, (list, tuple)) and v and all(isinstance(x, (int, float)) for x in v):
        return type(v)(x + 1 for x in v)
    return None


def _gestes(t, bloc, base, app):
    """Chaque champ touché, l'un après l'autre (le panneau remis à l'état du script entre deux)."""
    gestes = []

    def noter(quoi):
        app.processEvents()
        gestes.append([quoi, list(t.emis), t.etat()[ligne] if ligne < len(t.etat()) else None])
        t.emis.clear()
        t.p.afficher(bloc, base)
        app.processEvents()

    for ligne, (nom, ws) in enumerate(t.lignes()):
        for w in ws:
            nom_w = f"{nom.text()} / {type(w).__name__}"
            if isinstance(w, QDoubleSpinBox):
                w.setValue(w.value() + w.singleStep() * 3)
                noter(nom_w + " +3 pas")
            elif isinstance(w, QSpinBox):
                w.setValue(w.value() + 2)
                noter(nom_w + " +2")
            elif isinstance(w, QSlider):
                w.setValue(min(w.maximum(), w.value() + 137))
                noter(nom_w + " +137")
            elif isinstance(w, QCheckBox):
                w.setChecked(not w.isChecked())
                noter(nom_w + " coché")
            elif isinstance(w, QLineEdit):
                for texte in (w.text() + "x", "[1, (2,", w.text()):
                    w.setText(texte)
                    w.editingFinished.emit()
                    noter(f"{nom_w} tape {texte!r}")
            elif isinstance(w, QFontComboBox):
                w.setCurrentFont(QFont("Arial"))
                noter(nom_w + " Arial")
            elif isinstance(w, (QPushButton, QToolButton)):
                w.click()
                noter(nom_w + " clic")
        # la molette sur un champ : le panneau défile, la valeur ne change pas
        for w in ws:
            if isinstance(w, (QAbstractSpinBox, QSlider, QFontComboBox)):
                t.p.verticalScrollBar().setValue(0)
                pos = QPointF(5, 5)
                QApplication.sendEvent(w, QWheelEvent(pos, w.mapToGlobal(pos), QPoint(0, 0), QPoint(0, -120),
                                                      Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
                gestes.append([f"{nom.text()} / molette", list(t.emis), t.p.verticalScrollBar().value(),
                               _decrire_widget(w)])
                t.emis.clear()
                break
    return gestes


def comparer(avant, apres):
    ecarts = []
    for nom in sorted(set(os.listdir(avant)) | set(os.listdir(apres))):
        a, b = os.path.join(avant, nom), os.path.join(apres, nom)
        if not (os.path.exists(a) and os.path.exists(b)):
            ecarts.append(f"{nom} : présent d'un seul côté")
        elif nom.endswith(".png"):
            ia, ib = QImage(a), QImage(b)
            if ia.size() != ib.size() or ia != ib:
                ecarts.append(f"{nom} : dessin différent ({ia.width()}×{ia.height()} → {ib.width()}×{ib.height()})")
        elif nom.endswith(".json"):
            ra, rb = (json.load(open(c, encoding="utf-8")) for c in (a, b))
            for cle in sorted(set(ra) | set(rb)):
                for partie in ("etat", "gestes", "apres_mise_a_jour"):
                    x, y = (ra.get(cle) or {}).get(partie), (rb.get(cle) or {}).get(partie)
                    if x != y:
                        k = next((i for i, (u, v) in enumerate(zip(x or [], y or [])) if u != v), None)
                        detail = f" ; [{k}] {str(x[k])[:200]!r} → {str(y[k])[:200]!r}" if k is not None else ""
                        ecarts.append(f"{cle} : « {partie} » diffère{detail}")
    print("\n".join(ecarts) if ecarts else "IDENTIQUE : dessins, états et réponses")
    return 1 if ecarts else 0


if __name__ == "__main__":
    commande, *args = sys.argv[1:] or [""]
    if commande == "capturer" and len(args) >= 1:
        QApplication([])
        capturer(args[0], args[1:])
    elif commande == "comparer" and len(args) == 2:
        sys.exit(comparer(*args))
    else:
        sys.exit(__doc__)
