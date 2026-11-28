-- ════════════════════════════════════════════════════════════════════════════
-- DEMO OPTIQ — les DEUX comptes administrateurs, et rien d'autre.
-- À coller dans l'éditeur SQL de Neon, sur la base de la démo.
--
-- La démo part d'une base VIDE : aucune carto, aucune entité, aucun rôle,
-- aucune activité. C'est le but — on montre le produit à quelqu'un qui le
-- découvre, et il doit voir l'écran d'accueil nu que verra son informatique
-- le jour de l'installation, pas les données de travail d'AFDEC.
--
-- Ce bloc ne crée donc que deux lignes dans `users`, avec le nom, le prénom et
-- l'adresse des deux comptes de staging :
--   • Maël Girardin   · mael.pierre.girardin@icloud.com · administrateur
--   • Hubert Grandjean · h.grandjean@afdec.fr            · administrateur
--
-- ⚠️ MOT DE PASSE : `testtest` pour les deux, et RIEN D'AUTRE NE LE PARTAGE.
--    Les empreintes ci-dessous sont des PBKDF2-SHA256 à 600 000 itérations
--    produites par `Code/security.py` ; chacune porte son propre sel. Si la
--    démo doit être montrée à quelqu'un d'extérieur à AFDEC, changez-le depuis
--    Paramètres après la première connexion.
--    ⚠️ La première rédaction annonçait « le même que sur staging et sur la
--    version officielle », lu dans CLAUDE.md — c'était FAUX, celui des deux
--    instances avait changé sans que la doc suive, et la première connexion à
--    la démo a échoué sur un semis pourtant juste. Le mot de passe de CE
--    fichier se vérifie hors ligne, en passant une des empreintes ci-dessous à
--    `Code.security.verify_password` ; ne le déduisez d'aucune autre source.
--
-- ⚠️ `neondb` (officielle AFDEC), la base de staging et `optiqfluent_pilot`
--    (pilote ARaymond) vivent sur le MÊME endpoint Neon. LANCEZ D'ABORD LA
--    REQUÊTE 1 : elle dit dans quelle base vous êtes, et le bloc REFUSE de
--    s'exécuter sur une base qui porte déjà des entités, des activités ou des
--    rôles — c'est-à-dire sur toute base de travail.
--
-- ⚠️ ORDRE : le service doit avoir DÉMARRÉ UNE FOIS avant ce bloc. C'est le
--    démarrage de l'application qui crée les tables (`create_all` + les
--    migrations à chaud) ; sans lui, `users` n'existe pas encore. Tant que ce
--    bloc n'a pas tourné, l'instance n'a aucun compte et les journaux Cloud
--    Run le disent : « Aucun utilisateur en base […] personne ne pourra se
--    connecter ». C'est normal, et c'est ce que ce bloc corrige.
-- ════════════════════════════════════════════════════════════════════════════


-- ─────────────────────────────────────────────────────────────────────────
-- REQUÊTE 1 — OÙ SUIS-JE, ET LA BASE EST-ELLE BIEN VIDE ? (lecture seule)
--
-- `base` doit être celle de la démo. `entites`, `activites` et `roles` doivent
-- valoir 0 : au-delà, la requête 2 refusera, et elle aura raison.
-- `reglages_boot` compte les marqueurs que le démarrage pose dans
-- `app_settings` (reprises jouées une fois) : une base fraîche en porte une
-- poignée, ce n'est pas de la donnée.
-- ─────────────────────────────────────────────────────────────────────────
SELECT current_database()                             AS base,
       (SELECT count(*) FROM users)                   AS comptes,
       (SELECT count(*) FROM entities)                AS entites,
       (SELECT count(*) FROM activities)              AS activites,
       (SELECT count(*) FROM roles)                   AS roles,
       (SELECT count(*) FROM tasks)                   AS taches,
       (SELECT count(*) FROM tools)                   AS outils,
       (SELECT count(*) FROM app_settings)            AS reglages_boot;


