# -*- coding: utf-8 -*-
"""Les fenêtres de PROPOSITION IA de la fiche activité, exécutées dans Chromium.

`propose_savoirs_faires.js`, `propose_softskills.js`, `translate_softskills.js`
et `propose_savoirs.js` n'avaient jamais tourné : seules leurs routes Flask
étaient appelées (test_22, test_164). Ici on clique les VRAIS boutons de la
carte (« Proposer savoir-faire », « Proposer HSC », « Traduire mes soft
skills »), le dispatcher `dispatchPropose` de `propose_from_file.js` choisit
la fonction, et on vérifie la fenêtre, la sélection, puis l'effet EN BASE.

Les réponses de l'IA sont SIMULÉES par le banc (`fiche.pannes`) : la suite ne
doit dépendre ni d'une clé ni du réseau. Le cas « sans clé » passe, lui, par
la VRAIE route (repli `dummy_from_context` + pop-up `optiqAiCheck`).

Banc et données jetables : ceux de `test_205` (carto dédiée à UNE activité,
supprimée après chaque test).
"""
import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import navigateur  # noqa: F401
from tests.test_205_fiche_activite_executee import (  # noqa: F401  (fixtures)
    _lignes, decor, fiche)

pytestmark = pytest.mark.activities


def _libelle(p, cle, repli):
    """Le libellé que le script affichera : catalogue PROPOSE_I18N, sinon repli."""
    return p.evaluate("([k, r]) => (window.PROPOSE_I18N || {})[k] || r", [cle, repli])


def _visible(p, sel):
    return p.evaluate("s => { const e = document.querySelector(s);"
                      " return !!e && getComputedStyle(e).display !== 'none'; }", sel)


# ═══════════════════════════════════════════════════════════════════════════
#  SAVOIR-FAIRE + SAVOIRS (propose_savoirs_faires.js)
# ═══════════════════════════════════════════════════════════════════════════

