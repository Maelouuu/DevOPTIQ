# -*- coding: utf-8 -*-
"""Scripts lancés en autonome (`python Code/scripts/extract_visio.py`).

Le bloc `if __name__ == "__main__":` d'extract_visio n'était jamais exécuté
par la suite. On le lance pour de vrai via `runpy`, dans un répertoire de
travail JETABLE (`tmp_path`) : le script résout `Code/instance/optiq.db` et
`Code/example.vsdx` relativement au répertoire courant, donc rien ne touche
le dépôt ni la base partagée de la suite.
"""
import os
import runpy

import pytest

RACINE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# L'ORDRE EST LA DÉCISION : la source d'abord.
# Un `.pyc` posé À CÔTÉ d'une source serait périmé — et `python` écrit de toute
# façon dans `__pycache__`, jamais à côté. Seul `compileall -b` emploie ce
# layout, c'est-à-dire l'image, où la source n'existe plus.
FORMES = ("extract_visio.py", "extract_visio.pyc")


def resoudre(racine):
    """Le script à lancer : sa SOURCE, ou le BYTECODE qui l'a remplacée.

    ⚠️⚠️ L'arbre d'image ne porte AUCUN `.py` sous `Code/` (Dockerfile :
    `compileall -b`, puis suppression des sources). Ces cinq cas y tombaient
    donc sur un FileNotFoundError — cinq rouges à CHAQUE exécution de la suite
    sur l'instance, et un contrôle qui rougit toujours n'est plus lu.
    ⚠️⚠️ Mais ils n'ont pas à SAUTER pour autant, et c'est ce qui compte :
    `compileall -b` écrit le `.pyc` À CÔTÉ de la source (layout legacy), et
    `runpy.run_path` sait lancer un bytecode comme `__main__`. On exerce donc
    là-bas EXACTEMENT ce qui part dans l'image — un contrôle PLUS FORT que sur
    la source, pas un contrôle sauté.
    """
    for nom in FORMES:
        chemin = os.path.join(racine, "Code", "scripts", nom)
        if os.path.exists(chemin):
            return chemin
    return None


SCRIPT = resoudre(RACINE)

pytestmark = pytest.mark.vsdx_parsers

# ⚠️ Le filet, pour un arbre qui ne porterait NI l'une NI l'autre : ni l'image
# ni un poste de développement n'est dans ce cas, donc un saut ici est un
# SIGNAL et non un état normal — c'est `test_l_arbre_COURANT_resout_le_script`
# qui le dit, en rouge et une fois, au lieu de cinq piles d'exception.
sans_script = pytest.mark.skipif(
    SCRIPT is None,
    reason="ni extract_visio.py ni extract_visio.pyc sous Code/scripts/")


@pytest.fixture()
def cwd_jetable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


@sans_script
class TestExtractVisioAutonome:

    def test_main_sans_fichier_visio_signale_introuvable(self, cwd_jetable, capsys):
        runpy.run_path(SCRIPT, run_name="__main__")
        out = capsys.readouterr().out
        assert "Fichier Visio introuvable" in out
        assert os.path.join("Code", "example.vsdx") in out

    def test_main_cree_le_dossier_instance_dans_le_repertoire_courant(self, cwd_jetable):
        runpy.run_path(SCRIPT, run_name="__main__")
        assert (cwd_jetable / "Code" / "instance").is_dir()

    def test_main_n_ecrit_aucune_base_si_rien_n_est_importe(self, cwd_jetable):
        runpy.run_path(SCRIPT, run_name="__main__")
        assert not (cwd_jetable / "Code" / "instance" / "optiq.db").exists()

    def test_main_affiche_le_resume_meme_sans_import(self, cwd_jetable, capsys):
        runpy.run_path(SCRIPT, run_name="__main__")
        out = capsys.readouterr().out
        assert "Aucun lien créé" in out
        assert "CONFIRMATION" in out

    def test_import_en_module_n_execute_pas_le_bloc_main(self, cwd_jetable, capsys):
        runpy.run_path(SCRIPT, run_name="extract_visio_module")
        assert "introuvable" not in capsys.readouterr().out
        assert not (cwd_jetable / "Code").exists()


class TestLaResolutionSurvitALArbreDImage:
    """⚠️ Ces cas ne lisent PAS l'arbre réel : ils bâtissent les quatre formes
    d'arbre dans `tmp_path`. Ils tournent donc PARTOUT, y compris là où le
    script lui-même serait absent — c'est tout l'intérêt d'un cliquet posé sur
    la résolution plutôt que sur ce qu'elle trouve.
    """

    def _poser(self, racine, *noms):
        dossier = racine / "Code" / "scripts"
        dossier.mkdir(parents=True)
        for nom in noms:
            (dossier / nom).write_text("", encoding="utf-8")
        return dossier

    def test_la_SOURCE_est_preferee_quand_les_deux_sont_la(self, tmp_path):
        """Un arbre de développement où un `compileall -b` est passé : la
        source est la vérité, le bytecode d'à côté est peut-être périmé."""
        self._poser(tmp_path, "extract_visio.py", "extract_visio.pyc")
        assert resoudre(str(tmp_path)).endswith("extract_visio.py")

    def test_la_source_seule_suffit(self, tmp_path):
        self._poser(tmp_path, "extract_visio.py")
        assert resoudre(str(tmp_path)).endswith("extract_visio.py")

    def test_le_BYTECODE_prend_le_relais_dans_l_arbre_d_image(self, tmp_path):
        """Le cas qui vaut cette passe : pas de `.py`, un `.pyc` à côté."""
        self._poser(tmp_path, "extract_visio.pyc")
        resolu = resoudre(str(tmp_path))
        assert resolu is not None, (
            "l'arbre d'image ne porte que le bytecode : sans ce relais, les "
            "cinq cas d'à côté y tombent sur un FileNotFoundError")
        assert resolu.endswith("extract_visio.pyc")

    def test_aucune_des_deux_ne_LEVE_pas(self, tmp_path):
        """Rien ne lève au chargement du fichier de tests : c'est le saut qui
        tranche, pas une exception à la collecte."""
        self._poser(tmp_path)
        assert resoudre(str(tmp_path)) is None

    def test_l_arbre_COURANT_resout_le_script(self):
        """Garde-fou de VOLUME (la leçon de `test_176`) : si la résolution
        rendait None ici, les cinq cas d'à côté sauteraient en silence — et un
        contrôle qui saute ne garde rien de plus qu'un contrôle qui rougit.
        Ce rouge-ci est UNIQUE et il dit ce qui manque."""
        assert SCRIPT is not None, (
            "ni la source ni le bytecode d'extract_visio ne sont dans cet "
            "arbre (%s) : le script ne part donc nulle part" % RACINE)
