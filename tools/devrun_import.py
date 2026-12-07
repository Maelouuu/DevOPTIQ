"""Instance jetable pour mettre au point la fenêtre « Importer des données ».

    python tools/devrun_import.py      → http://127.0.0.1:8126/devrun/admin

Deux cartos (la carte RFQ FluidClip et sa copie « site Inde ») à un
administrateur, une troisième à un coordinateur — de quoi éprouver la PORTÉE.
Et des fichiers d'exemple, servis sous /devrun/fichier/<nom>, qui couvrent les
cas que l'écran doit savoir montrer : un fichier propre, des fichiers aux
colonnes inconnues qu'il faut faire lire par l'IA (`moyens.xlsx`,
`taches_blocs.xlsx`), le tableau de tâches du client avec ses cellules
fusionnées, des listes de COLLABORATEURS (`export_sirh.xlsx`,
`utilisateurs.csv` — écartées vers la page Comptes), un classeur à plusieurs
feuilles dont une ambiguë et une illisible.

⚠️ L'IA est SIMULÉE (heuristiques sur les en-têtes et le contenu) : sans clé,
les écrans « organiser » et « rapprocher » ne s'afficheraient jamais. La
simulation vit ICI, jamais dans l'application.

Outil de mise au point AFDEC : `tools/` est exclu de l'image (.dockerignore).
"""
import io
import json
import os
import re
import sys
import tempfile
from difflib import SequenceMatcher

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PORT = int(os.environ.get("PORT", "8126"))
CARTO = "tools/provisioning/carto/map_rfq_fluidclip.json"

db_fd, db_path = tempfile.mkstemp(suffix=".db")
os.close(db_fd)
DOSSIER = tempfile.mkdtemp(prefix="imports-")

from Code.app import create_app                      # noqa: E402
from Code.extensions import db                       # noqa: E402

app = create_app(test_config={
    "TESTING": False,
    "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
    "SECRET_KEY": "dev-import",
    "WTF_CSRF_ENABLED": False,
    "MAIL_SUPPRESS_SEND": True,
    "TEMPLATES_AUTO_RELOAD": True,
    "SEND_FILE_MAX_AGE_DEFAULT": 0,
})
app.jinja_env.auto_reload = True


# ── Fichiers d'exemple ───────────────────────────────────────────────────
def _classeur(nom, *feuilles):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for titre, lignes in feuilles:
        ws = wb.create_sheet(titre)
        for l in lignes:
            ws.append(l)
    wb.save(os.path.join(DOSSIER, nom))


ROLES = [["Nom du rôle", "Mission"],
         ["Acheteur", "Négocier et passer les commandes fournisseurs"],
         ["Customer", "Le client, tel qu'il figure déjà sur la carte"],
         ["Responsable qualité fournisseur", "Garantir la conformité des pièces achetées"],
         ["Chef de projet", "Piloter le projet de la RFQ au démarrage série"],
         [None, "Une ligne sans nom"],
         ["acheteur", "Doublon de la première ligne"]]

TACHES = [["Semi Finish", "Task", "Tools", "Guarantor", "Doer", "Approver", "Skills"],
          ["Clarify RFQ Requirements", "Read the customer specification", "Teamcenter",
           "Sales & customer Relationship", "Sales engineer", "Sales manager",
           "No Special skills required"],
          [None, "List open technical questions", "Excel; -", None, "Sales engineer", None,
           "Technical reading"],
          ["Cost estimation", "Collect child-part prices", "SAP", "Administrative & Financial Management",
           "Cost engineer", "Finance manager", "Costing"],
          [None, "Build the cost breakdown", "SAP; Excel", None, "Cost engineer", None, "Costing"],
          ["Negociation", "Prepare the negotiation file", "Excel", "Negotiation & supplier Relations",
           "Buyer", None, "Negotiation"],
          ["Identify Part", "Identify the part family", "Teamcenter", "Product Design & Engineering",
           "Design engineer", "Engineering manager", "Product knowledge"],
          [None, "Check similar existing parts", "Teamcenter", None, "Design engineer", None, None],
          ["Plan the coffee break", "Order croissants", None, None, None, None, None]]

OUTILS = [["Outil", "Usage"], ["SAP", "ERP — achats et coûts"], ["Teamcenter", "PLM"],
          ["Excel", "Tableur"], ["CATIA", "CAO 3D"]]

