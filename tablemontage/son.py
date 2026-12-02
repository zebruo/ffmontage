"""Pistes de son de la timeline : la forme d'onde des fichiers audio d'une commande ffmpeg.

ffmpeg décode chaque fichier en mono 16 bits à basse fréquence ; on garde le maximum par tranche de PAS secondes.
Le calcul se fait dans un fil à part ; le résultat est gardé tant que le fichier ne change pas.
"""
import array
import os
import re
import subprocess
import threading

from PySide6.QtCore import QObject, Signal

PAS = 0.02              # secondes par point de la forme d'onde
FREQUENCE = 4000        # échantillons par seconde décodés (assez pour l'enveloppe)
_cache = {}             # {(chemin, date de modification): enveloppe}


def enveloppe(chemin, ffmpeg="ffmpeg"):
    """Liste de niveaux (0 à 1), un par tranche de PAS secondes."""
    cle = (chemin, os.path.getmtime(chemin))
    if cle in _cache:
        return _cache[cle]
    brut = subprocess.run([ffmpeg, "-v", "error", "-i", chemin, "-vn", "-ac", "1", "-ar", str(FREQUENCE),
                           "-f", "s16le", "-"], capture_output=True, check=True,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout
    echantillons = array.array("h")
    echantillons.frombytes(brut[:len(brut) // 2 * 2])
    n = int(FREQUENCE * PAS)
    niveaux = [max(max(echantillons[i:i + n]), -min(echantillons[i:i + n])) / 32768
               for i in range(0, len(echantillons) - n + 1, n)]
    _cache[cle] = niveaux
    return niveaux


def sources_audio(commande):
    """[(chemin, décalage en s, nom)] : les fichiers audio d'une commande analysée et l'instant où ils commencent
    dans le film (un adelay dans la chaîne qui les reçoit)."""
    sorties = []
    mappees = _entrees_mappees(commande.options_sortie)
    dans_graphe = _entrees_audio_du_graphe(commande.chaines)
    for e in commande.entrees:
        if "lavfi" in e.options or e.index not in mappees | set(dans_graphe):
            continue
        chemin = os.path.join(commande.cwd, e.source)
        if os.path.isfile(chemin):
            sorties.append((chemin, dans_graphe.get(e.index, 0.0), os.path.basename(e.source)))
    return sorties


AUDIO = re.compile(r"(\d+):a.*")      # « 2:a », « 2:a:0 » : le son de l'entrée 2


def _entrees_mappees(options_sortie):
    """{index} des entrées dont le son va directement à la sortie (« -map 2:a »)."""
    return {int(m.group(1)) for k, v in enumerate(options_sortie[:-1])
            if v == "-map" and (m := AUDIO.fullmatch(options_sortie[k + 1]))}


def _entrees_audio_du_graphe(chaines):
    """{index: décalage en s} des entrées dont le son entre dans une chaîne du graphe ; le décalage est celui du
    premier adelay de cette chaîne (0 s sans adelay)."""
    dans_graphe = {}
    for ch in chaines:
        for etiquette in ch.entrees:
            if m := AUDIO.fullmatch(etiquette):
                dans_graphe[int(m.group(1))] = _decalage_adelay(ch.filtres)
    return dans_graphe


def _decalage_adelay(filtres):
    """Le délai du premier adelay des filtres, en secondes (0 s s'il n'y en a pas)."""
    f = next((f for f in filtres if f.nom == "adelay"), None)
    if f is None:
        return 0.0
    nommes = {k: v for k, v in f.args if k}
    return _secondes_adelay(nommes.get("delays") or next((v for k, v in f.args if not k), "0"))


def _secondes_adelay(valeur):
    """Le premier délai d'une valeur d'adelay (« 1500|1500 » en ms, « 2s » en secondes), en secondes ; 0 s si elle
    est illisible."""
    premier = re.split(r"[|]", valeur)[0].strip()
    try:
        return float(premier[:-1]) if premier.endswith("s") else float(premier) / 1000
    except ValueError:
        return 0.0


class CalculSon(QObject):
    """Calcule les formes d'onde en arrière-plan ; « pret » donne [(nom, décalage, pas, niveaux)]."""
    pret = Signal(list)
    _brut = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._generation = 0
        self._brut.connect(self._relayer)

    def lancer(self, sources, ffmpeg):
        self._generation += 1
        generation = self._generation

        def travail():
            pistes = []
            for chemin, decalage, nom in sources:
                try:
                    pistes.append((nom, decalage, PAS, enveloppe(chemin, ffmpeg)))
                except (OSError, subprocess.CalledProcessError):
                    pass
            self._brut.emit([generation, pistes])
        threading.Thread(target=travail, daemon=True).start()

    def _relayer(self, donnees):
        if donnees[0] == self._generation:
            self.pret.emit(donnees[1])
