# -*- coding: utf-8 -*-
"""Le mode « Via fichier DCP » (`propose_from_file.js`), EXÉCUTÉ dans un vrai
navigateur.

Le script n'avait jamais tourné dans la suite : seules ses routes Flask
(`test_39`, `test_100`) étaient appelées. C'est pourtant lui qui choisit, à
chaque clic « Proposer… » de la fiche, entre l'IA et le fichier de référence,
ouvre la fenêtre de dépôt, envoie le fichier, lit les cases cochées et écrit
en base.

Le banc est celui de `test_205` (chaque requête de Chromium servie par un
client Flask de test dédié). Ici RIEN n'est simulé côté propositions : le
fichier Excel est réellement déposé, analysé et utilisé par les routes —
seules les pannes serveur sont injectées (`fiche.pannes`).

⚠️ Le fichier DCP est rangé PAR UTILISATEUR (`refcomp_u{uid}.xlsx`), et
l'utilisateur de test est partagé avec `test_39` : la fixture `sans_dcp`
met de côté le fichier existant, l'efface, et le restaure après le test.
"""
import io

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import ORIGINE, navigateur  # noqa: F401
from tests.test_205_fiche_activite_executee import (  # noqa: F401  (fixtures)
    _lignes, decor, fiche)

pytestmark = pytest.mark.propose_from_file

MODE_FICHIER = "localStorage.setItem('propose_mode', 'file')"


def _xlsx(lignes=None):
    """Un fichier DCP : colonnes ObjectID, JobId, JobText, GrpName, CompName."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["ObjectID", "JobId", "JobText", "GrpName", "CompName"])
    for i, (poste, groupe, comp) in enumerate(lignes or [
        ("Technicien T205", "Technical Skills", "Lecture de plans"),
        ("Technicien T205", "Technical Skills", "Soudure TIG"),
        ("Technicien T205", "Technical Skills", "Métrologie"),
        ("Technicien T205", "Functional Competencies", "Contrôle qualité"),
        ("Technicien T205", "Functional Competencies", "Planification d'atelier"),
        ("Technicien T205", "Behavioural Competencies", "Écoute active"),
        ("Technicien T205", "Leadership Competencies", "<b>Esprit</b> d'équipe"),
    ]):
        ws.append([i, 100 + i, poste, groupe, comp])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _delai_court(request):
    """Un échec doit tomber en quelques secondes, pas après 30 s par attente."""
    if "fiche" in request.fixturenames:
        request.getfixturevalue("fiche").page.set_default_timeout(8000)


@pytest.fixture
def sans_dcp(app, ids):
    """Aucun fichier DCP pour l'utilisateur de test pendant le test."""
    from Code.models.models import FileBlob
    nom = f"refcomp_u{ids['user_id']}.xlsx"
    with app.app_context():
        b = FileBlob.query.filter_by(filename=nom).first()
        mis_de_cote = (b.data, b.mimetype) if b else None
        FileBlob.query.filter_by(filename=nom).delete()
        db.session.commit()
    yield nom
    with app.app_context():
        db.session.rollback()
        FileBlob.query.filter_by(filename=nom).delete()
        if mis_de_cote:
            db.session.add(FileBlob(filename=nom, data=mis_de_cote[0],
                                    mimetype=mis_de_cote[1]))
        db.session.commit()


@pytest.fixture
def avec_dcp(app, sans_dcp):
    """Le fichier DCP de référence, déposé directement en base."""
    from Code.models.models import FileBlob
    with app.app_context():
        db.session.add(FileBlob(filename=sans_dcp, data=_xlsx(),
                                mimetype="application/octet-stream"))
        db.session.commit()
    return sans_dcp


def _blob(app, nom):
    from Code.models.models import FileBlob
    with app.app_context():
        db.session.expire_all()
        b = FileBlob.query.filter_by(filename=nom).first()
        return b.data if b else None


def _hsc(app, aid):
    from Code.models.models import Softskill
    with app.app_context():
        db.session.expire_all()
        return sorted((s.habilete, s.niveau) for s in
                      Softskill.query.filter_by(activity_id=aid))


