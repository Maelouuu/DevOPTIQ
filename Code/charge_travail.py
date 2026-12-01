# -*- coding: utf-8 -*-
"""LA CHARGE DE TRAVAIL : le poids d'un rôle, celui d'une personne, le plafond.

Le poids d'un rôle est mesuré sur la page Temps (une analyse de rôle : ses
activités, leurs durées, leurs rythmes). Ce module le rend LISIBLE côté
ressources humaines : qui porte combien, et où ça déborde.

⚠️ **Le poids d'une personne est la SOMME des poids de ses rôles.** C'est la
règle demandée, et c'est la conservatrice : le poids d'un rôle est le travail
que ce rôle exige de qui le tient. On ne le DIVISE pas par le nombre de
titulaires — ce serait inventer un partage que personne n'a décidé. La ligne
d'un rôle affiche donc son nombre de titulaires : la question se voit.

⚠️ **Le plafond est 80 % d'un temps plein** (`PART_PLAFOND`) : on ne planifie
personne à 100 % de son année. C'est un plafond de PRÉVENTION — l'écran avertit,
il ne refuse jamais : la décision d'affecter quelqu'un appartient à qui affecte.

⚠️ **Tout est cadré par une PÉRIODE** (`Code/periode.py`). Une analyse de temps
n'est pas vraie pour l'éternité : un rôle mesuré en janvier peut avoir changé en
novembre. Un rôle sans analyse pour la période regardée est « non mesuré » —
JAMAIS zéro, et l'écran dit en quel mois il l'a été pour la dernière fois.

⚠️ **Le calendrier est celui de l'entité ACTIVE** (`get_calendar_params`), même
quand le tableau traverse plusieurs cartos : c'est celui avec lequel
`_role_summary` annualise déjà, donc les chiffres d'ici et ceux de la page Temps
ne peuvent pas diverger. L'écran nomme l'entité dont il lit le calendrier.

⚠️ **Le coût ne grandit pas avec l'effectif** : un nombre FIXE de requêtes,
quelles que soient les personnes, les rôles et les analyses. `_role_summary`
appelé en boucle, lui, demanderait `get_calendar_params()` et une requête par
ligne — c'est le défaut qui mettait le tableau des compétences à deux minutes
et demie.
"""

from flask import has_request_context
from sqlalchemy.orm import selectinload

from Code.extensions import db
from Code.models.models import (
    Activities, Entity, Role, User, UserRole,
    TimeRoleAnalysis, activity_roles,
)

#: Le plafond de prévention : 80 % d'un temps plein.
PART_PLAFOND = 0.80

def heures(minutes):
    """« 212 h » — des heures ENTIÈRES, arrondies au plus proche.

    ⚠️⚠️ La MÊME règle que `rh_charge.js::heures` (`Math.round(min / 60)`).
    Relevé au banc : la page Rôles tronquait (`'%d' % (x/60)`) là où la page
    RH arrondit, et le même rôle s'affichait **211 h ici, 212 h là-bas**.
    Deux écrans, deux chiffres pour la même grandeur : c'est le défaut que
    ce module existe pour éviter.
    ⚠️ `int(x + 0.5)` et non `round()` : Python arrondit au PAIR le plus
    proche (211.5 → 212, mais 212.5 → 212), JavaScript au SUPÉRIEUR. Sur un
    demi-exact les deux divergeraient.
    """
    if minutes is None:
        return None
    return int(minutes / 60.0 + 0.5)


def pourcent(part, lang=None):
    """« 20 % » en français, « 20% » en anglais.

    ⚠️ L'espace avant le signe est une convention FRANÇAISE. Écrite en dur
    dans un gabarit, elle part telle quelle sur l'écran anglais — à côté des
    « 20% » que la page RH écrit déjà sans espace.

    ⚠️⚠️ `session` LÈVE hors requête — un script, un banc, un test. Même
    piège que `Entity.get_active_id` (28/11), et il ne se voit pas en
    traversant un client HTTP, qui a toujours un contexte. Sans contexte on
    retombe sur le français, qui est la langue de l'instance AFDEC.
    """
    from flask import has_request_context, session
    if part is None:
        return None
    n = int(part * 100 + 0.5)
    if lang is None and has_request_context():
        lang = session.get("lang")
    return "%d%%" % n if (lang or "") == "en" else "%d %%" % n


