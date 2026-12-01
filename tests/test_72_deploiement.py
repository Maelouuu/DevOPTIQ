# tests/test_72_deploiement.py
"""
Ce que le hub AFFICHE des déploiements doit être ce qui se PASSE vraiment.

Deux dérives ont coûté cher, et aucune n'était visible depuis l'application :

  * le hub annonçait « `devoptiq` ← push sur main » et un `deploy-beta.yml` qui
    n'a jamais existé ;
  * surtout, la branche officielle `nouveau-point` n'avait AUCUN workflow. Elle
    avançait, l'instance ne bougeait pas — `devoptiq` a servi le code de mai
    2026 pendant quatre mois sans que rien ne le signale.

On relit donc les fichiers `.github/workflows/*.yml` et on les confronte à
`hub/inventaire.py`. Et parce que deux workflows visaient le MÊME service depuis
deux branches, dont une figée avant OptiqCarto, on vérifie aussi qu'un service
n'a qu'un seul chemin de déploiement automatique.
"""
import io
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(RACINE, ".github", "workflows")
INVENTAIRE = os.path.join(RACINE, "hub", "inventaire.py")

# `.github/` et `hub/` sont exclus de l'image applicative (.dockerignore), qui
# est en outre bytecode-only : il n'y a rien à relire là-bas. Le contrôle garde
# tout son sens sur un poste de développement et en CI — les deux endroits où
# un workflow se rédige.
sans_source = pytest.mark.skipif(
    not os.path.isdir(WORKFLOWS) or not os.path.exists(INVENTAIRE),
    reason=".github/workflows ou hub/inventaire.py absent — contrôle de source")


def _lire(nom):
    with io.open(os.path.join(WORKFLOWS, nom), encoding="utf-8") as f:
        return f.read()


def _workflows():
    return [n for n in sorted(os.listdir(WORKFLOWS))
            if n.endswith((".yml", ".yaml"))]


# PyYAML n'est pas une dépendance du projet : s'en remettre à lui ferait sauter
# ce contrôle en CI comme sur le poste, et un test qui ne s'exécute jamais ne
# protège de rien. On lit donc le seul bloc qui nous intéresse — `on: push:
# branches:` — dans les deux écritures possibles (liste en ligne ou en tirets).
def _branches_de_push(nom):
    dans_on = dans_push = dans_branches = False
    branches = []
    for ligne in _lire(nom).splitlines():
        nue = ligne.strip()
        if not nue or nue.startswith("#"):
            continue
        creux = len(ligne) - len(ligne.lstrip())
        if creux == 0:
            dans_on = nue.startswith("on:")
            dans_push = dans_branches = False
            continue
        if not dans_on:
            continue
        if creux == 2:
            dans_push = nue.startswith("push:")
            dans_branches = False
            continue
        if not dans_push:
            continue
        if nue.startswith("branches:"):
            reste = nue[len("branches:"):].strip()
            if reste.startswith("["):
                branches += [b.strip().strip("\"'")
                             for b in reste.strip("[]").split(",") if b.strip()]
                dans_branches = False
            else:
                dans_branches = True          # liste en tirets, elle suit dessous
        elif dans_branches and nue.startswith("- "):
            branches.append(nue[2:].strip().strip("\"'"))
        elif not nue.startswith("- "):
            dans_branches = False
    return branches


def _services_deployes(nom):
    """Les services Cloud Run qu'un workflow déploie, lus dans ses commandes."""
    texte = _lire(nom)
    services = set()
    # La cible est presque toujours une variable — `${{ env.SERVICE }}` contient
    # des espaces, un simple \S+ n'en ramenait que « ${{ ».
    for cible in re.findall(r"gcloud run deploy\s+(\$\{\{[^}]*\}\}|\S+)", texte):
        ref = re.match(r"\$\{\{\s*env\.(\w+)\s*\}\}", cible)
        if ref:
            trouve = re.search(r"^\s+%s:\s*(\S+)" % ref.group(1), texte, re.M)
            if trouve:
                services.add(trouve.group(1))
        else:
            services.add(cible)
    return services


