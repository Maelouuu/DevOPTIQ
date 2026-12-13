# -*- coding: utf-8 -*-
"""La fiche activité (`/activities/view`), EXÉCUTÉE dans un vrai navigateur.

`savoirs.js`, `savoir_faires.js`, `aptitudes.js`, `constraints.js`,
`softskills.js` et `activity_items_refresh.js` n'avaient jamais tourné dans la
suite : seules leurs routes Flask étaient appelées. Or plusieurs scripts y
définissent les MÊMES noms (`competences_crud.js` est inclus par chaque carte,
puis `script_loader.html` recharge `savoirs.js`, `savoir_faires.js`…) : c'est
l'ordre de chargement qui décide quel `deleteSavoir` répond au clic. Seul un
navigateur le dit.

Le banc est celui de `test_190` (chaque requête de Chromium servie par un
client Flask de test dédié). On clique les VRAIS boutons de la carte —
en-tête, onglet, crayon, corbeille — et on vérifie l'effet EN BASE et à
l'écran, puis que l'écran reste cohérent après le rafraîchissement partiel.

⚠️ Données jetables : une carto dédiée « T205 » à UNE activité, supprimée
après chaque test (la page liste toutes les activités de l'entité active).
"""
import json
import uuid

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, _client_flask, navigateur)

MARQUE = "T205"

pytestmark = pytest.mark.activities


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

class Fiche:
    """Chromium sur `/activities/view`, chaque requête servie par Flask."""

    def __init__(self, nav, client, aid):
        self.aid = aid
        self.ctx = nav.new_context(viewport={"width": 1400, "height": 1100})
        self.page = self.ctx.new_page()
        self.client = client
        self.erreurs = []
        self.requetes = []
        self.pannes = {}          # (méthode, chemin) -> (statut, corps JSON)
        self.dialogues = []       # messages des confirm() natifs
        self.reponse_confirm = True
        self.page.on("pageerror", lambda e: self.erreurs.append(str(e)))
        self.page.on("dialog", self._dialogue)
        self.page.route("**/*", self._servir)

    def _dialogue(self, d):
        self.dialogues.append(d.message)
        if self.reponse_confirm:
            d.accept()
        else:
            d.dismiss()

    def _servir(self, route):
        req = route.request
        if not req.url.startswith(ORIGINE):
            return route.fulfill(status=204, body="")
        chemin = req.url[len(ORIGINE):]
        corps = req.post_data_buffer
        if req.method in ("POST", "PUT", "DELETE"):
            try:
                self.requetes.append((req.method, chemin,
                                      json.loads(corps) if corps else None))
            except ValueError:
                self.requetes.append((req.method, chemin, None))
        panne = self.pannes.get((req.method, chemin))
        if panne:
            return route.fulfill(status=panne[0],
                                 content_type="application/json",
                                 body=json.dumps(panne[1]))
        entetes = {k: v for k, v in req.headers.items()
                   if k.lower() in ("content-type", "accept")}
        r = self.client.open(chemin, method=req.method, data=corps,
                             headers=entetes)
        route.fulfill(status=r.status_code,
                      headers={k: v for k, v in r.headers.items()
                               if k.lower() not in ("content-length", "set-cookie")},
                      body=r.get_data())

    def ecritures(self, prefixe):
        return [r for r in self.requetes
                if r[0] != "GET" and r[1].startswith(prefixe)]

    def ouvrir(self, onglet):
        p = self.page
        p.goto(ORIGINE + "/activities/view")
        p.add_style_tag(content="#welcome-popup-overlay{display:none!important}")
        p.click(f".activity-container[data-activity-id='{self.aid}'] .activity-header")
        if onglet:
            p.click(f"button.tab-button[data-tab-id='{onglet}-{self.aid}']")
        return p

    def alerte(self):
        """Le texte de la pop-up in-app (window.alert y est redirigé)."""
        self.page.wait_for_selector(".oq-alert-msg")
        return self.page.inner_text(".oq-alert-msg")

    def attendre(self, js, arg=None):
        self.page.wait_for_function(js, arg=arg, timeout=5000)

    def ids_en_double(self):
        return self.page.evaluate("""() => {
            const vus = {}, doubles = [];
            document.querySelectorAll('[id]').forEach(e => {
                if (vus[e.id] && !doubles.includes(e.id)) doubles.push(e.id);
                vus[e.id] = true;
            });
            return doubles;
        }""")

    def fermer(self):
        self.ctx.close()