#: Le libellé d'un rythme, par clé ÉCRITE EN TOUTES LETTRES.
#  ⚠️ Une clé de traduction ne s'ASSEMBLE pas : bâtie en collant un préfixe
#  et un suffixe, elle échappe au contrôle de couverture de `test_78`, et le
#  jour où un rythme s'ajoute sa phrase s'afficherait en clair. La résolution
#  se fait donc en Python, sur ce dictionnaire — exactement comme
#  `bienvenue.PHRASE_PALIER`. Et le repli est le rythme BRUT, jamais une clé.
#  ⚠️⚠️ Et ce contrôle lit AUSSI les commentaires : la première rédaction de
#  cette note citait la forme fautive en exemple, et s'est fait signaler
#  elle-même. Douzième occurrence — ne jamais écrire d'appel de traduction
#  d'exemple dans un commentaire de `Code/`, même pour le proscrire.
CLE_RYTHME = {
    "journalier":   "time.rec_daily",
    "hebdomadaire": "time.rec_weekly",
    "mensuel":      "time.rec_monthly",
    "trimestriel":  "time.rec_quarterly",
    "annuel":       "time.rec_yearly",
}

#: Le nom de la colonne UNIQUE de la vue globale.
#  ⚠️ Un poids générique n'appartient à aucune cartographie : il n'a donc pas
#  de colonne à son nom. Sans ce libellé, l'en-tête affichait « — », qui se
#  lit comme une donnée manquante plutôt que comme « toutes ».
#  ⚠️ Il est TRADUIT côté navigateur (`ch_portee_global`) : la clé voyage,
#  pas la phrase. Ce qu'on met ici n'est qu'un repli pour les appels qui ne
#  passent pas par l'écran.
LIBELLE_GLOBAL = "*"


# ═══════════════════════════════════════════════════════════════════════════
#  Le décor : tout ce qu'il faut pour peser, chargé UNE fois
# ═══════════════════════════════════════════════════════════════════════════

def _decor():
    """Les caches de lecture : durées d'activité, entité de chaque activité.

    ⚠️ `_line_duration` retombe sur `activity_duration_minutes(id)` quand la
    ligne ne porte pas sa durée — une requête PAR LIGNE. On la lui donne.
    """
    durees, entites = {}, {}
    for a in db.session.query(Activities.id, Activities.duration_minutes,
                              Activities.entity_id).all():
        durees[a.id] = float(a.duration_minutes or 0)
        entites[a.id] = a.entity_id
    noms_entites = {e.id: e.name for e in db.session.query(Entity.id, Entity.name).all()}
    return durees, entites, noms_entites


def _cartos_par_role(entites):
    """Les cartos où chaque rôle porte AU MOINS une activité.

    ⚠️ C'est ce qui sépare « à mesurer » de « rien à mesurer ». La page Temps
    n'offre que les rôles qui tiennent une activité de la carto regardée
    (`roles_de_la_carto`) : un rôle qui n'en tient aucune ne peut être pesé
    NULLE PART. Rangé avec ceux qui attendent une mesure, il transforme la
    liste de travail en mur — mesuré chez le pilote, 108 lignes identiques
    dont la plupart ne mènent à rien.

    ⚠️ UNE requête, sur la table d'association : lire les activités de chaque
    rôle en boucle, c'est le défaut que tout ce module est fait d'éviter.
    """
    out = {}
    for rid, aid in db.session.query(activity_roles.c.role_id,
                                     activity_roles.c.activity_id).all():
        e = entites.get(aid)
        if e:
            out.setdefault(rid, set()).add(e)
    return out


def _entite_de(analyse, entites):
    """La carto sur laquelle porte une analyse de rôle.

    ⚠️ Les lignes d'une analyse viennent toutes de la MÊME carto :
    `/temps/api/role_activities` les filtre sur l'entité active. On lit donc
    celle de la première ligne. Une analyse bâtie autrement compterait pour
    sa première carto — et comme l'écran NOMME l'entité, l'anomalie se voit.
    """
    for ln in analyse.lines:
        e = entites.get(ln.activity_id)
        if e:
            return e
    return None