def _inventaire():
    """Lit les listes du hub sans importer Flask (le hub n'est pas dans le path)."""
    espace = {}
    with io.open(INVENTAIRE, encoding="utf-8") as f:
        exec(compile(f.read(), INVENTAIRE, "exec"), espace)
    return espace


@sans_source
class TestLaBrancheOfficielleSeDeploie:

    def test_nouveau_point_a_bien_un_workflow(self):
        """La dérive d'origine : une branche officielle que rien ne déploie."""
        porteurs = [n for n in _workflows() if "nouveau-point" in _branches_de_push(n)]
        assert porteurs, (
            "aucun workflow ne se déclenche sur `nouveau-point` : la version "
            "officielle interne avancerait sans que le service `devoptiq` bouge")

    def test_ce_workflow_vise_bien_le_service_devoptiq(self):
        for nom in _workflows():
            if "nouveau-point" in _branches_de_push(nom):
                assert "devoptiq" in _services_deployes(nom)

    def test_le_panel_de_tests_reste_a_staging(self):
        """`/testpanel` n'a aucune authentification : pas sur l'officielle."""
        for nom in _workflows():
            if "nouveau-point" not in _branches_de_push(nom):
                continue
            texte = _lire(nom)
            assert "--build-arg WITH_TESTS=1" not in texte
            assert "TESTPANEL_ENABLED=1" not in texte


@sans_source
class TestUnServiceUnChemin:

    def test_aucun_service_n_a_deux_deploiements_automatiques(self):
        """`deploy-production.yml` visait `devoptiq` depuis `prod-stable`, figée
        au 07/05/2026 : un push là-bas ramenait l'officielle avant OptiqCarto."""
        auto = {}
        for nom in _workflows():
            if not _branches_de_push(nom):
                continue
            for service in _services_deployes(nom):
                auto.setdefault(service, []).append(nom)
        doublons = {s: n for s, n in auto.items() if len(n) > 1}
        assert not doublons, "deux workflows déploient le même service : %s" % doublons


@sans_source
class TestLeHubDitLaVerite:

    def test_les_workflows_annonces_existent(self):
        inv = _inventaire()
        presents = set(_workflows())
        for entree in inv["WORKFLOWS"]:
            assert entree["fichier"] in presents, entree["fichier"]

    def test_chaque_service_annonce_son_vrai_workflow(self):
        inv = _inventaire()
        presents = set(_workflows())
        for entree in inv["SERVICES_RUN"]:
            fichier = entree["workflow"]
            if fichier.startswith("—"):          # déploiement manuel assumé
                continue
            assert fichier in presents, "%s : %s introuvable" % (entree["service"], fichier)
            assert entree["service"] in _services_deployes(fichier)

    def test_le_declencheur_annonce_est_le_vrai(self):
        """« push sur main » alors que le workflow écoutait `prod-stable`."""
        inv = _inventaire()
        for entree in inv["SERVICES_RUN"]:
            fichier = entree["workflow"]
            annonce = entree["declencheur"]
            if fichier.startswith("—") or not annonce.startswith("push sur "):
                continue
            branche = annonce[len("push sur "):].strip()
            reelles = _branches_de_push(fichier)
            assert branche in reelles, (
                "%s : le hub annonce « %s », le workflow écoute %s"
                % (fichier, annonce, reelles))


APP_PY = os.path.join(RACINE, "Code", "app.py")

sans_app = pytest.mark.skipif(
    not os.path.exists(APP_PY),
    reason="Code/app.py absent (arbre d'image bytecode-only)")


