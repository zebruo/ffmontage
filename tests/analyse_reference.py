"""Test de référence de ffmpeg_analyse.py : l'ancienne version et la version actuelle sur les mêmes commandes ffmpeg.

    python tests/analyse_reference.py <ancien ffmpeg_analyse.py> [dossier de commandes capturées]

L'ancien fichier se tire de Git (git show HEAD:tablemontage/ffmpeg_analyse.py > ancien.py). Les commandes : celles des
JSON du dossier donné (captures du lanceur, par défaut tests/etats/commandes : les films ouverts dans la table), et une
batterie fabriquée ici pour chaque branche du code (fade, adelay, trim, sous-titres .ass, between(), eq et volume
variables, blend, suites d'images, -vf / -af, -filter_complex_script, guillemets…), avec ses fichiers dans un dossier
temporaire. Pour chaque commande : analyser, intervalles, médias, courbes, noms des rangées, transitions, commande
d'aperçu (entière, extrait au début, extrait à 12,5 s), adapter_sortie (chaque format), formater_commande ; et
expression_temps sur une liste d'expressions. Code de sortie 1 s'il y a un écart.
"""
import dataclasses
import glob
import importlib.util
import json
import os
import shutil
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

ASS = ("[Script Info]\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
       "Dialogue: 0,0:00:01.50,0:00:04.00,T,,0,0,0,,{\\pos(1,2)}Bonjour\\Nle monde\n"
       "Dialogue: 0,0:01:02.25,0:01:05.00,T,,0,0,0,,Fin, avec virgule\nDialogue: mal formé\n")

GRAPHES = [
    "[0:v][1:v]xfade=transition=wipeleft:duration=0.8:offset=4.2[v]",
    "[0:v]fade=t=in:st=0:d=1,fade=type=out:start_time=8:duration=2[v]",
    "[0:v]fade=in:0:25,fade=out:st=5[v]",
    "[1:a]afade=t=in:d=2,afade=t=out:st=10:d=3[a]",
    "[1:a]adelay=1500|1500[a]", "[1:a]adelay=delays=2.5s:all=1[a]", "[1:a]adelay=40S[a]", "[1:a]adelay=300ms[a]",
    "[1:a]adelay=delays=x[a]", "[0:v]trim=2:6,setpts=PTS-STARTPTS[v]", "[0:v]trim=start=1.5:duration=3[v]",
    "[0:v]trim=end=9[v]", "[1:a]atrim=duration=4[a]",
    "[0:v]subtitles=textes.ass[v]", "[0:v]ass=filename=textes.ass[v]", "[0:v]subtitles=f=absent.ass[v]",
    "[0:v]drawtext=text=x:enable='between(t,2,5.5)+between(t, 7 ,8)'[v]",
    "[0:v]eq=brightness='if(lt(t,3),0,0.2*sin(t))':contrast=1.2:saturation='1+0.5*gte(t,6)'[v]",
    "[0:v]eq=gamma=1.5[v]", "[0:v]eq=brightness=0.1*X[v]",
    "[1:a]volume='if(gt(t,4),0.3,1)':eval=frame[a]", "[1:a]volume=2[a]", "[1:a]volume=0.5*t^2+PI[a]",
    "[0:v]eq=brightness='0.2*t'[b];[2:v][b]blend=all_mode=screen[v]",
    "[0:v]eq=saturation='1+t/10'[e];[e]scale=10:10[v]",
    "[2:v][0:v]overlay=10:10[o];[o]eq=contrast='1+0.1*t'[v]",
    "color=c=black:s=320x180:d=12[f];[f][0:v]overlay[v]", "gradients=s=320x180,format=yuv420p[g];[g][0:v]overlay[v]",
    "[0:v]split[a][b];[a][b]concat=n=2[v]", "[0:v]loop=3:1[v]", "[0:v]select='gte(n,3)'[v]", "[0:v]fps=10[v]",
    "[0:v]tpad=start_duration=2[v]", "[0:v]setpts=N/25/TB[v]", "[0:v]tpad=stop_duration=2[v]",
    "[0:v]drawtext=text='a\\:b, c; d':x=1[v] ; [1:a] anull [a]", "[0:v] [1:v] hstack [v] [w]",
    "  [0:v]null[v];;", "[3:v]scale=10:10[s];[0:v][s]overlay[v]",
]


