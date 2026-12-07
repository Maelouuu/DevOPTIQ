# -*- coding: utf-8 -*-
"""Importer des données depuis un fichier — page Carte et page Comptes.

La MÊME fenêtre sert aux deux, parce que c'est le même travail : lire un
fichier, le faire relire par l'IA s'il n'a pas la forme attendue, vérifier
chaque ligne, écrire ce qu'on a gardé. Seul le catalogue change :

  · page Carte   — rôles, tâches, outils (`CARTO`), plus l'import MULTIPLE ;
  · page Comptes — les collaborateurs (`users`), et eux seuls.

Pour chacune, le même parcours :

  1. LIRE — le fichier est lu tel quel quand ses colonnes sont reconnues :
     synonymes français et anglais, casse et accents ignorés, ligne d'en-tête
     cherchée dans les dix premières lignes de chaque feuille.
  2. ORGANISER — sinon, l'IA désigne les colonnes : la ligne d'en-tête et, pour
     chaque champ, la colonne qui le porte. ⚠️ Elle n'écrit AUCUNE donnée : les
     lignes restent celles du fichier, relues par le code. Une IA qui
     réécrirait les lignes pourrait en inventer ; une IA qui désigne des
     colonnes se vérifie d'un coup d'œil — et l'écran montre sa lecture AVANT
     qu'on l'accepte.
  3. VÉRIFIER — chaque ligne reçoit son statut contre la base, selon la PORTÉE
     choisie. Rien n'est écrit.
  4. IMPORTER — seulement ce que l'utilisateur a gardé, en UNE transaction.

⚠️ Les COMPTES ne s'importent que depuis la page Comptes, et seulement par qui
peut en créer (`can_create_accounts`) : créer un compte engage toute
l'instance. La fenêtre de la carte n'en propose donc pas la carte, un import
multiple ne les prend pas — et une feuille de collaborateurs déposée là-bas est
REPÉRÉE (`COMPTES`) pour être écartée avec un renvoi vers la bonne page : sans
ce repérage, « Prénom | Nom | E-mail » passerait pour une liste de rôles, et
chaque nom de famille deviendrait un rôle.

⚠️ La portée dépend de la donnée. Un compte vaut pour toute l'instance ; un
rôle, un outil se posent dans une ou plusieurs cartos ; une tâche appartient à
une activité, donc aux cartos où cette activité existe. Et on n'écrit jamais
que dans une carto où le compte écrit déjà (`can_edit`) : un identifiant venu
du navigateur ne suffit pas.
"""
import csv
import io
import json
import os
import re
import secrets
import unicodedata
import uuid
from difflib import SequenceMatcher

import openpyxl
from flask import Blueprint, current_app, jsonify, request, send_file, session, url_for

from Code.extensions import db
from Code.models.models import Activities, Entity, Role, Task, Tool, User, UserRole
from Code.translations import t

import_hub_bp = Blueprint("import_hub", __name__, url_prefix="/api/import")

MAX_OCTETS = 5 * 1024 * 1024
MAX_LIGNES = 2000
MAX_FICHIERS = 8
EXTENSIONS = (".xlsx", ".xlsm", ".csv")
# Les libellés DISTINCTS de la colonne « Skills / Knowledge » envoyés à l'IA en
# un appel. Mesuré sur le fichier du pilote : 210 distincts pour 315
# occurrences — c'est l'ordre de grandeur réel, et au-delà on s'arrête plutôt
# que de faire une réponse que personne ne relira.
MAX_COMPETENCES = 400
# Même règle que la création d'un compte à la main (gestion_compte).
MDP_MIN = 6
# L'ordre d'écriture d'un import multiple : les rôles avant les comptes qui
# les reçoivent, les outils avant les tâches qui s'en servent.
ORDRE = ("roles", "outils", "users", "taches")
# Ce que la fenêtre de la page Carte propose : les comptes n'y sont pas.
CARTO = ("roles", "outils", "taches")

# ── Le catalogue des natures ────────────────────────────────────────────────
# `aide` décrit le champ à l'IA (jamais affiché : l'écran a ses libellés).
# `noms` : ce qu'une feuille ou un fichier de cette nature a de chances de
# s'appeler — de quoi départager deux natures aux colonnes semblables.
TYPES = {
    "roles": {
        "noms": ["role", "roles", "poste", "postes", "fonction", "fonctions", "position",
                 "positions", "job", "jobs", "metier", "metiers"],
        "champs": [
            {"cle": "nom", "requis": True, "aide": "intitulé du rôle ou du poste",
             "syn": ["nom", "name", "role", "rôle", "intitule", "intitulé", "poste", "fonction",
                     "title", "job", "job title", "position", "metier", "métier"]},
            {"cle": "mission", "requis": False, "aide": "mission ou description du rôle",
             "syn": ["mission", "missions", "mission generale", "description", "descriptif",
                     "objectif", "purpose", "responsabilites", "responsabilités",
                     "responsibilities"]},
        ],
    },
    "users": {
        "noms": ["utilisateur", "utilisateurs", "collaborateur", "collaborateurs", "compte",
                 "comptes", "personne", "personnes", "salarie", "salaries", "employe",
                 "employes", "user", "users", "account", "accounts", "people", "staff",
                 "employee", "employees", "equipe", "team", "effectif", "effectifs"],
        "champs": [
            {"cle": "prenom", "requis": True, "aide": "prénom de la personne",
             "syn": ["prenom", "prénom", "first name", "firstname", "given name", "forename"]},
            {"cle": "nom", "requis": True, "aide": "nom de famille de la personne",
             "syn": ["nom", "nom de famille", "last name", "lastname", "surname", "family name"]},
            {"cle": "email", "requis": True, "aide": "adresse e-mail (sert d'identifiant)",
             "syn": ["email", "e-mail", "mail", "courriel", "adresse mail", "adresse e-mail",
                     "email address", "e mail", "adresse electronique"]},
            {"cle": "statut", "requis": False,
             "aide": "niveau d'accès : utilisateur, champion, coordinateur ou administrateur",
             "syn": ["statut", "status", "profil", "profile", "droits", "access", "acces",
                     "niveau d'acces", "access level", "habilitation"]},
            {"cle": "role", "requis": False, "aide": "rôle ou poste tenu dans l'organisation",
             "syn": ["role", "rôle", "poste", "fonction", "job", "job title", "position",
                     "metier", "métier"]},
            {"cle": "mot_de_passe", "requis": False, "aide": "mot de passe initial",
             "syn": ["mot de passe", "password", "mdp", "pwd", "pass"]},
        ],
    },
    "taches": {
        "noms": ["tache", "taches", "task", "tasks", "activite", "activites", "activity",
                 "activities", "processus", "process"],
        "champs": [
            {"cle": "activite", "requis": True,
             "aide": "nom de l'activité à laquelle la tâche appartient",
             "syn": ["activite", "activité", "activity", "processus", "process",
                     "semi finish", "semi-finish", "nom de l'activite"]},
            {"cle": "tache", "requis": True, "aide": "intitulé de la tâche",
             "syn": ["tache", "tâche", "task", "etape", "étape", "step", "operation",
                     "opération"]},
            {"cle": "description", "requis": False, "aide": "description ou commentaire de la tâche",
             # ⚠️ « MISC » est la dernière colonne des tableaux du pilote : elle
             # n'était reconnue par rien, donc sa ligne de commentaire ne
             # rejoignait pas la description de la tâche.
             "syn": ["description", "commentaire", "comment", "commentary", "detail", "détail",
                     "note", "notes", "misc", "divers", "remarque", "remarques", "remarks",
                     "observation", "observations"]},
            {"cle": "outils", "requis": False, "aide": "outils utilisés, séparés par des virgules",
             "syn": ["outil", "outils", "tool", "tools", "logiciel", "logiciels", "software",
                     "equipement", "équipement", "equipment"]},
            {"cle": "garant", "requis": False, "aide": "rôle garant de l'activité",
             "syn": ["garant", "guarantor", "responsable", "owner", "accountable"]},
            {"cle": "realisateur", "requis": False, "aide": "rôle qui réalise la tâche",
             "syn": ["realisateur", "réalisateur", "doer", "executant", "exécutant", "executor",
                     "acteur", "responsible", "realise par"]},
            {"cle": "approbateur", "requis": False, "aide": "rôle qui valide la tâche",
             "syn": ["approbateur", "approver", "checker", "valideur", "validateur",
                     "valide par"]},
            {"cle": "competences", "requis": False,
             "aide": "compétences requises, séparées par des virgules",
             "syn": ["competence", "compétence", "competences", "compétences", "skills", "skill",
                     "savoir", "savoirs", "knowledge"]},
        ],
    },
    "outils": {
        "noms": ["outil", "outils", "tool", "tools", "logiciel", "logiciels", "software",
                 "equipement", "equipements", "equipment", "application", "applications"],
        "champs": [
            {"cle": "nom", "requis": True, "aide": "nom de l'outil, du logiciel ou de l'équipement",
             "syn": ["nom", "name", "outil", "tool", "logiciel", "software", "equipement",
                     "équipement", "equipment", "application"]},
            {"cle": "description", "requis": False, "aide": "description ou usage de l'outil",
             "syn": ["description", "usage", "utilisation", "commentaire", "comment", "detail",
                     "détail", "notes"]},
        ],
    },
}

