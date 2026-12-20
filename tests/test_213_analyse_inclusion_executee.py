# -*- coding: utf-8 -*-
"""L'assistant « Analyse Inclusion » de la fiche (`propose_aptitudes.js`),
EXÉCUTÉ dans un vrai navigateur.

Les deux routes (`/propose_aptitudes/propose`, `/feasibility`) étaient
éprouvées côté Flask (test_22, test_122), mais les ~700 lignes du script
n'avaient jamais tourné : modale en deux étapes (scoring → faisabilité),
badges de niveau, sauvegarde du scoring en aptitudes, formulaire de profil
fonctionnel et d'aides, rendu du résultat, erreurs et retours.

Le banc est celui de `test_205` (chaque requête de Chromium servie par un
client Flask de test dédié). Les réponses de l'IA sont SIMULÉES par le banc
(`pannes` sert aussi de bouchon 200) : on teste le script, pas le modèle.

⚠️ Données jetables : la carto dédiée de `test_205`, supprimée après chaque test.
"""
import pytest

from tests.test_190_outils_page_executee import navigateur  # noqa: F401
from tests.test_205_fiche_activite_executee import (  # noqa: F401  (fixtures)
    _lignes, decor, fiche)

pytestmark = pytest.mark.aptitudes

PROPOSE = ("POST", "/propose_aptitudes/propose")
FAISA = ("POST", "/propose_aptitudes/feasibility")

SCORING = {
    "vision": {"niveau": "2 (Modéré)", "risque": "Lecture d'écrans <fins>",
               "leviers": ["Zoom", "Contraste"]},
    "auditif": {"niveau": "Faible", "risque": "Alarmes sonores",
                "leviers": ["Flash lumineux"]},
    "physique": {"haut_du_corps": "Sévère", "bas_du_corps": "1",
                 "fatigabilite": "Modérée", "risque": "Port de charges",
                 "leviers": ["Chariot"]},
    "environnemental": {"niveau": "aucun", "risque": "", "leviers": []},
    "exposition_risque": {"niveau": "3", "risque": "Machines",
                          "leviers": ["  ", "Carter"]},
    "profils_valorisables": [
        {"profil": "Malentendant", "atout_possible": "Concentration",
         "condition": "Alertes visuelles"}],
}

RESULTAT = {
    "statut": "Possible avec adaptations",
    "mesures_deja_en_place": ["Zoom écran"],
    "ajouts_recommandes": ["Flash lumineux"],
    "a_ajuster": ["Poste en hauteur"],
    "points_a_instruire": ["Fréquence des ports"],
    "risque_residuel": "Faible",
    "commentaire": "<i>RAS</i>",
}

OVERLAY = "#proposeAptitudesModalOverlay"


def _visible(p, sel):
    return p.evaluate(
        "s => { const e = document.querySelector(s);"
        " return !!e && getComputedStyle(e).display !== 'none'; }", sel)


def _ouvrir(fiche, scoring=None, statut=200):
    fiche.pannes[PROPOSE] = (statut, {"proposals": SCORING}
                             if scoring is None else scoring)
    p = fiche.ouvrir("skills")
    p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
    return p


def _scoring(fiche, **kw):
    p = _ouvrir(fiche, **kw)
    p.wait_for_selector("#apt-feasibility-btn")
    return p


def _formulaire(fiche):
    p = _scoring(fiche)
    p.click("#apt-feasibility-btn")
    p.wait_for_selector("#apt-analyze-btn")
    return p


def _resultat(fiche, reponse=None, statut=200):
    fiche.pannes[FAISA] = (statut, {"result": RESULTAT}
                           if reponse is None else reponse)
    p = _formulaire(fiche)
    p.click("#apt-analyze-btn")
    return p


# ═══════════════════════════════════════════════════════════════════════════
#  ÉTAPE 1 — SCORING
# ═══════════════════════════════════════════════════════════════════════════

