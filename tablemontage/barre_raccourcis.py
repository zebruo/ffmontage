"""Le rappel des raccourcis dans la barre du bas : des touches dessinées, suivies de leur effet, au milieu de la fenêtre.
Quand la place manque, les derniers raccourcis ne sont pas montrés (jamais coupés au milieu)."""
from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

# (touches, effet, bulle d'aide), du plus utile au moins utile
RACCOURCIS = ((("Espace",), "lecture/pause", "Lancer ou mettre en pause l'aperçu"),
              (("←", "→"), "image par image",
               "Reculer ou avancer d'une image\nAvec Maj : 1 s · avec Ctrl : 10 s\n"
               "(après un clic sur la timeline ou la vidéo)"),
              (("Début", "Fin"), "aller au début / à la fin",
               "Placer la tête de lecture au début ou à la fin du film\n(après un clic sur la timeline ou la vidéo)"),
              (("Ctrl +", "Ctrl −", "Ctrl molette"), "zoom",
               "Zoomer ou dézoomer la timeline\nAvec la molette, le zoom se fait autour de la souris"),
              (("Ctrl T",), "tout le film", "Revoir tout le film dans la largeur de la timeline"),
              (("Échap",), "arrêter", "Arrêter le calcul de l'aperçu ou l'export"))
HAUTEUR, MARGE, ECART, SEPARATION = 18, 6, 4, 16     # touche, son bord intérieur, entre éléments, entre raccourcis


class BarreRaccourcis(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        police = self.font()
        police.setPointSizeF(8)
        self.setFont(police)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._zones = []        # [(rectangle d'un raccourci dessiné, sa bulle d'aide)]

    def _largeur(self, touches, effet, bulle=None):
        fm = QFontMetrics(self.font())
        return sum(fm.horizontalAdvance(t) + 2 * MARGE + ECART for t in touches) + fm.horizontalAdvance(effet)

    def sizeHint(self):
        largeurs = [self._largeur(*r) for r in RACCOURCIS]
        return QSize(sum(largeurs) + SEPARATION * len(largeurs), HAUTEUR + 2)

    def minimumSizeHint(self):
        return QSize(0, HAUTEUR + 2)        # la barre n'impose pas de largeur à la fenêtre

    def _qui_tiennent(self):
        """Les premiers raccourcis de la liste qui tiennent en entier dans la largeur."""
        montres, x = [], 0
        for r in RACCOURCIS:
            if x + self._largeur(*r) > self.width():
                break
            montres.append(r)
            x += self._largeur(*r) + SEPARATION
        return montres

    def event(self, e):
        """La bulle d'aide du raccourci survolé ; aucune entre deux raccourcis."""
        if e.type() != QEvent.ToolTip:
            return super().event(e)
        bulle = next((b for zone, b in self._zones if zone.contains(e.pos())), None)
        if bulle:
            QToolTip.showText(e.globalPos(), bulle, self)
        else:
            QToolTip.hideText()
        return True

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fm = QFontMetrics(self.font())
        montres, self._zones = self._qui_tiennent(), []
        total = sum(self._largeur(*r) for r in montres) + SEPARATION * max(0, len(montres) - 1)
        # centré sur la fenêtre, sans sortir de la place laissée par le message d'état et ce qui est à droite
        milieu = self.window().width() / 2 - self.mapTo(self.window(), QPoint(0, 0)).x()
        x, y = max(0.0, min(milieu - total / 2, self.width() - total)), (self.height() - HAUTEUR) / 2
        for touches, effet, bulle in montres:
            self._zones.append((QRectF(x, 0, self._largeur(touches, effet), self.height()), bulle))
            for touche in touches:
                r = QRectF(x + 0.5, y + 0.5, fm.horizontalAdvance(touche) + 2 * MARGE - 1, HAUTEUR - 1)
                p.setPen(QPen(QColor("#4a4f5c")))
                p.setBrush(QColor("#2f323a"))
                p.drawRoundedRect(r, 3, 3)
                p.setPen(QColor("#d7dae0"))
                p.drawText(r, Qt.AlignCenter, touche)
                x += fm.horizontalAdvance(touche) + 2 * MARGE + ECART
            p.setPen(QColor("#8a8f9c"))
            p.drawText(QRectF(x, y, fm.horizontalAdvance(effet) + 1, HAUTEUR), Qt.AlignVCenter | Qt.AlignLeft, effet)
            x += fm.horizontalAdvance(effet) + SEPARATION
        p.end()
