# -*- coding: utf-8 -*-
"""Les retours du pilote du 29/11/2026, hors sauvegarde de carto.

La destruction de données à l'enregistrement d'une carto — garants réaffectés,
rôles disparus, rattachements perdus — vit dans `test_176`. Ici : les défauts
d'écran signalés dans la même salve.
"""
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(RACINE, "static")
GABARITS = os.path.join(RACINE, "Code", "routes", "templates")


def _lire(*bouts):
    chemin = os.path.join(*bouts)
    if not os.path.exists(chemin):
        pytest.skip("fichier absent (arbre d'image) : " + chemin)
    with open(chemin, encoding="utf-8") as fh:
        return fh.read()


def _js_nu(src):
    """Sans les commentaires : un commentaire qui explique une garde la CITE
    forcément, et le contrôle s'attrape alors sur sa propre explication."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*//.*$", "", src, flags=re.M)


# ─────────────────────────────────────────────────────────────────────────────
# « Le compteur de tâches ne se rafraîchit pas toujours en temps réel »
# ─────────────────────────────────────────────────────────────────────────────

class TestLeCompteurSansTachesSuitLesEcritures:

    def test_la_route_rend_le_compte(self, auth_client):
        r = auth_client.get("/activities/view/sans-taches/compte")
        assert r.status_code == 200
        assert isinstance(r.get_json().get("n"), int)

    def test_le_compte_BAISSE_quand_une_activite_recoit_sa_premiere_tache(
            self, app, auth_client, ids):
        """Le cœur du signalement : c'est pendant le premier remplissage
        qu'on regarde ce chiffre, et il restait celui de l'arrivée."""
        from Code.extensions import db
        from Code.models.models import Activities, Task

        with app.app_context():
            a = Activities(entity_id=ids["entity_id"], name="Sans tâche T177")
            db.session.add(a)
            db.session.commit()
            aid = a.id

        with auth_client.session_transaction() as s:
            s["active_entity_id"] = ids["entity_id"]
        try:
            avant = auth_client.get(
                "/activities/view/sans-taches/compte").get_json()["n"]

            with app.app_context():
                db.session.add(Task(activity_id=aid, name="Tâche T177"))
                db.session.commit()

            apres = auth_client.get(
                "/activities/view/sans-taches/compte").get_json()["n"]
            assert apres == avant - 1, (
                "le compteur ne suit pas l'arrivée d'une tâche")
        finally:
            with app.app_context():
                Task.query.filter_by(activity_id=aid).delete(
                    synchronize_session=False)
                a = db.session.get(Activities, aid)
                if a:
                    db.session.delete(a)
                db.session.commit()

    def test_le_compteur_porte_une_ancre_et_son_script(self):
        gab = _lire(GABARITS, "display_list.html")
        assert 'id="n-sans-taches"' in gab, (
            "sans ancre, rien ne peut mettre le chiffre à jour")
        assert "compte_sans_taches.js" in gab

    def test_on_ne_relit_QUE_sur_une_ecriture_de_tache(self):
        """⚠️ Relire sur n'importe quelle écriture ferait un aller-retour à
        chaque clic de la page, pour un chiffre qui n'aurait pas bougé."""
        js = _js_nu(_lire(STATIC, "js", "compte_sans_taches.js"))
        assert "indexOf('/tasks')" in js
        assert "ECRITURES[methode]" in js and "reponse.ok" in js

    def test_la_valeur_connue_survit_a_un_echec(self):
        """Un compteur qui se viderait sur une coupure réseau mentirait plus
        que celui qui reste à sa dernière valeur."""
        js = _js_nu(_lire(STATIC, "js", "compte_sans_taches.js"))
        assert ".catch(" in js


# ─────────────────────────────────────────────────────────────────────────────
# « L'application affiche une partie du code HTML »
# ─────────────────────────────────────────────────────────────────────────────

class TestLeDepotDeFichierNAffichePlusSaBalise:

    def test_le_libelle_du_depot_est_rendu_tel_qu_il_se_lit(self):
        """`fp.drag_or` porte un <span> : rendue sans `| safe`, la balise
        s'affichait en clair sous chaque champ de dépôt de fichier.

        ⚠️ Le contrôle GÉNÉRAL — aucune clé à balise rendue sans `| safe`,
        sur tous les gabarits — vit dans `test_85` : c'est une famille, pas
        un cas isolé (les deux descriptions de la page Temps, le 08/11)."""
        for nom in ("tasks_partial.html", "activity_constraints.html",
                    "constraints_partial.html"):
            gab = _lire(GABARITS, nom)
            assert "{{ t('fp.drag_or') }}" not in gab, (
                nom + " : la balise s'affichera en clair")


# ─────────────────────────────────────────────────────────────────────────────
# « Ces activités ne devraient pas être référencées dans l'entité en cours »
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def hachuree(app, ids):
    """Une activité posée en HACHURÉ : elle vit dans une autre carto, et
    n'est ici que pour tenir une liaison."""
    from Code.extensions import db
    from Code.models.models import Activities

    with app.app_context():
        a = Activities(entity_id=ids["entity_id"], name="Venue d'ailleurs T177",
                       shape_id="t177-extco", shape_subtype="extco")
        db.session.add(a)
        db.session.commit()
        aid = a.id
    yield aid
    with app.app_context():
        a = db.session.get(Activities, aid)
        if a:
            db.session.delete(a)
            db.session.commit()


