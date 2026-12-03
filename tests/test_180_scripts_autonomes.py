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

SCRIPT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Code", "scripts", "extract_visio.py"))

pytestmark = pytest.mark.vsdx_parsers


@pytest.fixture()
def cwd_jetable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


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