def periodes_disponibles():
    """Les mois pour lesquels au moins un rôle est mesuré, du plus récent.

    ⚠️ Les analyses de RÔLE seulement : c'est le seul poids que ce tableau
    lit. Offrir les mois d'une faiblesse ferait choisir une période où la
    colonne des rôles serait vide.
    """
    lignes = (db.session.query(TimeRoleAnalysis.periode)
              .filter(TimeRoleAnalysis.periode.isnot(None))
              .distinct().all())
    return sorted({p[0] for p in lignes if p[0]}, reverse=True)


# ═══════════════════════════════════════════════════════════════════════════
#  Peser
# ═══════════════════════════════════════════════════════════════════════════

def _mesures(periode, durees, entites, noms_entites, params):
    """Une mesure par (rôle, carto) pour cette période.

    ⚠️ La PLUS RÉCENTE quand il y en a plusieurs pour le même couple : deux
    analyses du même rôle sur la même carto et le même mois sont deux
    tentatives, pas deux charges — les additionner compterait le travail deux
    fois.
    """
    from Code.routes.time_view import _role_summary

    retenues = {}
    # ⚠️ Les LIGNES en bloc : `R.lines` est une relation paresseuse, donc une
    # requête par analyse — mesuré, le coût grandissait de 12 à 16 requêtes
    # pour quatre analyses de plus. C'est exactement le défaut que ce module
    # est fait d'éviter.
    for R in (TimeRoleAnalysis.query
              .options(selectinload(TimeRoleAnalysis.lines))
              .filter(TimeRoleAnalysis.periode == periode)
              .order_by(TimeRoleAnalysis.id.asc()).all()):
        if not R.role_id or not R.lines:
            continue
        cle = (R.role_id, _entite_de(R, entites))
        retenues[cle] = R

    out = {}
    for (role_id, entite_id), R in retenues.items():
        resume = _role_summary(R, params=params, durees=durees)
        out.setdefault(role_id, []).append({
            "analyse_id": R.id,
            "nom": (getattr(R, "name", None) or "").strip(),
            "entite_id": entite_id,
            "entite": noms_entites.get(entite_id) or "",
            "periode": R.periode,
            "n_activites": len(R.lines),
            "annuel_min": resume["annual_minutes"],
        })
    # Dans chaque rôle, la carto la plus lourde d'abord : c'est l'ordre dans
    # lequel on compare « qui performe ».
    for v in out.values():
        v.sort(key=lambda m: -m["annuel_min"])
    return out


def _derniers_mois():
    """Le dernier mois où chaque rôle a été mesuré — même hors période.

    Sans lui, « non mesuré » ne distingue pas un rôle qu'on n'a jamais pesé
    d'un rôle pesé le mois dernier, et les deux ne demandent pas le même
    geste.
    """
    out = {}
    for rid, per in (db.session.query(TimeRoleAnalysis.role_id,
                                      TimeRoleAnalysis.periode)
                     .filter(TimeRoleAnalysis.periode.isnot(None)).all()):
        if rid and (rid not in out or per > out[rid]):
            out[rid] = per
    return out


def _generiques(durees, params):
    """Le poids PAR DÉFAUT de chaque rôle : `{role_id: annuel_min}`.

    Une analyse GÉNÉRIQUE ne décrit ni un mois ni une carto : elle répond à
    « que pèse ce rôle, tout court ». C'est elle qui permet à la page RH de
    montrer les rôles hors de toute cartographie, et c'est elle qui empêche
    une personne de tomber à zéro parce qu'on regarde un mois où son rôle
    n'a pas été pesé.

    ⚠️ **La PLUS RÉCENTE gagne** quand un rôle en porte plusieurs — exactement
    la règle de `_mesures`. Deux analyses génériques du même rôle sont deux
    tentatives, pas deux charges : les additionner compterait le travail deux
    fois. L'ordre ASC + écrasement fait que le plus grand `id` reste.

    ⚠️ Les LIGNES en bloc (`selectinload`) : `R.lines` est paresseuse, donc
    une requête par analyse. C'est le défaut que ce module existe pour éviter.
    """
    from Code.routes.time_view import _role_summary

    retenues = {}
    for R in (TimeRoleAnalysis.query
              .options(selectinload(TimeRoleAnalysis.lines))
              .filter(TimeRoleAnalysis.generique.is_(True))
              .order_by(TimeRoleAnalysis.id.asc()).all()):
        if not R.role_id or not R.lines:
            continue
        retenues[R.role_id] = R

    out = {}
    for role_id, R in retenues.items():
        resume = _role_summary(R, params=params, durees=durees)
        out[role_id] = {
            "analyse_id": R.id,
            "nom": (getattr(R, "name", None) or "").strip(),
            "n_activites": len(R.lines),
            "annuel_min": resume["annual_minutes"],
        }
    return out


