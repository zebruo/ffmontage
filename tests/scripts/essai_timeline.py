"""Script d'essai pour tests/timeline_reference.py : les cas de la timeline que les films réels n'ont pas tous.
Pistes à début + durée, à durée seule, à valeurs entières, intervalles en listes et en tuples, repères seuls et en
liste, une valeur calculée, une valeur hors du bloc. Le film (couleur unie, 30 s) n'est jamais rendu par le test.
"""
import os
import subprocess

ICI = os.path.dirname(os.path.abspath(__file__))

# ── RÉGLAGES ─────────────────────────────────────
# ── Blocs
OUVERTURE = 1.5                         # durée seule : de 0 à 1,5 s @Ouverture.duree
INTRO_DEBUT = 3.0                       # @Intro.debut
INTRO_DUREE = 4.0                       # début + durée : la fin ne bouge pas quand on glisse le début @Intro.duree
TITRE_DEBUT = 2                         # valeurs entières : restent entières @Titre.debut
TITRE_FIN = 9                           # @Titre.fin
SUITE = TITRE_FIN + 1.5                 # calculé : suit TITRE_FIN @Suite.debut
# ── Listes
PLANS = [[10.0, 14.0], [15.0, 19.5]]    # intervalles en listes @Plans.intervalles
VERS = [(20.0, 22.5), (23.0, 26.0)]     # intervalles en tuples @Vers.intervalles
CLAP = 12.0                             # un repère @Repères.marque
BATTEMENTS = [5.0, 6.0, 7.5, 11.0]      # des repères @Battements.marques
# ── FIN RÉGLAGES ─────────────────────────────────

FIN = 30.0                              # hors du bloc : valeur à la fin du script @Film.fin

subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=black:s=320x180:d={FIN}",
                "-vf", f"fade=t=in:st=0:d={OUVERTURE},fade=t=out:st={FIN - 2}:d=2",
                os.path.join(ICI, "essai_timeline.mp4")], check=True)