@pytest.fixture
def decor(app, ids):
    """Une carto dédiée, UNE activité, un élément de chaque sorte."""
    from Code.models.models import (Activities, Aptitude, Constraint, Entity,
                                    Savoir, SavoirFaire, Softskill)
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        e = Entity(name=f"Carto {MARQUE} {tag}", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        a = Activities(entity_id=e.id, name=f"Activité {MARQUE} {tag}")
        db.session.add(a)
        db.session.flush()
        sv = Savoir(description="Lire un plan", activity_id=a.id)
        sf = SavoirFaire(description="Souder à l'arc", activity_id=a.id)
        ap = Aptitude(description="Précision du geste", activity_id=a.id)
        co = Constraint(description="Port des EPI", activity_id=a.id)
        ss = Softskill(habilete="Coopération", niveau="2 (Acquisition)",
                       justification="Travail en binôme", activity_id=a.id)
        db.session.add_all([sv, sf, ap, co, ss])
        db.session.commit()
        d = {"entite": e.id, "aid": a.id, "sv": sv.id, "sf": sf.id,
             "ap": ap.id, "co": co.id, "ss": ss.id}
    yield d
    with app.app_context():
        db.session.rollback()
        for modele in (Savoir, SavoirFaire, Aptitude, Constraint, Softskill):
            modele.query.filter_by(activity_id=d["aid"]).delete()
        obj = db.session.get(Activities, d["aid"])
        if obj is not None:
            db.session.delete(obj)
        obj = db.session.get(Entity, d["entite"])
        if obj is not None:
            db.session.delete(obj)
        db.session.commit()


@pytest.fixture
def fiche(app, ids, navigateur, decor):
    f = Fiche(navigateur, _client_flask(app, ids["user_id"], decor["entite"]),
              decor["aid"])
    yield f
    f.fermer()


def _lignes(app, modele, aid, champ="description"):
    with app.app_context():
        db.session.expire_all()
        return sorted(getattr(o, champ)
                      for o in modele.query.filter_by(activity_id=aid).all())


# ═══════════════════════════════════════════════════════════════════════════
#  CHARGEMENT
# ═══════════════════════════════════════════════════════════════════════════

class TestChargementDeLaFiche:

    def test_la_page_se_charge_sans_erreur_javascript(self, fiche):
        fiche.ouvrir("skills")
        assert fiche.erreurs == []

    def test_la_carte_est_repliee_puis_s_ouvre_au_clic_sur_l_en_tete(self, fiche, decor):
        p = fiche.page
        p.goto(ORIGINE + "/activities/view")
        p.add_style_tag(content="#welcome-popup-overlay{display:none!important}")
        assert not p.is_visible(f"#content-{decor['aid']}")
        p.click(f".activity-container[data-activity-id='{decor['aid']}'] .activity-header")
        assert p.is_visible(f"#content-{decor['aid']}")

    def test_l_onglet_savoirs_montre_savoir_et_savoir_faire_du_decor(self, fiche, decor):
        p = fiche.ouvrir("skills")
        assert p.inner_text(f"#savoir-desc-{decor['sv']}") == "Lire un plan"
        assert p.inner_text(f"#savoir-faires-desc-{decor['sf']}") == "Souder à l'arc"

    def test_les_definitions_qui_gagnent_sont_celles_des_scripts_dedies(self, fiche):
        """competences_crud.js (chargé par chaque carte) est relu AVANT
        script_loader : ce sont savoirs.js / savoir_faires.js /
        activity_items_refresh.js qui doivent répondre aux clics."""
        p = fiche.ouvrir(None)
        src = p.evaluate("""() => ({
            del: deleteSavoir.toString(),
            sfEdit: showEditSavoirFairesForm.toString(),
            refresh: refreshActivityItems.toString()})""")
        assert "confirm(" in src["del"]
        assert "sf-display-" in src["sfEdit"]
        assert "fetchAndInject" in src["refresh"]

    def test_la_page_initiale_ne_porte_aucun_id_en_double(self, fiche):
        fiche.ouvrir("skills")
        assert fiche.ids_en_double() == []


# ═══════════════════════════════════════════════════════════════════════════
#  SAVOIRS
# ═══════════════════════════════════════════════════════════════════════════

class TestSavoirs:

    def _form(self, fiche):
        p = fiche.ouvrir("skills")
        p.click(f"#sf-sv-body-{fiche.aid} .sf-sv-column:first-child .add-item-section > button")
        return p

    def test_le_bouton_ajouter_deplie_le_formulaire(self, fiche):
        p = self._form(fiche)
        assert p.is_visible(f"#add-savoir-input-{fiche.aid}")

    def test_ajouter_un_savoir_l_ecrit_en_base_et_l_affiche(self, app, fiche):
        from Code.models.models import Savoir
        p = self._form(fiche)
        p.fill(f"#add-savoir-input-{fiche.aid}", "  Lire une norme  ")
        p.click(f"#add-savoir-form-{fiche.aid} .icon-btn-success")
        fiche.attendre("() => [...document.querySelectorAll('.sf-text')]"
                       ".some(e => e.textContent.trim() === 'Lire une norme')")
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan", "Lire une norme"]
        assert fiche.ecritures("/savoirs/add")[0][2] == {
            "description": "Lire une norme", "activity_id": str(fiche.aid)}

    def test_ajout_vide_alerte_et_n_ecrit_rien(self, app, fiche):
        from Code.models.models import Savoir
        p = self._form(fiche)
        p.fill(f"#add-savoir-input-{fiche.aid}", "   ")
        p.click(f"#add-savoir-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."
        assert fiche.ecritures("/savoirs") == []
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan"]

    def test_annuler_l_ajout_vide_le_champ_et_replie(self, fiche):
        p = self._form(fiche)
        p.fill(f"#add-savoir-input-{fiche.aid}", "brouillon")
        p.click(f"#add-savoir-form-{fiche.aid} .icon-btn:not(.icon-btn-success)")
        assert not p.is_visible(f"#add-savoir-form-{fiche.aid}")
        assert p.input_value(f"#add-savoir-input-{fiche.aid}") == ""

    def test_erreur_serveur_a_l_ajout_est_montree_et_le_formulaire_reste(self, fiche):
        fiche.pannes[("POST", "/savoirs/add")] = (400, {"error": "Refusé"})
        p = self._form(fiche)
        p.fill(f"#add-savoir-input-{fiche.aid}", "X")
        p.click(f"#add-savoir-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Refusé"
        assert p.is_visible(f"#add-savoir-form-{fiche.aid}")

    def test_reseau_coupe_a_l_ajout_alerte_l_echec(self, fiche):
        p = self._form(fiche)
        p.route(ORIGINE + "/savoirs/add", lambda r: r.abort())
        p.fill(f"#add-savoir-input-{fiche.aid}", "X")
        p.click(f"#add-savoir-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Erreur lors de l'ajout."

    def test_le_crayon_bascule_en_edition_et_annuler_revient(self, fiche, decor):
        p = fiche.ouvrir("skills")
        sv = decor["sv"]
        p.click(f"#sv-display-{sv} .icon-btn:not(.icon-btn-danger)")
        assert p.is_visible(f"#edit-savoir-input-{sv}")
        assert not p.is_visible(f"#sv-display-{sv}")
        p.click(f"#sv-edit-area-{sv} .icon-btn:not(.icon-btn-success)")
        assert p.is_visible(f"#sv-display-{sv}")
        assert not p.is_visible(f"#sv-edit-area-{sv}")

    def test_modifier_un_savoir_l_ecrit_en_base(self, app, fiche, decor):
        from Code.models.models import Savoir
        p = fiche.ouvrir("skills")
        sv = decor["sv"]
        p.click(f"#sv-display-{sv} .icon-btn:not(.icon-btn-danger)")
        p.fill(f"#edit-savoir-input-{sv}", "Lire un plan coté")
        p.click(f"#sv-edit-area-{sv} .icon-btn-success")
        fiche.attendre("id => document.getElementById('savoir-desc-' + id)"
                       ".textContent === 'Lire un plan coté'", sv)
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan coté"]
        assert fiche.ecritures("/savoirs/")[0][:2] == (
            "PUT", f"/savoirs/{fiche.aid}/{sv}")

    def test_modification_vide_refusee_sans_requete(self, app, fiche, decor):
        from Code.models.models import Savoir
        p = fiche.ouvrir("skills")
        sv = decor["sv"]
        p.click(f"#sv-display-{sv} .icon-btn:not(.icon-btn-danger)")
        p.fill(f"#edit-savoir-input-{sv}", "")
        p.click(f"#sv-edit-area-{sv} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."
        assert fiche.ecritures("/savoirs") == []
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan"]

    def test_erreur_serveur_a_la_modification_est_montree(self, fiche, decor):
        sv = decor["sv"]
        fiche.pannes[("PUT", f"/savoirs/{fiche.aid}/{sv}")] = (404, {"error": "Introuvable"})
        p = fiche.ouvrir("skills")
        p.click(f"#sv-display-{sv} .icon-btn:not(.icon-btn-danger)")
        p.fill(f"#edit-savoir-input-{sv}", "Autre")
        p.click(f"#sv-edit-area-{sv} .icon-btn-success")
        assert fiche.alerte() == "Introuvable"

    def test_supprimer_demande_confirmation_puis_efface(self, app, fiche, decor):
        from Code.models.models import Savoir
        p = fiche.ouvrir("skills")
        p.click(f"#sv-display-{decor['sv']} .icon-btn-danger")
        fiche.attendre("id => !document.getElementById('savoir-' + id)", decor["sv"])
        assert fiche.dialogues == ["Supprimer ce savoir ?"]
        assert _lignes(app, Savoir, fiche.aid) == []
        assert p.is_visible(f"#sf-sv-body-{fiche.aid} .empty-text")

    def test_supprimer_refuse_ne_touche_a_rien(self, app, fiche, decor):
        from Code.models.models import Savoir
        fiche.reponse_confirm = False
        p = fiche.ouvrir("skills")
        p.click(f"#sv-display-{decor['sv']} .icon-btn-danger")
        p.wait_for_timeout(150)
        assert fiche.ecritures("/savoirs") == []
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan"]
        assert p.is_visible(f"#savoir-{decor['sv']}")

    def test_suppression_refusee_par_le_serveur_alerte(self, fiche, decor):
        sv = decor["sv"]
        fiche.pannes[("DELETE", f"/savoirs/{fiche.aid}/{sv}")] = (404, {"error": "Savoir not found"})
        p = fiche.ouvrir("skills")
        p.click(f"#sv-display-{sv} .icon-btn-danger")
        assert fiche.alerte() == "Savoir not found"


# ═══════════════════════════════════════════════════════════════════════════
#  SAVOIR-FAIRE
# ═══════════════════════════════════════════════════════════════════════════

class TestSavoirFaire:

    def _form(self, fiche):
        p = fiche.ouvrir("skills")
        p.click(f"#sf-sv-body-{fiche.aid} .sf-sv-column:nth-child(2) .add-item-section > button")
        return p

    def test_ajouter_un_savoir_faire_l_ecrit_et_vide_le_champ(self, app, fiche):
        from Code.models.models import SavoirFaire
        p = self._form(fiche)
        p.fill(f"#add-savoir-faires-input-{fiche.aid}", "Braser")
        p.click(f"#add-savoir-faires-form-{fiche.aid} .icon-btn-success")
        fiche.attendre("() => [...document.querySelectorAll('.sf-text')]"
                       ".some(e => e.textContent.trim() === 'Braser')")
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Braser", "Souder à l'arc"]
        assert p.input_value(f"#add-savoir-faires-input-{fiche.aid}") == ""

    def test_ajout_vide_alerte(self, fiche):
        p = self._form(fiche)
        p.click(f"#add-savoir-faires-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."
        assert fiche.ecritures("/savoir_faires") == []

    def test_annuler_l_ajout_replie_et_vide(self, fiche):
        p = self._form(fiche)
        p.fill(f"#add-savoir-faires-input-{fiche.aid}", "brouillon")
        p.click(f"#add-savoir-faires-form-{fiche.aid} .icon-btn:not(.icon-btn-success)")
        assert not p.is_visible(f"#add-savoir-faires-form-{fiche.aid}")
        assert p.input_value(f"#add-savoir-faires-input-{fiche.aid}") == ""

    def test_statut_http_en_echec_a_l_ajout_est_montre(self, fiche):
        fiche.pannes[("POST", "/savoir_faires/add")] = (500, {"error": "boom"})
        p = self._form(fiche)
        p.fill(f"#add-savoir-faires-input-{fiche.aid}", "X")
        p.click(f"#add-savoir-faires-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "HTTP 500 sur /savoir_faires/add"

    def test_erreur_metier_a_l_ajout_est_prefixee(self, fiche):
        fiche.pannes[("POST", "/savoir_faires/add")] = (200, {"error": "doublon"})
        p = self._form(fiche)
        p.fill(f"#add-savoir-faires-input-{fiche.aid}", "X")
        p.click(f"#add-savoir-faires-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Erreur : doublon"

    def test_modifier_un_savoir_faire_l_ecrit_en_base(self, app, fiche, decor):
        from Code.models.models import SavoirFaire
        p = fiche.ouvrir("skills")
        sf = decor["sf"]
        p.click(f"#sf-display-{sf} .icon-btn:not(.icon-btn-danger)")
        assert p.is_visible(f"#edit-savoir-faires-input-{sf}")
        p.fill(f"#edit-savoir-faires-input-{sf}", "Souder TIG")
        p.click(f"#sf-edit-area-{sf} .icon-btn-success")
        fiche.attendre("id => document.getElementById('savoir-faires-desc-' + id)"
                       ".textContent === 'Souder TIG'", sf)
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Souder TIG"]

    def test_annuler_l_edition_revient_a_l_affichage(self, fiche, decor):
        p = fiche.ouvrir("skills")
        sf = decor["sf"]
        p.click(f"#sf-display-{sf} .icon-btn:not(.icon-btn-danger)")
        p.click(f"#sf-edit-area-{sf} .icon-btn:not(.icon-btn-success)")
        assert p.is_visible(f"#sf-display-{sf}")
        assert not p.is_visible(f"#sf-edit-area-{sf}")

    def test_modification_vide_refusee(self, fiche, decor):
        p = fiche.ouvrir("skills")
        sf = decor["sf"]
        p.click(f"#sf-display-{sf} .icon-btn:not(.icon-btn-danger)")
        p.fill(f"#edit-savoir-faires-input-{sf}", " ")
        p.click(f"#sf-edit-area-{sf} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."
        assert fiche.ecritures("/savoir_faires") == []

    def test_modification_en_echec_http_est_montree(self, fiche, decor):
        sf = decor["sf"]
        fiche.pannes[("PUT", f"/savoir_faires/{fiche.aid}/{sf}")] = (404, {})
        p = fiche.ouvrir("skills")
        p.click(f"#sf-display-{sf} .icon-btn:not(.icon-btn-danger)")
        p.fill(f"#edit-savoir-faires-input-{sf}", "Y")
        p.click(f"#sf-edit-area-{sf} .icon-btn-success")
        assert fiche.alerte() == f"HTTP 404 sur /savoir_faires/{fiche.aid}/{sf}"

    def test_supprimer_confirme_efface(self, app, fiche, decor):
        from Code.models.models import SavoirFaire
        p = fiche.ouvrir("skills")
        p.click(f"#sf-display-{decor['sf']} .icon-btn-danger")
        fiche.attendre("id => !document.getElementById('savoir-faires-' + id)", decor["sf"])
        assert fiche.dialogues == ["Supprimer ce savoir-faire ?"]
        assert _lignes(app, SavoirFaire, fiche.aid) == []

    def test_supprimer_refuse_ne_touche_a_rien(self, app, fiche, decor):
        from Code.models.models import SavoirFaire
        fiche.reponse_confirm = False
        p = fiche.ouvrir("skills")
        p.click(f"#sf-display-{decor['sf']} .icon-btn-danger")
        p.wait_for_timeout(150)
        assert fiche.ecritures("/savoir_faires") == []
        assert _lignes(app, SavoirFaire, fiche.aid) == ["Souder à l'arc"]


# ═══════════════════════════════════════════════════════════════════════════
#  RAFRAÎCHISSEMENT PARTIEL (activity_items_refresh.js)
# ═══════════════════════════════════════════════════════════════════════════

class TestRafraichissementPartiel:

    def _ajouter_savoir(self, fiche, texte):
        p = fiche.page
        p.click(f"#savoirs-faires-container-{fiche.aid} .sf-sv-column:first-child .add-item-section > button")
        p.fill(f"#add-savoir-input-{fiche.aid}", texte)
        p.click(f"#add-savoir-form-{fiche.aid} .icon-btn-success")
        fiche.attendre("t => [...document.querySelectorAll('.sf-text')]"
                       ".some(e => e.textContent.trim() === t)", texte)

    def test_apres_un_ajout_le_bloc_savoirs_garde_son_conteneur(self, fiche):
        fiche.ouvrir("skills")
        self._ajouter_savoir(fiche, "Premier ajout")
        assert fiche.page.is_visible(f"#sf-sv-body-{fiche.aid} .sf-sv-grid")

    def test_apres_un_ajout_aucun_id_en_double(self, fiche):
        fiche.ouvrir("skills")
        self._ajouter_savoir(fiche, "Premier ajout")
        # Attendre les QUATRE partials, pas seulement celui qui montre le texte.
        fiche.page.evaluate("aid => refreshActivityItems(aid)", fiche.aid)
        assert fiche.ids_en_double() == []

    def test_deux_rafraichissements_complets_ne_dupliquent_rien(self, fiche, decor):
        p = fiche.ouvrir("skills")
        p.evaluate("async aid => { await refreshActivityItems(aid);"
                   " await refreshActivityItems(aid); }", fiche.aid)
        assert fiche.ids_en_double() == []
        assert p.eval_on_selector_all(
            f"[id='aptitudes-container-{fiche.aid}']", "els => els.length") == 1
        assert p.is_visible(f"#sf-sv-body-{fiche.aid} #savoir-desc-{decor['sv']}")
        assert p.is_visible(f"#sf-sv-body-{fiche.aid} #savoir-faires-desc-{decor['sf']}")
        assert p.is_visible(f"#aptitude-{decor['ap']}")

    def test_le_partial_savoirs_n_est_jamais_injecte_dans_le_bloc_fusion(self, fiche):
        """Le gabarit hérité activity_savoirs.html (une seule colonne, autres
        ids) ne doit pas remplacer, même un instant, le bloc deux colonnes."""
        p = fiche.ouvrir("skills")
        p.evaluate("""aid => {
            window.__vu = [];
            const cible = document.getElementById('savoirs-faires-container-' + aid);
            new MutationObserver(() => window.__vu.push(
                !!cible.querySelector('.savoirs-section'))).observe(
                cible, {childList: true, subtree: true});
            return refreshActivityItems(aid);
        }""", fiche.aid)
        assert p.evaluate("window.__vu.length") > 0
        assert not any(p.evaluate("window.__vu"))

    def test_un_fragment_sans_conteneur_homonyme_est_injecte_tel_quel(self, fiche):
        p = fiche.ouvrir(None)
        assert p.evaluate("innerOfSameId('<b>x</b>', 'zzz')") == "<b>x</b>"
        assert p.evaluate("innerOfSameId('<div id=\"zzz\"><i>y</i></div><p>m</p>', 'zzz')") == "<i>y</i>"

    def test_deux_ajouts_successifs_restent_affiches_une_seule_fois(self, app, fiche):
        from Code.models.models import Savoir
        fiche.ouvrir("skills")
        self._ajouter_savoir(fiche, "Premier ajout")
        self._ajouter_savoir(fiche, "Second ajout")
        textes = fiche.page.eval_on_selector_all(
            f"#savoirs-faires-container-{fiche.aid} .sf-text",
            "els => els.map(e => e.textContent.trim())")
        assert sorted(textes) == ["Lire un plan", "Premier ajout",
                                  "Second ajout", "Souder à l'arc"]
        assert _lignes(app, Savoir, fiche.aid) == ["Lire un plan", "Premier ajout",
                                                    "Second ajout"]

    def test_la_liste_hsc_est_aussi_rafraichie(self, app, fiche, decor):
        """refreshActivityItems recharge TOUS les blocs : une HSC ajoutée en
        base entre-temps apparaît après un ajout de savoir."""
        from Code.models.models import Softskill
        fiche.ouvrir("skills")
        with app.app_context():
            db.session.add(Softskill(habilete="Écoute", niveau="1 (Sensibilisation)",
                                     activity_id=fiche.aid))
            db.session.commit()
        self._ajouter_savoir(fiche, "Déclencheur")
        fiche.attendre("aid => document.getElementById('softskills-list-' + aid)"
                       ".textContent.includes('Écoute')", fiche.aid)

    def test_un_partial_en_404_n_efface_pas_le_bloc(self, fiche, decor):
        fiche.pannes[("GET", f"/aptitudes/{fiche.aid}/render")] = (404, {"error": "x"})
        fiche.ouvrir("skills")
        self._ajouter_savoir(fiche, "Malgré tout")
        fiche.page.wait_for_timeout(200)
        assert fiche.page.is_visible(f"#aptitude-{decor['ap']}")
        assert fiche.erreurs == []


# ═══════════════════════════════════════════════════════════════════════════
#  APTITUDES
# ═══════════════════════════════════════════════════════════════════════════

class TestAptitudes:

    def _form(self, fiche):
        p = fiche.ouvrir("skills")
        p.click(f"#aptitudes-container-{fiche.aid} .add-item-section > button")
        return p

    def test_ajouter_une_aptitude_l_ecrit_et_l_affiche(self, app, fiche):
        from Code.models.models import Aptitude
        p = self._form(fiche)
        p.fill(f"#add-aptitude-input-{fiche.aid}", "Endurance")
        p.click(f"#add-aptitude-form-{fiche.aid} .icon-btn-success")
        fiche.attendre("aid => document.getElementById('aptitudes-container-' + aid)"
                       ".textContent.includes('Endurance')", fiche.aid)
        assert _lignes(app, Aptitude, fiche.aid) == ["Endurance", "Précision du geste"]

    def test_apres_ajout_le_conteneur_n_est_pas_imbrique_dans_lui_meme(self, fiche):
        p = self._form(fiche)
        p.fill(f"#add-aptitude-input-{fiche.aid}", "Endurance")
        p.click(f"#add-aptitude-form-{fiche.aid} .icon-btn-success")
        fiche.attendre("aid => document.getElementById('aptitudes-container-' + aid)"
                       ".textContent.includes('Endurance')", fiche.aid)
        assert fiche.ids_en_double() == []

    def test_ajout_vide_alerte(self, fiche):
        p = self._form(fiche)
        p.click(f"#add-aptitude-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."
        assert fiche.ecritures("/aptitudes") == []

    def test_annuler_l_ajout_replie(self, fiche):
        p = self._form(fiche)
        p.fill(f"#add-aptitude-input-{fiche.aid}", "brouillon")
        p.click(f"#add-aptitude-form-{fiche.aid} .icon-btn:not(.icon-btn-success)")
        assert not p.is_visible(f"#add-aptitude-form-{fiche.aid}")
        assert p.input_value(f"#add-aptitude-input-{fiche.aid}") == ""

    def test_crayon_pre_remplit_et_modifier_ecrit_en_base(self, app, fiche, decor):
        from Code.models.models import Aptitude
        p = fiche.ouvrir("skills")
        ap = decor["ap"]
        p.click(f"#aptitude-{ap} .edit-aptitude-btn")
        assert p.input_value(f"#edit-aptitude-input-{ap}") == "Précision du geste"
        p.fill(f"#edit-aptitude-input-{ap}", "Précision fine")
        p.click(f"#edit-aptitude-form-{ap} .icon-btn-success")
        fiche.attendre("aid => document.getElementById('aptitudes-container-' + aid)"
                       ".textContent.includes('Précision fine')", fiche.aid)
        assert _lignes(app, Aptitude, fiche.aid) == ["Précision fine"]

    def test_annuler_l_edition_replie(self, fiche, decor):
        p = fiche.ouvrir("skills")
        ap = decor["ap"]
        p.click(f"#aptitude-{ap} .edit-aptitude-btn")
        p.click(f"#edit-aptitude-form-{ap} .icon-btn:not(.icon-btn-success)")
        assert not p.is_visible(f"#edit-aptitude-form-{ap}")

    def test_modification_vide_refusee(self, fiche, decor):
        p = fiche.ouvrir("skills")
        ap = decor["ap"]
        p.click(f"#aptitude-{ap} .edit-aptitude-btn")
        p.fill(f"#edit-aptitude-input-{ap}", "")
        p.click(f"#edit-aptitude-form-{ap} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."

    def test_supprimer_confirme_efface(self, app, fiche, decor):
        from Code.models.models import Aptitude
        p = fiche.ouvrir("skills")
        p.click(f"#aptitude-{decor['ap']} .icon-btn-danger")
        fiche.attendre("id => !document.getElementById('aptitude-' + id)", decor["ap"])
        assert fiche.dialogues == ["Supprimer cette aptitude ?"]
        assert _lignes(app, Aptitude, fiche.aid) == []

    def test_supprimer_refuse_ne_touche_a_rien(self, app, fiche, decor):
        from Code.models.models import Aptitude
        fiche.reponse_confirm = False
        p = fiche.ouvrir("skills")
        p.click(f"#aptitude-{decor['ap']} .icon-btn-danger")
        p.wait_for_timeout(150)
        assert _lignes(app, Aptitude, fiche.aid) == ["Précision du geste"]


# ═══════════════════════════════════════════════════════════════════════════
#  CONTRAINTES (onglet Vue d'ensemble)
# ═══════════════════════════════════════════════════════════════════════════

class TestContraintes:

    def _form(self, fiche):
        p = fiche.ouvrir(None)
        p.click(f"#overview-{fiche.aid} button[onclick^='showAddConstraintForm']")
        return p

    def test_ajouter_une_contrainte_l_ecrit_et_l_affiche(self, app, fiche):
        from Code.models.models import Constraint
        p = self._form(fiche)
        p.fill(f"#add-constraint-input-{fiche.aid}", "Travail en hauteur")
        p.click(f"#add-constraint-form-{fiche.aid} .icon-btn-success")
        fiche.attendre("aid => document.getElementById('constraints-container-' + aid)"
                       ".textContent.includes('Travail en hauteur')", fiche.aid)
        assert _lignes(app, Constraint, fiche.aid) == ["Port des EPI", "Travail en hauteur"]
        assert not p.is_visible(f"#add-constraint-form-{fiche.aid}")
        corps = fiche.ecritures(f"/constraints/{fiche.aid}/add")[0][2]
        assert corps == {"description": "Travail en hauteur", "file_path": None}

    def test_ajout_vide_alerte(self, fiche):
        p = self._form(fiche)
        p.click(f"#add-constraint-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."
        assert fiche.ecritures("/constraints") == []

    def test_annuler_l_ajout_replie_et_vide(self, fiche):
        p = self._form(fiche)
        p.fill(f"#add-constraint-input-{fiche.aid}", "brouillon")
        p.click(f"#add-constraint-form-{fiche.aid} .icon-btn:not(.icon-btn-success)")
        assert not p.is_visible(f"#add-constraint-form-{fiche.aid}")
        assert p.input_value(f"#add-constraint-input-{fiche.aid}") == ""

    def test_erreur_metier_a_l_ajout_est_montree(self, fiche):
        fiche.pannes[("POST", f"/constraints/{fiche.aid}/add")] = (400, {"error": "trop long"})
        p = self._form(fiche)
        p.fill(f"#add-constraint-input-{fiche.aid}", "X")
        p.click(f"#add-constraint-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Erreur : trop long"

    def test_crayon_pre_remplit_et_modifier_ecrit_en_base(self, app, fiche, decor):
        from Code.models.models import Constraint
        p = fiche.ouvrir(None)
        co = decor["co"]
        p.click(f"#constraint-{co} button[onclick^='showEditConstraintForm']")
        assert p.input_value(f"#edit-constraint-input-{co}") == "Port des EPI"
        p.fill(f"#edit-constraint-input-{co}", "Port des EPI obligatoire")
        p.click(f"#edit-constraint-form-{co} .icon-btn-success")
        fiche.attendre("aid => document.getElementById('constraints-container-' + aid)"
                       ".textContent.includes('obligatoire')", fiche.aid)
        assert _lignes(app, Constraint, fiche.aid) == ["Port des EPI obligatoire"]

    def test_annuler_l_edition_replie(self, fiche, decor):
        p = fiche.ouvrir(None)
        co = decor["co"]
        p.click(f"#constraint-{co} button[onclick^='showEditConstraintForm']")
        p.click(f"#edit-constraint-form-{co} button[onclick^='hideEditConstraintForm']")
        assert not p.is_visible(f"#edit-constraint-form-{co}")

    def test_modification_vide_refusee(self, fiche, decor):
        p = fiche.ouvrir(None)
        co = decor["co"]
        p.click(f"#constraint-{co} button[onclick^='showEditConstraintForm']")
        p.fill(f"#edit-constraint-input-{co}", "")
        p.click(f"#edit-constraint-form-{co} .icon-btn-success")
        assert fiche.alerte() == "Veuillez saisir une description."
        assert fiche.ecritures("/constraints") == []

    def test_supprimer_confirme_efface(self, app, fiche, decor):
        from Code.models.models import Constraint
        p = fiche.ouvrir(None)
        p.click(f"#constraint-{decor['co']} .icon-btn-danger")
        fiche.attendre("id => !document.getElementById('constraint-' + id)", decor["co"])
        assert fiche.dialogues == ["Confirmez-vous la suppression de cette contrainte ?"]
        assert _lignes(app, Constraint, fiche.aid) == []

    def test_supprimer_refuse_ne_touche_a_rien(self, app, fiche, decor):
        from Code.models.models import Constraint
        fiche.reponse_confirm = False
        p = fiche.ouvrir(None)
        p.click(f"#constraint-{decor['co']} .icon-btn-danger")
        p.wait_for_timeout(150)
        assert _lignes(app, Constraint, fiche.aid) == ["Port des EPI"]

    def test_rafraichissement_en_echec_alerte(self, fiche):
        fiche.pannes[("GET", f"/constraints/{fiche.aid}/render")] = (500, {})
        p = self._form(fiche)
        p.fill(f"#add-constraint-input-{fiche.aid}", "Z")
        p.click(f"#add-constraint-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Erreur lors du rafraîchissement des contraintes."


# ═══════════════════════════════════════════════════════════════════════════
#  HSC (Habiletés Socio-Cognitives)
# ═══════════════════════════════════════════════════════════════════════════

class TestHSC:

    def _form(self, fiche):
        p = fiche.ouvrir("softskills")
        p.click(f"#softskills-{fiche.aid} button[onclick^='showAddSoftskillForm']")
        return p

    def test_ajouter_une_hsc_l_ecrit_et_replie_le_formulaire(self, app, fiche):
        from Code.models.models import Softskill
        p = self._form(fiche)
        p.fill(f"#new-softskill-name-{fiche.aid}", "Adaptabilité")
        p.select_option(f"#new-softskill-level-{fiche.aid}", index=2)
        niveau = p.input_value(f"#new-softskill-level-{fiche.aid}")
        p.fill(f"#new-softskill-justif-{fiche.aid}", "Imprévus fréquents")
        p.click(f"#add-softskill-form-{fiche.aid} button[onclick^='submitAddSoftskill']")
        fiche.attendre("aid => document.getElementById('softskills-list-' + aid)"
                       ".textContent.includes('Adaptabilité')", fiche.aid)
        with app.app_context():
            ss = Softskill.query.filter_by(activity_id=fiche.aid,
                                           habilete="Adaptabilité").one()
            assert (ss.niveau, ss.justification) == (niveau, "Imprévus fréquents")
        assert not p.is_visible(f"#add-softskill-form-{fiche.aid}")
        assert p.input_value(f"#new-softskill-name-{fiche.aid}") == ""

    def test_ajout_sans_habilete_alerte(self, fiche):
        p = self._form(fiche)
        p.click(f"#add-softskill-form-{fiche.aid} button[onclick^='submitAddSoftskill']")
        assert fiche.alerte() == "Veuillez renseigner l'habileté et son niveau."
        assert fiche.ecritures("/softskills") == []

    def test_annuler_l_ajout_remet_le_niveau_par_defaut(self, fiche):
        p = self._form(fiche)
        p.fill(f"#new-softskill-name-{fiche.aid}", "brouillon")
        p.click(f"#add-softskill-form-{fiche.aid} button[onclick^='hideAddSoftskillForm']")
        assert not p.is_visible(f"#add-softskill-form-{fiche.aid}")
        assert p.input_value(f"#new-softskill-name-{fiche.aid}") == ""
        assert p.input_value(f"#new-softskill-level-{fiche.aid}") == "2 (Acquisition)"

    def test_erreur_serveur_a_l_ajout_est_montree(self, fiche):
        fiche.pannes[("POST", "/softskills/add")] = (400, {"error": "niveau invalide"})
        p = self._form(fiche)
        p.fill(f"#new-softskill-name-{fiche.aid}", "X")
        p.click(f"#add-softskill-form-{fiche.aid} button[onclick^='submitAddSoftskill']")
        assert fiche.alerte().endswith("niveau invalide")

    def test_le_bouton_justification_deplie_puis_replie(self, fiche, decor):
        p = fiche.ouvrir("softskills")
        ss = decor["ss"]
        bouton = f"#softskill-display-{ss} button[onclick^='toggleSoftskillJustification']"
        p.click(bouton)
        assert p.is_visible(f"#softskill-justif-{ss}")
        assert "Travail en binôme" in p.inner_text(f"#softskill-justif-{ss}")
        p.click(bouton)
        assert not p.is_visible(f"#softskill-justif-{ss}")

    def test_modifier_une_hsc_l_ecrit_en_base(self, app, fiche, decor):
        from Code.models.models import Softskill
        p = fiche.ouvrir("softskills")
        ss = decor["ss"]
        p.click(f"#softskill-display-{ss} button[onclick^='openEditSoftskill']")
        assert p.is_visible(f"#softskill-edit-{ss}")
        p.fill(f"#softskill-edit-input-{ss}", "Coopération active")
        p.fill(f"#softskill-edit-justif-{ss}", "Équipe de nuit")
        p.click(f"#softskill-edit-{ss} button[onclick^='submitEditSoftskill']")
        fiche.attendre("aid => document.getElementById('softskills-list-' + aid)"
                       ".textContent.includes('Coopération active')", fiche.aid)
        with app.app_context():
            db.session.expire_all()
            o = db.session.get(Softskill, ss)
            assert (o.habilete, o.justification) == ("Coopération active", "Équipe de nuit")

    def test_annuler_l_edition_revient_a_l_affichage(self, fiche, decor):
        p = fiche.ouvrir("softskills")
        ss = decor["ss"]
        p.click(f"#softskill-display-{ss} button[onclick^='openEditSoftskill']")
        p.click(f"#softskill-edit-{ss} button[onclick^='cancelEditSoftskill']")
        assert p.is_visible(f"#softskill-display-{ss}")
        assert not p.is_visible(f"#softskill-edit-{ss}")

    def test_modification_sans_habilete_refusee(self, fiche, decor):
        p = fiche.ouvrir("softskills")
        ss = decor["ss"]
        p.click(f"#softskill-display-{ss} button[onclick^='openEditSoftskill']")
        p.fill(f"#softskill-edit-input-{ss}", "")
        p.click(f"#softskill-edit-{ss} button[onclick^='submitEditSoftskill']")
        assert fiche.alerte() == "Veuillez renseigner l'habileté et son niveau."
        assert fiche.ecritures("/softskills") == []

    def test_supprimer_confirme_efface(self, app, fiche, decor):
        from Code.models.models import Softskill
        p = fiche.ouvrir("softskills")
        p.click(f"#softskill-display-{decor['ss']} .icon-btn-danger")
        fiche.attendre("id => !document.getElementById('softskill-' + id)", decor["ss"])
        assert fiche.dialogues == ["Voulez-vous vraiment supprimer cette HSC ?"]
        assert _lignes(app, Softskill, fiche.aid, "habilete") == []

    def test_supprimer_refuse_ne_touche_a_rien(self, app, fiche, decor):
        from Code.models.models import Softskill
        fiche.reponse_confirm = False
        p = fiche.ouvrir("softskills")
        p.click(f"#softskill-display-{decor['ss']} .icon-btn-danger")
        p.wait_for_timeout(150)
        assert _lignes(app, Softskill, fiche.aid, "habilete") == ["Coopération"]

    def test_suppression_refusee_par_le_serveur_alerte(self, fiche, decor):
        ss = decor["ss"]
        fiche.pannes[("DELETE", f"/softskills/{fiche.aid}/{ss}")] = (404, {"error": "absente"})
        p = fiche.ouvrir("softskills")
        p.click(f"#softskill-display-{ss} .icon-btn-danger")
        assert fiche.alerte().endswith("absente")


# ═══════════════════════════════════════════════════════════════════════════
#  LISTE : pagination, recherche, tout ouvrir, activité épinglée
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def liste(app, ids, navigateur):
    """Une carto à 23 activités (une page = 20) : « A01 » … « A23 »."""
    from Code.models.models import Activities, Entity
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        e = Entity(name=f"Carto {MARQUE} liste {tag}", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        acts = [Activities(entity_id=e.id, name=f"A{i:02d} {MARQUE}")
                for i in range(1, 24)]
        db.session.add_all(acts)
        db.session.commit()
        d = {"entite": e.id, "ids": {a.name[:3]: a.id for a in acts}}
    f = Fiche(navigateur, _client_flask(app, ids["user_id"], d["entite"]), None)
    f.d = d
    yield f
    f.fermer()
    with app.app_context():
        db.session.rollback()
        Activities.query.filter_by(entity_id=d["entite"]).delete()
        obj = db.session.get(Entity, d["entite"])
        if obj is not None:
            db.session.delete(obj)
        db.session.commit()


def _cartes(p, racine="#main-activities-list"):
    return p.eval_on_selector_all(
        f"{racine} .activity-container",
        "els => els.filter(e => e.style.display !== 'none').map(e => e.querySelector('h2').textContent.slice(0, 3))")


class TestListeDesActivites:

    def _ouvrir(self, f, qs=""):
        p = f.page
        p.goto(ORIGINE + "/activities/view" + qs)
        p.add_style_tag(content="#welcome-popup-overlay{display:none!important}")
        return p

    def test_premiere_page_de_vingt_et_bouton_charger_plus(self, liste):
        p = self._ouvrir(liste)
        assert _cartes(p) == [f"A{i:02d}" for i in range(1, 21)]
        assert p.is_visible("#btn-load-more")

    def test_charger_plus_ajoute_la_suite_et_masque_le_bouton(self, liste):
        p = self._ouvrir(liste)
        p.click("#btn-load-more")
        liste.attendre("() => document.querySelectorAll('#main-activities-list .activity-container').length === 23")
        assert _cartes(p)[-3:] == ["A21", "A22", "A23"]
        assert not p.is_visible("#btn-load-more")
        assert p.inner_text("#load-more-label").strip() == "Charger plus"

    def test_recherche_interroge_le_serveur_et_compte_les_resultats(self, liste):
        p = self._ouvrir(liste)
        p.fill("#activity-search", "a2")
        liste.attendre("() => /résultat/.test(document.getElementById('activity-search-count').textContent)")
        assert sorted(_cartes(p)) == ["A20", "A21", "A22", "A23"]
        assert p.inner_text("#activity-search-count") == "4 résultats"
        assert not p.is_visible("#btn-load-more")

    def test_un_seul_resultat_est_au_singulier(self, liste):
        p = self._ouvrir(liste)
        p.fill("#activity-search", "A07")
        liste.attendre("() => /résultat/.test(document.getElementById('activity-search-count').textContent)")
        assert p.inner_text("#activity-search-count") == "1 résultat"

    def test_vider_la_recherche_efface_le_compteur_et_rend_le_bouton(self, liste):
        p = self._ouvrir(liste)
        p.fill("#activity-search", "A07")
        liste.attendre("() => /résultat/.test(document.getElementById('activity-search-count').textContent)")
        p.fill("#activity-search", "")
        assert p.inner_text("#activity-search-count") == ""
        assert p.is_visible("#btn-load-more")

    def test_recherche_en_panne_efface_le_compteur(self, liste):
        p = self._ouvrir(liste)
        p.route(ORIGINE + "/activities/view/search**", lambda r: r.abort())
        p.fill("#activity-search", "A0")
        liste.attendre("() => document.getElementById('activity-search-count').textContent === ''")
        assert liste.erreurs == []

    def test_tout_ouvrir_puis_tout_fermer(self, liste):
        p = self._ouvrir(liste)
        p.click("#btn-expand-all")
        ouverts = p.eval_on_selector_all(
            "#main-activities-list .activity-content",
            "els => els.filter(e => e.style.display === 'block').length")
        assert ouverts == 20
        assert p.inner_text("#btn-expand-all span") == "Tout fermer"
        assert p.inner_text(f"#icon-{liste.d['ids']['A01']}") == "▼"
        p.click("#btn-expand-all")
        assert p.eval_on_selector_all(
            "#main-activities-list .activity-content",
            "els => els.filter(e => e.style.display === 'block').length") == 0
        assert p.inner_text("#btn-expand-all span") == "Tout ouvrir"

    def test_tout_ouvrir_ignore_les_cartes_masquees_par_la_recherche(self, liste):
        p = self._ouvrir(liste)
        p.click("#btn-load-more")
        liste.attendre("() => document.querySelectorAll('#main-activities-list .activity-container').length === 23")
        p.evaluate("""() => document.querySelectorAll('#main-activities-list .activity-container')
                       .forEach((c, i) => { if (i) c.style.display = 'none'; })""")
        p.click("#btn-expand-all")
        assert p.eval_on_selector_all(
            ".activity-content", "els => els.filter(e => e.style.display === 'block').length") == 1

    def test_activite_epinglee_est_sortie_dans_la_section_speciale(self, liste):
        cible = liste.d["ids"]["A15"]
        p = self._ouvrir(liste, f"?activity_id={cible}&from=carto")
        assert p.is_visible("#special-activity-section")
        assert _cartes(p, "#special-activity-inner") == ["A15"]
        assert "A15" not in _cartes(p)

    def test_charger_plus_avec_epinglee_ne_la_redouble_pas(self, liste):
        cible = liste.d["ids"]["A15"]
        p = self._ouvrir(liste, f"?activity_id={cible}")
        while p.is_visible("#btn-load-more"):
            n = len(_cartes(p))
            p.click("#btn-load-more")
            liste.attendre("n => document.querySelectorAll('#main-activities-list .activity-container').length > n", n)
        noms = _cartes(p) + _cartes(p, "#special-activity-inner")
        assert sorted(noms) == [f"A{i:02d}" for i in range(1, 24)]

    def test_fermer_la_section_speciale_revient_a_la_liste_propre(self, liste):
        cible = liste.d["ids"]["A15"]
        p = self._ouvrir(liste, f"?activity_id={cible}")
        with p.expect_navigation():
            p.click("#btn-close-special")
        assert p.url == ORIGINE + "/activities/view"

    def test_activite_epinglee_inconnue_laisse_la_section_masquee(self, liste):
        p = self._ouvrir(liste, "?activity_id=999999")
        assert not p.is_visible("#special-activity-section")
        assert len(_cartes(p)) == 10