def _visible(p, sel):
    return p.evaluate(
        "s => { const e = document.querySelector(s);"
        " return !!e && getComputedStyle(e).display !== 'none'; }", sel)


def _fermer_alerte(p):
    p.click(".oq-alert-btn")


def _ouvrir_en_mode_fichier(fiche, onglet):
    fiche.page.add_init_script(MODE_FICHIER)
    return fiche.ouvrir(onglet)


def _deposer(p, contenu=None, nom="referentiel.xlsx"):
    p.set_input_files("#rfFileInput", files=[{
        "name": nom,
        "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "buffer": contenu if contenu is not None else _xlsx()}])


def _ouvrir_parametres(fiche, mode=None):
    p = fiche.page
    if mode:
        p.add_init_script("localStorage.setItem('propose_mode', '%s')" % mode)
    p.goto(ORIGINE + "/parametres/")
    p.add_style_tag(content="#welcome-popup-overlay{display:none!important}")
    return p


# ═══════════════════════════════════════════════════════════════════════════
#  MODE STANDARD / FICHIER — les boutons de la fiche
# ═══════════════════════════════════════════════════════════════════════════

class TestModeDesBoutons:

    def test_par_defaut_les_boutons_proposer_sont_en_mode_ia(self, fiche):
        p = fiche.ouvrir("skills")
        classes = p.evaluate("() => [...document.querySelectorAll("
                             "'[data-propose-type]')].map(b => b.className)")
        assert classes and all("btn-modal-primary-propose" in c for c in classes)
        assert not any("btn-propose-from-file" in c for c in classes)
        assert fiche.erreurs == []

    def test_en_mode_fichier_les_boutons_changent_de_style_et_d_icone(self, fiche):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        etat = p.evaluate("() => [...document.querySelectorAll('[data-propose-type]')]"
                          ".map(b => [b.className, b.querySelector('i').className])")
        assert etat
        for classe, icone in etat:
            assert "btn-propose-from-file" in classe
            assert "btn-modal-primary-propose" not in classe
            assert icone == "fa-solid fa-file-lines"

    def test_set_dcp_mode_retour_au_standard_remet_l_icone_ia(self, fiche):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.evaluate("setDcpMode('standard')")
        assert p.evaluate("localStorage.getItem('propose_mode')") == "standard"
        icones = p.evaluate("() => [...document.querySelectorAll("
                            "'[data-propose-type] i')].map(i => i.className)")
        assert icones and set(icones) == {"fa-solid fa-sparkles"}

    def test_en_mode_ia_le_bouton_aptitudes_ouvre_l_assistant_ia(self, fiche):
        p = fiche.ouvrir("skills")
        assert p.evaluate("getDcpMode()") == "standard"
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        fiche.attendre("() => !!document.getElementById('apt-modal-body')")
        assert p.locator("#proposeAptFileModalOverlay").count() == 0
        assert fiche.ecritures("/propose_from_file") == []

    def test_en_mode_fichier_un_type_inconnu_ne_fait_rien(self, fiche):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.evaluate("dispatchPropose('inconnu', 1)")
        assert fiche.ecritures("/propose_from_file") == []
        assert fiche.erreurs == []


# ═══════════════════════════════════════════════════════════════════════════
#  SANS FICHIER — l'avertissement ouvre la fenêtre de dépôt
# ═══════════════════════════════════════════════════════════════════════════

class TestSansFichier:

    def test_proposer_des_aptitudes_sans_fichier_avertit_et_ouvre_le_depot(self, fiche, sans_dcp):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        assert "Aucun fichier DCP chargé" in fiche.alerte()
        fiche.attendre("() => document.getElementById('refFileModalOverlay')"
                       ".style.display === 'flex'")
        assert p.is_disabled("#rfUploadBtn")
        assert not _visible(p, "#rfCurrentFile")

    def test_proposer_des_hsc_sans_fichier_avertit_aussi(self, fiche, sans_dcp):
        p = _ouvrir_en_mode_fichier(fiche, "softskills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='hsc']")
        assert "Aucun fichier DCP chargé" in fiche.alerte()
        assert fiche.ecritures("/softskills/add") == []

    def test_proposer_des_savoir_faire_sans_fichier_avertit_aussi(self, fiche, sans_dcp):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='sf']")
        assert "Aucun fichier DCP chargé" in fiche.alerte()
        fiche.attendre("() => !!document.getElementById('refFileModalOverlay')")

    def test_deposer_le_fichier_puis_proposer_va_au_bout(self, app, fiche, sans_dcp):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        fiche.alerte()
        _fermer_alerte(p)
        _deposer(p)
        assert not p.is_disabled("#rfUploadBtn")
        assert "referentiel.xlsx" in p.inner_text("#rfSelectedFile")
        p.click("#rfUploadBtn")
        fiche.attendre("() => document.getElementById('rfFeedback')"
                       ".textContent.includes('Fichier enregistré')")
        assert _blob(app, sans_dcp) is not None
        fiche.attendre("() => document.getElementById('refFileModalOverlay')"
                       ".style.display === 'none'")
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        fiche.attendre("() => { const o = document.getElementById("
                       "'proposeAptFileModalOverlay'); return o && o.style.display === 'flex'; }")
        assert p.locator("#proposeAptFileModal input[type=checkbox]").count() == 2


# ═══════════════════════════════════════════════════════════════════════════
#  LA FENÊTRE DE DÉPÔT
# ═══════════════════════════════════════════════════════════════════════════

class TestFenetreDeDepot:

    def test_le_depot_annonce_les_compteurs_du_fichier(self, app, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        _deposer(p)
        p.click("#rfUploadBtn")
        fiche.attendre("() => document.getElementById('rfFeedback')"
                       ".textContent.includes('Fichier enregistré')")
        texte = p.inner_text("#rfFeedback")
        assert "5 compétences techniques" in texte
        assert "2 comportementales" in texte
        assert _visible(p, "#rfCurrentFile")
        assert p.inner_text("#rfCurrentDetail") == "5 compétences techniques, 2 comportementales"
        assert _blob(app, sans_dcp) is not None

    def test_le_fichier_deja_charge_est_annonce_a_l_ouverture(self, fiche, avec_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        fiche.attendre("() => getComputedStyle(document.getElementById('rfCurrentFile'))"
                       ".display === 'flex'")
        assert p.inner_text("#rfCurrentDetail") == "5 compétences techniques, 2 comportementales"

    def test_fermer_et_annuler_masquent_la_fenetre(self, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        for bouton in ("#rfCloseBtn", "#rfCancelBtn"):
            p.evaluate("openRefFileModal()")
            assert _visible(p, "#refFileModalOverlay")
            p.click(bouton)
            assert not _visible(p, "#refFileModalOverlay")

    def test_cliquer_hors_de_la_fenetre_la_ferme(self, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        p.mouse.click(5, 5)
        assert not _visible(p, "#refFileModalOverlay")

    def test_rouvrir_ne_cree_pas_une_seconde_fenetre(self, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal(); openRefFileModal();")
        assert p.locator("#refFileModalOverlay").count() == 1
        assert p.locator("#rfFileInput").count() == 1

    def test_le_nom_du_fichier_est_affiche_comme_du_texte(self, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        _deposer(p, nom="<img src=x onerror=window.__pirate=1>.xlsx")
        assert p.locator("#rfSelectedFile img").count() == 0
        assert "<img" in p.inner_text("#rfSelectedFile")
        assert p.evaluate("window.__pirate") is None

    def test_deposer_un_fichier_non_excel_par_glisser_est_refuse(self, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        p.evaluate("""() => {
            const dt = new DataTransfer();
            dt.items.add(new File(['x'], 'notes.txt', {type: 'text/plain'}));
            const z = document.getElementById('rfDropZone');
            z.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
        }""")
        assert "Format non supporté" in p.inner_text("#rfFeedback")
        assert p.is_disabled("#rfUploadBtn")

    def test_deposer_un_xlsx_par_glisser_l_accepte(self, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        p.evaluate("""() => {
            const dt = new DataTransfer();
            dt.items.add(new File(['x'], 'ref.xlsx'));
            const z = document.getElementById('rfDropZone');
            z.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true}));
            z.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
        }""")
        assert not p.is_disabled("#rfUploadBtn")
        assert "ref.xlsx" in p.inner_text("#rfSelectedFile")

    def test_le_survol_glisse_colore_puis_restaure_la_zone(self, fiche, sans_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        fonds = p.evaluate("""() => {
            const z = document.getElementById('rfDropZone');
            z.dispatchEvent(new DragEvent('dragover', {bubbles: true, cancelable: true}));
            const pendant = z.style.background;
            z.dispatchEvent(new DragEvent('dragleave', {bubbles: true}));
            return [pendant, z.style.background];
        }""")
        assert fonds[0] != fonds[1]
        assert fonds[1] in ("#faf5ff", "rgb(250, 245, 255)")

    def test_un_depot_refuse_par_le_serveur_affiche_l_erreur_et_rearme(self, fiche, sans_dcp):
        fiche.pannes[("POST", "/propose_from_file/upload")] = (
            400, {"error": "Aucun fichier fourni"})
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        _deposer(p)
        p.click("#rfUploadBtn")
        fiche.attendre("() => document.getElementById('rfFeedback')"
                       ".textContent.includes('Aucun fichier fourni')")
        assert not p.is_disabled("#rfUploadBtn")
        assert "Enregistrer" in p.inner_text("#rfUploadBtn")

    def test_un_depot_sans_message_d_erreur_dit_erreur_inconnue(self, fiche, sans_dcp):
        fiche.pannes[("POST", "/propose_from_file/upload")] = (500, {})
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        _deposer(p)
        p.click("#rfUploadBtn")
        fiche.attendre("() => document.getElementById('rfFeedback')"
                       ".textContent.includes('Erreur inconnue')")

    def test_supprimer_le_fichier_l_efface_en_base(self, app, fiche, avec_dcp):
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        fiche.attendre("() => getComputedStyle(document.getElementById('rfCurrentFile'))"
                       ".display === 'flex'")
        p.click("#rfDeleteBtn")
        fiche.attendre("() => document.getElementById('rfFeedback')"
                       ".textContent.includes('Fichier supprimé')")
        assert fiche.dialogues == ["Supprimer le fichier DCP chargé ?"]
        assert _blob(app, avec_dcp) is None
        assert not _visible(p, "#rfCurrentFile")

    def test_supprimer_refuse_au_confirm_garde_le_fichier(self, app, fiche, avec_dcp):
        fiche.reponse_confirm = False
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        fiche.attendre("() => getComputedStyle(document.getElementById('rfCurrentFile'))"
                       ".display === 'flex'")
        p.click("#rfDeleteBtn")
        assert fiche.ecritures("/propose_from_file/delete") == []
        assert _blob(app, avec_dcp) is not None

    def test_suppression_refusee_par_le_serveur_ne_pretend_pas_avoir_supprime(
            self, app, fiche, avec_dcp):
        fiche.pannes[("DELETE", "/propose_from_file/delete")] = (403, {"error": "Non autorisé"})
        p = fiche.ouvrir(None)
        p.evaluate("openRefFileModal()")
        fiche.attendre("() => getComputedStyle(document.getElementById('rfCurrentFile'))"
                       ".display === 'flex'")
        p.click("#rfDeleteBtn")
        fiche.attendre("() => !document.getElementById('rfDeleteBtn').disabled")
        assert "Fichier supprimé" not in p.inner_text("#rfFeedback")
        assert "Non autorisé" in p.inner_text("#rfFeedback")
        assert _visible(p, "#rfCurrentFile")
        assert _blob(app, avec_dcp) is not None


    def test_suppression_reseau_coupe_annonce_l_echec(self, app, fiche, avec_dcp):
        p = fiche.ouvrir(None)
        p.route(ORIGINE + "/propose_from_file/delete", lambda r: r.abort())
        p.evaluate("openRefFileModal()")
        fiche.attendre("() => getComputedStyle(document.getElementById('rfCurrentFile'))"
                       ".display === 'flex'")
        p.click("#rfDeleteBtn")
        fiche.attendre("() => document.getElementById('rfFeedback').textContent.trim() !== ''")
        assert "Fichier supprimé" not in p.inner_text("#rfFeedback")
        assert p.inner_text("#rfDeleteBtn").strip() == "Supprimer"
        assert _blob(app, avec_dcp) is not None

# ═══════════════════════════════════════════════════════════════════════════
#  PROPOSER DES APTITUDES DEPUIS LE FICHIER
# ═══════════════════════════════════════════════════════════════════════════

class TestAptitudesDepuisLeFichier:

    def _ouvrir(self, fiche):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        fiche.attendre("() => { const o = document.getElementById("
                       "'proposeAptFileModalOverlay'); return o && o.style.display === 'flex'; }")
        return p

    def test_les_propositions_viennent_du_groupe_functional(self, fiche, decor, avec_dcp):
        p = self._ouvrir(fiche)
        libelles = p.evaluate("() => [...document.querySelectorAll("
                              "'#proposeAptFileModal input[type=checkbox]')].map(c => c.dataset.desc)")
        assert sorted(libelles) == ["Contrôle qualité", "Planification d'atelier"]
        envoi = fiche.ecritures("/propose_from_file/propose_aptitudes")[0][2]
        assert envoi == {"activity_id": str(decor["aid"])}

    def test_enregistrer_ecrit_les_aptitudes_cochees_a_l_identique(self, app, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#aptFValidateBtn")
        fiche.attendre("() => document.getElementById('proposeAptFileModalOverlay')"
                       ".style.display === 'none'")
        from Code.models.models import Aptitude
        assert _lignes(app, Aptitude, fiche.aid) == sorted(
            ["Contrôle qualité", "Planification d'atelier", "Précision du geste"])

    def test_decocher_une_aptitude_ne_l_ecrit_pas(self, app, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.uncheck("#proposeAptFileModal input[data-desc='Contrôle qualité']")
        p.click("#aptFValidateBtn")
        fiche.attendre("() => document.getElementById('proposeAptFileModalOverlay')"
                       ".style.display === 'none'")
        from Code.models.models import Aptitude
        assert "Contrôle qualité" not in _lignes(app, Aptitude, fiche.aid)
        assert "Planification d'atelier" in _lignes(app, Aptitude, fiche.aid)

    def test_tout_decocher_alerte_sans_ecrire(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        for cb in p.locator("#proposeAptFileModal input[type=checkbox]").all():
            cb.uncheck()
        p.click("#aptFValidateBtn")
        assert fiche.alerte() == "Aucun élément sélectionné."
        assert fiche.ecritures("/aptitudes/add") == []

    def test_la_liste_de_la_fiche_affiche_les_nouvelles_aptitudes(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#aptFValidateBtn")
        fiche.attendre("() => document.getElementById('content-%d')"
                       ".textContent.includes('Planification d\\'atelier')" % fiche.aid)
        assert fiche.erreurs == []

    def test_annuler_ferme_sans_ecrire(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#aptFCancelBtn")
        assert not _visible(p, "#proposeAptFileModalOverlay")
        assert fiche.ecritures("/aptitudes/add") == []

    def test_aucune_proposition_affiche_le_message_vide(self, fiche, avec_dcp):
        fiche.pannes[("POST", "/propose_from_file/propose_aptitudes")] = (
            200, {"proposals": []})
        p = self._ouvrir(fiche)
        assert "Aucune proposition disponible" in p.inner_text("#proposeAptFileModal")

    def test_le_html_d_une_proposition_reste_du_texte(self, fiche, avec_dcp):
        fiche.pannes[("POST", "/propose_from_file/propose_aptitudes")] = (
            200, {"proposals": ["<img src=x onerror=window.__pirate=1>"]})
        p = self._ouvrir(fiche)
        assert p.locator("#proposeAptFileModal img").count() == 0
        assert p.evaluate("window.__pirate") is None

    def test_une_erreur_metier_est_annoncee(self, fiche, avec_dcp):
        fiche.pannes[("POST", "/propose_from_file/propose_aptitudes")] = (
            403, {"error": "Non autorisé"})
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        assert fiche.alerte() == "Erreur : Non autorisé"

    def test_une_reponse_illisible_est_annoncee(self, fiche, avec_dcp):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.route(ORIGINE + "/propose_from_file/propose_aptitudes",
                lambda r: r.fulfill(status=502, body="<html>Bad gateway</html>"))
        p.click(f"#content-{fiche.aid} button[data-propose-type='aptitudes']")
        assert "Impossible d'obtenir les propositions" in fiche.alerte()

    def test_un_enregistrement_refuse_ne_ferme_pas_la_fenetre_en_silence(self, app, fiche, avec_dcp):
        fiche.pannes[("POST", "/aptitudes/add")] = (403, {"error": "Lecture seule"})
        p = self._ouvrir(fiche)
        p.click("#aptFValidateBtn")
        assert "Erreur lors de l'enregistrement" in fiche.alerte()
        assert _visible(p, "#proposeAptFileModalOverlay")


# ═══════════════════════════════════════════════════════════════════════════
#  PROPOSER DES HSC DEPUIS LE FICHIER
# ═══════════════════════════════════════════════════════════════════════════

class TestHSCDepuisLeFichier:

    def _ouvrir(self, fiche):
        p = _ouvrir_en_mode_fichier(fiche, "softskills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='hsc']")
        fiche.attendre("() => { const o = document.getElementById("
                       "'proposeHscFileModalOverlay'); return o && o.style.display === 'flex'; }")
        return p

    def test_une_ligne_par_competence_comportementale_ou_leadership(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        noms = p.evaluate("() => [...document.querySelectorAll("
                          "'#hscFBody .col-habilete')].map(td => td.textContent)")
        assert sorted(noms) == ["<b>Esprit</b> d'équipe", "Écoute active"]
        assert p.locator("#hscFBody b").count() == 0

    def test_le_badge_porte_le_niveau_par_defaut(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        assert p.locator("#hscFBody .badge-niveau-2").count() == 2

    def test_enregistrer_ecrit_les_hsc_au_niveau_acquisition(self, app, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#hscFValidateBtn")
        fiche.attendre("() => document.getElementById('proposeHscFileModalOverlay')"
                       ".style.display === 'none'")
        assert _hsc(app, fiche.aid) == sorted([
            ("<b>Esprit</b> d'équipe", "2 (Acquisition)"),
            ("Coopération", "2 (Acquisition)"),
            ("Écoute active", "2 (Acquisition)"),
        ])

    def test_cliquer_une_ligne_la_decoche(self, app, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        ligne = p.locator("#hscFBody tr", has_text="Écoute active")
        ligne.locator(".col-justification").click()
        assert "unchecked" in ligne.get_attribute("class")
        p.click("#hscFValidateBtn")
        fiche.attendre("() => document.getElementById('proposeHscFileModalOverlay')"
                       ".style.display === 'none'")
        noms = [h[0] for h in _hsc(app, fiche.aid)]
        assert "Écoute active" not in noms and "<b>Esprit</b> d'équipe" in noms

    def test_recliquer_la_ligne_la_recoche(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        ligne = p.locator("#hscFBody tr", has_text="Écoute active")
        ligne.locator(".col-habilete").click()
        ligne.locator(".col-habilete").click()
        assert "unchecked" not in (ligne.get_attribute("class") or "")
        assert ligne.locator("input").is_checked()

    def test_cliquer_la_case_elle_meme_ne_la_bascule_qu_une_fois(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        case = p.locator("#hscFBody tr", has_text="Écoute active").locator("input")
        case.click()
        assert not case.is_checked()

    def test_tout_deselectionner_puis_enregistrer_alerte(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#hscFSelectAll")
        assert p.locator("#hscFBody tr.unchecked").count() == 2
        p.click("#hscFValidateBtn")
        assert fiche.alerte() == "Veuillez sélectionner au moins une HSC."
        assert fiche.ecritures("/softskills/add") == []

    def test_tout_reselectionner_recoche_toutes_les_lignes(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#hscFSelectAll")
        p.click("#hscFSelectAll")
        assert p.locator("#hscFBody tr.unchecked").count() == 0
        assert p.locator("#hscFBody input:checked").count() == 2

    def test_aucune_proposition_affiche_une_ligne_vide(self, fiche, avec_dcp):
        fiche.pannes[("POST", "/propose_from_file/propose_hsc")] = (
            200, {"proposals": []})
        p = self._ouvrir(fiche)
        assert p.inner_text("#hscFBody").strip() == "Aucune proposition"

    def test_la_liste_hsc_de_la_fiche_est_rafraichie(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#hscFValidateBtn")
        fiche.attendre("() => document.getElementById('softskills-list-%d')"
                       ".textContent.includes('Écoute active')" % fiche.aid)
        assert fiche.erreurs == []

    def test_fermer_par_la_croix_n_ecrit_rien(self, fiche, avec_dcp):
        p = self._ouvrir(fiche)
        p.click("#hscFCloseBtn")
        assert not _visible(p, "#proposeHscFileModalOverlay")
        assert fiche.ecritures("/softskills/add") == []

    def test_un_enregistrement_refuse_ne_ferme_pas_la_fenetre_en_silence(self, fiche, avec_dcp):
        fiche.pannes[("POST", "/softskills/add")] = (403, {"error": "Lecture seule"})
        p = self._ouvrir(fiche)
        p.click("#hscFValidateBtn")
        assert "Erreur lors de l'enregistrement" in fiche.alerte()
        assert _visible(p, "#proposeHscFileModalOverlay")


# ═══════════════════════════════════════════════════════════════════════════
#  PROPOSER DES SAVOIRS / SAVOIR-FAIRE DEPUIS LE FICHIER
# ═══════════════════════════════════════════════════════════════════════════

class TestSavoirFaireDepuisLeFichier:

    def test_les_propositions_ouvrent_la_fenetre_savoirs_savoir_faire(self, fiche, avec_dcp):
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='sf']")
        envoi = fiche.ecritures("/propose_from_file/propose_sf")
        fiche.attendre("() => document.body.textContent.includes('Soudure TIG')"
                       " && document.body.textContent.includes('Métrologie')")
        assert envoi and envoi[0][2] == {"activity_id": str(fiche.aid)}
        assert fiche.ecritures("/propose_savoir_faires") == []
        assert fiche.erreurs == []

    def test_une_erreur_metier_sur_les_savoir_faire_est_annoncee(self, fiche, avec_dcp):
        fiche.pannes[("POST", "/propose_from_file/propose_sf")] = (
            500, {"error": "fichier illisible"})
        p = _ouvrir_en_mode_fichier(fiche, "skills")
        p.click(f"#content-{fiche.aid} button[data-propose-type='sf']")
        assert fiche.alerte() == "Erreur : fichier illisible"

    def test_le_reseau_coupe_sur_les_hsc_est_annonce(self, fiche, avec_dcp):
        p = _ouvrir_en_mode_fichier(fiche, "softskills")
        p.route(ORIGINE + "/propose_from_file/propose_hsc", lambda r: r.abort())
        p.click(f"#content-{fiche.aid} button[data-propose-type='hsc']")
        assert "Impossible d'obtenir les propositions" in fiche.alerte()


# ═══════════════════════════════════════════════════════════════════════════
#  PAGE PARAMÈTRES — statut du fichier et bascule de mode
# ═══════════════════════════════════════════════════════════════════════════

class TestPageParametres:

    def test_sans_fichier_le_statut_dit_aucun_fichier(self, fiche, sans_dcp):
        p = _ouvrir_parametres(fiche)
        fiche.attendre("() => document.getElementById('ref-file-label-rh')"
                       ".classList.contains('no-file')")
        assert "Aucun fichier DCP" in p.inner_text("#ref-file-label-rh")
        assert fiche.erreurs == []

    def test_avec_fichier_le_statut_donne_les_compteurs(self, fiche, avec_dcp):
        p = _ouvrir_parametres(fiche)
        fiche.attendre("() => document.getElementById('ref-file-label-rh')"
                       ".classList.contains('has-file')")
        texte = p.inner_text("#ref-file-label-rh")
        assert "Fichier DCP chargé" in texte
        assert "5 compétences techniques" in texte and "2 comportementales" in texte

    def test_un_fichier_sans_groupe_connu_n_affiche_pas_de_compteur(self, app, fiche, sans_dcp):
        from Code.models.models import FileBlob
        with app.app_context():
            db.session.add(FileBlob(filename=sans_dcp, mimetype="x", data=_xlsx(
                [("Poste", "Autre groupe", "Divers")])))
            db.session.commit()
        p = _ouvrir_parametres(fiche)
        fiche.attendre("() => document.getElementById('ref-file-label-rh')"
                       ".classList.contains('has-file')")
        assert "—" not in p.inner_text("#ref-file-label-rh")

    def test_par_defaut_le_mode_standard_est_actif_et_decrit(self, fiche, sans_dcp):
        p = _ouvrir_parametres(fiche)
        assert "dcp-mode-active" in p.get_attribute("#btn-mode-standard", "class")
        assert "dcp-mode-active" not in p.get_attribute("#btn-mode-file", "class")
        assert "génère ses propositions librement" in p.inner_text("#dcp-mode-desc")

    def test_basculer_en_mode_fichier_est_retenu(self, fiche, sans_dcp):
        p = _ouvrir_parametres(fiche)
        p.click("#btn-mode-file")
        assert "dcp-mode-active" in p.get_attribute("#btn-mode-file", "class")
        assert "dcp-mode-active" not in p.get_attribute("#btn-mode-standard", "class")
        assert "sélectionne les meilleures correspondances" in p.inner_text("#dcp-mode-desc")
        p.reload()
        assert "dcp-mode-active" in p.get_attribute("#btn-mode-file", "class")

    def test_le_mode_choisi_dans_les_parametres_s_applique_a_la_fiche(self, fiche, sans_dcp):
        p = _ouvrir_parametres(fiche)
        p.click("#btn-mode-file")
        fiche.ouvrir("skills")
        assert "btn-propose-from-file" in p.get_attribute(
            f"#content-{fiche.aid} button[data-propose-type='aptitudes']", "class")

    def test_deposer_depuis_les_parametres_met_a_jour_le_statut(self, app, fiche, sans_dcp):
        p = _ouvrir_parametres(fiche)
        fiche.attendre("() => document.getElementById('ref-file-label-rh')"
                       ".classList.contains('no-file')")
        p.click("button[onclick='openRefFileModal()']")
        _deposer(p)
        p.click("#rfUploadBtn")
        fiche.attendre("() => document.getElementById('ref-file-label-rh')"
                       ".classList.contains('has-file')")
        assert _blob(app, sans_dcp) is not None

    def test_supprimer_depuis_les_parametres_remet_le_statut_a_vide(self, app, fiche, avec_dcp):
        p = _ouvrir_parametres(fiche)
        fiche.attendre("() => document.getElementById('ref-file-label-rh')"
                       ".classList.contains('has-file')")
        p.click("button[onclick='openRefFileModal()']")
        fiche.attendre("() => getComputedStyle(document.getElementById('rfCurrentFile'))"
                       ".display === 'flex'")
        p.click("#rfDeleteBtn")
        fiche.attendre("() => document.getElementById('ref-file-label-rh')"
                       ".classList.contains('no-file')")
        assert _blob(app, avec_dcp) is None


class TestIsolation:

    def test_le_fichier_de_l_utilisateur_est_restaure_apres_le_test(self, app, ids):
        """Garde-fou : `sans_dcp` ne doit jamais laisser de fichier fantôme
        d'un test à l'autre (test_39 attend son propre état)."""
        from Code.models.models import FileBlob
        nom = f"refcomp_u{ids['user_id']}.xlsx"
        with app.app_context():
            assert FileBlob.query.filter_by(filename=nom).count() <= 1