class TestProposerSavoirFaire:

    OV = "#proposeSavoirsFairesModalOverlay"

    def _proposer(self, fiche, sf=("Braser", "Tarauder"), s=("Lire une norme",)):
        fiche.pannes[("POST", "/propose_savoir_faires/propose")] = (200, {"proposals": list(sf)})
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (200, {"proposals": list(s)})
        p = fiche.ouvrir("skills")
        p.click(f"#skills-{fiche.aid} button[data-propose-type='sf']")
        p.wait_for_selector(self.OV, state="visible")
        return p

    def test_le_bouton_ouvre_la_fenetre_avec_les_deux_listes(self, fiche):
        p = self._proposer(fiche)
        assert p.eval_on_selector_all(f"{self.OV} #sfList span", "l => l.map(e => e.textContent)") == ["Braser", "Tarauder"]
        assert p.eval_on_selector_all(f"{self.OV} #sList span", "l => l.map(e => e.textContent)") == ["Lire une norme"]
        assert fiche.erreurs == []

    def test_toutes_les_propositions_sont_cochees_par_defaut(self, fiche):
        p = self._proposer(fiche)
        assert p.eval_on_selector_all(f"{self.OV} input[type=checkbox]",
                                      "l => l.every(c => c.checked)")

    def test_les_savoirs_sont_demandes_avec_les_savoir_faire_proposes(self, fiche):
        self._proposer(fiche)
        corps = [r[2] for r in fiche.requetes if r[1] == "/propose_savoirs/propose"]
        assert corps[0]["savoir_faires"] == ["Braser", "Tarauder"]
        assert corps[0]["id"] == fiche.aid

    def test_les_details_de_l_activite_partent_vers_l_ia(self, fiche):
        self._proposer(fiche)
        corps = [r[2] for r in fiche.requetes if r[1] == "/propose_savoir_faires/propose"][0]
        assert corps["id"] == fiche.aid
        assert corps["name"].startswith("Activité T205")

    def test_enregistrer_ecrit_le_lot_de_savoir_faire_et_les_savoirs(self, app, fiche):
        from Code.models.models import Savoir, SavoirFaire
        p = self._proposer(fiche)
        p.click(f"{self.OV} #validateBtn")
        p.wait_for_selector(self.OV, state="hidden")
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Braser", "Souder à l'arc", "Tarauder"]
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan", "Lire une norme"]
        lot = [r[2] for r in fiche.ecritures("/savoir_faires/add")]
        assert lot == [{"activity_id": fiche.aid, "savoir_faires": ["Braser", "Tarauder"]}]

    def test_apres_enregistrement_la_fiche_affiche_les_nouveaux_elements(self, fiche):
        p = self._proposer(fiche)
        p.click(f"{self.OV} #validateBtn")
        fiche.attendre("aid => document.getElementById('sf-sv-body-' + aid)"
                       ".textContent.includes('Tarauder')", fiche.aid)
        assert "Lire une norme" in p.inner_text(f"#sf-sv-body-{fiche.aid}")

    def test_decocher_exclut_l_element_de_l_enregistrement(self, app, fiche):
        from Code.models.models import Savoir, SavoirFaire
        p = self._proposer(fiche)
        p.uncheck(f"{self.OV} #sfList input[data-desc='Tarauder']")
        p.uncheck(f"{self.OV} #sList input[data-desc='Lire une norme']")
        p.click(f"{self.OV} #validateBtn")
        p.wait_for_selector(self.OV, state="hidden")
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Braser", "Souder à l'arc"]
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan"]
        assert fiche.ecritures("/savoirs/add") == []

    def test_rien_de_coche_alerte_et_n_ecrit_rien(self, fiche):
        p = self._proposer(fiche)
        attendu = _libelle(p, "err_no_selection", "Aucun élément sélectionné.")
        for cb in p.query_selector_all(f"{self.OV} input[type=checkbox]"):
            cb.uncheck()
        p.click(f"{self.OV} #validateBtn")
        assert fiche.alerte() == attendu
        assert fiche.ecritures("/savoir") == []
        assert _visible(p, self.OV)

    def test_lot_refuse_retombe_sur_l_ajout_unitaire(self, app, fiche):
        """Le serveur refuse le lot : chaque savoir-faire part seul."""
        from Code.models.models import SavoirFaire
        p = self._proposer(fiche)
        orig = fiche._servir

        def lot_refuse(route):
            req = route.request
            if req.url.endswith("/savoir_faires/add") and "savoir_faires" in (req.post_data or ""):
                fiche.requetes.append(("POST", "/savoir_faires/add", req.post_data_json))
                return route.fulfill(status=400, content_type="application/json",
                                     body='{"error":"lot refusé"}')
            return orig(route)
        p.unroute("**/*")
        p.route("**/*", lot_refuse)
        p.click(f"{self.OV} #validateBtn")
        p.wait_for_selector(self.OV, state="hidden")
        unitaires = [r[2] for r in fiche.ecritures("/savoir_faires/add") if "description" in r[2]]
        assert sorted(u["description"] for u in unitaires) == ["Braser", "Tarauder"]
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Braser", "Souder à l'arc", "Tarauder"]

    def test_aucune_proposition_affiche_un_message_dans_chaque_colonne(self, fiche):
        p = self._proposer(fiche, sf=(), s=())
        vide = _libelle(p, "hsc_none", "Aucune proposition")
        assert p.inner_text(f"{self.OV} #sfList").strip() == vide
        assert p.inner_text(f"{self.OV} #sList").strip() == vide
        assert p.query_selector_all(f"{self.OV} input[type=checkbox]") == []

    def test_ia_en_echec_ouvre_quand_meme_la_fenetre_vide(self, fiche):
        """Une réponse non OK n'est plus fatale : on continue avec une liste vide."""
        fiche.pannes[("POST", "/propose_savoir_faires/propose")] = (500, {"error": "boom"})
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (500, {"error": "boom"})
        p = fiche.ouvrir("skills")
        p.click(f"#skills-{fiche.aid} button[data-propose-type='sf']")
        p.wait_for_selector(self.OV, state="visible")
        assert p.query_selector_all(f"{self.OV} input[type=checkbox]") == []

    def test_details_introuvables_alerte_sans_appeler_l_ia(self, fiche):
        fiche.pannes[("GET", f"/activities/{fiche.aid}/details")] = (404, {"error": "x"})
        p = fiche.ouvrir("skills")
        attendu = _libelle(p, "err_fetch_details",
                           "Impossible de récupérer les détails de l'activité (voir console).")
        p.click(f"#skills-{fiche.aid} button[data-propose-type='sf']")
        assert fiche.alerte() == attendu
        assert not [r for r in fiche.requetes if "propose" in r[1]]

    def test_annuler_ferme_sans_rien_ecrire(self, app, fiche):
        from Code.models.models import SavoirFaire
        p = self._proposer(fiche)
        p.click(f"{self.OV} #cancelBtn")
        assert not _visible(p, self.OV)
        assert fiche.ecritures("/savoir") == []
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Souder à l'arc"]

    def test_la_croix_ferme_la_fenetre(self, fiche):
        p = self._proposer(fiche)
        p.click(f"{self.OV} #closeSFModalBtn")
        assert not _visible(p, self.OV)

    def test_clic_sur_le_fond_ferme_mais_pas_clic_dans_la_fenetre(self, fiche):
        p = self._proposer(fiche)
        p.click(f"{self.OV} #proposeSavoirsFairesModal h4")
        assert _visible(p, self.OV)
        p.click(self.OV, position={"x": 5, "y": 5})
        assert not _visible(p, self.OV)

    def test_une_proposition_balisee_reste_du_texte(self, app, fiche):
        from Code.models.models import SavoirFaire
        p = self._proposer(fiche, sf=('Régler <b>"vite"</b> & bien',), s=())
        assert p.query_selector(f"{self.OV} #sfList b") is None
        assert p.inner_text(f"{self.OV} #sfList span") == 'Régler <b>"vite"</b> & bien'
        p.click(f"{self.OV} #validateBtn")
        p.wait_for_selector(self.OV, state="hidden")
        assert 'Régler <b>"vite"</b> & bien' in _lignes(app, SavoirFaire, fiche.aid)

    def test_rouvrir_reutilise_une_seule_fenetre(self, fiche):
        p = self._proposer(fiche)
        p.click(f"{self.OV} #cancelBtn")
        p.click(f"#skills-{fiche.aid} button[data-propose-type='sf']")
        p.wait_for_selector(self.OV, state="visible")
        assert len(p.query_selector_all(self.OV)) == 1
        assert fiche.ids_en_double() == []

    def test_ia_sans_cle_ouvre_la_pop_up_ia_indisponible(self, fiche):
        """Vraie route, aucune clé dans la suite : repli + pop-up explicite."""
        p = fiche.ouvrir("skills")
        p.click(f"#skills-{fiche.aid} button[data-propose-type='sf']")
        p.wait_for_selector(".oq-alert-msg")
        assert "IA" in p.inner_text("body")
        assert "Paramètres" in p.inner_text(".oq-alert-msg")