class TestUneActiviteHachureeNEstPasDeCetteCarto:

    def test_elle_ne_figure_PAS_dans_la_liste(self, app, auth_client, ids,
                                              hachuree):
        with auth_client.session_transaction() as s:
            s["active_entity_id"] = ids["entity_id"]
        r = auth_client.get("/activities/view")
        assert r.status_code == 200
        assert "Venue d'ailleurs T177" not in r.get_data(as_text=True), (
            "une coquille d'une autre carto est listée comme une activité d'ici")

    def test_elle_ne_gonfle_PAS_le_compteur_sans_taches(self, app, auth_client,
                                                        ids, hachuree):
        """⚠️ Elle n'aura JAMAIS de tâche ici — ses tâches vivent dans la carto
        d'origine. Comptée, elle restait pour toujours dans « ce qui reste à
        faire »."""
        with auth_client.session_transaction() as s:
            s["active_entity_id"] = ids["entity_id"]
        from Code.extensions import db
        from Code.models.models import Activities

        n = auth_client.get(
            "/activities/view/sans-taches/compte").get_json()["n"]
        with app.app_context():
            a = db.session.get(Activities, hachuree)
            a.shape_subtype = "normal"      # la même, mais « d'ici »
            db.session.commit()
        n2 = auth_client.get(
            "/activities/view/sans-taches/compte").get_json()["n"]

        assert n2 == n + 1, (
            "le sous-type hachuré ne change rien au compteur : il n'est donc "
            "pas écarté")

    def test_la_recherche_ne_la_remonte_pas(self, app, auth_client, ids,
                                            hachuree):
        with auth_client.session_transaction() as s:
            s["active_entity_id"] = ids["entity_id"]
        r = auth_client.get("/activities/view/search?q=Venue+d")
        assert r.status_code == 200
        assert "Venue d'ailleurs T177" not in r.get_data(as_text=True)

    def test_le_clic_sur_la_carte_montre_OU_elle_vit(self):
        """Au lieu d'ouvrir la coquille locale, vide."""
        js = _js_nu(_lire(STATIC, "js", "activities_map.js"))
        i = js.index("if (e.data.t === \"shape-click\")")
        bloc = js[i:i + 1400]
        assert "_handleHachuredClick" in bloc, (
            "le clic normal navigue encore vers l'activité locale")
        assert "'extco'" in bloc and "'external'" in bloc

    def test_la_regle_est_celle_du_socle_et_pas_une_seconde_liste(self):
        """⚠️ Deux listes de sous-types finiraient par diverger, et l'écran
        dirait alors autre chose que le palier."""
        vue = _lire(RACINE, "Code", "routes", "activities_view.py")
        assert "HORS_CARTO" in vue, (
            "les sous-types sont réécrits au lieu d'être repris du socle")


# ─────────────────────────────────────────────────────────────────────────────
# « Cliquer la notification ne change pas d'entité »
# ─────────────────────────────────────────────────────────────────────────────

class TestLaFenetreDExamenMeneALaCarto:
    """La fenêtre montre TOUTES les propositions, toutes cartos — c'est voulu :
    un coordinateur ne doit pas activer chaque carto pour voir ce qui
    l'attend. Ce qui manquait, c'est la porte vers celle qu'on lit."""

    def test_le_detail_porte_une_porte_vers_sa_carto(self):
        js = _js_nu(_lire(STATIC, "js", "carto_examen.js"))
        assert js.count("data-ouvrir=") == 2, (
            "les DEUX détails — carto et activité — doivent y mener")

    def test_elle_bascule_l_entite_active_puis_recharge(self):
        js = _js_nu(_lire(STATIC, "js", "carto_examen.js"))
        i = js.index("data-ouvrir]")
        bloc = js[i:i + 700]
        assert "/activate" in bloc and "method: 'POST'" in bloc
        assert "window.location.reload()" in bloc

    def test_elle_ne_s_affiche_PAS_sur_la_carto_deja_ouverte(self):
        """Un bouton qui ne mène nulle part n'est pas un bouton.

        ⚠️ On exige la garde dans les DEUX détails : `in js` passait au vert
        en n'en gardant qu'un sur deux."""
        js = _js_nu(_lire(STATIC, "js", "carto_examen.js"))
        assert js.count("!estActive(r.entity_id)") == 2

    def test_elle_est_offerte_meme_a_qui_ne_tranche_pas(self):
        """⚠️ C'est une navigation, pas une décision : elle vit HORS du bloc
        `can_review`, sinon un lecteur ne pourrait pas aller voir la carto."""
        js = _lire(STATIC, "js", "carto_examen.js")
        for m in re.finditer(r"data-ouvrir=", js):
            avant = js[:m.start()]
            # le `${r.can_review ? ...` le plus proche AVANT doit être APRÈS
            # le bouton, donc absent de ce qui précède immédiatement.
            dernier = avant.rfind("r.can_review")
            assert dernier == -1 or (m.start() - dernier) > 400, (
                "le bouton est enfermé dans le bloc qui tranche")

    def test_le_libelle_passe_par_le_catalogue_dans_les_deux_langues(self):
        from Code.translations import TRANSLATIONS
        for langue in ("fr", "en"):
            assert TRANSLATIONS[langue].get("examen.ouvrir_carto"), langue
        assert (TRANSLATIONS["fr"]["examen.ouvrir_carto"]
                != TRANSLATIONS["en"]["examen.ouvrir_carto"])
        gab = _lire(GABARITS, "carto_examen_modal.html")
        assert "examen.ouvrir_carto" in gab, (
            "la clé n'est pas injectée : l'écran afficherait son nom brut")

    def test_le_bouton_a_un_style(self):
        """⚠️ On vise la RÈGLE du bouton, pas son nom : `.cex-ouvrir` est une
        sous-chaîne de `.cex-ouvrir-l`, et le cliquet restait vert en perdant
        celle qui compte."""
        css = _lire(RACINE, "static", "carto_examen.css")
        assert ".cex-ouvrir {" in css