class TestLaSondeDeSanteEstJoignable:
    """⚠️ `/healthz` n'atteint JAMAIS l'application sur un `*.run.app`.

    Le frontend Google l'intercepte et sert sa propre 404. Mesuré sur le
    pilote : cette 404 n'a ni cookie de session Flask ni
    `x-cloud-trace-context`, alors qu'une route réellement inconnue de l'app en
    porte. Le hub et pulse ont déjà basculé sur `/health` pour cette raison.

    Conséquence tant que ce n'était pas fait : le test de fumée du déploiement
    pilote échouait à CHAQUE livraison — après un déploiement pourtant réussi.
    Un contrôle qui rougit toujours n'est plus un contrôle.
    """

    @sans_app
    def test_l_application_expose_aussi_health(self):
        source = io.open(APP_PY, encoding="utf-8").read()
        # La route de PRODUCTION, pas celles des modes test / installation :
        # on la reconnaît à ce qu'elle est déclarée juste avant la racine.
        assert '@app.route("/health")' in source, (
            "Code/app.py n'expose pas /health — le frontend Google avale "
            "/healthz, aucune sonde externe ne peut alors répondre")
        assert '@app.route("/healthz")' in source, (
            "/healthz reste nécessaire : la sonde de docker-compose et "
            "tools/test_install.sh l'appellent en local, sans frontend Google")

    @sans_source
    def test_rien_ne_sonde_healthz_depuis_le_DEHORS(self):
        """Le piège se rejouerait au prochain workflow écrit sur ce modèle.

        ⚠️ En LOCAL, `/healthz` est parfaitement joignable — rien ne s'interpose.
        La sonde de `distribution/docker-compose.yml` et `tools/test_install.sh`
        l'appellent sur `localhost` et doivent le garder. On ne signale donc que
        les appels vers une adresse EXTERNE.
        """
        dossiers = [WORKFLOWS, os.path.join(RACINE, "tools", "deploy")]
        fautifs = []
        for dossier in dossiers:
            if not os.path.isdir(dossier):
                continue
            for nom in sorted(os.listdir(dossier)):
                if not nom.endswith((".yml", ".yaml", ".sh")):
                    continue
                chemin = os.path.join(dossier, nom)
                for ligne in io.open(chemin, encoding="utf-8").read().splitlines():
                    if "curl" not in ligne or "/healthz" not in ligne:
                        continue
                    if "localhost" in ligne or "127.0.0.1" in ligne:
                        continue          # en local, rien ne s'interpose
                    fautifs.append("%s : %s" % (nom, ligne.strip()))
        assert not fautifs, (
            "sonde externe sur /healthz — le frontend Google rend sa propre 404 "
            "et le contrôle échoue toujours, même sur un service sain :\n  "
            + "\n  ".join(fautifs))


class TestLesDependancesSontEpinglees:
    """⚠️ Un nom nu dans `requirements.txt`, c'est « la dernière version le
    jour de la construction » — donc une image qui peut cesser de démarrer
    sans qu'aucun commit ne change.

    C'est arrivé le 2026-09-26 : le déploiement du 24/09 avait réussi, le
    suivant — un commit qui ne touchait QUE des fichiers de tests — n'a plus
    démarré. Entre les deux, `SQLAlchemy` était passé de 2.0.x à 2.1.1 sans
    être déclaré nulle part : il arrivait comme dépendance de
    `flask_sqlalchemy`, qui accepte `>=2.0.16`.

    ⚠️ Et cela ne se voit PAS en local : le venv de développement garde les
    versions du jour où il a été créé. La suite reste verte pendant que
    l'image part sur autre chose — c'est pourquoi ce contrôle lit le FICHIER,
    et pas l'environnement dans lequel il tourne.
    """

    CHEMIN = os.path.join(RACINE, "requirements.txt")

    def _lignes(self):
        src = io.open(self.CHEMIN, encoding="utf-8").read()
        return [l.strip() for l in src.splitlines()
                if l.strip() and not l.strip().startswith("#")]

    def test_chaque_dependance_porte_une_version_exacte(self):
        nus = [l for l in self._lignes() if "==" not in l]
        assert not nus, (
            "sans version exacte, l'image change toute seule :\n  "
            + "\n  ".join(nus))

    def test_sqlalchemy_est_declaree_explicitement(self):
        """Elle décide du dialecte SQL de toute l'application ; la laisser
        choisir par `flask_sqlalchemy` revient à ne pas la choisir."""
        noms = [l.split("==")[0].strip().lower() for l in self._lignes()]
        assert "sqlalchemy" in noms

    def test_le_fichier_est_bien_garni(self):
        """Garde-fou : si un jour le fichier change de forme et que l'analyse
        ne lit plus rien, les deux contrôles ci-dessus passeraient au vert en
        ne regardant RIEN."""
        assert len(self._lignes()) >= 15

    @pytest.mark.parametrize("service", ["hub", "pulse"])
    def test_les_services_separes_epinglent_AUSSI(self, service):
        """⚠️ La leçon ne valait que pour la racine, et les deux services
        séparés sont restés en fourchette — jusqu'à ce que ça morde.

        Le 2026-10-29, l'image du hub construite sur `SQLAlchemy>=2.0,<3` a
        pris **2.1.6**, dont le pilote par défaut de `postgresql://` est
        psycopg (v3) et non psycopg2 : toutes ses lectures de base sont
        mortes sur « No module named 'psycopg' », sans qu'un seul commit ne
        change le code. `pulse/` portait la même mine et serait tombé de la
        même façon à son déploiement suivant.

        ⚠️ Invisible en local : le venv de développement est resté en
        2.0.45. Ce contrôle lit donc le FICHIER, pas l'environnement.
        """
        chemin = os.path.join(RACINE, service, "requirements.txt")
        if not os.path.exists(chemin):
            pytest.skip("%s/ absent (arbre d'image)" % service)
        lignes = [l.strip() for l in
                  io.open(chemin, encoding="utf-8").read().splitlines()
                  if l.strip() and not l.strip().startswith("#")]
        assert lignes, "%s/requirements.txt vide ?" % service
        nus = [l for l in lignes if "==" not in l]
        assert not nus, (
            "%s/requirements.txt : sans version exacte, l'image change "
            "toute seule :\n  %s"
            % (service, "\n  ".join(nus)))


