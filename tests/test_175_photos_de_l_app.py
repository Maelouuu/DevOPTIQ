# tests/test_175_photos_de_l_app.py
"""
Les photos de l'application : ce que la machine essaie, et ce qu'elle montre.

Le panel de tests disait « 5 176 vérifications passées » et personne ne
pouvait rien en faire — il fallait le croire. Les photos montrent : chaque
geste porte son avant et son après, et une phrase en français.

Ce fichier garde les trois choses qui font la différence entre un outil sûr
et un outil dangereux :

1. **Rien ne s'écrit.** `prendre.py` avorte toute requête qui modifierait
   quelque chose. Sans ce barrage, un geste mal écrit abîmerait une carto le
   jour où l'on photographierait une instance en service.
2. **Le cadrage est COURT.** Une capture d'écran entier réduite dans une
   carte ne montre rien — mesuré, les activités y font dix pixels. C'est le
   défaut qui tuerait l'idée en silence : les photos seraient là, et
   illisibles.
3. **Le hub ne croit personne.** L'envoi exige un jeton, comparé en temps
   constant.

⚠️ Les cas qui lisent `hub/` SAUTENT dans l'arbre d'image : le hub est un
service séparé et la purge bytecode retire ses `.py`. Même garde que
`test_124`.
"""
import importlib.util
import json
import os
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTILS = os.path.join(RACINE, "tools", "photos")
HUB = os.path.join(RACINE, "hub")

# ⚠️⚠️ `tools/` est exclu du contexte de build : dans l'arbre d'image, ces
# fichiers n'existent PAS. Les gardes écrites d'abord arrivaient trop tard —
# elles LISAIENT le fichier avant de vérifier son contenu, d'où une
# FileNotFoundError au lieu d'un saut, et **16 rouges à chaque exécution** sur
# l'instance. Or la règle du dépôt est nette : un contrôle qui rougit toujours
# n'est plus lu, et le jour où il a raison personne ne regarde.
#
# ⚠️ La condition porte sur l'ABSENCE du fichier, jamais sur un drapeau de
# branche ni sur une variable d'environnement : le contrôle garde donc tout son
# sens là où ces outils se rédigent — sur un poste et en CI, les deux endroits
# où une photo se met au point.
sans_outils = pytest.mark.skipif(
    not os.path.exists(os.path.join(OUTILS, "gestes.py")),
    reason="tools/photos absent (arbre d'image) — contrôle de source")


def _lire(chemin):
    """⚠️ Saute si le fichier n'est pas là, au lieu de lever.

    `hub/` et `tools/` sont tous deux retirés de l'arbre d'image ; sans ce
    garde-fou, un contrôle de source y rougit pour une raison qui n'a rien à
    voir avec ce qu'il vérifie.
    """
    if not os.path.exists(chemin):
        pytest.skip("fichier absent (arbre d'image) : " + chemin)
    with open(chemin, encoding="utf-8") as fh:
        return fh.read()


def _sans_commentaires(py):
    """⚠️ Un contrôle qui cherche une chaîne s'attrape sur le COMMENTAIRE qui
    l'explique — et un commentaire qui justifie une garde la cite forcément.
    Douzième fois que ce piège se présente dans ce dépôt.

    ⚠️ Les DOCSTRINGS comptent aussi : `hmac.compare_digest` est cité dans
    celle qui explique pourquoi on ne compare pas avec `==`. Mon premier
    cliquet est resté VERT pour cette seule raison."""
    sortie, dans_doc, delim = [], False, None
    for ligne in py.splitlines():
        nue = ligne.strip()
        if dans_doc:
            if delim in nue:
                dans_doc = False
            continue
        if nue.startswith("#"):
            continue
        for d in ('"""', "'''"):
            if nue.startswith(d) or nue.startswith('r' + d):
                reste = nue.split(d, 1)[1]
                if d not in reste:
                    dans_doc, delim = True, d
                nue = ""
                break
        if not nue:
            continue
        sortie.append(ligne.split("  # ")[0])
    return "\n".join(sortie)


