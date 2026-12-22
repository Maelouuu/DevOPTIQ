# -*- coding: utf-8 -*-
"""La fenêtre de bienvenue — ce qu'elle montre, à qui, et quand elle revient.

⚠️ Ce fichier existe à cause d'un défaut que la documentation donnait pour
corrigé. Mesuré au banc (`tools/devrun_bienvenue.py` + Playwright), la garde par
signature en `localStorage` tenait le cas simple mais lâchait par trois chemins,
tous reproduits ici :

  1. la signature était bâtie sur de la PROSE TRADUITE, donc elle changeait
     avec la langue — et `DEFAULT_LANG` vaut 'en' ;
  2. un `localStorage` qui refuse d'écrire faisait revenir la fenêtre dans
     CHAQUE nouvel onglet, indéfiniment ;
  3. la décision dépendait d'un `fetch`, et le voile était `display:flex` au
     repos : un changelog en erreur rendait l'application entière cliquable
     nulle part, sans que rien ne se voie.

La correction déplace la décision côté SERVEUR. Chaque test ci-dessous se
vérifie ROUGE en retirant la garde qu'il surveille — c'est écrit au-dessus de
chacun.
"""
import io
import json
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GABARIT = os.path.join(RACINE, "Code", "routes", "templates", "welcome_popup.html")
FEUILLE = os.path.join(RACINE, "static", "welcome_popup.css")
NAV = os.path.join(RACINE, "Code", "routes", "templates", "header_buttons.html")


def _lire(chemin):
    return io.open(chemin, encoding="utf-8").read()


def _sans_commentaires_py(src):
    """Le source sans ses commentaires NI ses docstrings.

    ⚠️ Un commentaire qui explique pourquoi on n'appelle pas telle
    fonction en CITE forcement le nom — et un controle qui cherche ce nom
    s'attrape alors sur sa propre explication. Treizieme fois que ce piege se
    presente dans ce depot.
    """
    src = re.sub(r'"""[\s\S]*?"""', "", src)
    src = re.sub(r"'''[\s\S]*?'''", "", src)
    return re.sub(r"#[^\n]*", "", src)


# ══════════════════════════════════════════════════════════════════════════
#  Outillage : quatre comptes, un par palier
# ══════════════════════════════════════════════════════════════════════════

PALIERS = {"user": "user", "champion": "champion",
           "coordinateur": "coordinateur", "admin": "administrateur"}


@pytest.fixture(scope="module")
def comptes(app):
    """Un compte par palier, créés une fois pour ce fichier."""
    from werkzeug.security import generate_password_hash

    from Code.extensions import db
    from Code.models.models import User

    crees = {}
    with app.app_context():
        for palier, statut in PALIERS.items():
            email = f"bienvenue-{palier}@devoptiq.com"
            u = User.query.filter_by(email=email).first()
            if u is None:
                u = User(first_name=palier.capitalize(), last_name="Bienvenue",
                         email=email, password=generate_password_hash("Test1234!"),
                         status=statut, lang="fr")
                db.session.add(u)
                db.session.commit()
            crees[palier] = u.id
    return crees


def _connecter(app, client, user_id, lang="fr"):
    """Pose une session valide pour ce compte, dans cette langue."""
    from Code import mot_de_passe as _mdp
    from Code.extensions import db
    from Code.models.models import User

    with app.app_context():
        u = db.session.get(User, user_id)
        db.session.expire(u)
        empreinte = _mdp.empreinte_session(u)
        email = u.email
    with client.session_transaction() as sess:
        sess.clear()
        sess["user_id"] = user_id
        sess["user_email"] = email
        sess["pwd_at"] = empreinte
        sess["lang"] = lang
    return client


def _oublier(app, user_id):
    """Efface la mémoire « déjà vue » de ce compte."""
    from Code.extensions import db
    from Code.models.models import WelcomeSeen

    with app.app_context():
        ligne = db.session.get(WelcomeSeen, user_id)
        if ligne is not None:
            db.session.delete(ligne)
            db.session.commit()


def _page(client, chemin="/activities/view"):
    rep = client.get(chemin, follow_redirects=True)
    return rep.get_data(as_text=True)


def _fenetre_affichee(html):
    """La fenêtre s'ouvre-t-elle à l'arrivée ?

    On lit l'attribut que le SERVEUR pose, pas une classe : c'est lui qui
    décide désormais, et c'est précisément ce qu'on veut garder.
    """
    i = html.find('id="welcome-popup-overlay"')
    if i < 0:
        return False
    # La balise peut tenir sur plusieurs lignes : on s'arrête au '>' fermant.
    balise = html[i:html.find(">", i)]
    return "display:flex" in balise.replace(" ", "")


# ══════════════════════════════════════════════════════════════════════════
#  1. Le défaut signalé : un nouvel onglet ne doit PAS la réafficher
# ══════════════════════════════════════════════════════════════════════════
#
# ⚠️ Le client de test n'a NI `localStorage` NI `sessionStorage` : chacune de
# ses requêtes est donc, par construction, « un onglet tout neuf ». C'est ce
# qui rend ce test capable de voir le défaut — l'ancien montage, qui lisait le
# stockage du navigateur, rouvrait la fenêtre à chaque appel.

def test_la_fenetre_s_ouvre_a_la_premiere_arrivee(app, client, comptes):
    _oublier(app, comptes["admin"])
    _connecter(app, client, comptes["admin"])
    assert _fenetre_affichee(_page(client)), (
        "la fenêtre doit s'ouvrir quand le compte n'a jamais lu ces nouveautés")


def test_un_nouvel_onglet_ne_la_reaffiche_pas(app, client, comptes):
    """RATCHET : remettre la décision dans le navigateur (ou retirer la
    mémoire par compte de `Code/bienvenue.py`) fait virer ce test au ROUGE —
    chaque requête repart alors d'un stockage vide et rouvre la fenêtre."""
    _oublier(app, comptes["admin"])
    _connecter(app, client, comptes["admin"])
    assert _fenetre_affichee(_page(client))

    assert client.post("/api/bienvenue/vue").status_code == 200

    # Un nouvel onglet : même compte, même session serveur, AUCUN stockage.
    assert not _fenetre_affichee(_page(client)), (
        "la fenêtre est revenue dans un onglet neuf alors qu'elle a été lue")
    # Et sur une autre page de l'application non plus.
    assert not _fenetre_affichee(_page(client, "/activities/map"))


def test_elle_revient_quand_les_nouveautes_changent(app, client, comptes):
    """Lue, puis le changelog change : elle doit revenir UNE fois."""
    from Code.extensions import db
    from Code.models.models import WelcomeSeen

    _oublier(app, comptes["admin"])
    _connecter(app, client, comptes["admin"])
    client.post("/api/bienvenue/vue")
    assert not _fenetre_affichee(_page(client))

    with app.app_context():
        ligne = db.session.get(WelcomeSeen, comptes["admin"])
        ligne.signature = "b1:autre-chose"
        db.session.commit()

    assert _fenetre_affichee(_page(client)), (
        "de nouvelles nouveautés doivent rouvrir la fenêtre")


# ══════════════════════════════════════════════════════════════════════════
#  2. La cause mesurée : la signature ne doit pas dépendre de la langue
# ══════════════════════════════════════════════════════════════════════════

def test_la_signature_est_la_meme_dans_les_deux_langues(app):
    """RATCHET : rebâtir la signature sur `title`/`desc` APRÈS résolution de
    la langue (ce que faisait l'ancien JavaScript) fait virer ce test au
    ROUGE. C'est le chemin par lequel la fenêtre revenait réellement."""
    from Code.bienvenue import signature_nouveautes

    with app.test_request_context("/"):
        from flask import session
        session["lang"] = "fr"
        en_francais = signature_nouveautes()
    with app.test_request_context("/"):
        from flask import session
        session["lang"] = "en"
        en_anglais = signature_nouveautes()

    assert en_francais == en_anglais != "", (
        "la signature change avec la langue : les mêmes nouveautés seraient "
        "annoncées deux fois à qui bascule de langue")


def test_reformuler_une_nouveaute_ne_la_fait_pas_reannoncer(app, tmp_path,
                                                            monkeypatch):
    """C'est l'`id` qui identifie une nouveauté, pas son texte.

    Corriger une faute — en français comme en anglais — ne doit pas rouvrir la
    fenêtre chez tout le monde pour une nouveauté déjà lue.

    RATCHET : retirer la lecture de l'`id` (`cle = str(item.get('id')…)`), donc
    retomber sur une empreinte du TEXTE, fait virer ce test au ROUGE.
    """
    from Code import bienvenue

    items = [{"id": "un", "title": "Un", "desc": "A", "title_en": "One"},
             {"id": "deux", "title": "Deux", "desc": "B", "title_en": "Two"}]
    f = tmp_path / "changelog_user.json"
    f.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(bienvenue, "_fichier_cure", lambda: str(f))
    avant = bienvenue.signature_nouveautes()

    items[0]["title"] = "Un (reformulé)"
    items[0]["title_en"] = "One (corrected)"
    items[1]["desc"] = "B, dit autrement"
    f.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    assert bienvenue.signature_nouveautes() == avant, (
        "une simple reformulation a changé la signature : la fenêtre "
        "reviendrait chez tout le monde pour une nouveauté déjà lue")


def test_une_nouveaute_ajoutee_change_la_signature(app, tmp_path, monkeypatch):
    """Le pendant du test précédent : la signature doit quand même BOUGER
    quand le contenu change pour de bon, sinon elle ne garde plus rien."""
    from Code import bienvenue

    items = [{"id": "un", "title": "Un", "desc": "A"}]
    f = tmp_path / "changelog_user.json"
    f.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(bienvenue, "_fichier_cure", lambda: str(f))
    avant = bienvenue.signature_nouveautes()

    items.append({"id": "deux", "title": "Deux", "desc": "B"})
    f.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    assert bienvenue.signature_nouveautes() != avant


def test_chaque_nouveaute_porte_un_identifiant_stable():
    """`changelog_user.json` doit porter un `id` par entrée : sans lui on
    retombe sur une empreinte du texte français, qu'une simple reformulation
    ferait changer."""
    items = json.loads(_lire(os.path.join(RACINE, "static", "changelog_user.json")))
    assert items, "le fichier curé est vide"
    ids = [it.get("id") for it in items]
    assert all(ids), "une nouveauté sans `id` : %r" % (ids,)
    assert len(set(ids)) == len(ids), "deux nouveautés partagent un `id`"


# ══════════════════════════════════════════════════════════════════════════
#  3. Le voile ne doit JAMAIS rester tendu sur l'application
# ══════════════════════════════════════════════════════════════════════════