@sans_source
class TestLesCommandesDesWorkflowsNeSontPasCoupees:
    """⚠️ Une ligne qui commence par « # » APRÈS un antislash de continuation
    n'est PAS un commentaire : le shell la passe en ARGUMENTS à la commande.

    Posé par erreur le 28/10/2026 en branchant les identifiants d'e-mail :
    sept lignes d'explication glissées au milieu d'un `gcloud run deploy`
    seraient parties comme arguments, et le déploiement aurait échoué sur les
    DEUX instances à la fois. Le symptôme n'aurait rien dit de la cause.
    """

    def _workflows(self):
        return [os.path.join(WORKFLOWS, n) for n in _workflows()]

    def test_il_y_a_bien_des_workflows_a_lire(self):
        """Garde-fou de volume : si le chemin change, le contrôle ci-dessous
        passerait au vert en ne lisant plus RIEN."""
        assert len(self._workflows()) >= 3

    def test_aucun_commentaire_au_milieu_d_une_commande_continuee(self):
        fautes = []
        for chemin in self._workflows():
            lignes = io.open(chemin, encoding="utf-8").read().split("\n")
            for i in range(len(lignes) - 1):
                if not lignes[i].rstrip().endswith(chr(92)):
                    continue
                suivante = lignes[i + 1].strip()
                if suivante.startswith("#"):
                    fautes.append("%s:%d — %s"
                                  % (os.path.basename(chemin), i + 2,
                                     suivante[:60]))
        assert not fautes, (
            "commentaire pris pour un argument : " + " | ".join(fautes))