def _etape_yml(y, nom):
    """Le bloc d'UNE étape de workflow, borné à la suivante.

    ⚠️ Une fenêtre de n caractères déborde sur l'étape d'après : mes deux
    premiers cliquets de CI lisaient le `if: always()` de l'étape SUIVANTE et
    restaient verts."""
    apres = y.split(nom, 1)[1]
    fin = apres.find("\n      - name:")
    return apres[:fin if fin > 0 else len(apres)]


def _module_hub(nom):
    """Charge un module du hub, ou saute s'il n'est pas là."""
    chemin = os.path.join(HUB, nom + ".py")
    if not os.path.exists(chemin):
        pytest.skip("hub/%s.py absent — arbre d'image (bytecode seul)" % nom)
    spec = importlib.util.spec_from_file_location("hub_" + nom, chemin)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["hub_" + nom] = mod
    spec.loader.exec_module(mod)
    return mod


# ══════════════════════════════════════════════════════════════════════════
# 1. Rien ne s'écrit
# ══════════════════════════════════════════════════════════════════════════

@sans_outils
class TestAucuneEcritureNePart:
    def test_les_quatre_methodes_sont_barrees(self):
        py = _sans_commentaires(_lire(os.path.join(OUTILS, "prendre.py")))
        for m in ("POST", "PUT", "PATCH", "DELETE"):
            assert '"%s"' % m in py, m

    def test_le_barrage_AVORTE_la_requete(self):
        """Un barrage qui laisserait passer en journalisant ne barre rien."""
        py = _sans_commentaires(_lire(os.path.join(OUTILS, "prendre.py")))
        corps = py.split("def _barrage", 1)[1].split("\ndef ", 1)[0]
        assert "route.abort()" in corps, corps[:400]

    def test_seule_la_connexion_a_un_passe_droit(self):
        """⚠️ Un passe-droit de plus, et une écriture repasse. La liste est la
        garantie : elle se lit d'un coup d'œil."""
        py = _lire(os.path.join(OUTILS, "prendre.py"))
        bloc = py.split("PASSE_DROIT", 1)[1].split("\n\n", 1)[0]
        assert bloc.count('"') == 2, bloc

    def test_aucun_geste_n_appelle_une_route_d_ecriture(self):
        """Le cahier des gestes ne doit même pas ESSAYER d'écrire."""
        py = _sans_commentaires(_lire(os.path.join(OUTILS, "gestes.py")))
        for interdit in ("fetch(", "XMLHttpRequest", "saveJSON", "/api/save",
                         "form.submit"):
            assert interdit not in py, interdit

    def test_le_compte_rendu_DIT_combien_ont_ete_bloquees(self):
        """Sans ce chiffre, « rien ne s'est écrit » est une promesse ; avec,
        c'est une mesure."""
        py = _lire(os.path.join(OUTILS, "prendre.py"))
        assert '"ecritures_bloquees"' in py


# ══════════════════════════════════════════════════════════════════════════
# 2. Le cadrage
# ══════════════════════════════════════════════════════════════════════════

@sans_outils
class TestLeCadrageEstCourt:
    def test_la_vue_est_ZOOMEE_sur_la_zone(self):
        """⚠️ Le cœur du procédé. Sans zoom, la carto entière tient dans
        l'image et les activités font dix pixels — les photos existent et ne
        montrent rien."""
        py = _lire(os.path.join(OUTILS, "prendre.py"))
        assert "cartoViewport.set" in py
        assert "Math.min(v.width / lz, v.height / hz)" in py

    def test_chaque_geste_de_carto_rend_une_ZONE(self):
        """Un geste qui ne dit pas où regarder photographie n'importe quoi."""
        sys.path.insert(0, OUTILS)
        try:
            import gestes as cahier
        finally:
            sys.path.pop(0)
        for g in cahier.GESTES:
            if g.get("surcarto", True) and g.get("agir"):
                assert g.get("preparer"), g["cle"]
                assert "return {" in g["preparer"], g["cle"]

    def test_un_panneau_se_cadre_sur_LUI_MEME(self):
        """⚠️ Une fenêtre devinée rate sa cible dès qu'une barre change de
        hauteur : mesuré, ma première tentative sur le menu des bandes a
        photographié la carto."""
        py = _lire(os.path.join(OUTILS, "prendre.py"))
        assert "def cadre_element" in py
        assert "bounding_box()" in py
        sys.path.insert(0, OUTILS)
        try:
            import gestes as cahier
        finally:
            sys.path.pop(0)
        menu = [g for g in cahier.GESTES if g["cle"] == "carto_bandes_masquees"]
        assert menu and menu[0].get("cadrer_sur"), "le menu doit se cadrer sur lui-même"