def poids_du_role(generiques, poids_role, role_id):
    """Ce que ce rôle pèse POUR CETTE PERSONNE.

    ⚠️ C'est la règle, et elle vit à UN seul endroit : le tableau, la pop-up
    de détail et l'avertissement du plafond la lisent tous ici. Deux calculs
    d'un même poids finissent par afficher deux chiffres — c'est la leçon de
    `dashboard_rows`, payée une fois.

    1. le poids **GÉNÉRIQUE** du rôle, s'il en a un ;
    2. sinon, la **somme de toutes les cartos** où il est mesuré ;
    3. sinon NUL — personne ne l'a jamais pesé. Pas zéro : « on ne sait pas »
       et « rien à faire » ne demandent pas le même geste.

    ⚠️⚠️ **RENVERSEMENT du 28/11.** La veille, cette fonction rendait le poids
    du rôle DANS LA CARTO où la personne est rattachée, et NUL quand il n'y
    était pas mesuré. Le défaut s'est vu à l'usage : en regardant un mois où
    la carto d'attache n'a pas d'analyse, la personne tombait à rien — alors
    qu'elle a du travail mesuré ailleurs, et qu'il faut bien le compter.
        L'attache (`UserRole.entity_id`) n'a PAS disparu pour autant : elle
    continue de PLACER la personne dans la bonne colonne du damier, ce qui
    reste la seule façon de comparer deux titulaires d'un même rôle. Elle ne
    borne simplement plus son POIDS. Les deux questions — « où travaille-t-il »
    et « combien pèse-t-il » — ne se répondent plus avec la même donnée.
    """
    g = (generiques or {}).get(role_id)
    if g is not None:
        return g.get("annuel_min") if isinstance(g, dict) else g
    return poids_role.get(role_id)


