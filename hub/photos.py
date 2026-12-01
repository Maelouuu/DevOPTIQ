# -*- coding: utf-8 -*-
"""Les photos de l'application : ce que la machine a essayé, et ce qu'elle a vu.

Le panel de tests disait « 5 176 vérifications passées » et personne ne
pouvait rien en faire : il fallait le croire sur parole. Ici on MONTRE —
chaque geste porte sa photo avant et sa photo après, et une phrase en
français qui dit ce qu'on attendait.

⚠️ Les photos ne sont PAS prises ici. Le hub ne porte pas le code de
l'application et ne saurait pas la monter. C'est `tools/photos/prendre.py`
qui les prend, dans le dépôt, à chaque livraison ; il les POSTE ensuite ici,
où elles sont rangées et servies. Le hub ne fait que recevoir et montrer.

⚠️ Sans base configurée, le hub garde le dernier envoi EN MÉMOIRE : la page
marche, mais tout repart à zéro quand Cloud Run recycle l'instance. La
livraison suivante le remplit à nouveau. On ne demande pas un secret avant la
première photo.
"""
import json
import os
import threading
import time

try:
    from sqlalchemy import create_engine, text
except Exception:                                        # pragma: no cover
    create_engine = None
    text = None

_verrou = threading.Lock()
_moteur = None
_prepare = False

# Repli mémoire : {branche: {"bilan": {...}, "images": {nom: data-url}}}
_memoire = {}

# Ce qu'on accepte de recevoir, pour qu'un envoi fautif ne remplisse pas la base.
TAILLE_MAX = 40 * 1024 * 1024        # 40 Mo par envoi
IMAGES_MAX = 120                      # un lot n'a pas 500 photos


def url_base(env=None):
    """L'URL de la base du hub, pilote NOMMÉ, ou `""`.

    ⚠️ Lu avec `or`, jamais par le défaut de `getenv` : une variable PRÉSENTE
    ET VIDE rend `""` et `getenv` ne regarde alors jamais son défaut — c'est
    ce que `--set-env-vars` fabrique quand un secret GitHub n'existe pas.

    ⚠️ Le pilote est nommé : `postgresql://` seul désignait psycopg2 en
    SQLAlchemy 2.0 et désigne psycopg v3 depuis la 2.1. Sans cela, toute
    lecture meurt sans qu'un seul commit n'ait changé — c'est arrivé au hub.
    """
    env = env if env is not None else os.environ
    url = (env.get("HUB_ATELIER_DB") or "").strip().strip('"').strip("'")
    if not url:
        return ""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def disponible(env=None):
    return bool(url_base(env)) and create_engine is not None


# ── Schéma ────────────────────────────────────────────────────────────────
# Du TEXT partout, data-URL plutôt que binaire : le même DDL passe sur
# PostgreSQL et sur SQLite, où tournent les tests. Un schéma qui diverge
# n'est plus celui qu'on vérifie.

_DDL = (
    """CREATE TABLE IF NOT EXISTS hub_photos_lot (
         branche  VARCHAR(80) PRIMARY KEY,
         pris_le  VARCHAR(40),
         bilan    TEXT
       )""",
    """CREATE TABLE IF NOT EXISTS hub_photos_image (
         id       VARCHAR(160) PRIMARY KEY,
         branche  VARCHAR(80),
         nom      VARCHAR(80),
         donnees  TEXT
       )""",
)


def _eng(env=None):
    global _moteur, _prepare
    url = url_base(env)
    if not url or create_engine is None:
        return None
    with _verrou:
        if _moteur is None:
            _moteur = create_engine(url, pool_pre_ping=True, pool_size=2,
                                    max_overflow=2, pool_recycle=280)
        if not _prepare:
            with _moteur.begin() as cx:
                for d in _DDL:
                    cx.execute(text(d))
            _prepare = True
    return _moteur


# ══════════════════════════════════════════════════════════════════════════
# Recevoir
# ══════════════════════════════════════════════════════════════════════════

def jeton_attendu(env=None):
    env = env if env is not None else os.environ
    return (env.get("HUB_PHOTOS_TOKEN") or "").strip()


def ranger(branche, bilan, images, env=None):
    """Range un envoi. `images` : {nom de fichier: data-URL}.

    ⚠️ Un seul lot par branche, le dernier. Garder l'historique ferait
    grossir la base sans fin pour une page qui ne montre que « ce matin » :
    l'historique des VERDICTS vit déjà dans la CI, et il est gratuit.
    """
    branche = (branche or "staging").strip()[:80]
    if len(images) > IMAGES_MAX:
        raise ValueError("trop d'images : %d" % len(images))
    poids = sum(len(v) for v in images.values())
    if poids > TAILLE_MAX:
        raise ValueError("envoi trop lourd : %d octets" % poids)

    moteur = _eng(env)
    if moteur is None:
        _memoire[branche] = {"bilan": bilan, "images": dict(images)}
        return {"ou": "memoire", "images": len(images)}

    with moteur.begin() as cx:
        cx.execute(text("DELETE FROM hub_photos_image WHERE branche = :b"),
                   {"b": branche})
        cx.execute(text("DELETE FROM hub_photos_lot WHERE branche = :b"),
                   {"b": branche})
        cx.execute(text("INSERT INTO hub_photos_lot (branche, pris_le, bilan) "
                        "VALUES (:b, :p, :c)"),
                   {"b": branche, "p": bilan.get("pris_le", ""),
                    "c": json.dumps(bilan, ensure_ascii=False)})
        for nom, donnees in images.items():
            cx.execute(text("INSERT INTO hub_photos_image "
                            "(id, branche, nom, donnees) "
                            "VALUES (:i, :b, :n, :d)"),
                       {"i": branche + "/" + nom, "b": branche, "n": nom,
                        "d": donnees})
    return {"ou": "base", "images": len(images)}


