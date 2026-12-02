"""Test de référence de la coloration du script (editeur.ColorationPython) : l'ancienne version et la version actuelle
colorient les mêmes textes ; on compare, pour chaque ligne, l'état du bloc (chaîne sur plusieurs lignes) et chaque
morceau coloré (début, longueur, couleur, gras, italique).

    python tests/editeur_reference.py <ancien editeur.py> [dossier de scripts…]

L'ancien fichier se tire de Git (git show HEAD:tablemontage/editeur.py > ancien.py). Les textes : tous les scripts
Python des dossiers donnés, et des lignes fabriquées pour chaque branche (chaînes avec #, commentaires de bloc et de
section, bornes, étiquettes avec accents, noms de piste colorés, chaînes sur plusieurs lignes). Code de sortie 1 s'il y
a un écart. Aucun fichier n'est modifié.
"""
import glob
import importlib
import os
import sys
import types

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtGui import QColor, QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

FABRIQUES = {
    "chaînes": 'a = "un # dans une chaîne"  # le vrai commentaire\nb = \'x # y\' # autre\nc = f"{a!r}" + r"\\d" + b"\\xff"\n',
    "blocs": "# ── RÉGLAGES ───────\n# ── Titre ──\nA = 1  # [0..5] @Titre.texte\n# ── FIN RÉGLAGES ──\n#── collé\n",
    "étiquettes": ('TITRE = 1  # @Titre.debut @Poème.intervalles @nom=Un_nom,Deux @apercu=3 [1..2]\n'
                   'X = 2  # @fichier @dossier @Inconnu.fin @a.b.c @çà.x\nY = 3  # @\nZ = 4  # @@Titre.debut\n'),
    "bornes": "A = 1  # [0..10]\nB = 2  # [ -1.5 .. 2 ] et [3..4]\nC = 3  # [x..y]\n",
    "triples": ('"""Docstring\nsur plusieurs lignes # avec dièse\n"""\nx = 1\n\'\'\'autre\n\'\'\'\ny = """a""" + \'\'\'b\'\'\'\n'
                '"""ouvre\nencore\n"""  # et un commentaire\n# """ pas une chaîne\nz = "\\""""\n'),
    "nombres et mots": "if x1 and 3.5e-2 > .25 or 0xFF:\n    print(len(range(10)), self, None, True)\nFOO_BAR = BAZ2\n",
    "vides": "\n\n   \n#\n# \n",
    "tabulations": "\tx = 1\t# a\t@Titre.texte\n",
    "unicode": "é = 'ñ #'  # ça va ? @Poème.fin ① 😀\nnom = '😀' # @Titre.texte\n",
    "dièse collé": 'x = "a"# collé à la chaîne\ny = \'b\'#collé\nz = "a"\n',
    "dièse dans chaîne seule": "x = '#'\ny = \"#\" # z\nw = '#' '#'\n",
    "guillemets échappés": 'x = "a\\"b # c" # d\ny = \'a\\\'b # c\' # e\n',
}


def charger(source):
    module = types.ModuleType("tablemontage.editeur")
    module.__package__, module.__file__ = "tablemontage", source
    with open(source, encoding="utf-8") as f:
        exec(compile(f.read(), source, "exec"), module.__dict__)
    return module


def colorier(module, texte):
    doc = QTextDocument()
    coloration = module.ColorationPython(doc)
    coloration.couleurs_pistes = {"Titre": QColor("#ff0000"), "Poème": QColor("#00ff00"), "a": QColor("#0000ff")}
    doc.setPlainText(texte)
    coloration.rehighlight()
    lignes, bloc = [], doc.firstBlock()
    while bloc.isValid():
        morceaux = [(f.start, f.length, f.format.foreground().color().name(), int(f.format.fontWeight()),
                     f.format.fontItalic()) for f in bloc.layout().formats()]
        lignes.append((bloc.userState(), morceaux))
        bloc = bloc.next()
    return lignes


def principal(argv):
    if not argv:
        sys.exit(__doc__)
    QApplication.instance() or QApplication([])
    ancien = charger(argv[0])
    actuel = importlib.import_module("tablemontage.editeur")
    textes = dict(FABRIQUES)
    for dossier in argv[1:]:
        for chemin in sorted(glob.glob(os.path.join(dossier, "**", "*.py"), recursive=True)):
            if "sauvegardes" in chemin or "__pycache__" in chemin:
                continue
            with open(chemin, encoding="utf-8-sig", errors="replace") as f:
                textes[os.path.relpath(chemin, dossier)] = f.read().replace("\r\n", "\n")
    ecarts, lignes = [], 0
    for nom, texte in textes.items():
        a, b = colorier(ancien, texte), colorier(actuel, texte)
        lignes += len(a)
        if a != b:
            k = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y) if len(a) == len(b) else 0
            ecarts.append((nom, k, texte.split("\n")[k][:80] if k < len(texte.split("\n")) else "",
                           a[k] if k < len(a) else None, b[k] if k < len(b) else None))
    for nom, k, ligne, x, y in ecarts[:10]:
        print(f"ÉCART {nom} ligne {k + 1} : {ligne!r}\n   avant : {str(x)[:250]}\n   après : {str(y)[:250]}")
    print(f"{len(textes)} textes, {lignes} lignes colorées : " + ("IDENTIQUE" if not ecarts else f"{len(ecarts)} écart(s)"))
    return 1 if ecarts else 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