COLLABS = [["Prénom", "Nom", "E-mail", "Statut", "Rôle"],
           ["Jean", "Dupont", "jean.dupont@exemple.fr", "Utilisateur", "Customer"],
           ["Léa", "Martin", "lea.martin@exemple.fr", "Champion", "Chef de projet"],
           ["Priya", "Bhivare", "priya.bhivare@exemple.in", "Coordinateur", ""],
           ["Déjà", "Là", "deja@test.local", "", ""]]

# ⚠️ La FORME du vrai fichier du pilote : dix colonnes, l'activité / le garant
# / le département écrits sur la seule première ligne de leur bloc, le doer
# presque partout et l'approbateur rarement, et une colonne
# « Skills/ Knowleged » (la faute de frappe est dans le fichier) qui mélange
# des CONNAISSANCES et des PRATIQUES. Sans un fichier de cette forme, le
# classement ne se voit sur aucun écran.
PILOTE = [
    ["ID", "Department", "Activity", "Guarantor", "Task", "Tool", "Doer",
     "Approver", "Skills/ Knowleged", "MISC"],
    ["1", "Sales", "Clarify RFQ Requirements", "Sales & customer Relationship",
     "Read the customer specification", "Teamcenter, Outlook", "Sales engineer",
     "Sales manager",
     "Knowledge of specifications, Customer Communication Skills, Documentation",
     "revu en CFT"],
    [None, None, None, None, "List open technical questions", "Excel",
     "Sales engineer", None,
     "Technical reading, Analytical Thinking, Standards Knowledge", None],
    ["2", "Finance", "Cost estimation", "Administrative & Financial Management",
     "Collect child-part prices", "SAP", "Cost engineer", "Finance manager",
     "Costing, SAP Process Knowledge, Supplier Price Analysis", None],
    [None, None, None, None, "Build the cost breakdown", "SAP, Excel",
     "Cost engineer", None,
     "Cost Breakdown Structuring, Excel Proficiency, Communication", None],
    ["3", "Purchasing", "Negociation", "Negotiation & supplier Relations",
     "Prepare the negotiation file", "Excel", "Buyer", "Purchasing manager",
     "Negotiation, Contract Law Knowledge, Stakeholder Management",
     "trame groupe"],
    ["4", "PDE", "Identify Part", "Product Design & Engineering",
     "Identify the part family", "Teamcenter", "Design engineer",
     "Engineering manager",
     "Product knowledge, CAD Proficiency, GD&T Understanding", None],
    [None, None, None, None, "Check similar existing parts", "Teamcenter",
     "Design engineer", None, "No Special skills required", None],
]

_classeur("roles.xlsx", ("Postes", ROLES))
_classeur("pilote_task_list.xlsx", ("Sheet1", PILOTE))

# ⚠️⚠️ LE VOLUME RÉEL, et il décide. Le fichier du pilote porte 41 activités
# et 185 lignes, aux noms anglais qui passent sur deux lignes et avec quatre
# pastilles par ligne — là où `PILOTE` ci-dessus en a QUATRE et SEPT. Une
# maquette jugée sur le petit échantillon a été retenue puis refusée à
# l'écran : « visuellement c'est très chargé, tu le vois bien avec le
# screen ». Tout écran de cette fenêtre se regarde donc aussi sur ce
# fichier-là.
_DEPTS = ["Sales", "Finance", "Purchasing", "PDE", "Quality", "Logistics",
          "Manufacturing", "Industrialization", "HR", "IT"]
_ACTS = [
    "Clarify RFQ Requirements and Technical Scope",
    "Collect and Consolidate Child-Part Cost Estimates",
    "Negotiate Supplier Framework Agreements",
    "Identify Part Family and Existing Similar Parts",
    "Develop Preliminary Technical Solution",
    "Run Design Review with Cross-Functional Team",
    "Validate Dimensional Capability on First Articles",
    "Qualify the Injection Mould and Tooling Set",
    "Release the Industrialization Plan to Operations",
    "Define Packaging and Logistics Flow with Customer",
    "Issue the Advanced Product Quality Planning File",
    "Perform Supplier Audit and Capability Assessment",
    "Build the Manufacturing Process Flow Diagram",
    "Carry Out the Process Failure Mode Analysis",
    "Establish the Control Plan and Inspection Frequencies",
    "Set Up the Measurement System Analysis",
    "Launch the Production Part Approval Submission",
    "Monitor Scrap and First-Pass Yield at Ramp-Up",
    "Handle Customer Change Requests and Deviations",
    "Close Out the Project and Transfer to Serial Life",
]
_TACHES = [
    "Read the customer specification in full",
    "List the open technical questions for the customer",
    "Collect the child-part prices from the suppliers",
    "Build the cost breakdown structure",
    "Prepare the negotiation file and the target price",
    "Check the similar existing parts in the PLM",
    "Draft the preliminary drawing and tolerance scheme",
    "Book the review slot and circulate the agenda",
    "Record the review minutes and the action list",
]
_OUTILS = ["Teamcenter", "SAP", "Excel", "Outlook", "Minitab", "Teams",
           "Zeiss CMM", "Moldflow", "Catia V5", "Power BI"]
