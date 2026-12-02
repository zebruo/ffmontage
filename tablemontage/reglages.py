"""Lecture et réécriture du bloc « # ── RÉGLAGES » d'un script de montage.

Convention (voir README.md) :

    # ── RÉGLAGES ──────────────
    TITRE = "Un chemin tranquille"   # le texte du titre
    VOLUME = 0.5                     # volume de la musique [0..2]
    T_TITRE = 3.8                    # fin du titre @Titre.fin
    DEBUT = T_TITRE - 0.8            # valeur calculée : affichée, non modifiable @Animation.debut
    # ── FIN RÉGLAGES ──────────

Dans le commentaire d'une ligne :
    [min..max]                         bornes du champ (curseur si les deux sont données)
    @Piste.debut / .fin / .duree       place la valeur sur la timeline (secondes depuis le début du film)
    @Piste.marque                      un repère sur la piste
    @Piste.intervalles                 une liste de paires (début, fin) : un bloc par paire
    @Piste.marques                     une liste de temps : un repère par valeur
    @Piste.texte / .police / .taille / .couleur / .position
                                       l'apparence d'un texte du film (couleur "#RRGGBB", position (x, y) en pixels
                                       de l'image) : choix de couleur, de police, et poignée à déplacer sur l'aperçu
    @fichier / @dossier                bouton de choix de fichier ou de dossier
    @couleur / @police / @position     les mêmes outils, pour une valeur qui n'appartient pas à une piste
    @apercu=valeur                     valeur utilisée pour les aperçus (ex. IPS = 30  # @apercu=10 : plus rapide)
    @nom=Nom_affiché                   le nom du réglage dans le panneau (les _ deviennent des espaces) ; pour
                                       « W, H = … » : @nom=Largeur,Hauteur
Une ligne « # ── Titre » à l'intérieur du bloc ouvre une section dans le panneau.
Seules les valeurs littérales (nombre, texte, booléen, liste…) sont modifiables ; le reste est calculé à partir
des réglages précédents (opérations, round/min/max…) et seulement affiché.
Les étiquettes @Piste.role marchent aussi sur les lignes hors du bloc (en MAJUSCULES, au premier niveau du script) :
leur valeur, inconnue avant l'exécution, est celle qu'avait la variable à la fin du script ; elle n'est pas modifiable.
    @resultat                          (hors du bloc) la valeur s'affiche aussi dans le panneau, section « Résultats
                                       du script » (ex. le nombre d'images trouvées)
"""
import ast
import io
import operator
import re
import tokenize
from dataclasses import dataclass, field

DEBUT_BLOC = re.compile(r"^\s*#\s*[─━—=-]+\s*R[ÉE]GLAGES\b", re.I)
FIN_BLOC = re.compile(r"^\s*#\s*[─━—=-]+\s*FIN\b", re.I)
SECTION = re.compile(r"^\s*#\s*[─━—=-]{2,}")          # une ligne de section « # ── Titre ── » (son début)
TIRETS = "─━—=-"
BORNES = re.compile(r"\[\s*(-?\d+(?:\.\d*)?)\s*\.\.\s*(-?\d+(?:\.\d*)?)\s*\]")
ETIQUETTE = re.compile(r"@(\w+)(?:\.(\w+))?")
APERCU = re.compile(r"@aper[çc]u=(\S+)", re.I)
NOM_AFFICHE = re.compile(r"@nom=(\S+)", re.I)
ROLES = {"debut": "debut", "début": "debut", "fin": "fin", "duree": "duree", "durée": "duree", "marque": "marque",
         "intervalles": "intervalles", "marques": "marques",
         "texte": "texte", "police": "police", "taille": "taille", "couleur": "couleur", "position": "position"}
ROLES_TEMPS = {"debut", "fin", "duree", "marque", "intervalles", "marques"}      # ceux de la timeline
CHOIX = {"fichier", "dossier", "couleur", "police", "position"}                    # un outil dans le panneau
RESULTAT = {"resultat", "résultat"}                                                 # hors du bloc : dans le panneau
MAJUSCULES = re.compile(r"^[A-Z][A-Z0-9_]*$")