# Les colonnes d'une liste de COLLABORATEURS : repérée pour être écartée,
# jamais importée ici.
COMPTES = {
    "prenom": ["prenom", "prénom", "first name", "firstname", "given name", "forename"],
    "nom": ["nom", "nom de famille", "last name", "lastname", "surname", "family name"],
    "email": ["email", "e-mail", "mail", "courriel", "adresse mail", "adresse e-mail",
              "email address", "e mail", "adresse electronique"],
}

# Une colonne qui porte le nom ENTIER d'une personne.
NOM_COMPLET = {"nom complet", "full name", "fullname", "nom et prenom", "nom prenom",
               "prenom nom", "prenom et nom", "collaborateur", "employee", "employe",
               "salarie", "personne", "person", "identite", "name surname", "complete name"}

UTILISATEUR = {"user", "users", "utilisateur", "collaborateur", "membre", "member",
               "employee", "salarie", "lecteur", "viewer", "consultation", "standard"}

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _lang():
    return session.get("lang", "fr")


def _norm(v):
    """Minuscules, sans accents, tout ce qui n'est ni lettre ni chiffre → espace."""
    s = unicodedata.normalize("NFKD", str(v or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _txt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


# ══════════════════════════════════════════════════════════════════════
#  Lire un fichier
# ══════════════════════════════════════════════════════════════════════
class FichierIllisible(Exception):
    pass


def _lire_feuilles(fichier):
    """[(nom de feuille, lignes)] — chaque ligne est une liste de textes.

    xlsx / xlsm par openpyxl (valeurs calculées, jamais les formules), csv avec
    son séparateur deviné ; la « feuille » d'un csv porte le nom du fichier,
    qui dit souvent ce qu'il contient. ⚠️ `.xls` (l'ancien format binaire)
    n'est pas lu : openpyxl ne le sait pas, et l'annoncer comme accepté ferait
    échouer plus loin avec un message obscur.
    """
    nom = fichier.filename or ""
    if not nom.lower().endswith(EXTENSIONS):
        raise FichierIllisible(t("imph.err_format"))
    donnees = fichier.read(MAX_OCTETS + 1)
    if len(donnees) > MAX_OCTETS:
        raise FichierIllisible(t("imph.err_trop_gros"))
    if not donnees:
        raise FichierIllisible(t("imph.err_vide"))

    if nom.lower().endswith(".csv"):
        texte = None
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                texte = donnees.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            sep = csv.Sniffer().sniff(texte[:4096], delimiters=",;\t|").delimiter
        except csv.Error:
            sep = ";" if texte.count(";") > texte.count(",") else ","
        lignes = [[_txt(c) for c in l] for l in csv.reader(io.StringIO(texte), delimiter=sep)]
        return [(os.path.splitext(os.path.basename(nom))[0], _elaguer(lignes))]

    try:
        wb = openpyxl.load_workbook(io.BytesIO(donnees), data_only=True, read_only=True)
    except Exception:
        raise FichierIllisible(t("imph.err_illisible"))
    feuilles = []
    for ws in wb.worksheets:
        lignes = []
        for row in ws.iter_rows(values_only=True):
            lignes.append([_txt(c) for c in row])
            if len(lignes) > MAX_LIGNES + 50:
                break
        feuilles.append((ws.title, _elaguer(lignes)))
    wb.close()
    return feuilles


def _elaguer(lignes):
    """Retire les cellules vides en fin de ligne et les lignes vides en fin de feuille."""
    out = []
    for l in lignes:
        while l and not l[-1]:
            l = l[:-1]
        out.append(l)
    while out and not out[-1]:
        out.pop()
    return out


# ══════════════════════════════════════════════════════════════════════
#  Reconnaître les colonnes
# ══════════════════════════════════════════════════════════════════════
def _synonymes(type_, champ):
    """Les synonymes du champ, plus ses deux libellés d'écran (FR et EN) : un
    modèle téléchargé puis rempli doit toujours être reconnu."""
    syn = {_norm(s) for s in champ["syn"]}
    for lang in ("fr", "en"):
        syn.add(_norm(t("imph.f_%s_%s" % (type_, champ["cle"]), lang)))
    return {s for s in syn if s}


def _score(entete, synonymes):
    """3 = identique ; 2 = un synonyme apparaît comme MOTS entiers de l'en-tête.
    Au mot près : « prenom » ne contient pas le mot « nom »."""
    e = _norm(entete)
    if not e:
        return 0
    if e in synonymes:
        return 3
    mots = f" {e} "
    return 2 if any(f" {s} " in mots for s in synonymes) else 0


def _correspondance(type_, entetes):
    """{champ: index de colonne} pour une ligne d'en-têtes. Une colonne ne sert
    qu'à un champ ; les correspondances exactes passent avant les partielles."""
    candidats = []
    for c in TYPES[type_]["champs"]:
        syn = _synonymes(type_, c)
        for i, e in enumerate(entetes):
            sc = _score(e, syn)
            if sc:
                candidats.append((-sc, i, c["cle"]))
    candidats.sort()
    prises, cols = {}, set()
    for _, i, cle in candidats:
        if cle not in prises and i not in cols:
            prises[cle] = i
            cols.add(i)
    return prises


def _colonne_emails(donnees):
    """Une colonne dont les valeurs sont des adresses e-mail, quel que soit son titre."""
    largeur = max((len(l) for l in donnees), default=0)
    for j in range(largeur):
        vals = [l[j] for l in donnees if j < len(l) and l[j]]
        if len(vals) >= 2 and sum(1 for v in vals if EMAIL.match(v)) >= 0.6 * len(vals):
            return True
    return False


def _personnes(lignes):
    """Cette feuille est-elle une liste de COLLABORATEURS ?

    Un nom de famille à côté d'un prénom, ou d'une colonne d'e-mails. ⚠️ Le nom
    doit être un titre EXACT (« Nom », « Last name ») : « Nom du rôle » ne
    désigne pas une personne, et un rôle au nom composé (« Chef de projet »)
    n'est pas un nom complet — c'est le titre de colonne qui tranche.
    """
    syn = {k: {_norm(s) for s in v} for k, v in COMPTES.items()}
    for idx, ligne in enumerate(lignes[:10]):
        nom = any(_score(e, syn["nom"]) == 3 or _norm(e) in NOM_COMPLET for e in ligne)
        if not nom:
            continue
        prenom = any(_score(e, syn["prenom"]) for e in ligne)
        email = any(_score(e, syn["email"]) for e in ligne) or _colonne_emails(
            lignes[idx + 1: idx + 40])
        if prenom or email:
            return True
    return False


def _nom_complet(entetes, cor, donnees):
    """(correspondance, colonne du nom complet) — pour les collaborateurs dont
    prénom et nom tiennent dans UNE colonne, cas courant des exports RH."""
    if "prenom" in cor and "nom" in cor:
        return cor, None
    if "prenom" not in cor:
        for i, e in enumerate(entetes):
            if _norm(e) in NOM_COMPLET and (i not in cor.values() or cor.get("nom") == i):
                return {k: v for k, v in cor.items() if k != "nom"}, i
    if "nom" in cor and "prenom" not in cor:
        col = cor["nom"]
        vals = [l[col] for l in donnees if col < len(l) and l[col]]
        if vals and sum(1 for v in vals if len(v.split()) >= 2) >= 0.6 * len(vals):
            return {k: v for k, v in cor.items() if k != "nom"}, col
    return cor, None


def _scinder(texte, ordre=None):
    """(prénom, nom) d'un nom complet. Sans ordre connu, le mot écrit en
    CAPITALES est le nom de famille (« DUPONT Jean », « Jean DUPONT ») ; à
    défaut, le prénom vient en premier."""
    mots = texte.split()
    if not mots:
        return "", ""
    if len(mots) == 1:
        return "", mots[0]
    if ordre not in ("prenom_nom", "nom_prenom"):
        maj = [m.isupper() and len(m) > 1 for m in mots]
        if not all(maj):
            if maj[0]:
                k = maj.index(False)
                return " ".join(mots[k:]), " ".join(mots[:k])
            if maj[-1]:
                k = len(maj) - maj[::-1].index(False)
                return " ".join(mots[:k]), " ".join(mots[k:])
        ordre = "prenom_nom"
    if ordre == "nom_prenom":
        return " ".join(mots[1:]), mots[0]
    return mots[0], " ".join(mots[1:])


def _nom_correspond(type_, nom):
    mots = f" {_norm(nom)} "
    return any(f" {s} " in mots for s in TYPES[type_]["noms"])


def _evaluer(type_, nom_feuille, lignes):
    """La meilleure ligne d'en-tête de cette feuille pour cette nature :
    (score, index, correspondance, colonne du nom complet) ou None."""
    requis = [c["cle"] for c in TYPES[type_]["champs"] if c["requis"]]
    nom_ok = _nom_correspond(type_, nom_feuille)
    meilleur = None
    for idx, ligne in enumerate(lignes[:10]):
        cor = _correspondance(type_, ligne)
        nc = None
        if type_ == "users":
            cor, nc = _nom_complet(ligne, cor, lignes[idx + 1: idx + 40])
        couverts = set(cor) | ({"prenom", "nom"} if nc is not None else set())
        if not couverts:
            continue
        n_req = sum(1 for r in requis if r in couverts)
        score = (n_req == len(requis), nom_ok, n_req, len(couverts))
        if meilleur is None or score > meilleur[0]:
            meilleur = (score, idx, cor, nc)
    return meilleur


def _nettoyer_liste(valeur):
    """« SAP ; Excel, - » → « SAP, Excel ». Les mentions d'absence (« No special
    skills required », « - », « n/a ») disparaissent DÈS la lecture : l'aperçu
    montre exactement ce qui sera importé."""
    from Code.routes.import_full import est_mention_vide
    return ", ".join(x.strip() for x in re.split(r"[,;\n]", valeur or "")
                     if not est_mention_vide(x))


def _propager_taches(lignes):
    """Cellules fusionnées et lignes de section : une activité (et son garant)
    vaut pour les lignes qui suivent jusqu'à la suivante. Une ligne sans tâche
    n'est pas importée ; si elle ne porte que des outils, ils rejoignent la
    tâche du dessus (tableaux où les outils d'une tâche s'étalent).

    ⚠️ Le garant ne passe PAS d'une activité à l'autre : une activité sans
    garant écrit héritait de celui du bloc précédent, et l'import aurait lié
    ce rôle, à tort, à une activité qu'il ne tient pas. Mieux vaut un garant
    manquant — visible, à compléter — qu'un garant faux."""
    out, dernier = [], {"activite": "", "garant": ""}
    for d in lignes:
        d["outils"] = _nettoyer_liste(d.get("outils"))
        d["competences"] = _nettoyer_liste(d.get("competences"))
        if d.get("activite") and _norm(d["activite"]) != _norm(dernier["activite"]):
            dernier = {"activite": d["activite"], "garant": ""}
        for k in ("activite", "garant"):
            if d.get(k):
                dernier[k] = d[k]
            else:
                d[k] = dernier[k]
        if not d.get("tache"):
            if d.get("outils") and out and out[-1]["activite"] == d["activite"]:
                out[-1]["outils"] = ", ".join(x for x in (out[-1]["outils"], d["outils"]) if x)
            continue
        out.append(d)
    return out


def _extraire(type_, lignes, idx, cor, nc=None, ordre=None):
    """Les lignes de données en dictionnaires {champ: texte}, un index `_i`
    pour que l'écran s'y retrouve."""
    champs = [c["cle"] for c in TYPES[type_]["champs"]]
    out = []
    for ligne in lignes[idx + 1:]:
        d = {c: "" for c in champs}
        d.update({cle: (ligne[i] if i < len(ligne) else "") for cle, i in cor.items()})
        if nc is not None and not d.get("prenom") and not d.get("nom"):
            d["prenom"], d["nom"] = _scinder(ligne[nc] if nc < len(ligne) else "", ordre)
        if any(d.values()):
            out.append(d)
    if type_ == "taches":
        out = _propager_taches(out)
    for i, d in enumerate(out):
        d["_i"] = i
    return out


def _part(pid, fichier, feuille, type_, lignes, idx=None, cor=None, nc=None, ordre=None,
          source="FICHIER", **extra):
    """Ce que l'écran reçoit pour une feuille : reconnue ou non, et pourquoi."""
    cor = cor or {}
    rep = {
        "id": pid, "fichier": fichier, "feuille": feuille, "type": type_,
        "source": source, "ligne_entete": idx,
        "entetes": lignes[idx] if idx is not None and 0 <= idx < len(lignes) else [],
        "correspondance": cor, "nom_complet": nc,
        "echantillon": [l[:12] for l in lignes[:7]],
        "reconnu": False, "manquants": [], "lignes": [],
    }
    rep.update(extra)
    if type_ is None or type_ == "comptes":
        return rep
    couverts = set(cor) | ({"prenom", "nom"} if nc is not None else set())
    rep["manquants"] = [c["cle"] for c in TYPES[type_]["champs"]
                        if c["requis"] and c["cle"] not in couverts]
    if rep["manquants"] or idx is None:
        return rep
    donnees = _extraire(type_, lignes, idx, cor, nc, ordre)
    if len(donnees) > MAX_LIGNES:
        rep["erreur"] = t("imph.err_trop_de_lignes").replace("{n}", str(MAX_LIGNES))
        return rep
    rep.update(reconnu=True, lignes=donnees)
    return rep


def _analyser_feuille(pid, fichier, nom, lignes, types, force=False):
    """La nature d'une feuille parmi `types`, sa ligne d'en-tête et ses colonnes.

    Deux natures à égalité (« Nom | Description » : un rôle ou un outil ?) :
    on garde la première dans `ORDRE`, et l'écran demande de trancher.
    ⚠️ Une liste de COLLABORATEURS déposée là où les comptes ne s'importent pas
    (la fenêtre de la carte) est écartée (`comptes`) au lieu d'être lue comme
    la nature demandée — les noms de famille deviendraient des rôles. Elle
    n'est évidemment pas écartée quand `users` est justement ce qu'on importe.
    Seul un tableau de tâches COMPLET (activité + tâche) passe outre, et
    l'utilisateur, s'il dit lui-même ce que contient la feuille (`force`).
    """
    notes = []
    for ty in types:
        r = _evaluer(ty, nom, lignes)
        if r:
            notes.append((r[0], ty, r))
    meilleur = max((sc for sc, _, _ in notes), default=None)
    ex_aequo = sorted((ty for sc, ty, _ in notes if sc == meilleur), key=ORDRE.index)
    taches_completes = bool(meilleur and meilleur[0] and "taches" in ex_aequo)
    if not force and "users" not in types and not taches_completes and _personnes(lignes):
        return _part(pid, fichier, nom, "comptes", lignes)
    if not notes:
        return _part(pid, fichier, nom, types[0] if len(types) == 1 else None, lignes)
    _, idx, cor, nc = next(r for sc, ty, r in notes if ty == ex_aequo[0])
    return _part(pid, fichier, nom, ex_aequo[0], lignes, idx, cor, nc,
                 ambigu=ex_aequo if len(ex_aequo) > 1 else None)


# ══════════════════════════════════════════════════════════════════════
#  L'IA désigne les colonnes, elle n'écrit rien
# ══════════════════════════════════════════════════════════════════════
def _appeler_ia(systeme, contenu):
    """Un appel JSON au fournisseur configuré ; None s'il n'y en a pas ou s'il
    ne répond pas. Isolé : les tests le remplacent."""
    from Code.routes.propose_common import ai_model, openai_client_or_none
    client, _err = openai_client_or_none()
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=ai_model(),
            messages=[{"role": "system", "content": systeme},
                      {"role": "user", "content": json.dumps(contenu, ensure_ascii=False)}],
            temperature=0, response_format={"type": "json_object"})
        return json.loads(resp.choices[0].message.content or "{}")
    except Exception:
        current_app.logger.exception("import : appel IA")
        return None


def _ia_disponible():
    from Code.prompts import get_prompt
    from Code.routes.propose_common import openai_client_or_none
    client, _err = openai_client_or_none()
    return client is not None and get_prompt("import.correspondance") is not None


def _organiser_ia(pid, fichier, nom, lignes, types):
    """La feuille relue avec les colonnes que l'IA désigne — ou None."""
    from Code.prompts import get_prompt
    systeme = get_prompt("import.correspondance")
    if systeme is None:
        return None
    echantillon = lignes[:20]
    contenu = {
        "langue_des_remarques": "français" if _lang() == "fr" else "English",
        "nom_de_la_feuille": nom,
        "schemas": {ty: [{"champ": c["cle"], "contenu": c["aide"], "obligatoire": c["requis"]}
                         for c in TYPES[ty]["champs"]] for ty in types},
        "lignes": [{"ligne": i, "cellules": {str(j): v[:80] for j, v in enumerate(l[:30]) if v}}
                   for i, l in enumerate(echantillon)],
    }
    brut = _appeler_ia(systeme, contenu)
    if not isinstance(brut, dict):
        return None

    remarque = str(brut.get("remarque") or "")[:300]
    ty = brut.get("type")
    if len(types) == 1 and ty is None and brut.get("colonnes"):
        ty = types[0]
    if ty not in types:
        return _part(pid, fichier, nom, types[0] if len(types) == 1 else None, lignes,
                     source="IA", remarque=remarque, confiance="low")

    largeur = max((len(l) for l in lignes[:60]), default=0)
    try:
        idx = int(brut.get("ligne_entete", 0))
    except (TypeError, ValueError):
        idx = 0
    idx = max(-1, min(idx, len(echantillon) - 1))
    cles = {c["cle"] for c in TYPES[ty]["champs"]}
    cor, prises = {}, set()
    for cle, col in (brut.get("colonnes") or {}).items():
        if isinstance(col, str) and col.isdigit():
            col = int(col)
        if cle in cles and isinstance(col, int) and 0 <= col < largeur and col not in prises:
            cor[cle] = col
            prises.add(col)
    nc = brut.get("nom_complet")
    nc = nc if (ty == "users" and isinstance(nc, int) and 0 <= nc < largeur
                and nc not in prises) else None
    ordre = brut.get("ordre_nom") if brut.get("ordre_nom") in ("prenom_nom", "nom_prenom") else None
    conf = brut.get("confiance") if brut.get("confiance") in ("high", "medium", "low") else "medium"
    return _part(pid, fichier, nom, ty, lignes, idx, cor, nc, ordre, source="IA",
                 remarque=remarque, confiance=conf)


# ══════════════════════════════════════════════════════════════════════
#  Qui importe quoi, et où
# ══════════════════════════════════════════════════════════════════════
def _moi():
    from Code.permissions import current_user
    return current_user()


def _cibles_possibles(moi):
    """Les cartos où ce compte écrit : c'est là, et seulement là, qu'il importe.

    ⚠️ `can_fill`, pas `can_edit` : une carto commune en premier remplissage
    s'importe par qui la remplit. Avec `can_edit`, cette liste était VIDE
    pour un champion — donc « un champion remplit l'entité avec un import
    Excel », le premier pas du découlement, était impossible. Les comptes,
    eux, ne suivent pas ce droit : `_peut` les arbitre à part.
    """
    from Code.carto_access import can_fill
    return [e for e in Entity.accessible(moi.id) if can_fill(e, moi)] if moi else []


def _cibles_demandees(moi, ids):
    """Les cartos demandées, restreintes à celles où ce compte écrit — un id
    venu du navigateur ne suffit jamais à écrire dans une carto."""
    permises = {e.id: e for e in _cibles_possibles(moi)}
    out = []
    for i in ids or []:
        try:
            e = permises.get(int(i))
        except (TypeError, ValueError):
            continue
        if e is not None and e not in out:
            out.append(e)
    return out


def _peut_importer(moi):
    return bool(moi) and bool(_cibles_possibles(moi))


def _peut(moi, type_):
    """Qui importe cette nature. ⚠️ Les comptes ne suivent pas les cartos :
    créer un collaborateur engage l'instance entière, c'est le droit de la
    page Comptes qui décide — et lui seul, même sans aucune carto."""
    from Code.permissions import can_create_accounts
    if moi is None:
        return False
    if type_ == "users":
        return bool(can_create_accounts(moi))
    return _peut_importer(moi)


def _lignes(type_, brutes):
    """Les lignes renvoyées par le navigateur, ramenées aux champs connus."""
    cles = [c["cle"] for c in TYPES[type_]["champs"]]
    out = []
    for b in (brutes or [])[:MAX_LIGNES]:
        if not isinstance(b, dict):
            continue
        d = {c: str(b.get(c) or "").strip()[:4000 if c in ("description", "mission") else 500]
             for c in cles}
        try:
            d["_i"] = int(b.get("_i", len(out)))
        except (TypeError, ValueError):
            d["_i"] = len(out)
        out.append(d)
    return out


# ══════════════════════════════════════════════════════════════════════
#  Vérifier : le statut de chaque ligne selon la portée
# ══════════════════════════════════════════════════════════════════════
def _statut(n_cibles, n_deja):
    if n_deja == 0:
        return "nouveau"
    return "present" if n_deja >= n_cibles else "partiel"


def _noms_existants(modele, entity_id):
    """Les noms déjà posés, sous leur forme normalisée — et pour un rôle, ses
    traductions : « Quality » EST le rôle « Qualité ».

    ⚠️ Un rôle ET un outil appartiennent à l'ENTREPRISE : `entity_id` n'est plus
    lu. Il reste dans la signature parce que les appelants le passent, et parce
    qu'une nature cadrée sur sa carto pourrait revenir ici.
    """
    noms = set()
    q = modele.query
    for x in q.all():
        noms.add(_norm(x.name))
        for attr in ("name_fr", "name_en"):
            if getattr(x, attr, None):
                noms.add(_norm(getattr(x, attr)))
    return noms


def _existants_par_carto(modele, cibles):
    """{id de carto: noms déjà posés}. Un rôle ET un outil sont communs à
    l'entreprise : toutes les cartos partagent le MÊME ensemble — créé pour
    l'une, il existe pour les autres.

    ⚠️ Conséquence sur l'écran, et elle est voulue : le statut « ajouté en
    partie » ne peut plus se produire pour ces deux natures (une ligne manque
    partout, ou nulle part). Il reste pour tout ce qui appartient à une carto.
    """
    commun = _noms_existants(modele, None)
    return {e.id: commun for e in cibles}


def _verifier_simple(type_, lignes, cibles):
    """Rôles et outils : un nom par ligne, créé là où il manque."""
    modele = Role if type_ == "roles" else Tool
    existants = _existants_par_carto(modele, cibles)
    vus, out = set(), []
    for l in lignes:
        nom = l.get("nom", "")
        r = dict(l)
        if not nom:
            r.update(statut="invalide", raison=t("imph.st_nom_vide"))
        elif _norm(nom) in vus:
            r.update(statut="invalide", raison=t("imph.st_doublon"))
        elif len(nom) > (100 if type_ == "roles" else 255):
            r.update(statut="invalide", raison=t("imph.st_trop_long"))
        else:
            deja = sum(1 for e in cibles if _norm(nom) in existants[e.id])
            r.update(statut=_statut(len(cibles), deja), n_deja=deja,
                     n_nouveau=len(cibles) - deja)
        vus.add(_norm(nom))
        out.append(r)
    return {"lignes": out}


def _index_roles(entity_id=None):
    """{nom normalisé: rôle} de l'entreprise, traductions comprises."""
    idx = {}
    for r in Role.query.all():
        for v in (r.name, r.name_fr, r.name_en):
            if v:
                idx.setdefault(_norm(v), r)
    return idx


def _statut_compte(brut):
    """(statut canonique, reconnu ?) — un libellé inconnu devient « user »."""
    from Code.permissions import (is_admin_status, is_champion_status, is_coordinator_status,
                                  norm_status)
    if not norm_status(brut):
        return "user", True
    if is_admin_status(brut):
        return "admin", True
    if is_coordinator_status(brut):
        return "coordinateur", True
    if is_champion_status(brut):
        return "champion", True
    return "user", _norm(brut) in UTILISATEUR


def _verifier_users(lignes, moi, cibles, options):
    from Code.permissions import niveau, niveau_status
    existants = {e.lower() for (e,) in db.session.query(User.email).all() if e}
    index = _index_roles()
    roles = {e.id: index for e in cibles}
    prevus = {_norm(x) for x in (options.get("roles_prevus") or [])}
    creer = bool(options.get("creer_roles"))
    mon_niveau = niveau(moi)
    vus, out = set(), []
    for l in lignes:
        r = {k: v for k, v in l.items() if k != "mot_de_passe"}
        mail = l.get("email", "").lower()
        prenom, nom = l.get("prenom", ""), l.get("nom", "")
        if not prenom and not nom:
            r.update(statut="invalide", raison=t("imph.st_nom_vide"))
        elif not EMAIL.match(mail):
            r.update(statut="invalide", raison=t("imph.st_email_invalide"))
        elif mail in vus:
            r.update(statut="invalide", raison=t("imph.st_doublon"))
        elif mail in existants:
            r.update(statut="present", raison=t("imph.st_compte_existe"))
        elif len(mail) > 200 or len(prenom) > 100 or len(nom) > 100:
            r.update(statut="invalide", raison=t("imph.st_trop_long"))
        else:
            statut, connu = _statut_compte(l.get("statut"))
            if niveau_status(statut) > mon_niveau:
                r.update(statut="invalide", raison=t("imph.st_statut_superieur"))
            else:
                avert, info = [], []
                if not connu:
                    avert.append(t("imph.st_statut_inconnu").replace("{x}", l.get("statut", "")))
                role = l.get("role", "")
                if role:
                    trouve = sum(1 for e in cibles if _norm(role) in roles[e.id])
                    if not cibles:
                        avert.append(t("imph.st_role_sans_carto"))
                    elif _norm(role) in prevus:
                        info.append(t("imph.st_role_prevu"))
                    elif trouve == 0 and creer:
                        info.append(t("imph.st_role_cree").replace("{x}", role))
                    elif trouve == 0:
                        avert.append(t("imph.st_role_inconnu").replace("{x}", role))
                mdp = l.get("mot_de_passe", "")
                if mdp and len(mdp) < MDP_MIN:
                    avert.append(t("imph.st_mdp_court"))
                elif not mdp:
                    info.append(t("imph.st_mdp_genere"))
                r.update(statut="nouveau", statut_compte=statut)
                if avert:
                    r["avertissement"] = " · ".join(avert)
                if info:
                    r["info"] = " · ".join(info)
        r["a_mot_de_passe"] = len(l.get("mot_de_passe", "")) >= MDP_MIN
        vus.add(mail)
        out.append(r)
    return {"lignes": out}


def _activites(cibles):
    """{nom normalisé: {"nom": …, "cartos": {entity_id: activité}}} — l'union
    des activités des cartos visées. Une tâche va dans chaque carto où son
    activité existe sous ce nom."""
    acts = {}
    for e in cibles:
        for a in Activities.query.filter_by(entity_id=e.id).order_by(Activities.name).all():
            if not a.name:
                continue
            acts.setdefault(_norm(a.name), {"nom": a.name, "cartos": {}})["cartos"][e.id] = a
    return acts


def _proches(nom, acts, n=3):
    """Les activités les plus proches d'un nom du fichier : [(score, clé)]."""
    cle = _norm(nom)
    notes = []
    for k in acts:
        s = SequenceMatcher(None, cle, k).ratio()
        if cle and (cle in k or k in cle):
            s = max(s, 0.88)
        notes.append((round(s, 2), k))
    notes.sort(key=lambda x: (-x[0], x[1]))
    return notes[:n]


def _groupes(lignes):
    """Les lignes regroupées par activité, dans l'ordre du fichier."""
    groupes, par_cle = [], {}
    for l in lignes:
        cle = _norm(l.get("activite"))
        g = par_cle.get(cle)
        if g is None:
            g = {"cle": cle, "activite_fichier": l.get("activite", ""), "garant": "",
                 "lignes": []}
            par_cle[cle] = g
            groupes.append(g)
        if not g["garant"] and l.get("garant"):
            g["garant"] = l["garant"]
        g["lignes"].append(l)
    return groupes


def _verifier_taches(lignes, cibles, choix):
    """Les tâches regroupées par activité du fichier, chaque groupe rattaché à
    une activité des cartos visées.

    Rattachement automatique seulement au nom près, ou à 90 % de ressemblance ;
    en dessous l'écran propose et l'utilisateur choisit. ⚠️ `choix` l'emporte
    toujours : une chaîne vide veut dire « ignorer ce groupe ».
    """
    acts = _activites(cibles)
    groupes = _groupes(lignes)
    choix = {_norm(k): v for k, v in (choix or {}).items()}
    rattachees = {}
    for g in groupes:
        proches = _proches(g["activite_fichier"], acts)
        g["possibles"] = [{"nom": acts[k]["nom"], "score": s} for s, k in proches]
        if not g["cle"]:
            g["mode"], g["choix"] = "sans_activite", None
        elif g["cle"] in choix:
            cle = _norm(choix[g["cle"]])
            g["mode"], g["choix"] = ("manuel", acts[cle]["nom"]) if cle in acts else ("ignore", None)
        elif g["cle"] in acts:
            g["mode"], g["choix"] = "exact", acts[g["cle"]]["nom"]
        elif proches and proches[0][0] >= 0.9:
            g["mode"], g["choix"] = "proche", acts[proches[0][1]]["nom"]
        else:
            g["mode"], g["choix"] = "a_rattacher", None
        if g["choix"]:
            rattachees[_norm(g["choix"])] = acts[_norm(g["choix"])]["cartos"]

    ids = [a.id for cartos in rattachees.values() for a in cartos.values()]
    deja = {}
    for tache in (Task.query.filter(Task.activity_id.in_(ids)).all() if ids else []):
        deja.setdefault(tache.activity_id, set()).add(_norm(tache.name))

    for g in groupes:
        cartos = rattachees.get(_norm(g["choix"])) if g["choix"] else None
        g["n_cartos"] = len(cartos or {})
        g["n_cibles"] = len(cibles)
        vues = set()
        for l in g["lignes"]:
            nom = _norm(l.get("tache"))
            if g["mode"] == "sans_activite":
                l.update(statut="invalide", raison=t("imph.st_sans_activite"))
            elif nom in vues:
                l.update(statut="invalide", raison=t("imph.st_doublon"))
            elif len(l.get("tache", "")) > 255:
                l.update(statut="invalide", raison=t("imph.st_trop_long"))
            elif g["mode"] == "ignore":
                l.update(statut="ignore")
            elif not cartos:
                l.update(statut="a_rattacher")
            else:
                n = sum(1 for a in cartos.values() if nom in deja.get(a.id, ()))
                l.update(statut=_statut(len(cartos), n), n_deja=n, n_nouveau=len(cartos) - n)
            vues.add(nom)
    return {"groupes": groupes, "lignes": [l for g in groupes for l in g["lignes"]],
            "activites": sorted((v["nom"] for v in acts.values()), key=lambda s: s.lower()),
            "apporte": _apporte(lignes),
            "activites_vides": _activites_sans_taches(acts)}


def _apporte(lignes):
    """Ce qu'une feuille de TÂCHES amène EN PLUS des tâches.

    ⚠️⚠️ Le rail de gauche liste les FEUILLES, pas les natures de données :
    un fichier à une seule feuille de tâches n'affiche donc qu'une carte, et
    on a lu « l'import ne récupère que les tâches » — alors qu'il en tire
    aussi les garants, les rôles de tâche, les outils et les compétences,
    qui sont des COLONNES de cette feuille. Ce n'était pas un défaut de
    lecture, c'était un écran qui ne disait pas ce qu'il allait écrire.
    ⚠️ On compte des valeurs DISTINCTES : « 185 outils » pour 185 lignes qui
    citent trois outils ne dirait rien de ce qui sera créé.
    ⚠️ Le découpage est celui de l'import (`_liste`) : deux découpages
    finiraient par annoncer autre chose que ce qui est écrit.
    """
    seuls, multi = {}, {}
    for cle in ("activite", "garant", "realisateur", "approbateur"):
        seuls[cle] = {_norm(l.get(cle)) for l in lignes if (l.get(cle) or "").strip()}
    for cle in ("outils", "competences"):
        multi[cle] = {_norm(x) for l in lignes for x in _liste(l.get(cle))}
    roles = seuls["garant"] | seuls["realisateur"] | seuls["approbateur"]
    return {"activites": len(seuls["activite"]), "garants": len(seuls["garant"]),
            "roles": len(roles), "outils": len(multi["outils"]),
            "competences": len(multi["competences"])}


def _activites_sans_taches(acts):
    """Les activités des cartos visées qui ne portent ENCORE aucune tâche.

    C'est l'entrée de l'autre sens de lecture : on part de l'activité vide et on
    lui attribue ce que le fichier apporte.

    ⚠️ « Vide » veut dire vide PARTOUT dans les cartos visées : une activité qui
    a déjà des tâches dans l'une d'elles n'est pas une activité à remplir, même
    si une autre carto la porte encore nue — on ne propose que ce qui est
    vraiment vierge.
    """
    ids = [a.id for v in acts.values() for a in v["cartos"].values()]
    pleines = set()
    if ids:
        pleines = {r[0] for r in db.session.query(Task.activity_id)
                   .filter(Task.activity_id.in_(ids)).distinct().all()}
    vides = [{"nom": v["nom"], "cartos": len(v["cartos"])}
             for v in acts.values()
             if not any(a.id in pleines for a in v["cartos"].values())]
    return sorted(vides, key=lambda x: x["nom"].lower())


def _totaux(lignes):
    tot = {"nouveau": 0, "partiel": 0, "present": 0, "invalide": 0, "a_rattacher": 0,
           "ignore": 0}
    for l in lignes:
        s = l.get("statut", "invalide")
        tot[s] = tot.get(s, 0) + 1
    return tot


# ══════════════════════════════════════════════════════════════════════
#  Importer
# ══════════════════════════════════════════════════════════════════════
def _importer_simple(type_, lignes, cibles):
    """Rôles et outils : créés dans chaque carto visée où ils manquent. Un rôle
    importé n'est pas une bande : `hors_carte`, sinon le prochain
    enregistrement de la carte l'effacerait."""
    from Code.role_i18n import on_role_name_saved
    verifiees = _verifier_simple(type_, lignes, cibles)["lignes"]
    modele = Role if type_ == "roles" else Tool
    existants = _existants_par_carto(modele, cibles)
    crees, par_carto = 0, {}
    ajouts = {e.id: [] for e in cibles}
    for l in verifiees:
        if l["statut"] not in ("nouveau", "partiel"):
            continue
        for e in cibles:
            if _norm(l["nom"]) in existants[e.id]:
                continue
            if type_ == "roles":
                from Code.roles_communs import role_par_nom
                obj = role_par_nom(l["nom"], entity_id=e.id, hors_carte=True)
                obj.mission_generale = obj.mission_generale or (l.get("mission") or None)
                on_role_name_saved(obj, l["nom"])
            else:
                # ⚠️ Un outil est commun : créé UNE fois, quelle que soit la
                # portée demandée. L'ancienne version en posait un exemplaire
                # par carto visée — c'est ce qui fabriquait les douze « SAP ».
                from Code.outils_communs import outil_par_nom
                obj = outil_par_nom(l["nom"], entity_id=e.id,
                                    description=l.get("description") or None)
            existants[e.id].add(_norm(l["nom"]))
            ajouts[e.id].append(l["nom"])
            crees += 1
            par_carto[e.name] = par_carto.get(e.name, 0) + 1
    db.session.flush()
    return {"crees": crees, "par_carto": par_carto, "ajouts": ajouts}


def _importer_users(lignes, moi, cibles, options):
    from Code.models.models import default_lang_for
    from Code.role_i18n import on_role_name_saved
    from Code.security import hash_password
    verifiees = _verifier_users(lignes, moi, cibles, options)["lignes"]
    creer = bool(options.get("creer_roles"))
    index = _index_roles()
    roles = {e.id: index for e in cibles}
    active = Entity.get_active_id()
    crees, attribues, roles_crees, identifiants = 0, 0, 0, []
    ajouts = {e.id: [] for e in cibles}
    # La vérification rend ses lignes dans l'ordre reçu : on les apparie par
    # POSITION, jamais par l'index `_i` venu du navigateur.
    for l, v in zip(lignes, verifiees):
        if v.get("statut") != "nouveau":
            continue
        mdp = l.get("mot_de_passe", "")
        genere = len(mdp) < MDP_MIN
        if genere:
            mdp = secrets.token_urlsafe(9)
        u = User(first_name=l.get("prenom", "")[:100], last_name=l.get("nom", "")[:100],
                 email=l["email"].lower(), password=hash_password(mdp),
                 status=v.get("statut_compte", "user"), lang=default_lang_for(l["email"]),
                 entity_id=active)
        db.session.add(u)
        db.session.flush()
        role = l.get("role", "")
        for e in (cibles if role else []):
            r = roles[e.id].get(_norm(role))
            if r is None and creer:
                from Code.roles_communs import role_par_nom
                r = role_par_nom(role[:100], entity_id=e.id, hors_carte=True)
                on_role_name_saved(r, role[:100])
                roles[e.id][_norm(role)] = r
                roles_crees += 1
            if r is not None and not UserRole.query.filter_by(
                    user_id=u.id, role_id=r.id).first():
                db.session.add(UserRole(user_id=u.id, role_id=r.id))
                attribues += 1
                # Le compte est de l'entreprise, le RÔLE est de la carto : c'est
                # cette attribution-là qui appartient à son historique.
                ajouts[e.id].append("%s — %s" % (u.email, r.name))
        crees += 1
        if genere:
            # ⚠️ Montré UNE fois, dans cette réponse, et jamais stocké en clair.
            identifiants.append({"prenom": u.first_name, "nom": u.last_name,
                                 "email": u.email, "mot_de_passe": mdp})
    db.session.flush()
    return {"crees": crees, "roles_attribues": attribues, "roles_crees": roles_crees,
            "identifiants": identifiants, "ajouts": ajouts}


def _liste(v):
    return [x.strip() for x in re.split(r"[,;\n]", v or "") if x.strip()]


def _natures(brut):
    """Le classement des compétences venu du navigateur, nettoyé : `{clé:
    'savoir' | 'savoir_faire'}`.

    ⚠️ C'est l'utilisateur qui a validé ce classement dans le compte rendu : on
    lui fait confiance sur le CHOIX, jamais sur la FORME. Une nature qu'on ne
    connaît pas est écartée, et la compétence redevient alors une `Competency`
    — exactement ce qui se passe sans clé IA.

    ⚠️ La clé se calcule par `cle_competence`, du côté qui écrit : deux
    normalisations finiraient par ne plus se reconnaître.
    """
    from Code.routes.import_full import cle_competence
    if not isinstance(brut, dict):
        return {}
    out = {}
    for libelle, nature in brut.items():
        if nature not in ("savoir", "savoir_faire"):
            continue
        cle = cle_competence(str(libelle)[:300])
        if cle:
            out[cle] = nature
        if len(out) >= MAX_COMPETENCES:
            break
    return out


def _importer_taches(lignes, cibles, choix, natures=None):
    """Chaque groupe rattaché passe par le pipeline d'import de l'application
    (`injecter_groupes`), carto par carto : mêmes get-or-create d'outils et de
    rôles, mêmes liens garant / réalisateur / approbateur, même déduplication.

    `natures` range la colonne « Skills / Knowledge » en savoirs et
    savoir-faire — ce que l'utilisateur a retenu du classement de l'IA. Ce
    qu'il n'a pas retenu reste une compétence."""
    from Code.routes.import_full import injecter_groupes
    verif = _verifier_taches(lignes, cibles, choix)
    acts = _activites(cibles)
    stats = {"tasks_created": 0, "tools_created": 0, "roles_created": 0,
             "competencies_created": 0, "savoirs_created": 0,
             "savoir_faires_created": 0, "activities_updated": 0}
    ajouts = {e.id: [] for e in cibles}
    for g in verif["groupes"]:
        if not g["choix"]:
            continue
        taches = [{"name": l["tache"], "tools": _liste(l.get("outils")),
                   "doer": l.get("realisateur", ""), "approver": l.get("approbateur", ""),
                   "skills": _liste(l.get("competences")), "commentary": l.get("description", "")}
                  for l in g["lignes"] if l.get("statut") in ("nouveau", "partiel")]
        if not taches:
            continue
        for eid, a in acts[_norm(g["choix"])]["cartos"].items():
            s = injecter_groupes([{"activity_id": a.id, "guarantor": g["garant"],
                                   "tasks": taches}], eid, natures)
            for k in stats:
                stats[k] += s.get(k, 0)
            ajouts.setdefault(eid, []).extend(
                "%s — %s" % (a.name, x["name"]) for x in taches)
    db.session.flush()
    return dict(stats, ajouts=ajouts)


def _tracer(part, res, cibles, moi, lot):
    """Une ligne d'historique par carto touchée — dans la MÊME transaction que
    l'import : une trace qui survivrait à un import annulé mentirait.

    ⚠️ `fichier` et `feuille` viennent du navigateur : tronqués, jamais
    interprétés. Ce sont des étiquettes, pas des chemins.
    """
    from Code.models.models import ImportRecord
    ajouts = res.get("ajouts") or {}
    for e in cibles:
        libelles = ajouts.get(e.id) or []
        if not libelles:
            continue
        db.session.add(ImportRecord(
            entity_id=e.id,
            user_id=getattr(moi, "id", None),
            lot=lot,
            nature=part["type"],
            fichier=(_txt(part.get("fichier")) or "")[:255] or None,
            feuille=(_txt(part.get("feuille")) or "")[:160] or None,
            ajoutes=len(libelles),
            detail=json.dumps(libelles[:400], ensure_ascii=False),
        ))


# ══════════════════════════════════════════════════════════════════════
#  Routes
# ══════════════════════════════════════════════════════════════════════
@import_hub_bp.route("/contexte", methods=["GET"])
def contexte():
    """Ce que la fenêtre doit savoir avant tout : ce qu'elle a le droit
    d'importer d'où elle est ouverte, les cartos où écrire, et si l'IA est là.

    ⚠️ `pour=comptes` (page Comptes) est le SEUL contexte qui propose les
    collaborateurs : sur la carte, la question ne se pose pas."""
    from Code.permissions import can_create_accounts
    moi = _moi()
    if moi is None:
        return jsonify({"error": "unauthorized"}), 401
    comptes_seuls = request.args.get("pour") == "comptes"
    active = Entity.get_active_id()
    cibles = _cibles_possibles(moi)
    offertes = ["users"] if comptes_seuls else list(CARTO) + ["multiple"]
    natures = {k: {"nom": t("imph.t_%s" % k), "desc": t("imph.d_%s" % k),
                   "portee": t("imph.p_%s" % k)} for k in offertes}
    for k in offertes:
        if k in TYPES:
            natures[k]["champs"] = [
                {"cle": c["cle"], "requis": c["requis"],
                 "label": t("imph.f_%s_%s" % (k, c["cle"]))} for c in TYPES[k]["champs"]]
    rep = {
        "natures": natures,
        "ordre": list(ORDRE),
        "pour": "comptes" if comptes_seuls else "carto",
        "cibles": [{"id": e.id, "name": e.name, "active": e.id == active,
                    "shared": bool(getattr(e, "is_shared", False))} for e in cibles],
        "active": next(({"id": e.id, "name": e.name} for e in cibles if e.id == active), None),
        "peut": bool(can_create_accounts(moi)) if comptes_seuls else bool(cibles),
        "ia": _ia_disponible(),
        "max_mo": MAX_OCTETS // (1024 * 1024),
        "max_lignes": MAX_LIGNES,
    }
    if not comptes_seuls:
        # Les comptes s'importent depuis la page Comptes, et seulement par qui
        # peut en créer : l'écran le dit, avec le lien quand il mène quelque part.
        # `import` est un mot réservé : il passe par le dictionnaire, sinon
        # `import_=1` donnerait « ?import_=1 », que la page ne lit pas.
        rep["comptes"] = {"url": url_for("gestion_compte.list_users", **{"import": 1}),
                          "peut": bool(can_create_accounts(moi))}
    return jsonify(rep), 200


@import_hub_bp.route("/modele/<type_>", methods=["GET"])
def modele(type_):
    """Un classeur prêt à remplir, avec les en-têtes que la lecture reconnaît.
    Pour l'import multiple : une feuille par nature."""
    if type_ not in TYPES and type_ != "multiple":
        return jsonify({"error": t("imph.err_type")}), 404
    lang = _lang()
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    couleurs = {"roles": "059669", "users": "E11D48", "taches": "7C3AED", "outils": "EA580C"}
    for ty in (CARTO if type_ == "multiple" else (type_,)):
        ws = wb.create_sheet(t("imph.t_%s" % ty, lang)[:31])
        champs = TYPES[ty]["champs"]
        ws.append([t("imph.f_%s_%s" % (ty, c["cle"]), lang) for c in champs])
        for cell, c in zip(ws[1], champs):
            cell.font = openpyxl.styles.Font(bold=True, color="FFFFFF", underline=(
                "single" if c["requis"] else None))
            cell.fill = openpyxl.styles.PatternFill("solid", fgColor=couleurs[ty])
        for i in range(1, len(champs) + 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 30
        ws.freeze_panes = "A2"
    tampon = io.BytesIO()
    wb.save(tampon)
    tampon.seek(0)
    return send_file(tampon, as_attachment=True,
                     download_name="%s-%s.xlsx" % (
                         t("imph.modele_fichier", lang),
                         _norm(t("imph.t_%s" % type_, lang)).replace(" ", "-")),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _types_voulus(type_, comme):
    if comme in TYPES:
        return [comme]
    # ⚠️ Un import multiple ne prend JAMAIS les comptes : ils ne s'importent
    # que depuis la page Comptes, une feuille à la fois, à son propre droit.
    return list(CARTO) if type_ == "multiple" else [type_]


def _type_valide(type_):
    return type_ in TYPES or type_ == "multiple"


@import_hub_bp.route("/lire", methods=["POST"])
def lire():
    """Lit le ou les fichiers déposés : une « part » par feuille à importer."""
    moi = _moi()
    type_ = request.form.get("type", "")
    if not _type_valide(type_):
        return jsonify({"error": t("imph.err_type")}), 404
    if not _peut(moi, type_):
        return jsonify({"error": t("imph.err_droits")}), 403
    fichiers = request.files.getlist("fichiers")[:MAX_FICHIERS if type_ == "multiple" else 1]
    if not fichiers:
        return jsonify({"error": t("imph.err_vide")}), 400
    feuille_voulue = request.form.get("feuille")
    comme = request.form.get("comme")
    types = _types_voulus(type_, comme)
    # Quand l'utilisateur dit lui-même ce que contient la feuille, on le croit :
    # c'est la seule façon de passer outre un repérage de collaborateurs erroné.
    force = comme in TYPES

    parts, erreurs = [], []
    for i, f in enumerate(fichiers):
        try:
            feuilles = _lire_feuilles(f)
        except FichierIllisible as e:
            erreurs.append({"fichier": f.filename, "erreur": str(e)})
            continue
        feuilles = [(n, l) for n, l in feuilles if l and (not feuille_voulue or n == feuille_voulue)]
        if not feuilles:
            erreurs.append({"fichier": f.filename, "erreur": t("imph.err_vide")})
            continue
        lues = [_analyser_feuille("%d:%s" % (i, n), f.filename, n, l, types, force)
                for n, l in feuilles]
        for p in lues:
            p["n_feuilles"] = len(feuilles)
        if type_ == "multiple":
            parts.extend(lues)
        else:
            # Une seule nature attendue : la feuille qui la porte le mieux.
            parts.append(max(lues, key=lambda p: (p["reconnu"], len(p["lignes"]),
                                                  len(p["correspondance"]))))
    return jsonify({"parts": parts, "erreurs": erreurs}), 200


@import_hub_bp.route("/organiser", methods=["POST"])
def organiser():
    """Une feuille que la lecture n'a pas reconnue, relue avec les colonnes que
    l'IA désigne. Le fichier est renvoyé : rien n'est gardé côté serveur.
    Rien n'est appliqué non plus : l'écran montre cette lecture et attend
    qu'on l'accepte."""
    moi = _moi()
    type_ = request.form.get("type", "")
    if not _type_valide(type_):
        return jsonify({"error": t("imph.err_type")}), 404
    if not _peut(moi, type_):
        return jsonify({"error": t("imph.err_droits")}), 403
    f = request.files.get("fichier")
    if f is None:
        return jsonify({"error": t("imph.err_vide")}), 400
    try:
        feuilles = [(n, l) for n, l in _lire_feuilles(f) if l]
    except FichierIllisible as e:
        return jsonify({"error": str(e)}), 400
    voulue = request.form.get("feuille")
    feuille = next(((n, l) for n, l in feuilles if n == voulue), None) or (
        max(feuilles, key=lambda x: len(x[1])) if feuilles else None)
    if feuille is None:
        return jsonify({"error": t("imph.err_vide")}), 400
    nom, lignes = feuille
    part = _organiser_ia(request.form.get("id") or "0:" + nom, f.filename, nom, lignes,
                         _types_voulus(type_, request.form.get("comme")))
    if part is None:
        return jsonify({"error": t("imph.err_ia")}), 503
    part["n_feuilles"] = len(feuilles)
    return jsonify({"part": part}), 200


@import_hub_bp.route("/verifier", methods=["POST"])
def verifier():
    """Le statut de chaque ligne contre la base, pour la portée choisie. N'écrit rien."""
    moi = _moi()
    p = request.get_json(silent=True) or {}
    type_ = p.get("type")
    if type_ not in TYPES:
        return jsonify({"error": t("imph.err_type")}), 404
    if not _peut(moi, type_):
        return jsonify({"error": t("imph.err_droits")}), 403
    cibles = _cibles_demandees(moi, p.get("cibles"))
    # Un compte vaut pour toute l'instance : il s'importe même sans carto (les
    # cartos choisies ne servent qu'à lui attribuer son rôle).
    if type_ != "users" and not cibles:
        return jsonify({"error": t("imph.err_aucune_cible")}), 400
    lignes = _lignes(type_, p.get("lignes"))
    if type_ == "users":
        res = _verifier_users(lignes, moi, cibles, p.get("options") or {})
    else:
        res = (_verifier_taches(lignes, cibles, p.get("choix") or {}) if type_ == "taches"
               else _verifier_simple(type_, lignes, cibles))
    res["totaux"] = _totaux(res["lignes"])
    res["cibles"] = [e.id for e in cibles]
    return jsonify(res), 200


@import_hub_bp.route("/rapprocher", methods=["POST"])
def rapprocher():
    """L'IA propose, pour les activités du fichier restées sans correspondance,
    l'activité des cartos visées qui leur ressemble par le SENS (« Identify
    Part » ↔ « Développer la solution technique »). Rien n'est appliqué :
    l'écran en fait un compte rendu, l'utilisateur garde ce qu'il veut."""
    from Code.prompts import get_prompt
    moi = _moi()
    if not _peut(moi, "taches"):
        return jsonify({"error": t("imph.err_droits")}), 403
    p = request.get_json(silent=True) or {}
    cibles = _cibles_demandees(moi, p.get("cibles"))
    noms = [str(n)[:300] for n in (p.get("noms") or [])[:80] if str(n).strip()]
    if not cibles or not noms:
        return jsonify({"propositions": {}}), 200
    acts = sorted({v["nom"] for v in _activites(cibles).values()}, key=str.lower)
    systeme = get_prompt("import.enrich")
    # La justification s'affiche telle quelle dans le compte rendu : elle doit
    # être écrite dans la langue de celui qui le lit.
    brut = _appeler_ia(systeme, {
        "unmatched": [{"activity_name_excel": n} for n in noms],
        "db_activities": [{"id": i, "name": n} for i, n in enumerate(acts)],
        "langue_des_remarques": "français" if _lang() == "fr" else "English",
    }) if systeme else None
    if brut is None:
        return jsonify({"error": t("imph.err_ia")}), 503
    propositions = {}
    for r in brut.get("resolved") or []:
        try:
            nom_act = acts[int(r.get("activity_id"))]
        except (TypeError, ValueError, IndexError):
            continue
        if r.get("activity_name_excel") in noms:
            conf = r.get("confidence")
            propositions[r["activity_name_excel"]] = {
                "activite": nom_act,
                "confiance": conf if conf in ("high", "medium", "low") else "medium",
                "raison": str(r.get("match_reason") or "")[:200],
            }
    return jsonify({"propositions": propositions}), 200


@import_hub_bp.route("/classer", methods=["POST"])
def classer():
    """L'IA dit, pour chaque libellé de la colonne « Skills / Knowledge », s'il
    est un SAVOIR (une connaissance) ou un SAVOIR-FAIRE (une pratique). Rien
    n'est appliqué : l'écran en fait un compte rendu, l'utilisateur garde ce
    qu'il veut.

    ⚠️ Cette route ne lit ni n'écrit la base : elle classe des libellés. C'est
    pour cela qu'elle ne demande aucune carto — contrairement à `rapprocher`,
    qui a besoin des activités des cartos visées.

    ⚠️ Les libellés partent TELS QUELS et reviennent tels quels : ils seront
    ENREGISTRÉS (`Savoir.description`), et ce modèle n'a aucune colonne par
    langue pour rattraper une traduction. Le prompt le dit en toutes lettres.
    """
    from Code.prompts import get_prompt
    moi = _moi()
    if not _peut(moi, "taches"):
        return jsonify({"error": t("imph.err_droits")}), 403
    p = request.get_json(silent=True) or {}
    vus, libelles = set(), []
    for c in (p.get("competences") or [])[:MAX_COMPETENCES * 2]:
        c = str(c)[:300].strip()
        if c and c.lower() not in vus:
            vus.add(c.lower())
            libelles.append(c)
        if len(libelles) >= MAX_COMPETENCES:
            break
    if not libelles:
        return jsonify({"propositions": {}}), 200
    systeme = get_prompt("import.classer.%s" % _lang())
    # La justification s'affiche telle quelle dans le compte rendu : elle doit
    # être écrite dans la langue de celui qui le lit.
    brut = _appeler_ia(systeme, {
        "libelles": libelles,
        "langue_des_remarques": "français" if _lang() == "fr" else "English",
    }) if systeme else None
    if brut is None:
        return jsonify({"error": t("imph.err_ia")}), 503
    attendus = {c.lower(): c for c in libelles}
    propositions = {}
    for r in (brut.get("classement") or []):
        if not isinstance(r, dict):
            continue
        nature = r.get("nature")
        libelle = attendus.get(str(r.get("libelle") or "").strip().lower())
        if libelle is None or nature not in ("savoir", "savoir_faire"):
            continue
        conf = r.get("confiance")
        propositions[libelle] = {
            "nature": nature,
            "confiance": conf if conf in ("high", "medium", "low") else "medium",
            "raison": str(r.get("raison") or "")[:200],
        }
    return jsonify({"propositions": propositions}), 200


@import_hub_bp.route("/importer", methods=["POST"])
def importer():
    """Écrit ce que l'utilisateur a gardé, en UNE transaction : un import
    multiple réussit entièrement ou ne laisse rien derrière lui.

    Chaque part est revérifiée ici — le statut venu du navigateur n'est jamais
    cru — et les natures passent dans l'ordre `ORDRE`.
    """
    moi = _moi()
    p = request.get_json(silent=True) or {}
    parts = p.get("parts") if isinstance(p.get("parts"), list) else [p]
    parts = [x for x in parts if isinstance(x, dict)]
    if not parts or any(x.get("type") not in TYPES for x in parts):
        return jsonify({"error": t("imph.err_type")}), 400
    if any(not _peut(moi, x["type"]) for x in parts):
        return jsonify({"error": t("imph.err_droits")}), 403
    cibles = _cibles_demandees(moi, p.get("cibles"))
    if any(x["type"] != "users" for x in parts) and not cibles:
        return jsonify({"error": t("imph.err_aucune_cible")}), 400
    options = p.get("options") or {}
    lot = uuid.uuid4().hex[:12]

    resultats = []
    try:
        for x in sorted(parts, key=lambda x: ORDRE.index(x["type"])):
            lignes = _lignes(x["type"], x.get("lignes"))
            if x["type"] == "taches":
                res = _importer_taches(lignes, cibles, x.get("choix") or {},
                                       _natures(x.get("natures")))
            elif x["type"] == "users":
                res = _importer_users(lignes, moi, cibles, options)
            else:
                res = _importer_simple(x["type"], lignes, cibles)
            _tracer(x, res, cibles, moi, lot)
            resultats.append(dict(type=x["type"], id=x.get("id"),
                                  **{k: v for k, v in res.items() if k != "ajouts"}))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("import")
        return jsonify({"error": t("imph.err_import")}), 500
    return jsonify({"ok": True, "resultats": resultats,
                    "cibles": [{"id": e.id, "name": e.name} for e in cibles]}), 200


@import_hub_bp.route("/historique", methods=["GET"])
def historique():
    """Ce qui a été importé, du plus récent au plus ancien.

    Deux vues : `?portee=tout` balaie TOUTES les cartos que le compte peut
    ouvrir, `?entity_id=` n'en regarde qu'une. La première répond à « d'où vient
    ceci ? » quand on ne sait pas encore dans quelle carto chercher — et un
    dépôt qui visait trois cartos ne se lisait qu'en les ouvrant une à une.

    ⚠️ Lisible par qui peut OUVRIR la carto, pas seulement par qui l'a importée :
    la question se pose d'abord à celui qui trouve la tâche, pas à celui qui l'a
    mise là. La vue d'ensemble a donc EXACTEMENT la même portée, carto par
    carto : elle ne montre rien qu'on ne puisse déjà aller lire.
    """
    from Code.carto_access import readable_entity
    from Code.models.models import ImportRecord
    moi = _moi()
    if moi is None:
        return jsonify({"error": t("imph.err_droits")}), 403

    lisibles = Entity.accessible(moi.id) or []
    tout = (request.args.get("portee") == "tout")
    if tout:
        visees = lisibles
    else:
        entity_id = request.args.get("entity_id", type=int) or Entity.get_active_id()
        entity = readable_entity(entity_id) if entity_id else None
        if entity is None:
            return jsonify({"error": t("imph.err_aucune_cible")}), 404
        visees = [entity]
    noms_vises = {e.id: e.name for e in visees}

    lignes = []
    if noms_vises:
        lignes = (ImportRecord.query
                  .filter(ImportRecord.entity_id.in_(list(noms_vises)))
                  .order_by(ImportRecord.created_at.desc(), ImportRecord.id.desc())
                  .limit(200).all())
    qui = {}
    if lignes:
        ids = {l.user_id for l in lignes if l.user_id}
        if ids:
            qui = {u.id: (("%s %s" % (u.first_name or "", u.last_name or "")).strip()
                          or u.email)
                   for u in User.query.filter(User.id.in_(ids)).all()}

    # Les cartos qui ont reçu le MÊME dépôt : c'est ce qui explique qu'une tâche
    # se retrouve ailleurs, et on ne peut pas le deviner ligne par ligne.
    # ⚠️ Inutile en vue d'ensemble : les deux lignes y sont côte à côte, et le
    # redire sur chacune ne ferait que répéter ce qu'on voit.
    ailleurs, noms = {}, {}
    lots = {l.lot for l in lignes if l.lot} if not tout else set()
    if lots:
        vise = next(iter(noms_vises))
        for r in (ImportRecord.query
                  .filter(ImportRecord.lot.in_(lots),
                          ImportRecord.entity_id != vise).all()):
            ailleurs.setdefault(r.lot, set()).add(r.entity_id)
        noms = {e.id: e.name for e in Entity.query.filter(
            Entity.id.in_({i for s in ailleurs.values() for i in s})).all()}

    out = []
    for l in lignes:
        try:
            detail = json.loads(l.detail or "[]")
        except ValueError:
            detail = []
        out.append({
            "id": l.id,
            "entity_id": l.entity_id,
            "carto": noms_vises.get(l.entity_id),
            "nature": l.nature,
            "fichier": l.fichier,
            "feuille": l.feuille,
            "ajoutes": l.ajoutes or 0,
            "detail": detail if isinstance(detail, list) else [],
            "quand": l.created_at.isoformat() if l.created_at else None,
            "qui": qui.get(l.user_id),
            "aussi": sorted(noms.get(i, "") for i in ailleurs.get(l.lot, ()) if noms.get(i)),
        })
    # `cartos` sert au sélecteur : tout ce qui se voit en vue d'ensemble doit
    # pouvoir s'ouvrir seul, sinon le sélecteur et la liste se contredisent.
    return jsonify({"tout": tout,
                    "entity": None if tout else {"id": visees[0].id, "name": visees[0].name},
                    "cartos": [{"id": e.id, "name": e.name} for e in lisibles],
                    "lignes": out}), 200
