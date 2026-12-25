#!/usr/bin/env python3
"""
Génère un rapport HTML visuel depuis le fichier JUnit XML produit par pytest.
Usage :
    python tests/generate_report.py tests/results.xml tests/report_visuel.html
"""
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

PAGE_LABELS = {
    "test_01_auth":             "Authentification",
    "test_02_activities":       "Liste des Activités",
    "test_03_tasks":            "Tâches",
    "test_04_activity_features":"Fonctionnalités Activité",
    "test_04_constraints":      "Contraintes",
    "test_05_aptitudes":        "Aptitudes",
    "test_06_softskills":       "Soft Skills",
    "test_07_performance":      "Performance",
    "test_08_task_links":       "Connexions → Tâches",
    "test_09_time":             "Gestion du Temps",
    "test_10_roles":            "Rôles",
    "test_11_tools":            "Gestion des Outils",
    "test_12_gestion_rh":       "Gestion RH",
    "test_128_rh_gaps":         "Gestion RH — Rôles, affectation & accès (compléments)",
    "test_136_rh_dev_scope_gaps": "Gestion RH — Suivi développeur & accès cartos (erreurs)",
    "test_138_couverture_residuelle": "Couverture résiduelle (rendu tâches, outils, réglages)",
    "test_141_modules_residuels": "Modules transverses — Bienvenue, propositions d'activité, noms de rôles",
    "test_142_modules_socle": "Modules socle — Prompts IA, client IA, console serveur, paliers, mot de passe, porte d'écriture",
    "test_143_carto_sharing_residuel": "Partage de cartos — Comparaison avant/après, arbitrage et corps invalides",
    "test_144_import_hub_gaps": "Import de données — Lecture de fichiers, IA, vérification et routes (compléments)",
    "test_146_competences_acces_apercu_gaps": "Compétences — Accès, aperçu, synthèse et première mesure (compléments)",
    "test_148_activities_map_residuel": "Cartographie — SVG de secours, injection cross-carto, connexions et debug (résiduel)",
    "test_149_cartography_editor_residuel": "Éditeur OptiqCarto — Synchro carto→DB, sans entité active, échecs de synchro (résiduel)",
    "test_150_temps_residuel": "Gestion du Temps — Paramètres historiques, schéma rôle, faiblesse par tâches, tableau de bord (résiduel)",
    "test_151_gestion_rh_residuel": "Gestion RH — Replis défensifs, import CSV doublons, listes sans entité, liens de rôle (résiduel)",
    "test_152_panel_admin_residuel": "Panel de Tests — Copie et migration d'entités (admin), branches défensives (résiduel)",
    "test_153_vsdx_decisions_residuel": "Import VSDX — Losanges de décision : XML illisible, badges par proximité, découpage, inférence Oui/Non (résiduel)",
    "test_154_export_fichiers_locaux": "Export & fichiers joints — Service sécurisé des fichiers locaux, export HTML garni",
    "test_155_extract_visio": "Import Visio historique — Formes, retours, connecteurs, liens, périmètre par entité, /activities/update-cartography",
    "test_156_hub_atelier": "Hub — Atelier (plan de travail) et son miroir",
    "test_157_demarrage_app": "Démarrage de l'application — Base, premier admin, démo, purge, migrations, hooks et filtres",
    "test_158_modeles_residuel": "Modèles & permissions — Périmètre par entité, entité active, liens, retards, journal (résiduel)",
    "test_159_palier_soumission": "Palier de soumission — Carto complète avant examen (garant, tâche, outil), brouillon compté",
    "test_160_activities_map_branches": "Carte des activités — Branches rares (SVG, entités legacy, partage, liaisons inter-cartos, routes masquées)",
    "test_161_modules_branches_rares": "Branches rares — Socle, comptes, paliers/calendrier, import de comptes avec rôle créé",
    "test_162_brouillon_visible": "Brouillon visible — Références locales du brouillon, outil sur tâche en attente, bienvenue, chatbot, page Temps",
    "test_163_socle_lignes_residuelles": "Socle — Branches défensives résiduelles (pragmas SQLite, clé IA, HSC hors requête, licence, droits, cadence, télémétrie, propositions IA)",
    "test_164_prompts_ia": "Prompts IA — revue un par un",
    "test_165_base_neuve": "Base neuve — démarrage PostgreSQL vierge",
    "test_166_ecritures_exemptees": "Porte d'écriture — routes exemptées balayées par un compte user (RH, comptes)",
    "test_195_editeur_minicarte_calques_export": "Éditeur OptiqCarto exécuté — Cadrage, mini-carte, export SVG, calques, création plurielle",
    "test_199_editeur_gestes_souris": "Éditeur OptiqCarto exécuté — Gestes souris : molette, panoramique, lasso, poignées, coudes, bandes, double-clic, sauvegarde auto",
    "test_200_editeur_agencement_et_trace": "Éditeur OptiqCarto exécuté — Agencement auto, polissage des tracés, losanges, mode Connexions, halo",
    "test_201_editeur_import_vsdx": "Éditeur OptiqCarto exécuté — Import Visio réel (example/hard.vsdx), orphelins, rejet des détours, placement des losanges, export PDF, propriétés de bande, menu Fichier",
    "test_202_editeur_vraie_page_proprietes": "Éditeur carto — vraie page, chargement et panneau de propriétés",
    "test_203_minimap_page_carto": "Page Carte — Mini map dans le visualiseur et boîte de cadrage",
    "test_204_editeur_barre_et_fenetres": "Éditeur carto — vraie page, barre d'outils, dépôt de formes, fenêtres et retour non enregistré",
    "test_205_fiche_activite_executee": "Fiche activité exécutée — savoirs, savoir-faire, aptitudes, contraintes, HSC, rafraîchissement et liste",
    "test_206_propositions_ia_executees": "Fiche activité exécutée — Assistants IA : propositions HSC, savoir-faire et savoirs, traduction de soft skills",
    "test_207_liens_taches_glisses": "Fiche activité exécutée — Glisser une connexion sur une tâche, pastille, infobulle et retrait",
    "test_208_mise_en_evidence_extco": "Page Carte — Mise en évidence des activités externes (gris / restauration exacte)",
    "test_209_propositions_fichier_dcp": "Fiche activité & Paramètres — Propositions via fichier DCP (exécutées)",
    "test_210_onglets_et_mise_en_evidence": "Fiche activité — Onglets, côte-à-côte et mise en évidence (exécutés)",
    "test_211_taches_de_la_fiche_executees": "Fiche activité — Tâches, outils et rôles de tâche (exécutés)",
    "test_212_comptes_page_executee": "Comptes — Liste, fiche, rôles et matrice des droits (exécutés)",
    "test_213_analyse_inclusion_executee": "Fiche activité — Analyse inclusion et faisabilité (exécutées)",
    "test_214_matrice_competences_rh_executee": "Gestion RH — Matrice des compétences et bulle de détail (exécutées)",
    "test_215_charge_travail_ecran_execute": "Gestion RH — Charge de travail : damier, zone sans mesure, fenêtre et avertissement (exécutés)",
    "test_216_personnes_roles_rh_executes": "Gestion RH — Personnes, rôles, développeur par rôle et cartos ouvertes (exécutés)",
    "test_217_projection_metier_executee": "Projection métiers ROME — page exécutée",
    "test_218_assistant_optiq_execute": "Assistant OPTIQ de la fiche activité — exécuté",
    "test_219_fenetre_examen_executee": "Page Carte — Fenêtre d'examen des propositions et comparaison avant/après (exécutées)",
    "test_220_matrice_acces_executee": "Page Carte — Matrice des accès aux cartos (exécutée)",
    "test_172_charge_travail_residuel": "Charge de travail — Branches résiduelles (analyses atypiques, verdict sans objet, gardes RH, lignes sans activité, replis du plan de formation)",
    "test_91_noms_uniques_et_historique": "Cartographie — Noms uniques et historique",
    "test_94_page_carte_scene": "Page Carte — Tuiles, dessin et liste",
    "test_102_porte_ecriture": "Sécurité — Porte d'écriture (contrôle d'accès des écritures)",
    "test_103_temps_audit": "Temps — Défauts relevés par l'audit",
    "test_104_developpeur_par_role": "Compétences — Développeur par rôle",
    "test_105_temps_refonte": "Temps — Refonte de la saisie",
    "test_108_paliers_performance": "Paliers de performance — Moteur",
    "test_109_paliers_ecran": "Paliers de performance — Écran",
    "test_112_propositions_activite": "Propositions sur une activité — Tâches, outils, compétences",
    "test_117_mot_de_passe": "Mot de passe — Garanties du mécanisme",
    "test_124_hub_courrier": "Hub — Courrier et réinitialisations",
    "test_127_fenetre_bienvenue": "Fenêtre de bienvenue",
    "test_130_retours_du_pilote": "Retours du pilote — Corrections diverses",
    "test_135_retours_pilote_inde": "Retours du pilote indien",
    "test_137_pilote_quatre_corrections": "Retours du pilote indien — Quatre corrections",
    "test_139_historique_notes": "Compétences — Historique des notes",
    "test_140_classeur_evaluation": "Compétences — Classeur d'évaluation",
    "test_145_vue_ensemble": "Compétences — Vue d'ensemble (classement et marches)",
    "test_13_competences":      "Compétences & Évaluations",
    "test_118_competences_gaps": "Compétences — Évaluations d'activité & synthèses",
    "test_125_competences_items_gaps": "Compétences — Notes d'items & structure de rôle",
    "test_126_rh_settings_gaps": "Gestion RH — Paramètres d'entreprise",
    "test_119_carto_sharing_gaps": "Partage de Cartographie — Cas limites & vignette",
    "test_120_qualify_outputs_gaps": "Qualification des Sorties — Cas limites",
    "test_121_cartography_editor_ia_resync": "Éditeur OptiqCarto — IA Architect, Resync & Suppression",
    "test_14_cartography_editor": "Éditeur OptiqCarto",
    "test_15_activities_map":    "Cartographie des Activités",
    "test_16_import_full":       "Import Global IA (Excel)",
    "test_17_chatbot":           "Chatbot Assistant OPTIQ",
    "test_18_gestion_compte":    "Gestion des Comptes",
    "test_19_savoirs":           "Savoirs Théoriques",
    "test_20_savoir_faires":     "Savoir-Faires Pratiques",
    "test_21_export":            "Export & Fichiers",
    "test_22_propose_ia":        "Propositions IA & Compétences API",
    "test_122_propose_aptitudes_gaps": "Propositions Aptitudes — lacunes",
    "test_123_panel_execution": "Panel de Tests — exécution d'un run",
    "test_23_performance_perso": "Performance Personnalisée",
    "test_24_roles_view":        "Vues des Rôles & Items Activité",
    "test_98_roles_view_validation": "Vues des Rôles — Validation & Titulaires",
    "test_99_settings_admin_gaps": "Paramètres — Branches limites",
    "test_100_performance_items_gaps": "Performance — Items d'activité — Cas limites",
    "test_101_pulse_plan_gaps": "Télémétrie Pulse & Stockage des Plans — Cas limites",
    "test_25_competences_plan":  "Plan de Compétences & Prérequis",
    "test_27_activities_view":   "Vue Paginée des Activités",
    "test_28_plan_storage":      "Plan Compétences & Paramètres",
    "test_29_constraints":       "API Contraintes & Données",
    "test_30_skills_api":        "API Compétences Legacy (Skills)",
    "test_31_changelog":         "Changelog & Activité Récente",
    "test_32_projection_metier": "Projection Métier (ROME)",
    "test_33_activities_data":  "API Détails Activité & Rendu",
    "test_34_settings":         "Paramètres & Langue",
    "test_35_password_reset":   "Réinitialisation de Mot de Passe",
    "test_36_onboarding":       "Onboarding Rôles & Traduction HSC",
    "test_37_test_panel":       "Panel de Tests Intégré (/testpanel)",
    "test_38_temps_avance":    "Gestion du Temps — Avancé (Projets, Rôles, Faiblesses)",
    "test_95_temps_calculs":   "Gestion du Temps — Calculs et cas limites",
    "test_96_activities_data_contenu": "Détails d'activité — Contenu (softskills, outils, savoirs)",
    "test_97_gestion_outils_avance": "Gestion des Outils — Cas avancés",
    "test_39_propose_from_file": "Propositions depuis Fichier Excel & Rendu Performances",
    "test_100_propose_from_file_algo": "Algorithme Propositions Fichier Excel",
    "test_40_cartography_translate": "Cartographie (update) & Traduction HSC (OpenAI)",
    "test_41_activities_form":       "Performance Activité (CRUD via /activities)",
    "test_42_activities_search_admin": "Recherche Activités & Admin Entités",
    "test_43_vsdx_parsers":           "Parseurs VSDX (Connexions & Décisions)",
    "test_44_cross_carto_liaisons":   "Liaisons Cross-Carto (Officialisation & Debug)",
    "test_45_roles_avance":           "Rôles — CRUD Complet & Garant",
    "test_46_cartography_calques":    "Cartographie — Calques & Resync",
    "test_47_cartography_editor_avance": "Cartographie — Architect IA & Liaisons Editor",
    "test_48_set_password_admin":        "Définition de Mot de Passe Admin",
    "test_49_tasks_avance":              "Tâches — CRUD & Rôles Avancé",
    "test_50_activities_map_api_et_ui":  "API Activités Cartographie & Interface UI",
    "test_51_qualify_outputs":           "Qualification des Sorties d'Activité",
    "test_52_entity_deletion":           "Suppression d'Entité — Purge FK",
    "test_53_cadence":                   "Cadences & Cohérence des Rythmes",
    "test_54_hsc_positioning":           "Auto-positionnement HSC",
    "test_129_cadence_hsc_gaps":         "Cadences & HSC — compléments",
    "test_131_panel_historique_gaps":    "Panel de Tests — historiques & stats",
    "test_132_carto_liaison_propagation": "Éditeur Carto — propagation des liaisons",
    "test_55_technical_domains":         "Domaines de Technicité",
    "test_102_domain_status":            "Domaines de Technicité — Statut",
    "test_103_upload_vsdx_connexions":    "Upload Cartographie — Connexions VSDX",
    "test_104_vsdx_connection_parser_gaps": "Parseur Connexions VSDX — Compléments",
    "test_107_vsdx_connection_parser_cli": "Parseur Connexions VSDX — CLI et erreurs",
    "test_105_roles_communs":              "Rôles Communs — Recherche, Usage, Fusion",
    "test_106_activities_data_defensif":  "Détails d'activité — Branches défensives",
    "test_110_paliers_norme_erreurs":     "Paliers — Norme, droits et chemins d'erreur",
    "test_111_debug_decisions_ia":       "Carte — Débogage des décisions (VSDX / IA)",
    "test_112_rh_affectation_gaps":      "Gestion RH — Affectation en lot et listes de rôles",
    "test_113_import_full_gaps":         "Import Global Excel — Enrichissement IA et refus",
    "test_114_propositions_activite_gaps": "Propositions sur les activités — Accès, lecture et décisions",
    "test_115_login_et_liens_taches_gaps": "Connexion et liens tâches — Branches d'échec",
    "test_116_gestion_compte_gaps":      "Gestion des comptes — Branches d'erreur et mot de passe",
    "test_133_gestion_compte_branches_rares": "Gestion des comptes — Branches rares (droits, e-mail, échecs d'écriture)",
    "test_134_competences_dates_et_erreurs": "Compétences — Dates texte, erreurs d'enregistrement, conflits",
    "test_117_activities_view_liens_gaps": "Vue des Activités — Résolution des noms de liens",
    "test_56_result_capabilities":       "Compétence Principale & S/SF/HSC par Résultat",
    "test_57_mastery":                   "Niveaux de Maîtrise",
    "test_58_diagnostic":                "Diagnostic d'Écart & Plan d'Accompagnement",
    "test_59_i18n_settings_password":    "Sécurité Mot de Passe, Paramètres Entreprise & Traductions RH",
    "test_60_setup_wizard":              "Assistant de Configuration Initiale (Setup Wizard)",
    "test_61_admin_settings":            "Clés API & Paramètres Administrateur",
    "test_61_pulse":                     "OptiqPulse — Suivi d'Audience",
    "test_62_activities_constraints_items": "Contraintes/Données (/activities) & API Items d'Activité",
    "test_63_cartography_translate_advanced": "Cartographie (succès/erreur) & Traduction Soft Skills IA",
    "test_64_activities_map_gaps":       "Cartographie — CRUD Entités, Extraction SVG & Liaisons Cross-Carto (Avancé)",
    "test_65_panel_api":                 "API du Panel de Tests (contrat Hub)",
    "test_66_carto_sharing":             "Partage de Cartographie par Rôle",
    "test_67_schema_postgres":           "Schéma PostgreSQL (colonnes ajoutées à chaud)",
    "test_69_panel_internals":           "Panel de Tests — Fonctions Internes (run, patches, XML)",
    "test_70_competency_color":          "Couleur de Synthèse des Compétences",
    "test_71_licensing":                 "Licence OptiqFluent (Signature & Expiration)",
    "test_72_deploiement":                "Hub — Fiabilité des Infos de Déploiement",
    "test_73_role_permanent":             "Développeur de Compétences — Affectation RH",
    "test_74_page_rh":                    "Page RH Refondue (Appel Unique)",
    "test_75_entite_active_partagee":     "Entité Active — Carto Partagée (Persistance)",
    "test_76_nav_fleches":                "Navigation — Flèches de Défilement",
    "test_77_competences_deux_notes":     "Compétences — Deux Notes & Plan de Formation",
    "test_78_i18n_couverture":            "Traduction FR/EN — Couverture Complète",
    "test_79_carto_consultation":         "Cartographie — Mode Consultation (Palier user)",
    "test_80_rh_acces_et_dev":            "Gestion RH — Accès Multi-Cartos & Développeur par Rôle",
    "test_81_droits_reglables":           "Gestion RH — Droits par Palier (Réglables)",
    "test_48_carto_package":              "Paquet de Cartographie (.optiqcarto — Export/Import)",
    "test_49_carto_dom_contract":         "Contrat DOM — Éditeur & Gabarits OptiqCarto",
    "test_50_accounts_permissions_lang":  "Comptes — Droits d'Accès & Langue par Défaut",
    "test_51_entity_share":               "Partage d'Entité entre Comptes",
    "test_62_task_tool_files":            "Fichiers joints — Tâches & Outils",
    "test_82_traduction_competences_rh":  "Traduction — Pages Compétences & Gestion RH",
    "test_83_journal_dans_la_langue_du_lecteur": "Journal — Langue du Lecteur",
    "test_84_import_hub":                 "Fenêtre d'Import de Données (Carte & Comptes)",
    "test_85_gabarits_bien_formes":       "Gabarits Jinja2 — Validité Structurelle",
    "test_86_examen_et_competences_rh":   "Examen des Propositions & Compétences RH",
    "test_87_fiche_compte":               "Fiche de Compte — Rôles Multi-Cartos",
    "test_88_decision_a_l_auteur":        "Mot du Valideur — Retour à l'Auteur",
    "test_89_libelles_carte_et_editeur":  "Libellés Carte & Éditeur — Langue Choisie",
    "test_90_tasks_roles_par_nom":        "Tâches — Rôles ajoutés par nom",
    "test_92_tasks_erreurs":              "Tâches — Chemins d'erreur",
    "test_93_plan_formation":             "Plan de Formation (routes /plan)",
    "test_178_branches_residuelles":      "Branches Résiduelles (qualif, vue, bienvenue, RH, partage, éditeur)",
    "test_180_scripts_autonomes":         "Scripts Autonomes — extract_visio en __main__",
    "test_181_panel_branches_restantes":  "Panel de Tests — Branches Restantes (SSE, stats, synchro)",
    "test_182_demarrage_reprises_et_session": "Démarrage — Reprises & Session Périmée (.json)",
    "test_183_collaborateurs_par_role":   "Compétences — Collaborateurs Rattachés par Rôle",
    "test_184_rh_ecritures_refusees":     "Gestion RH — Écritures Refusées sans Droit RH",
    "test_186_nav_campagne_et_matrice":   "Temps & RH — Nav Campagne, Nom de Rôle, Matrice",
    "test_188_ajouter_une_bande":         "Carto — Ajouter une Bande (en haut, en bas)",
    "test_189_editeur_controle_et_gestes": "Carto — Contrôle de Carto, Corrections, Aligner, Grouper (exécuté)",
    "test_190_outils_page_executee":      "Outils — Page Exécutée dans le Navigateur (JS réel)",
    "test_191_nav_identite_et_poids":     "Nav — Cellule d'Identité & Poids des Rôles",
    "test_192_carte_creation_validation": "Carto — Création, Attribution Nommée & Validation",
}