def charge(periode=None, portee="mois"):
    """Le poids de chaque rôle et de chaque personne.

    `portee` choisit CE QU'ON REGARDE, et les deux ne se mélangent jamais :

    - **« mois »** — les analyses datées, carto par carto. Le damier
      rôle × cartographie, et la comparaison « qui performe ».
    - **« global »** — les analyses GÉNÉRIQUES, hors de toute carto. Une ligne
      par rôle, son poids par défaut, ses titulaires. Il n'y a alors pas de
      colonnes : un rôle générique n'appartient à aucune cartographie.

    ⚠️ Deux VUES, pas un mélange. Une case qui vaudrait tantôt un poids
    mensuel tantôt un poids générique ne se comparerait à rien — c'est ce
    que l'écran évite en posant la question une fois, en haut.
    ⚠️ Le POIDS D'UNE PERSONNE, lui, suit la même règle dans les deux vues
    (`poids_du_role` : le générique d'abord, sinon le mesuré). Sans quoi la
    même personne porterait deux totaux selon l'onglet regardé.

    Rend aussi les périodes disponibles, le plafond, et le calendrier qui a
    servi — l'écran doit pouvoir dire d'où viennent ses chiffres.
    """
    from Code.role_i18n import nom_affiche
    from Code.routes.time_view import get_calendar_params, heures_plein_temps

    params = get_calendar_params()
    plein_min = heures_plein_temps(params) * 60.0
    plafond_min = plein_min * PART_PLAFOND

    periodes = periodes_disponibles()
    if periode not in periodes:
        periode = periodes[0] if periodes else None

    portee = "global" if str(portee or "").strip().lower() == "global" else "mois"

    durees, entites, noms_entites = _decor()
    par_role = _mesures(periode, durees, entites, noms_entites, params) if periode else {}
    # ⚠️ Les génériques sont lus dans LES DEUX vues : la vue globale les
    # montre, et la vue mensuelle en a besoin pour le poids des personnes.
    generiques = _generiques(durees, params)
    derniers = _derniers_mois()
    cartos_de = _cartos_par_role(entites)
    # ⚠️ `get_active_id` lit la SESSION : hors requête — un script, un banc —
    #    elle LÈVE. Relevé au banc, pas en test : la suite appelle `charge()`
    #    à travers un client HTTP, qui en a toujours une. Sans contexte, le
    #    tri retombe sur l'alphabet, et c'est juste : il n'y a alors aucune
    #    carto ouverte à préférer.
    active = Entity.get_active_id() if has_request_context() else None

    roles = Role.query.all()
    # ⚠️ UNE seule lecture de `user_roles`, pour les deux index : la lire deux
    # fois, c'est une requête de plus pour la même chose.
    liens = UserRole.query.all()
    titulaires, roles_de, attache = {}, {}, {}
    for ur in liens:
        titulaires.setdefault(ur.role_id, []).append(ur.user_id)
        roles_de.setdefault(ur.user_id, []).append(ur.role_id)
        # OÙ cette personne tient ce rôle. NULL = pas rattachée.
        attache[(ur.user_id, ur.role_id)] = getattr(ur, "entity_id", None)
    comptes = {u.id: u for u in User.query.order_by(User.last_name, User.first_name).all()}

    def _nom(u):
        return ("%s %s" % (u.first_name or "", u.last_name or "")).strip() or u.email

    # ── Les rôles ────────────────────────────────────────────────────────
    roles_json = []
    poids_role = {}
    #: {role_id: {entite_id: annuel_min}} — le poids d'un rôle CARTO PAR CARTO.
    #  C'est lui qui permet de comparer deux titulaires du même rôle : sans
    #  lui, chacun portait la somme de toutes les cartos, donc le même chiffre.
    poids_carto = {}
    for r in roles:
        gen = generiques.get(r.id)
        mes_mois = par_role.get(r.id) or []
        # ⚠️ `poids_role` reste la somme des cartos MESURÉES, quelle que soit
        # la vue : c'est le repli de `poids_du_role`, et il ne doit pas
        # changer de sens selon l'onglet qu'on regarde.
        poids_role[r.id] = (sum(m["annuel_min"] for m in mes_mois)
                            if mes_mois else None)
        poids_carto[r.id] = {m["entite_id"]: m["annuel_min"] for m in mes_mois
                             if m["entite_id"]}

        # Ce que LA LIGNE du damier montre, selon la vue.
        if portee == "global":
            # ⚠️ Une mesure générique n'a PAS d'entité : elle ne tombe donc
            # dans aucune colonne, et c'est exactement ce qui fait de la vue
            # globale une LISTE et non un damier.
            mes = ([dict(gen, entite_id=None, entite=LIBELLE_GLOBAL,
                         periode=None)]
                   if gen else [])
        else:
            mes = mes_mois
        total = sum(m["annuel_min"] for m in mes)

        roles_json.append({
            "id": r.id,
            "nom": nom_affiche(r),
            "mesure": bool(mes),
            "annuel_min": total if mes else None,
            # La part d'un temps plein : c'est elle qui se lit, pas les minutes.
            "part": (total / plein_min) if (mes and plein_min) else None,
            "mesures": mes,
            #: Le poids PAR DÉFAUT, toujours rendu — les deux vues s'en
            #  servent, et la page Rôles le lit par la même route.
            "generique_min": gen["annuel_min"] if gen else None,
            #: La somme des cartos MESURÉES, toujours rendue elle aussi.
            #  ⚠️ `annuel_min` change de sens avec la vue ; celle-ci non. Sans
            #  elle, `verdict_ajout` n'aurait aucun repli à lire en vue
            #  globale, et se tairait sur un rôle pourtant mesuré.
            "mesure_min": poids_role[r.id],
            "generique_part": ((gen["annuel_min"] / plein_min)
                               if (gen and plein_min) else None),
            "derniere_periode": derniers.get(r.id),
            # Où ce rôle PEUT être pesé — et donc s'il peut l'être du tout.
            # ⚠️ La carto OUVERTE d'abord : cliquer la pastille change la
            # carto active, et on ne déplace pas quelqu'un qui pouvait rester
            # où il est. L'alphabet ne départage que le reste.
            "cartos_possibles": sorted(
                ({"id": e, "nom": noms_entites.get(e) or ""}
                 for e in cartos_de.get(r.id, ())),
                key=lambda c: (c["id"] != active, c["nom"].lower())),
            "titulaires": [{"id": i, "nom": _nom(comptes[i]),
                            "entite_id": attache.get((i, r.id)),
                            "entite": noms_entites.get(attache.get((i, r.id))) or ""}
                           for i in titulaires.get(r.id, []) if i in comptes],
        })
    # Le plus lourd d'abord ; les non mesurés en fin de liste — un rôle sans
    # mesure n'a pas de rang dans un classement de poids.
    roles_json.sort(key=lambda x: (x["annuel_min"] is None,
                                   -(x["annuel_min"] or 0), x["nom"].lower()))

    # ── Les personnes ────────────────────────────────────────────────────
    noms_roles = {r["id"]: r["nom"] for r in roles_json}

    personnes = []
    for u in comptes.values():
        siens = []
        total, sans = 0.0, 0
        for rid in roles_de.get(u.id, []):
            if rid not in noms_roles:
                continue
            ent = attache.get((u.id, rid))
            p = poids_du_role(generiques, poids_role, rid)
            if p is None:
                sans += 1
            else:
                total += p
            siens.append({"id": rid, "nom": noms_roles[rid], "annuel_min": p,
                          # D'OÙ vient ce chiffre : l'écran doit pouvoir le
                          # dire, sinon deux lignes voisines portent des
                          # grandeurs différentes sans que rien ne l'indique.
                          "source": ("generique" if rid in generiques
                                     else ("mesure" if p is not None else None)),
                          "entite_id": ent,
                          "entite": noms_entites.get(ent) or "",
                          # Les cartos où CE rôle est mesuré : de quoi changer
                          # l'attache sans deviner ce qui existe.
                          "cartos": [{"id": m["entite_id"], "nom": m["entite"],
                                      "annuel_min": m["annuel_min"]}
                                     for m in (par_role.get(rid) or [])
                                     if m["entite_id"]]})
        siens.sort(key=lambda x: (x["annuel_min"] is None, -(x["annuel_min"] or 0)))
        personnes.append({
            "id": u.id,
            "nom": _nom(u),
            "email": u.email,
            "n_roles": len(siens),
            # ⚠️ NUL quand AUCUN de ses rôles n'est mesuré : zéro se lirait
            # « cette personne n'a rien à faire ».
            "annuel_min": total if (siens and sans < len(siens)) else None,
            "part_plafond": (total / plafond_min) if (plafond_min and siens and sans < len(siens)) else None,
            "sans_mesure": sans,
            "roles": siens,
        })
    personnes.sort(key=lambda x: (x["annuel_min"] is None,
                                  -(x["annuel_min"] or 0), x["nom"].lower()))

    # ── Qui performe : les titulaires, posés dans LEUR carto ─────────────
    # ⚠️ Le placement se décide ICI, pas dans le navigateur : c'est la même
    # règle que le poids ci-dessus, et deux lectures d'une même attache
    # finiraient par ne plus dire la même chose.
    charges = {p["id"]: p for p in personnes}
    for r in roles_json:
        # ⚠️ Par CARTO, et non par MESURE. Une personne peut être située sur
        # une carto où ce rôle n'est pas mesuré : attachée aux mesures, elle
        # ne tombait dans AUCUNE case — ni dans « non situés », puisqu'elle
        # EST située. Elle disparaissait de la ligne de son propre rôle.
        # Posée dans la case VIDE de sa carto, elle dit la seule chose vraie :
        # quelqu'un travaille là, et personne n'y a pesé ce rôle.
        # ⚠️ Clés en TEXTE : c'est ce que le navigateur compare (`String(id)`).
        # ⚠️ En vue GLOBALE il n'y a qu'UNE colonne, et elle n'appartient à
        # aucune carto : tout le monde y tombe. Laisser le placement par
        # attache y mettrait chacun dans « non situés » — c'est-à-dire la
        # ligne entière vide, alors qu'il n'y a précisément rien à situer.
        if portee == "global":
            r["titulaires_carto"] = {"_": [
                {"id": t["id"], "nom": t["nom"],
                 "total_min": charges.get(t["id"], {}).get("annuel_min"),
                 "part_plafond": charges.get(t["id"], {}).get("part_plafond")}
                for t in r["titulaires"]]}
            r["sans_carto"] = []
            continue
        par_carto = {}
        for t in r["titulaires"]:
            if not t["entite_id"]:
                continue
            par_carto.setdefault(str(t["entite_id"]), []).append(
                {"id": t["id"], "nom": t["nom"],
                 # Sa charge TOTALE, tous rôles confondus : c'est elle qui dit
                 # si la personne est déjà chargée par ailleurs.
                 "total_min": charges.get(t["id"], {}).get("annuel_min"),
                 "part_plafond": charges.get(t["id"], {}).get("part_plafond")})
        r["titulaires_carto"] = par_carto
        # Ceux que personne n'a situés : ils ne se comparent pas, et l'écran
        # doit le dire plutôt que de les ranger au hasard dans une colonne.
        r["sans_carto"] = [{"id": t["id"], "nom": t["nom"]}
                           for t in r["titulaires"] if not t["entite_id"]]

    entite_calendrier = None
    try:
        eid = Entity.get_active_id()
        entite_calendrier = noms_entites.get(eid)
    except Exception:
        pass

    return {
        "ok": True,
        "portee": portee,
        #: Y a-t-il seulement de quoi offrir la vue globale ? Sans ce drapeau
        #  la bascule mènerait à un écran vide, et on chercherait pourquoi.
        "a_generiques": bool(generiques),
        "periode": periode,
        "periodes": periodes,
        "calendrier": params,
        "entite_calendrier": entite_calendrier,
        "plein_temps_min": plein_min,
        "plafond_min": plafond_min,
        "part_plafond": PART_PLAFOND,
        "roles": roles_json,
        "personnes": personnes,
    }