@dataclass
class Reglage:
    nom: str
    ligne: int
    source: str                     # le texte de la valeur dans le script
    noeud: ast.expr | None
    modifiable: bool                # valeur littérale : on peut la réécrire
    position: tuple = ()            # (ligne, colonne, ligne de fin, colonne de fin), en caractères
    valeur: object = None
    connu: bool = False             # valeur calculable sans lancer le script
    commentaire: str = ""
    mini: float | None = None
    maxi: float | None = None
    etiquettes: list = field(default_factory=list)   # [(piste, role)]
    choix: str | None = None        # "fichier", "dossier", "couleur", "police" ou "position"
    hors_bloc: bool = False         # ligne étiquetée hors du bloc : valeur connue seulement après exécution
    resultat: bool = False          # hors du bloc, @resultat : affiché dans le panneau (Résultats du script)
    apercu: str | None = None       # texte de la valeur à utiliser pour les aperçus
    libelle: str | None = None      # nom affiché dans le panneau (@nom=…), sinon le nom de la variable
    elements: list = field(default_factory=list)     # positions des éléments d'une liste ou d'un tuple


@dataclass
class Section:
    titre: str
    ligne: int


@dataclass
class Bloc:
    elements: list = field(default_factory=list)     # Reglage et Section, dans l'ordre du fichier
    trouve: bool = False
    erreur: str | None = None

    @property
    def reglages(self):
        """Les réglages du bloc (ceux du panneau)."""
        return [e for e in self.elements if isinstance(e, Reglage) and not e.hors_bloc]

    @property
    def resultats(self):
        """Les lignes hors du bloc étiquetées @resultat (section « Résultats du script » du panneau)."""
        return [e for e in self.elements if isinstance(e, Reglage) and e.resultat]

    @property
    def tous(self):
        """Les réglages du bloc puis les lignes étiquetées hors du bloc (ceux de la timeline)."""
        return [e for e in self.elements if isinstance(e, Reglage)]

    def appliquer_execution(self, valeurs):
        """Complète les valeurs inconnues avec celles qu'avaient les variables à la fin du script."""
        for r in self.tous:
            if not r.connu and r.nom in valeurs:
                r.valeur, r.connu = valeurs[r.nom], True


def titre_section(ligne):
    """Le titre d'une ligne de section (« # ── Titre ── » → « Titre » ; « » si elle n'en a pas), None si la ligne n'est
    pas une section. Pas d'expression régulière pour la fin de ligne : de simples strip, sans retour en arrière."""
    m = SECTION.match(ligne)
    if m is None:
        return None
    return ligne[m.end():].strip().rstrip(TIRETS).strip()


# ───── évaluation des valeurs calculées (sans exécuter le script)
class _Inconnu(Exception):
    pass


_OPERATEURS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
               ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNAIRES = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Not: operator.not_}
_FONCTIONS = {"round": round, "min": min, "max": max, "abs": abs, "int": int, "float": float, "str": str, "len": len}
_CONVERSIONS = {115: str, 114: repr, 97: ascii}         # !s, !r, !a d'une f-string


def _evaluer(n, env):
    """La valeur de l'expression n, avec les valeurs déjà connues (env) ; _Inconnu si elle ne se calcule pas sans
    lancer le script."""
    evaluateur = _EVALUATEURS.get(type(n))
    if evaluateur is None:
        raise _Inconnu(type(n).__name__)
    return evaluateur(n, env)


def _evaluer_nom(n, env):
    if n.id in env:
        return env[n.id]
    raise _Inconnu(n.id)


def _evaluer_binaire(n, env):
    if type(n.op) not in _OPERATEURS:
        raise _Inconnu("BinOp")
    return _OPERATEURS[type(n.op)](_evaluer(n.left, env), _evaluer(n.right, env))


def _evaluer_unaire(n, env):
    v = _evaluer(n.operand, env)
    if type(n.op) not in _UNAIRES:
        raise _Inconnu("UnaryOp")
    return _UNAIRES[type(n.op)](v)


def _evaluer_suite(n, env):
    elements = [_evaluer(e, env) for e in n.elts]
    return tuple(elements) if isinstance(n, ast.Tuple) else elements


def _evaluer_dict(n, env):
    if None in n.keys:                  # {**autre} : inconnu
        raise _Inconnu("Dict")
    return {_evaluer(k, env): _evaluer(v, env) for k, v in zip(n.keys, n.values)}


def _evaluer_appel(n, env):
    if not (isinstance(n.func, ast.Name) and n.func.id in _FONCTIONS and not n.keywords):
        raise _Inconnu("Call")
    return _FONCTIONS[n.func.id](*[_evaluer(a, env) for a in n.args])


