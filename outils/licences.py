"""Copie dans la version compilée les licences de Python et des paquets qu'elle embarque, telles qu'elles sont
installées au moment de la construction, et note leurs versions. Appelé par build.ps1 :

    .venv\\Scripts\\python outils\\licences.py dist\\TableDeMontage\\licences
"""
import platform
import shutil
import sys
from importlib import metadata
from pathlib import Path

# les paquets embarqués ; PySide6 et shiboken6 n'ont pas leur texte (LGPL : licences/LGPL-3.0.txt)
PAQUETS = ("numpy", "mido", "pillow", "setuptools", "pyinstaller")
SANS_TEXTE = ("PySide6", "shiboken6")


def _fichiers_licence(paquet):
    """Les fichiers de licence du paquet (dossier .dist-info), sans ceux des modules qu'il recopie chez lui."""
    for f in metadata.distribution(paquet).files or []:
        parties = f.parts
        if parties and parties[0].endswith(".dist-info") and \
                any(m in "/".join(parties[1:]).upper() for m in ("LICEN", "COPYING", "NOTICE")):
            yield f


def main(dossier):
    dossier = Path(dossier)
    versions = [f"Python {platform.python_version()}"]
    python = dossier / "paquets" / "Python"
    python.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", python / "LICENSE.txt")
    for paquet in PAQUETS:
        fichiers = list(_fichiers_licence(paquet))
        if not fichiers:
            sys.exit(f"{paquet} : aucun fichier de licence trouvé")
        for f in fichiers:
            cible = dossier / "paquets" / paquet / Path(*f.parts[1:])
            cible.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f.locate(), cible)
    versions += [f"{p} {metadata.version(p)}" for p in (*SANS_TEXTE, *PAQUETS)]
    (dossier / "versions.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")
    print(f"licences : {', '.join(versions)}")


if __name__ == "__main__":
    main(sys.argv[1])
