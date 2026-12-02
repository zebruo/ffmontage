"""Test de référence de reglages.py : l'ancienne version et la version actuelle, côte à côte, sur les mêmes textes.

    python tests/reglages_reference.py <ancien reglages.py> [dossier de scripts…]

L'ancien fichier se tire de Git (git show HEAD:tablemontage/reglages.py > ancien.py). Pour chaque script Python des
dossiers donnés (et des textes fabriqués ici pour les cas limites), on compare : la lecture (lire : chaque réglage,
section, erreur), la réécriture de chaque réglage modifiable (formater + remplacer, avec une nouvelle valeur), les
valeurs calculées (recalculer, avec et sans remplacement), le texte d'aperçu (texte_apercu), et formater sur une
batterie de valeurs. Tout se fait en mémoire : aucun script n'est modifié. Code de sortie 1 s'il y a un écart.
"""
import ast
import dataclasses
import glob
import hashlib
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TEXTES = {
    "sans fin de bloc": "# ── RÉGLAGES\nA = 1  # [0..5] @P.debut\nB = A + 2  # @P.fin\nprint(A)\nC = 3  # @P.marque\n",
    "sections variées": ("# ── RÉGLAGES ──\n# ── Titre ── x ──\nA = 1\n#───\nB = 2\n# -- a --  \nC = 3\n"
                         "# ==== Temps ====\nD = 4\n#\t── T\t\nE = 5\n# ──   ──\nF = 6\n# ── Fin du titre (x) ─ \nG = 7\n"
                         "# ── FIN RÉGLAGES ──\n"),
    "longue ligne": "# ── RÉGLAGES\n# " + "─" * 3000 + " Titre " + "─ " * 2000 + "x\nA = 1\n# ── FIN\n",
    "nom et résultat": ("# ── RÉGLAGES\nW, H = 1920, 1080  # @nom=Largeur,Hauteur\nX, Y = 1, 2  # @nom=Seul\n"
                        "Z = 3  # @nom=Un_nom @apercu=1 [1..9]\nT = 'é'  # @Titre.texte @police\n# ── FIN\n"
                        "NB = 12  # @resultat\nFIN = 30.0  # @Film.fin @résultat\nmin = 3  # @P.debut\n"),
    "commentaires": ("# ── RÉGLAGES\nA = 1  # · la valeur · @P.debut ·\nB = 2  # s · fondu [0..3]   @x.fin  ·  \n"
                     "# au-dessus\n# encore au-dessus\nC = 3  # et ici @Q.marque\n# ── Section\n# sous la section\n"
                     "D = [\n    1,  # premier\n    2,  # second\n]\nE = 4  #@P.duree@apercu=2\n# ── FIN\n"),
    "majuscules": ("# ── RÉGLAGES\nA = 1  # @P.Debut\nB = 2  # @P.FIN\nC = 'x'  # @Fichier\nD = 3  # @Q.Durée\n"
                   "E = 4  # @Apercu=2 @NOM=Grand_nom\nF = 5  # @Résultat\n# ── fin réglages\n"),
    "syntaxe": "# ── RÉGLAGES\nA = (1,\n# ── FIN\n",
    "sans bloc": "A = 1  # @P.debut\nB = 2\n",
    "calculs": ("# ── RÉGLAGES\nA = 2\nB = -A ** 2 + 7 // 2 % 3\nC = f'{A:03d}-{B!r}'\nD = [A, (B, 1.5)]\n"
                "E = {'a': A}\nF = round(max(A, 3) / 7, 2)\nG = not A\nH = len('abc') + int('4')\nI = 1 / 0\n"
                "J = inconnu + 1\nK = abs(-3.5)\nL = +A\nM = str(A) + 'x'\nN = A < 3\n# ── FIN\n"),
    "littéraux": ("# ── RÉGLAGES\nA = -3\nB = +2.5\nC = [1, (2, 3)]\nD = {'a': 1}\nE = {1, 2}\nF = [x for x in 'ab']\n"
                  "G = None\nH = b'x'\nI = r'C:\\a'\nJ = \"dit \\\"oui\\\"\"\nK = '''x'''\nL = [\n    1,\n    2,\n]\n"
                  "M: int = 4\nN = O = 5\nP[0] = 1\n# ── FIN\n"),
}

