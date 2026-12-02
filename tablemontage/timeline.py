"""Timeline : une piste par nom d'étiquette @Piste.role des réglages ; dessous, en gris, les repères de temps trouvés
dans la commande ffmpeg (lecture seule).

Glisser un bord ou un bloc modifie les réglages correspondants (pas de 0,1 s ; Alt : 0,01 s). Près de la tête de
lecture, d'un autre bord ou d'un repère, il s'y colle (aimant ; Maj : sans aimant). Un clic ailleurs déplace la tête de lecture.
Zoom horizontal : Ctrl+molette ou les loupes du coin (boutons_zoom.py). Quand on fait défiler les pistes, la règle des
temps reste en haut et les noms de pistes restent à gauche.
"""
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QScrollArea, QToolTip, QWidget

from .reglages import ROLES_TEMPS

COULEURS = ["#4C9BE8", "#E8A33D", "#5BBF7A", "#C46BD6", "#E26D6D", "#3FC1C0", "#D9C84A", "#8A8FE8"]
ENTETE, REGLE, H_PISTE, H_SON, H_ANALYSE, ESPACE = 130, 26, 30, 44, 16, 22
H_MEDIA, H_COURBE, H_TRANSITION = 46, 30, 26
COULEUR_SON = "#3FC1C0"
COULEUR_COURBE = "#ffd75e"
PRISE = 6        # tolérance en pixels pour attraper un bord
AIMANT = 8       # distance en pixels à laquelle un bord glissé se colle à la tête ou à un repère
ZOOM_MAXI, CRAN_ZOOM = 80.0, 1.25       # 1 : tout le film dans la largeur ; un clic ou un cran de molette