def _evaluer_fstring(n, env):
    morceaux = []
    for v in n.values:
        if isinstance(v, ast.Constant):
            morceaux.append(str(v.value))
            continue
        x = _CONVERSIONS.get(v.conversion, lambda y: y)(_evaluer(v.value, env))
        morceaux.append(format(x, _evaluer(v.format_spec, env) if v.format_spec else ""))
    return "".join(morceaux)


_EVALUATEURS = {ast.Constant: lambda n, env: n.value, ast.Name: _evaluer_nom, ast.BinOp: _evaluer_binaire,
                ast.UnaryOp: _evaluer_unaire, ast.Tuple: _evaluer_suite, ast.List: _evaluer_suite,
                ast.Dict: _evaluer_dict, ast.Call: _evaluer_appel, ast.JoinedStr: _evaluer_fstring}


def _litteral(n):
    if n is None:
        return False
    if isinstance(n, ast.Constant):
        return isinstance(n.value, (bool, int, float, str))
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)) and isinstance(n.operand, ast.Constant):
        return isinstance(n.operand.value, (int, float)) and not isinstance(n.operand.value, bool)
    if isinstance(n, (ast.Tuple, ast.List, ast.Dict, ast.Set)):
        try:
            ast.literal_eval(n)
            return True
        except ValueError:
            return False
    return False


# ───── lecture
def _limites_bloc(lignes, arbre):
    """(début, fin) : les numéros des lignes repères du bloc ; (0, 0) sans bloc. Sans ligne « FIN RÉGLAGES », le
    bloc s'arrête à la première instruction qui n'est pas une affectation."""
    debut = next((i + 1 for i, l in enumerate(lignes) if DEBUT_BLOC.match(l)), None)
    if debut is None:
        return 0, 0
    fin = next((i + 1 for i in range(debut, len(lignes)) if FIN_BLOC.match(lignes[i])), None)
    if fin is None:
        fin = next((n.lineno for n in arbre.body if n.lineno > debut and not isinstance(n, (ast.Assign, ast.AnnAssign))),
                   len(lignes) + 1)
    return debut, fin


def _commentaires(texte):
    """{numéro de ligne: commentaire sans le « # »} (le premier de la ligne)."""
    commentaires = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(texte).readline):
            if tok.type == tokenize.COMMENT:
                commentaires.setdefault(tok.start[0], tok.string[1:].strip())
    except (tokenize.TokenError, SyntaxError):
        pass
    return commentaires


def _sections(lignes, debut, fin, occupees):
    """Les sections du bloc : les lignes « # ── Titre » qui ont un titre, hors des affectations."""
    sections = []
    for i in range(debut + 1, fin):
        if i not in occupees and (titre := titre_section(lignes[i - 1])):
            sections.append(Section(titre, i))
    return sections


def _paires(n):
    """[(nom, nœud de sa valeur)] d'une affectation « A = … » ou « A, B = …, … » (nœud None si on ne peut pas
    séparer les valeurs) ; None pour une autre cible (A[0] = …, A.b = …)."""
    cible = n.targets[0] if isinstance(n, ast.Assign) and len(n.targets) == 1 else getattr(n, "target", None)
    if isinstance(cible, ast.Name):
        return [(cible.id, n.value)]
    if isinstance(cible, ast.Tuple) and all(isinstance(e, ast.Name) for e in cible.elts):
        if isinstance(n.value, ast.Tuple) and len(n.value.elts) == len(cible.elts):
            return [(e.id, v) for e, v in zip(cible.elts, n.value.elts)]
        return [(e.id, None) for e in cible.elts]
    return None


@dataclass
class _Etiquettes:
    """Ce qu'on tire du commentaire d'une affectation."""
    propre: str = ""                # le commentaire sans les étiquettes ni les bornes
    mini: float | None = None
    maxi: float | None = None
    choix: str | None = None
    apercu: str | None = None
    libelles: list = field(default_factory=list)     # @nom=A,B : un nom par variable
    etiquettes: list = field(default_factory=list)   # [(piste, rôle)]
    resultat: bool = False

    @classmethod
    def lire(cls, com, hors_bloc):
        e = cls()
        if m := APERCU.search(com):
            e.apercu = m.group(1)
            com = APERCU.sub("", com)
        if m := NOM_AFFICHE.search(com):
            e.libelles = [x.replace("_", " ").strip() for x in m.group(1).split(",")]
            com = NOM_AFFICHE.sub("", com)
        if m := BORNES.search(com):
            e.mini, e.maxi = float(m.group(1)), float(m.group(2))
        for m in ETIQUETTE.finditer(com):
            e._ajouter(m.group(1), m.group(2), hors_bloc)
        e.propre = re.sub(r"\s{2,}", " ", ETIQUETTE.sub("", BORNES.sub("", com))).strip(" ·")
        return e

    def _ajouter(self, nom, role, hors_bloc):
        """Une étiquette @nom ou @nom.role : un outil du panneau, @resultat, ou un rôle de piste."""
        if not role:
            if nom.lower() in CHOIX:
                self.choix = nom.lower()
            elif nom.lower() in RESULTAT:
                self.resultat = hors_bloc
        elif role.lower() in ROLES:
            role = ROLES[role.lower()]
            self.etiquettes.append((nom, role))
            if role in CHOIX:
                self.choix = role


