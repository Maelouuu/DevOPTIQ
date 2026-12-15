# -*- coding: utf-8 -*-
"""Les assistants IA de la fiche activité, EXÉCUTÉS dans un vrai navigateur.

`propose_softskills.js`, `propose_savoirs_faires.js`, `propose_savoirs.js` et
`translate_softskills.js` n'avaient jamais tourné dans la suite : seules leurs
routes Flask étaient appelées. Ce sont pourtant eux qui fabriquent la modale,
lisent les cases cochées et écrivent en base — c'est là qu'une apostrophe peut
se perdre ou qu'une fonction absente fait échouer un enregistrement réussi.

Le banc est celui de `test_205` (chaque requête de Chromium servie par un
client Flask de test dédié). Les réponses de l'IA sont SIMULÉES par le banc
(`pannes` sert aussi de bouchon 200) : on teste le script, pas le modèle.

⚠️ Données jetables : la carto dédiée de `test_205`, supprimée après chaque test.
"""
import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import navigateur  # noqa: F401
from tests.test_205_fiche_activite_executee import (  # noqa: F401  (fixtures)
    _lignes, decor, fiche)

pytestmark = pytest.mark.activities

HSC = [
    {"habilete": "Sens de l'écoute", "niveau": "3 (Maîtrise)",
     "justification": "Clients \"exigeants\""},
    {"habilete": "<b>Rigueur</b>", "niveau": "2 (Acquisition)",
     "justification": "Contrôle < 1 %"},
]


def _hsc(app, aid):
    from Code.models.models import Softskill
    with app.app_context():
        db.session.expire_all()
        return sorted((s.habilete, s.niveau, s.justification or "")
                      for s in Softskill.query.filter_by(activity_id=aid))


def _visible(p, sel):
    return p.evaluate(
        "s => { const e = document.querySelector(s);"
        " return !!e && getComputedStyle(e).display !== 'none'; }", sel)


# ═══════════════════════════════════════════════════════════════════════════
#  PROPOSER DES HSC  (propose_softskills.js)
# ═══════════════════════════════════════════════════════════════════════════