# ══════════════════════════════════════════════════════════════════════════
# Servir
# ══════════════════════════════════════════════════════════════════════════

def branches(env=None):
    """Les branches qui ont des photos, la plus récente d'abord."""
    moteur = _eng(env)
    if moteur is None:
        return sorted(_memoire.keys())
    with moteur.begin() as cx:
        lignes = cx.execute(text("SELECT branche FROM hub_photos_lot "
                                 "ORDER BY pris_le DESC")).fetchall()
    return [l[0] for l in lignes]


def bilan(branche, env=None):
    """Le compte rendu d'une branche, ou None."""
    branche = (branche or "staging").strip()
    moteur = _eng(env)
    if moteur is None:
        lot = _memoire.get(branche)
        return dict(lot["bilan"]) if lot else None
    with moteur.begin() as cx:
        ligne = cx.execute(text("SELECT bilan FROM hub_photos_lot "
                                "WHERE branche = :b"), {"b": branche}).fetchone()
    if not ligne or not ligne[0]:
        return None
    try:
        return json.loads(ligne[0])
    except Exception:
        return None


def image(branche, nom, env=None):
    """La data-URL d'une photo, ou None."""
    branche = (branche or "staging").strip()
    moteur = _eng(env)
    if moteur is None:
        lot = _memoire.get(branche) or {}
        return (lot.get("images") or {}).get(nom)
    with moteur.begin() as cx:
        ligne = cx.execute(text("SELECT donnees FROM hub_photos_image "
                                "WHERE branche = :b AND nom = :n"),
                           {"b": branche, "n": nom}).fetchone()
    return ligne[0] if ligne else None


def etat(env=None):
    """Ce que la page doit savoir avant d'afficher quoi que ce soit."""
    return {
        "miroir": disponible(env),
        "variable": "HUB_ATELIER_DB",
        "jeton_pose": bool(jeton_attendu(env)),
        "branches": branches(env),
    }


# ══════════════════════════════════════════════════════════════════════════
# Regrouper par domaine, pour l'affichage
# ══════════════════════════════════════════════════════════════════════════

def par_domaine(b):
    """Les gestes rangés par domaine, celui qui coince en premier.

    ⚠️ L'ordre est une décision : on vient voir ce qui ne va pas, pas relire
    la liste dans l'ordre où la machine l'a jouée.
    """
    if not b:
        return []
    groupes = {}
    for g in b.get("gestes", []):
        groupes.setdefault(g.get("domaine", "Autre"), []).append(g)
    sortie = []
    for nom, gestes in groupes.items():
        ko = [g for g in gestes if g.get("verdict") != "ok"]
        sortie.append({
            "domaine": nom,
            "gestes": sorted(gestes, key=lambda g: g.get("verdict") == "ok"),
            "total": len(gestes),
            "ko": len(ko),
        })
    sortie.sort(key=lambda d: (d["ko"] == 0, d["domaine"]))
    return sortie


def resume(b):
    """Une ligne de verdict, en français."""
    if not b:
        return {"etat": "vide", "phrase": "Aucune photo pour cette branche."}
    gestes = b.get("gestes", [])
    ko = [g for g in gestes if g.get("verdict") != "ok"]
    if not gestes:
        return {"etat": "vide", "phrase": "Aucun geste n'a été joué."}
    if ko:
        return {"etat": "ko", "n": len(ko), "total": len(gestes),
                "phrase": ("%d geste ne marche pas" % len(ko)) if len(ko) == 1
                          else ("%d gestes ne marchent pas" % len(ko))}
    return {"etat": "ok", "n": 0, "total": len(gestes),
            "phrase": "Les %d gestes marchent" % len(gestes)}


def age(b):
    """« il y a 14 minutes », depuis l'horodatage du lot."""
    if not b or not b.get("pris_le"):
        return ""
    try:
        t = time.mktime(time.strptime(b["pris_le"][:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return ""
    s = max(0, int(time.time() - t))
    if s < 90:
        return "à l'instant"
    if s < 5400:
        return "il y a %d minutes" % (s // 60)
    if s < 172800:
        return "il y a %d heures" % (s // 3600)
    return "il y a %d jours" % (s // 86400)