def _libelle(libelles, k):
    """Le nom affiché de la k-ième variable de l'affectation : son nom dans @nom=A,B, ou le nom unique pour toutes."""
    if len(libelles) > 1:
        return libelles[k] if k < len(libelles) else None
    return libelles[0] if libelles else None


class _Lecteur:
    """Lit les affectations d'un script : commentaires, positions (en caractères), réglages."""

    def __init__(self, texte, lignes):
        self.texte, self.lignes = texte, lignes
        self.commentaires = _commentaires(texte)

    def colonne(self, ligne, octets):
        """ast donne des positions en octets UTF-8 : la colonne en caractères."""
        return len(self.lignes[ligne - 1].encode("utf-8")[:octets].decode("utf-8", "replace"))

    def position(self, n):
        return (n.lineno, self.colonne(n.lineno, n.col_offset), n.end_lineno, self.colonne(n.end_lineno, n.end_col_offset))

    def commentaire_de(self, n):
        """Les lignes de commentaire juste au-dessus (jusqu'à une section ou au début du bloc), puis ceux de
        l'affectation elle-même."""
        dessus, k = [], n.lineno - 1
        while k in self.commentaires and self._commentaire_seul(k):
            dessus.insert(0, self.commentaires[k])
            k -= 1
        return " ".join(dessus + [self.commentaires[k] for k in range(n.lineno, n.end_lineno + 1)
                                  if k in self.commentaires])

    def _commentaire_seul(self, k):
        ligne = self.lignes[k - 1]
        return ligne.lstrip().startswith("#") and not SECTION.match(ligne) and not DEBUT_BLOC.match(ligne)

    def reglages_de(self, n, debut, fin):
        """Les réglages d'une affectation ; None si elle n'est pas retenue (pas une affectation, ou hors du bloc sans
        étiquette). Une affectation retenue mais dont la cible n'est pas un nom donne []."""
        if not isinstance(n, (ast.Assign, ast.AnnAssign)):
            return None
        hors_bloc = not debut < n.lineno < fin
        com = self.commentaire_de(n)
        if hors_bloc and not ETIQUETTE.search(com):
            return None
        paires = _paires(n)
        if paires is None:
            return []
        e = _Etiquettes.lire(com, hors_bloc)
        return [self._reglage(n, k, nom, valeur, e, hors_bloc) for k, (nom, valeur) in enumerate(paires)
                if not hors_bloc or (MAJUSCULES.match(nom) and (e.etiquettes or e.resultat))]

    def _reglage(self, n, k, nom, valeur, e, hors_bloc):
        if valeur is None:
            source, position = ast.get_source_segment(self.texte, n.value) or "", ()
        else:
            source, position = ast.get_source_segment(self.texte, valeur) or "", self.position(valeur)
        elements_pos = [self.position(x) for x in valeur.elts] if isinstance(valeur, (ast.List, ast.Tuple)) else []
        return Reglage(nom, n.lineno, source, valeur, _litteral(valeur) and not hors_bloc, position,
                       commentaire=e.propre, mini=e.mini, maxi=e.maxi, etiquettes=list(e.etiquettes), choix=e.choix,
                       hors_bloc=hors_bloc, resultat=e.resultat, apercu=e.apercu,
                       libelle=_libelle(e.libelles, k) or None, elements=elements_pos)


