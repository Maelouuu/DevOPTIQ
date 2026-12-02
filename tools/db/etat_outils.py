"""Les outils d'une base, tels qu'ils sont — SANS RIEN ÉCRIRE.

    python tools/db/etat_outils.py --url "postgresql://…"
    python tools/db/etat_outils.py --url "…" --nom sap

Une seule question, et seule la base y répond : **ce que la mise en commun des
outils va réunir.** Un outil appartenait à une CARTO — « SAP » existait autant
de fois qu'il y avait de cartos qui l'emploient, et renommer l'un ne renommait
pas les autres. Les outils sont désormais communs à l'entreprise (une ligne par
nom) ; `fusionner_doublons()` réunit au démarrage les doublons d'hier.

⚠️ **À lire AVANT de livrer, et c'est le seul garde-fou qui compte.** Pour les
rôles, réunir était sans risque : deux « Purchasing » dans deux cartos, c'est le
même métier. Pour un outil, « Gabarit » ou « Fichier de suivi » peut désigner
deux objets sans rapport, et les réunir les confondrait sans retour possible.
D'où la dernière colonne : la DESCRIPTION de chaque exemplaire. Deux
descriptions qui ne se ressemblent pas, ce sont probablement deux outils — on
renomme l'un à la main AVANT de déployer, et la fusion ne les touche plus.

Lecture seule : `set_session(readonly=True)`, aucune transaction validée.
"""
import argparse
import os
import unicodedata

import psycopg2


def norm(valeur):
    """La même normalisation que `Code.outils_communs.normalise`.

    ⚠️ Recopiée à l'identique, pas réécrite : c'est elle qui décide quels outils
    seront réunis. Un tiret n'est PAS un séparateur — « sap-pp » et « sap pp »
    restent deux noms. `test_185` compare les deux versions.
    """
    texte = unicodedata.normalize("NFKD", str(valeur or ""))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(texte.lower().split())


def _table_existe(cur, nom):
    cur.execute("SELECT to_regclass(%s)", (nom,))
    return cur.fetchone()[0] is not None


def _court(texte, n=46):
    texte = " ".join(str(texte or "").split())
    if not texte:
        return "—"
    return texte if len(texte) <= n else texte[:n - 1] + "…"


def _outils(cur, filtre):
    if not _table_existe(cur, "tools"):
        print("La table `tools` n'existe pas sur cette base.")
        return

    cur.execute("""
        SELECT t.id, t.name, t.entity_id, e.name, t.description,
               (SELECT count(*) FROM task_tools tt WHERE tt.tool_id = t.id)
        FROM tools t LEFT JOIN entities e ON e.id = t.entity_id
        ORDER BY lower(t.name), t.id
    """)
    lignes = cur.fetchall()
    if filtre:
        f = norm(filtre)
        lignes = [l for l in lignes if f in norm(l[1])]

    par_nom = {}
    for tid, nom, eid, carto, desc, usages in lignes:
        par_nom.setdefault(norm(nom), []).append(
            (tid, nom, eid, carto, desc, usages))

    sans_carto = [l for l in lignes if l[2] is None]
    print("── Outils : %d ligne(s) pour %d nom(s) distinct(s) ──"
          % (len(lignes), len(par_nom)))
    if sans_carto:
        print("   dont %d sans carto d'origine (`entity_id` NULL)" % len(sans_carto))

    doublons = {n: v for n, v in par_nom.items() if len(v) > 1}
    if not doublons:
        print("\n── À RÉUNIR au premier démarrage : aucun ──")
        print("   les outils sont déjà uniques par nom.")
        return

    # Un groupe « à regarder » est un groupe dont les exemplaires ne portent
    # PAS la même description : c'est le seul signal honnête que ce sont peut-
    # être deux outils différents. On ne devine pas sur le nom.
    a_regarder = []
    for nom, v in doublons.items():
        vues = {" ".join(str(x[4] or "").lower().split()) for x in v}
        vues.discard("")
        if len(vues) > 1:
            a_regarder.append(nom)

    print("\n── À RÉUNIR au premier démarrage (%d nom(s)) ──" % len(doublons))
    print("   L'exemplaire GARDÉ est celui qui a le plus d'usages ; à égalité,")
    print("   le plus petit identifiant. Tous les usages des autres lui sont")
    print("   reportés, puis les autres lignes disparaissent.\n")

    for nom in sorted(doublons):
        v = doublons[nom]
        garde = sorted(v, key=lambda x: (-x[5], x[0]))[0]
        marque = "  ⚠️ descriptions DIFFÉRENTES" if nom in a_regarder else ""
        total = sum(x[5] for x in v)
        print("   %s — %d exemplaires, %d usage(s) au total%s"
              % (_court(garde[1], 40), len(v), total, marque))
        for tid, _n, _eid, carto, desc, usages in sorted(
                v, key=lambda x: (-x[5], x[0])):
            print("      %s #%-6s %-26s %2d usage(s)  %s"
                  % ("GARDÉ " if tid == garde[0] else "      ", tid,
                     _court(carto or "(sans carto)", 26), usages, _court(desc)))
        print()

    print("── Résumé ──")
    print("   %d nom(s) à réunir, dont %d où les descriptions diffèrent."
          % (len(doublons), len(a_regarder)))
    if a_regarder:
        print("   ⚠️ Regardez ces %d-là avant de livrer : si ce sont vraiment"
              % len(a_regarder))
        print("      deux outils, renommez l'un à la main — la fusion est")
        print("      définitive, elle ne se défait pas.")


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=os.environ.get("DATABASE_URL"),
                    help="chaîne de connexion (défaut : $DATABASE_URL)")
    ap.add_argument("--nom", default="",
                    help="ne lister que les outils dont le nom contient ceci")
    args = ap.parse_args()
    if not args.url:
        ap.error("aucune URL : passez --url ou définissez DATABASE_URL")

    con = psycopg2.connect(args.url.strip().strip('"').strip("'"),
                           connect_timeout=30)
    con.set_session(readonly=True)          # garde-fou : rien ne peut s'écrire
    cur = con.cursor()

    cur.execute("SELECT current_database()")
    print("Base : %s\n" % cur.fetchone()[0])

    _outils(cur, args.nom)

    con.rollback()
    con.close()


if __name__ == "__main__":
    main()