class TestScoringInclusion:

    def test_le_bouton_ouvre_la_modale_sur_le_scoring(self, fiche):
        p = _scoring(fiche)
        assert _visible(p, OVERLAY)
        assert "Scoring" in p.inner_text("#apt-modal-title")
        assert p.locator(".scoring-category").count() == 5
        assert fiche.erreurs == []

    def test_l_ia_recoit_l_id_et_les_details_de_l_activite(self, fiche):
        _scoring(fiche)
        envoi = fiche.ecritures("/propose_aptitudes/propose")[0][2]
        # Le bouton passe l'id tel que le gabarit l'écrit (chaîne).
        assert str(envoi["activity_id"]) == str(fiche.aid)
        assert envoi["name"].startswith("Activité T205")

    def test_sans_details_l_ia_recoit_seulement_l_id(self, fiche):
        fiche.pannes[("GET", f"/activities/{fiche.aid}/details")] = (404, {})
        _scoring(fiche)
        envoi = fiche.ecritures("/propose_aptitudes/propose")[0][2]
        assert list(envoi) == ["activity_id"]
        assert str(envoi["activity_id"]) == str(fiche.aid)

    def test_les_badges_traduisent_les_niveaux_en_chiffre(self, fiche):
        p = _scoring(fiche)
        classes = p.eval_on_selector_all(
            ".scoring-niveau-badge", "els => els.map(e => e.className.split(' ')[1])")
        # vision 2, auditif « faible » 1, physique sévère 3 / 1 / modérée 2,
        # environnemental « aucun » 0, exposition 3
        assert classes == ["scoring-niveau-2", "scoring-niveau-1",
                           "scoring-niveau-3", "scoring-niveau-1",
                           "scoring-niveau-2", "scoring-niveau-0",
                           "scoring-niveau-3"]

    def test_le_texte_de_l_ia_est_affiche_comme_du_texte(self, fiche):
        p = _scoring(fiche)
        assert p.locator(".scoring-container fins").count() == 0
        assert "Lecture d'écrans <fins>" in p.inner_text(".scoring-container")

    def test_les_profils_valorisables_sont_listes(self, fiche):
        p = _scoring(fiche)
        assert p.inner_text(".profil-name") == "Malentendant"
        assert p.inner_text(".profil-condition") == "Alertes visuelles"

    def test_une_categorie_absente_n_est_pas_affichee(self, fiche):
        p = _scoring(fiche, scoring={"proposals": {
            "vision": SCORING["vision"]}})
        assert p.locator(".scoring-category").count() == 1
        assert p.locator(".profil-valorisable").count() == 0

    def test_un_format_en_liste_est_signale_non_reconnu(self, fiche):
        p = _ouvrir(fiche, scoring={"proposals": ["a", "b"]})
        p.wait_for_selector("#apt-modal-body p")
        assert "format de réponse n'est pas reconnu" in p.inner_text("#apt-modal-body")
        p.click("#apt-modal-footer button")
        assert not _visible(p, OVERLAY)

    def test_une_erreur_de_l_ia_est_montree_dans_la_modale(self, fiche):
        p = _ouvrir(fiche, scoring={"proposals": {}, "error": "quota dépassé"})
        p.wait_for_function("() => document.getElementById('apt-modal-body')"
                            ".textContent.includes('quota dépassé')")
        assert p.locator("#apt-feasibility-btn").count() == 0

    def test_un_refus_http_est_montre_avec_son_statut(self, fiche):
        p = _ouvrir(fiche, scoring={}, statut=500)
        p.wait_for_function("() => document.getElementById('apt-modal-body')"
                            ".textContent.includes('HTTP 500')")
        p.click("#apt-modal-footer button")
        assert not _visible(p, OVERLAY)

    def test_fermer_ne_rien_ecrit(self, app, fiche):
        from Code.models.models import Aptitude
        p = _scoring(fiche)
        p.click("#apt-close-btn")
        assert not _visible(p, OVERLAY)
        assert fiche.ecritures("/aptitudes") == []
        assert _lignes(app, Aptitude, fiche.aid) == ["Précision du geste"]

    def test_la_croix_de_l_en_tete_ferme(self, fiche):
        p = _scoring(fiche)
        p.click("#apt-close")
        assert not _visible(p, OVERLAY)

    def test_un_clic_sur_le_fond_ferme_mais_pas_dans_la_modale(self, fiche):
        p = _scoring(fiche)
        p.click("#apt-modal-title")
        assert _visible(p, OVERLAY)
        p.mouse.click(5, 5)
        assert not _visible(p, OVERLAY)

    def test_rouvrir_reutilise_la_meme_modale(self, fiche):
        p = _scoring(fiche)
        p.click("#apt-close-btn")
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        p.wait_for_selector("#apt-feasibility-btn")
        assert p.locator(OVERLAY).count() == 1
        assert fiche.ids_en_double() == []

    def test_la_delegation_data_action_ouvre_aussi_l_assistant(self, fiche):
        fiche.pannes[PROPOSE] = (200, {"proposals": SCORING})
        p = fiche.ouvrir("skills")
        p.evaluate("""aid => { const b = document.createElement('button');
            b.id = 'apt-deleg'; b.dataset.action = 'propose-aptitudes';
            b.dataset.activityId = aid; document.body.appendChild(b); }""",
                   fiche.aid)
        p.click("#apt-deleg")
        p.wait_for_selector("#apt-feasibility-btn")
        assert len(fiche.ecritures("/propose_aptitudes/propose")) >= 1

    def test_les_alias_globaux_designent_la_meme_fonction(self, fiche):
        p = fiche.ouvrir(None)
        assert p.evaluate("window.openProposeAptitudes === window.showProposedAptitudes"
                          " && window.proposeAptitudes === window.showProposedAptitudes")