def lire(texte):
    """Analyse le texte d'un script et renvoie son bloc de réglages."""
    lignes = texte.split("\n")
    try:
        arbre = ast.parse(texte)
    except SyntaxError as e:
        return Bloc(erreur=f"Erreur de syntaxe ligne {e.lineno} : {e.msg}")
    debut, fin = _limites_bloc(lignes, arbre)
    lecteur = _Lecteur(texte, lignes)
    elements, occupees = [], set()
    for n in arbre.body:
        reglages = lecteur.reglages_de(n, debut, fin)
        if reglages is not None:            # une affectation retenue occupe ses lignes (pas de section dedans)
            occupees.update(range(n.lineno, n.end_lineno + 1))
            elements += reglages
    elements += _sections(lignes, debut, fin, occupees)
    elements.sort(key=lambda e: e.ligne)

    bloc = Bloc(elements, debut > 0)
    par_nom = {r.nom: r for r in bloc.reglages}
    for nom, v in recalculer(bloc).items():
        par_nom[nom].valeur, par_nom[nom].connu = v, True
    return bloc


def recalculer(bloc, remplacements=None):
    """Valeurs de tous les réglages calculables, en remplaçant certaines valeurs (pendant un glissement sur la timeline)."""
    remplacements = remplacements or {}
    env = {}
    for r in bloc.reglages:
        if r.nom in remplacements:
            env[r.nom] = remplacements[r.nom]
            continue
        try:
            env[r.nom] = _evaluer(r.noeud, env) if r.noeud is not None else _inconnu()
        except (_Inconnu, ArithmeticError, TypeError, ValueError, KeyError, IndexError):
            env.pop(r.nom, None)
    return env


def _inconnu():
    raise _Inconnu()


# ───── écriture
def formater(valeur, ancienne_source=""):
    """Texte Python d'une nouvelle valeur, dans le style de l'ancienne (guillemets, chaîne brute r"…")."""
    if isinstance(valeur, bool):
        return "True" if valeur else "False"
    if isinstance(valeur, int):
        return str(valeur)
    if isinstance(valeur, float):
        return repr(round(valeur, 6))
    if isinstance(valeur, str):
        return _formater_texte(valeur, ancienne_source or "")
    if isinstance(valeur, (list, tuple)):
        return _formater_suite(valeur, ancienne_source or "")
    return repr(valeur)


def _formater_texte(valeur, ancienne_source):
    """Un texte avec le préfixe (r, u) et les guillemets de l'ancien ; une chaîne brute r"…" reste brute si c'est
    possible (pas de guillemet, de saut de ligne, ni de \\ final)."""
    m = re.match(r"^([rRuU]*)(['\"])", ancienne_source)
    prefixe, guillemet = (m.group(1), m.group(2)) if m else ("", '"')
    if "r" in prefixe.lower() and guillemet not in valeur and "\n" not in valeur and not valeur.endswith("\\"):
        return f"{prefixe}{guillemet}{valeur}{guillemet}"
    if guillemet == '"':
        return '"' + valeur.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    return repr(valeur)


def _formater_suite(valeur, ancienne_source):
    """Une liste ou un tuple : sur une ligne, ou un élément par ligne si l'ancienne valeur était ainsi écrite."""
    if "\n" in ancienne_source and valeur:
        ouvre, ferme = ("[", "]") if isinstance(valeur, list) else ("(", ")")
        return ouvre + "\n" + "".join(f"    {formater(v)},\n" for v in valeur) + ferme
    elements = ", ".join(formater(v) for v in valeur)
    if isinstance(valeur, list):
        return f"[{elements}]"
    return f"({elements},)" if len(valeur) == 1 else f"({elements})"


def remplacer(texte, changements):
    """Remplace dans le texte les valeurs données ({nom: texte Python}) ; le reste du fichier ne bouge pas."""
    bloc = lire(texte)
    if bloc.erreur:
        raise ValueError(bloc.erreur)
    cibles = sorted(((r.position, changements[r.nom]) for r in bloc.reglages
                     if r.nom in changements and r.modifiable and r.position), reverse=True)
    lignes = texte.split("\n")
    for (l, c, lf, cf), source in cibles:
        lignes[l - 1] = lignes[l - 1][:c] + source + lignes[lf - 1][cf:]
        del lignes[l:lf]
    nouveau = "\n".join(lignes)
    try:
        ast.parse(nouveau)
    except SyntaxError as e:
        raise ValueError(f"valeur refusée (le script deviendrait invalide) : {e.msg}") from None
    return nouveau


def texte_apercu(texte):
    """Le texte du script avec les valeurs @apercu=… à la place des vraies (pour calculer un aperçu plus vite)."""
    bloc = lire(texte)
    changements = {r.nom: r.apercu for r in bloc.reglages if r.apercu is not None}
    return remplacer(texte, changements) if changements else texte