-- ─────────────────────────────────────────────────────────────────────────
-- REQUÊTE 2 — LES DEUX COMPTES (un seul bloc ; ne crée rien d'autre)
--
-- Idempotent : rejouer ne duplique rien et ne retouche pas un compte déjà
-- présent — on ne réécrit pas le mot de passe de quelqu'un qui l'a changé.
-- ─────────────────────────────────────────────────────────────────────────
DO $$
DECLARE
  -- `testtest`, haché par Code/security.py (PBKDF2-SHA256, 600 000 tours).
  h_mael   text := 'pbkdf2:sha256:600000$Sp0F3pmgruFJ3FgT$b61069219e024d150827ef1ab55b199c5103203d96b5ade410ffbabc4b6503bb';
  h_hubert text := 'pbkdf2:sha256:600000$yqb3W1RFBtvjiCtr$c12aa85416b5dd81846f13dfd6f59d9c0b821eae14b90ad197560305acbdddde';

  n_entites    integer;
  n_activites  integer;
  n_roles      integer;
  n_autres     integer;
  n_pose       integer;
  cree         integer := 0;
  deja         integer := 0;
BEGIN
  -- ⚠️ LE GARDE-FOU. Les quatre bases partagent un endpoint Neon : une URL
  -- mal choisie dans la console et on sème dans la base d'un client. Une base
  -- de démo à vide n'a ni entité, ni activité, ni rôle — si l'une des trois
  -- porte quelque chose, ce n'est PAS la bonne base.
  SELECT count(*) INTO n_entites   FROM entities;
  SELECT count(*) INTO n_activites FROM activities;
  SELECT count(*) INTO n_roles     FROM roles;

  IF n_entites > 0 OR n_activites > 0 OR n_roles > 0 THEN
    RAISE EXCEPTION
      'La base « % » porte déjà % entité(s), % activité(s) et % rôle(s) : ce '
      'n''est pas une base de démonstration à vide. Rien n''a été écrit. '
      'Vérifiez la base sélectionnée dans Neon (requête 1).',
      current_database(), n_entites, n_activites, n_roles;
  END IF;

  INSERT INTO users (first_name, last_name, email, password, status, lang,
                     age, entity_id, manager_id, password_changed_at)
  SELECT 'Maël', 'Girardin', 'mael.pierre.girardin@icloud.com', h_mael,
         'administrateur', 'fr', NULL, NULL, NULL, NULL
   WHERE NOT EXISTS (SELECT 1 FROM users
                      WHERE lower(email) = 'mael.pierre.girardin@icloud.com');
  -- ⚠️ `GET DIAGNOSTICS … ROW_COUNT`, et non une fonction : PostgreSQL n'en
  -- expose aucune pour le nombre de lignes touchées. Un appel inventé ici
  -- ferait échouer le bloc ENTIER, les deux comptes compris.
  GET DIAGNOSTICS n_pose = ROW_COUNT;
  cree := cree + n_pose;

  INSERT INTO users (first_name, last_name, email, password, status, lang,
                     age, entity_id, manager_id, password_changed_at)
  SELECT 'Hubert', 'Grandjean', 'h.grandjean@afdec.fr', h_hubert,
         'administrateur', 'fr', NULL, NULL, NULL, NULL
   WHERE NOT EXISTS (SELECT 1 FROM users
                      WHERE lower(email) = 'h.grandjean@afdec.fr');
  GET DIAGNOSTICS n_pose = ROW_COUNT;
  cree := cree + n_pose;

  SELECT count(*) INTO deja FROM users
   WHERE lower(email) IN ('mael.pierre.girardin@icloud.com',
                          'h.grandjean@afdec.fr');

  -- Un compte de PLUS que les deux attendus : le bootstrap du démarrage
  -- (ADMIN_EMAIL / ADMIN_PASSWORD) en a créé un, « Admin OptiqFluent ». Le
  -- workflow de la démo ne pose pas ces variables ; si ce compte existe, c'est
  -- qu'elles ont été posées à la main, et il n'a rien à faire sur la démo.
  SELECT count(*) INTO n_autres FROM users
   WHERE lower(email) NOT IN ('mael.pierre.girardin@icloud.com',
                              'h.grandjean@afdec.fr');

  RAISE NOTICE 'Base « % » : % compte(s) créé(s) · % des 2 comptes attendus en base.',
    current_database(), cree, deja;
  IF n_autres > 0 THEN
    RAISE NOTICE '⚠️ % autre(s) compte(s) en base — voir la requête 3.', n_autres;
  END IF;
END $$;


-- ─────────────────────────────────────────────────────────────────────────
-- REQUÊTE 3 — RELECTURE : les comptes, et la preuve que le reste est vide
-- ─────────────────────────────────────────────────────────────────────────
SELECT id, first_name, last_name, email, status, lang,
       password_changed_at,
       length(password) AS longueur_empreinte
FROM users ORDER BY id;

SELECT (SELECT count(*) FROM entities)     AS entites,
       (SELECT count(*) FROM activities)   AS activites,
       (SELECT count(*) FROM roles)        AS roles,
       (SELECT count(*) FROM tasks)        AS taches,
       (SELECT count(*) FROM tools)        AS outils,
       (SELECT count(*) FROM competencies) AS competences;