def _nombre(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _mobile(r):
    return r is not None and r.modifiable and _nombre(r.valeur) is not None


def _liste_mobile(r):
    return r is not None and r.modifiable and isinstance(r.valeur, (list, tuple))


def _etiquette_temps(t, pas):
    """« 1:05 », ou « 1:05.2 » quand les graduations sont plus fines que la seconde."""
    if pas < 1:
        return f"{int(t // 60)}:{t % 60:04.1f}"
    return f"{int(t // 60)}:{int(round(t % 60)):02d}"


TITRES_MEDIAS = {"image": "Fond", "vidéo": "Vidéo"}


def _titre_media(genre):
    """Le titre de la rangée d'un média : Fond (image), Images (séquence), Vidéo, ou Calculé (source lavfi…)."""
    return "Images" if genre.startswith("séquence") else TITRES_MEDIAS.get(genre, "Calculé")


# ───── les pistes, tirées des étiquettes de temps des réglages (@Piste.debut, .fin, .duree, .marque…)
LISTES_PAR_ROLE = {"marque": "marques", "intervalles": "intervalles", "marques": "listes"}   # rôles à plusieurs réglages


def _pistes_du_bloc(bloc):
    """[piste] dans l'ordre de leur première étiquette ; une piste : {"nom", "debut", "fin", "duree" (un réglage ou
    None), "marques", "intervalles", "listes" (des listes de réglages)}. Les rôles d'apparence (texte, police,
    couleur…) ne font pas de piste."""
    pistes = {}
    for r in bloc.tous:
        for nom, role in r.etiquettes:
            if role in ROLES_TEMPS:
                _ranger(pistes.setdefault(nom, _piste_vide(nom)), role, r)
    return list(pistes.values())


def _piste_vide(nom):
    return {"nom": nom, "debut": None, "fin": None, "duree": None, "marques": [], "intervalles": [], "listes": []}


def _ranger(piste, role, reglage):
    """Range le réglage dans la piste selon son rôle : ajouté à une liste (repères, intervalles) ou à sa place."""
    if role in LISTES_PAR_ROLE:
        piste[LISTES_PAR_ROLE[role]].append(reglage)
    else:
        piste[role] = reglage


GENRES_INTERVALLE = ("iv_debut", "iv_fin", "iv_corps")           # le début, la fin ou le corps d'un intervalle
GENRES_LISTE = ("lmarque",) + GENRES_INTERVALLE                  # un élément d'une liste (repère, intervalle)
GENRES_REGLAGE = ("marque",) + GENRES_LISTE                      # un réglage visé directement
GENRES_BLOC = ("debut", "fin", "corps")                           # le bloc d'une piste


@dataclass
class _Cible:
    """Ce qui est sous la souris.
    genre : regle, piste, marque, lmarque, iv_debut, iv_fin, iv_corps, debut, fin, corps (sur une piste),
    son, media, courbe, transition, analyse (rangées du bas)."""
    genre: str
    piste: dict | None = None       # la piste visée
    reglage: object = None          # le réglage d'un repère, d'une liste de repères ou d'intervalles
    index: int = -1                 # l'élément visé dans cette liste
    objet: object = None            # le son, le média, la courbe, les transitions ou les repères d'analyse visés
    temps: float | None = None      # le temps sous la souris (média, courbe)

    def glisse(self, genres, reglage, index=-1):
        """La cible est-elle cet élément (ce réglage, cet index dans sa liste ; -1 : un repère seul) ?"""
        return self.genre in genres and self.reglage is reglage and self.index == index


def _rang(y, y0, hauteur, nombre):
    """L'index de la rangée (de cette hauteur, la première en y0) qui contient y ; -1 si aucune."""
    j = int((y - y0) // hauteur) if y >= y0 else -1
    return j if 0 <= j < nombre else -1


def _info_transition(c):
    return "\n".join(tr["texte"] for tr in c.objet) or None


def _info_son(c):
    nom, decalage, pas, niveaux = c.objet
    return f"Son : {nom}\n{decalage:.2f} → {decalage + len(niveaux) * pas:.2f} s (forme d'onde, lecture seule)"


def _info_analyse(c):
    return "\n".join(f"{iv.texte} : {iv.debut:.2f} → {iv.fin:.2f} s" if iv.fin > iv.debut
                     else f"{iv.texte} : {iv.debut:.2f} s" for iv in c.objet[:12]) or None


# ───── glissement : les nouvelles valeurs (fonctions pures, appelées par Timeline._glisser)
def _calage(aimant, pas):
    """La fonction d'arrondi d'un temps glissé : au millième s'il est aimanté (collé exactement), sinon au pas."""
    if aimant:
        return lambda v: round(v, 3)
    return lambda v: round(round(v / pas) * pas, 2)


def _liste_glissee(c, liste_depart, dt, cale):
    """La liste (repères ou intervalles) après le glissement de son élément c.index ; même type que la liste de
    départ, et chaque paire garde son type (tuple ou liste)."""
    liste, k = list(liste_depart), c.index
    if c.genre == "lmarque":
        liste[k] = max(0.0, cale(liste[k] + dt))
    else:
        a, b = _intervalle_glisse(c.genre, float(liste[k][0]), float(liste[k][1]), dt, cale)
        liste[k] = (a, b) if isinstance(liste[k], tuple) else [a, b]
    return type(liste_depart)(liste)


def _intervalle_glisse(genre, a, b, dt, cale):
    """(début, fin) d'un intervalle dont on glisse le début, la fin ou le corps (il garde alors sa durée)."""
    if genre == "iv_debut":
        return min(b, max(0.0, cale(a + dt))), b
    if genre == "iv_fin":
        return a, max(a, cale(b + dt))
    na = max(0.0, cale(a + dt))
    return na, round(b + na - a, 3)


def _bloc_glisse(c, depart, dt, cale):
    """{réglage: valeur} du bloc d'une piste dont on glisse le début, le corps (début et fin ensemble) ou la fin."""
    p = c.piste
    d0 = _nombre(depart.get(p["debut"].nom)) if p["debut"] else 0.0
    if c.genre == "fin":
        r = p["fin"] or p["duree"]
        nv = max(0.0, cale(depart[r.nom] + dt))
        if p["fin"] and p["debut"]:
            nv = max(nv, d0)                # la fin ne passe pas avant le début
        return {r.nom: nv}
    nd = max(0.0, cale(d0 + dt))
    if c.genre == "corps":
        rempl = {p["debut"].nom: nd}
        if p["fin"]:
            rempl[p["fin"].nom] = round(depart[p["fin"].nom] + nd - d0, 3)
        return rempl
    fin = _nombre(depart.get(p["fin"].nom)) if p["fin"] else None
    if fin is not None:
        nd = min(nd, fin)                   # le début ne passe pas après la fin
    rempl = {p["debut"].nom: nd}
    if p["duree"] and not p["fin"] and _mobile(p["duree"]):
        rempl[p["duree"].nom] = max(0.0, round(depart[p["duree"].nom] - (nd - d0), 3))   # la fin ne bouge pas
    return rempl


def _entiers_gardes(rempl, depart):
    """Une valeur entière au départ reste un entier."""
    return {nom: int(round(v)) if isinstance(depart.get(nom), int) and not isinstance(depart.get(nom), bool) else v
            for nom, v in rempl.items()}


class _Toile:
    """Ce que partagent les étapes du dessin : le pinceau, la taille, le bord gauche visible (en-têtes), les polices."""

    def __init__(self, timeline, pinceau):
        self.p = pinceau
        self.W, self.H = timeline.width(), timeline.height()
        self.g = timeline._gauche_visible()
        self.v = timeline._haut_visible()
        self.total = timeline._duree_vue()
        self.petite = timeline.font()
        self.petite.setPointSizeF(8)
        self.normale = timeline.font()
        self.normale.setPointSizeF(9)
        self.fm = QFontMetrics(self.petite)
        self.fmn = QFontMetrics(self.normale)


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    return str(v)


class Timeline(QWidget):
    modifie = Signal(dict)          # {nom: nouvelle valeur}
    deplacement = Signal(float)     # la tête de lecture demandée (s)
    choisi = Signal(str, int)       # clic sur un bloc ou un repère : nom du réglage, index dans sa liste (-1)
    zoom_change = Signal(float)     # le zoom horizontal (1 : tout le film)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)     # un clic lui donne le clavier : les flèches déplacent la tête (fenetre.py)
        self._pistes = []           # [{"nom", "debut", "fin", "duree", "marques", "intervalles", "listes"}]
        self._par_nom = {}
        self._valeurs = {}          # valeurs affichées (modifiées en direct pendant un glissement)
        self._analyse = []          # [(ligne, [Intervalle])]
        self._sons = []             # [(nom, décalage, pas, niveaux)] : formes d'onde des fichiers audio
        self._medias = []           # images et vidéos d'entrée (ffmpeg_analyse.medias)
        self._courbes_medias = {}   # {index d'entrée: [courbes]} : l'intensité de chaque image
        self._courbes_libres = []   # les autres courbes (volume…)
        self._transitions = []      # fondus (ffmpeg_analyse.transitions)
        self._vignettes = {}        # {chemin: QPixmap}
        self._calcul = None         # (début, fin, fraction) de l'aperçu en cours de calcul
        self._duree_cmd = None
        self._tete = 0.0
        self._apercu = None         # (début, fin) de l'extrait d'aperçu chargé
        self._zoom = 1.0
        self.pas_image = 0.04       # durée d'une image du film (1/IPS), pour les flèches
        self._surbrillance = set()  # réglages mis en évidence (celui sous le curseur de l'éditeur)
        self._textes_pistes = {}    # {piste: texte}
        self._prise = None
        self._recalcul = None
        self._suit_defilement = False
        self._ajuster_hauteur()

    # ───── données
    def set_recalcul(self, fonction):
        """fonction(remplacements) → toutes les valeurs, pour suivre en direct les valeurs calculées."""
        self._recalcul = fonction

    def set_bloc(self, bloc):
        if self._prise:
            return
        self._pistes = _pistes_du_bloc(bloc)
        self._par_nom = {r.nom: r for r in bloc.tous}
        # le texte d'une piste (@Piste.texte), écrit dans son bloc
        self._textes_pistes = {nom: str(r.valeur) for r in bloc.tous if r.connu
                               for nom, role in r.etiquettes if role == "texte"}
        self._valeurs = {r.nom: r.valeur for r in bloc.tous if r.connu}
        self._ajuster_hauteur()
        self.update()

    def set_analyse(self, intervalles, duree, noms=None):
        """Les repères trouvés dans la commande ffmpeg, une rangée par chaîne ; noms : {étiquette: nom parlant}."""
        lignes = {}
        for iv in intervalles:
            lignes.setdefault(iv.ligne, []).append(iv)
        self._analyse = [((noms or {}).get(ligne, ligne), ivs) for ligne, ivs in lignes.items()]
        self._duree_cmd = duree
        self._ajuster_hauteur()
        self.update()

    def set_tete(self, t):
        self._tete = t
        self.update()

    def tete(self):
        return self._tete

    def set_apercu(self, debut, fin):
        self._apercu = (debut, fin) if fin is not None else None
        self.update()

    def set_calcul(self, debut, fin, fraction, libelle="Aperçu"):
        """Calcul en cours sur [debut, fin] (aperçu ou export) : fraction faite (0 à 1), ou debut None quand c'est
        fini."""
        self._calcul = (debut, fin, max(0.0, min(1.0, fraction or 0.0)), libelle) if debut is not None else None
        self.update()

    def set_sons(self, sons):
        self._sons = sons
        self._ajuster_hauteur()
        self.update()

    def set_medias(self, medias, courbes, transitions):
        """Les images d'entrée (avec leur vignette et la courbe d'intensité qui les module), les autres courbes et
        les fondus, lus dans la commande ffmpeg."""
        indexes = {m["index"] for m in medias}
        self._medias = medias
        self._courbes_medias = {}
        self._courbes_libres = []
        for c in courbes:
            if c["entree"] in indexes:
                self._courbes_medias.setdefault(c["entree"], []).append(c)
            else:
                self._courbes_libres.append(c)
        self._transitions = transitions
        for m in medias:
            if m["vignette"] and m["vignette"] not in self._vignettes:
                image = QPixmap(m["vignette"])
                self._vignettes[m["vignette"]] = image.scaledToHeight(H_MEDIA - 10, Qt.SmoothTransformation) \
                    if not image.isNull() else None
        self._ajuster_hauteur()
        self.update()

    def duree(self):
        return self._total() / 1.04

    def set_surbrillance(self, noms):
        noms = set(noms)
        if noms != self._surbrillance:
            self._surbrillance = noms
            self.update()

    def couleurs_reglages(self):
        """{nom de réglage: QColor} : la couleur de la (première) piste de chaque réglage étiqueté."""
        couleurs = {}
        for i, p in enumerate(self._pistes):
            c = QColor(COULEURS[i % len(COULEURS)])
            for r in (p["debut"], p["fin"], p["duree"], *p["marques"], *p["intervalles"], *p["listes"]):
                if r:
                    couleurs.setdefault(r.nom, c)
        return couleurs

    def piste_active(self, nom, t):
        """La piste « nom » contient-elle le temps t ? None si elle n'a pas de temps sur la timeline."""
        p = next((p for p in self._pistes if p["nom"] == nom), None)
        if p is None:
            return None
        d, f = self._bornes(p)
        if d is not None:
            return d <= t <= (f if f is not None else self.duree())
        paires = [ab for r in p["intervalles"] for ab in self._paires(r)]
        return any(a <= t <= b for a, b in paires) if paires else None

    def actifs(self, t):
        """[(réglage, index ou -1, QColor)] : les blocs qui contiennent le temps t et les repères tout proches."""
        proche = 3 / self._echelle()
        sortie = []
        for i, p in enumerate(self._pistes):
            sortie += self._actifs_piste(p, QColor(COULEURS[i % len(COULEURS)]), t, proche)
        return sortie

    def _actifs_piste(self, p, c, t, proche):
        """Ce qui, dans une piste, contient t (bloc, intervalles) ou en est à moins de proche secondes (repères)."""
        sortie = []
        d, f = self._bornes(p)
        if d is not None and d <= t <= (f if f is not None else self.duree()):
            sortie += [(r, -1, c) for r in (p["debut"], p["fin"], p["duree"]) if r]
        sortie += [(m, -1, c) for m in p["marques"] if (v := self._val(m)) is not None and abs(v - t) <= proche]
        sortie += [(r, k, c) for r in p["intervalles"] for k, (a, b) in enumerate(self._paires(r)) if a <= t <= b]
        sortie += [(r, k, c) for r in p["listes"] for k, v in enumerate(self._liste(r)) if abs(v - t) <= proche]
        return sortie

    # ───── géométrie
    def _total(self):
        fins = [self._duree_cmd or 0.0]
        for p in self._pistes:
            fins += [x for x in self._bornes(p) if x is not None]
            fins += [v for m in p["marques"] if (v := self._val(m)) is not None]
            fins += [b for r in p["intervalles"] for _, b in self._paires(r)]
            fins += [x for r in p["listes"] for x in self._liste(r)]
        fins += [iv.fin for _, ivs in self._analyse for iv in ivs]
        fins += [decalage + len(niveaux) * pas for _, decalage, pas, niveaux in self._sons]
        fins += [m["fin"] for m in self._medias] + [t["fin"] for t in self._transitions]
        return max(max(fins), 1.0) * 1.04

    def _duree_vue(self):
        return self._prise["total"] if self._prise and "total" in self._prise else self._total()

    def _echelle(self):
        return max(1e-6, (self.width() - ENTETE - 14) / self._duree_vue())

    def _x(self, t):
        return ENTETE + t * self._echelle()

    def _t(self, x):
        return (x - ENTETE) / self._echelle()

    def _val(self, r):
        return _nombre(self._valeurs.get(r.nom)) if r else None

    def _paires(self, r):
        v = self._valeurs.get(r.nom)
        if not isinstance(v, (list, tuple)):
            return []
        return [(float(e[0]), float(e[1])) for e in v
                if isinstance(e, (list, tuple)) and len(e) >= 2 and _nombre(e[0]) is not None and _nombre(e[1]) is not None]

    def _liste(self, r):
        v = self._valeurs.get(r.nom)
        return [float(x) for x in v if _nombre(x) is not None] if isinstance(v, (list, tuple)) else []

    def _bornes(self, p):
        if p["debut"]:
            d = self._val(p["debut"])
        elif p["duree"]:
            d = 0.0                         # une durée sans début : depuis 0
        else:
            d = None
        if p["fin"]:
            f = self._val(p["fin"])
        elif p["duree"] and d is not None:
            du = self._val(p["duree"])
            f = d + du if du is not None else None
        else:
            f = None
        if p["debut"] is None and f is not None:
            d = 0.0
        return d, f

    def _y_piste(self, i):
        return REGLE + i * H_PISTE

    def _y_son(self, i):
        return REGLE + len(self._pistes) * H_PISTE + i * H_SON

    def _y_media(self, i):
        return self._y_son(len(self._sons)) + i * H_MEDIA

    def _y_courbe(self, i):
        return self._y_media(len(self._medias)) + i * H_COURBE

    def _y_transitions(self):
        return self._y_courbe(len(self._courbes_libres))

    def _y_analyse(self):
        return self._y_transitions() + (H_TRANSITION if self._transitions else 0) + (ESPACE if self._analyse else 0)

    def _ajuster_hauteur(self):
        self.setMinimumHeight(max(120, int(self._y_analyse() + len(self._analyse) * H_ANALYSE + 10)))

    def _gauche_visible(self):
        return self.visibleRegion().boundingRect().left()

    def _haut_visible(self):
        """Le défilement vertical : la règle des temps est dessinée (et cliquable) à cette hauteur."""
        zone = self._zone()
        return zone.verticalScrollBar().value() if zone else 0

    # ───── zoom
    def _zone(self):
        w = self.parent()
        while w is not None and not isinstance(w, QScrollArea):
            w = w.parent()
        return w

    def showEvent(self, e):
        """Les en-têtes et la règle sont dessinés au bord de la partie visible : Qt, en faisant défiler, ne redessine que
        la bande découverte et laisse les anciens exemplaires (noms de pistes répétés, bandes coupées). Un redessin
        complet à chaque défilement l'évite."""
        super().showEvent(e)
        zone = self._zone()
        if zone is not None and not self._suit_defilement:
            zone.horizontalScrollBar().valueChanged.connect(self.update)
            zone.verticalScrollBar().valueChanged.connect(self.update)
            self._suit_defilement = True

    def zoom(self):
        return self._zoom

    def zoomer(self, facteur):
        """Zoom demandé par un bouton ou un raccourci : la tête de lecture reste à sa place à l'écran ; si elle est hors
        de la vue, c'est le centre de la vue qui ne bouge pas."""
        zone = self._zone()
        if zone is None:
            return
        gauche = zone.horizontalScrollBar().value()
        droite = gauche + zone.viewport().width()
        x = self._x(self._tete)
        if not gauche + ENTETE <= x <= droite:
            x = (gauche + ENTETE + droite) / 2
        self._zoomer(zone, facteur, x)

    def zoom_tout(self):
        """Revient à tout le film dans la largeur."""
        self.zoomer(1 / ZOOM_MAXI)

    def _zoomer(self, zone, facteur, x):
        """Multiplie le zoom ; le temps qui est au point x de la timeline reste au même endroit de l'écran."""
        t = self._t(x)
        decalage = x - zone.horizontalScrollBar().value()
        zoom = min(ZOOM_MAXI, max(1.0, self._zoom * facteur))
        self._zoom = 1.0 if zoom < 1.001 else zoom      # les arrondis d'un aller-retour ne laissent pas 100,0001 %
        self.setMinimumWidth(0 if self._zoom == 1 else int(zone.viewport().width() * self._zoom))
        self.resize(max(zone.viewport().width(), self.minimumWidth()), self.height())
        zone.horizontalScrollBar().setValue(int(self._x(t) - decalage))
        self.zoom_change.emit(self._zoom)

    def wheelEvent(self, e):
        zone = self._zone()
        if not (e.modifiers() & Qt.ControlModifier) or zone is None:
            return super().wheelEvent(e)
        self._zoomer(zone, CRAN_ZOOM if e.angleDelta().y() > 0 else 1 / CRAN_ZOOM, e.position().x())
        e.accept()

    # ───── clavier
    def _pas_fleche(self, mods):
        """Le pas d'une flèche : 10 s avec Ctrl, 1 s avec Maj, sinon une image du film."""
        if mods & Qt.ControlModifier:
            return 10.0
        if mods & Qt.ShiftModifier:
            return 1.0
        return self.pas_image

    def touche_tete(self, e):
        """Flèches : une image (Maj : 1 s, Ctrl : 10 s) ; Début / Fin (la fin du film, même si un son dépasse). Renvoie
        False si la touche n'est pas pour la tête."""
        touche, mods = e.key(), e.modifiers()
        if touche in (Qt.Key_Left, Qt.Key_Right):
            pas = self._pas_fleche(mods)
            t = self._tete + (pas if touche == Qt.Key_Right else -pas)
        elif touche in (Qt.Key_Home, Qt.Key_End):
            t = 0.0 if touche == Qt.Key_Home else self._duree_cmd or self.duree()
        else:
            return False
        t = round(max(0.0, min(t, self.duree())), 4)
        self.set_tete(t)
        self.deplacement.emit(t)
        e.accept()
        return True

    def keyPressEvent(self, e):
        if not self.touche_tete(e):
            super().keyPressEvent(e)

    # ───── ce qui est sous la souris
    def _cible(self, pos):
        """La _Cible sous le point pos, ou None (sous la dernière rangée)."""
        x, y = pos.x(), pos.y()
        if y < self._haut_visible() + REGLE:
            return _Cible("regle")
        i = int((y - REGLE) // H_PISTE)
        if 0 <= i < len(self._pistes):
            p = self._pistes[i]
            return self._cible_repere(p, x) or self._cible_intervalle(p, x) or self._cible_bloc(p, x)
        return self._cible_rangee(x, y)

    def _cible_repere(self, p, x):
        """Un repère de la piste (seul, ou élément d'une liste) à moins de PRISE - 1 pixels."""
        for m in p["marques"]:
            if (v := self._val(m)) is not None and abs(x - self._x(v)) <= PRISE - 1:
                return _Cible("marque", p, m)
        for r in p["listes"]:
            for k, v in enumerate(self._liste(r)):
                if abs(x - self._x(v)) <= PRISE - 1:
                    return _Cible("lmarque", p, r, k)
        return None

    def _cible_intervalle(self, p, x):
        """Le début, la fin ou le corps d'un intervalle de la piste."""
        for r in p["intervalles"]:
            for k, (a, b) in enumerate(self._paires(r)):
                if abs(x - self._x(a)) <= PRISE:
                    return _Cible("iv_debut", p, r, k)
                if abs(x - self._x(b)) <= PRISE:
                    return _Cible("iv_fin", p, r, k)
                if self._x(a) < x < self._x(b):
                    return _Cible("iv_corps", p, r, k)
        return None

    def _cible_bloc(self, p, x):
        """Le bord gauche, le bord droit ou le corps du bloc de la piste ; sinon la piste elle-même."""
        d, f = self._bornes(p)
        if p["debut"] and d is not None and abs(x - self._x(d)) <= PRISE:
            return _Cible("debut", p)
        if (p["fin"] or p["duree"]) and f is not None and abs(x - self._x(f)) <= PRISE:
            return _Cible("fin", p)
        if d is not None and f is not None and self._x(d) < x < self._x(f):
            return _Cible("corps", p)
        return _Cible("piste", p)

    def _cible_rangee(self, x, y):
        """Les rangées sous les pistes : sons, médias, courbes, transitions, analyse de la commande."""
        if (j := _rang(y, self._y_son(0), H_SON, len(self._sons))) >= 0:
            return _Cible("son", objet=self._sons[j])
        if (j := _rang(y, self._y_media(0), H_MEDIA, len(self._medias))) >= 0:
            return _Cible("media", objet=self._medias[j], temps=self._t(x))
        if (j := _rang(y, self._y_courbe(0), H_COURBE, len(self._courbes_libres))) >= 0:
            return _Cible("courbe", objet=self._courbes_libres[j], temps=self._t(x))
        if self._transitions and self._y_transitions() <= y < self._y_transitions() + H_TRANSITION:
            t = self._t(x)
            return _Cible("transition", objet=[tr for tr in self._transitions
                                                if tr["debut"] - 0.3 <= t <= tr["fin"] + 0.3])
        if (j := _rang(y, self._y_analyse(), H_ANALYSE, len(self._analyse))) >= 0:
            t, tol = self._t(x), 4 / self._echelle()
            return _Cible("analyse", objet=[iv for iv in self._analyse[j][1] if iv.debut - tol <= t <= iv.fin + tol])
        return None

    def _mobilite(self, c):
        """La cible peut-elle être glissée (ses réglages sont-ils des valeurs littérales du bloc) ?"""
        p = c.piste
        if c.genre == "marque":
            return _mobile(c.reglage)
        if c.genre in GENRES_LISTE:
            return _liste_mobile(c.reglage)
        if c.genre == "debut":
            return _mobile(p["debut"])
        if c.genre == "fin":
            return _mobile(p["fin"]) if p["fin"] else _mobile(p["duree"])
        if c.genre == "corps":
            return _mobile(p["debut"]) and (p["fin"] is None or _mobile(p["fin"]))
        return False

    def _reglages_de(self, c):
        p = c.piste
        if c.genre in GENRES_REGLAGE:
            return [c.reglage]
        if c.genre == "debut":
            return [p["debut"]]
        if c.genre == "fin":
            return [p["fin"] or p["duree"]]
        if c.genre in ("corps", "piste"):
            return [r for r in (p["debut"], p["fin"], p["duree"], *p["marques"], *p["intervalles"], *p["listes"]) if r]
        return []

    @staticmethod
    def _valeur_courbe(courbe, t):
        pts = courbe["points"]
        k = min(len(pts) - 1, max(0, round(t / pts[-1][0] * (len(pts) - 1)))) if pts[-1][0] else 0
        return pts[k][1]

    def _info(self, c):
        """La bulle d'aide de la cible : la rangée (média, courbe…) ou les réglages qu'elle montre."""
        infos = {"media": self._info_media, "courbe": self._info_courbe, "transition": _info_transition,
                 "son": _info_son, "analyse": _info_analyse}
        if c.genre in infos:
            return infos[c.genre](c)
        lignes = [self._info_reglage(r, c) for r in self._reglages_de(c)]
        return "\n".join(lignes) or None

    def _info_media(self, c):
        m, t = c.objet, c.temps
        lignes = [f"{m['nom']} ({m['genre']}, entrée #{m['index']})", f"{m['debut']:.2f} → {m['fin']:.2f} s"]
        for k in self._courbes_medias.get(m["index"], []):
            v = self._valeur_courbe(k, t)
            part = (v - k["mini"]) / (k["maxi"] - k["mini"])
            lignes.append(f"intensité à {t:.1f} s : {part * 100:.0f} %   ({k['nom']} {k['ligne']} = {v:.3f})")
        return "\n".join(lignes)

    def _info_courbe(self, c):
        k, t = c.objet, c.temps
        return f"{k['nom']} {k['ligne']}\nà {t:.1f} s : {self._valeur_courbe(k, t):.3f}   " \
               f"(de {k['mini']:.3f} à {k['maxi']:.3f})"

    def _info_reglage(self, r, c):
        """Une ligne de bulle : le réglage et sa valeur (l'élément visé pour une liste), son origine, son commentaire."""
        v = self._valeurs.get(r.nom)
        if c.genre in GENRES_LISTE and isinstance(v, (list, tuple)) and c.index < len(v):
            texte = f"{r.nom}[{c.index}] = {_fmt(v[c.index])}"
        else:
            texte = f"{r.nom} = {_fmt(v) if r.nom in self._valeurs else '?'}"
        if r.hors_bloc:
            texte += "   (valeur à la fin du script)"
        elif not r.modifiable:
            texte += f"   (calculé : {r.source})"
        if r.commentaire:
            texte += f"\n    {r.commentaire}"
        return texte

    # ───── souris
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        c = self._cible(e.position())
        if c and c.genre in GENRES_REGLAGE + GENRES_BLOC:
            p = c.piste
            regs = [p["debut"] or p["fin"] or p["duree"]] if c.genre == "corps" else self._reglages_de(c)
            if regs and regs[0]:
                self.choisi.emit(regs[0].nom, c.index)
        if c and self._mobilite(c):
            self._prise = {"cible": c, "x0": e.position().x(), "total": self._total(),
                           "depart": dict(self._valeurs), "rempl": {},
                           "bords": self._bords_mobiles(c), "points": self._points_aimants(c), "aimant": None}
            self.setCursor(Qt.ClosedHandCursor if c.genre in ("corps", "iv_corps") else Qt.SizeHorCursor)
        else:
            self._prise = {"tete": True}
            self._chercher(e.position().x())

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if self._prise:
            if self._prise.get("tete"):
                self._chercher(x)
            else:
                self._glisser(x, e)
            return
        c = self._cible(e.position())
        if c and self._mobilite(c):
            self.setCursor(Qt.OpenHandCursor if c.genre in ("corps", "iv_corps") else Qt.SizeHorCursor)
        else:
            self.unsetCursor()
        info = self._info(c) if c and c.genre != "regle" else None
        if info:
            QToolTip.showText(e.globalPosition().toPoint(), info, self)
        else:
            QToolTip.hideText()

    def mouseReleaseEvent(self, e):
        prise, self._prise = self._prise, None
        self.unsetCursor()
        if prise and prise.get("rempl"):
            changements = {n: v for n, v in prise["rempl"].items() if v != prise["depart"].get(n)}
            if changements:
                self.modifie.emit(changements)
        self.update()

    def _chercher(self, x):
        t = max(0.0, min(self._t(x), self.duree()))
        self.set_tete(t)
        self.deplacement.emit(t)

    def _bords_mobiles(self, c):
        """Les temps (au départ) des bords qui bougent avec la cible."""
        genre = c.genre
        if genre == "marque":
            return [self._val(c.reglage)]
        if genre == "lmarque":
            return [self._liste(c.reglage)[c.index]]
        if genre.startswith("iv_"):
            a, b = self._paires(c.reglage)[c.index]
            return {"iv_debut": [a], "iv_fin": [b], "iv_corps": [a, b]}[genre]
        d, f = self._bornes(c.piste)
        return [x for x in {"debut": [d], "fin": [f], "corps": [d, f]}[genre] if x is not None]

    def _points_aimants(self, c):
        """[(temps, nom)] : la tête de lecture, les bords des blocs et les repères, sauf ce qui est glissé."""
        points = [(self._tete, "tête de lecture")]
        for p in self._pistes:
            points += self._points_piste(p, c)
        return points

    def _points_piste(self, p, c):
        """Les points d'aimant d'une piste, dans l'ordre : bords du bloc, repères, intervalles, listes de repères."""
        nom = p["nom"].replace("_", " ")
        points = []
        if not (c.genre in GENRES_BLOC and c.piste is p):
            points += [(x, nom) for x in self._bornes(p) if x is not None]
        points += [(v, nom) for m in p["marques"]
                   if not c.glisse(("marque",), m) and (v := self._val(m)) is not None]
        points += self._points_intervalles(p, c, nom)
        points += [(v, nom) for r in p["listes"] for k, v in enumerate(self._liste(r))
                   if not c.glisse(("lmarque",), r, k)]
        return points

    def _points_intervalles(self, p, c, nom):
        """Le début et la fin de chaque intervalle de la piste (nommés « Piste 2 »…), sauf celui qu'on glisse."""
        points = []
        for r in p["intervalles"]:
            for k, (a, b) in enumerate(self._paires(r)):
                if not c.glisse(GENRES_INTERVALLE, r, k):
                    points += [(a, f"{nom} {k + 1}"), (b, f"{nom} {k + 1}")]
        return points

    def _glisser(self, x, e):
        """Pendant un glissement : les nouvelles valeurs de la cible (aimantées, ou calées sur le pas), suivies en
        direct ; elles sont envoyées au lâcher (mouseReleaseEvent)."""
        prise, c = self._prise, self._prise["cible"]
        depart = prise["depart"]
        dt = (x - prise["x0"]) / self._echelle()
        aimant = None
        if not e.modifiers() & Qt.ShiftModifier:
            dt, aimant = self._aimanter(prise, dt)
        prise["aimant"] = aimant
        pas = 0.01 if e.modifiers() & Qt.AltModifier else 0.1
        cale = _calage(aimant, pas)
        if c.genre == "marque":
            rempl = {c.reglage.nom: max(0.0, cale(depart[c.reglage.nom] + dt))}
        elif c.genre in GENRES_LISTE:
            rempl = {c.reglage.nom: _liste_glissee(c, depart[c.reglage.nom], dt, cale)}
        else:
            rempl = _bloc_glisse(c, depart, dt, cale)
        rempl = _entiers_gardes(rempl, depart)
        prise["rempl"] = rempl
        self._valeurs = {**depart, **(self._recalcul(rempl) if self._recalcul else rempl)}
        self.update()
        info = self._info(c) or ""
        if aimant:
            info += f"\n⇥ collé à : {aimant[1]} ({aimant[0]:.3f} s)"
        QToolTip.showText(e.globalPosition().toPoint(), info, self)

    def _aimanter(self, prise, dt):
        """Le bord glissé le plus proche d'un point d'aimant (à moins de AIMANT pixels) s'y colle exactement :
        (nouveau décalage, (temps, nom du point)) ; (dt, None) si aucun point n'est assez près."""
        seuil, meilleur = AIMANT / self._echelle(), None
        for bord in prise["bords"]:
            for t, nom in prise["points"]:
                ecart = abs(bord + dt - t)
                if ecart <= seuil and (meilleur is None or ecart < meilleur[0]):
                    meilleur = (ecart, t - bord, t, nom)
        return (meilleur[1], meilleur[2:]) if meilleur else (dt, None)

    # ───── dessin
    # Un seul pinceau (QPainter) traverse toutes les étapes, dans cet ordre : chacune peut compter sur l'état (police,
    # trait, remplissage) laissé par les précédentes. Changer l'ordre peut donc changer le dessin.
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = _Toile(self, p)
        p.fillRect(self.rect(), QColor("#1d1f24"))
        p.fillRect(QRectF(0, 0, t.W, REGLE), QColor("#2b2e36"))
        self._dessiner_apercu_charge(t)
        self._dessiner_graduations(t)
        self._dessiner_calcul(t)
        for i, piste in enumerate(self._pistes):
            self._dessiner_piste(t, i, piste)
        self._dessiner_sons(t)
        self._dessiner_medias(t)
        self._dessiner_courbes_libres(t)
        self._dessiner_transitions(t)
        self._dessiner_analyse(t)
        self._dessiner_fin_commande(t)
        self._dessiner_entetes(t)
        self._dessiner_aimant(t)
        self._dessiner_regle_figee(t)
        self._dessiner_tete(t)
        p.end()

    def _dessiner_regle_figee(self, t):
        """Pistes défilées vers le bas : la règle (extrait d'aperçu, graduations, calcul en cours) est redessinée en haut
        de la partie visible, par-dessus les pistes."""
        if not t.v:
            return
        p = t.p
        p.save()
        p.translate(0, t.v)
        p.setClipRect(QRectF(0, 0, t.W, REGLE))
        p.fillRect(QRectF(0, 0, t.W, REGLE), QColor("#2b2e36"))
        self._dessiner_apercu_charge(t)
        self._dessiner_graduations(t)
        self._dessiner_calcul(t)
        p.fillRect(QRectF(t.g, 0, ENTETE, REGLE), QColor("#2b2e36"))
        p.restore()

    def _dessiner_apercu_charge(self, t):
        """L'extrait d'aperçu chargé, en bleu pâle sur la règle."""
        if self._apercu:
            a, b = self._apercu
            t.p.fillRect(QRectF(self._x(a), 0, self._x(b) - self._x(a), REGLE), QColor(90, 160, 255, 50))

    def _dessiner_graduations(self, t):
        p = t.p
        pas = next((s for s in (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300) if s * self._echelle() >= 60), 600)
        p.setFont(t.petite)
        for k in range(int(t.total / (pas / 5)) + 1):
            temps = round(k * pas / 5, 3)
            x = self._x(temps)
            if k % 5 == 0:
                p.setPen(QColor("#8a8f9c"))
                p.drawLine(QPointF(x, REGLE - 9), QPointF(x, REGLE))
                p.drawText(QPointF(x + 3, REGLE - 11), _etiquette_temps(temps, pas))
                p.setPen(QColor(255, 255, 255, 14))
                p.drawLine(QPointF(x, REGLE), QPointF(x, t.H))
            else:
                p.setPen(QColor("#5d6270"))
                p.drawLine(QPointF(x, REGLE - 4), QPointF(x, REGLE))

    def _dessiner_calcul(self, t):
        """L'aperçu ou l'export en cours de calcul : la bande se remplit, avec le pourcentage."""
        if not self._calcul:
            return
        p = t.p
        a, b, fraction, libelle = self._calcul
        xa, xb = self._x(a), self._x(b)
        p.fillRect(QRectF(xa, 2, xb - xa, REGLE - 4), QColor(108, 176, 245, 55))
        p.fillRect(QRectF(xa, 2, (xb - xa) * fraction, REGLE - 4), QColor("#6cb0f5"))
        texte = f"{libelle} {fraction * 100:.0f} %"
        p.setFont(t.petite)
        largeur = QFontMetrics(t.petite).horizontalAdvance(texte) + 10
        dedans = xb - xa >= largeur                 # le texte tient dans la bande
        zone = QRectF(xa, 0, xb - xa, REGLE) if dedans else QRectF(xb + 4, 0, largeur, REGLE)
        p.setPen(QColor("#0d1b2a") if dedans and fraction > 0.5 else QColor("#ffffff"))
        p.drawText(zone, Qt.AlignCenter, texte)

    def _dessiner_piste(self, t, i, piste):
        """Une piste : son bloc (début, fin, durée), ses intervalles et ses repères."""
        p, y = t.p, self._y_piste(i)
        coul = QColor(COULEURS[i % len(COULEURS)])
        if i % 2:
            p.fillRect(QRectF(0, y, t.W, H_PISTE), QColor(255, 255, 255, 7))
        self._dessiner_bloc_piste(t, piste, y, coul)
        self._dessiner_reperes_piste(t, piste, y, coul)

    def _dessiner_bloc_piste(self, t, piste, y, coul):
        """Le bloc de la piste, de son début à sa fin (ouvert jusqu'au bout du film s'il n'a pas de fin)."""
        d, f = self._bornes(piste)
        if d is None:
            return
        fin = f if f is not None else t.total
        r = QRectF(self._x(d), y + 5, max(2.0, self._x(fin) - self._x(d)), H_PISTE - 10)
        vif = any(x and x.nom in self._surbrillance for x in (piste["debut"], piste["fin"], piste["duree"]))
        temps = f"{d:.2f} → {f:.2f} s" if f is not None else f"dès {d:.2f} s"
        self._bloc(t.p, r, coul, f is None, _mobile(piste["debut"]),
                   f is not None and _mobile(piste["fin"] or piste["duree"]),
                   self._textes_pistes.get(piste["nom"], temps), t.fm, vif)

    def _dessiner_reperes_piste(self, t, piste, y, coul):
        """Les intervalles (un bloc numéroté par paire) et les repères de la piste."""
        p = t.p
        for rv in piste["intervalles"]:
            for k, (a, b) in enumerate(self._paires(rv)):
                r = QRectF(self._x(a), y + 5, max(2.0, self._x(b) - self._x(a)), H_PISTE - 10)
                self._bloc(p, r, coul, False, _liste_mobile(rv), _liste_mobile(rv), f"{k + 1}", t.fm,
                           rv.nom in self._surbrillance)
        for m in piste["marques"]:
            if (v := self._val(m)) is not None:
                self._marque(p, self._x(v), y, coul, _mobile(m))
        for rl in piste["listes"]:
            for v in self._liste(rl):
                self._marque(p, self._x(v), y, coul, _liste_mobile(rl))

    def _dessiner_sons(self, t):
        """Les formes d'onde, symétriques, seulement sur la partie visible."""
        p = t.p
        visible = self.visibleRegion().boundingRect()
        for j, (_, decalage, pas, niveaux) in enumerate(self._sons):
            y = self._y_son(j)
            milieu, demi = y + H_SON / 2, H_SON / 2 - 4
            p.fillRect(QRectF(0, y, t.W, H_SON), QColor(63, 193, 192, 12))
            p.setPen(QPen(QColor(COULEUR_SON), 1))
            x0 = max(int(self._x(decalage)), visible.left(), ENTETE)
            x1 = min(int(self._x(decalage + len(niveaux) * pas)), visible.right())
            for x in range(x0, x1 + 1):
                a = int((self._t(x) - decalage) / pas)
                b = max(a + 1, int((self._t(x + 1) - decalage) / pas))
                if 0 <= a < len(niveaux):
                    h = max(0.5, max(niveaux[a:b]) * demi)
                    p.drawLine(QPointF(x + 0.5, milieu - h), QPointF(x + 0.5, milieu + h))

    def _dessiner_medias(self, t):
        """Les images d'entrée : une barre, la vignette au début, la courbe d'intensité par-dessus."""
        p = t.p
        for j, m in enumerate(self._medias):
            y = self._y_media(j)
            p.fillRect(QRectF(0, y, t.W, H_MEDIA), QColor(255, 255, 255, 6 if j % 2 else 0))
            r = QRectF(self._x(m["debut"]), y + 4, max(2.0, self._x(m["fin"]) - self._x(m["debut"])), H_MEDIA - 8)
            p.setPen(QPen(QColor("#5d6270"), 1))
            p.setBrush(QColor(90, 96, 112, 120))
            p.drawRoundedRect(r, 3, 3)
            vignette = self._vignettes.get(m["vignette"]) if m["vignette"] else None
            if vignette is not None:
                p.save()
                p.setClipRect(r)
                p.drawPixmap(QPointF(r.left() + 1, r.top() + 1), vignette)
                p.restore()
            for k in self._courbes_medias.get(m["index"], []):
                self._courbe(p, k, r)

    def _dessiner_courbes_libres(self, t):
        """Les courbes sans image (volume…)."""
        for j, k in enumerate(self._courbes_libres):
            y = self._y_courbe(j)
            self._courbe(t.p, k, QRectF(self._x(0), y + 3, self._x(k["points"][-1][0]) - self._x(0), H_COURBE - 6))

    def _dessiner_transitions(self, t):
        """Les fondus : des rampes (ouverture qui monte, fermeture qui descend, fondu enchaîné en croix)."""
        if not self._transitions:
            return
        p = t.p
        y0 = self._y_transitions()
        haut, bas = y0 + 4, y0 + H_TRANSITION - 4
        for tr in self._transitions:
            xa, xb = self._x(tr["debut"]), self._x(tr["fin"])
            couleur = QColor(COULEUR_SON if tr["son"] else "#c8ccd4")
            couleur.setAlpha(150)
            p.setPen(QPen(couleur.lighter(120), 1))
            p.setBrush(couleur)
            if tr["genre"] == "entree":
                p.drawPolygon(QPolygonF([QPointF(xa, bas), QPointF(xb, haut), QPointF(xb, bas)]))
            elif tr["genre"] == "sortie":
                p.drawPolygon(QPolygonF([QPointF(xa, haut), QPointF(xb, bas), QPointF(xa, bas)]))
            else:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(couleur.lighter(130), 2))
                p.drawLine(QPointF(xa, haut), QPointF(xb, bas))
                p.drawLine(QPointF(xa, bas), QPointF(xb, haut))

    def _dessiner_analyse(self, t):
        """L'analyse de la commande ffmpeg : une rangée par chaîne, un trait ou une barre par repère."""
        if not self._analyse:
            return
        p = t.p
        ya = self._y_analyse()
        p.setPen(QColor(255, 255, 255, 30))
        p.drawLine(QPointF(0, ya - ESPACE / 2), QPointF(t.W, ya - ESPACE / 2))
        for j, (_, ivs) in enumerate(self._analyse):
            y = ya + j * H_ANALYSE
            for iv in ivs:
                x0 = self._x(iv.debut)
                if iv.fin > iv.debut:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(140, 148, 165, 110))
                    p.drawRoundedRect(QRectF(x0, y + 3, max(1.5, self._x(iv.fin) - x0), H_ANALYSE - 6), 2, 2)
                else:
                    p.setPen(QPen(QColor(170, 176, 190, 170), 1))
                    p.drawLine(QPointF(x0, y + 2), QPointF(x0, y + H_ANALYSE - 2))

    def _dessiner_fin_commande(self, t):
        """La fin de la commande ffmpeg (-t), en pointillé."""
        if self._duree_cmd:
            x = self._x(self._duree_cmd)
            t.p.setPen(QPen(QColor("#9aa0ad"), 1, Qt.DashLine))
            t.p.drawLine(QPointF(x, REGLE), QPointF(x, t.H))

    # en-têtes : fixes au bord gauche de la partie visible quand on fait défiler
    def _dessiner_entetes(self, t):
        p, g = t.p, t.g
        p.fillRect(QRectF(g, 0, ENTETE, t.H), QColor("#25272e"))
        p.fillRect(QRectF(g, 0, ENTETE, REGLE), QColor("#2b2e36"))
        p.setFont(t.normale)
        for i, piste in enumerate(self._pistes):
            y = self._y_piste(i)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(COULEURS[i % len(COULEURS)]))
            p.drawRoundedRect(QRectF(g + 10, y + H_PISTE / 2 - 5, 10, 10), 2, 2)
            p.setPen(QColor("#d7dae0"))
            p.drawText(QRectF(g + 26, y, ENTETE - 30, H_PISTE), Qt.AlignVCenter | Qt.AlignLeft,
                       t.fmn.elidedText(piste["nom"].replace("_", " "), Qt.ElideRight, ENTETE - 32))
        for j, (nom, *_) in enumerate(self._sons):
            self._entete(t, self._y_son(j), H_SON, "Son", nom, COULEUR_SON, rond=True)
        for j, m in enumerate(self._medias):
            self._entete(t, self._y_media(j), H_MEDIA, _titre_media(m["genre"]), m["nom"], "#8a8f9c")
        for j, k in enumerate(self._courbes_libres):
            self._entete(t, self._y_courbe(j), H_COURBE, k["nom"], k["ligne"], COULEUR_COURBE, rond=True)
        if self._transitions:
            self._entete(t, self._y_transitions(), H_TRANSITION, "Transitions", "", "#c8ccd4")
        self._entetes_analyse(t)
        if not self._pistes and not self._analyse:
            p.setPen(QColor("#6b7080"))
            p.drawText(QRectF(ENTETE, REGLE, t.W - ENTETE, t.H - REGLE), Qt.AlignCenter,
                       "Aucune piste : ajoutez des étiquettes @Piste.debut / .fin aux réglages du script.")

    def _entete(self, t, y, hauteur, titre, sous_titre, couleur, rond=False):
        """L'en-tête d'une rangée : une pastille, le titre et, en petit dessous, le sous-titre."""
        p, g = t.p, t.g
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(couleur))
        arrondi = 5 if rond else 2
        p.drawRoundedRect(QRectF(g + 10, y + hauteur / 2 - 5, 10, 10), arrondi, arrondi)
        p.setFont(t.normale)
        p.setPen(QColor("#d7dae0"))
        titre = t.fmn.elidedText(titre, Qt.ElideRight, ENTETE - 32)
        if not sous_titre:
            p.drawText(QRectF(g + 26, y, ENTETE - 30, hauteur), Qt.AlignVCenter | Qt.AlignLeft, titre)
            return
        p.drawText(QRectF(g + 26, y, ENTETE - 30, hauteur / 2), Qt.AlignBottom | Qt.AlignLeft, titre)
        p.setFont(t.petite)
        p.setPen(QColor("#8a8f9c"))
        p.drawText(QRectF(g + 26, y + hauteur / 2, ENTETE - 30, hauteur / 2), Qt.AlignTop | Qt.AlignLeft,
                   t.fm.elidedText(sous_titre, Qt.ElideMiddle, ENTETE - 32))

    def _entetes_analyse(self, t):
        if not self._analyse:
            return
        p, g = t.p, t.g
        ya = self._y_analyse()
        p.setFont(t.petite)
        p.setPen(QColor("#6b7080"))
        p.drawText(QRectF(g + 10, ya - ESPACE, ENTETE - 14, ESPACE), Qt.AlignVCenter,
                   t.fm.elidedText("Commande ffmpeg", Qt.ElideRight, ENTETE - 14))
        for j, (ligne, _) in enumerate(self._analyse):
            p.drawText(QRectF(g + 10, ya + j * H_ANALYSE, ENTETE - 14, H_ANALYSE), Qt.AlignVCenter | Qt.AlignLeft,
                       t.fm.elidedText(ligne, Qt.ElideRight, ENTETE - 14))

    def _dessiner_aimant(self, t):
        """Le point où l'aimant colle le bord glissé : une ligne jaune."""
        if self._prise and self._prise.get("aimant"):
            x = self._x(self._prise["aimant"][0])
            t.p.setPen(QPen(QColor("#ffd75e"), 1.5, Qt.DashLine))
            t.p.drawLine(QPointF(x, REGLE), QPointF(x, t.H))

    def _dessiner_tete(self, t):
        p, x = t.p, self._x(self._tete)
        p.setPen(QPen(QColor("#ff5c5c"), 1.5))
        p.drawLine(QPointF(x, t.v), QPointF(x, t.H))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ff5c5c"))
        p.drawPolygon(QPolygonF([QPointF(x - 6, t.v), QPointF(x + 6, t.v), QPointF(x, t.v + 9)]))

    def _bloc(self, p, r, coul, ouvert, bord_gauche, bord_droit, texte, fm, vif=False):
        fond = QColor(coul)
        fond.setAlpha(70 if ouvert else 150)
        p.setBrush(fond)
        p.setPen(QPen(QColor("#ffffff"), 2) if vif else QPen(coul.lighter(130), 1))
        p.drawRoundedRect(r, 4, 4)
        poignee = QColor(255, 255, 255, 200)
        if bord_gauche:
            p.fillRect(QRectF(r.left() + 1, r.top() + 4, 3, r.height() - 8), poignee)
        if bord_droit and not ouvert:
            p.fillRect(QRectF(r.right() - 4, r.top() + 4, 3, r.height() - 8), poignee)
        court = fm.elidedText(texte, Qt.ElideRight, int(r.width()) - 14)     # raccourci avec « … » s'il ne tient pas
        if court and court != "…":
            p.setPen(QColor("#ffffff"))
            p.drawText(r.adjusted(7, 0, -7, 0), Qt.AlignVCenter | Qt.AlignLeft, court)

    def _courbe(self, p, courbe, r):
        """Une courbe ramenée à la hauteur de r (de son minimum à son maximum), aire remplie, sur la partie visible."""
        visible = self.visibleRegion().boundingRect()
        etendue = (courbe["maxi"] - courbe["mini"]) or 1.0
        points = [QPointF(self._x(t), r.bottom() - (v - courbe["mini"]) / etendue * r.height())
                  for t, v in courbe["points"] if visible.left() - 20 <= self._x(t) <= visible.right() + 20]
        if len(points) < 2:
            return
        fond = QColor(COULEUR_COURBE)
        fond.setAlpha(45)
        p.setPen(Qt.NoPen)
        p.setBrush(fond)
        p.drawPolygon(QPolygonF([QPointF(points[0].x(), r.bottom()), *points, QPointF(points[-1].x(), r.bottom())]))
        p.setPen(QPen(QColor(COULEUR_COURBE), 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(QPolygonF(points))

    def _marque(self, p, x, y, coul, mobile):
        p.setPen(QPen(coul.lighter(150), 1.5))
        p.drawLine(QPointF(x, y + 4), QPointF(x, y + H_PISTE - 3))
        p.setPen(QPen(coul.lighter(150), 1))
        p.setBrush(QColor("#ffffff") if mobile else coul)
        p.drawPolygon(QPolygonF([QPointF(x, y + 2), QPointF(x + 5, y + 7), QPointF(x, y + 12), QPointF(x - 5, y + 7)]))