def test_le_voile_est_display_none_au_repos_dans_la_feuille():
    """RATCHET : remettre `display: flex` dans la règle de base de
    `#welcome-popup-overlay` (ce qu'elle portait) fait virer ce test au ROUGE.

    ⚠️ Ce n'est pas cosmétique : le voile est `position: fixed; inset: 0;
    z-index: 9999`. Tendu et transparent, il avale TOUS les clics de la page.
    """
    css = _lire(FEUILLE)
    i = css.find("#welcome-popup-overlay {")
    assert i >= 0, "la règle de base du voile a disparu"
    regle = css[i:css.find("}", i)]
    assert "display: none" in regle, (
        "la règle de base du voile ne pose pas `display: none` : "
        "il reste tendu sur la page tant que rien ne le referme")
    assert "display: flex" not in regle, (
        "`display: flex` est revenu dans la règle de base du voile")


def test_le_voile_ne_depend_plus_du_reseau(app, client, comptes):
    """RATCHET : remettre un `fetch` dont dépend l'affichage fait virer ce
    test au ROUGE.

    ⚠️ Il exigeait UN SEUL appel réseau. Depuis le 22/12 il y en a deux — le
    second remplit « vos rôles » et « vos rendez-vous » APRÈS coup, et ne
    décide de rien. Ce que ce cas garde est donc énoncé autrement, et plus
    précisément : aucun `fetch` ne touche `style.display`, et le voile est
    posé AVANT qu'aucun ne parte.
    """
    # ⚠️ Les commentaires d'abord : celui en tête du gabarit CITE l'ancien
    # appel pour expliquer pourquoi il est parti. Le lire comme du code
    # ferait échouer ce test sur sa propre explication.
    src = re.sub(r"<!--.*?-->", "", _lire(GABARIT), flags=re.S)
    src = re.sub(r"//[^\n]*", "", src)
    assert "/api/changelog" not in src, (
        "le gabarit réinterroge le changelog : la décision redevient une course")

    appels = [l.strip() for l in src.splitlines() if "fetch(" in l]
    permis = ("/api/bienvenue/vue", "/api/bienvenue/profil")
    for a in appels:
        assert any(p in a for p in permis), (
            "appel réseau inattendu dans la fenêtre : %r" % a)

    # ⚠️ Le cœur : rien de ce qui touche `display` ne vit dans un `then`.
    for m in re.finditer(r"style\.display\s*=", src):
        avant = src[:m.start()]
        # La fonction englobante, prise à son `function …(` le plus proche.
        i = avant.rindex("function ")
        corps = src[i:m.start()]
        assert "fetch(" not in corps and ".then(" not in corps, (
            "l'affichage du voile passe par une réponse réseau : %s"
            % corps.splitlines()[0])


def test_la_chaine_des_popups_reste_intacte():
    """Les deux pop-ups qui suivent attendent `display === 'none'` sur CET
    élément, en surveillant ses attributs `style` et `class`.

    RATCHET : fermer la fenêtre en retirant seulement une classe, sans
    repasser `style.display` à `none`, fait virer ce test au ROUGE — et, dans
    l'application, les deux fenêtres suivantes n'apparaîtraient jamais.
    """
    src = _lire(GABARIT)
    assert 'id="welcome-popup-overlay"' in src
    assert "voile.style.display = 'none'" in src, (
        "la fermeture ne repose plus `display:none` sur le voile : "
        "entity_share_popup et carto_decision_popup attendraient leur tour "
        "indéfiniment")

    # Et les deux guetteurs n'ont pas changé de contrat de leur côté.
    for nom in ("entity_share_popup.html", "carto_decision_popup.html"):
        suite = _lire(os.path.join(RACINE, "Code", "routes", "templates", nom))
        assert "welcome-popup-overlay" in suite
        assert "display" in suite


# ══════════════════════════════════════════════════════════════════════════
#  4. Le palier : jamais une porte qu'on ne peut pas franchir
# ══════════════════════════════════════════════════════════════════════════

def _portes(app, user_id, lang="fr"):
    from Code.bienvenue import portes_ouvertes
    from Code.extensions import db
    from Code.models.models import User

    with app.app_context():
        u = db.session.get(User, user_id)
        return [p["libelle"] for p in portes_ouvertes(u, lang)]


def test_un_user_ne_voit_aucune_porte_d_ecriture(app, comptes):
    """RATCHET : afficher les portes sans les filtrer par `a_le_droit` fait
    virer ce test au ROUGE."""
    libelles = " ".join(_portes(app, comptes["user"]))
    assert "Consulter la cartographie" in libelles
    for interdit in ("Gestion RH", "Créer", "Modifier un compte",
                     "Paramètres d'administration", "Arbitrer",
                     "Enregistrer sur une carto"):
        assert interdit not in libelles, (
            "un `user` se voit annoncer « %s », qu'il ne peut pas faire"
            % interdit)


def test_l_echelle_des_paliers_est_croissante(app, comptes):
    """Plus on monte, plus la fenêtre ouvre de portes — et jamais moins."""
    n = {p: len(_portes(app, comptes[p])) for p in PALIERS}
    assert n["user"] < n["champion"] < n["coordinateur"] <= n["admin"], (
        "l'échelle ne se lit plus dans la fenêtre : %r" % (n,))


def test_un_admin_voit_les_portes_d_administration(app, comptes):
    libelles = " ".join(_portes(app, comptes["admin"]))
    assert "Paramètres d'administration" in libelles
    assert "Gestion RH" in libelles


def test_les_portes_suivent_le_TABLEAU_des_droits_pas_le_statut(app, comptes):
    """⚠️ LE test du palier. Les droits des trois premiers paliers se règlent
    depuis la page Comptes : la fenêtre doit lire ce tableau, jamais une liste
    de statuts écrite en dur.

    RATCHET : remplacer `a_le_droit('acces_rh')` par un test du genre
    `statut in ('coordinateur', 'admin')` fait virer ce test au ROUGE — le
    champion continuerait de ne pas voir la porte alors qu'on vient de la lui
    ouvrir.
    """
    from Code.permissions import droits_effectifs, enregistrer_droits

    avant = " ".join(_portes(app, comptes["champion"]))
    assert "Gestion RH" not in avant, "le champion n'ouvre pas la RH par défaut"

    with app.app_context():
        table = droits_effectifs()
        table["acces_rh"]["champion"] = True
        enregistrer_droits(table)
    try:
        apres = " ".join(_portes(app, comptes["champion"]))
        assert "Gestion RH" in apres, (
            "le droit a été accordé au palier champion, et la fenêtre "
            "continue de lui cacher la porte : elle ne lit pas le tableau")
    finally:
        with app.app_context():
            table = droits_effectifs()
            table["acces_rh"]["champion"] = False
            enregistrer_droits(table)

    assert "Gestion RH" not in " ".join(_portes(app, comptes["champion"]))


def test_une_porte_fermee_disparait_de_la_PAGE_rendue(app, client, comptes):
    """Le filtrage doit tenir jusque dans le HTML, pas seulement en Python."""
    _oublier(app, comptes["user"])
    _connecter(app, client, comptes["user"])
    html = _page(client)
    assert "wp-porte" in html, "les portes ne sont pas rendues"
    assert "Paramètres d'administration" not in html
    assert "Ouvrir la Gestion RH" not in html


# ══════════════════════════════════════════════════════════════════════════
#  5. La réouverture
# ══════════════════════════════════════════════════════════════════════════

def test_le_bouton_de_reouverture_existe_et_n_est_pas_une_page():
    """⚠️ Dans cette barre, un `nav-card` est une PAGE. La fenêtre n'en est
    pas une : son bouton ne doit pas en porter la classe, sous peine de la
    faire passer pour un écran de plus.

    RATCHET : donner la classe `nav-card` au bouton fait virer ce test au ROUGE.
    """
    nav = _lire(NAV)
    i = nav.find('id="nav-bienvenue"')
    assert i >= 0, "le bouton de réouverture a disparu de la barre"
    debut = nav.rfind("<button", 0, i)
    balise = nav[debut:nav.find(">", i)]
    assert "nav-bienvenue" in balise
    assert "nav-card" not in balise, (
        "le bouton porte la classe des PAGES : la fenêtre se lirait comme un "
        "écran de plus dans la navigation")
    # Il doit rester HORS de la zone qui défile (celle des pages).
    fin_scroll = nav.find("</div>", nav.find('class="card-scroll"'))
    assert i > fin_scroll, "le bouton a été posé parmi les cartes de page"


def test_la_reouverture_ne_re_rend_rien(app, client, comptes):
    """La fenêtre est rendue même quand elle ne s'ouvre pas : c'est ce qui
    permet de la rouvrir sans seconde voie de rendu en JavaScript — donc sans
    second jeu de libellés à tenir.

    RATCHET : ne rendre le gabarit que lorsque `montrer` est vrai fait virer
    ce test au ROUGE (le bouton n'aurait plus rien à rouvrir).
    """
    _oublier(app, comptes["admin"])
    _connecter(app, client, comptes["admin"])
    client.post("/api/bienvenue/vue")
    html = _page(client)

    assert not _fenetre_affichee(html), "elle ne doit pas s'ouvrir d'elle-même"
    assert 'id="welcome-popup-overlay"' in html, (
        "la fenêtre n'est plus dans la page : le bouton ne peut plus la rouvrir")
    assert "wp-porte" in html and "wp-new" in html, "son contenu manque"
    assert 'id="nav-bienvenue"' in html
    assert "window.optiqRouvrirBienvenue" in html, (
        "le point d'entrée de la réouverture a disparu")


# ══════════════════════════════════════════════════════════════════════════
#  6. L'API de lecture
# ══════════════════════════════════════════════════════════════════════════

def test_api_vue_refuse_un_anonyme(client):
    with client.session_transaction() as sess:
        sess.clear()
    assert client.post("/api/bienvenue/vue").status_code == 401


def test_api_vue_ecrit_la_signature_DU_SERVEUR(app, client, comptes):
    """RATCHET : reprendre la signature envoyée par le navigateur fait virer
    ce test au ROUGE. Sinon un appel suffirait à faire taire la fenêtre pour
    des nouveautés jamais lues."""
    from Code.bienvenue import signature_nouveautes
    from Code.extensions import db
    from Code.models.models import WelcomeSeen

    _oublier(app, comptes["coordinateur"])
    _connecter(app, client, comptes["coordinateur"])
    rep = client.post("/api/bienvenue/vue", json={"signature": "je-mens"})
    assert rep.status_code == 200

    with app.app_context():
        attendue = signature_nouveautes()
        ligne = db.session.get(WelcomeSeen, comptes["coordinateur"])
        assert ligne is not None, "rien n'a été mémorisé"
        assert ligne.signature == attendue
        assert ligne.signature != "je-mens"