# ══════════════════════════════════════════════════════════════════════════
# 3. Le cahier des gestes se lit
# ══════════════════════════════════════════════════════════════════════════

@sans_outils
class TestLeCahierSeLit:
    def _cahier(self):
        sys.path.insert(0, OUTILS)
        try:
            import gestes as cahier
            return cahier.GESTES
        finally:
            sys.path.pop(0)

    def test_chaque_geste_porte_ses_quatre_phrases(self):
        for g in self._cahier():
            for champ in ("cle", "domaine", "geste", "attendu", "page"):
                assert g.get(champ), (g.get("cle"), champ)

    def test_les_phrases_sont_en_FRANCAIS_et_sans_jargon(self):
        """C'est tout l'objet : quelqu'un qui ne connaît pas le code doit
        comprendre ce qui a été essayé."""
        jargon = ("assert", "None", "null", "selector", "DOM", "px)", "API",
                  "endpoint", "JSON", "test_")
        for g in self._cahier():
            for champ in ("geste", "attendu"):
                for mot in jargon:
                    assert mot not in g[champ], (g["cle"], champ, mot)

    def test_les_cles_font_des_noms_de_fichier(self):
        vues = set()
        for g in self._cahier():
            c = g["cle"]
            assert c.replace("_", "").isalnum(), c
            assert c not in vues, "deux gestes portent la clé %s" % c
            vues.add(c)

    def test_il_y_a_de_quoi_faire_un_ecran(self):
        """⚠️ Garde-fou de volume : trois gestes ne font pas un état de l'app,
        et un cahier vidé passerait tous les autres cas au vert."""
        cahier = self._cahier()
        assert len(cahier) >= 10, len(cahier)
        assert len({g["domaine"] for g in cahier}) >= 4


# ══════════════════════════════════════════════════════════════════════════
# 4. Le hub : recevoir, ranger, servir
# ══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def mod():
    return _module_hub("photos")