def verdict_ajout(charge_payload, user_id, role_id, entite_id=None):
    """Ce que l'ajout d'un rôle ferait à la charge d'une personne.

    ⚠️ Le MÊME calcul que l'écran affiche, servi depuis la même source : le
    navigateur n'a pas à le refaire, et deux implémentations d'un même
    verdict finissent par diverger (c'est la leçon de `dashboard_rows`).

    ⚠️⚠️ **`entite_id` ne borne PLUS le chiffre** (renversement du 28/11, voir
    `poids_du_role`). Il reste dans la signature parce que l'appelant coche
    bien DEPUIS une carto, et que c'est elle qui sera attachée au lien — mais
    ce que la personne portera est désormais le poids du rôle au sens de
    `poids_du_role` : le générique d'abord, sinon la somme des cartos
    mesurées. Annoncer autre chose ici qu'ailleurs ferait mentir
    l'avertissement au moment précis où on s'y fie.
    """
    plafond = charge_payload.get("plafond_min") or 0
    gens = {p["id"]: p for p in charge_payload.get("personnes", [])}
    roles = {r["id"]: r for r in charge_payload.get("roles", [])}
    moi, role = gens.get(user_id), roles.get(role_id)
    if not moi or not role or not plafond:
        return None
    # ⚠️ La MÊME cascade que `poids_du_role`, lue sur le payload : `annuel_min`
    # change de sens avec la vue, ces deux champs-là jamais.
    ajout = role.get("generique_min")
    if ajout is None:
        ajout = role.get("mesure_min")
    if ajout is None:
        # Un rôle que personne n'a jamais pesé n'ajoute rien de connu : on ne
        # prévient pas d'un dépassement qu'on ne sait pas calculer.
        return None
    avant = moi.get("annuel_min") or 0.0
    apres = avant + ajout
    return {
        "avant_min": avant, "ajout_min": ajout, "apres_min": apres,
        "plafond_min": plafond,
        "part_avant": avant / plafond, "part_apres": apres / plafond,
        "depasse": apres > plafond,
        "deja": avant > plafond,
    }


