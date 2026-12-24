# -*- coding: utf-8 -*-
"""L'assistant OPTIQ de la fiche activité (`chatbot.js`), EXÉCUTÉ.

Seules ses routes et sa source étaient vérifiées. Ici la vraie fenêtre tourne
dans Chromium (banc de `test_205`) : le contexte et l'injection passent par les
VRAIES routes, avec effet lu en base ; seule la réponse de l'IA
(`/api/chatbot/chat`) est forgée.

Ce que l'exécution a révélé, gardé ici :
  · une réponse arrivée après l'ouverture d'une AUTRE activité y posait son
    brouillon — « Injecter » écrivait alors dans la mauvaise fiche ;
  · les tâches injectées repartaient au rang 1 et s'ENTRELAÇAIENT aux
    existantes ;
  · l'injection rechargeait toute la page, conversation suivante comprise ;
  · un refus d'injection ne disait pas pourquoi, et le bouton gardait
    « réessayer » sur le brouillon suivant ;
  · un message tapé pendant le chargement disparaissait sans partir ;
  · le titre affichait « L\\'accueil » pour « L'accueil » ;
  · chaque puce d'une réponse formait sa propre liste.
"""
import json
import uuid

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    _client_flask, navigateur)
from tests.test_205_fiche_activite_executee import Fiche

MARQUE = "T218"
CHAT = "/api/chatbot/chat"
INJECT = "/api/chatbot/inject"

pytestmark = pytest.mark.chatbot


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

def tache(label, tools=(), **maj):
    return {"label": label, "tools": list(tools), "flags": {}, **maj}


def reponse(texte="Bien noté.", taches=(), statut="need_more_info", **maj):
    return {"assistant_message": texte, "tasks": list(taches), "status": statut,
            "branches": [], "next_questions": [], **maj}


class Assistant(Fiche):

    def __init__(self, nav, client, d):
        super().__init__(nav, client, d["a"])
        self.d = d
        self.ia = [reponse()]       # consommées dans l'ordre, la dernière reste
        self.retenir = set()        # chemins dont la réponse attend
        self.retenues = []
        self.brut = {}              # chemin → (statut, texte non JSON) | "coupe"
        self.ctx.add_init_script(
            "window.Sortable = function () {}; window.__charge = Math.random();")

    def _servir(self, route):
        chemin = "/" + route.request.url.split("/", 3)[-1]
        suite = super()._servir

        def rendre():
            if chemin in self.brut:
                b = self.brut[chemin]
                if b == "coupe":
                    return route.abort()
                return route.fulfill(status=b[0], content_type="text/html", body=b[1])
            if chemin == CHAT:
                self.requetes.append(("POST", CHAT, route.request.post_data_json))
                rep = self.ia.pop(0) if len(self.ia) > 1 else self.ia[0]
                return route.fulfill(status=200, content_type="application/json",
                                     body=json.dumps(rep))
            return suite(route)
        if chemin in self.retenir:
            self.retenues.append(rendre)
            return None
        return rendre()

    def attendre_retenues(self, n=1):
        for _ in range(150):
            if len(self.retenues) >= n:
                return
            self.page.wait_for_timeout(20)
        raise AssertionError("aucune requête retenue")

    def charger(self):
        self.ouvrir(None)
        return self.page

    def lancer(self, aid=None):
        """Le vrai bouton de la carte (sa section peut être repliée)."""
        self.page.locator(
            f".btn-chatbot-trigger[data-activity-id='{aid or self.aid}']"
        ).dispatch_event("click")

    def pret(self, aid=None):
        self.lancer(aid)
        self.page.wait_for_selector(".cb-mode-selection")

    def converser(self, mode="creer", aid=None):
        self.pret(aid)
        self.page.locator(f".cb-mode-choice[onclick*='{mode}']").click()
        self.repondu()

    def repondu(self):
        self.attendre("""() => !document.querySelector('.cb-typing')
                         && !document.getElementById('chatbot-input').disabled""")

    def dire(self, texte):
        self.page.fill("#chatbot-input", texte)
        self.page.press("#chatbot-input", "Enter")

    def bulles(self, qui="bot"):
        return self.page.locator(f".cb-msg.{qui}").all_inner_texts()

    def chats(self):
        return [r[2] for r in self.requetes if r[1] == CHAT]

    def titre(self):
        return self.page.text_content("#chatbot-header-title")

    def sous_titre(self):
        return self.page.text_content("#chatbot-header-subtitle")

    def brouillon(self):
        return self.page.locator(".cb-task-label").all_text_contents()

    def bouton(self):
        return " ".join(self.page.text_content("#chatbot-inject-btn").split())

    def ouverte(self):
        return "active" in (self.page.get_attribute("#chatbot-overlay", "class") or "")