def _batterie(dossier):
    """[(nom, args, cwd)] : les commandes fabriquées ; leurs fichiers sont écrits dans dossier."""
    with open(os.path.join(dossier, "textes.ass"), "w", encoding="utf-8") as f:
        f.write(ASS)
    with open(os.path.join(dossier, "graphe.txt"), "w", encoding="utf-8") as f:
        f.write("[0:v]fade=t=in:st=1:d=1[v]")
    os.makedirs(os.path.join(dossier, "rendus"))
    for k in range(3, 13):
        open(os.path.join(dossier, "rendus", f"img_{k:04d}.png"), "wb").close()
    for k in range(1, 6):
        open(os.path.join(dossier, "rendus", f"b_{k:03d}.png"), "wb").close()
    for nom in ("plan.mp4", "photo.jpg", "fond.png", "musique.mp3"):
        open(os.path.join(dossier, nom), "wb").close()
    entrees = ["-ss", "2", "-t", "10", "-i", "plan.mp4", "-i", "musique.mp3", "-loop", "1", "-t", "6", "-i", "photo.jpg",
               "-framerate", "12", "-start_number", "3", "-i", "rendus/img_%04d.png"]
    cartes = ["-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-c:a", "aac",
              "-movflags", "+faststart", "-t", "20"]
    sortie = []
    for k, g in enumerate(GRAPHES):
        sortie.append((f"graphe {k}", ["ffmpeg", "-y", "-hide_banner", *entrees, "-filter_complex", g, *cartes,
                                       "film.mp4"], dossier))
    autres = {
        "vf af": ["ffmpeg", "-i", "plan.mp4", "-vf", "fade=t=in:st=0:d=1", "-af", "afade=t=out:st=3:d=1", "-to", "8",
                  "o.mp4"],
        "filter v a": ["ffmpeg", "-i", "plan.mp4", "-filter:v", "scale=2:2", "-filter:a", "volume=t", "o.mp4"],
        "script de graphe": ["ffmpeg", "-i", "plan.mp4", "-filter_complex_script", "graphe.txt", "-map", "[v]", "o.mp4"],
        "script absent": ["ffmpeg", "-i", "plan.mp4", "-filter_complex_script", "absent.txt", "o.mp4"],
        "lavfi": ["ffmpeg", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=5", "-f", "lavfi", "-i", "testsrc2=duration=3",
                  "-f", "lavfi", "-i", "sine=d=4", "-f", "lavfi", "-i", "anullsrc", "-filter_complex",
                  "[0:v][1:v]xfade=offset=2:duration=1[v]", "-map", "[v]", "-map", "2:a", "o.mp4"],
        "suite sans début": ["ffmpeg", "-i", "rendus/img_%04d.png", "-r", "30", "o.mp4"],
        "suite depuis 1": ["ffmpeg", "-i", "rendus/b_%03d.png", "-i", "plan.mp4", "-filter_complex",
                           "[0:v][1:v]xfade=offset=0.1:duration=0.05[v]", "-map", "[v]", "o.mp4"],
        "drapeaux avant -i": ["ffmpeg", "-re", "-copyts", "-i", "plan.mp4", "-an", "-noautorotate", "-i", "musique.mp3",
                              "-xerror", "-i", "photo.jpg", "o.mp4"],
        "suite absente": ["ffmpeg", "-start_number", "x", "-i", "rien_%03d.png", "o.mp4"],
        "suite mal écrite": ["ffmpeg", "-i", "x_%q.png", "o.mp4"],
        "image seule": ["ffmpeg", "-i", "fond.png", "-i", "photo.jpg", "o.mp4"],
        "drapeaux": ["ffmpeg", "-y", "-re", "-i", "plan.mp4", "-an", "-shortest", "-copyts", "-t", "abc", "-to", "7",
                     "-"],
        "sans sortie": ["ffmpeg", "-version"], "seul": ["ffmpeg"], "fin par option": ["ffmpeg", "-i", "plan.mp4", "-y"],
        "progress": ["ffmpeg", "-v", "error", "-loglevel", "info", "-stats", "-progress", "pipe:1", "-stats_period",
                     "1", "-nostats", "-n", "-i", "plan.mp4", "-preset", "slow", "-crf", "20", "o.mp4"],
        "xfade étiquettes": ["ffmpeg", "-i", "plan.mp4", "-i", "photo.jpg", "-filter_complex",
                             "[0:v]scale=2:2[a];[1:v]scale=2:2[b0];[b0]null[b];[a][b]xfade=offset=3.5:duration=1[v]",
                             "-map", "[v]", "o.mp4"],
        "map direct": ["ffmpeg", "-i", "plan.mp4", "-i", "photo.jpg", "-filter_complex", "[1:v]scale=2:2[v]",
                       "-map", "[v]", "-map", "0:v", "-map", "0:a?", "o.mp4"],
    }
    sortie += [(nom, args, dossier) for nom, args in autres.items()]
    return sortie


EXPRESSIONS = ["t", "2*t+1", "if(lt(t,3),0,1)", "if(gte(t,2),t)", "between(t,1,4)", "sin(t)*cos(t)+tan(0.1)",
               "exp(-t)+log(t+1)+sqrt(t)", "abs(-t)+min(t,2)+max(t,1)+pow(t,2)", "mod(t,3)+floor(t)+ceil(t)+trunc(t)",
               "round(t)", "clip(t,1,2)", "PI*t", "t^2", "eq(t,2)+lte(t,1)+gt(t,9)", "x+t", "T", "1+2", "t(",
               "if(lt(t,1),1,", "N*t", "st(0,t)", "1/(t-2)", "random(t)", "t.5", "a.t", "zt", "t_x"]