# ═══════════════════════════════════════════════════════════════════════════
#  Le poids d'un rôle, et D'OÙ il vient — pour la page Rôles
# ═══════════════════════════════════════════════════════════════════════════

def poids_des_roles():
    """Le poids PAR DÉFAUT de chaque rôle, avec son détail par ACTIVITÉ.

    La page Rôles en fait deux choses : un indicateur à droite de chaque
    ligne (le chiffre), et un volet qui dit d'où ce chiffre vient (les
    lignes). Les deux lisent la MÊME source — sinon le détail finirait par
    ne plus totaliser l'indicateur qu'il explique.

    ⚠️ **Par activité, pas par tâche.** C'est ce que `TimeRoleLine` porte, et
    c'est la décomposition exacte du total. Les tâches d'un rôle
    (`task_roles` + `Task.duration_minutes`) sont une AUTRE grandeur, sans
    récurrence : leur somme ne vaudrait pas le poids annuel, et deux totaux
    sous un même titre ne se lisent pas.

    ⚠️ La même arithmétique que `_role_summary`, ligne par ligne :
    `annuel_minutes(durée × fréquence, récurrence)`. L'annualisation est
    linéaire dans chaque classe de récurrence, donc la somme des lignes vaut
    le total — et un cliquet le vérifie, parce que c'est exactement le genre
    d'égalité qui se perd en silence.

    ⚠️ Le poids GÉNÉRIQUE, et lui seul : c'est « le poids du rôle », sans
    mois ni carto. Un rôle qui n'en a pas rend NUL — pas zéro.

    Coût FIXE : une requête pour les analyses (lignes comprises), une pour
    les noms d'activité, une pour le calendrier.
    """
    from Code.routes.time_view import (annuel_minutes, get_calendar_params,
                                       heures_plein_temps)
    from Code.translations import t

    params = get_calendar_params()
    plein_min = heures_plein_temps(params) * 60.0
    durees, entites, noms_entites = _decor()

    retenues = {}
    for R in (TimeRoleAnalysis.query
              .options(selectinload(TimeRoleAnalysis.lines))
              .filter(TimeRoleAnalysis.generique.is_(True))
              .order_by(TimeRoleAnalysis.id.asc()).all()):
        if not R.role_id or not R.lines:
            continue
        retenues[R.role_id] = R          # la PLUS RÉCENTE gagne

    besoins = {ln.activity_id for R in retenues.values() for ln in R.lines}
    noms_act = {}
    if besoins:
        noms_act = {a.id: (a.name, a.entity_id) for a in
                    Activities.query.filter(Activities.id.in_(besoins)).all()}

    out = {}
    for role_id, R in retenues.items():
        lignes, total = [], 0.0
        for ln in R.lines:
            par_periode = float(durees.get(ln.activity_id, 0)
                                if not ln.duration_minutes
                                else ln.duration_minutes) * max(1, ln.frequency)
            an = annuel_minutes(par_periode, ln.recurrence, params)
            total += an
            nom, eid = noms_act.get(ln.activity_id, ("", None))
            lignes.append({
                "activite_id": ln.activity_id,
                "activite": nom,
                "carto": noms_entites.get(eid) or "",
                "duree_min": float(ln.duration_minutes or 0),
                "recurrence": ln.recurrence,
                # Le libellé est résolu ICI : voir CLE_RYTHME.
                "rythme": (t(CLE_RYTHME[ln.recurrence])
                           if ln.recurrence in CLE_RYTHME
                           else (ln.recurrence or "")),
                "frequence": max(1, ln.frequency),
                "annuel_min": an,
                "heures": heures(an),
            })
        # Le plus lourd d'abord : c'est ce qui fait le poids du rôle.
        lignes.sort(key=lambda x: -x["annuel_min"])
        part = (total / plein_min) if plein_min else None
        out[role_id] = {
            "analyse_id": R.id,
            "annuel_min": total,
            "part": part,
            # Mis en forme ICI, pas dans le gabarit : l'arrondi et l'espace
            # avant le « % » sont des règles, et une règle réécrite dans un
            # gabarit finit par ne plus dire la même chose qu'ailleurs.
            "heures": heures(total),
            "part_txt": pourcent(part),
            "n_activites": len(lignes),
            "lignes": lignes,
        }
    return out
