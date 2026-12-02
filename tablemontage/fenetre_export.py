"""L'export (le script lancé pour de vrai) : la partie de la fenêtre principale qui le gère."""
import os
import time

from PySide6.QtWidgets import QFileDialog, QMessageBox

from . import chemins, ffmpeg_analyse
from .taches import Tache, temps_progression

SOURCE_EXPORT = "export :"              # début des lignes du journal qui viennent de l'export


class ExportMixin:
    """Méthodes de Fenetre : choix du film à écrire, lancement du script, suivi et fin de l'export."""

    # ───── export : le script lancé pour de vrai
    def lancer_export(self):
        if not self.chemin or (self._export and self._export.en_cours()):
            return
        self._quitter_champ()
        self._vider_attente()
        if self._modifie() and not self._confirmer_export():
            return
        choix = self._choisir_export()
        if choix is None:
            return
        sortie, format_, options = choix
        total = self.commandes[-1].duree if self.commandes and self.commandes[-1].duree else self.timeline.duree()
        tache = Tache(chemins.commande_lanceur("execute", self.chemin, *options, *self._option_source()),
                      cwd=os.path.dirname(self.chemin), env=chemins.environnement(), parent=self)
        depart = time.time()
        tache.ligne.connect(lambda texte, err: self._ligne_export(total, texte, err))
        tache.fini.connect(lambda code: self._fin_export(tache, depart, sortie, code))
        self._export = tache
        self._journal(f"Export vers {sortie} ({ffmpeg_analyse.FORMATS[format_][0]}) : lancement du script…",
                      source=SOURCE_EXPORT)
        self._etat("Export en cours…")
        self.onglets.setCurrentWidget(self.journal)
        tache.lancer()
        self._progresser(0, total)
        self.timeline.set_calcul(0.0, total, 0.0, "Export")
        self._occupe()

    def _confirmer_export(self):
        """Le script a des modifications non enregistrées : les enregistrer avant d'exporter, exporter sans les
        enregistrer, ou annuler. Renvoie False pour annuler (ou si l'enregistrement échoue)."""
        boite = QMessageBox(QMessageBox.Question, "Modifications non enregistrées",
                            "Le script a des modifications non enregistrées. Les enregistrer avant d'exporter ?",
                            parent=self)
        oui = boite.addButton("Enregistrer et exporter", QMessageBox.AcceptRole)
        sans = boite.addButton("Exporter sans enregistrer", QMessageBox.DestructiveRole)
        boite.addButton("Annuler", QMessageBox.RejectRole)
        boite.setDefaultButton(oui)
        boite.exec()
        clic = boite.clickedButton()
        if clic is oui:
            return self.enregistrer()
        return clic is sans

    def _ligne_export(self, total, texte, err):
        """Une ligne du script pendant l'export : un message, ou la progression de ffmpeg."""
        t = None if err else temps_progression(texte)
        if t is None:
            self._journal(texte, err, SOURCE_EXPORT)
        elif t >= 0:
            self._progresser(t, total)
            self.timeline.set_calcul(0.0, total, t / total if total else 0, "Export")
            self._etat(f"Export en cours : {min(100, t / total * 100):.0f} %" if total else "Export en cours…")

    def _fin_export(self, tache, depart, sortie, code):
        """L'export est fini : arrêté, réussi (message avec le film) ou en échec."""
        self._export = None
        self._occupe()
        self.timeline.set_calcul(None, None, None)
        if tache.arretee:
            self._journal("Export arrêté.", True)
            self._etat("Export arrêté")
        elif code == 0:
            self._journal(f"Export terminé en {time.time() - depart:.0f} s : {sortie}", source=SOURCE_EXPORT)
            self._etat("Export terminé")
            self._message(f"✓  Film exporté en {time.time() - depart:.0f} s\n{os.path.basename(sortie)}\n"
                          f"{os.path.dirname(sortie)}")
        else:
            self._journal(f"L'export a échoué (code {code}).", True, SOURCE_EXPORT)
            self._etat("Export en échec : voir le journal")
            self.onglets.setCurrentWidget(self.journal)

    def _choisir_export(self):
        """Emplacement, nom et format du film. Renvoie (fichier, format, options du lanceur) ou None (annulé)."""
        prevue = None
        if self.commandes and self.commandes[-1].sortie:
            c = self.commandes[-1]
            prevue = os.path.normpath(os.path.join(c.cwd, c.sortie))
        dossier = self.preferences.value("dossier_export", "") or (os.path.dirname(prevue) if prevue
                                                                   else os.path.dirname(self.chemin))
        nom = os.path.splitext(os.path.basename(prevue))[0] if prevue else \
            os.path.splitext(os.path.basename(self.chemin))[0]
        filtres = {f"{libelle} (*{ext})": cle for cle, (libelle, ext, _) in ffmpeg_analyse.FORMATS.items()}
        dernier = self.preferences.value("format_export", "script")
        filtre_initial = next((f for f, cle in filtres.items() if cle == dernier), next(iter(filtres)))
        ext = ffmpeg_analyse.FORMATS[filtres[filtre_initial]][1]
        chemin, filtre = QFileDialog.getSaveFileName(self, "Exporter le film", os.path.join(dossier, nom + ext),
                                                     ";;".join(filtres), filtre_initial)
        if not chemin:
            return None
        format_ = filtres.get(filtre, "script")
        ext = ffmpeg_analyse.FORMATS[format_][1]
        chemin = os.path.normpath(chemin if chemin.lower().endswith(ext) else os.path.splitext(chemin)[0] + ext)
        self.preferences.setValue("dossier_export", os.path.dirname(chemin))
        self.preferences.setValue("format_export", format_)
        if prevue is None:
            self._journal("La sortie du script n'est pas connue : le film sera écrit là où le script le prévoit.", True)
            return chemin, format_, []
        return chemin, format_, ["--remplace", prevue, "--sortie", chemin, "--format", format_]