@pytest.fixture
def decor(app, ids):
    """Carto jetable : activité A (trois tâches), activité B (aucune)."""
    from Code.models.models import Activities, Data, Entity, Link, Task, Tool
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        e = Entity(name=f"Carto {MARQUE} {tag}", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        a = Activities(entity_id=e.id, name=f"L'accueil \"A\" {tag}")
        b = Activities(entity_id=e.id, name=f"Bilan <b>B</b> {tag}")
        db.session.add_all([a, b])
        db.session.flush()
        db.session.add_all([Task(name="Ouvrir", activity_id=a.id, order=0),
                            Task(name="Trier", activity_id=a.id, order=1),
                            Task(name="Fermer", activity_id=a.id, order=2),
                            Tool(name="Balance", entity_id=e.id)])
        db.session.commit()
        d = {"e": e.id, "a": a.id, "b": b.id, "n_a": a.name, "n_b": b.name}
    yield d
    with app.app_context():
        db.session.rollback()
        Link.query.filter_by(entity_id=d["e"]).delete()
        for t in Task.query.filter(Task.activity_id.in_([d["a"], d["b"]])).all():
            t.tools = []
            db.session.delete(t)
        db.session.flush()
        for m in (Tool, Data, Activities):
            m.query.filter_by(entity_id=d["e"]).delete()
        db.session.delete(db.session.get(Entity, d["e"]))
        db.session.commit()


@pytest.fixture
def ia(app, ids, navigateur, decor):  # noqa: F811
    f = Assistant(navigateur, _client_flask(app, ids["user_id"], decor["e"]), decor)
    f.charger()
    yield f
    f.fermer()


def _taches(app, aid):
    from Code.models.models import Task
    with app.app_context():
        db.session.expire_all()
        ts = Task.query.filter_by(activity_id=aid).all()
        return [t.name for t in sorted(ts, key=lambda t: (t.order or 0, t.id))]


PRET = dict(statut="ready_for_validation")


# ═══════════════════════════════════════════════════════════════════════════
#  1 · OUVERTURE
# ═══════════════════════════════════════════════════════════════════════════

class TestOuverture:

    def test_la_fenetre_s_ouvre_et_fige_la_page(self, ia):
        ia.pret()
        assert ia.ouverte()
        assert ia.page.evaluate("() => document.body.style.overflow") == "hidden"
        assert ia.erreurs == []

    def test_le_titre_porte_le_nom_EXACT_de_l_activite(self, ia, decor):
        ia.pret()
        assert ia.titre() == "Assistant OPTIQ — " + decor["n_a"]

    def test_le_sous_titre_compte_le_contexte(self, ia):
        ia.pret()
        assert ia.sous_titre() == "3 tâche(s) · 0 savoir(s) · 0 HSC"

    def test_le_nom_de_l_activite_n_est_pas_du_HTML(self, ia, decor):
        ia.pret(decor["b"])
        fort = ia.page.locator(".cb-mode-greeting strong").first
        assert fort.text_content() == decor["n_b"]

    def test_avec_des_taches_les_deux_modes_s_offrent(self, ia):
        ia.pret()
        assert ia.page.locator(".cb-mode-choice:enabled").count() == 2

    def test_sans_tache_la_revision_est_fermee(self, ia, decor):
        ia.pret(decor["b"])
        assert ia.page.locator(".cb-mode-choice[onclick*='ameliorer']").is_disabled()
        assert "Aucune tâche existante à revoir" in ia.page.inner_text(".cb-mode-choices")

    def test_le_brouillon_attend_et_l_injection_est_cachee(self, ia):
        ia.pret()
        assert ia.page.locator("#chatbot-draft .cb-empty-hint:visible").count() == 2
        assert not ia.page.is_visible("#chatbot-inject-btn")
        assert not ia.page.is_visible("#cb-draft-branches-section")

    def test_un_contexte_refuse_le_dit(self, ia, decor):
        ia.pannes[("GET", f"/api/chatbot/activity/{decor['a']}/context")] = (500, {})
        ia.lancer()
        ia.page.wait_for_selector(".cb-msg.bot")
        assert ia.bulles()[0].startswith("❌ Impossible de charger le contexte")
        assert ia.sous_titre() == "Erreur de chargement"

    def test_un_message_tape_pendant_le_chargement_RESTE_dans_le_champ(self, ia, decor):
        ia.retenir = {f"/api/chatbot/activity/{decor['a']}/context"}
        ia.lancer()
        ia.attendre_retenues()
        ia.dire("Je pèse les colis")
        assert ia.page.input_value("#chatbot-input") == "Je pèse les colis"
        assert ia.bulles("user") == []

    def test_le_contexte_lent_d_une_autre_activite_est_ignore(self, ia, decor):
        ia.retenir = {f"/api/chatbot/activity/{decor['a']}/context"}
        ia.lancer()
        ia.attendre_retenues()
        ia.pret(decor["b"])
        try:
            ia.retenues[0]()
        except Exception:       # requête annulée par le navigateur
            pass
        ia.page.wait_for_timeout(80)
        assert ia.page.locator(".cb-mode-selection").count() == 1
        assert ia.sous_titre().startswith("0 tâche(s)")


class TestFermeture:

    def test_la_croix_ferme_et_rend_la_page(self, ia):
        ia.pret()
        ia.page.click("#chatbot-close-btn")
        assert not ia.ouverte()
        assert ia.page.evaluate("() => document.body.style.overflow") == ""

    def test_le_clic_sur_le_fond_ferme(self, ia):
        ia.pret()
        ia.page.locator("#chatbot-overlay").dispatch_event("click")
        assert not ia.ouverte()

    def test_le_clic_dans_la_fenetre_ne_ferme_pas(self, ia):
        ia.pret()
        ia.page.click("#chatbot-header-title")
        assert ia.ouverte()

    def test_rouvrir_repart_de_zero(self, ia):
        ia.ia = [reponse("Ancienne", [tache("Peser")], **PRET)]
        ia.converser()
        ia.page.click("#chatbot-close-btn")
        ia.pret()
        assert ia.page.locator(".cb-msg").count() == 1      # le seul choix du mode
        assert ia.brouillon() == []
        assert not ia.page.is_visible("#chatbot-inject-btn")


# ═══════════════════════════════════════════════════════════════════════════
#  2 · CONVERSATION
# ═══════════════════════════════════════════════════════════════════════════

class TestConversation:

    @pytest.mark.parametrize("mode,libelle", [
        ("creer", "Mode création"), ("ameliorer", "Mode révision")])
    def test_le_mode_choisi_part_au_serveur_et_s_affiche(self, ia, mode, libelle):
        ia.converser(mode)
        envoi = ia.chats()[0]
        assert (envoi["mode"], envoi["demarrage"], envoi["message"]) == (mode, True, "")
        assert ia.sous_titre() == f"{libelle} · 3 tâche(s) chargée(s)"
        assert ia.page.text_content(".cb-mode-badge").strip() == libelle
        assert ia.page.locator(".cb-mode-selection").count() == 0

    def test_le_contexte_de_l_activite_accompagne_l_envoi(self, ia, decor):
        ia.converser()
        act = ia.chats()[0]["activity"]
        assert act["name"] == decor["n_a"]
        assert len(act["tasks"]) == 3

    def test_l_historique_ne_garde_pas_de_tour_vide_au_demarrage(self, ia):
        ia.ia = [reponse("Que faites-vous ?"), reponse("Et ensuite ?"), reponse("Fin")]
        ia.converser()
        ia.dire("Je pèse")
        ia.repondu()
        ia.dire("Je note")
        ia.repondu()
        assert ia.chats()[2]["history"] == [
            {"role": "assistant", "content": "Que faites-vous ?"},
            {"role": "user", "content": "Je pèse"},
            {"role": "assistant", "content": "Et ensuite ?"}]
        assert ia.chats()[2]["message"] == "Je note"

    def test_l_historique_envoye_est_borne_a_quatorze(self, ia):
        ia.converser()
        for i in range(8):
            ia.dire(f"m{i}")
            ia.repondu()
        assert len(ia.chats()[-1]["history"]) == 14

    def test_entree_envoie_et_vide_le_champ(self, ia):
        ia.converser()
        ia.dire("  Je pèse  ")
        ia.repondu()
        assert ia.bulles("user") == ["Je pèse"]
        assert ia.page.input_value("#chatbot-input") == ""

    def test_maj_entree_va_a_la_ligne(self, ia):
        ia.converser()
        ia.page.fill("#chatbot-input", "un")
        ia.page.press("#chatbot-input", "Shift+Enter")
        assert ia.page.input_value("#chatbot-input") == "un\n"
        assert len(ia.chats()) == 1

    def test_un_message_vide_ne_part_pas(self, ia):
        ia.converser()
        ia.page.fill("#chatbot-input", "   ")
        ia.page.click("#chatbot-send-btn")
        assert len(ia.chats()) == 1

    def test_la_saisie_est_bloquee_pendant_la_reponse(self, ia):
        ia.converser()
        ia.retenir = {CHAT}
        ia.dire("Je pèse")
        ia.attendre_retenues()
        assert ia.page.is_disabled("#chatbot-input")
        assert ia.page.is_disabled("#chatbot-send-btn")
        assert ia.page.locator(".cb-typing").count() == 1
        ia.retenues[0]()
        ia.repondu()
        assert ia.page.evaluate("() => document.activeElement.id") == "chatbot-input"

    def test_ce_que_tape_l_utilisateur_n_est_pas_du_HTML(self, ia):
        ia.converser()
        ia.dire("<b>x</b>")
        ia.repondu()
        assert ia.bulles("user") == ["<b>x</b>"]

    def test_une_erreur_de_l_ia_s_affiche_sans_entrer_dans_l_historique(self, ia):
        ia.ia = [reponse("Bonjour"), {"error": "Clé IA absente"}, reponse("ok")]
        ia.converser()
        ia.dire("un")
        ia.repondu()
        assert ia.bulles()[-1] == "❌ Clé IA absente"
        ia.dire("deux")
        ia.repondu()
        assert [h["content"] for h in ia.chats()[-1]["history"]] == ["Bonjour"]

    def test_une_page_d_erreur_HTML_donne_son_statut(self, ia):
        ia.converser()
        ia.brut[CHAT] = (502, "<html>Bad gateway</html>")
        ia.dire("un")
        ia.repondu()
        assert ia.bulles()[-1] == "❌ Erreur réseau : HTTP 502"

    def test_une_coupure_libere_la_saisie(self, ia):
        ia.converser()
        ia.brut[CHAT] = "coupe"
        ia.dire("un")
        ia.repondu()
        assert ia.bulles()[-1].startswith("❌ Erreur réseau : ")
        assert ia.page.is_enabled("#chatbot-input")


class TestMiseEnForme:

    def _html(self, ia, texte):
        ia.ia = [reponse(texte)]
        ia.converser()
        return ia.page.locator(".cb-msg.bot").last.inner_html()

    def test_gras_et_italique(self, ia):
        assert self._html(ia, "**fort** et *doux*") == "<strong>fort</strong> et <em>doux</em>"

    def test_les_puces_forment_UNE_liste(self, ia):
        assert self._html(ia, "Voici :\n- un\n• deux\nFin") == (
            "Voici :<br><ul><li>un</li><li>deux</li></ul>Fin")

    def test_deux_suites_de_puces_font_deux_listes(self, ia):
        assert self._html(ia, "- a\ntexte\n- b") == (
            "<ul><li>a</li></ul>texte<br><ul><li>b</li></ul>")

    def test_la_reponse_de_l_ia_n_est_pas_du_HTML(self, ia):
        assert "<img" not in self._html(ia, "<img src=x onerror=alert(1)>")

    def test_une_reponse_sans_texte_ne_casse_rien(self, ia):
        assert self._html(ia, None) == ""
        assert ia.erreurs == []


class TestReponsesRapides:

    @pytest.fixture
    def pret(self, ia):
        ia.ia = [reponse("Où ?", next_questions=["Au <quai>", "En stock"]), reponse("Ok")]
        ia.converser()
        return ia

    def test_les_suggestions_et_l_echappatoire(self, pret):
        assert pret.page.locator(".cb-quick-reply-btn").all_text_contents() == [
            "Au <quai>", "En stock", "Autre réponse…"]

    def test_une_suggestion_part_telle_quelle(self, pret):
        pret.page.locator(".cb-quick-reply-btn").first.click()
        pret.repondu()
        assert pret.chats()[-1]["message"] == "Au <quai>"
        assert pret.page.locator(".cb-quick-replies").count() == 0

    def test_autre_reponse_rend_la_main_sans_envoyer(self, pret):
        pret.page.click(".cb-quick-reply-other")
        assert pret.page.locator(".cb-quick-replies").count() == 0
        assert pret.page.evaluate("() => document.activeElement.id") == "chatbot-input"
        assert len(pret.chats()) == 1

    def test_repondre_au_clavier_retire_les_suggestions(self, pret):
        pret.dire("Ailleurs")
        pret.repondu()
        assert pret.page.locator(".cb-quick-replies").count() == 0


# ═══════════════════════════════════════════════════════════════════════════
#  3 · BROUILLON
# ═══════════════════════════════════════════════════════════════════════════

class TestBrouillon:

    def _rendre(self, ia, *taches, **maj):
        ia.ia = [reponse("ok", taches, **maj)]
        ia.converser()
        return ia.page

    def test_les_taches_sont_numerotees_dans_l_ordre(self, ia):
        p = self._rendre(ia, tache("Peser"), tache("Noter"))
        assert ia.brouillon() == ["Peser", "Noter"]
        assert p.locator(".cb-task-n").all_text_contents() == ["1", "2"]

    def test_aucune_tache_le_dit(self, ia):
        p = self._rendre(ia)
        assert p.inner_text("#cb-draft-tasks-body") == "Aucune tâche encore définie."

    @pytest.mark.parametrize("drapeau,classe,icone", [
        (None, "cb-task-item", "ok"),
        ("too_detailed", "cb-task-item has-issue", "warn"),
        ("contains_how", "cb-task-item has-issue", "warn"),
        ("contains_two_tasks", "cb-task-item has-issue", "warn"),
        ("out_of_scope", "cb-task-item out-of-scope", "error")])
    def test_l_etat_de_la_tache_se_voit(self, ia, drapeau, classe, icone):
        p = self._rendre(ia, tache("Peser", flags={drapeau: True} if drapeau else {}))
        assert p.get_attribute(".cb-task-item", "class") == classe
        assert p.locator(f".cb-task-icon.{icone}").count() == 1

    def test_outils_lien_et_conseil(self, ia):
        p = self._rendre(ia, tache(
            "Peser", ["Balance", "Scanner"], rewrite_suggestion="Peser le colis",
            outgoing_link={"data_name": "Poids", "data_type": "nourrissante",
                           "target_activity_name": "Expédier"}))
        assert p.inner_text(".cb-task-tools").strip() == "Balance, Scanner"
        assert " ".join(p.inner_text(".cb-task-link").split()) == (
            "Poids → Expédier nourrissante")
        assert p.inner_text(".cb-task-hint") == "💡 Peser le colis"

    def test_un_lien_sans_cible_n_a_pas_de_seconde_fleche(self, ia):
        p = self._rendre(ia, tache("Peser", outgoing_link={"data_name": "Poids"}))
        assert "→" not in p.inner_text(".cb-task-link")

    def test_un_libelle_de_l_ia_n_est_pas_du_HTML(self, ia):
        self._rendre(ia, tache("<b>Peser</b>"))
        assert ia.brouillon() == ["<b>Peser</b>"]

    @pytest.mark.parametrize("statut,libelle", [
        ("need_more_info", "Analyse en cours"),
        ("ready_for_validation", "Prêt à valider"),
        ("validated", "Validé"),
        ("inconnu", "Analyse en cours")])
    def test_l_avancement(self, ia, statut, libelle):
        p = self._rendre(ia, statut=statut)
        assert libelle in p.inner_text(".cb-status-row")

    def test_les_variantes_apparaissent_puis_disparaissent(self, ia):
        ia.ia = [reponse(branches=[{"condition": "Si fragile", "impact": "Soin",
                                    "task_variants": ["Caler", "Marquer"]}]), reponse()]
        ia.converser()
        assert ia.page.inner_text(".cb-branch-item").split("\n") == [
            "⚡ Si fragile", "Soin", "• Caler", "• Marquer"]
        ia.dire("ok")
        ia.repondu()
        assert not ia.page.is_visible("#cb-draft-branches-section")

    @pytest.mark.parametrize("statut,visible", [
        ("need_more_info", False), ("ready_for_validation", True), ("validated", True)])
    def test_l_injection_attend_la_validation(self, ia, statut, visible):
        p = self._rendre(ia, tache("Peser"), statut=statut)
        assert p.is_visible("#chatbot-inject-btn") is visible

    def test_le_bouton_ne_compte_pas_les_taches_hors_perimetre(self, ia):
        self._rendre(ia, tache("Peser"), tache("Voler", flags={"out_of_scope": True}), **PRET)
        assert ia.bouton().startswith("Injecter 1 tâche(s) dans l'activité")

    def test_que_du_hors_perimetre_rien_a_injecter(self, ia):
        p = self._rendre(ia, tache("Voler", flags={"out_of_scope": True}), **PRET)
        assert not p.is_visible("#chatbot-inject-btn")

    def test_le_bouton_se_cache_si_la_conversation_repart(self, ia):
        ia.ia = [reponse(taches=[tache("Peser")], **PRET), reponse(taches=[tache("Peser")])]
        ia.converser()
        ia.dire("non")
        ia.repondu()
        assert not ia.page.is_visible("#chatbot-inject-btn")


# ═══════════════════════════════════════════════════════════════════════════
#  4 · INJECTION
# ═══════════════════════════════════════════════════════════════════════════

class TestInjection:

    def _pret(self, ia, *taches, aid=None):
        ia.ia = [reponse("ok", taches, **PRET)]
        ia.converser(aid=aid)

    def _injecter(self, ia):
        with ia.page.expect_response("**" + INJECT):
            ia.page.click("#chatbot-inject-btn")

    def test_les_taches_se_rangent_A_LA_SUITE_des_existantes(self, app, ia, decor):
        self._pret(ia, tache("Peser"), tache("Noter"))
        self._injecter(ia)
        assert _taches(app, decor["a"]) == ["Ouvrir", "Trier", "Fermer", "Peser", "Noter"]

    def test_dans_une_activite_vide_l_ordre_du_brouillon_est_garde(self, app, ia, decor):
        self._pret(ia, tache("Peser"), tache("Noter"), aid=decor["b"])
        self._injecter(ia)
        assert _taches(app, decor["b"]) == ["Peser", "Noter"]

    def test_le_hors_perimetre_n_est_pas_injecte(self, app, ia, decor):
        self._pret(ia, tache("Voler", flags={"out_of_scope": True}), tache("Peser"),
                   aid=decor["b"])
        self._injecter(ia)
        assert _taches(app, decor["b"]) == ["Peser"]

    def test_outil_reconnu_ou_cree_et_lien_sortant(self, app, ia, decor):
        from Code.models.models import Data, Link, Task, Tool
        self._pret(ia, tache("Peser", ["balance", "Scanner"], outgoing_link={
            "data_name": "Poids", "data_type": "nourrissante"}), aid=decor["b"])
        self._injecter(ia)
        with app.app_context():
            t = Task.query.filter_by(activity_id=decor["b"]).one()
            assert sorted(o.name for o in t.tools) == ["Balance", "Scanner"]
            assert Tool.query.filter_by(entity_id=decor["e"]).count() == 2
            lien = Link.query.filter_by(source_activity_id=decor["b"]).one()
            assert db.session.get(Data, lien.source_data_id).name == "Poids"

    def test_la_fiche_se_met_a_jour_SANS_recharger_la_page(self, ia, decor):
        self._pret(ia, tache("Peser"))
        avant = ia.page.evaluate("() => window.__charge")
        self._injecter(ia)
        assert ia.bouton() == "1 tâche(s) ajoutée(s)"
        ia.attendre("""a => [...document.querySelectorAll(`#tasks-list-${a} .task-name`)]
                       .some(e => e.textContent.trim() === 'Peser')""", decor["a"])
        ia.attendre("() => !document.getElementById('chatbot-overlay')"
                    ".classList.contains('active')")
        assert ia.page.evaluate("() => window.__charge") == avant

    def test_un_double_clic_n_injecte_qu_une_fois(self, app, ia, decor):
        self._pret(ia, tache("Peser"), aid=decor["b"])
        ia.retenir = {INJECT}
        ia.page.click("#chatbot-inject-btn")
        ia.attendre_retenues()
        assert ia.page.is_disabled("#chatbot-inject-btn")
        assert ia.bouton() == "Enregistrement…"
        ia.page.locator("#chatbot-inject-btn").evaluate("b => b.click()")
        ia.page.wait_for_timeout(50)
        assert len(ia.retenues) == 1

    def test_un_refus_dit_POURQUOI_et_permet_de_reessayer(self, app, ia, decor):
        self._pret(ia, tache("Peser"), aid=decor["b"])
        ia.pannes[("POST", INJECT)] = (500, {"error": "base verrouillée"})
        self._injecter(ia)
        ia.attendre("() => !document.getElementById('chatbot-inject-btn').disabled")
        assert ia.bouton() == "Erreur — réessayer"
        assert ia.bulles()[-1] == (
            "❌ Les tâches n'ont pas pu être ajoutées — base verrouillée")
        ia.pannes.clear()
        self._injecter(ia)
        assert _taches(app, decor["b"]) == ["Peser"]

    def test_un_refus_sans_motif_ne_se_repete_pas(self, ia):
        self._pret(ia, tache("Peser"))
        ia.brut[INJECT] = (502, "<html></html>")
        self._injecter(ia)
        ia.attendre("() => !document.getElementById('chatbot-inject-btn').disabled")
        assert ia.bulles()[-1] == "❌ Les tâches n'ont pas pu être ajoutées"

    def test_apres_un_refus_le_brouillon_suivant_retrouve_son_bouton(self, ia):
        ia.ia = [reponse(taches=[tache("Peser")], **PRET),
                 reponse(taches=[tache("Peser"), tache("Noter")], **PRET)]
        ia.converser()
        ia.pannes[("POST", INJECT)] = (500, {})
        self._injecter(ia)
        ia.attendre("() => !document.getElementById('chatbot-inject-btn').disabled")
        ia.dire("ajoute noter")
        ia.repondu()
        assert ia.bouton().startswith("Injecter 2 tâche(s) dans l'activité")

    def test_une_proposition_ne_s_annonce_pas_comme_un_ajout(self, ia):
        self._pret(ia, tache("Peser"))
        ia.pannes[("POST", INJECT)] = (202, {"code": "proposition"})
        self._injecter(ia)
        ia.attendre("() => document.getElementById('chatbot-inject-btn')"
                    ".textContent.includes('Ajouté à votre proposition')")


# ═══════════════════════════════════════════════════════════════════════════
#  5 · D'UNE ACTIVITÉ À L'AUTRE
# ═══════════════════════════════════════════════════════════════════════════

class TestDUneActiviteALAutre:

    def _reponse_en_vol(self, ia, decor):
        """A attend une réponse ; on ouvre B avant qu'elle n'arrive."""
        ia.ia = [reponse("Pour A", [tache("Tâche de A")], **PRET)]
        ia.pret()
        ia.retenir = {CHAT}
        ia.page.locator(".cb-mode-choice[onclick*='creer']").click()
        ia.attendre_retenues()
        ia.page.click("#chatbot-close-btn")
        ia.pret(decor["b"])

    def test_la_reponse_de_A_n_entre_pas_dans_B(self, ia, decor):
        self._reponse_en_vol(ia, decor)
        ia.retenues[0]()
        ia.page.wait_for_timeout(120)
        assert ia.brouillon() == []
        assert not ia.page.is_visible("#chatbot-inject-btn")
        assert "Pour A" not in " ".join(ia.bulles())

    def test_B_n_attend_pas_la_reponse_de_A(self, ia, decor):
        self._reponse_en_vol(ia, decor)
        assert ia.page.is_enabled("#chatbot-input")

    def test_la_reponse_de_A_ne_debloque_pas_la_saisie_de_B(self, ia, decor):
        self._reponse_en_vol(ia, decor)
        ia.page.locator(".cb-mode-choice[onclick*='creer']").click()
        ia.attendre_retenues(2)
        ia.retenues[0]()
        ia.page.wait_for_timeout(120)
        assert ia.page.is_disabled("#chatbot-input")

    def test_l_echec_de_A_ne_s_affiche_pas_dans_B(self, ia, decor):
        self._reponse_en_vol(ia, decor)
        ia.brut[CHAT] = "coupe"
        ia.retenues[0]()
        ia.page.wait_for_timeout(120)
        assert "❌" not in " ".join(ia.bulles())

    def test_injecter_dans_A_puis_ouvrir_B_laisse_B_ouverte(self, app, ia, decor):
        ia.ia = [reponse("ok", [tache("Peser")], **PRET)]
        ia.converser()
        avant = ia.page.evaluate("() => window.__charge")
        with ia.page.expect_response("**" + INJECT):
            ia.page.click("#chatbot-inject-btn")
        ia.pret(decor["b"])
        ia.page.wait_for_timeout(1800)      # les deux minuteries sont passées
        assert ia.ouverte()
        assert ia.titre().endswith(decor["n_b"])
        assert ia.page.evaluate("() => window.__charge") == avant
        assert _taches(app, decor["a"])[-1] == "Peser"
        assert _taches(app, decor["b"]) == []