# ═══════════════════════════════════════════════════════════════════════════
#  SAUVEGARDE DU SCORING → APTITUDES
# ═══════════════════════════════════════════════════════════════════════════

class TestSauvegardeDuScoring:

    def _sauver(self, fiche, scoring=None):
        p = _scoring(fiche, scoring=scoring)
        p.click("#apt-save-leviers-btn")
        p.wait_for_function("() => !document.getElementById('apt-save-leviers-btn').disabled")
        return p

    def test_une_aptitude_par_categorie_renseignee(self, app, fiche):
        from Code.models.models import Aptitude
        p = self._sauver(fiche)
        assert "5 entrées ajoutées" in p.inner_text("#apt-save-leviers-btn")
        assert _lignes(app, Aptitude, fiche.aid) == sorted([
            "Précision du geste",
            "Vision (2 (Modéré)) : Lecture d'écrans <fins>. Leviers : Zoom, Contraste",
            "Auditif (Faible) : Alarmes sonores. Leviers : Flash lumineux",
            "Environnemental (aucun)",
            "Exposition / Risque (3) : Machines. Leviers : Carter",
            "Physique (Sévère / 1 / Modérée) : Port de charges. Leviers : Chariot",
        ])

    def test_la_liste_des_aptitudes_est_rafraichie(self, fiche):
        p = self._sauver(fiche)
        fiche.attendre("aid => document.getElementById('aptitudes-container-' + aid)"
                       ".textContent.includes('Exposition / Risque (3)')", fiche.aid)
        assert fiche.ids_en_double() == []
        assert fiche.erreurs == []

    def test_les_leviers_vides_sont_ignores(self, app, fiche):
        from Code.models.models import Aptitude
        self._sauver(fiche, scoring={"proposals": {
            "vision": {"niveau": "", "risque": "", "leviers": ["", "  "]},
            "auditif": {"niveau": "", "risque": "", "leviers": [" Boucle "]}}})
        assert _lignes(app, Aptitude, fiche.aid) == [
            "Auditif. Leviers : Boucle", "Précision du geste"]

    def test_une_seule_entree_est_annoncee_au_singulier(self, fiche):
        p = self._sauver(fiche, scoring={"proposals": {
            "vision": SCORING["vision"]}})
        assert "1 entrée ajoutée" in p.inner_text("#apt-save-leviers-btn")

    def test_un_scoring_vide_n_ecrit_rien(self, app, fiche):
        from Code.models.models import Aptitude
        p = self._sauver(fiche, scoring={"proposals": {
            "vision": {"niveau": "", "risque": "", "leviers": []},
            "physique": {"leviers": []}}})
        assert fiche.ecritures("/aptitudes/add") == []
        assert "Sauvegarder le scoring" in p.inner_text("#apt-save-leviers-btn")
        assert _lignes(app, Aptitude, fiche.aid) == ["Précision du geste"]

    def test_un_refus_de_l_ecriture_est_compte_en_erreur(self, app, fiche):
        from Code.models.models import Aptitude
        fiche.pannes[("POST", "/aptitudes/add")] = (500, {"error": "x"})
        p = self._sauver(fiche, scoring={"proposals": {
            "vision": SCORING["vision"], "auditif": SCORING["auditif"]}})
        assert "0 ajouté(s), 2 erreur(s)" in p.inner_text("#apt-save-leviers-btn")
        assert _lignes(app, Aptitude, fiche.aid) == ["Précision du geste"]