def fmt_test_name(name: str) -> str:
    n = re.sub(r"^test_", "", name)
    return n.replace("_", " ").capitalize()


def esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def parse_xml(xml_path: str) -> dict:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    pages: dict = {}

    for tc in root.iter("testcase"):
        classname = tc.get("classname", "")
        name = tc.get("name", "")
        time_s = float(tc.get("time", "0"))

        parts = classname.split(".")
        module = next((p for p in parts if p.startswith("test_")), parts[-1] if parts else "unknown")

        page_label = PAGE_LABELS.get(module, module.replace("_", " ").title())
        if page_label not in pages:
            pages[page_label] = {"passed": [], "failed": [], "errors": [], "skipped": [], "total_time": 0.0}

        pages[page_label]["total_time"] += time_s
        entry = {"name": name, "time": time_s}

        failure = tc.find("failure")
        error   = tc.find("error")
        skipped = tc.find("skipped")

        if failure is not None:
            entry.update({"message": failure.get("message", ""), "detail": failure.text or ""})
            pages[page_label]["failed"].append(entry)
        elif error is not None:
            entry.update({"message": error.get("message", ""), "detail": error.text or ""})
            pages[page_label]["errors"].append(entry)
        elif skipped is not None:
            entry["reason"] = skipped.get("message", "")
            pages[page_label]["skipped"].append(entry)
        else:
            pages[page_label]["passed"].append(entry)

    return pages


