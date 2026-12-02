"""L'aperçu (film d'essai calculé par ffmpeg) et la lecture : la partie de la fenêtre principale qui les gère."""
import os
import time

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QMediaDevices, QMediaPlayer

from . import chemins, ffmpeg_analyse
from .taches import Tache, temps_progression

MODES_APERCU = [("Aperçu : film entier", None)] + [(f"Aperçu : {s} s depuis la tête", float(s))
                                                   for s in (10, 20, 30, 40, 50, 60)]


class ApercuMixin:
    """Méthodes de Fenetre : calcul de l'aperçu, chargement dans le lecteur, lecture, déplacement de la tête."""

    # ───── aperçu
    def lancer_apercu(self):
        if not self.chemin:
            return
        self._quitter_champ()
        if self._apercu:
            self._apercu.arreter()
        if self.bloc and any(r.apercu for r in self.bloc.reglages):
            self._etat("Lecture du script avec les valeurs d'aperçu…")
            self._lancer_capture(apercu=True, ensuite=self._calculer_apercu)
        elif self.commandes:
            self._calculer_apercu(self.commandes)
        else:
            self._journal("Pas encore de commande ffmpeg : le script est en cours de lecture.", True)

    def _calculer_apercu(self, commandes):
        c = commandes[-1]
        if not c.sortie:
            self._journal("La dernière commande ffmpeg n'a pas de fichier de sortie reconnaissable.", True)
            return
        ffmpeg = chemins.trouver_ffmpeg()
        etapes = self._etapes_preparatoires(commandes[:-1], ffmpeg)
        _, extrait = MODES_APERCU[self.mode_apercu.currentIndex()]
        debut, duree = self._extrait_apercu(c, extrait)
        sortie = self._fichier_apercu(c)
        args, note = ffmpeg_analyse.commande_apercu(c.args, sortie, ffmpeg, debut if extrait else 0.0,
                                                    duree if extrait else None, c)
        etapes.append((args, c.cwd, (sortie, debut, duree)))
        self._journal(f"Aperçu de {debut:.1f} à {debut + (duree or 0):.1f} s" + (f" — {note}" if note else "") + "…",
                      source="aperçu :")
        self._enchainer_apercu(etapes, time.time())

    def _etapes_preparatoires(self, preparatoires, ffmpeg):
        """Les commandes qui précèdent la dernière et dont le fichier de sortie manque : à rejouer d'abord (sauf celles
        qui lisent l'entrée standard, qu'on ne peut pas rejouer)."""
        etapes = []
        for p in preparatoires:
            if not p.sortie or os.path.exists(os.path.join(p.cwd, p.sortie)):
                continue
            if "-" in [p.args[i + 1] for i, a in enumerate(p.args[:-1]) if a == "-i"]:
                self._journal(f"Commande préparatoire non rejouable (données sur l'entrée standard) : {p.sortie}", True)
                continue
            etapes.append(([ffmpeg, *p.args[1:]], p.cwd, None))
        return etapes

    def _extrait_apercu(self, c, extrait):
        """(début, durée) de l'aperçu : le film entier, ou « extrait » secondes depuis la tête (début ramené dans le
        film : une seconde avant sa fin au plus tard)."""
        debut = self.timeline.tete() if extrait else 0.0
        total = c.duree or self.timeline.duree()
        if extrait and total:
            debut = max(0.0, min(debut, total - 1))
        duree = min(extrait, total - debut) if extrait and total else (extrait or total)
        return debut, duree

    def _fichier_apercu(self, c):
        """Le fichier du prochain aperçu (numéroté) ; les anciens sont supprimés, sauf celui qui est chargé."""
        self._numero_apercu += 1
        dossier = chemins.dossier_donnees() / "apercus"
        dossier.mkdir(exist_ok=True)
        for ancien in dossier.glob("apercu_*"):
            if str(ancien) != self._apercu_fichier:
                try:
                    ancien.unlink()
                except OSError:
                    pass
        return str(dossier / f"apercu_{self._numero_apercu}{os.path.splitext(c.sortie)[1] or '.mp4'}")

    def _enchainer_apercu(self, etapes, depart):
        args, cwd, final = etapes[0]
        tache = Tache(args, cwd=cwd, env=chemins.environnement(), parent=self)
        duree = final[2] if final else None
        tache.ligne.connect(lambda texte, err: self._ligne_apercu(final, duree, texte, err))
        tache.fini.connect(lambda code: self._fin_apercu(tache, etapes, depart, code))
        self._apercu = tache
        self._progresser(0, duree)
        if final and duree:
            self.timeline.set_calcul(final[1], final[1] + duree, 0.0)
        self._etat("Calcul de l'aperçu…")
        tache.lancer()
        self._occupe()

    def _ligne_apercu(self, final, duree, texte, err):
        """Une ligne de ffmpeg pendant l'aperçu : un message, ou la progression (secondes déjà calculées)."""
        t = None if err else temps_progression(texte)
        if t is None:
            self._journal(texte, err, "ffmpeg :")
        elif final and t >= 0:              # les autres lignes de -progress (t = -1) ne changent rien
            self._progresser(t, duree)
            if duree:
                self.timeline.set_calcul(final[1], final[1] + duree, t / duree)

    def _fin_apercu(self, tache, etapes, depart, code):
        """Une étape de l'aperçu est finie : la suivante, l'échec, ou l'aperçu à charger."""
        if tache is self._apercu:
            self.timeline.set_calcul(None, None, None)
        if tache.arretee or tache is not self._apercu:
            self._occupe()
            return
        if code != 0:
            self._journal(f"ffmpeg a échoué (code {code}).", True, "aperçu :")
            self._apercu = None
            self._occupe()
            self._etat("Aperçu en échec : voir le journal")
            self.onglets.setCurrentWidget(self.journal)
            return
        if len(etapes) > 1:
            self._enchainer_apercu(etapes[1:], depart)
            return
        self._apercu = None
        self._occupe()
        self._charger_apercu(*etapes[0][2])
        self._etat(f"Aperçu calculé en {time.time() - depart:.1f} s")

    def _charger_apercu(self, fichier, debut, duree):
        self._position_a_restaurer = max(0.0, self.timeline.tete() - debut)
        self._apercu_debut = debut
        self._apercu_fichier = fichier
        self.lecteur.setSource(QUrl.fromLocalFile(fichier))
        self.vue.set_apercu_present(True)
        self.timeline.set_apercu(debut, debut + (duree or 0))
        self.l_apercu.setText(f"aperçu {debut:.1f} → {debut + (duree or 0):.1f} s")

    def _statut_media(self, statut):
        if statut == QMediaPlayer.LoadedMedia and self._position_a_restaurer is not None:
            self.lecteur.setPosition(int(self._position_a_restaurer * 1000))
            self._position_a_restaurer = None
            self.lecteur.play()
            self.lecteur.pause()

    # ───── lecture
    def _basculer_lecture(self):
        if self.lecteur.source().isEmpty():
            return
        if self.lecteur.playbackState() == QMediaPlayer.PlayingState:
            self.lecteur.pause()
        else:
            self._depart_lecture = self.timeline.tete()
            self.lecteur.play()

    def _sortie_son_changee(self):
        defaut = QMediaDevices.defaultAudioOutput()
        if defaut.id() != self.sortie_audio.device().id():
            self.sortie_audio.setDevice(defaut)
            self._journal(f"Sortie son : {defaut.description()}")

    def _stop(self):
        """Arrête la lecture et revient où elle avait commencé."""
        self.lecteur.pause()
        self._aller_a(self._depart_lecture)

    def _etat_lecture(self, etat):
        self.transport.set_lecture(etat == QMediaPlayer.PlayingState)

    def _position(self, ms):
        t = self._apercu_debut + ms / 1000
        self.timeline.set_tete(t)
        self.transport.set_temps(t)
        self._suivre_tete()

    def _aller_a(self, t):
        t = max(0.0, min(t, self.timeline.duree()))
        self.timeline.set_tete(t)
        self.transport.set_temps(t)
        self._suivre_tete()
        if self.lecteur.source().isEmpty():
            return
        local = t - self._apercu_debut
        if 0 <= local <= self.lecteur.duration() / 1000:
            self.lecteur.setPosition(int(local * 1000))
        elif self.lecteur.playbackState() == QMediaPlayer.PlayingState:
            self.lecteur.pause()