class TestLeHubRangeEtSert:
    def _lot(self):
        return ({"pris_le": "2026-11-29T18:00:00", "duree_s": 49,
                 "ecritures_bloquees": 7,
                 "gestes": [
                     {"cle": "a", "domaine": "Cartographie", "geste": "Bouger",
                      "attendu": "ça suit", "constate": "ça a suivi",
                      "verdict": "ok", "avant": "a_avant.png",
                      "apres": "a_apres.png"},
                     {"cle": "b", "domaine": "Les activités", "geste": "Ouvrir",
                      "attendu": "ça s'affiche", "constate": "vide",
                      "verdict": "ko", "avant": "b_avant.png", "apres": None},
                 ]},
                {"a_avant.png": "data:image/png;base64,AAAA",
                 "a_apres.png": "data:image/png;base64,BBBB",
                 "b_avant.png": "data:image/png;base64,CCCC"})

    def test_un_lot_se_range_et_se_relit(self, mod):
        bilan, images = self._lot()
        mod.ranger("essai", bilan, images, env={})
        assert mod.bilan("essai", env={})["duree_s"] == 49
        assert mod.image("essai", "a_avant.png", env={}).endswith("AAAA")

    def test_un_nouveau_lot_REMPLACE_le_precedent(self, mod, tmp_path):
        """⚠️ Un lot par branche. Empiler l'historique ferait grossir la base
        sans fin pour une page qui ne montre que « ce matin » — et
        l'historique des verdicts vit déjà dans la CI, gratuitement.

        ⚠️ Sur une BASE, pas sur le repli mémoire : celui-ci remplace le
        dictionnaire entier de toute façon, donc il ne peut pas voir un
        DELETE manquant. Mon premier cliquet restait vert pour cela."""
        if mod.create_engine is None:
            pytest.skip("sqlalchemy absent")
        env = {"HUB_ATELIER_DB": "sqlite:///" + str(tmp_path / "p.db")}
        mod._moteur = None
        mod._prepare = False
        try:
            bilan, images = self._lot()
            mod.ranger("essai2", bilan, images, env=env)
            assert mod.image("essai2", "a_avant.png", env=env) is not None
            mod.ranger("essai2", {"pris_le": "x", "gestes": []}, {}, env=env)
            assert mod.bilan("essai2", env=env)["gestes"] == []
            assert mod.image("essai2", "a_avant.png", env=env) is None
        finally:
            mod._moteur = None
            mod._prepare = False

    def test_le_domaine_qui_COINCE_passe_en_premier(self, mod):
        """On vient voir ce qui ne va pas, pas relire la liste dans l'ordre
        où la machine l'a jouée."""
        bilan, _ = self._lot()
        doms = mod.par_domaine(bilan)
        assert doms[0]["domaine"] == "Les activités"
        assert doms[0]["ko"] == 1

    def test_le_verdict_se_dit_en_francais(self, mod):
        bilan, _ = self._lot()
        assert mod.resume(bilan)["phrase"] == "1 geste ne marche pas"
        bon = {"gestes": [{"verdict": "ok"}, {"verdict": "ok"}]}
        assert mod.resume(bon)["phrase"] == "Les 2 gestes marchent"
        assert mod.resume(None)["etat"] == "vide"

    def test_un_envoi_trop_lourd_est_refuse(self, mod):
        """La route est ouverte à un robot : elle ne doit pas pouvoir remplir
        la base."""
        with pytest.raises(ValueError):
            mod.ranger("essai", {"gestes": []},
                       {"x%d.png" % i: "d" for i in range(mod.IMAGES_MAX + 1)},
                       env={})
        with pytest.raises(ValueError):
            mod.ranger("essai", {"gestes": []},
                       {"gros.png": "d" * (mod.TAILLE_MAX + 1)}, env={})

    def test_sans_base_la_page_marche_quand_meme(self, mod):
        """On ne demande pas un secret avant la première photo."""
        assert mod.disponible(env={}) is False
        mod.ranger("sansbase", {"pris_le": "z", "gestes": []}, {}, env={})
        assert mod.bilan("sansbase", env={}) is not None

    def test_le_pilote_postgresql_est_NOMME(self, mod):
        """⚠️ `postgresql://` seul désignait psycopg2 en SQLAlchemy 2.0 et
        désigne psycopg v3 depuis la 2.1 : sans le nommer, toute lecture meurt
        sans qu'un commit ne change. C'est arrivé au hub."""
        u = mod.url_base({"HUB_ATELIER_DB": "postgresql://u:p@h/db"})
        assert u.startswith("postgresql+psycopg2://")

    def test_une_variable_VIDE_vaut_absente(self, mod):
        """⚠️ `--set-env-vars` CRÉE la variable même quand le secret n'existe
        pas : elle arrive présente et vide, et `getenv` ne regarde alors
        jamais son défaut."""
        assert mod.url_base({"HUB_ATELIER_DB": ""}) == ""
        assert mod.url_base({"HUB_ATELIER_DB": "   "}) == ""


