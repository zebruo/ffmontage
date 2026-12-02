"""Test de référence du lanceur (tablemontage/lanceur.py) : l'ancienne version et la version actuelle sur les mêmes
petits scripts, en lecture (capture) et en export (execute).

    python tests/lanceur_reference.py <ancien lanceur.py>

L'ancien fichier se tire de Git (git show HEAD:tablemontage/lanceur.py > ancien.py). Les scripts d'essai sont écrits
dans un dossier temporaire : fin normale, sys.exit(0), sys.exit(3), sys.exit("message"), erreur Python, fichiers lus
et écrits, appel à ffmpeg (un film de 0,2 s en export), réglage @apercu=… Pour chacun : code de sortie, sorties du
processus, résultat de la capture (JSON). Les écarts sont affichés ; on décide s'ils sont voulus.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPTS = {
    "normal": "print('bonjour')\nA = 1\n",
    "exit0": "import sys\nprint('avant')\nsys.exit(0)\nprint('jamais')\n",
    "exitNone": "import sys\nsys.exit()\n",
    "exit3": "import sys\nB = 2\nsys.exit(3)\n",
    "exit_message": "import sys\nsys.exit('musique introuvable : x.mp3')\n",
    "erreur": "C = 1\nraise ValueError('mauvaise valeur')\n",
    "fichiers": ("import os\nICI = os.path.dirname(os.path.abspath(__file__))\n"
                 "open(os.path.join(ICI, 'lu.txt'), 'w').write('x')\nTEXTE = open(os.path.join(ICI, 'lu.txt')).read()\n"
                 "with open(os.path.join(ICI, 'ecrit.ass'), 'w', encoding='utf-8') as f:\n    f.write('[Script Info]')\n"
                 "with open(os.path.join(ICI, 'cree.txt'), 'x') as f:\n    f.write('nouveau')\n"
                 "with open(os.path.join(ICI, 'ajout.txt'), 'a') as f:\n    f.write('+')\n"),
    "ffmpeg": ("import os, subprocess, sys\nICI = os.path.dirname(os.path.abspath(__file__))\n"
               "# ── RÉGLAGES\nIPS = 25  # [1..60] @apercu=5\nDUREE = 0.2  # @Film.fin\n# ── FIN RÉGLAGES\n"
               "SORTIE = os.path.join(ICI, 'film.mp4')\n"
               "subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'color=d={DUREE}:r={IPS}', SORTIE],"
               " check=True)\nprint('IPS =', IPS)\n"),
    "ffmpeg_puis_exit": ("import subprocess, sys\nsubprocess.run(['ffmpeg', '-version'], capture_output=True)\n"
                         "R = subprocess.run(['ffmpeg', '-i', 'x', 'y.mp4'], capture_output=True, text=True)\n"
                         "print('code ffmpeg', R.returncode, repr(R.stdout))\nsys.exit(4)\n"),
}

CHARGEUR = """import sys, types
sys.path.insert(0, {racine!r})
import tablemontage
source = sys.argv[1]
module = types.ModuleType("tablemontage.lanceur")
module.__package__ = "tablemontage"; module.__file__ = source
exec(compile(open(source, encoding="utf-8").read(), source, "exec"), module.__dict__)
sys.modules["tablemontage.lanceur"] = module
sys.exit(module.principal(sys.argv[2:]))
"""


def lancer(lanceur, dossier, nom, args):
    """(code, sortie, erreurs, json) d'un appel du lanceur donné, dans un dossier de scripts neuf."""
    chargeur = os.path.join(dossier, "_chargeur.py")
    with open(chargeur, "w", encoding="utf-8") as f:
        f.write(CHARGEUR.format(racine=RACINE))
    r = subprocess.run([sys.executable, "-X", "utf8", chargeur, lanceur, *args], capture_output=True, text=True,
                       encoding="utf-8", cwd=dossier)
    resultat = None
    if "capture" in args:
        chemin = args[args.index("capture") + 2]
        if os.path.exists(chemin):
            with open(chemin, encoding="utf-8") as f:
                resultat = json.load(f)
            for fichier in resultat.get("fichiers", []):
                fichier["chemin"] = os.path.basename(fichier["chemin"])
            for c in resultat.get("commandes", []):
                c["cwd"] = os.path.basename(c["cwd"])
                c["args"] = [os.path.basename(a) if os.sep in a or "/" in a else a for a in c["args"]]
    return r.returncode, _nettoyer(r.stdout, dossier, lanceur), _nettoyer(r.stderr, dossier, lanceur), resultat


def _nettoyer(texte, dossier, lanceur):
    """Ce qui change d'un passage à l'autre sans être un écart : le dossier, les lignes du lanceur lui-même dans une
    pile d'erreur (elles bougent quand on le remanie), la vitesse et le débit instantanés de ffmpeg."""
    texte = texte.replace(dossier, "<dossier>")
    texte = re.sub(r'  File "' + re.escape(lanceur) + r'", line \d+, in \w+\n(    .*\n)?', "", texte)
    return re.sub(r"^(speed|fps|bitrate)=.*$", r"\1=…", texte, flags=re.M)


def essais(lanceur):
    res = {}
    for nom, code in SCRIPTS.items():
        for mode in ("capture", "capture apercu", "execute"):
            res[f"{nom} / {mode}"] = _essai(lanceur, nom, code, mode)
    return res


def _essai(lanceur, nom, code, mode):
    # un dossier au même nom pour l'ancienne et la nouvelle version (le chemin entre dans les valeurs)
    dossier = os.path.join(tempfile.gettempdir(), "lanceur_reference", f"{nom}_{mode.replace(' ', '_')}")
    shutil.rmtree(dossier, ignore_errors=True)
    os.makedirs(dossier)
    script = os.path.join(dossier, f"{nom}.py")
    with open(script, "w", encoding="utf-8") as f:
        f.write(code)
    if mode.startswith("capture"):
        args = ["capture", script, os.path.join(dossier, "capture.json")] + (["--apercu"] if "apercu" in mode else [])
    else:
        args = ["execute", script]
        if nom == "ffmpeg":
            args += ["--remplace", os.path.join(dossier, "film.mp4"), "--sortie", os.path.join(dossier, "export.mkv"),
                     "--format", "mkv"]
    code_retour, sortie, erreurs, resultat = lancer(lanceur, dossier, nom, args)
    return {"code": code_retour, "stdout": sortie, "stderr": erreurs, "capture": resultat,
            "fichiers du dossier": sorted(os.listdir(dossier))}


def principal(argv):
    if len(argv) != 1:
        sys.exit(__doc__)
    avant = essais(os.path.abspath(argv[0]))
    apres = essais(os.path.join(RACINE, "tablemontage", "lanceur.py"))
    ecarts = 0
    for cle in avant:
        for partie in avant[cle]:
            if avant[cle][partie] != apres[cle][partie]:
                ecarts += 1
                print(f"ÉCART {cle} — {partie}\n   avant : {str(avant[cle][partie])[:400]!r}\n"
                      f"   après : {str(apres[cle][partie])[:400]!r}")
    print(f"{len(avant)} essais : " + ("IDENTIQUE" if not ecarts else f"{ecarts} écart(s)"))
    return 1 if ecarts else 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