# ═══════════════════════════════════════════════════════════════════════════
#  HSC (propose_softskills.js)
# ═══════════════════════════════════════════════════════════════════════════

PROPOS_HSC = [
    {"habilete": "Autonomie", "niveau": "3 (Maîtrise)", "justification": "Seul de nuit"},
    {"habilete": "Coopération", "niveau": "4 (Expertise)", "justification": "Chef d'équipe"},
    {"habilete": "Rigueur", "niveau": "2 (Acquisition)"},
]


class TestProposerHSC:

    OV = "#proposeHSCModalOverlay"

    def _proposer(self, fiche, propositions=PROPOS_HSC):
        fiche.pannes[("POST", "/propose_softskills/propose")] = (200, {"proposals": propositions})
        p = fiche.ouvrir("softskills")
        p.click(f"#softskills-{fiche.aid} button[data-propose-type='hsc']")
        p.wait_for_selector(self.OV, state="visible")
        return p

    def _cases(self, p):
        return p.eval_on_selector_all(f"{self.OV} #hscProposalsBody input",
                                      "l => l.map(c => c.checked)")

    def test_le_bouton_ouvre_le_tableau_des_propositions(self, fiche):
        p = self._proposer(fiche)
        hab = p.eval_on_selector_all(f"{self.OV} td.col-habilete", "l => l.map(e => e.textContent)")
        assert hab == ["Autonomie", "Coopération", "Rigueur"]
        assert fiche.erreurs == []

    def test_le_badge_porte_le_chiffre_du_niveau(self, fiche):
        p = self._proposer(fiche)
        classes = p.eval_on_selector_all(f"{self.OV} .badge-niveau", "l => l.map(e => e.className)")
        assert classes == ["badge-niveau badge-niveau-3", "badge-niveau badge-niveau-4",
                           "badge-niveau badge-niveau-2"]

    def test_un_niveau_sans_chiffre_prend_le_badge_2(self, fiche):
        p = self._proposer(fiche, [{"habilete": "Écoute", "niveau": "élevé"}])
        assert p.get_attribute(f"{self.OV} .badge-niveau", "class").endswith("badge-niveau-2")

    def test_clic_sur_une_ligne_decoche_et_grise(self, fiche):
        p = self._proposer(fiche)
        p.click(f"{self.OV} #hscProposalsBody tr:nth-child(2) td.col-justification")
        assert self._cases(p) == [True, False, True]
        assert "unchecked" in p.get_attribute(f"{self.OV} #hscProposalsBody tr:nth-child(2)", "class")

    def test_tout_cocher_devient_indetermine_puis_se_recoche(self, fiche):
        p = self._proposer(fiche)
        ligne = f"{self.OV} #hscProposalsBody tr:nth-child(1) td.col-habilete"
        p.click(ligne)
        assert p.evaluate("() => { const a = document.getElementById('hsc-select-all');"
                          " return [a.checked, a.indeterminate]; }") == [False, True]
        p.click(ligne)
        assert p.evaluate("() => { const a = document.getElementById('hsc-select-all');"
                          " return [a.checked, a.indeterminate]; }") == [True, False]

    def test_decocher_tout_puis_recocher_tout(self, fiche):
        p = self._proposer(fiche)
        p.uncheck("#hsc-select-all")
        assert self._cases(p) == [False, False, False]
        assert p.eval_on_selector_all(f"{self.OV} #hscProposalsBody tr.unchecked", "l => l.length") == 3
        p.check("#hsc-select-all")
        assert self._cases(p) == [True, True, True]

    def test_enregistrer_ecrit_les_hsc_cochees(self, app, fiche):
        from Code.models.models import Softskill
        p = self._proposer(fiche)
        p.click(f"{self.OV} #hscProposalsBody tr:nth-child(3) td.col-habilete")
        p.click(f"{self.OV} #validateHSCBtn")
        p.wait_for_selector(self.OV, state="hidden")
        with app.app_context():
            db.session.expire_all()
            lignes = {s.habilete: (s.niveau, s.justification)
                      for s in Softskill.query.filter_by(activity_id=fiche.aid)}
        assert lignes == {"Autonomie": ("3 (Maîtrise)", "Seul de nuit"),
                          "Coopération": ("4 (Expertise)", "Chef d'équipe")}

    def test_une_hsc_deja_presente_est_mise_a_jour_pas_doublee(self, app, fiche):
        """« Coopération » existe dans le décor (niveau 2) : la proposition la remplace."""
        from Code.models.models import Softskill
        p = self._proposer(fiche)
        p.click(f"{self.OV} #validateHSCBtn")
        p.wait_for_selector(self.OV, state="hidden")
        with app.app_context():
            db.session.expire_all()
            coop = Softskill.query.filter_by(activity_id=fiche.aid, habilete="Coopération").all()
        assert len(coop) == 1 and coop[0].niveau == "4 (Expertise)"

    def test_la_liste_de_la_fiche_se_rafraichit(self, fiche):
        p = self._proposer(fiche)
        p.click(f"{self.OV} #validateHSCBtn")
        fiche.attendre("aid => document.getElementById('softskills-list-' + aid)"
                       ".textContent.includes('Autonomie')", fiche.aid)

    def test_rien_de_coche_alerte(self, fiche):
        p = self._proposer(fiche)
        attendu = _libelle(p, "select_one_hsc", "Veuillez sélectionner au moins une HSC.")
        p.uncheck("#hsc-select-all")
        p.click(f"{self.OV} #validateHSCBtn")
        assert fiche.alerte() == attendu
        assert fiche.ecritures("/softskills") == []

    def test_reponse_sans_proposals_alerte(self, fiche):
        fiche.pannes[("POST", "/propose_softskills/propose")] = (200, {"rien": 1})
        p = fiche.ouvrir("softskills")
        attendu = _libelle(p, "err_bad_response", "Réponse inattendue : proposals manquant.")
        p.click(f"#softskills-{fiche.aid} button[data-propose-type='hsc']")
        assert fiche.alerte() == attendu
        assert not _visible(p, self.OV)

    def test_erreur_metier_de_l_ia_est_montree(self, fiche):
        fiche.pannes[("POST", "/propose_softskills/propose")] = (200, {"error": "quota dépassé"})
        p = fiche.ouvrir("softskills")
        prefixe = _libelle(p, "err_generic", "Erreur de proposition :")
        p.click(f"#softskills-{fiche.aid} button[data-propose-type='hsc']")
        assert fiche.alerte() == f"{prefixe} quota dépassé"

    def test_statut_http_en_echec_alerte_le_prefixe(self, fiche):
        fiche.pannes[("POST", "/propose_softskills/propose")] = (500, {"error": "x"})
        p = fiche.ouvrir("softskills")
        prefixe = _libelle(p, "err_generic", "Erreur de proposition :")
        p.click(f"#softskills-{fiche.aid} button[data-propose-type='hsc']")
        assert fiche.alerte() == prefixe

    def test_details_introuvables_alerte(self, fiche):
        fiche.pannes[("GET", f"/activities/{fiche.aid}/details")] = (500, {"error": "x"})
        p = fiche.ouvrir("softskills")
        attendu = _libelle(p, "err_fetch_details",
                           "Impossible de récupérer les détails de l'activité (voir console).")
        p.click(f"#softskills-{fiche.aid} button[data-propose-type='hsc']")
        assert fiche.alerte() == attendu

    def test_annuler_et_croix_ferment_sans_ecrire(self, fiche):
        p = self._proposer(fiche)
        p.click(f"{self.OV} #cancelHSCBtn")
        assert not _visible(p, self.OV)
        p.click(f"#softskills-{fiche.aid} button[data-propose-type='hsc']")
        p.wait_for_selector(self.OV, state="visible")
        p.click(f"{self.OV} #closeHSCModalBtn")
        assert not _visible(p, self.OV)
        assert fiche.ecritures("/softskills") == []

    def test_une_habilete_balisee_reste_du_texte(self, app, fiche):
        from Code.models.models import Softskill
        p = self._proposer(fiche, [{"habilete": "<i>Tact</i> & \"écoute\"",
                                    "niveau": "2 (Acquisition)", "justification": "l'équipe"}])
        assert p.query_selector(f"{self.OV} td.col-habilete i") is None
        p.click(f"{self.OV} #validateHSCBtn")
        p.wait_for_selector(self.OV, state="hidden")
        with app.app_context():
            db.session.expire_all()
            s = Softskill.query.filter_by(activity_id=fiche.aid,
                                          habilete="<i>Tact</i> & \"écoute\"").one()
            assert s.justification == "l'équipe"

    def test_ia_sans_cle_propose_un_repli_et_previent(self, fiche):
        """Vraie route : repli générique + pop-up « IA indisponible »."""
        p = fiche.ouvrir("softskills")
        p.click(f"#softskills-{fiche.aid} button[data-propose-type='hsc']")
        p.wait_for_selector(self.OV, state="visible")
        assert p.eval_on_selector_all(f"{self.OV} #hscProposalsBody tr", "l => l.length") > 0
        assert "Paramètres" in p.inner_text(".oq-alert-msg")