class TestLeHubNeCroitPersonne:
    def test_l_envoi_exige_un_jeton(self):
        py = _sans_commentaires(_lire(os.path.join(HUB, "app.py")))
        if "api_photos_envoyer" not in py:
            pytest.skip("hub/app.py absent — arbre d'image")
        corps = py.split("def api_photos_envoyer", 1)[1].split("\n@app.route", 1)[0]
        assert "jeton_attendu" in corps
        assert "403" in corps

    def test_la_comparaison_est_en_temps_CONSTANT(self):
        """⚠️ Un `==` s'arrête au premier caractère différent : le jeton se
        devine au chronomètre."""
        py = _sans_commentaires(_lire(os.path.join(HUB, "app.py")))
        if "api_photos_envoyer" not in py:
            pytest.skip("hub/app.py absent — arbre d'image")
        corps = py.split("def api_photos_envoyer", 1)[1].split("\n@app.route", 1)[0]
        assert "hmac.compare_digest" in corps

    def test_sans_jeton_pose_l_envoi_est_refuse(self):
        """Sinon n'importe qui afficherait de fausses photos sur cet écran."""
        py = _sans_commentaires(_lire(os.path.join(HUB, "app.py")))
        if "api_photos_envoyer" not in py:
            pytest.skip("hub/app.py absent — arbre d'image")
        corps = py.split("def api_photos_envoyer", 1)[1].split("\n@app.route", 1)[0]
        assert "503" in corps

    @sans_outils
    def test_le_jeton_ne_passe_PAS_en_argument(self):
        """Une ligne de commande se lit dans `ps`, dans les journaux de la CI
        et dans l'historique du shell."""
        py = _lire(os.path.join(OUTILS, "envoyer.py"))
        assert 'environ.get("HUB_PHOTOS_TOKEN")' in py
        assert "sys.argv" not in py.split("jeton =", 1)[1].split("\n", 1)[0]


# ══════════════════════════════════════════════════════════════════════════
# 5. L'écran dit ce qu'il ne sait pas
# ══════════════════════════════════════════════════════════════════════════

class TestLEcranResteHonnete:
    def test_la_page_dit_ce_que_les_photos_NE_disent_pas(self):
        """Sans cela on refait la boîte noire, en plus joli."""
        chemin = os.path.join(HUB, "templates", "photos.html")
        if not os.path.exists(chemin):
            pytest.skip("gabarit absent — arbre d'image")
        html = _lire(chemin)
        assert "ne disent pas" in html
        assert "/panel" in html, "le détail des tests doit rester joignable"

    def test_l_ecran_dit_que_rien_n_a_ete_enregistre(self):
        """C'est ce qui rend l'outil sûr, et personne ne le devinerait.

        ⚠️ On vise la GARDE, pas le nom : `ecritures_bloquees` apparaît
        quatre fois dans la phrase elle-même, et chercher le nom laissait le
        cas vert quand la condition sautait."""
        chemin = os.path.join(HUB, "static", "photos.js")
        if not os.path.exists(chemin):
            pytest.skip("photos.js absent — arbre d'image")
        js = _lire(chemin)
        assert "lot.ecritures_bloquees != null" in js
        assert "bloqu" in js, "la phrase doit dire que rien ne s'est écrit"

    def test_la_nav_garde_NEUF_entrees(self):
        """⚠️ La nav déborde à dix : c'est écrit dans hub.css, et l'entrée
        « Tests » a été remplacée plutôt qu'ajoutée."""
        chemin = os.path.join(HUB, "inventaire.py")
        if not os.path.exists(chemin):
            pytest.skip("inventaire.py absent — arbre d'image")
        inv = _module_hub("inventaire")
        assert len(inv.PAGES) == 9, len(inv.PAGES)
        assert any(p["cle"] == "photos" for p in inv.PAGES)


# ══════════════════════════════════════════════════════════════════════════
# 6. La CI
# ══════════════════════════════════════════════════════════════════════════

class TestLaCIPrendLesPhotos:
    def _yml(self):
        chemin = os.path.join(RACINE, ".github", "workflows", "tests.yml")
        if not os.path.exists(chemin):
            pytest.skip(".github absent — arbre d'image")
        return _lire(chemin)

    def test_les_photos_sont_prises_a_chaque_livraison(self):
        y = self._yml()
        assert "tools/photos/prendre.py" in y
        assert "tools/photos/envoyer.py" in y

    def test_elles_sont_prises_MEME_quand_les_tests_cassent(self):
        """C'est justement là qu'on veut voir à quoi l'écran ressemble."""
        bloc = _etape_yml(self._yml(), "- name: Photographier l'application")
        assert "if: always()" in bloc, bloc

    def test_des_photos_manquantes_ne_cassent_PAS_la_livraison(self):
        y = self._yml()
        for etape in ("- name: Photographier l'application",
                      "- name: Envoyer les photos au hub"):
            bloc = _etape_yml(y, etape)
            assert "continue-on-error: true" in bloc, (etape, bloc)