# ══════════════════════════════════════════════════════════════════════════
#  7. Les deux langues — le détecteur de fuites
# ══════════════════════════════════════════════════════════════════════════

def _fenetre_rendue(html):
    """Le MARKUP de la fenêtre, script exclu.

    ⚠️ On s'arrête à la balise `<script>`, pas à `</script>` : le nom de la
    fonction de réouverture (`optiqRouvrirBienvenue`) contient « Bienvenue »
    et faisait crier le détecteur sur du code, pas sur une phrase lue. Laisser
    le script dehors ne crée pas d'angle mort : la fenêtre ne fabrique AUCUN
    texte en JavaScript, et `test_le_script_ne_fabrique_aucun_texte` le garde.
    """
    i = html.find('id="welcome-popup-overlay"')
    assert i >= 0, "la fenêtre n'est pas dans la page"
    fin = html.find("<script", i)
    return html[i:fin if fin > i else len(html)]


def test_le_script_ne_fabrique_aucun_texte():
    """RATCHET : revenir à un contenu construit en JavaScript avec ses phrases
    en dur (ce que faisait l'ancienne fenêtre) fait virer ce test au ROUGE.

    ⚠️ Il interdisait `innerHTML` tout court. Depuis le 22/12 le script en
    emploie pour VIDER une zone avant de la remplir ; ce qu'il ne fait jamais,
    c'est y poser du HTML. Le texte passe par `textContent`, et les libellés
    par `WP_I18N` — c'est cela qu'on garde, et c'est plus précis.
    """
    src = re.sub(r"<!--.*?-->", "", _lire(GABARIT), flags=re.S)
    debut = src.find("<script")
    script = src[debut:] if debut >= 0 else ""
    script = _sans_commentaires_js(script)

    # 1 · `innerHTML` ne sert qu'à vider.
    for m in re.finditer(r"innerHTML\s*=\s*([^;\n]+)", script):
        valeur = m.group(1).strip()
        assert valeur in ("''", '""'), (
            "du HTML est posé par le script : %r" % valeur)

    # 2 · aucune PHRASE en dur. Le script a perdu ses commentaires : tout
    #     caractère accentué qui y reste est forcément du texte d'écran, et
    #     il doit passer par `WP_I18N`.
    #     ⚠️ Un compteur de chaînes naïf attrape du CODE entre deux
    #     apostrophes consécutives (`? k + '_1' : k + '_n'` laisse « : k + »).
    #     Un contrôle qui crie à tort n'est plus lu.
    accents = re.findall(r"[^\x00-\x7f]", script)
    assert not accents, (
        "le script porte du texte accentué : des phrases y sont écrites en "
        "dur au lieu de passer par le catalogue — %s" % sorted(set(accents)))
    # ⚠️ On ne cherche PAS de mots français nus : les noms de CLASSES en
    #     portent les mêmes (`wp-roles`, `est-retard`), et un contrôle qui
    #     crie à tort cesse d'être lu. Ce qu'un libellé anglais sans accent
    #     laisserait passer est tenu par `test_les_cles_du_JS_sont_INJECTEES`.


#: Longueur minimale d'un fragment cherché dans le HTML.#: Longueur minimale d'un fragment cherché dans le HTML.
#: ⚠️ Un fragment court est un FAUX POSITIF garanti : « et %s de plus » laissait
#: le morceau « et », qu'on retrouve dans n'importe quel texte anglais. Six
#: signes est le seuil où un fragment cesse d'apparaître par hasard.
FRAGMENT_MIN = 6


def _fragments(valeur):
    """Les morceaux FIXES d'un libellé à trou, du plus long au plus court.

    ⚠️ On lit TOUS les morceaux, pas seulement celui d'avant le `%s` : un
    libellé dont le nombre vient en premier (« %s autres en attente ») n'avait
    aucun préfixe, et sortait donc entièrement du contrôle.
    """
    return sorted((m.strip() for m in valeur.split("%s")),
                  key=len, reverse=True)


def _valeurs_welcome():
    """Les couples (fr, en) des clés `welcome.*` qui DIFFÈRENT d'une langue à
    l'autre — les seules sur lesquelles une fuite se voie.

    Pour un libellé à trou, on retient son fragment fixe le plus long, à
    condition qu'il atteigne `FRAGMENT_MIN`. Une clé dont aucun fragment n'est
    assez long sort du contrôle : `test_les_libelles_neufs_existent_dans_LES_DEUX_langues`
    garde alors qu'elle est bien traduite.
    """
    from Code.translations import TRANSLATIONS

    couples = []
    for cle, fr in TRANSLATIONS["fr"].items():
        if not cle.startswith("welcome."):
            continue
        en = TRANSLATIONS["en"].get(cle)
        if not isinstance(fr, str) or not isinstance(en, str):
            continue
        frs = [m for m in _fragments(fr) if len(m) >= FRAGMENT_MIN]
        ens = [m for m in _fragments(en) if len(m) >= FRAGMENT_MIN]
        if frs and ens and frs[0] != ens[0]:
            couples.append((cle, frs[0], ens[0]))
    return couples


def test_chaque_palier_a_sa_phrase_dans_les_deux_langues():
    """⚠️ La phrase de palier se résout en PYTHON, avec quatre clés écrites en
    toutes lettres. Une clé assemblée dans le gabarit
    (`t('welcome.tier.' ~ palier)`) échappait au contrôle de couverture, qui
    l'a d'ailleurs attrapée : un cinquième palier aurait affiché
    « welcome.tier.machin » en clair.

    RATCHET : retirer une entrée de `PHRASE_PALIER`, ou sa traduction, fait
    virer ce test au ROUGE.
    """
    from Code.bienvenue import PHRASE_PALIER
    from Code.permissions import PALIERS as PALIERS_PERMISSIONS
    from Code.translations import TRANSLATIONS

    assert set(PHRASE_PALIER) == set(PALIERS_PERMISSIONS), (
        "les paliers de `permissions.py` et les phrases de la fenêtre ont "
        "divergé : %r vs %r" % (sorted(PHRASE_PALIER), sorted(PALIERS_PERMISSIONS)))
    for palier, cle in PHRASE_PALIER.items():
        for lang in ("fr", "en"):
            assert TRANSLATIONS[lang].get(cle), (
                "le palier %s n'a pas de phrase en %s (clé %s)"
                % (palier, lang, cle))


def test_le_gabarit_n_assemble_aucune_cle_de_traduction():
    """RATCHET : revenir à `t('welcome.tier.' ~ …)` fait virer ce test au
    ROUGE — et le contrôle de couverture avec lui."""
    src = re.sub(r"<!--.*?-->", "", _lire(GABARIT), flags=re.S)
    assembles = re.findall(r"t\(\s*'[^']*'\s*~", src) + \
                re.findall(r"t\(\s*\"[^\"]*\"\s*~", src)
    assert not assembles, (
        "une clé de traduction est assemblée dans le gabarit : %r — elle "
        "échappe au contrôle de couverture" % (assembles,))


def test_toutes_les_cles_welcome_existent_en_anglais():
    from Code.translations import TRANSLATIONS

    manquantes = [c for c in TRANSLATIONS["fr"]
                  if c.startswith("welcome.") and c not in TRANSLATIONS["en"]]
    assert not manquantes, "clés sans traduction anglaise : %r" % (manquantes,)


def test_le_detecteur_lit_AUSSI_les_suffixes():
    """⚠️ Il ne comparait que le morceau d'AVANT le `%s`. Un libellé dont le
    nombre vient en premier — « %s modification(s) de fiche » — n'avait donc
    aucun préfixe, et sortait entièrement du contrôle de fuite.

    RATCHET : revenir à `fr.split("%s")[0]` fait virer ce test au ROUGE.
    """
    couverts = {cle for cle, _fr, _en in _valeurs_welcome()}
    assert "welcome.props_fiche" in couverts, (
        "un libellé dont le nombre vient en premier échappe au contrôle")
    # Et le seuil écarte bien les fragments trop courts pour signifier quoi
    # que ce soit : « et » se retrouve dans n'importe quel texte anglais.
    for _cle, fr, en in _valeurs_welcome():
        assert len(fr) >= FRAGMENT_MIN and len(en) >= FRAGMENT_MIN, (fr, en)


@pytest.mark.parametrize("palier", list(PALIERS))
def test_la_page_anglaise_ne_laisse_filtrer_aucune_phrase_francaise(
        app, client, comptes, palier):
    """⚠️ On relit le HTML BRUT, attributs compris (`title`, `aria-label`) :
    une fuite se cache aussi bien dans une info-bulle que dans le texte.

    RATCHET : réécrire une phrase en dur dans le gabarit (comme l'ancien
    « Aucune nouveauté à afficher. ») fait virer ce test au ROUGE.
    """
    _oublier(app, comptes[palier])
    _connecter(app, client, comptes[palier], lang="en")
    # On ne lit que la fenêtre : le reste de la page a ses propres contrôles.
    fenetre = _fenetre_rendue(_page(client))

    fuites = [(cle, fr) for cle, fr, _en in _valeurs_welcome() if fr in fenetre]
    assert not fuites, "phrases françaises dans la fenêtre anglaise : %r" % (fuites,)


@pytest.mark.parametrize("palier", list(PALIERS))
def test_la_page_francaise_ne_laisse_filtrer_aucune_phrase_anglaise(
        app, client, comptes, palier):
    _oublier(app, comptes[palier])
    _connecter(app, client, comptes[palier], lang="fr")
    fenetre = _fenetre_rendue(_page(client))

    fuites = [(cle, en) for cle, _fr, en in _valeurs_welcome() if en in fenetre]
    assert not fuites, "phrases anglaises dans la fenêtre française : %r" % (fuites,)


@pytest.mark.parametrize("lang,autre", [("en", "fr"), ("fr", "en")])
def test_le_bouton_de_la_nav_est_traduit_jusque_dans_ses_attributs(
        app, client, comptes, lang, autre):
    """⚠️ Le bouton de réouverture n'a PAS de libellé visible : tout ce qu'il
    dit vit dans `title` et `aria-label`. C'est exactement l'endroit qu'un
    contrôle de traduction oublie — et le seul que lise une personne au
    lecteur d'écran.

    RATCHET : écrire le libellé en dur dans `header_buttons.html` fait virer ce
    test au ROUGE.
    """
    from Code.translations import t

    _connecter(app, client, comptes["admin"], lang=lang)
    html = _page(client)
    i = html.find('id="nav-bienvenue"')
    assert i >= 0, "le bouton de réouverture a disparu de la page"
    balise = html[html.rfind("<button", 0, i):html.find(">", i)]

    attendu = t("welcome.reopen", lang)
    indesirable = t("welcome.reopen", autre)
    assert f'title="{attendu}"' in balise, (
        "le `title` n'est pas dans la langue du compte : %r" % (balise,))
    assert f'aria-label="{attendu}"' in balise, (
        "l'`aria-label` n'est pas dans la langue du compte : %r" % (balise,))
    assert indesirable not in balise, (
        "la phrase de l'autre langue fuit dans les attributs du bouton")