# ═══════════════════════════════════════════════════════════════════════════
#  TRADUIRE MES SOFT SKILLS (translate_softskills.js)
# ═══════════════════════════════════════════════════════════════════════════

class TestTraduireSoftSkills:

    OV = "#translateSoftskillsOverlay"
    REP = [{"habilete": "Gestion du stress", "niveau": "3 (Maîtrise)", "justification": "Urgences"},
           {"habilete": "Communication", "niveau": "2 (Acquisition)", "justification": ""}]

    def _ouvrir(self, fiche):
        p = fiche.ouvrir("softskills")
        p.click(f"#softskills-{fiche.aid} button[onclick^='openTranslateSoftskillsModal']")
        return p

    def _traduire(self, fiche, texte="calme sous pression, bon relationnel"):
        fiche.pannes.setdefault(("POST", "/translate_softskills/translate"),
                                (200, {"proposals": self.REP}))
        p = self._ouvrir(fiche)
        p.fill("#translateSoftskillsInput", texte)
        p.click("#translateSubmitBtn")
        return p

    def test_le_bouton_ouvre_la_fenetre_vierge(self, fiche):
        p = self._ouvrir(fiche)
        assert _visible(p, self.OV)
        assert p.input_value("#translateSoftskillsInput") == ""
        assert _visible(p, "#translateInputView")
        assert not _visible(p, "#translateResultsView")
        assert fiche.erreurs == []

    def test_saisie_vide_alerte_sans_requete(self, fiche):
        p = self._ouvrir(fiche)
        attendu = _libelle(p, "translate_err_input",
                           "Veuillez saisir vos soft skills dans le champ prévu.")
        p.fill("#translateSoftskillsInput", "   ")
        p.click("#translateSubmitBtn")
        assert fiche.alerte() == attendu
        assert not [r for r in fiche.requetes if "translate" in r[1]]

    def test_la_saisie_et_le_contexte_partent_vers_l_ia(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        corps = [r[2] for r in fiche.requetes if r[1] == "/translate_softskills/translate"][0]
        assert corps["user_input"] == "calme sous pression, bon relationnel"
        assert corps["activity_data"]["name"].startswith("Activité T205")
        assert set(corps["activity_data"]) == {"name", "tasks", "constraints", "outgoing"}

    def test_les_resultats_remplacent_la_saisie(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        assert not _visible(p, "#translateInputView")
        hab = p.eval_on_selector_all("#translateResultsBody td.col-habilete",
                                     "l => l.map(e => e.textContent)")
        assert hab == ["Gestion du stress", "Communication"]
        assert p.inner_text("#translateSubmitBtn").strip() == _libelle(
            p, "save_selection", "Enregistrer la sélection")

    def test_enregistrer_ecrit_la_selection_et_ferme(self, app, fiche):
        from Code.models.models import Softskill
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        p.click("#translateResultsBody tr:nth-child(2) td.col-habilete")
        p.click("#translateSubmitBtn")
        p.wait_for_selector(self.OV, state="hidden")
        assert _lignes(app, Softskill, fiche.aid, "habilete") == ["Coopération", "Gestion du stress"]
        assert p.evaluate("window.translateSoftskillsActivityId") is None

    def test_la_fiche_affiche_la_hsc_traduite(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        p.click("#translateSubmitBtn")
        fiche.attendre("aid => document.getElementById('softskills-list-' + aid)"
                       ".textContent.includes('Gestion du stress')", fiche.aid)

    def test_tout_decocher_puis_enregistrer_alerte(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        attendu = _libelle(p, "select_one_hsc", "Veuillez sélectionner au moins une HSC.")
        p.uncheck("#translate-select-all")
        assert p.eval_on_selector_all("#translateResultsBody tr.unchecked", "l => l.length") == 2
        p.click("#translateSubmitBtn")
        assert fiche.alerte() == attendu
        assert fiche.ecritures("/softskills") == []

    def test_selection_partielle_rend_tout_cocher_indetermine(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        p.click("#translateResultsBody tr:nth-child(1) td.col-justification")
        assert p.evaluate("() => { const a = document.getElementById('translate-select-all');"
                          " return [a.checked, a.indeterminate]; }") == [False, True]

    def test_aucune_hsc_renvoyee_affiche_l_erreur_et_retour(self, fiche):
        fiche.pannes[("POST", "/translate_softskills/translate")] = (200, {"proposals": []})
        p = self._traduire(fiche)
        attendu = _libelle(p, "translate_err_none", "L'IA n'a renvoyé aucune HSC.")
        p.wait_for_selector("#translateResultsView p")
        assert p.inner_text("#translateResultsView p") == attendu
        assert p.inner_text("#translateSubmitBtn").strip() == _libelle(p, "translate_back", "Retour")

    def test_retour_rend_la_saisie_intacte_et_relance(self, fiche):
        fiche.pannes[("POST", "/translate_softskills/translate")] = (200, {"error": "quota"})
        p = self._traduire(fiche, "patience")
        p.wait_for_selector("#translateResultsView p")
        assert p.inner_text("#translateResultsView p") == "quota"
        p.click("#translateSubmitBtn")
        assert _visible(p, "#translateInputView")
        assert p.input_value("#translateSoftskillsInput") == "patience"
        fiche.pannes[("POST", "/translate_softskills/translate")] = (200, {"proposals": self.REP})
        p.click("#translateSubmitBtn")
        p.wait_for_selector("#translateResultsBody")

    def test_statut_http_en_echec_est_affiche(self, fiche):
        fiche.pannes[("POST", "/translate_softskills/translate")] = (502, {"error": "x"})
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsView p")
        assert "translate_softskills/translate" in p.inner_text("#translateResultsView p")

    def test_contexte_introuvable_n_appelle_pas_l_ia(self, fiche):
        fiche.pannes[("GET", f"/activities/{fiche.aid}/details")] = (404, {"error": "x"})
        p = self._traduire(fiche)
        attendu = _libelle(p, "translate_err_context",
                           "Erreur lors de la récupération du contexte de l'activité.")
        p.wait_for_selector("#translateResultsView p")
        assert p.inner_text("#translateResultsView p") == attendu
        assert not [r for r in fiche.requetes if "translate" in r[1]]

    def test_rouvrir_apres_resultats_revient_a_la_saisie_vierge(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        p.click(f"{self.OV} .modal-close-btn-propose")
        assert not _visible(p, self.OV)
        p.click(f"#softskills-{fiche.aid} button[onclick^='openTranslateSoftskillsModal']")
        assert _visible(p, "#translateInputView")
        assert not _visible(p, "#translateResultsView")
        assert p.inner_text("#translateResultsView") == ""
        assert p.input_value("#translateSoftskillsInput") == ""

    def test_annuler_oublie_l_activite_et_rend_la_soumission_inerte(self, fiche):
        p = self._ouvrir(fiche)
        p.click(f"{self.OV} .btn-modal-secondary-propose")
        assert not _visible(p, self.OV)
        p.evaluate("submitSoftskillsTranslation()")
        assert not [r for r in fiche.requetes if "translate" in r[1]]

    def test_les_resultats_balises_restent_du_texte(self, fiche):
        fiche.pannes[("POST", "/translate_softskills/translate")] = (
            200, {"proposals": [{"habilete": "<img src=x onerror=window.PWN=1>",
                                 "niveau": "1"}]})
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody")
        assert p.query_selector("#translateResultsBody img") is None
        assert p.evaluate("window.PWN") is None


# ═══════════════════════════════════════════════════════════════════════════
#  DISPATCHER (propose_from_file.js : dispatchPropose / mode)
# ═══════════════════════════════════════════════════════════════════════════

class TestDispatcherDeProposition:

    def test_mode_standard_par_defaut_et_boutons_violets(self, fiche):
        p = fiche.ouvrir("softskills")
        assert p.evaluate("getDcpMode()") == "standard"
        cls = p.get_attribute(f"#softskills-{fiche.aid} button[data-propose-type='hsc']", "class")
        assert "btn-modal-primary-propose" in cls and "btn-propose-from-file" not in cls

    def test_mode_fichier_repeint_les_boutons(self, fiche):
        p = fiche.ouvrir("softskills")
        p.evaluate("setDcpMode('file')")
        bouton = f"#softskills-{fiche.aid} button[data-propose-type='hsc']"
        assert "btn-propose-from-file" in p.get_attribute(bouton, "class")
        assert p.get_attribute(f"{bouton} i", "class") == "fa-solid fa-file-lines"
        p.evaluate("setDcpMode('standard')")
        assert p.get_attribute(f"{bouton} i", "class") == "fa-solid fa-sparkles"

    def test_le_mode_survit_au_rechargement(self, fiche):
        p = fiche.ouvrir("softskills")
        p.evaluate("setDcpMode('file')")
        p = fiche.ouvrir("softskills")
        assert p.evaluate("getDcpMode()") == "file"
        assert "btn-propose-from-file" in p.get_attribute(
            f"#softskills-{fiche.aid} button[data-propose-type='hsc']", "class")

    def test_mode_fichier_n_appelle_pas_l_ia_standard(self, fiche):
        p = fiche.ouvrir("softskills")
        p.evaluate("setDcpMode('file')")
        appels = p.evaluate("""() => { const c = [];
            window.proposeFromFileHSC = id => c.push(['file', id]);
            window.fetchActivityDetailsForPropose = id => c.push(['std', id]);
            return c; }""")
        assert appels == []
        p.evaluate("dispatchPropose('hsc', 'X')")
        # dispatchPropose capture ses fonctions « fichier » à la définition :
        # c'est la VRAIE proposeFromFileHSC qui part, pas l'espion.
        assert not [r for r in fiche.requetes if r[1] == "/propose_softskills/propose"]

    def test_type_inconnu_ne_fait_rien(self, fiche):
        p = fiche.ouvrir("softskills")
        avant = len(fiche.requetes)
        p.evaluate("dispatchPropose('inconnu', 1)")
        p.wait_for_timeout(100)
        assert fiche.requetes[avant:] == [] and fiche.erreurs == []
        assert p.query_selector(".modal-overlay-propose[style*='flex']") is None

    def test_aptitudes_en_mode_standard_ouvre_la_fenetre_des_aptitudes(self, fiche):
        p = fiche.ouvrir("skills")
        appel = p.evaluate("""() => new Promise(ok => {
            window.showProposedAptitudes = id => ok(String(id));
            dispatchPropose('aptitudes', 42); })""")
        assert appel == "42"


# ═══════════════════════════════════════════════════════════════════════════
#  propose_savoirs.js — fenêtre « savoirs seuls » (sans bouton dans la fiche)
# ═══════════════════════════════════════════════════════════════════════════

class TestProposerSavoirsSeuls:
    """Son bouton est commenté dans activity_savoirs.html : le script reste
    chargé et ses fonctions globales appelables. On les pilote directement."""

    OV = "#proposeSavoirsModalOverlay"

    def _ouvrir(self, fiche, propositions):
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (200, {"proposals": propositions})
        p = fiche.ouvrir("skills")
        p.evaluate("aid => fetchActivityDetailsForSavoirs(aid)", fiche.aid)
        p.wait_for_selector(self.OV, state="visible")
        return p

    def test_la_fenetre_liste_les_propositions_cochees(self, fiche):
        p = self._ouvrir(fiche, ["Lire une norme", "Connaître l'ISO 9001"])
        assert p.eval_on_selector_all(f"{self.OV} li span", "l => l.map(e => e.textContent)") == [
            "Lire une norme", "Connaître l'ISO 9001"]
        assert p.eval_on_selector_all(f"{self.OV} input", "l => l.every(c => c.checked)")

    def test_enregistrer_garde_les_apostrophes_et_guillemets_intacts(self, app, fiche):
        from Code.models.models import Savoir
        p = self._ouvrir(fiche, ["Connaître l'ISO 9001", 'Le "guide" & la norme'])
        p.click(f"{self.OV} #validateProposedSavoirsBtn")
        p.wait_for_selector(self.OV, state="hidden")
        assert _lignes(app, Savoir, fiche.aid) == [
            "Connaître l'ISO 9001", 'Le "guide" & la norme', "Lire un plan"]

    def test_une_proposition_balisee_reste_du_texte(self, fiche):
        p = self._ouvrir(fiche, ["<img src=x onerror=window.PWN=1>Norme"])
        assert p.query_selector(f"{self.OV} li img") is None
        assert p.evaluate("window.PWN") is None
        assert p.inner_text(f"{self.OV} li span") == "<img src=x onerror=window.PWN=1>Norme"

    def test_rien_de_coche_alerte(self, fiche):
        p = self._ouvrir(fiche, ["A"])
        attendu = _libelle(p, "select_one", "Veuillez sélectionner au moins une proposition.")
        p.uncheck(f"{self.OV} input")
        p.click(f"{self.OV} #validateProposedSavoirsBtn")
        assert fiche.alerte() == attendu
        assert fiche.ecritures("/savoirs") == []

    def test_annuler_ferme_sans_ecrire(self, fiche):
        p = self._ouvrir(fiche, ["A"])
        p.click(f"{self.OV} #cancelProposedSavoirsBtn")
        assert not _visible(p, self.OV)
        assert fiche.ecritures("/savoirs") == []

    def test_erreur_de_l_ia_est_montree(self, fiche):
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (200, {"error": "quota"})
        p = fiche.ouvrir("skills")
        prefixe = _libelle(p, "err_generic", "Erreur de proposition :")
        p.evaluate("aid => fetchActivityDetailsForSavoirs(aid)", fiche.aid)
        assert fiche.alerte() == f"{prefixe} quota"

    def test_reponse_sans_liste_alerte(self, fiche):
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (200, {"proposals": "x"})
        p = fiche.ouvrir("skills")
        attendu = _libelle(p, "err_no_proposals", "Aucune proposition retournée.")
        p.evaluate("aid => fetchActivityDetailsForSavoirs(aid)", fiche.aid)
        assert fiche.alerte() == attendu