@sans_source
class TestLesIdentifiantsDEnvoiSontServis:
    """Le reset n'a JAMAIS fonctionné sur aucune instance, et la cause tenait
    en une ligne : `MAIL_*` n'était passé par AUCUN workflow. Le code était
    entier — il n'a simplement jamais eu de quoi envoyer."""

    def test_les_trois_instances_passent_les_identifiants(self):
        manquants = []
        for nom in ("deploy-staging.yml", "deploy-officielle.yml",
                    "deploy-beta.yml"):
            texte = _lire(nom)
            for var in ("MAIL_USERNAME", "MAIL_PASSWORD",
                        "MAIL_DEFAULT_SENDER"):
                if var not in texte:
                    manquants.append("%s : %s" % (nom, var))
        assert not manquants, (
            "sans ces variables l'écran dit « envoi non configuré » : "
            + " | ".join(manquants))

    def test_ils_viennent_des_SECRETS_jamais_du_fichier(self):
        """⚠️ Un mot de passe d'application écrit dans un workflow serait
        public : le dépôt porte l'historique, et un secret retiré après coup
        reste lisible dans les commits d'avant.

        ⚠️ Le contrôle ne compare pas LIGNE à ligne : le pilote lie d'abord
        ses secrets dans un bloc `env:`, puis relit la variable de shell plus
        bas — les deux formes sont justes, c'est la VALEUR littérale qu'on
        interdit."""
        for nom in ("deploy-staging.yml", "deploy-officielle.yml",
                    "deploy-beta.yml"):
            texte = _lire(nom)
            assert "secrets.MAIL_PASSWORD" in texte, (
                "%s : le mot de passe d'envoi ne vient pas d'un secret" % nom)
            for ligne in texte.split("\n"):
                m = re.search(r"MAIL_PASSWORD=(\S*)", ligne)
                if not m:
                    continue
                assert m.group(1).startswith("${"), (
                    "%s : valeur littérale après MAIL_PASSWORD= — %s"
                    % (nom, ligne.strip()[:80]))

    def test_le_pilote_n_efface_pas_une_valeur_posee_a_la_main(self):
        """⚠️ Les deux familles de workflow ne posent pas les variables de la
        même façon : staging et l'officielle REMPLACENT tout le jeu
        (`--set-env-vars`, d'où des variables créées vides quand le secret
        manque), le pilote AJOUTE (`--update-env-vars`). Sur le pilote, passer
        un secret vide écraserait donc une valeur réglée dans la console : la
        pose y est conditionnée à des identifiants non vides."""
        texte = _lire("deploy-beta.yml")
        assert "--update-env-vars" in texte
        assert '[ -n "$MAIL_USERNAME" ]' in texte and '[ -n "$MAIL_PASSWORD" ]' in texte, (
            "le pilote pose les identifiants sans vérifier qu'ils existent")


class TestLeLienDuMailPartEnHttps:
    """⚠️ Le TLS s'arrête au frontend Google : sans cela gunicorn ne croit pas
    `X-Forwarded-Proto`, et `url_for(_external=True)` écrit un lien `http://`
    dans le mail — un signal d'hameçonnage de plus sur un message qui en porte
    déjà deux (expéditeur Gmail, domaine `*.run.app`)."""

    def test_gunicorn_fait_confiance_au_frontend(self):
        # gunicorn.conf.py est conservé dans l'image (Dockerfile et
        # tools/repet_image.sh l'exceptent tous deux de la purge bytecode) :
        # ce contrôle tourne partout, il ne saute nulle part.
        chemin = os.path.join(RACINE, "gunicorn.conf.py")
        assert os.path.exists(chemin), "gunicorn.conf.py introuvable"
        texte = io.open(chemin, encoding="utf-8").read()
        assert "forwarded_allow_ips" in texte, (
            "sans forwarded_allow_ips, le lien de réinitialisation part en http")


@sans_source
class TestLaCISurveilleAussiLeJavaScript:
    """⚠️⚠️ `tests.yml` ne se déclenchait que sur `Code/**` et `tests/**`.

    Un push qui ne touche QUE `static/**` — c'est-à-dire tout le JavaScript et
    toutes les feuilles de style de l'application, 39 000 lignes — ne lançait
    donc AUCUN contrôle. Les trois défauts signalés par le pilote le
    29/11/2026 vivaient tous les trois là, et sont passés par cette porte.

    Et le navigateur qui exécute ce JavaScript (tests/test_173_*) doit être
    installé en CI, sinon ces cas sautent silencieusement et rien n'est lu.
    """

    def test_un_push_sur_static_declenche_la_suite(self):
        texte = _lire("tests.yml")
        chemins = texte.split("paths:", 1)[1].split("jobs:", 1)[0]
        assert "'static/**'" in chemins or '"static/**"' in chemins, (
            "tests.yml ignore static/** : un correctif JavaScript ne serait "
            "vérifié par rien")

    def test_le_navigateur_est_installe_en_CI(self):
        texte = _lire("tests.yml")
        assert "playwright install" in texte, (
            "sans Chromium, les contrôles qui EXÉCUTENT l'éditeur sautent")
        assert re.search(r"playwright==\d+\.\d+", texte), (
            "la version de playwright s'épingle comme toute dépendance")

    def test_le_navigateur_ne_part_PAS_dans_l_image(self):
        """Chromium pèse ~400 Mo : il n'a rien à faire dans l'image client."""
        req = io.open(os.path.join(RACINE, "requirements.txt"),
                      encoding="utf-8").read().lower()
        assert "playwright" not in req, (
            "playwright dans requirements.txt → +400 Mo dans l'image Docker")


