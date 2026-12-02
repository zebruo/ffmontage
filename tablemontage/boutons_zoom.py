"""Les loupes du coin de la timeline, au-dessus des noms de pistes : dézoomer, zoomer, revoir tout le film. Le coin est
posé sur la zone de défilement : il reste en place quand on fait défiler les pistes."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

from .icones import icone
from .timeline import CRAN_ZOOM, ENTETE, REGLE, ZOOM_MAXI

STYLE = """
QWidget#coin { background: #2b2e36; }
QToolButton { background: #2f323a; border: 1px solid #3a3e48; border-radius: 3px; }
QToolButton:hover { background: #3a3e48; border-color: #4a4f5c; }
QToolButton:pressed { background: #23252b; }
"""


class BoutonsZoom(QWidget):
    def __init__(self, timeline, zone):
        super().__init__(zone)
        self.setObjectName("coin")
        self.setAttribute(Qt.WA_StyledBackground)       # le fond cache ce qui défile dessous
        self.setStyleSheet(STYLE)
        self.setGeometry(zone.frameWidth(), zone.frameWidth(), ENTETE, REGLE)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 2, 0, 2)
        h.setSpacing(4)
        self.moins = self._bouton(h, "zoom_moins", lambda: timeline.zoomer(1 / CRAN_ZOOM))
        self.plus = self._bouton(h, "zoom_plus", lambda: timeline.zoomer(CRAN_ZOOM))
        self.tout = self._bouton(h, "zoom_tout", timeline.zoom_tout)
        h.addStretch(1)
        timeline.zoom_change.connect(self._suivre)
        self._suivre(timeline.zoom())

    def _bouton(self, disposition, image, fonction):
        b = QToolButton()
        b.setIcon(icone(image))
        b.setIconSize(QSize(16, 16))
        b.setFixedSize(30, 22)
        b.setFocusPolicy(Qt.NoFocus)        # le clavier reste à la timeline
        b.clicked.connect(fonction)
        disposition.addWidget(b)
        return b

    def _suivre(self, zoom):
        """Grise ce qui n'a plus d'effet et écrit le zoom dans les bulles."""
        self.moins.setEnabled(zoom > 1)
        self.tout.setEnabled(zoom > 1)
        self.plus.setEnabled(zoom < ZOOM_MAXI)
        actuel = f"zoom {zoom * 100:.0f} %"
        self.moins.setToolTip(f"Dézoomer (Ctrl+-) · {actuel}")
        self.plus.setToolTip(f"Zoomer (Ctrl++) · {actuel}")
        self.tout.setToolTip(f"Tout le film (Ctrl+T) · {actuel}")