_COMPS = [
    "Knowledge of Customer Specifications", "Customer Communication Skills",
    "Technical Documentation Writing", "Analytical Thinking",
    "Standards and Norms Knowledge", "Costing and Cost Breakdown",
    "SAP Process Knowledge", "Supplier Price Analysis", "Negotiation",
    "Contract Law Knowledge", "Stakeholder Management", "CAD Proficiency",
    "GD&T Understanding", "Statistical Process Control",
    "Measurement Systems Analysis", "Risk and Change Awareness",
    "Project Planning", "Problem Solving Methodology",
]
_LOURD = [PILOTE[0]]
for _i, _a in enumerate(_ACTS):
    for _j in range(4 + _i % 6):           # de 4 à 9 tâches par activité
        _t = _TACHES[(_i * 3 + _j) % len(_TACHES)]
        _o = ", ".join(_OUTILS[(_i + _j) % 10:(_i + _j) % 10 + 2]) or "Excel"
        _c = ", ".join(_COMPS[(_i * 2 + _j) % 16:(_i * 2 + _j) % 16 + 3])
        _LOURD.append([
            str(_i + 1) if _j == 0 else None,
            _DEPTS[_i % 10] if _j == 0 else None,
            _a if _j == 0 else None,
            ("%s Management" % _DEPTS[_i % 10]) if _j == 0 else None,
            _t, _o,
            "%s engineer" % _DEPTS[_i % 10].lower(),
            ("%s manager" % _DEPTS[_i % 10].lower()) if _j == 0 else None,
            _c, "revu en CFT" if _j == 1 else None,
        ])
_classeur("pilote_lourd.xlsx", ("Task List", _LOURD))
_classeur("taches_rfq_client.xlsx", ("RFQ tasks", TACHES))
_classeur("outils.xlsx", ("Outils", OUTILS))
_classeur("export_sirh.xlsx", ("Export", [
    ["Export SIRH — 15/09/2026"], [None],
    ["Collaborateur", "Adresse", "Fonction", "Site"],
    ["DUPONT Jean", "jean.dupont@exemple.fr", "Chef de projet", "Lyon"],
    ["MARTIN Léa", "lea.martin@exemple.fr", "Acheteuse", "Lyon"],
    ["BHIVARE Priya", "priya.bhivare@exemple.in", "Sales engineer", "Pune"],
    ["DURAND Paul", "paul.durand@exemple", "Buyer", "Pune"],
    ["LÀ Déjà", "deja@test.local", "", ""]]))
_classeur("moyens.xlsx", ("Inventaire", [
    ["Inventaire des moyens — atelier 2"], [None],
    ["Moyen", "Commentaire", "Atelier"],
    ["Presse 250 t", "Presse à injecter", "A2"], ["Moule M12", "Moule 4 empreintes", "A2"],
    ["Teamcenter", "PLM", "—"]]))
_classeur("taches_blocs.xlsx", ("Feuil1", [
    ["Bloc", "Ce qu'on fait", "Avec quoi", "Qui fait"],
    ["Clarify RFQ Requirements", "Lister les exigences", "Excel", "Sales engineer"],
    [None, "Valider avec le client", "Teams", "Sales manager"],
    ["Cost estimation", "Chiffrer les pièces", "SAP", "Cost engineer"]]))
_classeur("classeur_complet.xlsx",
          ("Rôles", ROLES[:5]), ("Collaborateurs", COLLABS), ("Outils", OUTILS),
          ("Tâches", TACHES[:6]),
          ("Feuil5", [["Nom", "Description"], ["Presse 250 t", "Presse à injecter"],
                      ["Moule M12", "Moule 4 empreintes"]]),
          ("Notes", [["Ce classeur regroupe les données du pilote."],
                     ["Contact : service RH"]]))