def test_la_fenetre_se_rend_bien_dans_les_deux_langues(app, client, comptes):
    """Le contrôle d'en face : les fuites se taisent aussi quand RIEN ne
    s'affiche. On vérifie donc que la fenêtre porte bien, dans chaque langue,
    la phrase de palier attendue."""
    from Code.translations import t

    for lang in ("fr", "en"):
        _oublier(app, comptes["admin"])
        _connecter(app, client, comptes["admin"], lang=lang)
        html = _page(client)
        attendu = t("welcome.tier.admin", lang)
        assert attendu in html, (
            "la phrase de palier manque en %s : %r" % (lang, attendu))
        assert t("welcome.doors", lang) in html


# ══════════════════════════════════════════════════════════════════════════
#  Elle se déploie en LARGEUR, pas en hauteur
# ══════════════════════════════════════════════════════════════════════════

def _regle(css, selecteur):
    """Le corps d'une règle CSS, du sélecteur à son accolade fermante."""
    i = css.find(selecteur + " {")
    assert i >= 0, "règle introuvable : %s" % selecteur
    return css[i:css.find("}", i)]


def test_la_fenetre_se_deploie_en_largeur():
    """RATCHET : repasser le corps en une seule colonne, ou rétrécir la carte,
    fait virer ce test au ROUGE.

    ⚠️ Mesuré : en colonne unique, un compte d'administrateur donnait une
    carte de 620 x 780 px qui passait sous le pli d'un portable. En deux
    colonnes elle fait 1000 x 701 px et tient entière jusqu'en 1280 x 800.
    La largeur est la ressource dont on dispose — pas la hauteur.
    """
    css = _lire(FEUILLE)

    carte = _regle(css, "#welcome-popup-card")
    largeur = re.search(r"max-width:\s*(\d+)px", carte)
    assert largeur, "la carte ne borne plus sa largeur"
    assert int(largeur.group(1)) >= 900, (
        "la carte est revenue à une colonne étroite (max-width: %spx) : "
        "le contenu repart en hauteur" % largeur.group(1))

    corps = _regle(css, "#welcome-popup-body")
    assert "display: grid" in corps, (
        "le corps de la fenêtre n'est plus une grille : les sections "
        "s'empilent de nouveau")
    pistes = re.search(r"grid-template-columns:([^;]+);", corps)
    assert pistes, "le corps ne déclare plus ses colonnes"
    assert pistes.group(1).count("minmax(") >= 2, (
        "le corps n'a plus qu'une colonne : %r" % pistes.group(1).strip())


def test_sur_un_ecran_etroit_elle_retombe_en_une_colonne():
    """RATCHET : retirer le repli fait virer ce test au ROUGE.

    Deux colonnes sur un écran étroit donnent des libellés sur quatre lignes —
    plus HAUT que la version empilée qu'on cherchait à raccourcir. Le seuil se
    compare à la largeur réelle de la fenêtre : les requêtes média ignorent le
    `zoom` du body.
    """
    css = _lire(FEUILLE)
    i = css.find("@media (max-width: 900px)")
    assert i >= 0, (
        "le repli en colonne unique a disparu : sur un écran étroit la "
        "fenêtre garde deux colonnes illisibles")
    bloc = css[i:css.find("\n}", i)]

    assert "#welcome-popup-body" in bloc, (
        "le repli ne touche plus le corps de la fenêtre")
    corps = bloc[bloc.find("#welcome-popup-body"):]
    pistes = re.search(r"grid-template-columns:([^;]+);", corps)
    assert pistes and pistes.group(1).count("minmax(") == 1, (
        "le corps ne retombe pas sur une seule colonne : %r"
        % (pistes.group(1).strip() if pistes else None,))

    # ⚠️ `.wp-portes:has(...)` est plus spécifique que `.wp-portes` : sans le
    # même sélecteur ici, les portes d'un administrateur resteraient sur deux
    # colonnes dans un écran où elles ne tiennent pas.
    assert ".wp-portes:has(" in bloc, (
        "le repli des portes n'a pas la spécificité de la règle qu'il "
        "annule : elle l'emportera")


# ══════════════════════════════════════════════════════════════════════════
#  Ce qu'elle montre de CONCRET : les propositions reçues
#
#  ⚠️⚠️ Le défaut de fond réparé ici : `attentes()` ne lisait qu'UNE des deux
#  files de propositions (`carto_sharing`), alors que le bandeau de la page
#  Carte lit les DEUX — un coordinateur pouvait donc lire « 2 à arbitrer »
#  dans cette fenêtre et « 5 » sur le bandeau, pour la même attente.
# ══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def decor_props(app, comptes):
    """Une carto commune du champion, et des propositions en attente dessus.

    ⚠️ Tout est détruit en partant : une carto laissée COMMUNE devient le repli
    « aucune entité active » des fichiers suivants, et une proposition en
    attente ferait apparaître un bandeau dans des tests qui ne parlent pas de
    gouvernance.
    """
    from Code.extensions import db
    from Code.models.models import (ActivityChangeRequest, CartoChangeRequest,
                                    Entity)

    with app.app_context():
        ent = Entity(name="T127 carto commune", owner_id=comptes["champion"],
                     is_shared=True)
        db.session.add(ent)
        db.session.commit()
        eid = ent.id
    yield {"entity": eid, "auteur": comptes["champion"]}
    with app.app_context():
        CartoChangeRequest.query.filter_by(entity_id=eid).delete()
        ActivityChangeRequest.query.filter_by(entity_id=eid).delete()
        e = db.session.get(Entity, eid)
        if e is not None:
            db.session.delete(e)
        db.session.commit()


def _proposer_carto(app, eid, auteur, n=1):
    from Code.extensions import db
    from Code.models.models import CartoChangeRequest
    with app.app_context():
        for i in range(n):
            db.session.add(CartoChangeRequest(
                entity_id=eid, author_id=auteur, status="pending",
                title="T127 carte %d" % i, diagram="{}"))
        db.session.commit()


def _proposer_fiche(app, eid, auteur, gestes=2, statut="pending"):
    import json as _json
    from Code.extensions import db
    from Code.models.models import ActivityChangeRequest
    actions = [{"op": "task.add", "objet": "T127 tache %d" % i}
               for i in range(gestes)]
    with app.app_context():
        cr = ActivityChangeRequest(entity_id=eid, author_id=auteur,
                                   status=statut, actions=_json.dumps(actions))
        db.session.add(cr)
        db.session.commit()
        return cr.id


def _props(app, user_id, lang="fr"):
    from Code import bienvenue
    with app.test_request_context("/"):
        from flask import session
        session["user_id"] = user_id
        session["lang"] = lang
        return bienvenue.propositions_recues(lang=lang)


def _attentes(app, user_id, lang="fr"):
    from Code import bienvenue
    with app.test_request_context("/"):
        from flask import session
        session["user_id"] = user_id
        session["lang"] = lang
        return bienvenue.attentes(lang=lang)


def test_les_DEUX_files_de_propositions_sont_lues(app, comptes, decor_props):
    """⚠️ Le cliquet du défaut : en ne lisant que `carto_sharing`, on compte 2
    au lieu de 3 — et la fenêtre contredit le bandeau de la page Carte."""
    _proposer_carto(app, decor_props["entity"], decor_props["auteur"], n=2)
    _proposer_fiche(app, decor_props["entity"], decor_props["auteur"])

    vu = _props(app, comptes["coordinateur"])
    assert vu["n"] == 3, vu
    genres = sorted(l["genre"] for l in vu["lignes"])
    assert genres == ["carto", "carto", "fiche"], genres


def test_le_compte_annonce_est_celui_des_DEUX_sources(app, comptes, decor_props):
    """L'invariant, pas une seconde implémentation : ce que la fenêtre annonce
    doit valoir ce que rendent les deux fonctions dont le bandeau se sert."""
    _proposer_carto(app, decor_props["entity"], decor_props["auteur"], n=2)
    _proposer_fiche(app, decor_props["entity"], decor_props["auteur"])

    from Code.permissions import current_user
    with app.test_request_context("/"):
        from flask import session
        session["user_id"] = comptes["coordinateur"]
        from Code.routes.activite_propositions import (
            propositions_a_examiner as fiches)
        from Code.routes.carto_sharing import propositions_a_examiner as cartos
        acteur = current_user()
        attendu = len(cartos(acteur)) + len(fiches(acteur))
        from Code import bienvenue
        assert bienvenue.propositions_recues()["n"] == attendu


def test_chaque_proposition_est_NOMMEE_pas_comptee(app, comptes, decor_props):
    """Un chiffre n'apprend rien : il fallait ouvrir la file pour savoir ce
    qu'on venait de recevoir."""
    _proposer_fiche(app, decor_props["entity"], decor_props["auteur"], gestes=2)
    ligne = _props(app, comptes["coordinateur"])["lignes"][0]
    assert ligne["auteur"] and ligne["auteur"] != "", ligne
    assert "Bienvenue" in ligne["auteur"], ligne          # nom de famille du décor
    assert ligne["carto"] == "T127 carto commune", ligne
    assert "2" in ligne["quoi"], ligne                    # deux gestes


def test_au_dela_de_trois_elle_dit_et_n_de_plus(app, comptes, decor_props):
    """La fenêtre est LARGE, pas haute : dix lignes la feraient défiler, et
    c'est la file d'examen qui est faite pour les lire toutes."""
    from Code.bienvenue import PROPOSITIONS_NOMMEES
    _proposer_carto(app, decor_props["entity"], decor_props["auteur"],
                    n=PROPOSITIONS_NOMMEES + 2)
    vu = _props(app, comptes["coordinateur"])
    assert len(vu["lignes"]) == PROPOSITIONS_NOMMEES, vu
    assert vu["reste"] == 2, vu
    assert vu["n"] == PROPOSITIONS_NOMMEES + 2, vu


def test_rien_pour_qui_ne_tranche_pas(app, comptes, decor_props):
    """Les deux sources rendent [] tout de suite pour qui ne valide pas : la
    section n'existe donc pas, et son coût est nul pour ces paliers."""
    _proposer_carto(app, decor_props["entity"], decor_props["auteur"], n=2)
    for palier in ("user", "champion"):
        vu = _props(app, comptes[palier])
        assert vu["lignes"] == [], (palier, vu)
        assert vu["n"] == 0, (palier, vu)