class TestProposerHSC:

    def _ouvrir(self, fiche, reponse=None, statut=200):
        fiche.pannes[("POST", "/propose_softskills/propose")] = (
            statut, {"proposals": HSC} if reponse is None else reponse)
        p = fiche.ouvrir("softskills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='hsc']")
        return p

    def _attendre_modale(self, fiche):
        fiche.attendre("() => { const o = document.getElementById("
                       "'proposeHSCModalOverlay'); return o && o.style.display === 'flex'; }")

    def test_le_bouton_ouvre_la_modale_avec_une_ligne_par_proposition(self, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        assert p.locator("#hscProposalsBody tr").count() == 2
        assert fiche.erreurs == []

    def test_l_ia_recoit_les_details_de_l_activite(self, fiche, decor):
        self._ouvrir(fiche)
        self._attendre_modale(fiche)
        envoi = fiche.ecritures("/propose_softskills/propose")[0][2]
        assert envoi["id"] == decor["aid"]
        assert envoi["name"].startswith("Activité T205")

    def test_le_html_des_propositions_est_affiche_comme_du_texte(self, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        assert p.locator("#hscProposalsBody b").count() == 0
        assert p.inner_text("#hscProposalsBody tr:nth-child(2) .col-habilete") == "<b>Rigueur</b>"

    def test_le_badge_porte_le_chiffre_du_niveau(self, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        assert p.locator("#hscProposalsBody tr:first-child .badge-niveau-3").count() == 1
        assert p.locator("#hscProposalsBody tr:nth-child(2) .badge-niveau-2").count() == 1

    def test_enregistrer_ecrit_toutes_les_propositions_a_l_identique(self, app, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.click("#validateHSCBtn")
        fiche.attendre("() => document.getElementById('proposeHSCModalOverlay')"
                       ".style.display === 'none'")
        fiche.attendre("() => document.querySelectorAll('[id^=softskill-display-]').length >= 3")
        assert _hsc(app, fiche.aid) == sorted([
            ("<b>Rigueur</b>", "2 (Acquisition)", "Contrôle < 1 %"),
            ("Coopération", "2 (Acquisition)", "Travail en binôme"),
            ("Sens de l'écoute", "3 (Maîtrise)", 'Clients "exigeants"'),
        ])

    def test_la_liste_affiche_les_nouvelles_hsc_apres_enregistrement(self, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.click("#validateHSCBtn")
        fiche.attendre("() => document.getElementById('softskills-list-%d')"
                       ".textContent.includes(\"Sens de l'écoute\")" % fiche.aid)
        assert fiche.erreurs == []

    def test_cliquer_une_ligne_la_decoche_et_elle_n_est_pas_ecrite(self, app, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.click("#hscProposalsBody tr:nth-child(2) .col-justification")
        assert p.evaluate("document.querySelector('#hsc-select-all').indeterminate")
        assert "unchecked" in p.get_attribute("#hscProposalsBody tr:nth-child(2)", "class")
        p.click("#validateHSCBtn")
        fiche.attendre("() => document.getElementById('proposeHSCModalOverlay')"
                       ".style.display === 'none'")
        noms = [h[0] for h in _hsc(app, fiche.aid)]
        assert "Sens de l'écoute" in noms and "<b>Rigueur</b>" not in noms

    def test_recliquer_la_ligne_la_recoche_et_tout_selectionner_revient(self, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.click("#hscProposalsBody tr:first-child .col-habilete")
        p.click("#hscProposalsBody tr:first-child .col-habilete")
        etat = p.evaluate("() => { const s = document.querySelector('#hsc-select-all');"
                          " return [s.checked, s.indeterminate]; }")
        assert etat == [True, False]

    def test_tout_deselectionner_puis_enregistrer_alerte_sans_ecrire(self, app, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.click("#hsc-select-all")
        assert p.locator("#hscProposalsBody tr.unchecked").count() == 2
        p.click("#validateHSCBtn")
        assert fiche.alerte() == "Veuillez sélectionner au moins une HSC."
        assert fiche.ecritures("/softskills/add") == []
        assert [h[0] for h in _hsc(app, fiche.aid)] == ["Coopération"]

    def test_une_hsc_deja_presente_est_mise_a_jour_sans_doublon(self, app, fiche):
        p = self._ouvrir(fiche, {"proposals": [
            {"habilete": "coopération", "niveau": "4 (Expertise)",
             "justification": "Animation d'équipe"}]})
        self._attendre_modale(fiche)
        p.click("#validateHSCBtn")
        fiche.attendre("() => document.getElementById('proposeHSCModalOverlay')"
                       ".style.display === 'none'")
        fiche.attendre("() => document.getElementById('softskills-list-%d')"
                       ".textContent.includes('Expertise')" % fiche.aid)
        assert _hsc(app, fiche.aid) == [
            ("coopération", "4 (Expertise)", "Animation d'équipe")]

    @pytest.mark.parametrize("bouton", ["#cancelHSCBtn", "#closeHSCModalBtn"])
    def test_annuler_ou_fermer_ne_rien_ecrit(self, fiche, bouton):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.click(bouton)
        assert not _visible(p, "#proposeHSCModalOverlay")
        assert fiche.ecritures("/softskills/add") == []

    def test_un_clic_sur_le_fond_ferme_la_modale(self, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.mouse.click(5, 5)
        assert not _visible(p, "#proposeHSCModalOverlay")

    def test_un_clic_dans_la_modale_ne_la_ferme_pas(self, fiche):
        p = self._ouvrir(fiche)
        self._attendre_modale(fiche)
        p.click("#proposeHSCModal .modal-header-propose h3")
        assert _visible(p, "#proposeHSCModalOverlay")

    def test_une_erreur_renvoyee_par_l_ia_est_montree(self, fiche):
        self._ouvrir(fiche, {"error": "quota dépassé"})
        assert fiche.alerte() == "Erreur de proposition : quota dépassé"

    def test_une_reponse_sans_propositions_est_signalee(self, fiche):
        self._ouvrir(fiche, {"rien": 1})
        assert fiche.alerte() == "Réponse inattendue : « proposals » manquant."

    def test_un_refus_http_est_signale_sans_ouvrir_la_modale(self, fiche):
        p = self._ouvrir(fiche, {"error": "x"}, statut=500)
        assert fiche.alerte().startswith("Erreur de proposition")
        assert p.locator("#proposeHSCModalOverlay").count() == 0

    def test_details_introuvables_alertent_sans_appeler_l_ia(self, fiche):
        fiche.pannes[("GET", f"/activities/{fiche.aid}/details")] = (404, {})
        self._ouvrir(fiche)
        assert fiche.alerte().startswith("Impossible de récupérer les détails")
        assert fiche.ecritures("/propose_softskills") == []

    def test_sans_cle_ia_la_route_reelle_propose_des_hsc_generiques(self, app, fiche):
        """Pas de bouchon : la vraie route, sans clé, répond 200 et un repli."""
        p = fiche.ouvrir("softskills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='hsc']")
        self._attendre_modale(fiche)
        assert p.locator("#hscProposalsBody tr").count() >= 1
        assert "sans IA" in p.inner_text("#hscProposalsBody")


# ═══════════════════════════════════════════════════════════════════════════
#  PROPOSER SAVOIR-FAIRE ET SAVOIRS  (propose_savoirs_faires.js)
# ═══════════════════════════════════════════════════════════════════════════

class TestProposerSavoirFaire:

    SF = ["Régler l'outil", 'Tracer un "gabarit"']
    SV = ["Connaître la norme <ISO>"]

    def _ouvrir(self, fiche, sf=None, sv=None):
        fiche.pannes[("POST", "/propose_savoir_faires/propose")] = (
            200, {"proposals": self.SF if sf is None else sf})
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (
            200, {"proposals": self.SV if sv is None else sv})
        p = fiche.ouvrir("skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='sf']")
        fiche.attendre("() => { const o = document.getElementById("
                       "'proposeSavoirsFairesModalOverlay');"
                       " return o && o.style.display === 'flex'; }")
        return p

    def test_la_modale_montre_les_deux_colonnes(self, fiche):
        p = self._ouvrir(fiche)
        assert p.locator("#sfList input[data-type='sf']").count() == 2
        assert p.locator("#sList input[data-type='s']").count() == 1
        assert p.inner_text("#sList li span") == "Connaître la norme <ISO>"
        assert fiche.erreurs == []

    def test_les_savoirs_sont_demandes_en_connaissant_les_savoir_faire(self, fiche, decor):
        self._ouvrir(fiche)
        envoi = fiche.ecritures("/propose_savoirs/propose")[0][2]
        assert envoi["savoir_faires"] == self.SF
        assert envoi["id"] == decor["aid"]

    def test_enregistrer_ecrit_savoir_faire_en_lot_et_savoirs_un_par_un(self, app, fiche):
        from Code.models.models import Savoir, SavoirFaire
        p = self._ouvrir(fiche)
        p.click("#proposeSavoirsFairesModal #validateBtn")
        fiche.attendre("() => document.getElementById('proposeSavoirsFairesModalOverlay')"
                       ".style.display === 'none'")
        lots = fiche.ecritures("/savoir_faires/add")
        assert len(lots) == 1 and lots[0][2]["savoir_faires"] == self.SF
        assert _lignes(app, SavoirFaire, fiche.aid) == sorted(
            ["Souder à l'arc"] + self.SF)
        assert _lignes(app, Savoir, fiche.aid) == sorted(
            ["Lire un plan", "Connaître la norme <ISO>"])

    def test_l_ecran_est_rafraichi_apres_enregistrement(self, fiche):
        p = self._ouvrir(fiche)
        p.click("#proposeSavoirsFairesModal #validateBtn")
        fiche.attendre("() => document.getElementById('sf-sv-body-%d')"
                       ".textContent.includes(\"Régler l'outil\")" % fiche.aid)
        assert "Connaître la norme <ISO>" in p.inner_text(f"#sf-sv-body-{fiche.aid}")

    def test_seules_les_cases_cochees_sont_ecrites(self, app, fiche):
        from Code.models.models import Savoir, SavoirFaire
        p = self._ouvrir(fiche)
        p.uncheck("#sfList li:nth-child(2) input")
        p.uncheck("#sList input")
        p.click("#proposeSavoirsFairesModal #validateBtn")
        fiche.attendre("() => document.getElementById('proposeSavoirsFairesModalOverlay')"
                       ".style.display === 'none'")
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Régler l'outil", "Souder à l'arc"]
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan"]
        assert fiche.ecritures("/savoirs/add") == []

    def test_rien_de_coche_alerte_sans_ecrire(self, fiche):
        p = self._ouvrir(fiche)
        for cb in p.locator("#proposeSavoirsFairesModal input[type=checkbox]").all():
            cb.uncheck()
        p.click("#proposeSavoirsFairesModal #validateBtn")
        assert fiche.alerte() == "Aucun élément sélectionné."
        assert fiche.ecritures("/savoir") == []

    def test_listes_vides_affichent_aucune_proposition(self, fiche):
        p = self._ouvrir(fiche, sf=[], sv=[])
        assert p.inner_text("#sfList") == "Aucune proposition"
        assert p.inner_text("#sList") == "Aucune proposition"

    def test_un_refus_sur_les_savoir_faire_n_empeche_pas_les_savoirs(self, fiche):
        fiche.pannes[("POST", "/propose_savoir_faires/propose")] = (500, {"error": "x"})
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (200, {"proposals": self.SV})
        p = fiche.ouvrir("skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='sf']")
        fiche.attendre("() => !!document.querySelector('#sList input')")
        assert p.inner_text("#sfList") == "Aucune proposition"
        assert fiche.ecritures("/propose_savoirs/propose")[0][2]["savoir_faires"] == []

    def test_lot_refuse_bascule_sur_l_ajout_unitaire(self, fiche):
        p = self._ouvrir(fiche, sv=[])
        fiche.pannes[("POST", "/savoir_faires/add")] = (400, {"error": "lot"})
        p.click("#proposeSavoirsFairesModal #validateBtn")
        fiche.attendre("() => document.getElementById('proposeSavoirsFairesModalOverlay')"
                       ".style.display === 'none'")
        envois = [r[2] for r in fiche.ecritures("/savoir_faires/add")]
        assert envois[0]["savoir_faires"] == self.SF
        assert sorted(e["description"] for e in envois[1:]) == sorted(self.SF)

    @pytest.mark.parametrize("bouton", ["#cancelBtn", "#closeSFModalBtn"])
    def test_annuler_ou_fermer_ne_rien_ecrit(self, fiche, bouton):
        p = self._ouvrir(fiche)
        p.click(f"#proposeSavoirsFairesModal {bouton}")
        assert not _visible(p, "#proposeSavoirsFairesModalOverlay")
        assert fiche.ecritures("/savoir") == []

    def test_details_introuvables_alertent(self, fiche):
        fiche.pannes[("GET", f"/activities/{fiche.aid}/details")] = (404, {})
        p = fiche.ouvrir("skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='sf']")
        assert fiche.alerte().startswith("Impossible de récupérer les détails")

    def test_en_mode_fichier_le_bouton_passe_par_le_fichier_de_reference(self, fiche):
        """Même modale, mais alimentée par /propose_from_file au lieu de l'IA."""
        fiche.pannes[("POST", "/propose_from_file/propose_sf")] = (
            200, {"proposals_sf": ["Lire la fiche"], "proposals_s": []})
        p = fiche.ouvrir("skills")
        p.evaluate("localStorage.setItem('propose_mode', 'file')")
        try:
            p.click(f"#content-{fiche.aid} button[data-propose-type='sf']")
            p.wait_for_selector("#sfList input[data-type='sf']")
            assert p.inner_text("#sfList") == "Lire la fiche"
            assert fiche.ecritures("/propose_from_file/propose_sf")[0][2] == {
                "activity_id": str(fiche.aid)}
            assert fiche.ecritures("/propose_savoir_faires") == []
        finally:
            p.evaluate("localStorage.removeItem('propose_mode')")


# ═══════════════════════════════════════════════════════════════════════════
#  PROPOSER DES SAVOIRS SEULS  (propose_savoirs.js — pas de bouton à l'écran)
# ═══════════════════════════════════════════════════════════════════════════

class TestProposerSavoirsSeuls:
    """Le bouton est commenté dans `activity_savoirs.html`, mais le script est
    chargé et sa fonction publique : on l'appelle comme le ferait un bouton."""

    def _ouvrir(self, fiche, reponse):
        fiche.pannes[("POST", "/propose_savoirs/propose")] = (200, reponse)
        p = fiche.ouvrir("skills")
        p.evaluate(f"fetchActivityDetailsForSavoirs({fiche.aid})")
        return p

    def _modale(self, fiche):
        fiche.attendre("() => { const o = document.getElementById("
                       "'proposeSavoirsModalOverlay');"
                       " return o && o.style.display === 'flex'; }")

    def test_la_modale_liste_les_propositions_cochees(self, fiche):
        p = self._ouvrir(fiche, {"proposals": ["Lire un devis", "Connaître l'ISO"]})
        self._modale(fiche)
        assert p.locator("#proposedSavoirsList input:checked").count() == 2

    def test_le_html_d_une_proposition_n_est_pas_interprete(self, fiche):
        p = self._ouvrir(fiche, {"proposals": ["<img src=x onerror=window.__xss=1>Norme"]})
        self._modale(fiche)
        assert p.locator("#proposedSavoirsList img").count() == 0
        assert p.evaluate("window.__xss") is None
        assert "<img" in p.inner_text("#proposedSavoirsList")

    def test_une_apostrophe_est_enregistree_telle_quelle(self, app, fiche):
        from Code.models.models import Savoir
        p = self._ouvrir(fiche, {"proposals": ["Connaître l'ISO 9001", 'Lire un "plan"']})
        self._modale(fiche)
        p.click("#validateProposedSavoirsBtn")
        fiche.attendre("() => document.getElementById('proposeSavoirsModalOverlay')"
                       ".style.display === 'none'")
        fiche.attendre("() => [...document.querySelectorAll('#sf-sv-body-%d .sf-text')]"
                       ".length >= 4" % fiche.aid)
        assert _lignes(app, Savoir, fiche.aid) == sorted(
            ["Connaître l'ISO 9001", 'Lire un "plan"', "Lire un plan"])

    def test_enregistrer_rafraichit_la_liste_sans_message_d_erreur(self, fiche):
        p = self._ouvrir(fiche, {"proposals": ["Lire un devis"]})
        self._modale(fiche)
        p.click("#validateProposedSavoirsBtn")
        fiche.attendre("() => document.getElementById('sf-sv-body-%d')"
                       ".textContent.includes('Lire un devis')" % fiche.aid)
        p.wait_for_timeout(150)
        assert p.locator(".oq-alert-msg").count() == 0
        assert fiche.erreurs == []

    def test_rien_de_coche_alerte(self, fiche):
        p = self._ouvrir(fiche, {"proposals": ["Lire un devis"]})
        self._modale(fiche)
        p.uncheck("#proposedSavoirsList input")
        p.click("#validateProposedSavoirsBtn")
        assert fiche.alerte() == "Veuillez sélectionner au moins une proposition."
        assert fiche.ecritures("/savoirs/add") == []

    def test_annuler_ferme_sans_ecrire(self, fiche):
        p = self._ouvrir(fiche, {"proposals": ["Lire un devis"]})
        self._modale(fiche)
        p.click("#cancelProposedSavoirsBtn")
        assert not _visible(p, "#proposeSavoirsModalOverlay")
        assert fiche.ecritures("/savoirs/add") == []

    def test_une_erreur_de_l_ia_est_montree(self, fiche):
        self._ouvrir(fiche, {"error": "clé invalide"})
        assert fiche.alerte() == "Erreur de proposition : clé invalide"

    def test_une_reponse_sans_liste_est_signalee(self, fiche):
        self._ouvrir(fiche, {"proposals": "texte"})
        assert fiche.alerte() == "Aucune proposition retournée."


# ═══════════════════════════════════════════════════════════════════════════
#  TRADUIRE DES SOFT SKILLS EN HSC  (translate_softskills.js)
# ═══════════════════════════════════════════════════════════════════════════

class TestTraduireSoftSkills:

    def _ouvrir(self, fiche, reponse=None, statut=200):
        fiche.pannes[("POST", "/translate_softskills/translate")] = (
            statut, {"proposals": HSC} if reponse is None else reponse)
        p = fiche.ouvrir("softskills")
        p.click(f"#content-{fiche.aid} button[onclick^='openTranslateSoftskillsModal']")
        return p

    def _traduire(self, fiche, texte="écoute, rigueur", **kw):
        p = self._ouvrir(fiche, **kw)
        p.fill("#translateSoftskillsInput", texte)
        p.click("#translateSubmitBtn")
        return p

    def test_le_bouton_ouvre_la_saisie_vide(self, fiche):
        p = self._ouvrir(fiche)
        assert _visible(p, "#translateSoftskillsOverlay")
        assert _visible(p, "#translateInputView")
        assert p.input_value("#translateSoftskillsInput") == ""
        assert fiche.erreurs == []

    def test_saisie_vide_alerte_sans_appeler_l_ia(self, fiche):
        p = self._ouvrir(fiche)
        p.fill("#translateSoftskillsInput", "   ")
        p.click("#translateSubmitBtn")
        assert fiche.alerte() == "Veuillez saisir vos soft skills dans le champ prévu."
        assert fiche.ecritures("/translate_softskills") == []

    def test_l_ia_recoit_la_saisie_et_le_contexte_de_l_activite(self, fiche):
        p = self._traduire(fiche, "  écoute active  ")
        p.wait_for_selector("#translateResultsBody tr")
        envoi = fiche.ecritures("/translate_softskills/translate")[0][2]
        assert envoi["user_input"] == "écoute active"
        assert envoi["activity_data"]["name"].startswith("Activité T205")
        assert set(envoi["activity_data"]) == {"name", "tasks", "constraints", "outgoing"}

    def test_les_resultats_remplacent_la_saisie(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody tr")
        assert not _visible(p, "#translateInputView")
        assert p.locator("#translateResultsBody tr").count() == 2
        assert p.locator("#translateResultsBody b").count() == 0
        assert "Enregistrer la sélection" in p.inner_text("#translateSubmitBtn")

    def test_enregistrer_ecrit_les_hsc_ferme_et_rafraichit(self, app, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody tr")
        p.click("#translateSubmitBtn")
        fiche.attendre("() => document.getElementById('translateSoftskillsOverlay')"
                       ".style.display === 'none'")
        fiche.attendre("() => document.getElementById('softskills-list-%d')"
                       ".textContent.includes(\"Sens de l'écoute\")" % fiche.aid)
        assert ("Sens de l'écoute", "3 (Maîtrise)", 'Clients "exigeants"') in _hsc(app, fiche.aid)
        assert p.evaluate("window.translateSoftskillsActivityId") is None

    def test_decocher_une_ligne_l_exclut(self, app, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody tr")
        p.click("#translateResultsBody tr:first-child .col-justification")
        assert p.evaluate("document.querySelector('#translate-select-all').indeterminate")
        p.click("#translateSubmitBtn")
        fiche.attendre("() => document.getElementById('translateSoftskillsOverlay')"
                       ".style.display === 'none'")
        noms = [h[0] for h in _hsc(app, fiche.aid)]
        assert "<b>Rigueur</b>" in noms and "Sens de l'écoute" not in noms

    def test_tout_decocher_alerte_sans_ecrire(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody tr")
        p.click("#translate-select-all")
        assert p.locator("#translateResultsBody tr.unchecked").count() == 2
        p.click("#translateSubmitBtn")
        assert fiche.alerte() == "Veuillez sélectionner au moins une HSC."
        assert fiche.ecritures("/softskills/add") == []

    def test_une_erreur_de_l_ia_est_affichee_avec_un_bouton_retour(self, fiche):
        p = self._traduire(fiche, reponse={"error": "Quota <dépassé>"})
        p.wait_for_selector("#translateResultsView p")
        assert p.inner_text("#translateResultsView p") == "Quota <dépassé>"
        assert "Retour" in p.inner_text("#translateSubmitBtn")

    def test_retour_rend_la_saisie_intacte(self, fiche):
        p = self._traduire(fiche, "écoute", reponse={"error": "x"})
        p.wait_for_selector("#translateResultsView p")
        p.click("#translateSubmitBtn")
        assert _visible(p, "#translateInputView")
        assert not _visible(p, "#translateResultsView")
        assert p.input_value("#translateSoftskillsInput") == "écoute"
        assert "Traduire" in p.inner_text("#translateSubmitBtn")

    def test_une_reponse_vide_dit_que_l_ia_n_a_rien_renvoye(self, fiche):
        p = self._traduire(fiche, reponse={"proposals": []})
        p.wait_for_selector("#translateResultsView p")
        assert p.inner_text("#translateResultsView p") == "L'IA n'a renvoyé aucune HSC."

    def test_un_refus_http_est_affiche(self, fiche):
        p = self._traduire(fiche, reponse={}, statut=500)
        p.wait_for_selector("#translateResultsView p")
        assert "non OK" in p.inner_text("#translateResultsView p")

    def test_contexte_introuvable_est_affiche(self, fiche):
        fiche.pannes[("GET", f"/activities/{fiche.aid}/details")] = (404, {})
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsView p")
        assert "contexte de l'activité" in p.inner_text("#translateResultsView p")
        assert fiche.ecritures("/translate_softskills") == []

    def test_rouvrir_apres_des_resultats_repart_de_la_saisie(self, fiche):
        p = self._traduire(fiche)
        p.wait_for_selector("#translateResultsBody tr")
        p.click("#translateModalFooter .btn-modal-secondary-propose")
        assert not _visible(p, "#translateSoftskillsOverlay")
        p.click(f"#content-{fiche.aid} button[onclick^='openTranslateSoftskillsModal']")
        assert _visible(p, "#translateInputView")
        assert p.inner_text("#translateResultsView") == ""
        assert p.input_value("#translateSoftskillsInput") == ""
        assert "Traduire" in p.inner_text("#translateSubmitBtn")

    def test_soumettre_sans_activite_ouverte_ne_fait_rien(self, fiche):
        p = fiche.ouvrir("softskills")
        p.evaluate("() => { window.translateSoftskillsActivityId = null;"
                   " submitSoftskillsTranslation(); }")
        p.wait_for_timeout(100)
        assert fiche.ecritures("/translate_softskills") == []
        assert p.locator(".oq-alert-msg").count() == 0