@sans_source
class TestLesDeuxDemonstrationsSeDeploient:
    """Une instance de DÉMONSTRATION se monte sur un patron précis, et chaque
    ligne de ce patron répare un défaut déjà payé.

    ⚠️ Le plus coûteux : un `DATABASE_URL` VIDE ne fait pas échouer
    l'application, elle retombe sur un SQLite ÉPHÉMÈRE dans le conteneur. Sur
    Cloud Run l'instance démarre et paraît saine — mais chaque démarrage à
    froid efface tout, et chaque instance a sa copie. Une démonstration qui se
    remet à zéro sous les yeux de celui à qui on la montre, sans le moindre
    signal. D'où un contrôle des secrets AVANT le build, dans chacune.

    ⚠️ Et `/testpanel` n'a AUCUNE authentification : il n'a rien à faire sur
    une instance qu'on MONTRE à quelqu'un.
    """

    #: Les workflows de démonstration, et le préfixe de leurs deux secrets.
    DEMOS = {"deploy-demo.yml": "DEMO", "deploy-kunz.yml": "KUNZ"}

    @staticmethod
    def _sans_commentaires(nom):
        """Le workflow sans ses lignes de commentaire.

        ⚠️ Ces deux fichiers EXPLIQUENT pourquoi ils ne posent ni
        `WITH_TESTS=1` ni `ADMIN_EMAIL` — donc ils citent forcément ce qu'ils
        n'emploient pas, et un contrôle qui cherche la chaîne brute s'attrape
        sur sa propre explication. C'est la treizième fois que ce piège se
        présente dans ce dépôt.
        """
        return "\n".join(l for l in _lire(nom).splitlines()
                         if not l.lstrip().startswith("#"))

    def test_les_deux_workflows_existent(self):
        """Garde-fou de volume : sans lui, les contrôles ci-dessous passeraient
        au vert en ne lisant plus RIEN."""
        presents = set(_workflows())
        manquants = [n for n in self.DEMOS if n not in presents]
        assert not manquants, "workflow(s) absent(s) : " + ", ".join(manquants)

    def test_chacun_ne_se_declenche_que_sur_SA_branche(self):
        attendu = {"deploy-demo.yml": "demo-optiq", "deploy-kunz.yml": "kunz"}
        for nom, branche in attendu.items():
            branches = _branches_de_push(nom)
            assert branches == [branche], (
                "%s se déclenche sur %s — une démonstration ne se redéploie "
                "que depuis sa propre branche" % (nom, branches))

    def test_chacun_vise_SON_service(self):
        attendu = {"deploy-demo.yml": "devoptiq-demo",
                   "deploy-kunz.yml": "devoptiq-kunz"}
        for nom, service in attendu.items():
            assert service in _services_deployes(nom), nom

    def test_chacun_REFUSE_sans_ses_secrets_et_AVANT_le_build(self):
        """⚠️ Le contrôle doit tomber avant `docker build` : échouer après,
        c'est brûler un build pour rien — et surtout, ne pas le faire du tout,
        c'est déployer une instance qui s'efface toute seule."""
        for nom, prefixe in self.DEMOS.items():
            texte = _lire(nom)
            for var in ("%s_DATABASE_URL" % prefixe, "%s_SECRET_KEY" % prefixe):
                assert ('test -n "$%s"' % var) in texte, (
                    "%s ne refuse pas sur %s manquant" % (nom, var))
            garde = texte.index('test -n "$%s_DATABASE_URL"' % prefixe)
            build = texte.index("docker build")
            assert garde < build, (
                "%s vérifie ses secrets APRÈS le build" % nom)

    def test_aucune_n_expose_le_panel_de_tests(self):
        for nom in self.DEMOS:
            texte = self._sans_commentaires(nom)
            assert "--build-arg WITH_TESTS=1" not in texte, nom
            assert "TESTPANEL_ENABLED=1" not in texte, nom

    def test_aucune_ne_pose_ADMIN_EMAIL(self):
        """Le bootstrap du démarrage ne crée qu'UN compte, « Admin
        OptiqFluent ». Les comptes d'une démonstration sont posés par son
        semis, nommément — c'est ce qui permet d'en avoir trois."""
        for nom in self.DEMOS:
            texte = self._sans_commentaires(nom)
            assert "ADMIN_EMAIL" not in texte, nom
            assert "ADMIN_PASSWORD" not in texte, nom

    def test_chacune_a_son_semis_qui_REFUSE_une_base_de_travail(self):
        """⚠️ Les cinq bases partagent un endpoint Neon : une URL mal choisie
        dans la console et on sème dans celle d'un client.

        ⚠️ Et ce cas, dans sa première écriture, ne gardait RIEN : il cherchait
        « FROM entities » n'importe où dans le fichier — or les requêtes
        d'inventaire et de relecture le contiennent aussi. Neutraliser le
        garde-fou le laissait vert. Il vise donc les trois LECTURES qui
        alimentent le refus, pas un nom de table.
        """
        import os as _os
        for fichier in ("seed_demo_optiq.sql", "seed_kunz.sql"):
            chemin = _os.path.join(RACINE, "tools", "db", fichier)
            if not _os.path.exists(chemin):
                pytest.skip("tools/ absent (arbre d'image) : " + fichier)
            texte = io.open(chemin, encoding="utf-8").read()
            assert re.search(r"RAISE\s+EXCEPTION", texte), (
                "%s ne refuse rien" % fichier)
            for var, table in (("n_entites", "entities"),
                               ("n_activites", "activities"),
                               ("n_roles", "roles")):
                assert re.search(r"INTO\s+%s\s+FROM\s+%s\b" % (var, table),
                                 texte), (
                    "%s ne lit pas %s : son garde-fou ne peut pas mordre"
                    % (fichier, table))

    @staticmethod
    def _sql_nu(chemin):
        """Le SQL d'un semis, commentaires `--` retirés."""
        texte = io.open(chemin, encoding="utf-8").read()
        return "\n".join(
            l.rstrip() for l in texte.splitlines()
            if l.strip() and not l.strip().startswith("--"))

    def test_les_deux_semis_de_demonstration_ont_le_MEME_SQL(self):
        """⚠️ `seed_kunz.sql` est le JUMEAU de `seed_demo_optiq.sql` : les deux
        démonstrations posent les deux mêmes comptes sur une base vide, donc
        leur SQL est identique et seuls leurs commentaires diffèrent.

        Deux fichiers qu'on retape divergent — c'est ainsi qu'un
        `ROW_COUNT_SAFE()` inventé se répare d'un côté et reste cassé de
        l'autre. On garde donc l'ÉGALITÉ plutôt que d'espérer la discipline.

        ⚠️ Ce cas mordra le jour où l'une des deux doit vraiment s'écarter
        (un troisième compte, un autre garde-fou). C'est voulu : ce sera une
        décision, pas une dérive — il faudra le retirer en connaissance de
        cause. La première écriture du semis Kunz portait justement un compte
        à renseigner à la main ; il a été abandonné le 01/12, le compte Kunz
        se créant depuis la page Comptes.
        """
        import os as _os
        chemins = [_os.path.join(RACINE, "tools", "db", f)
                   for f in ("seed_demo_optiq.sql", "seed_kunz.sql")]
        for c in chemins:
            if not _os.path.exists(c):
                pytest.skip("tools/ absent (arbre d'image)")
        demo, kunz = (self._sql_nu(c) for c in chemins)
        assert len(demo.splitlines()) >= 40, (
            "garde-fou de volume : %d lignes de SQL lues, le découpage a "
            "probablement change" % len(demo.splitlines()))
        assert demo == kunz, (
            "les deux semis de démonstration ont divergé : une correction "
            "portée à l'un n'a pas été portée à l'autre")

    def test_aucun_semis_ne_demande_une_identite_a_la_main(self):
        """⚠️ Un semis qui porte une identité à remplir laisse, oubliée, un
        compte fantôme sur l'instance qu'on montre au client — et on ne s'en
        aperçoit qu'en ouvrant la page Comptes devant lui. Les comptes qui ne
        sont pas les deux administrateurs se créent depuis l'application."""
        import os as _os
        for f in ("seed_demo_optiq.sql", "seed_kunz.sql"):
            chemin = _os.path.join(RACINE, "tools", "db", f)
            if not _os.path.exists(chemin):
                pytest.skip("tools/ absent (arbre d'image)")
            sql = self._sql_nu(chemin)
            for marqueur in ("example", "RENSEIGNER", "À REMPLIR"):
                assert marqueur not in sql, (
                    "%s porte un placeholder (%s)" % (f, marqueur))

    def test_le_hub_porte_la_carte_de_Kunz_et_son_accent(self):
        """⚠️ Un accent employé mais JAMAIS DÉCLARÉ rend une carte sans
        couleur : `var(--a)` tombe sur sa valeur par défaut, en silence."""
        import os as _os
        inv = io.open(INVENTAIRE, encoding="utf-8").read()
        assert '"cle": "kunz"' in inv
        assert '"accent": "kunz"' in inv
        css = io.open(_os.path.join(RACINE, "hub", "static", "hub.css"),
                      encoding="utf-8").read()
        assert ".acc-kunz" in css, "accent employé et jamais déclaré"