# ═══════════════════════════════════════════════════════════════════════════
#  ÉTAPE 2 — FAISABILITÉ
# ═══════════════════════════════════════════════════════════════════════════

class TestFormulaireFaisabilite:

    def test_le_formulaire_porte_six_criteres_et_vingt_aides(self, fiche):
        p = _formulaire(fiche)
        assert "Faisabilité" in p.inner_text("#apt-modal-title")
        assert p.locator(".feasibility-form select").count() == 6
        assert p.locator(".aids-checklist input[type=checkbox]").count() == 20
        assert p.input_value("#feas-vision") == "inconnu"
        assert fiche.ids_en_double() == []

    def test_la_pastille_2_mene_aussi_au_formulaire(self, fiche):
        p = _scoring(fiche)
        p.click("#apt-dot-2")
        p.wait_for_selector("#apt-analyze-btn")

    def test_retour_au_scoring_le_reaffiche(self, fiche):
        p = _formulaire(fiche)
        p.click("#apt-back-btn")
        p.wait_for_selector("#apt-feasibility-btn")
        assert p.locator(".scoring-category").count() == 5

    def test_la_pastille_1_revient_au_scoring(self, fiche):
        p = _formulaire(fiche)
        p.click("#apt-dot-1")
        p.wait_for_selector("#apt-feasibility-btn")

    def test_analyser_envoie_profil_aides_et_scoring(self, fiche):
        fiche.pannes[FAISA] = (200, {"result": RESULTAT})
        p = _formulaire(fiche)
        p.select_option("#feas-vision", "2")
        p.select_option("#feas-endurance", "3")
        p.fill("#feas-commentaire", "Fatigue l'après-midi")
        p.check("#aid-zoom---agrandissement--cran")
        p.check("#aid-casque-anti-bruit")
        p.fill("#feas-aids-other", "  Siège ergonomique  ")
        p.click("#apt-analyze-btn")
        p.wait_for_selector("#apt-close-final-btn")
        envoi = fiche.ecritures("/propose_aptitudes/feasibility")[0][2]
        assert envoi["activity_name"].startswith("Activité T205")
        assert envoi["inclusion_scoring_json"] == SCORING
        assert envoi["profil_fonctionnel"] == {
            "vision": "2", "audition": "inconnu", "motricite_fine": "inconnu",
            "mobilite_posture": "inconnu", "endurance": "3",
            "sensibilite_env": "inconnu"}
        assert envoi["commentaire_court"] == "Fatigue l'après-midi"
        assert envoi["assistive_products"] == [
            "Zoom / agrandissement écran", "Casque anti-bruit",
            "Siège ergonomique"]