def charger(chemin, nom):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _txt(v):
    if dataclasses.is_dataclass(v):
        return type(v).__name__ + _txt(dataclasses.asdict(v))
    if isinstance(v, float):
        return repr(round(v, 9))
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_txt(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k!r}: {_txt(x)}" for k, x in v.items()) + "}"
    return repr(v)


def _essayer(fonction, *args):
    """Le résultat en texte, ou l'erreur levée (les plantages se comparent aussi)."""
    try:
        return _txt(fonction(*args))
    except Exception as erreur:      # noqa: BLE001
        return f"ERREUR {type(erreur).__name__}: {erreur}"


def capturer(m, commandes):
    res = {}
    for nom, args, cwd in commandes:
        c = m.analyser(args, cwd)
        r = res[nom] = {}
        r["analyser"] = _txt(c)
        r["intervalles"] = _essayer(c.intervalles)
        for duree in (30.0, 4.0):
            r[f"medias {duree}"] = _essayer(m.medias, c, duree)
            try:
                ks = m.courbes(c, duree, points=97)
            except Exception as erreur:      # noqa: BLE001
                ks = []
                r[f"courbes {duree}"] = f"ERREUR {type(erreur).__name__}"
            else:
                r[f"courbes {duree}"] = _txt(ks)
            r[f"noms {duree}"] = _essayer(m.noms_lignes, c, ks)
        r["transitions"] = _essayer(m.transitions, c)
        if len(args) > 1:
            for debut, duree in ((0.0, None), (0.0, 10.0), (12.5, 10.0), (12.5, None)):
                for avec in (True, False):
                    r[f"apercu {debut} {duree} {avec}"] = _essayer(
                        m.commande_apercu, args, "apercu.mp4", "ffmpeg.exe" if avec else None, debut, duree,
                        c if avec else None)
            for format_ in list(m.FORMATS) + ["inconnu"]:
                r[f"sortie {format_}"] = _essayer(m.adapter_sortie, args, "export.mkv", format_)
        r["formater"] = _essayer(m.formater_commande, c)
        r["graphe"] = _essayer(m.decouper_graphe, c.graphe) if c.graphe else None
    for e in EXPRESSIONS:
        f = m.expression_temps(e)
        valeurs = []
        if f:
            for t in (0.0, 1.0, 2.0, 2.5, 7.25):
                try:
                    valeurs.append(repr(f(t)))
                except Exception as erreur:      # noqa: BLE001 (on note l'erreur telle quelle)
                    valeurs.append(type(erreur).__name__)
        res[f"expression {e}"] = repr(f is None) + " " + " ".join(valeurs)
    return res


def principal(argv):
    if not argv:
        sys.exit(__doc__)
    ancien = charger(argv[0], "ffmpeg_analyse_ancien")
    from tablemontage import ffmpeg_analyse as actuel
    dossier_commandes = argv[1] if len(argv) > 1 else os.path.join(RACINE, "tests", "etats", "commandes")
    commandes = []
    for chemin in sorted(glob.glob(os.path.join(dossier_commandes, "*.json"))):
        with open(chemin, encoding="utf-8") as f:
            for k, c in enumerate(json.load(f)["commandes"]):
                commandes.append((f"{os.path.basename(chemin)} #{k}", c["args"], c["cwd"]))
    reelles = len(commandes)
    dossier = os.path.join(tempfile.gettempdir(), "analyse_reference")
    shutil.rmtree(dossier, ignore_errors=True)
    os.makedirs(dossier)
    commandes += _batterie(dossier)
    a, b = capturer(ancien, commandes), capturer(actuel, commandes)
    ecarts = []
    for cle in sorted(set(a) | set(b)):
        x, y = a.get(cle), b.get(cle)
        if isinstance(x, dict) and isinstance(y, dict):
            ecarts += [(f"{cle} | {k}", x.get(k), y.get(k)) for k in sorted(set(x) | set(y)) if x.get(k) != y.get(k)]
        elif x != y:
            ecarts.append((cle, x, y))
    for cle, x, y in ecarts[:15]:
        print(f"ÉCART {cle}\n   avant : {str(x)[:300]}\n   après : {str(y)[:300]}")
    total = sum(len(v) if isinstance(v, dict) else 1 for v in a.values())
    print(f"{reelles} commandes réelles + {len(commandes) - reelles} fabriquées, {total} résultats comparés : "
          + ("IDENTIQUE" if not ecarts else f"{len(ecarts)} écart(s)"))
    return 1 if ecarts else 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
