#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Photographie l'application en train de faire des gestes.

    python tools/photos/prendre.py [dossier_de_sortie]

Monte une instance JETABLE (SQLite temporaire, une vraie carto, un compte
admin), l'ouvre dans Chromium, joue les gestes décrits dans `gestes.py` et
photographie AVANT et APRÈS chacun. Produit un dossier d'images et un
`photos.json` qui dit, en français, ce qui était attendu et ce qui s'est
passé.

⚠️⚠️ AUCUNE ÉCRITURE NE PEUT PARTIR. Les gestes se jouent dans l'écran, en
mémoire ; rien n'est enregistré. Ce n'est pas une intention mais un garde-fou
dur : toute requête POST / PUT / PATCH / DELETE est AVORTÉE au niveau réseau
(`_barrage`), et le compte rendu dit combien ont été bloquées. Sans cela, un
geste mal écrit abîmerait une carto le jour où l'on photographierait une
instance en service.

⚠️ Le CADRAGE est le cœur du procédé, pas un détail. Une capture d'écran
entier réduite dans une carte ne montre RIEN — mesuré : les activités y font
dix pixels. Chaque geste déclare donc la petite zone qui change, et la vue est
zoomée pour qu'elle remplisse la fenêtre.

Outil AFDEC : `tools/` est exclu de l'image par .dockerignore.
"""
import json
import os
import sys
import tempfile
import threading
import time

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PORT = int(os.environ.get("PHOTOS_PORT", "8131"))
BASE = "http://127.0.0.1:%d" % PORT
CARTO = os.path.join(RACINE, "tools", "provisioning", "carto",
                     "map_rfq_fluidclip.json")

# Fenêtre photographiée, en pixels d'écran. Sous la barre d'outils de
# l'éditeur (~95 px) et à gauche de la mini map (coin bas droit).
FENETRE_CARTO = {"x": 110, "y": 120, "width": 1060, "height": 630}
# Pour les pages ordinaires : toute la largeur utile, sous la navigation.
FENETRE_PAGE = {"x": 0, "y": 0, "width": 1600, "height": 900}

ECRAN = {"width": 1600, "height": 1000}

# Méthodes qui modifient quelque chose : barrées, sans exception.
ECRITURES = ("POST", "PUT", "PATCH", "DELETE")
# …sauf la connexion, qui est un POST et sans laquelle on ne voit rien.
PASSE_DROIT = ("/login",)


# ══════════════════════════════════════════════════════════════════════════
# L'instance jetable
# ══════════════════════════════════════════════════════════════════════════

def monter_instance():
    """Une app sur une base temporaire, avec une vraie carto et un compte."""
    fd, chemin_db = tempfile.mkstemp(suffix=".db")
    os.close(fd)

    from Code.app import create_app
    from Code.extensions import db

    app = create_app(test_config={
        "TESTING": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///%s" % chemin_db,
        "SECRET_KEY": "photos-jetable",
        "WTF_CSRF_ENABLED": False,
        "MAIL_SUPPRESS_SEND": True,
    })

    with app.app_context():
        from Code.models.models import Entity, User
        from Code.routes.cartography_editor import _sync_carto_to_db
        from Code.security import hash_password

        db.drop_all()
        db.create_all()

        u = User(email="photo@test.local", first_name="Banc", last_name="Photo",
                 password=hash_password("Photo1234!"), status="administrateur",
                 lang="fr")
        db.session.add(u)
        db.session.commit()

        charge = json.load(open(CARTO, encoding="utf-8"))
        diagramme = (charge.get("diagram")
                     if charge.get("format") == "optiqcarto/entity" else charge)
        e = Entity(name="Carto de démonstration", owner_id=u.id)
        e.optiqcarto_data = json.dumps(diagramme)
        db.session.add(e)
        db.session.commit()
        _sync_carto_to_db(e, diagramme)
        db.session.commit()

    return app, chemin_db


def servir(app):
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", PORT, app, threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    for _ in range(60):
        try:
            import urllib.request
            urllib.request.urlopen(BASE + "/login", timeout=2)
            return srv
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("l'instance jetable n'a pas démarré")


# ══════════════════════════════════════════════════════════════════════════
# Le barrage : rien ne s'écrit
# ══════════════════════════════════════════════════════════════════════════

def _barrage(page, compteur):
    """Avorte toute requête qui modifierait quelque chose.

    ⚠️ Posé AVANT la première navigation. C'est ce qui rend l'outil sûr à
    pointer un jour vers une instance en service : même un geste mal écrit ne
    peut rien enregistrer.
    """
    def filtre(route):
        req = route.request
        if req.method in ECRITURES and not any(p in req.url for p in PASSE_DROIT):
            compteur.append(req.method + " " + req.url.replace(BASE, ""))
            route.abort()
        else:
            route.continue_()
    page.route("**/*", filtre)


# ══════════════════════════════════════════════════════════════════════════
# Le cadrage
# ══════════════════════════════════════════════════════════════════════════

POSER_VUE = """([z, v]) => {
  const svg = document.getElementById('canvas');
  const r = svg.getBoundingClientRect();
  const lz = Math.max(1, z.x1 - z.x0), hz = Math.max(1, z.y1 - z.y0);
  const k = Math.min(v.width / lz, v.height / hz);
  const vx = v.x - r.left, vy = v.y - r.top;
  cartoViewport.set({
    x: vx + (v.width  - lz * k) / 2 - z.x0 * k,
    y: vy + (v.height - hz * k) / 2 - z.y0 * k,
    scale: k,
  });
  return Math.round(k * 100) / 100;
}"""


def photographier(page, dossier, nom, fenetre):
    chemin = os.path.join(dossier, nom + ".png")
    page.screenshot(path=chemin, clip=fenetre)
    return nom + ".png"


def cadre_element(page, selecteur, marge=18):
    """Rectangle d'un élément, avec sa marge — pour cadrer sur un panneau.

    ⚠️ Toujours préférable à une fenêtre devinée : un cadrage posé « à peu
    près » rate sa cible dès qu'une barre change de hauteur. Mesuré : ma
    première tentative sur le menu des bandes a photographié la carto.
    """
    el = page.query_selector(selecteur)
    if not el:
        return None
    b = el.bounding_box()
    if not b or b["width"] < 8 or b["height"] < 8:
        return None
    vp = page.viewport_size
    x = max(0, b["x"] - marge)
    y = max(0, b["y"] - marge)
    return {"x": x, "y": y,
            "width": min(b["width"] + marge * 2, vp["width"] - x),
            "height": min(b["height"] + marge * 2, vp["height"] - y)}


# ══════════════════════════════════════════════════════════════════════════
# Jouer un geste
# ══════════════════════════════════════════════════════════════════════════

def jouer(page, g, dossier):
    """Renvoie le compte rendu d'un geste, ou None s'il ne s'applique pas."""
    page.goto(BASE + g["page"], wait_until="networkidle")
    page.wait_for_timeout(g.get("attente", 2500))

    carto = g.get("surcarto", True)
    fenetre = g.get("fenetre") or (FENETRE_CARTO if carto else FENETRE_PAGE)

    zone = None
    if g.get("preparer"):
        zone = page.evaluate(g["preparer"])
        if zone is None:
            return None
    if carto and zone:
        page.evaluate(POSER_VUE, [zone, fenetre])
        page.wait_for_timeout(350)
    if g.get("cadrer_sur"):
        trouve = cadre_element(page, g["cadrer_sur"], g.get("marge", 18))
        if trouve is None:
            return {"cle": g["cle"], "domaine": g["domaine"], "geste": g["geste"],
                    "attendu": g["attendu"],
                    "constate": "rien à photographier : « %s » est absent de "
                                "l'écran" % g["cadrer_sur"],
                    "verdict": "casse", "avant": None, "apres": None}
        fenetre = trouve

    avant = photographier(page, dossier, g["cle"] + "_avant", fenetre)

    apres = None
    if g.get("agir"):
        page.evaluate(g["agir"])
        page.wait_for_timeout(g.get("pause", 320))
        apres = photographier(page, dossier, g["cle"] + "_apres", fenetre)

    constat = page.evaluate(g["mesurer"]) if g.get("mesurer") else {}
    return {
        "cle": g["cle"],
        "domaine": g["domaine"],
        "geste": g["geste"],
        "attendu": g["attendu"],
        "constate": constat.get("constate", ""),
        "verdict": constat.get("verdict", "ok"),
        "avant": avant,
        "apres": apres,
    }