@sans_source
class TestLesBasesSuiviesSeNOMMENT:
    """Le hub (page Courrier) et OptiqPulse composent leur liste de bases au
    DÉPLOIEMENT, à partir de tout service Cloud Run qui porte un
    `DATABASE_URL`. Le repli sur le nom brut du service est le filet — il fait
    qu'une branche déployée demain est suivie sans nouveau secret — mais ce
    n'est pas un nom : relevé le 01/12/2026, les deux démonstrations
    s'affichaient « devoptiq-demo » et « devoptiq-kunz » à côté de « Staging »
    et « Production ».

    ⚠️ Et la table vit dans DEUX fichiers, à l'identique. Deux fichiers qu'on
    retape divergent : on garde donc l'ÉGALITÉ, comme pour les deux semis de
    démonstration.
    """

    FICHIERS = ("deploy-hub.yml", "deploy-pulse.yml")

    @staticmethod
    def _labels(nom):
        """La table LABELS d'un workflow, {service: libellé}."""
        bloc = re.search(r"LABELS = \{(.*?)\}", _lire(nom), re.S)
        assert bloc, "%s ne porte plus de table LABELS" % nom
        return dict(re.findall(r'"([^"]+)"\s*:\s*"([^"]+)"', bloc.group(1)))

    def test_les_deux_workflows_portent_la_MEME_table(self):
        a, b = (self._labels(n) for n in self.FICHIERS)
        assert len(a) >= 3, (
            "garde-fou de volume : %d libellés lus, le découpage a "
            "probablement changé" % len(a))
        assert a == b, (
            "deploy-hub.yml et deploy-pulse.yml ne nomment plus les mêmes "
            "bases : une correction portée à l'un ne l'a pas été à l'autre")

    def test_chaque_instance_du_hub_y_est_NOMMEE(self):
        """⚠️ Ce cas mord au moment où l'on ajoute une instance au hub : sans
        son libellé, elle s'affichera sous son nom de service Cloud Run sur la
        page Courrier et dans OptiqPulse, et personne ne le verra avant d'y
        aller."""
        inv = io.open(INVENTAIRE, encoding="utf-8").read()
        services = re.findall(r'"service":\s*"([^"]+)"', inv)
        attendus = [s for s in services
                    if s not in ("optiq-hub", "optiq-pulse")]
        assert len(attendus) >= 4, (
            "garde-fou de volume : %d services lus dans l'inventaire"
            % len(attendus))
        for nom in self.FICHIERS:
            labels = self._labels(nom)
            manquants = [s for s in attendus if s not in labels]
            assert not manquants, (
                "%s ne nomme pas %s : la base s'affichera sous son nom de "
                "service" % (nom, ", ".join(manquants)))