with open(os.path.join(DOSSIER, "utilisateurs.csv"), "w", encoding="cp1252", newline="") as f:
    for l in [["Prénom", "Nom", "E-mail", "Statut", "Rôle"],
              ["Jean", "Dupont", "jean.dupont@exemple.fr", "Utilisateur", "Customer"],
              ["Léa", "Martin", "lea.martin@exemple.fr", "Champion", "Chef de projet"],
              ["Priya", "Bhivare", "priya.bhivare@exemple.in", "Administrateur", ""],
              ["Tom", "Stage", "tom@exemple.fr", "Stagiaire", "Magasinier"],
              ["Sans", "Mail", "pas-un-mail", "", ""]]:
        f.write(";".join(l) + "\r\n")


# ── Base ─────────────────────────────────────────────────────────────────
with app.app_context():
    from Code.models.models import Entity, Tool, User
    from Code.routes.cartography_editor import _sync_carto_to_db
    from Code.security import hash_password

    db.drop_all()
    db.create_all()
    payload = json.load(open(CARTO, encoding="utf-8"))
    diagram = payload.get("diagram") if payload.get("format") == "optiqcarto/entity" else payload

    admin = User(first_name="Maël", last_name="Girardin", email="admin@test.local",
                 password=hash_password("Test1234!"), status="administrateur", lang="fr")
    coord = User(first_name="Camille", last_name="Fontaine", email="coord@test.local",
                 password=hash_password("Test1234!"), status="coordinateur", lang="fr")
    simple = User(first_name="Noé", last_name="Berthier", email="user@test.local",
                  password=hash_password("Test1234!"), status="user", lang="fr")
    deja = User(first_name="Déjà", last_name="Là", email="deja@test.local",
                password=hash_password("Test1234!"), status="user", lang="fr")
    db.session.add_all([admin, coord, simple, deja])
    db.session.commit()

    cartos = []
    for nom, proprio in (("RFQ FluidClip", admin), ("RFQ FluidClip — site Inde", admin),
                         ("Carto de Camille", coord)):
        e = Entity(name=nom, owner_id=proprio.id,
                   optiqcarto_data=json.dumps(diagram, ensure_ascii=False))
        db.session.add(e)
        db.session.commit()
        _sync_carto_to_db(e, diagram)
        cartos.append(e)
    db.session.add(Tool(name="SAP", entity_id=cartos[0].id, description="ERP"))
    db.session.commit()
    print(f"[devrun] base     : {db_path}")
    print(f"[devrun] fichiers : {DOSSIER}")
    for n in sorted(os.listdir(DOSSIER)):
        print(f"[devrun]   /devrun/fichier/{n}")
    print(f"[devrun] http://127.0.0.1:{PORT}/devrun/admin")


# ── IA simulée ───────────────────────────────────────────────────────────
from Code.routes import import_hub   # noqa: E402

_MOTS = {
    "activite": ("process", "activite", "semi", "bloc"),
    "tache": ("etape", "action", "task", "fait"),
    "outils": ("avec quoi", "moyens", "outil"),
    "realisateur": ("qui fait", "realise"),
    "garant": ("garant", "pilote"),
    "nom": ("nom", "name", "outil", "libelle", "moyen", "intitule"),
    "mission": ("mission", "descriptif"),
    "description": ("description", "usage", "detail", "commentaire"),
    # Collaborateurs : les titres d'un export RH, qui ne sont jamais ceux
    # qu'on attend.
    "prenom": ("prenom", "first"),
    "email": ("adresse", "contact", "mail", "courriel"),
    "role": ("fonction", "poste", "metier"),
    "statut": ("statut", "profil", "habilitation"),
}
# Une colonne qui porte le nom ENTIER d'une personne : l'IA la désigne à part
# (`nom_complet`), et le code la scinde.
_MOTS_NOM_COMPLET = ("collaborateur", "personne", "salarie", "employe", "nom complet")


# Une règle grossière, pour que l'écran ait quelque chose à montrer : ce qui
# porte un mot de CONNAISSANCE est un savoir, ce qui porte un mot de PRATIQUE
# un savoir-faire, et ce qui ne dit ni l'un ni l'autre revient en « low » —
# c'est ce cas qui doit arriver DÉCOCHÉ.
_MOTS_SAVOIR = ("knowledge", "knowleged", "specification", "standard", "norm",
                "law", "regulation", "principle", "understanding", "savoir")
_MOTS_FAIRE = ("proficiency", "skills", "analysis", "structuring", "reading",
               "negotiation", "costing", "management", "thinking")