def test_on_ne_s_alerte_pas_soi_meme(app, comptes, decor_props):
    from Code.extensions import db
    from Code.models.models import CartoChangeRequest
    with app.app_context():
        db.session.add(CartoChangeRequest(
            entity_id=decor_props["entity"], author_id=comptes["coordinateur"],
            status="pending", title="T127 la mienne", diagram="{}"))
        db.session.commit()
    assert _props(app, comptes["coordinateur"])["n"] == 0


def test_la_section_ne_redit_pas_ce_que_les_attentes_disaient(app, comptes,
                                                              decor_props):
    """⚠️ La ligne « n propositions à arbitrer » a cédé la place à la section
    qui les NOMME. Les deux ensemble diraient deux fois la même chose, et son
    libellé est devenu une clé morte."""
    _proposer_carto(app, decor_props["entity"], decor_props["auteur"], n=2)
    cles = [a["cle"] for a in _attentes(app, comptes["coordinateur"])]
    assert "arbitrer" not in cles, cles

    from Code.translations import TRANSLATIONS
    for langue in ("fr", "en"):
        assert "welcome.wait.review" not in TRANSLATIONS[langue], langue


def test_les_decisions_comptent_les_DEUX_files(app, comptes, decor_props):
    """⚠️ Seule celle de la carto l'était : une décision sur une proposition de
    FICHE ne s'annonçait nulle part ici."""
    from Code.extensions import db
    from Code.models.models import ActivityChangeRequest, CartoChangeRequest
    with app.app_context():
        db.session.add(CartoChangeRequest(
            entity_id=decor_props["entity"], author_id=comptes["champion"],
            status="approved", title="T127 tranchee", diagram="{}"))
        db.session.commit()
    _proposer_fiche(app, decor_props["entity"], comptes["champion"],
                    statut="rejected")

    att = {a["cle"]: a["n"] for a in _attentes(app, comptes["champion"])}
    assert att.get("decisions") == 2, att


def test_un_brouillon_non_envoye_est_annonce(app, comptes, decor_props):
    """Le geste le plus facile à oublier : on range trois modifications, on
    change de page, et personne ne les examinera jamais."""
    _proposer_fiche(app, decor_props["entity"], comptes["champion"],
                    gestes=3, statut="draft")
    att = {a["cle"]: a["n"] for a in _attentes(app, comptes["champion"])}
    assert att.get("brouillon") == 3, att


def test_un_brouillon_VIDE_ne_s_annonce_pas(app, comptes, decor_props):
    """On compte les GESTES, pas les lignes : un brouillon ouvert et vide
    n'attend rien de personne."""
    _proposer_fiche(app, decor_props["entity"], comptes["champion"],
                    gestes=0, statut="draft")
    cles = [a["cle"] for a in _attentes(app, comptes["champion"])]
    assert "brouillon" not in cles, cles


def test_les_seances_a_tenir_sont_annoncees(app, client, comptes):
    """RÉÉCRIT le 22/12 : elles ne sont plus COMPTÉES dans `attentes()` — elles
    ont leur propre section, qui les NOMME avec leur date. La garantie reste la
    même, par l'autre chemin : une séance à tenir ne doit pas se perdre.
    """
    from datetime import date, timedelta

    from Code.extensions import db
    from Code.models.models import SessionEvaluation
    with app.app_context():
        s = SessionEvaluation(user_id=comptes["user"],
                              developpeur_user_id=comptes["coordinateur"],
                              date_prevue=date.today() + timedelta(days=2),
                              statut="prevue")
        db.session.add(s)
        db.session.commit()
        sid = s.id
    try:
        _connecter(app, client, comptes["coordinateur"])
        d = client.get("/api/bienvenue/profil").get_json()
        assert sid in [x["id"] for x in d["seances"]], (
            "une séance à tenir dans deux jours ne remonte pas : %s" % d["seances"])
        # ⚠️ Et elle n'est PLUS comptée deux fois : la ligne a quitté les
        # attentes, sinon la fenêtre dirait la même chose à deux endroits.
        cles = [a["cle"] for a in _attentes(app, comptes["coordinateur"])]
        assert "seances" not in cles, cles
    finally:
        with app.app_context():
            obj = db.session.get(SessionEvaluation, sid)
            if obj is not None:
                db.session.delete(obj)
            db.session.commit()


def test_la_fenetre_ne_charge_JAMAIS_toute_la_table_des_seances(app, comptes):
    """⚠️ `_sessions_lisibles` rend `SessionEvaluation.query.all()` pour un
    statut élevé. Il faut une fenêtre BORNÉE sur `date_prevue`, jamais ce
    chargement — même pour une section qui n'arrive qu'à l'ouverture.

    ⚠️ Ce cliquet lisait d'abord la SOURCE de `bienvenue.py` : vert en local,
    ROUGE à chaque exécution dans l'arbre d'image, qui est compilé en bytecode
    (le piège de `repet_image`, déjà payé par `test_65`, `test_107` et
    `test_111`). Il regarde le RÉSULTAT — portable, et plus fort.

    ⚠️ RÉÉCRIT le 22/12 : il espionnait les requêtes d'`attentes()`, qui n'en
    envoie plus aucune sur cette table depuis que la section les nomme. On
    mesure donc là où la lecture a lieu désormais.

    RATCHET : remplacer la fenêtre bornée par `_sessions_lisibles` fait virer
    ce test au ROUGE.
    """
    from datetime import date, timedelta

    from Code.bienvenue import _mes_seances
    from Code.extensions import db
    from Code.models.models import SessionEvaluation, User

    # Deux séances qui ne regardent PAS l'acteur : un chargement global les
    # verrait, une fenêtre filtrée ne les rend pas.
    with app.app_context():
        pour_autrui = [
            SessionEvaluation(user_id=comptes["user"],
                              developpeur_user_id=comptes["champion"],
                              date_prevue=date.today() + timedelta(days=1),
                              statut="prevue"),
            SessionEvaluation(user_id=comptes["user"],
                              developpeur_user_id=comptes["champion"],
                              date_prevue=date.today() + timedelta(days=3),
                              statut="prevue"),
        ]
        db.session.add_all(pour_autrui)
        db.session.commit()
        ids = [x.id for x in pour_autrui]
    try:
        # ⚠️ `test_request_context` et non `app_context` : `nom_affiche` lit la
        # session, et il LÈVE hors requête (le piège de `_domaines_en_ecart`).
        with app.test_request_context():
            acteur = db.session.get(User, comptes["admin"])
            seances, _jours = _mes_seances(acteur)
        vus = [x["id"] for x in seances]
        for i in ids:
            assert i not in vus, (
                "une séance qui ne me regarde pas remonte : la lecture n'est "
                "pas filtrée")
    finally:
        with app.app_context():
            for i in ids:
                obj = db.session.get(SessionEvaluation, i)
                if obj is not None:
                    db.session.delete(obj)
            db.session.commit()

def test_les_auteurs_sont_lus_en_UNE_requete(app, comptes, decor_props):
    """⚠️ `cr.author` dans la boucle ferait un aller par proposition, sur une
    fenêtre rendue à CHAQUE page de l'application.

    ⚠️ Le décor sème TROIS auteurs différents : avec un seul, `ids` n'a qu'un
    élément et une requête par ligne rend exactement le même compte — le
    cliquet restait vert en remettant le défaut (vérifié).
    """
    from sqlalchemy import event

    from Code.extensions import db
    from Code.models.models import CartoChangeRequest

    auteurs = [comptes["champion"], comptes["user"], comptes["admin"]]
    with app.app_context():
        for i, auteur in enumerate(auteurs * 2):
            db.session.add(CartoChangeRequest(
                entity_id=decor_props["entity"], author_id=auteur,
                status="pending", title="T127 cout %d" % i, diagram="{}"))
        db.session.commit()

    with app.app_context():
        moteur = db.engine
        vues = []

        def espion(conn, cur, stmt, params, ctx, many):
            vues.append(" ".join(str(stmt).split()))

        event.listen(moteur, "before_cursor_execute", espion)
        try:
            with app.test_request_context("/"):
                from flask import session
                session["user_id"] = comptes["coordinateur"]
                from Code import bienvenue
                vu = bienvenue.propositions_recues()
        finally:
            event.remove(moteur, "before_cursor_execute", espion)

    assert vu["n"] == 6, vu
    # Les noms des auteurs : UNE seule requête, et elle les demande ENSEMBLE.
    sur_users = [q for q in vues
                 if "FROM users" in q and "users.id IN" in q]
    assert len(sur_users) == 1, (
        "les auteurs sont lus en %d requête(s) au lieu d'une : %r"
        % (len(sur_users), sur_users[:3]))
    # Et les trois noms sont bien là : on ne lit pas qu'un auteur sur trois.
    noms = {l["auteur"] for l in vu["lignes"]}
    assert len(noms) >= 2, noms


def test_les_libelles_neufs_existent_dans_LES_DEUX_langues():
    """⚠️ On lit les DICTIONNAIRES, pas `t()` : une clé absente de l'anglais
    retombe SILENCIEUSEMENT sur le français, et le contrôle passerait."""
    from Code.translations import TRANSLATIONS
    neuves = ["welcome.props", "welcome.props_open", "welcome.props_more",
              "welcome.props_cartos", "welcome.props_carto",
              "welcome.props_fiche", "welcome.props_anon",
              # ⚠️ `welcome.wait.sessions` est partie le 22/12 AVEC son
              # dernier lecteur : les séances ont leur propre section, qui les
              # nomme. Une clé gardée sans lecteur pourrit.
              "welcome.wait.draft"]
    for langue in ("fr", "en"):
        manquantes = [c for c in neuves if c not in TRANSLATIONS[langue]]
        assert not manquantes, (langue, manquantes)
    identiques = [c for c in neuves
                  if TRANSLATIONS["fr"][c] == TRANSLATIONS["en"][c]]
    assert not identiques, identiques


def test_les_libelles_a_trou_gardent_leur_marqueur():
    """`%s` résolu en Python, comme `welcome.hello` — pas `[[n]]`, qui est la
    convention des catalogues lus par le JavaScript."""
    from Code.translations import TRANSLATIONS
    for cle in ("welcome.props_more", "welcome.props_cartos",
                "welcome.props_fiche"):
        for langue in ("fr", "en"):
            valeur = TRANSLATIONS[langue][cle]
            assert "%s" in valeur, (cle, langue, valeur)
            assert "[[" not in valeur, (cle, langue, valeur)