class TestResultatFaisabilite:

    def test_le_resultat_affiche_statut_et_blocs(self, fiche):
        p = _resultat(fiche)
        p.wait_for_selector(".feasibility-statut")
        assert "Résultat" in p.inner_text("#apt-modal-title")
        assert p.inner_text(".feasibility-statut") == "Possible avec adaptations"
        assert "adaptations" in p.get_attribute(".feasibility-statut", "class")
        assert p.locator(".feasibility-block").count() == 4
        assert "Faible" in p.inner_text(".feasibility-risque")
        assert fiche.erreurs == []

    def test_le_commentaire_est_affiche_comme_du_texte(self, fiche):
        p = _resultat(fiche)
        p.wait_for_selector(".feasibility-commentaire")
        assert p.locator(".feasibility-commentaire i").count() == 0
        assert "<i>RAS</i>" in p.inner_text(".feasibility-commentaire")

    @pytest.mark.parametrize("statut,classe", [
        ("Faisable", "ok"),
        ("À instruire", "instruire"),
        ("Non recommandé", "non-recommande"),
    ])
    def test_la_couleur_suit_le_statut(self, fiche, statut, classe):
        p = _resultat(fiche, {"result": {"statut": statut}})
        p.wait_for_selector(".feasibility-statut")
        assert p.get_attribute(".feasibility-statut", "class").split() == [
            "feasibility-statut", classe]
        assert p.locator(".feasibility-block").count() == 0

    def test_nouveau_profil_rouvre_un_formulaire_vierge(self, fiche):
        p = _resultat(fiche)
        p.click("#apt-redo-btn")
        p.wait_for_selector("#apt-analyze-btn")
        assert p.input_value("#feas-vision") == "inconnu"

    def test_retour_au_scoring_depuis_le_resultat(self, fiche):
        p = _resultat(fiche)
        p.click("#apt-back-scoring-btn")
        p.wait_for_selector("#apt-feasibility-btn")

    def test_termine_ferme_la_modale(self, fiche):
        p = _resultat(fiche)
        p.click("#apt-close-final-btn")
        assert not _visible(p, OVERLAY)

    def test_une_erreur_de_l_ia_s_affiche_avec_un_retour(self, fiche):
        p = _resultat(fiche, {"result": {}, "error": "délai dépassé"})
        p.wait_for_selector("#apt-back-form-btn")
        assert "délai dépassé" in p.inner_text("#apt-modal-body")
        p.click("#apt-back-form-btn")
        p.wait_for_selector("#apt-analyze-btn")

    def test_un_refus_http_s_affiche(self, fiche):
        p = _resultat(fiche, {}, statut=503)
        p.wait_for_selector("#apt-back-form-btn")
        assert "HTTP 503" in p.inner_text("#apt-modal-body")


# ═══════════════════════════════════════════════════════════════════════════
#  SANS IA — LA VRAIE ROUTE
# ═══════════════════════════════════════════════════════════════════════════

class TestSansCleIA:

    def test_sans_cle_la_modale_l_annonce_au_lieu_d_un_scoring_vide(self, fiche):
        """Pas de bouchon : sans clé, la route répond `proposals: {}` et une
        `source`. L'écran ne doit pas montrer un scoring vide muet."""
        p = fiche.ouvrir("skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        p.wait_for_function("() => { const b = document.getElementById('apt-modal-body');"
                            " return b && !b.querySelector('.modal-loading'); }")
        assert p.locator("#apt-feasibility-btn").count() == 0
        assert p.locator("#apt-save-leviers-btn").count() == 0
        assert "assistant IA indisponible" in p.inner_text("#apt-modal-body")
        p.click("#apt-modal-footer button")
        assert not _visible(p, OVERLAY)

    def test_un_scoring_vide_bouchonne_est_aussi_annonce(self, fiche):
        p = _ouvrir(fiche, scoring={"proposals": {}, "source": "no-key"})
        p.wait_for_selector(".apt-no-scoring")
        assert p.locator("#apt-save-leviers-btn").count() == 0

    def test_le_message_suit_la_langue_de_l_ecran(self, fiche):
        p = fiche.ouvrir("skills")
        p.evaluate("() => { window.PROPOSE_I18N.apt_no_scoring = 'No analysis'; }")
        fiche.pannes[PROPOSE] = (200, {"proposals": {}})
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        p.wait_for_selector(".apt-no-scoring")
        assert p.inner_text(".apt-no-scoring") == "No analysis"
