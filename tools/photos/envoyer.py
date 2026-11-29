#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Envoie un lot de photos au hub.

    python tools/photos/envoyer.py <dossier> [branche]

Le jeton se passe par l'environnement : `HUB_PHOTOS_TOKEN`. L'adresse du hub
par `HUB_URL` (défaut : le hub en ligne).

⚠️ Le jeton ne se passe JAMAIS en argument : une ligne de commande se lit
dans `ps`, dans les journaux de la CI et dans l'historique du shell.

⚠️ Sans jeton, on ne fait RIEN et on le dit — plutôt que d'échouer en silence
à la fin d'une livraison, où personne ne relit les journaux.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

HUB = (os.environ.get("HUB_URL")
       or "https://optiq-hub-562171553379.europe-west1.run.app").rstrip("/")


def charger(dossier):
    chemin = os.path.join(dossier, "photos.json")
    if not os.path.exists(chemin):
        raise SystemExit("photos.json introuvable dans %s" % dossier)
    with open(chemin, encoding="utf-8") as fh:
        bilan = json.load(fh)

    images = {}
    for nom in sorted(os.listdir(dossier)):
        if not nom.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            continue
        with open(os.path.join(dossier, nom), "rb") as fh:
            brut = fh.read()
        mime = "image/png" if nom.lower().endswith(".png") else "image/jpeg"
        images[nom] = ("data:%s;base64," % mime
                       + base64.b64encode(brut).decode("ascii"))
    return bilan, images


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    dossier = sys.argv[1]
    branche = sys.argv[2] if len(sys.argv) > 2 else "staging"

    jeton = (os.environ.get("HUB_PHOTOS_TOKEN") or "").strip()
    if not jeton:
        print("HUB_PHOTOS_TOKEN absent — rien n'est envoyé.")
        print("Pose-le en secret GitHub, et sur le hub, pour que les photos")
        print("arrivent à chaque livraison.")
        return 0

    bilan, images = charger(dossier)
    poids = sum(len(v) for v in images.values())
    charge = json.dumps({"branche": branche, "bilan": bilan, "images": images},
                        ensure_ascii=False).encode("utf-8")
    print("%d photos, %.1f Mo, branche %s → %s"
          % (len(images), poids / 1048576.0, branche, HUB))

    req = urllib.request.Request(
        HUB + "/api/photos/envoyer", data=charge, method="POST",
        headers={"Content-Type": "application/json",
                 "X-Photos-Token": jeton,
                 "User-Agent": "OptiqPhotos/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            print("hub :", r.read().decode("utf-8")[:200])
        return 0
    except urllib.error.HTTPError as e:
        print("hub a refusé (%d) : %s" % (e.code, e.read().decode("utf-8")[:200]))
    except Exception as exc:
        print("hub injoignable :", str(exc)[:160])
    # ⚠️ On ne fait PAS échouer la livraison pour des photos : le code est
    # bon, ce sont les images qui manquent. L'écran dira qu'il n'en a pas.
    return 0


if __name__ == "__main__":
    sys.exit(main())