def _ia_simulee(systeme, contenu):
    if "libelles" in contenu:                       # classer les compétences
        out = []
        for x in contenu["libelles"]:
            b = x.lower()
            if any(m in b for m in _MOTS_SAVOIR):
                nat, conf = "savoir", "high"
            elif any(m in b for m in _MOTS_FAIRE):
                nat, conf = "savoir_faire", "high"
            else:
                nat, conf = "savoir_faire", "low"
            out.append({"libelle": x, "nature": nat, "confiance": conf,
                        "raison": "" if conf == "high" else
                        ("IA simulée : libellé trop vague pour trancher."
                         if contenu.get("langue_des_remarques") == "français"
                         else "Simulated AI: label too vague to decide.")})
        return {"classement": out}

    if "unmatched" in contenu:                      # rapprocher des activités
        acts = contenu["db_activities"]
        resolus = []
        for u in contenu["unmatched"]:
            nom = u["activity_name_excel"].lower()
            meilleur = max(acts, key=lambda a: SequenceMatcher(None, nom, a["name"].lower()).ratio())
            score = SequenceMatcher(None, nom, meilleur["name"].lower()).ratio()
            if "identify" in nom:
                meilleur = next((a for a in acts if "Preliminary Technical" in a["name"]), meilleur)
                score = .8
            if score < .3:
                continue
            resolus.append({"activity_name_excel": u["activity_name_excel"],
                            "activity_id": meilleur["id"], "activity_name_db": meilleur["name"],
                            "confidence": "high" if score >= .6 else "low",
                            "match_reason": "IA simulée (devrun) : sens voisin"})
        return {"resolved": resolus}

    lignes = contenu["lignes"]
    entete = next((l for l in lignes if len(l["cellules"]) >= 2), lignes[0])
    idx = entete["ligne"]
    meilleur = None
    for ty, schema in contenu["schemas"].items():
        champs = {c["champ"] for c in schema}
        requis = {c["champ"] for c in schema if c["obligatoire"]}
        cols, lus = {}, []
        for j, titre in entete["cellules"].items():
            t_ = import_hub._norm(titre)
            for champ, mots in _MOTS.items():
                if champ in champs and champ not in cols and any(m in t_ for m in mots):
                    cols[champ] = int(j)
                    lus.append(f"« {titre} » → {champ}")
                    break
        nc = None
        if ty == "users":
            for j, titre in entete["cellules"].items():
                t_ = import_hub._norm(titre)
                if int(j) not in cols.values() and any(m in t_ for m in _MOTS_NOM_COMPLET):
                    nc = int(j)
                    lus.append("« %s » → prénom + nom" % titre)
                    break
        couverts = set(cols) | ({"prenom", "nom"} if nc is not None else set())
        note = (requis <= couverts, len(couverts))
        if couverts and (meilleur is None or note > meilleur[0]):
            meilleur = (note, ty, cols, lus, nc)
    if meilleur is None:
        return {"type": None, "remarque": "IA simulée : aucune donnée importable ici."}
    _, ty, cols, lus, nc = meilleur
    rep = {"type": ty, "ligne_entete": idx, "colonnes": cols,
           "confiance": "medium" if meilleur[0][0] else "low",
           "remarque": "IA simulée (devrun) : " + ", ".join(lus) + "."}
    if nc is not None:
        rep.update(nom_complet=nc, ordre_nom=None)
    return rep


import_hub._appeler_ia = _ia_simulee
import_hub._ia_disponible = lambda: True


# ── Connexion en un clic ─────────────────────────────────────────────────
@app.before_request
def _toujours_connecte():
    from flask import redirect, request, session
    from Code.models.models import User
    if request.path.startswith("/devrun/"):
        return None
    if not session.get("user_id"):
        u = User.query.filter_by(email="admin@test.local").first()
        session.update(user_id=u.id, user_email=u.email, lang=u.lang or "fr")
    if request.path == "/":
        return redirect("/activities/map")
    return None


@app.route("/devrun/<qui>")
def _devrun(qui):
    from flask import redirect, request, session
    from Code.models.models import User
    u = User.query.filter_by(email=qui + "@test.local").first()
    if not u:
        return "compte inconnu", 404
    session.clear()
    session.update(user_id=u.id, user_email=u.email,
                   lang=request.args.get("lang") or u.lang or "fr")
    return redirect("/activities/map")


@app.route("/devrun/fichier/<nom>")
def _fichier(nom):
    from flask import send_from_directory
    return send_from_directory(DOSSIER, nom, as_attachment=True)


app.run(host="127.0.0.1", port=PORT, debug=False, use_reloader=False)