def test_la_section_vit_dans_la_colonne_DE_GAUCHE():
    """⚠️ La contrainte du gabarit : « une section de plus va dans une colonne
    existante — une troisième colonne ne tiendrait pas la largeur »."""
    g = _lire(GABARIT)
    debut = g.index('class="wp-col wp-col--actu"')
    fin = g.index('class="wp-col wp-col--vous"')
    colonne = g[debut:fin]
    assert "wp-bloc--props" in colonne, (
        "la section des propositions n'est pas dans la colonne de gauche")
    # Et AVANT les nouveautés : c'est la seule chose sur laquelle on attend
    # une réponse de ce compte.
    assert colonne.index("wp-bloc--props") < colonne.index("welcome.news"), (
        "les propositions passent après les nouveautés")
    assert g.count('class="wp-col') == 2, (
        "une troisième colonne est apparue dans la fenêtre")


def test_la_section_n_est_pas_rendue_quand_il_n_y_a_rien(app, client, comptes):
    """Une section d'alerte qui s'affiche à vide cesse d'être lue."""
    _connecter(app, client, comptes["coordinateur"])
    html = _page(client)
    assert "wp-bloc--props" not in html


def test_la_section_est_rendue_dans_les_deux_langues(app, client, comptes,
                                                     decor_props):
    _proposer_carto(app, decor_props["entity"], decor_props["auteur"], n=1)
    for langue, mot in (("fr", "Propositions reçues"),
                        ("en", "Proposals received")):
        _connecter(app, client, comptes["coordinateur"], lang=langue)
        html = _page(client)
        assert "wp-bloc--props" in html, langue
        assert mot in html, langue
        # Aucune clé brute, aucun marqueur laissé en plan.
        assert "welcome.props" not in html, langue
        assert ">%s<" not in html, langue


def test_l_habillage_de_la_section_ne_lit_pas_l_accent_de_la_RACINE():
    """⚠️ `--pg-accent-soft` et ses frères sont déclarés sur `:root`, où
    `--pg-accent` vaut encore le gris par défaut : ils rendent du GRIS sur
    toute l'application."""
    css = _lire(FEUILLE)
    sans_commentaires = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    i = sans_commentaires.find(".wp-bloc--props")
    assert i > 0, "l'habillage de la section est absent"
    for jeton in ("--pg-accent-soft", "--pg-accent-softer",
                  "--pg-accent-border", "--pg-accent-glow"):
        assert jeton not in sans_commentaires[i:], jeton


# ══════════════════════════════════════════════════════════════════════
#  ⚠️ Les liens qu'elle sert doivent MENER quelque part
# ══════════════════════════════════════════════════════════════════════
class TestAucunLienMort:
    """Trouvé au banc (27/11) : la ligne « séances à tenir » pointait
    `/competences/`, qui rend **404** — la page est `/competences/view`. Cette
    fenêtre s'affiche sur CHAQUE page de l'application : un lien mort y est vu
    par tout le monde, et rien ne le disait."""

    @staticmethod
    def _chemins(module):
        """Les chemins écrits en dur dans un module, lus dans son BYTECODE.

        ⚠️ `inspect.getsource` ÉCHOUE dans l'arbre d'image, compilé en
        bytecode-only : ce contrôle y rougissait à chaque exécution, et un
        contrôle qui rougit toujours n'est plus lu. Les CONSTANTES, elles,
        survivent à la compilation — même couverture, et portable.
        ⚠️ On descend dans les code-objets imbriqués (`co_consts` porte le
        code des fonctions internes et des compréhensions) : s'arrêter au
        premier niveau raterait la moitié des lignes de la fenêtre.
        """
        import types
        a_voir = [v.__code__ for v in vars(module).values()
                  if isinstance(v, types.FunctionType)
                  and v.__module__ == module.__name__]
        vus, out = set(), set()
        while a_voir:
            code = a_voir.pop()
            if id(code) in vus:
                continue
            vus.add(id(code))
            for k in code.co_consts:
                if isinstance(k, types.CodeType):
                    a_voir.append(k)
                elif isinstance(k, str) and k.startswith("/") and " " not in k:
                    out.add(k)
        return out

    def test_chaque_href_de_la_fenetre_resout(self, app):
        from werkzeug.routing import RequestRedirect
        from Code import bienvenue

        # On relève les chemins écrits en dur dans le module, plutôt que de
        # monter un décor pour chaque ligne : c'est l'écriture qu'on garde.
        hrefs = self._chemins(bienvenue)
        # ⚠️ Et ceux du GABARIT : deux sections y portent leur propre lien
        # depuis le 22/12 (« Voir mes compétences », « Ouvrir le calendrier »),
        # et un lien mort s'y lirait sur CHAQUE page comme ailleurs.
        for m in re.finditer(r'href="(/[^"{]*)"', _lire(GABARIT)):
            hrefs.add(m.group(1))
        assert len(hrefs) >= 3, "on doit en relever plusieurs (%d)" % len(hrefs)
        with app.test_request_context():
            cartes = app.url_map.bind("localhost")
            for h in sorted(hrefs):
                chemin = h.split("?", 1)[0]
                try:
                    cartes.match(chemin)
                except RequestRedirect:
                    pass                      # une redirection mène quelque part
                except Exception as e:
                    raise AssertionError("lien mort : %s (%s)" % (h, e))


# ══════════════════════════════════════════════════════════════════════════
#  LA REFONTE DU 22/12 : la nouvelle DA, vos rôles, vos rendez-vous
#
#  « j'aimerais que tu me la remprenne en changeant completement le style on
#  lui applique notre nouvelle DA et en retravaillant le sections de la pop
#  up, on garde le bounjour, on doit avoir l'affichage des différents roles du
#  user, de son niveau dans chaque si dispo, on doit avoir ce qu'il l'attends,
#  avec l'affichage de notre calendrier mais dans une section. »
# ══════════════════════════════════════════════════════════════════════════

CARTO_CSS = os.path.join(RACINE, "static", "cartography.css")
NAV_CSS = os.path.join(RACINE, "static", "cardnav.css")
VIEWER = os.path.join(RACINE, "Code", "routes", "templates",
                      "cartography_viewer.html")


def _sans_commentaires_css(css):
    """⚠️ Un commentaire qui explique une règle en CITE forcément la forme.
    Treizième fois que ce piège se présente dans ce dépôt."""
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _sans_commentaires_js(js):
    out, i, n = [], 0, len(js)
    while i < n:
        if js.startswith("//", i):
            j = js.find("\n", i)
            i = n if j < 0 else j
        elif js.startswith("/*", i):
            j = js.find("*/", i)
            i = n if j < 0 else j + 2
        else:
            out.append(js[i])
            i += 1
    return "".join(out)


class TestLeProfilNeSePaiePasAChaquePage:
    """⚠️⚠️ La règle de `Code/bienvenue.py` : le gabarit rend la fenêtre même
    FERMÉE, donc tout ce qu'`etat()` calcule se paie sur CHAQUE page. `profil()`
    fait une dizaine de requêtes — elle ne doit jamais être appelée là.

    Se vérifie rouge en appelant `profil()` depuis `etat()`.
    """

    def test_etat_n_appelle_jamais_le_profil(self, app, client, comptes):
        from Code import bienvenue

        appels = []
        vrai = bienvenue.profil
        bienvenue.profil = lambda *a, **k: (appels.append(1), None)[1]
        try:
            _connecter(app, client, comptes["admin"])
            _page(client)
        finally:
            bienvenue.profil = vrai
        assert appels == [], (
            "`profil()` est appelée au rendu d'une page : elle fait une "
            "dizaine de requêtes, et la fenêtre est rendue partout")

    def test_etat_n_appelle_ni_les_roles_ni_les_seances(self, app, client,
                                                        comptes):
        """La même garantie, par les deux aides — au cas où `profil()` serait
        contournée."""
        from Code import bienvenue

        appels = []
        vr, vs = bienvenue._mes_roles, bienvenue._mes_seances
        bienvenue._mes_roles = lambda *a, **k: (appels.append("roles"), [])[1]
        bienvenue._mes_seances = lambda *a, **k: (appels.append("seances"), ([], []))[1]
        try:
            _connecter(app, client, comptes["coordinateur"])
            _page(client)
        finally:
            bienvenue._mes_roles, bienvenue._mes_seances = vr, vs
        assert appels == [], "le rendu d'une page charge le profil : %s" % appels


class TestLaRouteDuProfil:
    """`GET /api/bienvenue/profil` — appelée à l'OUVERTURE, et sur SOI."""

    def test_sans_compte_401(self, app):
        anon = app.test_client()          # `client` est partagé et connecté
        rep = anon.get("/api/bienvenue/profil")
        assert rep.status_code == 401

    def test_elle_rend_les_deux_sections(self, app, client, comptes):
        _connecter(app, client, comptes["admin"])
        d = client.get("/api/bienvenue/profil").get_json()
        assert d["ok"] is True
        assert isinstance(d["roles"], list)
        assert isinstance(d["seances"], list)
        # ⚠️ « Aujourd'hui » vient du SERVEUR : le navigateur peut être à un
        # autre fuseau, et c'est lui qui décide de ce qui est en retard.
        assert re.match(r"^\d{4}-\d{2}-\d{2}$", d["aujourdhui"])

    def test_elle_est_en_GET_et_sur_soi(self):
        """⚠️ Pas de `user_id` à passer : la fenêtre parle de qui la lit."""
        src = _lire(os.path.join(RACINE, "Code", "routes", "changelog.py"))
        i = src.index("def bienvenue_profil")
        entete = src[src.rindex("@changelog_bp.route", 0, i):i]
        assert re.search(r"methods=\[['\"]GET['\"]\]", entete), entete
        # ⚠️ Les DOCSTRINGS comptent comme des commentaires : celle de la
        # route EXPLIQUE qu'elle ne prend pas d'identifiant, donc elle en cite
        # le nom. Quatorzième fois que ce piège se présente.
        corps = _sans_commentaires_py(src[i:src.index("\n@", i)])
        assert "user_id" not in corps, (
            "la route prend un identifiant : elle ne parle plus de qui la lit")