VALEURS_FORMATER = [True, False, 0, -7, 3.25, 1 / 3, 1e-9, 12.0, "simple", 'avec "guillemets"', "avec 'apostrophe'",
                    "ligne\nsuivante", "fin\\", "C:\\dossier", "", [1, 2.5, "a"], (3,), (1, 2), [], [(1.0, 2.0)],
                    {"a": 1}, None]
SOURCES_FORMATER = ["", "'x'", '"x"', "r'x'", 'R"x"', "u'x'", "U'x'", "Ur'x'", "[\n    1,\n]", "(1, 2)", "12",
                    "rb'x'", "f'x'"]


def charger(chemin, nom):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _empreinte(texte):
    return f"{len(texte)}:{hashlib.sha1(texte.encode('utf-8')).hexdigest()[:16]}"


def _decrire(e):
    d = {f.name: getattr(e, f.name) for f in dataclasses.fields(e)}
    if "noeud" in d:
        d["noeud"] = ast.dump(d["noeud"]) if d["noeud"] is not None else None
    return type(e).__name__ + repr(sorted(d.items()))


def _nouvelle_valeur(v):
    """Une autre valeur du même genre, pour essayer la réécriture."""
    if isinstance(v, bool):
        return not v
    if isinstance(v, int):
        return v + 3
    if isinstance(v, float):
        return round(v * 1.5 + 0.25, 3)
    if isinstance(v, str):
        return v + ' é"\'\\'
    if isinstance(v, (list, tuple)):
        return type(v)(reversed(v))
    return None


def capturer(m, textes):
    """Tout ce que produit le module m sur ces textes : {clé: texte comparable}."""
    res = {}
    for nom, texte in textes.items():
        bloc = m.lire(texte)
        res[f"{nom} | lire"] = repr([bloc.trouve, bloc.erreur] + [_decrire(e) for e in bloc.elements])
        if bloc.erreur:
            continue
        res[f"{nom} | recalculer"] = repr(sorted(m.recalculer(bloc).items(), key=str))
        nombres = {r.nom: r.valeur + 1 for r in bloc.reglages if isinstance(r.valeur, (int, float))
                   and not isinstance(r.valeur, bool) and r.modifiable}
        res[f"{nom} | recalculer remplacé"] = repr(sorted(m.recalculer(bloc, nombres).items(), key=str))
        try:
            res[f"{nom} | apercu"] = _empreinte(m.texte_apercu(texte))
        except ValueError as e:
            res[f"{nom} | apercu"] = "erreur : " + str(e)
        for r in bloc.reglages:
            nouvelle = _nouvelle_valeur(r.valeur) if r.modifiable else None
            if nouvelle is None:
                continue
            source = m.formater(nouvelle, r.source)
            try:
                resultat = _empreinte(m.remplacer(texte, {r.nom: source}))
            except ValueError as e:
                resultat = "erreur : " + str(e)
            res[f"{nom} | remplacer {r.nom}"] = repr(source) + " → " + resultat
    for v in VALEURS_FORMATER:
        for s in SOURCES_FORMATER:
            res[f"formater {v!r} / {s!r}"] = repr(m.formater(v, s))
    return res


def principal(argv):
    if not argv:
        sys.exit(__doc__)
    ancien = charger(argv[0], "reglages_ancien")
    from tablemontage import reglages as actuel
    textes = dict(TEXTES)
    for dossier in argv[1:]:
        for chemin in sorted(glob.glob(os.path.join(dossier, "**", "*.py"), recursive=True)):
            if "sauvegardes" in chemin or "__pycache__" in chemin:
                continue
            with open(chemin, encoding="utf-8-sig", errors="replace") as f:
                textes[os.path.relpath(chemin, dossier)] = f.read().replace("\r\n", "\n")
    a, b = capturer(ancien, textes), capturer(actuel, textes)
    ecarts = [k for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    for k in ecarts[:20]:
        print(f"ÉCART {k}\n   avant : {str(a.get(k))[:300]}\n   après : {str(b.get(k))[:300]}")
    reglages = sum(1 for k in a if " | remplacer " in k)
    print(f"{len(textes)} textes, {len(a)} résultats comparés (dont {reglages} réécritures) : "
          + ("IDENTIQUE" if not ecarts else f"{len(ecarts)} écart(s)"))
    return 1 if ecarts else 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
