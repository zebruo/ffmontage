"""Le rappel des raccourcis dans la barre du bas : des touches dessinées, suivies de leur effet, au milieu de la fenêtre.
Quand la place manque, les derniers raccourcis ne sont pas montrés (jamais coupés au milieu)."""
from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

# (touches, effet), du plus utile au moins utile
RACCOURCIS = ((("Espace",), "lecture/pause"),
              (("←", "→"), "image par image"),
              (("Ctrl +", "Ctrl −", "Ctrl molette"), "zoom"),
              (("Ctrl T",), "tout le film"),
              (("Échap",), "arrêter"))
HAUTEUR, MARGE, ECART, SEPARATION = 18, 6, 4, 16     # touche, son bord intérieur, entre éléments, entre raccourcis


class BarreRaccourcis(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        police = self.font()
        police.setPointSizeF(8)
        self.setFont(police)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setToolTip("Maj + ← → : 1 s · Ctrl + ← → : 10 s · Début / Fin")

    def _largeur(self, touches, effet):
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

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fm = QFontMetrics(self.font())
        montres = self._qui_tiennent()
        total = sum(self._largeur(*r) for r in montres) + SEPARATION * max(0, len(montres) - 1)
        # centré sur la fenêtre, sans sortir de la place laissée par le message d'état et ce qui est à droite
        milieu = self.window().width() / 2 - self.mapTo(self.window(), QPoint(0, 0)).x()
        x, y = max(0.0, min(milieu - total / 2, self.width() - total)), (self.height() - HAUTEUR) / 2
        for touches, effet in montres:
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