class TestLeNiveauDUnRole:
    """⚠️ Le niveau d'un rôle est le MINIMUM de ses activités, et il n'existe
    QUE si toutes les activités évaluables sont notées — la règle de tout le
    module (NULL ≠ 0). Une moyenne partielle laisserait croire qu'un rôle à
    moitié noté est tenu.

    Se vérifie rouge en remplaçant le minimum par une moyenne, ou en rendant
    un niveau sans exiger `complet`.
    """

    def _roles(self, monkeypatch, activites, roles):
        from Code import bienvenue

        monkeypatch.setattr(
            "Code.apercu_competences.apercu",
            lambda acteur, uid: {"roles": roles, "activites": activites})

        class _Faux:
            id = 1
        # ⚠️ `test_request_context` : `level_label` lit la session, et il LÈVE
        # hors requête — le piège déjà payé par `_domaines_en_ecart`.
        from flask import current_app
        with current_app.test_request_context():
            return bienvenue._mes_roles(_Faux())

    def test_le_minimum_et_non_la_moyenne(self, monkeypatch):
        r = self._roles(
            monkeypatch,
            [{"role_ids": [7], "n_results": 1, "demonstrated_level": 1,
              "required_level": 3, "etat": "gap"},
             {"role_ids": [7], "n_results": 1, "demonstrated_level": 4,
              "required_level": 3, "etat": "held"}],
            [{"role_id": 7, "role_name": "Qualité"}])
        assert len(r) == 1
        assert r[0]["niveau"] == 1, (
            "le niveau d'un rôle n'est pas le minimum de ses activités : %s"
            % r[0]["niveau"])

    def test_NULL_tant_qu_une_activite_evaluable_n_est_pas_notee(self, monkeypatch):
        r = self._roles(
            monkeypatch,
            [{"role_ids": [7], "n_results": 1, "demonstrated_level": 3,
              "required_level": 2, "etat": "held"},
             {"role_ids": [7], "n_results": 2, "demonstrated_level": None,
              "required_level": 2, "etat": "todo"}],
            [{"role_id": 7, "role_name": "Qualité"}])
        assert r[0]["niveau"] is None, (
            "un rôle à moitié noté porte un niveau : NULL ≠ 0, et un rôle "
            "n'est pas tenu à moitié")

    def test_un_role_sans_activite_le_DIT(self, monkeypatch):
        """Il n'a pas un niveau zéro : il n'a rien à mesurer."""
        r = self._roles(monkeypatch, [],
                        [{"role_id": 9, "role_name": "Développeur"}])
        assert r[0]["n_act"] == 0 and r[0]["niveau"] is None

    def test_le_requis_est_le_PLUS_EXIGEANT(self, monkeypatch):
        """C'est la barre à franchir PARTOUT pour que le rôle soit tenu."""
        r = self._roles(
            monkeypatch,
            [{"role_ids": [7], "n_results": 1, "demonstrated_level": 2,
              "required_level": 2, "etat": "held"},
             {"role_ids": [7], "n_results": 1, "demonstrated_level": 2,
              "required_level": 4, "etat": "gap"}],
            [{"role_id": 7, "role_name": "Qualité"}])
        assert r[0]["requis"] == 4


class TestLesSeances:
    """⚠️ Les miennes DES DEUX CÔTÉS, et jamais toute la table."""

    def test_jamais_sessions_lisibles(self):
        """⚠️ Celui-là rend `SessionEvaluation.query.all()` pour un statut
        élevé. Une fenêtre bornée sur `date_prevue`, même appelée à
        l'ouverture, ne charge pas la table entière.

        Se vérifie rouge en appelant `_sessions_lisibles` dans `_mes_seances`.
        """
        import inspect

        from Code import bienvenue
        src = _sans_commentaires_py(inspect.getsource(bienvenue._mes_seances))
        assert "_sessions_lisibles" not in src, (
            "`_mes_seances` charge toutes les sessions")

    def test_la_fenetre_est_BORNEE(self):
        """Sans borne, un agenda de trois ans remonterait d'un coup."""
        from Code import bienvenue
        assert 0 < bienvenue.CAL_AVANT <= 92
        assert 0 < bienvenue.CAL_APRES <= 185

    def test_les_deux_cotes(self, app, client, comptes):
        """Celles que je TIENS et celles où je suis ÉVALUÉ.

        Se vérifie rouge en ne filtrant que sur `developpeur_user_id` : un
        collaborateur n'en tient aucune, et sa section serait vide alors qu'il
        a des rendez-vous.
        """
        from datetime import date, timedelta

        from Code.extensions import db
        from Code.models.models import SessionEvaluation

        with app.app_context():
            s = SessionEvaluation(
                user_id=comptes["user"], role_id=None,
                developpeur_user_id=comptes["coordinateur"],
                date_prevue=date.today() + timedelta(days=3), statut="prevue")
            db.session.add(s)
            db.session.commit()
            sid = s.id
        try:
            _connecter(app, client, comptes["user"])
            d = client.get("/api/bienvenue/profil").get_json()
            vus = [x["id"] for x in d["seances"]]
            assert sid in vus, (
                "une séance où je suis ÉVALUÉ ne remonte pas : %s" % d["seances"])
            assert d["seances"][vus.index(sid)]["je_tiens"] is False
            # Et celui qui la tient la voit aussi.
            _connecter(app, client, comptes["coordinateur"])
            d2 = client.get("/api/bienvenue/profil").get_json()
            v2 = [x for x in d2["seances"] if x["id"] == sid]
            assert v2 and v2[0]["je_tiens"] is True
        finally:
            with app.app_context():
                ligne = db.session.get(SessionEvaluation, sid)
                if ligne is not None:
                    db.session.delete(ligne)
                    db.session.commit()


class TestLaLigneSeancesAQuitteLesAttentes:
    """⚠️ Elle a désormais sa propre section, qui les NOMME avec leur date : une
    ligne « 3 séances à tenir » au-dessus redirait la même chose deux fois —
    exactement pourquoi « propositions à arbitrer » est partie le 08/11.

    Bénéfice net : un COUNT de moins sur CHAQUE page.
    """

    def test_attentes_ne_compte_plus_les_seances(self):
        import inspect

        from Code import bienvenue
        src = _sans_commentaires_py(inspect.getsource(bienvenue.attentes))
        assert "SessionEvaluation" not in src, (
            "les séances sont encore comptées dans `attentes()`, alors que la "
            "section les nomme")

    def test_la_cle_part_avec_son_dernier_lecteur(self):
        """⚠️ Une clé qu'on retire SANS retirer son lecteur s'affiche TELLE
        QUELLE à l'écran, sans rien lever. L'inverse — la garder sans lecteur —
        la fait pourrir."""
        from Code.translations import TRANSLATIONS
        for langue in ("fr", "en"):
            assert "welcome.wait.sessions" not in TRANSLATIONS[langue]


class TestLesDeuxSectionsNeuves:
    """Leur squelette porte ses LIBELLÉS ; le JS n'y pose que des valeurs."""

    def test_les_libelles_sont_dans_le_gabarit(self):
        """⚠️ Sinon il faudrait un second jeu de libellés en JavaScript, et
        c'est exactement par là que les phrases en dur rentrent."""
        g = _lire(GABARIT)
        for cle in ("welcome.roles", "welcome.roles_vide", "welcome.roles_open",
                    "welcome.cal", "welcome.cal_vide", "welcome.cal_open"):
            assert "t('%s')" % cle in g, "libellé absent du gabarit : %s" % cle

    def test_les_cles_du_JS_sont_INJECTEES(self):
        """Tout ce que le JS lit par `L(...)` doit être servi par `WP_I18N`.

        ⚠️ L'accesseur rend la CLÉ quand elle manque, jamais un repli français :
        un repli en dur ne se voit pas.
        """
        g = _lire(GABARIT)
        i = g.index("window.WP_I18N = Object.assign(")
        bloc = g[i:g.index("});", i)]
        injectees = set(re.findall(r"^\s*(\w+):", bloc, flags=re.M))
        js = _sans_commentaires_js(g[g.index("const L = (k) =>"):])
        lues = set(re.findall(r"L\('([a-z_0-9]+)'\)", js))
        # `nf(k, n)` lit `k_1` et `k_n`.
        for k in re.findall(r"nf\('([a-z_0-9]+)'", js):
            lues |= {k + "_1", k + "_n"}
        manquantes = sorted(lues - injectees)
        assert not manquantes, "clés lues et non injectées : %s" % manquantes
        assert len(lues) >= 8, "le relevé ne trouve presque rien (%d)" % len(lues)

    def test_les_cles_existent_dans_LES_DEUX_LANGUES(self):
        from Code.translations import TRANSLATIONS
        neuves = [c for c in TRANSLATIONS["fr"]
                  if c.startswith(("welcome.role", "welcome.cal", "welcome.vous"))]
        assert len(neuves) >= 15, "trop peu de clés relevées (%d)" % len(neuves)
        for c in neuves:
            assert c in TRANSLATIONS["en"], "clé absente de l'anglais : %s" % c
            assert TRANSLATIONS["en"][c] != TRANSLATIONS["fr"][c] or "%" in TRANSLATIONS["fr"][c], (
                "l'anglais recopie le français : %s" % c)

    def test_un_echec_RETIRE_les_sections(self):
        """⚠️ Une section qui reste sur « Chargement… » se lit comme un défaut.

        Se vérifie rouge en retirant `echec()` du `catch`.
        """
        js = _sans_commentaires_js(_lire(GABARIT))
        i = js.index("function charger()")
        corps = js[i:js.index("function echec()")]
        assert corps.count("echec()") >= 2, (
            "l'échec du profil ne retire pas les sections : %s" % corps)
        ech = js[js.index("function echec()"):]
        ech = ech[:ech.index("function montrer")]
        assert ".remove()" in ech

    def test_le_profil_n_est_demande_QU_UNE_FOIS(self):
        """Rouvrir la fenêtre ne rappelle pas le serveur."""
        js = _sans_commentaires_js(_lire(GABARIT))
        i = js.index("function charger()")
        corps = js[i:js.index("fetch('/api/bienvenue/profil'")]
        assert "if (profil) return;" in corps, corps

    def test_le_JS_pose_une_CLASSE_et_non_une_variable(self):
        """⚠️ `color_for` rend un NOM sémantique (« red », « green »…), pas un
        hexadécimal : posé dans `--c`, « red » rendrait le rouge PUR du
        navigateur au lieu de la prune de l'application.

        Se vérifie rouge en remettant `style.setProperty('--c', r.couleur)`.
        """
        js = _sans_commentaires_js(_lire(GABARIT))
        i = js.index("function poserRoles(")
        corps = js[i:js.index("function jauge(")]
        assert "wp-role--" in corps, corps
        assert "--c" not in corps, (
            "la couleur part dans une variable CSS : un nom sémantique y "
            "rendrait la couleur brute du navigateur")

    def test_les_quatre_verdicts_sont_peints(self):
        """⚠️ Les jetons `--cv-*` vivent dans `competences.css`, qui n'est
        chargé que sur SA page : cette fenêtre s'affiche partout."""
        css = _sans_commentaires_css(_lire(FEUILLE))
        for couleur in ("green", "orange", "red", "grey"):
            assert ".wp-role--%s" % couleur in css, couleur
        assert "--cv-" not in css, (
            "la feuille lit un jeton de `competences.css`, qui n'est pas "
            "chargé sur les autres pages")

    def test_NULL_et_ZERO_ne_se_ressemblent_pas(self):
        """⚠️ Un rôle au niveau 0 a une jauge VIDE — c'est exactement ce que 0
        veut dire — et un rôle SANS verdict une jauge HACHURÉE. Mesurées sur
        capture, les deux premières versions se ressemblaient trait pour
        trait."""
        css = _sans_commentaires_css(_lire(FEUILLE))
        i = css.index(".wp-jauge.est-flou .wp-pas")
        corps = css[i:css.index("}", i)]
        assert "repeating-linear-gradient" in corps, corps
        js = _sans_commentaires_js(_lire(GABARIT))
        j = js.index("function jauge(")
        assert "est-flou" in js[j:js.index("function metaRole")], (
            "la jauge ne distingue pas NULL d'un zéro")