# ══════════════════════════════════════════════════════════════════════════

def main():
    dossier = (sys.argv[1] if len(sys.argv) > 1
               else os.path.join(RACINE, "photos"))
    os.makedirs(dossier, exist_ok=True)

    import gestes as cahier
    from playwright.sync_api import sync_playwright

    app, chemin_db = monter_instance()
    srv = servir(app)
    depart = time.time()
    bloquees, comptes_rendus = [], []

    try:
        with sync_playwright() as p:
            nav = p.chromium.launch(args=["--no-sandbox", "--disable-gpu"])
            page = nav.new_page(viewport=ECRAN)
            _barrage(page, bloquees)

            # connexion (le seul POST autorisé)
            page.goto(BASE + "/login", wait_until="networkidle")
            page.fill("input[name=email]", "photo@test.local")
            page.fill("input[name=password]", "Photo1234!")
            page.click("button[type=submit]")
            page.wait_for_load_state("networkidle")

            for g in cahier.GESTES:
                try:
                    cr = jouer(page, g, dossier)
                except Exception as exc:
                    cr = {"cle": g["cle"], "domaine": g["domaine"],
                          "geste": g["geste"], "attendu": g["attendu"],
                          "constate": "le geste n'a pas pu être joué : %s"
                                      % str(exc)[:120],
                          "verdict": "casse", "avant": None, "apres": None}
                if cr:
                    comptes_rendus.append(cr)
                    print("  %-46s %s" % (cr["geste"][:46], cr["verdict"]))
            nav.close()
    finally:
        srv.shutdown()
        try:
            os.unlink(chemin_db)
        except OSError:
            pass

    bilan = {
        "pris_le": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "duree_s": round(time.time() - depart, 1),
        "ecritures_bloquees": len(bloquees),
        "gestes": comptes_rendus,
    }
    with open(os.path.join(dossier, "photos.json"), "w", encoding="utf-8") as fh:
        json.dump(bilan, fh, indent=2, ensure_ascii=False)

    ko = [c for c in comptes_rendus if c["verdict"] != "ok"]
    print()
    print("%d gestes, %d en échec, %.0f s" % (len(comptes_rendus), len(ko),
                                              bilan["duree_s"]))
    print("écritures bloquées : %d%s" % (len(bloquees),
          (" — " + ", ".join(bloquees[:3])) if bloquees else " (aucune tentée)"))
    print("dossier :", dossier)
    return 1 if ko else 0


if __name__ == "__main__":
    sys.exit(main())