def score_color(rate: float) -> str:
    if rate >= 0.95: return "#16a34a"
    if rate >= 0.75: return "#d97706"
    return "#ec4899"


def generate_html(pages: dict, output_path: str):
    now = datetime.now().strftime("%d/%m/%Y à %H:%M")

    total_passed  = sum(len(p["passed"]) for p in pages.values())
    total_failed  = sum(len(p["failed"]) + len(p["errors"]) for p in pages.values())
    total_skipped = sum(len(p["skipped"]) for p in pages.values())
    total_all     = total_passed + total_failed + total_skipped
    global_rate   = total_passed / total_all if total_all else 0
    global_pct    = int(global_rate * 100)

    # ── Sidebar nav ──────────────────────────────────────────────────────────
    nav_items = ""
    for label in sorted(pages.keys(), key=lambda k: list(PAGE_LABELS.values()).index(k) if k in PAGE_LABELS.values() else 99):
        p = pages[label]
        nb_pass  = len(p["passed"])
        nb_total = nb_pass + len(p["failed"]) + len(p["errors"]) + len(p["skipped"])
        rate     = nb_pass / nb_total if nb_total else 0
        pct      = int(rate * 100)
        color    = score_color(rate)
        anchor   = re.sub(r"[^a-z0-9]", "-", label.lower())
        dot = f'<span style="width:8px;height:8px;border-radius:50%;background:{color};display:inline-block;flex-shrink:0;margin-top:2px;"></span>'
        nav_items += f"""
        <a href="#{anchor}" class="nav-link">
          {dot}
          <span class="nav-label">{esc(label)}</span>
          <span class="nav-pct" style="color:{color};">{pct}%</span>
        </a>"""

    # ── Page cards ───────────────────────────────────────────────────────────
    cards_html = ""
    for label in sorted(pages.keys(), key=lambda k: list(PAGE_LABELS.values()).index(k) if k in PAGE_LABELS.values() else 99):
        p = pages[label]
        nb_pass  = len(p["passed"])
        nb_fail  = len(p["failed"]) + len(p["errors"])
        nb_skip  = len(p["skipped"])
        nb_total = nb_pass + nb_fail + nb_skip
        rate     = nb_pass / nb_total if nb_total else 0
        pct      = int(rate * 100)
        color    = score_color(rate)
        anchor   = re.sub(r"[^a-z0-9]", "-", label.lower())

        badge_label = "Excellent" if rate >= 0.95 else ("Partiel" if rate >= 0.75 else "Échecs")

        failures_html = ""
        for f in (p["failed"] + p["errors"]):
            detail = esc((f.get("detail") or "")[:600]).strip()
            failures_html += f"""
            <div class="failure-block">
              <div class="failure-name">✗ {esc(fmt_test_name(f['name']))}</div>
              <div class="failure-msg">{esc(f.get('message',''))}</div>
              {f'<pre class="failure-trace">{detail}</pre>' if detail else ""}
            </div>"""

        passed_rows = ""
        for t in p["passed"]:
            ms = int(t["time"] * 1000)
            t_str = f"{ms}ms" if ms < 1000 else f'{t["time"]:.2f}s'
            passed_rows += f"""
            <div class="test-row">
              <span class="test-ok">✓</span>
              <span class="test-name">{esc(fmt_test_name(t['name']))}</span>
              <span class="test-time">{t_str}</span>
            </div>"""

        passed_section = ""
        if p["passed"]:
            passed_section = f"""
            <details class="detail-block">
              <summary class="detail-summary green-summary">
                <span>✓ {nb_pass} test{"s" if nb_pass > 1 else ""} passé{"s" if nb_pass > 1 else ""}</span>
                <span class="chevron">›</span>
              </summary>
              <div class="tests-list">{passed_rows}</div>
            </details>"""

        cards_html += f"""
        <section class="page-card" id="{anchor}">
          <div class="card-top">
            <div>
              <div class="card-title">{esc(label)}</div>
              <div class="card-meta">{nb_total} test{"s" if nb_total != 1 else ""} · {p['total_time']:.2f}s</div>
            </div>
            <div class="card-badge" style="background:{color}15;color:{color};">{pct}% — {badge_label}</div>
          </div>
          <div class="progress-track">
            <div class="progress-fill" style="width:{pct}%;background:{color};"></div>
          </div>
          <div class="card-stats">
            <span class="s-pass">✓ {nb_pass} passé{"s" if nb_pass != 1 else ""}</span>
            <span class="s-fail">✗ {nb_fail} échoué{"s" if nb_fail != 1 else ""}</span>
            {f'<span class="s-skip">⊘ {nb_skip} ignoré{"s" if nb_skip != 1 else ""}</span>' if nb_skip else ""}
          </div>
          {failures_html}
          {passed_section}
        </section>"""

    html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>DevOPTIQ — Panel de tests</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    :root {{
      --pink:    #ec4899;
      --pink-dk: #be185d;
      --green:   #22c55e;
      --green-dk:#15803d;
      --sidebar: 240px;
      --border:  #e5e7eb;
      --bg:      #f9fafb;
      --text:    #111827;
    }}
    body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: var(--bg); color: var(--text); display: flex; min-height: 100vh; }}

    nav#sidebar {{ width: var(--sidebar); flex-shrink: 0; background: #fff; border-right: 1.5px solid var(--border); position: fixed; top: 0; left: 0; bottom: 0; overflow-y: auto; display: flex; flex-direction: column; }}
    .sidebar-logo {{ padding: 20px 16px 16px; border-bottom: 1.5px solid var(--border); }}
    .logo-dot {{ width: 30px; height: 30px; border-radius: 8px; background: linear-gradient(135deg, var(--pink), var(--pink-dk)); display: inline-block; vertical-align: middle; margin-right: 8px; }}
    .logo-text {{ font-weight: 700; font-size: 0.95rem; vertical-align: middle; }}
    .logo-sub  {{ font-size: 0.72rem; color: #6b7280; margin-top: 2px; }}
    .nav-section {{ padding: 12px 10px 6px; font-size: 0.67rem; text-transform: uppercase; letter-spacing: 0.08em; color: #9ca3af; font-weight: 700; }}
    .nav-link {{ display: flex; align-items: flex-start; gap: 8px; padding: 7px 14px; font-size: 0.82rem; color: #374151; text-decoration: none; transition: background 0.15s; }}
    .nav-link:hover {{ background: #fdf2f8; color: var(--pink-dk); }}
    .nav-label {{ flex: 1; line-height: 1.3; }}
    .nav-pct   {{ font-size: 0.75rem; font-weight: 700; white-space: nowrap; margin-top: 1px; }}

    main {{ margin-left: var(--sidebar); flex: 1; padding: 32px 28px; max-width: 860px; }}

    .hero {{ background: linear-gradient(135deg, var(--pink-dk) 0%, var(--pink) 100%); border-radius: 16px; padding: 28px 32px; color: #fff; margin-bottom: 28px; display: flex; align-items: center; justify-content: space-between; gap: 20px; }}
    .hero-score {{ font-size: 4rem; font-weight: 800; letter-spacing: -2px; line-height: 1; }}
    .hero-label {{ font-size: 0.95rem; opacity: 0.9; margin-top: 4px; }}
    .hero-stats {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .hero-stat {{ background: rgba(255,255,255,0.18); border-radius: 10px; padding: 10px 16px; text-align: center; min-width: 80px; }}
    .hero-stat .v {{ font-size: 1.5rem; font-weight: 700; display: block; }}
    .hero-stat .l {{ font-size: 0.72rem; opacity: 0.85; margin-top: 2px; display: block; }}

    .section-title {{ font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.08em; color: #9ca3af; font-weight: 700; margin-bottom: 12px; }}

    .page-card {{ background: #fff; border-radius: 12px; padding: 20px 22px; margin-bottom: 10px; border: 1.5px solid var(--border); box-shadow: 0 1px 4px rgba(0,0,0,0.04); scroll-margin-top: 20px; }}
    .card-top {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; gap: 12px; }}
    .card-title {{ font-size: 0.95rem; font-weight: 700; color: #111827; }}
    .card-meta  {{ font-size: 0.75rem; color: #9ca3af; margin-top: 2px; }}
    .card-badge {{ font-size: 0.75rem; font-weight: 700; padding: 4px 10px; border-radius: 20px; white-space: nowrap; flex-shrink: 0; }}

    .progress-track {{ background: #f3f4f6; border-radius: 6px; height: 6px; overflow: hidden; margin-bottom: 12px; }}
    .progress-fill  {{ height: 100%; border-radius: 6px; }}

    .card-stats {{ display: flex; gap: 16px; font-size: 0.82rem; margin-bottom: 10px; flex-wrap: wrap; }}
    .s-pass {{ color: #16a34a; font-weight: 600; }}
    .s-fail {{ color: #ec4899; font-weight: 600; }}
    .s-skip {{ color: #9ca3af; }}

    .failure-block {{ background: #fff7f9; border-left: 3px solid #ec4899; padding: 10px 14px; margin-bottom: 6px; border-radius: 0 8px 8px 0; }}
    .failure-name  {{ font-size: 0.85rem; font-weight: 600; color: #be185d; margin-bottom: 3px; }}
    .failure-msg   {{ font-size: 0.8rem; color: #9f1239; }}
    .failure-trace {{ font-size: 0.71rem; color: #be185d; white-space: pre-wrap; background: rgba(236,72,153,0.05); padding: 8px; border-radius: 4px; margin-top: 6px; overflow-x: auto; line-height: 1.5; }}

    .detail-block {{ margin-top: 8px; }}
    .detail-summary {{ display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; border-radius: 8px; cursor: pointer; font-size: 0.82rem; font-weight: 600; list-style: none; user-select: none; }}
    .detail-summary::-webkit-details-marker {{ display: none; }}
    .green-summary {{ background: #f0fdf4; color: #15803d; }}
    .green-summary:hover {{ background: #dcfce7; }}
    .chevron {{ font-size: 1rem; transition: transform 0.2s; }}
    details[open] .chevron {{ transform: rotate(90deg); }}

    .tests-list {{ padding: 4px 0 0; }}
    .test-row {{ display: flex; align-items: center; gap: 8px; padding: 5px 10px; border-radius: 6px; font-size: 0.81rem; color: #374151; }}
    .test-row:hover {{ background: #f9fafb; }}
    .test-ok   {{ color: #16a34a; font-size: 0.8rem; flex-shrink: 0; }}
    .test-name {{ flex: 1; }}
    .test-time {{ font-size: 0.7rem; color: #9ca3af; white-space: nowrap; }}

    .footer {{ text-align: center; color: #d1d5db; font-size: 0.73rem; margin-top: 40px; padding-bottom: 24px; }}

    @media print {{
      nav#sidebar {{ display: none; }}
      main {{ margin-left: 0; }}
      .page-card {{ break-inside: avoid; }}
      details {{ display: block; }}
      details > summary {{ display: none; }}
      details > .tests-list {{ display: block; }}
    }}
  </style>
</head>
<body>
<nav id="sidebar">
  <div class="sidebar-logo">
    <span class="logo-dot"></span>
    <span class="logo-text">DevOPTIQ</span>
    <div class="logo-sub">Panel de tests · {now}</div>
  </div>
  <div class="nav-section">Pages testées</div>
  {nav_items}
</nav>
<main>
  <div class="hero">
    <div>
      <div class="hero-score">{global_pct}%</div>
      <div class="hero-label">Taux de fiabilité global · {len(pages)} pages testées</div>
    </div>
    <div class="hero-stats">
      <div class="hero-stat"><span class="v">{total_all}</span><span class="l">Total</span></div>
      <div class="hero-stat"><span class="v">{total_passed}</span><span class="l">Passés</span></div>
      <div class="hero-stat"><span class="v">{total_failed}</span><span class="l">Échoués</span></div>
      <div class="hero-stat"><span class="v">{total_skipped}</span><span class="l">Ignorés</span></div>
    </div>
  </div>
  <div class="section-title">Résultats par page</div>
  {cards_html}
  <div class="footer">DevOPTIQ Test Suite · Généré le {now} · <code>./run_tests.sh</code> pour relancer</div>
</main>
</body>
</html>"""

    Path(output_path).write_text(html, encoding="utf-8")
    print(f"✓ Rapport généré : {output_path}")


if __name__ == "__main__":
    xml_path = sys.argv[1] if len(sys.argv) > 1 else "tests/results.xml"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "tests/report_visuel.html"

    try:
        pages = parse_xml(xml_path)
        generate_html(pages, out_path)
    except FileNotFoundError:
        print(f"Erreur : fichier XML introuvable : {xml_path}")
        print("Lance d'abord : ./run_tests.sh")
        sys.exit(1)