class TestLaStructureDeLaFenetre:
    """Deux colonnes, et l'ordre du DOM qui va avec."""

    def test_toujours_DEUX_colonnes(self):
        """⚠️ « une section de plus va dans une colonne existante — une
        troisième colonne ne tiendrait pas la largeur »."""
        g = _lire(GABARIT)
        assert g.count('class="wp-col') == 2, (
            "une troisième colonne est apparue dans la fenêtre")

    def test_l_actionnable_est_a_GAUCHE(self):
        """Propositions, attentes et rendez-vous : ce qui appelle un geste.

        ⚠️ Les rendez-vous y sont passés le 22/12 : mesuré chez un
        collaborateur sans proposition ni attente, la colonne gauche faisait
        362 px et la droite 771. Et c'est plus juste — un rendez-vous EST une
        attente, simplement datée.
        """
        g = _lire(GABARIT)
        debut = g.index('class="wp-col wp-col--actu"')
        fin = g.index('class="wp-col wp-col--vous"')
        gauche = g[debut:fin]
        for marqueur in ("wp-bloc--props", "welcome.waiting", "welcome.cal"):
            assert marqueur in gauche, (
                "%s n'est pas dans la colonne de gauche" % marqueur)
        # Et dans cet ordre : ce qui attend une réponse d'abord.
        assert (gauche.index("wp-bloc--props") < gauche.index("welcome.waiting")
                < gauche.index("welcome.cal") < gauche.index("welcome.news")), gauche[:80]

    def test_les_nouveautes_restent_AVANT_les_portes(self):
        """⚠️ C'est leur changement qui FAIT apparaître la fenêtre, et c'est
        l'ordre que retrouvent un lecteur d'écran, le clavier et le repli en
        colonne unique."""
        g = _lire(GABARIT)
        assert g.index("welcome.news") < g.index("welcome.doors")

    def test_le_bonjour_reste(self):
        """« on garde le bounjour » (22/12)."""
        g = _lire(GABARIT)
        assert "welcome.hello" in g and 'id="wp-title"' in g

    def test_le_voile_nait_DISPLAY_NONE(self):
        """⚠️ La contrainte que la refonte ne doit pas casser : les deux
        pop-ups suivantes lisent ce `display` pour savoir si leur tour est
        venu."""
        css = _sans_commentaires_css(_lire(FEUILLE))
        i = css.index("#welcome-popup-overlay {")
        assert "display: none;" in css[i:css.index("}", i)]

    def test_les_hidden_sont_declares(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR : toute classe d'auteur qui
        pose un `display` l'emporte. Treizième fois que ce piège se présente.

        Se vérifie rouge en retirant le bloc des `[hidden]`.
        """
        css = _sans_commentaires_css(_lire(FEUILLE))
        for classe in (".wp-mini-cta", ".wp-vide", ".wp-compte"):
            assert "%s[hidden]" % classe in css, classe

    def test_pas_de_vh_dans_la_carte(self):
        """⚠️ Les unités de fenêtre passent elles aussi par le `zoom` du body :
        `calc(100vh - 48px)` bornait la carte à 76 % de la hauteur réelle."""
        css = _sans_commentaires_css(_lire(FEUILLE))
        i = css.index("#welcome-popup-card {")
        assert "vh" not in css[i:css.index("}", i)]


class TestLaPeauForet:
    """La nouvelle DA : palette FORÊT, contours d'encre, ombres dures."""

    def test_plus_aucun_violet(self):
        """La fenêtre était indigo→violet : elle prend la palette de la page
        Carte depuis le 22/12."""
        css = _sans_commentaires_css(_lire(FEUILLE))
        violets = re.findall(
            r"#(?:6d28d9|7c3aed|8b5cf6|a78bfa|c4b5fd|ddd6fe|ede9fe|f5f3ff"
            r"|4c1d95|5b21b6|4338ca|2e1065|4f46e5|6366f1)", css, flags=re.I)
        assert not violets, "violets restants : %s" % sorted(set(violets))

    def test_l_ombre_est_DURE(self):
        """⚠️ `Npx Npx 0 0`, jamais de flou : c'est la signature pop."""
        css = _sans_commentaires_css(_lire(FEUILLE))
        i = css.rindex("#welcome-popup-card {")
        corps = css[i:css.index("}", i)]
        assert "0 0 0 2.5px #0f2a1d" in corps, corps
        assert re.search(r"\d+px \d+px 0 0 ", corps), corps

    def test_l_ambre_des_propositions_ne_bouge_PAS(self):
        """⚠️ C'est la couleur de la GOUVERNANCE dans toute l'application, pas
        un habillage. Une peau de page ne repeint pas un signal."""
        css = _sans_commentaires_css(_lire(FEUILLE))
        assert "#92400e" in css or "#b45309" in css, (
            "l'ambre des propositions a été repeint")


class TestLesCinqDetailsDu22Decembre:
    """Le bouton dans l'angle, la cellule, le bouton d'accueil, la mini map."""

    def test_le_dock_est_DANS_L_ANGLE(self):
        """« le bouton + n'est pas assez a gauche dans l'angle » — les deux
        gestes de l'écran sont à 14 px, le dock s'y aligne."""
        css = _sans_commentaires_css(_lire(CARTO_CSS))
        i = css.rindex(".carto-scene .cs-actions {")
        corps = css[i:css.index("}", i)]
        assert "left: 14px" in corps and "bottom: 14px" in corps, corps

    def test_le_bouton_ne_se_CENTRE_pas_dans_la_colonne(self):
        """⚠️⚠️ `.cs-plier` porte `align-self: center` depuis l'ancienne barre
        HORIZONTALE, où centrer voulait dire VERTICALEMENT. En colonne, la même
        déclaration centre HORIZONTALEMENT : mesuré, le bouton se posait à
        83 px du bord au lieu de 14.

        Se vérifie rouge en retirant la règle.
        """
        css = _sans_commentaires_css(_lire(CARTO_CSS))
        i = css.index(".carto-scene .cs-actions > .cs-plier")
        bloc = css[i:i + 400]
        assert "align-self: flex-start" in bloc, bloc

    def test_la_cellule_est_SOMBRE_sur_la_page_Carte(self):
        """« change le fond blanc stp cela ne vas pas avec le fond de page déjà
        blanc » — elle prend le vert-nuit de la colonne."""
        css = _sans_commentaires_css(_lire(CARTO_CSS))
        i = css.index("body.a-carto-scene .nav-moi {")
        corps = css[i:css.index("}", i)]
        assert "rgba(9, 24, 17" in corps, corps
        # ⚠️ On vise la DÉCLARATION, pas la valeur : « #fff » est la
        # sous-chaîne de « #ffffff », qui est désormais l'ENCRE du texte.
        assert "background: #fff" not in corps, (
            "la cellule est encore peinte en blanc : %s" % corps)

    def test_l_encre_de_la_cellule_SUIT_son_fond(self):
        """⚠️ Changer un fond, c'est changer son encre — dans les deux sens.
        Elle était blanche sur verre sombre, noire sur blanc : elle redevient
        blanche."""
        css = _sans_commentaires_css(_lire(CARTO_CSS))
        i = css.index("body.a-carto-scene .nav-moi-nom,")
        corps = css[i:css.index("}", i)]
        assert "#ffffff" in corps, corps

    def test_la_regle_de_la_cellule_vit_dans_CARTOGRAPHY(self):
        """⚠️ `cartography.css` est chargé APRÈS `cardnav.css` : à spécificité
        égale, c'est lui qui gagne. Une règle posée dans l'autre ne
        s'appliquerait pas — et on la lirait en croyant qu'elle décide."""
        nav = _sans_commentaires_css(_lire(NAV_CSS))
        assert "body.a-carto-scene .nav-moi {" not in nav, (
            "`cardnav.css` repose le fond de la cellule : il perd de toute "
            "façon contre `cartography.css`")

    def test_le_bouton_d_accueil_n_a_PLUS_DE_CERCLE(self):
        """« enlève le cercle transparent au tour, garde juste la loupe »."""
        css = _sans_commentaires_css(_lire(NAV_CSS))
        i = css.index(".nav-bienvenue {")
        corps = css[i:css.index("}", i)]
        assert "border: 0;" in corps, corps

    def test_la_pastille_est_ROUGE(self):
        """« le orange pour le bouton qui affiche la popup c'est pas beau, met
        autre chose (rouge par exemple) »."""
        css = _sans_commentaires_css(_lire(NAV_CSS))
        i = css.index(".nav-bienvenue-n {")
        corps = css[i:css.index("}", i)]
        assert "#ef4444" in corps, corps
        assert "#f59e0b" not in corps, "l'ambre est encore là : %s" % corps

    def test_la_mini_map_prend_le_vocabulaire_POP(self):
        """« le bleu est bien mais dcp visuellement elle colle a l'ancienne DA »
        — l'en-tête était cyan, le PANNEAU gardait son contour gris de 1 px et
        son ombre FLOUE."""
        v = _lire(VIEWER)
        i = v.rindex("#carto-minimap {")
        corps = v[i:v.index("}", i)]
        assert "2.5px solid #0f2a1d" in corps, corps
        assert re.search(r"box-shadow:\s*\d+px \d+px 0 0 ", corps), corps

    def test_la_regle_de_la_mini_map_ne_touche_PAS_la_feuille_partagee(self):
        """⚠️ `optiqcarto/style.css` est PARTAGÉE avec l'éditeur et recopiée
        dans le dépôt OptiqCarto : l'override vit dans la feuille en ligne du
        viewer, lue après et à spécificité égale."""
        partagee = _lire(os.path.join(RACINE, "static", "optiqcarto", "style.css"))
        i = partagee.index("#carto-minimap {")
        corps = partagee[i:partagee.index("}", i)]
        assert "2.5px" not in corps, (
            "la feuille partagée avec l'éditeur a été repeinte : %s" % corps)
