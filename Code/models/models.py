# Code/models/models.py
from datetime import datetime
import sqlalchemy as _sa
from flask import session
from sqlalchemy import or_
from Code.extensions import db

# -------------------------------------------------------------------
# Tables d'association (déclarées UNE seule fois + extend_existing)
# -------------------------------------------------------------------
task_tools = db.Table(
    'task_tools',
    db.Column('task_id', db.Integer, db.ForeignKey('tasks.id'), primary_key=True),
    db.Column('tool_id', db.Integer, db.ForeignKey('tools.id'), primary_key=True),
    extend_existing=True
)

activity_roles = db.Table(
    'activity_roles',
    db.Column('activity_id', db.Integer, db.ForeignKey('activities.id'), primary_key=True),
    db.Column('role_id', db.Integer, db.ForeignKey('roles.id'), primary_key=True),
    db.Column('status', db.String(50), nullable=False),
    # V1.1 — CDC 3.4 : niveau de maîtrise REQUIS par le couple Rôle × Activité (0..4 ou NULL).
    # Défaut 2 pour l'association Garant ; NULL pour les autres tant qu'il n'est pas défini.
    db.Column('required_mastery_level', db.Integer, nullable=True),
    extend_existing=True
)

task_roles = db.Table(
    'task_roles',
    db.Column('task_id', db.Integer, db.ForeignKey('tasks.id'), primary_key=True),
    db.Column('role_id', db.Integer, db.ForeignKey('roles.id'), primary_key=True),
    db.Column('status', db.String(50), nullable=False),
    extend_existing=True
)


# -------------------------------------------------------------------
# Modèle Entity (Organisation/Entreprise)
# -------------------------------------------------------------------
class Entity(db.Model):
    """
    Représente une organisation/entreprise avec sa cartographie.
    Chaque entité possède ses propres données (activités, rôles, etc.)
    et appartient à un utilisateur (owner_id).
    
    L'entité ACTIVE est stockée dans la session utilisateur (pas en base).
    """
    __tablename__ = 'entities'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    
    # Propriétaire de l'entité (user qui l'a créée)
    owner_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    
    # Fichier SVG actif pour cette entité
    svg_filename = db.Column(db.String(255), nullable=True)
    # Contenu SVG stocké en base (survit aux redémarrages serveur cloud)
    svg_content = db.Column(db.Text, nullable=True)
    # Nom original du fichier VSDX uploadé (pour affichage dans popup)
    vsdx_filename = db.Column(db.String(255), nullable=True)
    # Cartographie OptiqCarto sérialisée en JSON (survit aux redémarrages cloud)
    optiqcarto_data = db.Column(db.Text, nullable=True)

    # DEPRECATED: is_active n'est plus utilisé, l'entité active est dans la session
    is_active = db.Column(db.Boolean, default=False, nullable=False)

    # Carto COMMUNE : lue et travaillée par plusieurs comptes sur la MÊME ligne,
    # au lieu d'être recopiée chez chacun. Qui y accède est réglé par les rôles
    # (EntityRoleAccess) ; sans aucune restriction, tous les comptes y accèdent.
    # Une carto qu'un compte crée pour lui reste privée (is_shared = False).
    # ⚠️ server_default : `text('0')` rend « DEFAULT 0 » — refusé par PostgreSQL
    # sur un booléen. `sa.false()` rend « false » en PG et « 0 » en SQLite.
    is_shared = db.Column(db.Boolean, default=False, nullable=False,
                          server_default=_sa.false())
    # Tant que personne n'a réglé les statuts sur cette carto, ce sont les
    # paliers par défaut qui l'ouvrent (coordinateur et administrateur).
    statuts_regles = db.Column(db.Boolean, default=False, nullable=False,
                               server_default=_sa.false())

    # ── LE SOCLE : où en est le PREMIER remplissage de cette carto ────────
    #
    # Une carto neuve arrive vide de tout ce qui n'est pas le diagramme : ni
    # garant, ni tâche, ni outil. Le remplir, c'est des centaines d'écritures
    # — et sur une carto commune chacune partirait en demande au coordinateur.
    # D'où deux régimes, et c'est CETTE colonne qui dit lequel s'applique :
    #
    #   'saisie'  le remplissage est ouvert. Qui peut PROPOSER écrit
    #             directement (`carto_access.can_fill`), sans demande. Rien
    #             n'est officiel : la page le dit.
    #   'soumis'  un champion a déclaré le remplissage fini. Plus personne ne
    #             le touche : le coordinateur examine un état FIXE.
    #   'valide'  le coordinateur a validé. On repasse au régime normal —
    #             une modification, une demande.
    #
    # ⚠️ C'est l'ENTITÉ qui porte l'état, pas une demande. La porte d'écriture
    # le lit à chaque écriture : un `before_request` ne va pas joindre une
    # table de demandes pour savoir s'il laisse passer.
    #
    # ⚠️ Et il ne veut dire quelque chose que sur une carto COMMUNE. Sur une
    # carto privée, son propriétaire écrit de toute façon (`can_edit`) et
    # personne n'a rien à valider : la colonne y dort.
    #
    # ⚠️⚠️ Le défaut est 'saisie' pour une carto NEUVE — et les cartos DÉJÀ
    # en base sont en service : `socle_activites.reprendre_cartos_existantes`
    # les passe à 'valide' une fois pour toutes, au démarrage. Sans elle,
    # cette livraison ouvrirait l'écriture directe sur des données déjà
    # officielles — c'est-à-dire un recul du contrôle d'accès.
    socle_etat = db.Column(db.String(10), default='saisie', nullable=False,
                           server_default='saisie')
    # Qui a soumis le socle (et à qui la décision s'annonce).
    socle_par_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    # La dernière transition — pour dire « soumis le… », « validé le… ».
    socle_le = db.Column(db.DateTime, nullable=True)
    # Le mot du champion à l'envoi, et celui du coordinateur en retour.
    socle_message = db.Column(db.Text, nullable=True)
    socle_retour = db.Column(db.Text, nullable=True)

    # ── LA CARTE : où en est sa CRÉATION ─────────────────────────────────
    #
    # Le socle, juste au-dessus, répond à « où en est le remplissage des
    # fiches ». Celle-ci répond à la question d'AVANT : « où en est le
    # DIAGRAMME ».
    #
    #   'creation'  un coordinateur a créé l'entité et l'a confiée à un
    #               champion, qui dessine ou importe la carte. Elle n'est
    #               ouverte qu'à lui et à son coordinateur.
    #   'soumis'    le champion a déclaré la carte finie. Plus personne n'y
    #               touche : le coordinateur examine un état FIXE.
    #   'valide'    le coordinateur a validé. La carto devient COMMUNE et
    #               le régime normal reprend — une modification, une demande.
    #
    # ⚠️ Les deux états se SUIVENT et ne se mélangent jamais : une carto
    # neuve naît 'creation' + socle 'saisie', mais le socle DORT tant que la
    # carto n'est pas commune (`en_saisie` exige `is_shared`). C'est la
    # validation de la carte qui la rend commune, donc qui réveille le
    # socle. Le diagramme d'abord, les fiches ensuite.
    #
    # ⚠️⚠️ Le défaut est 'creation' pour une carto NEUVE — et les cartos
    # DÉJÀ en base sont en service : `carto_validation.reprendre_cartos()`
    # les passe à 'valide' une fois pour toutes, au démarrage. Sans elle,
    # cette livraison remettrait en création des cartes validées depuis des
    # mois, et le bouton « Soumettre » s'afficherait partout.
    carto_etat = db.Column(db.String(10), default='creation', nullable=False,
                           server_default='creation')
    # Qui a soumis la carte (et à qui la décision s'annonce).
    carto_par_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                             nullable=True)
    carto_le = db.Column(db.DateTime, nullable=True)
    # Le mot du champion à l'envoi, et celui du coordinateur en retour.
    carto_message = db.Column(db.Text, nullable=True)
    carto_retour = db.Column(db.Text, nullable=True)
    # ⚠️⚠️ La CONSIGNE : ce que le coordinateur écrit en CONFIANT la carte
    # à un champion (« voilà ce que j'attends, voilà les instructions »).
    # TROIS mots différents vivent sur cette entité, et aucun ne se mélange :
    # celui-ci au départ, `carto_message` à la soumission, `carto_retour` au
    # refus. Les réunir ferait lire une note de soumission comme une consigne.
    carto_consigne = db.Column(db.Text, nullable=True)
    carto_consigne_par_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                                      nullable=True)
    carto_consigne_le = db.Column(db.DateTime, nullable=True)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relations
    activities = db.relationship('Activities', backref='entity', lazy=True, cascade="all, delete-orphan")
    data = db.relationship('Data', backref='entity', lazy=True, cascade="all, delete-orphan")
    roles = db.relationship('Role', backref='entity', lazy=True, cascade="all, delete-orphan")
    tools = db.relationship('Tool', backref='entity', lazy=True, cascade="all, delete-orphan")
    links = db.relationship('Link', backref='entity', lazy=True, cascade="all, delete-orphan")
    
    def __repr__(self):
        return f'<Entity {self.id}: {self.name}>'
    
    @staticmethod
    def _access():
        """Import différé : carto_access lit les modèles définis dans ce fichier."""
        from Code import carto_access
        return carto_access

    @classmethod
    def accessible(cls, user_id=None):
        """Entités que ce compte peut ouvrir : les siennes + les cartos communes.

        Une carto commune est UNE ligne travaillée par plusieurs comptes ; c'est
        ce qui fait qu'une modification validée vaut pour tout le monde sans rien
        recopier. Qui y accède dépend des rôles (voir Code/carto_access.py).
        """
        if user_id is None:
            user_id = session.get('user_id')
        if not user_id:
            return []
        user = db.session.get(User, user_id)
        return cls._access().readable_entities(user) if user else []

    @staticmethod
    def _memoriser_active(user_id, entity_id):
        """Retient sur le COMPTE la dernière carto ouverte. Ne lève jamais.

        ⚠️⚠️ Sur une connexion DÉDIÉE, jamais la session ORM. `get_active` est
        appelée depuis des routes qui ÉCRIVENT : un `commit()` sur leur session
        validerait leur travail à moitié écrit, et un `rollback` le jetterait.
        C'est le motif déjà employé par `pulse_track` et par la sonde de
        `get_calendar_params` — rien à réparer, rien à perdre.

        ⚠️ Toute erreur est avalée : ne pas se souvenir de la carto ouverte est
        un confort, et ça ne doit jamais casser une page.
        """
        if not user_id or not entity_id:
            return
        try:
            from sqlalchemy import text
            with db.engine.connect() as cx:
                cx.execute(text("UPDATE users SET active_entity_id = :e "
                                "WHERE id = :u AND "
                                "(active_entity_id IS NULL "
                                " OR active_entity_id <> :e)"),
                           {"e": int(entity_id), "u": int(user_id)})
                cx.commit()
        except Exception:
            pass

    @classmethod
    def get_active(cls, user_id=None):
        """
        Retourne l'entité active pour l'utilisateur courant.
        Périmètre : ses propres entités + les cartos communes qui lui sont ouvertes.

        ⚠️⚠️ L'id vit dans `session['active_entity_id']` POUR LA REQUÊTE, et
        sur `users.active_entity_id` D'UNE SESSION À L'AUTRE. La session Flask
        meurt à la déconnexion : sans la colonne, on retombait sur « sa
        première entité par ordre d'insertion », et un champion — qui ne
        POSSÈDE pas la carto qu'on lui a confiée — atterrissait ailleurs. C'est
        le « je reviens sur le dernier affichage de la dernière entité
        validée » du 09/12, et le défaut valait pour tout le monde.
        """
        if user_id is None:
            user_id = session.get('user_id')

        if not user_id:
            return None  # Pas connecté = pas d'entité

        active_entity_id = session.get('active_entity_id')
        user = None

        if active_entity_id:
            user = db.session.get(User, user_id)
            entity = db.session.get(cls, active_entity_id)
            if entity is not None and user is not None and cls._access().can_read(entity, user):
                # ⚠️ On retient, et seulement si ça a changé (l'UPDATE porte sa
                # propre condition) : la session a pu être posée par un des
                # nombreux `session['active_entity_id'] = …` de l'application,
                # qui ne passent pas par `set_active`.
                cls._memoriser_active(user_id, entity.id)
                return entity

        # ⚠️ AVANT le repli : la carto retenue sur le compte. Elle est revalidée
        # par `can_read` — un identifiant devenu caduc (carto supprimée, accès
        # retiré) ne fait que retomber sur le repli.
        if user is None:
            user = db.session.get(User, user_id)
        retenue = getattr(user, "active_entity_id", None) if user else None
        if retenue and retenue != active_entity_id:
            entity = db.session.get(cls, retenue)
            if entity is not None and cls._access().can_read(entity, user):
                session['active_entity_id'] = entity.id
                return entity

        # Repli : sa première entité — ordre d'insertion, comme avant l'ouverture
        # aux cartos communes (changer cet ordre change l'entité par défaut de
        # tous les comptes qui en possèdent plusieurs). Une carto commune ne sert
        # de repli que si le compte n'en possède aucune.
        first_entity = cls.query.filter_by(owner_id=user_id).first()
        if first_entity is None:
            accessibles = cls.accessible(user_id)
            first_entity = accessibles[0] if accessibles else None

        if first_entity:
            session['active_entity_id'] = first_entity.id
            cls._memoriser_active(user_id, first_entity.id)
            return first_entity

        return None
    
    @classmethod
    def get_active_id(cls, user_id=None):
        """Retourne l'ID de l'entité active (ou None)."""
        entity = cls.get_active(user_id)
        return entity.id if entity else None
    
    @classmethod
    def set_active(cls, entity_id, user_id=None):
        """
        Définit une entité comme active pour l'utilisateur courant.
        Stocke l'ID dans la session POUR LA REQUÊTE, et sur le compte pour les
        suivantes (`users.active_entity_id`) : la session Flask meurt à la
        déconnexion, et sans la colonne on revenait sur « sa première entité »
        au lieu de la carto qu'on travaillait.
        STRICT: Ne permet d'activer que les entités appartenant à l'utilisateur.
        """
        if user_id is None:
            user_id = session.get('user_id')

        if not user_id:
            return None  # Pas connecté

        user = db.session.get(User, user_id)
        entity = db.session.get(cls, entity_id)

        if entity is not None and user is not None and cls._access().can_read(entity, user):
            session['active_entity_id'] = entity.id
            cls._memoriser_active(user_id, entity.id)
            return entity

        return None
    
    @classmethod
    def for_user(cls, user_id=None):
        """
        Entités appartenant à un utilisateur (requête).
        Pour la liste RÉELLEMENT ouverte au compte — cartos communes comprises —
        voir `accessible()`, qui filtre par rôle et ne peut pas rester une Query.
        """
        if user_id is None:
            user_id = session.get('user_id')

        if user_id:
            return cls.query.filter_by(owner_id=user_id).order_by(cls.name)

        # Pas connecté = pas d'entités
        return cls.query.filter(cls.id < 0)  # Query vide


# -------------------------------------------------------------------
# Modèles principaux
# -------------------------------------------------------------------
class Activities(db.Model):
    __tablename__ = 'activities'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    shape_id = db.Column(db.String(50), index=True, nullable=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_result = db.Column(db.Boolean, nullable=False, default=False)
    shape_subtype = db.Column(db.String(50), nullable=True)  # 'normal', 'external', 'extco', 'special'
    # V1.1 — CDC 5 : cadence de l'activité (code interne EVENT/DAILY/WEEKLY… + précisions).
    cadence_code = db.Column(db.String(20), nullable=True)
    cadence_details = db.Column(db.Text, nullable=True)

    # Durée/délai (défaut / préremplissage des autres pages)
    duration_minutes = db.Column(db.Float, default=0)
    delay_minutes = db.Column(db.Float, default=0)

    tasks = db.relationship(
        'Task',
        backref='activity',
        lazy=True,
        order_by='Task.order',
        cascade="all, delete-orphan"
    )
    competencies = db.relationship('Competency', backref='activity', lazy=True, cascade="all, delete-orphan")
    softskills = db.relationship('Softskill', backref='activity', lazy=True, cascade="all, delete-orphan")
    constraints = db.relationship('Constraint', backref='activity', lazy=True, cascade="all, delete-orphan")
    savoirs = db.relationship('Savoir', backref='activity', lazy=True, cascade="all, delete-orphan")
    savoir_faires = db.relationship('SavoirFaire', backref='activity', lazy=True, cascade="all, delete-orphan")
    aptitudes = db.relationship('Aptitude', backref='activity', lazy=True, cascade="all, delete-orphan")

    # Contrainte unique: shape_id unique par entité
    __table_args__ = (
        db.UniqueConstraint('entity_id', 'shape_id', name='uq_entity_shape'),
    )

    # =============================================
    # HELPER : Filtrer par entité active
    # =============================================
    @classmethod
    def for_active_entity(cls):
        """
        Retourne une query filtrée par l'entité active.
        Usage: Activities.for_active_entity().all()
        """
        active_entity_id = Entity.get_active_id()
        if active_entity_id:
            return cls.query.filter_by(entity_id=active_entity_id)
        # Si pas d'entité active, retourner query vide
        return cls.query.filter(cls.id < 0)


class Data(db.Model):
    __tablename__ = 'data'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    shape_id = db.Column(db.String(50), index=True, nullable=True)
    name = db.Column(db.String(255), nullable=False)
    type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=True)
    layer = db.Column(db.String(50), nullable=True)

    # V1.1 — CDC 1 : nature sémantique de la donnée de sortie (≠ Data.type qui est le type de flux).
    # Codes techniques internes, jamais affichés tels quels : RESULT | MEASURE | EVENT | INFORMATION.
    # NULL = donnée pas encore qualifiée.
    semantic_nature = db.Column(db.String(20), nullable=True)
    # Standard minimal de performance — surtout pour RESULT : « à partir de quel niveau l'activité
    # est-elle considérée tenue de manière autonome (niveau 2) ? ». Proposé IA, corrigé utilisateur.
    minimum_performance_text = db.Column(db.Text, nullable=True)
    qualification_source = db.Column(db.String(10), nullable=True)      # AI | MANUAL
    qualification_updated_at = db.Column(db.DateTime, nullable=True)
    # V1.1 — CDC 5.4 : cadence et fraîcheur de la donnée.
    update_cadence_code = db.Column(db.String(20), nullable=True)
    max_age_hours = db.Column(db.Integer, nullable=True)
    # V1.1 — CDC 1/§8 : une « donnée de sortie » d'une activité EST une connexion sortante
    # (Link) de la carto. Les Link sont supprimés/recréés à chaque sauvegarde de carto, donc la
    # qualification métier (nature, standard) ne peut PAS vivre sur le Link. On matérialise chaque
    # sortie en une ligne Data durable, ancrée à son activité productrice via ce champ. Ces Data
    # n'ont pas de shape_id → invisibles dans la carto, jamais touchées par la re-synchro.
    producer_activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=True, index=True)

    # ── La NORME de l'entreprise pour cette sortie (paliers de performance).
    # « Fournir la doc sous 48 h » : une valeur, une unité, et un SENS — une
    # durée se bat à la baisse, un taux de conformité à la hausse. Sans le
    # sens, « mieux » n'a pas de définition.
    # ⚠️ NULL = sortie non mesurable (« Cahier des charges validé ») : elle
    # reste jugée à la main sur l'échelle 0→4. Les deux cohabitent.
    norme_valeur = db.Column(db.Float, nullable=True)
    norme_unite = db.Column(db.String(20), nullable=True)
    norme_sens = db.Column(db.String(10), nullable=True)      # 'moins' | 'plus'

    __table_args__ = (
        db.UniqueConstraint('entity_id', 'shape_id', name='uq_entity_data_shape'),
    )

    @classmethod
    def for_active_entity(cls):
        active_entity_id = Entity.get_active_id()
        if active_entity_id:
            return cls.query.filter_by(entity_id=active_entity_id)
        return cls.query.filter(cls.id < 0)


class Task(db.Model):
    __tablename__ = 'tasks'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    order = db.Column(db.Integer, nullable=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)

    # Durée/délai par tâche
    duration_minutes = db.Column(db.Float, default=0)
    delay_minutes = db.Column(db.Float, default=0)

    # Pièce jointe de la tâche — distincte de celle d'un outil : le mode
    # opératoire de la tâche n'est pas la notice de l'outil qu'elle utilise.
    file_path = db.Column(db.String(512), nullable=True)

    tools = db.relationship(
        'Tool',
        secondary=task_tools,
        lazy='subquery',
        backref=db.backref('tasks', lazy=True)
    )


class Tool(db.Model):
    __tablename__ = 'tools'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    file_path = db.Column(db.String(512), nullable=True)

    __table_args__ = (
        db.UniqueConstraint('entity_id', 'name', name='uq_entity_tool_name'),
    )

    @classmethod
    def for_active_entity(cls):
        active_entity_id = Entity.get_active_id()
        if active_entity_id:
            return cls.query.filter_by(entity_id=active_entity_id)
        return cls.query.filter(cls.id < 0)


class Competency(db.Model):
    __tablename__ = 'competencies'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    description = db.Column(db.Text, nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)
    # ⚠️ L'IA rédige la compétence dans les DEUX langues, et on n'en gardait
    # qu'une : celle de la personne qui configurait. Un anglophone lisait donc
    # la phrase française. `description` reste la saisie d'origine ; ces deux
    # colonnes sont les versions par langue, quand on les a.
    description_fr = db.Column(db.Text, nullable=True)
    description_en = db.Column(db.Text, nullable=True)

    def texte(self, lang=None):
        """La compétence dans la langue demandée, à défaut l'originale."""
        return getattr(self, "description_" + (lang or "fr"), None) or self.description


class Softskill(db.Model):
    __tablename__ = 'softskills'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    habilete = db.Column(db.String(255), nullable=False)
    # ⚠️ On stocke le LIBELLÉ complet (« 2 (Acquisition) »), pas le chiffre :
    # c'est ce qui permet à hsc_level_label() de traduire l'affichage sans
    # jamais réécrire la base. 10 caractères ne suffisaient à AUCUN des quatre
    # niveaux — voir la migration dans create_app().
    niveau = db.Column(db.String(50), nullable=False)
    justification = db.Column(db.Text, nullable=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)


class Role(db.Model):
    __tablename__ = 'roles'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    # Caches de traduction du nom (affichage selon la langue de l'interface).
    # `name` reste la saisie d'origine ; name_fr/name_en sont remplis à la
    # création/renommage (langue courante) puis à la volée par IA pour l'autre.
    name_fr = db.Column(db.String(200), nullable=True)
    name_en = db.Column(db.String(200), nullable=True)
    onboarding_plan = db.Column(db.Text, nullable=True)
    mission_generale = db.Column(db.Text, nullable=True)
    # ⚠️ Un rôle créé HORS de la carte — importé, créé depuis la page RH, ou
    # désigné garant — n'est pas une bande. `_sync_carto_to_db` effaçait à
    # chaque enregistrement de la carto tout rôle absent des bandes, avec ses
    # titulaires, ses liens aux tâches et ses accès : importer des rôles ne
    # servait à rien, ils disparaissaient au premier enregistrement.
    hors_carte = db.Column(db.Boolean, default=False, nullable=False,
                           server_default=_sa.false())

    __table_args__ = (
        db.UniqueConstraint('entity_id', 'name', name='uq_entity_role_name'),
    )

    @classmethod
    def for_active_entity(cls):
        active_entity_id = Entity.get_active_id()
        if active_entity_id:
            return cls.query.filter_by(entity_id=active_entity_id)
        return cls.query.filter(cls.id < 0)


class Link(db.Model):
    __tablename__ = 'links'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    source_activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=True)
    source_data_id = db.Column(db.Integer, db.ForeignKey('data.id'), nullable=True)
    target_activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=True)
    target_data_id = db.Column(db.Integer, db.ForeignKey('data.id'), nullable=True)
    type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=True)
    cross_carto_liaison_id = db.Column(db.Integer, nullable=True)
    cross_carto_label = db.Column(db.String(200), nullable=True)
    choice_label = db.Column(db.String(10), nullable=True)  # 'Oui'/'Non' when source is a decision diamond

    @property
    def source_id(self):
        return self.source_activity_id if self.source_activity_id is not None else self.source_data_id

    @property
    def target_id(self):
        return self.target_activity_id if self.target_activity_id is not None else self.target_data_id

    @classmethod
    def for_active_entity(cls):
        active_entity_id = Entity.get_active_id()
        if active_entity_id:
            return cls.query.filter_by(entity_id=active_entity_id)
        return cls.query.filter(cls.id < 0)


class Performance(db.Model):
    __tablename__ = 'performances'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    link_id = db.Column(db.Integer, db.ForeignKey('links.id', ondelete='CASCADE'), unique=True)
    link = db.relationship('Link', backref=db.backref('performance', uselist=False))


class PerformancePersonnalisee(db.Model):
    __tablename__ = 'performance_personnalisee'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, nullable=False)
    activity_id = db.Column(db.Integer, nullable=False)

    content = db.Column('content', db.Text, nullable=True)
    validation_status = db.Column(db.String(20), default='non-validee')
    validation_date = db.Column(db.String(10), nullable=True)
    created_at = db.Column(db.Text, default=lambda: datetime.utcnow().isoformat())
    updated_at = db.Column(db.Text, default=lambda: datetime.utcnow().isoformat())
    deleted = db.Column(db.Boolean, default=False)


class Constraint(db.Model):
    __tablename__ = 'constraints'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    description = db.Column(db.Text, nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)
    file_path = db.Column(db.String(512), nullable=True)


class Savoir(db.Model):
    __tablename__ = 'savoirs'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    description = db.Column(db.Text, nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)


class SavoirFaire(db.Model):
    __tablename__ = 'savoir_faires'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    description = db.Column(db.Text, nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)


class Aptitude(db.Model):
    __tablename__ = 'aptitudes'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    description = db.Column(db.Text, nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)


class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=True)
    email = db.Column(db.String(200), nullable=False, unique=True)
    password = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='user')
    # Langue de l'interface, propre au compte. L'anglais est la langue par
    # défaut du produit ; seuls les comptes de DEFAULT_FRENCH_ACCOUNTS naissent
    # en français. Modifiable ensuite depuis Paramètres.
    lang = db.Column(db.String(5), nullable=False, default='en', server_default='en')
    manager_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    # ⚠️ Horodate le dernier changement de mot de passe, et RIEN d'autre : le
    # login en pose l'empreinte en session, un `before_request` la compare, et
    # une session ouverte avant le changement est fermée. C'est ce qui fait
    # qu'une réinitialisation reprend le contrôle du compte au lieu de se
    # contenter d'en changer la clé. NULL = jamais changé depuis la livraison.
    password_changed_at = db.Column(db.DateTime, nullable=True)
    # ⚠️⚠️ LA DERNIÈRE CARTO OUVERTE, et c'est sur le COMPTE qu'elle vit.
    # « Si je commence à créer ma nouvelle map, que je me déconnecte, quand je
    # me reconnecte je reviens sur le dernier affichage de la dernière entité
    # validée » (09/12). La cause n'était pas la validation : `get_active` ne
    # rangeait l'entité active que dans la SESSION Flask, qui meurt à la
    # déconnexion — et le repli est « sa première entité par ordre
    # d'insertion », or un champion ne POSSÈDE pas la carto qu'on lui confie.
    # Le défaut valait donc pour tout le monde.
    #
    # ⚠️ AUCUNE clé étrangère, délibérément — comme `usage_events.user_id` et
    # `password_resets.user_id`. Une FK vers `entities` obligerait à détacher
    # cette colonne dans la cascade de suppression d'une carto, et
    # PostgreSQL refuserait la suppression là où SQLite l'accepte : le défaut
    # ne se verrait qu'en production. Un identifiant devenu caduc est de toute
    # façon revalidé par `can_read` à chaque lecture, puis remplacé.
    active_entity_id = db.Column(db.Integer, nullable=True)

    subordinates = db.relationship('User', backref=db.backref('manager', remote_side=[id]))
    evaluations = db.relationship('CompetencyEvaluation', back_populates='user',
                                  foreign_keys='CompetencyEvaluation.user_id', cascade='all, delete-orphan')

    @classmethod
    def for_active_entity(cls):
        active_entity_id = Entity.get_active_id()
        if active_entity_id:
            return cls.query.filter_by(entity_id=active_entity_id)
        return cls.query.filter(cls.id < 0)


# Langue servie quand rien n'est précisé (compte, session).
DEFAULT_LANG = 'en'

# Comptes qui restent en français malgré le défaut anglais.
DEFAULT_FRENCH_ACCOUNTS = {'mael.pierre.girardin@icloud.com',
                           'afdec.enterprise.services@gmail.com'}


def default_lang_for(email):
    """Langue initiale d'un compte, d'après son e-mail."""
    return 'fr' if (email or '').strip().lower() in DEFAULT_FRENCH_ACCOUNTS else DEFAULT_LANG


class UserRole(db.Model):
    __tablename__ = 'user_roles'

    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), primary_key=True)
    manager_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    #: OÙ cette personne tient ce rôle (migration à chaud).
    #
    #  ⚠️ Un rôle est COMMUN à l'entreprise (`Code/roles_communs.py`) et peut
    #  porter des activités dans plusieurs cartos : sans cette colonne, le
    #  poids d'un titulaire était la somme de TOUTES les cartos, donc le même
    #  pour tous ses titulaires — on ne pouvait pas comparer deux personnes du
    #  même rôle, ce qui est pourtant la question (« qui performe »).
    #
    #  ⚠️ NULL n'est pas « la carto 0 » : c'est « pas rattaché », et cela garde
    #  EXACTEMENT le comportement d'avant (toutes les cartos sommées). C'est ce
    #  qui rend la colonne sûre sur une instance en service — aucune reprise à
    #  jouer, et aucun chiffre déjà affiché ne change tout seul.
    #
    #  ⚠️ La clé primaire reste (user_id, role_id) : une personne ne tient donc
    #  ce rôle QU'À UN endroit. Ce n'est pas un oubli — c'est ce qui fait de
    #  l'attache une réponse unique à « où cette personne fait-elle ce rôle ».
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True)

    user = db.relationship('User', backref='user_roles', foreign_keys=[user_id])
    role = db.relationship('Role', backref='user_roles')
    manager = db.relationship('User', foreign_keys=[manager_id])


class EntrepriseSettings(db.Model):
    """Paramètres de temps de travail de l'entreprise (par entité).

    Historiquement gérée en SQL brut sans modèle : la table n'était donc
    jamais créée par create_all() en production, et la section « Paramètres
    de l'entreprise » de la page Gestion RH restait vide.
    """
    __tablename__ = 'entreprise_settings'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    work_hours_per_day = db.Column(db.Float, nullable=True)
    work_days_per_week = db.Column(db.Float, nullable=True)
    work_weeks_per_year = db.Column(db.Float, nullable=True)
    work_days_per_year = db.Column(db.Float, nullable=True)
    entity_id = db.Column(db.Integer, nullable=True, index=True)


class CompetencyEvaluation(db.Model):
    __tablename__ = 'competency_evaluation'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)

    item_id = db.Column(db.Integer, nullable=True)
    item_type = db.Column(db.String(50), nullable=True)
    eval_number = db.Column(db.String(50), nullable=False)
    note = db.Column(db.String(10), nullable=False)      # legacy couleur — conservé pour compat
    created_at = db.Column(db.Text, default=datetime.utcnow)

    # V1.1 — CDC 3.5 : évaluation par RÉSULTAT. Pour un RESULT : item_type='activity_results',
    # item_id=data_id. La couleur devient calculée depuis mastery_level + écart au requis.
    mastery_level = db.Column(db.Integer, nullable=True)          # 0..4
    evidence = db.Column(db.Text, nullable=True)
    evaluated_at = db.Column(db.DateTime, nullable=True)
    evaluator_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    user = db.relationship('User', back_populates='evaluations', foreign_keys=[user_id])

    __table_args__ = (
        db.UniqueConstraint('user_id', 'activity_id', 'item_id', 'item_type', 'eval_number'),
    )


class NoteEvaluation(db.Model):
    """Le REGISTRE des notes posées à la main — en AJOUT SEUL.

    ⚠️⚠️ `CompetencyEvaluation` porte UNE ligne par (collaborateur, activité,
    sortie, évaluateur), et `/mastery/evaluate` l'écrase à chaque
    enregistrement : la note précédente disparaît, et seule sa date survit.
    Tout le module lit cette ligne pour connaître l'état COURANT — c'est bien,
    c'est rapide, et on n'y touche pas. Mais il n'y avait alors AUCUN
    historique : la courbe d'une sortie jugée à la main était un point, et
    l'écran ne pouvait pas montrer une progression qu'on n'avait pas gardée.

    Cette table est l'autre moitié : un ÉVÉNEMENT par écriture, jamais modifié,
    jamais supprimé. L'état courant reste dans `CompetencyEvaluation` (lu
    partout), l'histoire vit ici (lue par la frise). Deux rôles, deux tables —
    un registre qu'on relirait pour connaître l'état courant coûterait un
    balayage à chaque ligne de chaque tableau.

    ⚠️ `niveau` NULL est un vrai événement : c'est l'effacement d'une note.
    La frise ne le dessine pas (il n'y a pas de point à 0) mais le report du
    dernier niveau connu doit s'arrêter là — sinon une note retirée
    continuerait de peser sur le niveau de l'activité.
    """
    __tablename__ = 'notes_evaluation'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False, index=True)
    data_id = db.Column(db.Integer, db.ForeignKey('data.id'), nullable=False, index=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=True, index=True)

    eval_number = db.Column(db.String(50), nullable=False)   # '0' auto, '1' garant, '2' dév.
    niveau = db.Column(db.Integer, nullable=True)            # 0..4, NULL = note effacée
    evidence = db.Column(db.Text, nullable=True)
    evaluator_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    posee_le = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    # 'main' = posée à la main, 'reprise' = recopiée de l'état courant lors de
    # la mise en service du registre. On ne présente pas une reprise comme une
    # note qu'on aurait vraiment vue poser ce jour-là.
    source = db.Column(db.String(10), nullable=False, default='main')


class ResultCapabilityLink(db.Model):
    """V1.1 — CDC 2.7 : relie un RÉSULTAT (Data.semantic_nature = RESULT) aux savoirs,
    savoir-faire et HSC nécessaires pour le produire. Sert au DIAGNOSTIC d'un écart : quand
    un résultat n'est pas tenu, on n'affiche que les capacités reliées à CE résultat.
    Un même S/SF/HSC peut être relié à plusieurs résultats (une ligne par lien)."""
    __tablename__ = 'result_capability_links'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False, index=True)
    data_id = db.Column(db.Integer, db.ForeignKey('data.id'), nullable=False, index=True)  # → RESULT
    item_type = db.Column(db.String(20), nullable=False)   # SAVOIR | SAVOIR_FAIRE | HSC
    item_id = db.Column(db.Integer, nullable=False)
    required_level = db.Column(db.Integer, nullable=True)   # 1..4 (nullable à la migration)
    source = db.Column(db.String(10), nullable=True)        # AI | MANUAL
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('activity_id', 'data_id', 'item_type', 'item_id', name='uq_result_capability'),
    )


class ResultDiagnostic(db.Model):
    """V1.1 — CDC 6.6 : diagnostic d'un écart sur un RÉSULTAT pour un individu. Trois familles
    de causes possibles (WORK_ARCHITECTURE, ABILITY_TO_ACT, EXECUTION_CONDITIONS). L'IA propose,
    le Garant/Manager valide. Seule ABILITY_TO_ACT justifie un plan de développement individuel."""
    __tablename__ = 'result_diagnostics'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False, index=True)
    data_id = db.Column(db.Integer, db.ForeignKey('data.id'), nullable=False, index=True)  # RESULT
    families = db.Column(db.Text, nullable=True)         # JSON : liste de codes familles validés
    note = db.Column(db.Text, nullable=True)
    validated_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'activity_id', 'data_id', name='uq_result_diagnostic'),
    )


class TechnicalDomain(db.Model):
    """V1.1 — CDC 4 : domaine de technicité (« Technical domain », jamais « expertise domain » —
    Expertise = niveau 4). Permet qu'une même activité soit exercée dans des contextes techniques
    différents (Plastic/Metal, Français/Maths…) sans dupliquer l'activité."""
    __tablename__ = 'technical_domains'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    name_fr = db.Column(db.String(150), nullable=False)
    name_en = db.Column(db.String(150), nullable=True)
    description = db.Column(db.Text, nullable=True)
    active = db.Column(db.Boolean, default=True)


class ActivityTechnicalDomain(db.Model):
    __tablename__ = 'activity_technical_domains'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False, index=True)
    domain_id = db.Column(db.Integer, db.ForeignKey('technical_domains.id'), nullable=False, index=True)
    __table_args__ = (db.UniqueConstraint('activity_id', 'domain_id', name='uq_activity_domain'),)


class RoleActivityDomainRequirement(db.Model):
    """Niveau technique REQUIS par le rôle sur une activité, pour un domaine donné."""
    __tablename__ = 'role_activity_domain_requirements'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False, index=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False, index=True)
    domain_id = db.Column(db.Integer, db.ForeignKey('technical_domains.id'), nullable=False, index=True)
    required_level = db.Column(db.Integer, nullable=True)   # 0..4
    __table_args__ = (db.UniqueConstraint('role_id', 'activity_id', 'domain_id', name='uq_role_activity_domain'),)


class UserDomainLevel(db.Model):
    """Niveau technique DÉMONTRÉ par l'individu sur un domaine (axe séparé du niveau d'activité)."""
    __tablename__ = 'user_domain_levels'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    domain_id = db.Column(db.Integer, db.ForeignKey('technical_domains.id'), nullable=False, index=True)
    demonstrated_level = db.Column(db.Integer, nullable=True)   # 0..4
    evidence = db.Column(db.Text, nullable=True)
    evaluated_at = db.Column(db.DateTime, nullable=True)
    evaluator_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    __table_args__ = (db.UniqueConstraint('user_id', 'domain_id', name='uq_user_domain'),)


class HscLevelDescriptor(db.Model):
    """V1.1 — CDC 7.3 : référentiel comportemental des 16 HSC, 4 niveaux chacune. Sert à
    l'auto-positionnement (comportements observables) plutôt qu'un choix direct de niveau."""
    __tablename__ = 'hsc_level_descriptors'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    hsc_name = db.Column(db.String(150), nullable=False, index=True)
    level = db.Column(db.Integer, nullable=False)              # 1..4
    descriptor_fr = db.Column(db.Text, nullable=True)
    descriptor_en = db.Column(db.Text, nullable=True)
    observable_behaviors_fr = db.Column(db.Text, nullable=True)
    observable_behaviors_en = db.Column(db.Text, nullable=True)
    example_situations_fr = db.Column(db.Text, nullable=True)
    example_situations_en = db.Column(db.Text, nullable=True)
    development_focus_fr = db.Column(db.Text, nullable=True)
    development_focus_en = db.Column(db.Text, nullable=True)
    __table_args__ = (db.UniqueConstraint('entity_id', 'hsc_name', 'level', name='uq_hsc_level'),)


class TimeAnalysis(db.Model):
    __tablename__ = 'time_analysis'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    duration = db.Column(db.Integer, nullable=False)
    recurrence = db.Column(db.String(20), nullable=False)
    frequency = db.Column(db.Integer, nullable=False)
    delay = db.Column(db.Integer, nullable=True)

    type = db.Column(db.String(20), nullable=False)

    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    nb_people = db.Column(db.Integer, nullable=False, default=1)
    impact_unit = db.Column(db.String(20), nullable=True)
    delay_increase = db.Column(db.Float, nullable=True)
    delay_percentage = db.Column(db.Float, nullable=True)
    # Le MOIS que l'analyse decrit (« YYYY-MM », Code/periode.py) : une
    # charge fluctue, et un poids releve en janvier ne dit rien de novembre.
    periode = db.Column(db.String(7), nullable=True, index=True)

    activity = db.relationship('Activities', backref='time_analyses')
    task = db.relationship('Task', backref='time_analyses')
    role = db.relationship('Role', backref='time_analyses')
    user = db.relationship('User', backref='time_analyses')

    @property
    def recurrence_factor(self):
        return {
            "journalier": 220,
            "hebdo": 42,
            "mensuel": 10.5,
            "annuel": 1
        }.get(self.recurrence, 0)

    @property
    def annual_time(self):
        return self.duration * self.recurrence_factor * self.frequency * self.nb_people

    @property
    def delay_gap(self):
        if self.delay and self.delay_increase:
            return self.delay + self.delay_increase
        elif self.delay:
            return self.delay
        else:
            return self.delay_increase or 0

    @property
    def delay_ratio(self):
        if self.delay and self.delay_increase:
            try:
                return round((self.delay_increase / self.delay) * 100, 1)
            except ZeroDivisionError:
                return 0
        return 0


# -------------------------------------------------------------------
# Modèles "Temps"
# -------------------------------------------------------------------
class TimeProject(db.Model):
    __tablename__ = 'time_project'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=True, index=True)
    name = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Le MOIS que l'analyse decrit (« YYYY-MM », Code/periode.py) : une
    # charge fluctue, et un poids releve en janvier ne dit rien de novembre.
    periode = db.Column(db.String(7), nullable=True, index=True)
    lines = db.relationship('TimeProjectLine', backref='project', cascade="all, delete-orphan")

    @classmethod
    def for_active_entity(cls):
        active_entity_id = Entity.get_active_id()
        if active_entity_id:
            return cls.query.filter_by(entity_id=active_entity_id)
        return cls.query.filter(cls.id < 0)


class TimeProjectLine(db.Model):
    __tablename__ = 'time_project_line'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    project_id = db.Column(db.Integer, db.ForeignKey('time_project.id', ondelete="CASCADE"), nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)
    duration_minutes = db.Column(db.Float, nullable=False, default=0)
    delay_minutes = db.Column(db.Float, nullable=False, default=0)
    nb_people = db.Column(db.Integer, nullable=False, default=1)


class TimeRoleAnalysis(db.Model):
    __tablename__ = 'time_role_analysis'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False)
    name = db.Column(db.String(120), default='Analyse rôle')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Le MOIS que l'analyse decrit (« YYYY-MM », Code/periode.py) : une
    # charge fluctue, et un poids releve en janvier ne dit rien de novembre.
    # ⚠️ NUL sur une analyse GENERIQUE, qui ne decrit aucun mois.
    periode = db.Column(db.String(7), nullable=True, index=True)
    #: Le poids PAR DEFAUT du role, valable a travers toutes les cartos.
    #
    #  ⚠️ Une analyse ordinaire repond a « que pese ce role en novembre, sur
    #  cette carto ». Une analyse GENERIQUE repond a « que pese ce role, tout
    #  court » : pas de mois, pas de carto. Les deux coexistent et ne se
    #  melangent jamais — la page RH bascule de l'une a l'autre.
    #  ⚠️ `sa.false()`, jamais `text('0')` : PostgreSQL refuse un entier comme
    #  defaut de booleen, et `create_all` casserait sur une base neuve.
    #  ⚠️ Son `periode` est NUL, ce qui la met pile dans la ligne de mire de
    #  `reprendre_periodes()` — qui tourne a CHAQUE demarrage et estampille
    #  tout `periode IS NULL`. Elle l'ecarte explicitement ; sans cela une
    #  analyse generique se retrouverait datee au redeploiement suivant, donc
    #  comptee dans le damier mensuel.
    generique = db.Column(db.Boolean, nullable=False, default=False,
                          server_default=_sa.false(), index=True)
    lines = db.relationship('TimeRoleLine', backref='role_analysis', cascade="all, delete-orphan")


class TimeRoleLine(db.Model):
    __tablename__ = 'time_role_line'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    role_analysis_id = db.Column(db.Integer, db.ForeignKey('time_role_analysis.id', ondelete="CASCADE"), nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)
    recurrence = db.Column(db.String(32), nullable=False)
    frequency = db.Column(db.Integer, nullable=False, default=1)
    duration_minutes = db.Column(db.Float, nullable=False, default=0)
    delay_minutes = db.Column(db.Float, nullable=False, default=0)
    nb_people = db.Column(db.Integer, nullable=False, default=1)


class TimeWeakness(db.Model):
    __tablename__ = 'time_weakness'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'))
    duration_std_minutes = db.Column(db.Float, nullable=False, default=0)
    delay_std_minutes = db.Column(db.Float, nullable=False, default=0)
    recurrence = db.Column(db.String(32), nullable=False)
    frequency = db.Column(db.Integer, nullable=False, default=1)
    weakness = db.Column(db.Text)
    work_added_qty = db.Column(db.Float, nullable=False, default=0)
    work_added_unit = db.Column(db.String(16), nullable=False, default='minutes')
    wait_added_qty = db.Column(db.Float, nullable=False, default=0)
    wait_added_unit = db.Column(db.String(16), nullable=False, default='minutes')
    prob_denom = db.Column(db.Integer, nullable=False, default=1)
    # ⚠️ La probabilite se saisit en POURCENTAGE : « 1 sur N » demandait de
    # penser a l'envers, et un cas sur trois ne s'ecrivait pas (3 rend 33,3 %).
    # `prob_denom` est conserve — arrondi — parce que des appels anciens le
    # lisent encore ; c'est ce pourcentage qui fait foi quand il est pose.
    prob_percent = db.Column(db.Float, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Le MOIS que l'analyse decrit (« YYYY-MM », Code/periode.py) : une
    # charge fluctue, et un poids releve en janvier ne dit rien de novembre.
    periode = db.Column(db.String(7), nullable=True, index=True)


class SessionEvaluation(db.Model):
    """Le rendez-vous d'évaluation : une date, un collaborateur, son
    développeur de compétences.

    Une session groupe les paliers évalués ce jour-là — on ne fait pas trois
    rendez-vous pour trois sorties de la même activité. C'est elle qui nourrit
    le calendrier.

    ⚠️ `date_prevue` est une DATE, pas un horodatage : on fixe un jour, pas une
    heure. `tenue_le` est l'horodatage du moment où l'on a réellement tranché.
    """
    __tablename__ = 'sessions_evaluation'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=True, index=True)
    developpeur_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    date_prevue = db.Column(db.Date, nullable=False, index=True)
    statut = db.Column(db.String(16), nullable=False, default='prevue')   # prevue|tenue|annulee
    tenue_le = db.Column(db.DateTime, nullable=True)
    objet = db.Column(db.String(200), nullable=True)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    paliers = db.relationship('PalierPerformance', backref='session')


class PalierPerformance(db.Model):
    """Une marche de la progression d'un collaborateur sur UNE sortie.

    96 h sous 30 jours, puis 72 h sous 15 jours, puis la norme. Le palier
    porte la cible et l'échéance AVANT, la mesure et le verdict APRÈS : c'est
    la même ligne, et c'est ce qui en fait un point d'historique.

    ⚠️ `rang` ordonne la progression ; il ne se déduit PAS de la cible, car
    rien n'oblige les cibles à décroître régulièrement, et deux paliers
    peuvent viser la même valeur après un échec.
    """
    __tablename__ = 'paliers_performance'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False, index=True)
    data_id = db.Column(db.Integer, db.ForeignKey('data.id'), nullable=False, index=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=True, index=True)

    rang = db.Column(db.Integer, nullable=False, default=1)
    cible_valeur = db.Column(db.Float, nullable=False)
    echeance = db.Column(db.Date, nullable=True)

    # Après la session : ce qu'on a mesuré, et ce qu'on en conclut.
    statut = db.Column(db.String(16), nullable=False, default='en_cours')  # en_cours|atteint|manque
    mesure_valeur = db.Column(db.Float, nullable=True)
    # ⚠️ Le NIVEAU TRANCHÉ ce jour-là, figé. Il se déduisait de la mesure à
    # chaque lecture, avec les seuils d'AUJOURD'HUI : poser une marche au-delà
    # de la norme relisait alors tout le passé avec la nouvelle frontière, et
    # l'historique changeait rétroactivement sans que personne n'ait rien
    # touché. Un palier porte désormais son verdict comme il porte sa mesure.
    # (NULL sur les lignes d'avant : on retombe sur la déduction.)
    niveau_atteint = db.Column(db.Integer, nullable=True)
    evalue_le = db.Column(db.DateTime, nullable=True)
    evaluateur_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    preuve = db.Column(db.Text, nullable=True)

    session_id = db.Column(db.Integer, db.ForeignKey('sessions_evaluation.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)



class CartoCalque(db.Model):
    """Calque d'une cartographie — déclinaison indépendante de la carto de base d'une entité."""
    __tablename__ = 'carto_calques'

    id         = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id  = db.Column(db.Integer, db.ForeignKey('entities.id', ondelete='CASCADE'), nullable=False)
    name       = db.Column(db.String(200), nullable=False)
    state_json = db.Column(db.Text, nullable=False)   # état complet (bands/shapes/connections/…)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    entity = db.relationship('Entity', backref=db.backref('calques', cascade='all, delete-orphan', lazy='dynamic'))


class FileBlob(db.Model):
    """Stocke le contenu binaire des fichiers liés aux outils et contraintes.
    Persistant en base (PostgreSQL BYTEA / SQLite BLOB) — survit aux redémarrages cloud."""
    __tablename__ = 'file_blobs'

    id         = db.Column(db.Integer, primary_key=True, autoincrement=True)
    filename   = db.Column(db.String(255), nullable=False)
    mimetype   = db.Column(db.String(128), nullable=False, default='application/octet-stream')
    data       = db.Column(db.LargeBinary, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class TaskLinkAssignment(db.Model):
    """Associe une connexion (link) à une tâche, avec une direction ('incoming' ou 'outgoing')."""
    __tablename__ = 'task_link_assignments'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    link_id = db.Column(db.Integer, db.ForeignKey('links.id', ondelete='CASCADE'), nullable=False)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id', ondelete='CASCADE'), nullable=False)
    direction = db.Column(db.String(20), nullable=False)  # 'incoming' ou 'outgoing'

    __table_args__ = (
        db.UniqueConstraint('link_id', 'direction', name='uq_task_link_dir'),
    )


def _event_label(cle):
    """Libelle d'evenement dans la langue de la session (repli francais)."""
    from Code.translations import t
    return t(cle)


class RecentEvent(db.Model):
    """Journal d'activité récente : créations/modifications/suppressions des 4 entités principales."""
    __tablename__ = 'recent_events'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    event_type = db.Column(db.String(50), nullable=False)
    icon = db.Column(db.String(80), nullable=False, default='fa-solid fa-circle')
    label = db.Column(db.String(255), nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    detail = db.Column(db.Text, nullable=True)   # JSON — avant/après ou données de création
    user_id = db.Column(db.Integer, nullable=True)  # utilisateur à l'origine de l'action


class UserActivityPlan(db.Model):
    """Plan de compétences enregistré pour un couple (collaborateur, activité).

    ⚠️ Même défaut que `entreprise_settings` en son temps : `plan_storage.py`
    interroge et écrit cette table en SQL brut, mais rien ne la créait. Elle
    existait sur les instances anciennes — vestige d'une migration disparue — et
    manquait donc sur toute base NEUVE : le premier enregistrement d'un plan
    tombait en 500. Le modèle la rend à `create_all`, partout.
    """
    __tablename__ = 'user_activity_plans'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    activity_id = db.Column(db.Integer, nullable=False, index=True)
    role_id = db.Column(db.Integer, nullable=True)
    content = db.Column(db.Text, nullable=True)
    # Écrites en ISO par plan_storage (`_now_iso`) : PostgreSQL comme SQLite
    # convertissent la chaîne, on garde donc un vrai type date.
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PlanFormation(db.Model):
    """Plan de formation d'un collaborateur sur un RÔLE (CDC 6.8).

    Un plan par couple (collaborateur, rôle) : on le reprend, on le rejoue, on
    déplace les curseurs — il ne s'empile pas. Deux blocs JSON :

    - `parametres` : ce que l'utilisateur règle (heures par semaine, durée
      visée). C'est la CAPACITÉ.
    - `actions` : ce qu'il y a à faire, chaque action portant sa charge en
      heures. C'est le BESOIN.

    L'ordonnancement — est-ce que ça tient, jusqu'à quand — se recalcule à
    l'affichage et n'est donc jamais stocké : il dépend des deux blocs, et un
    chiffre figé mentirait dès qu'on touche un curseur.

    ⚠️ Un vrai modèle, pas du SQL brut dans une route : `training_plan` et
    `user_activity_plans` ont chacune coûté un 500 en production parce que rien
    ne les créait sur une base neuve.
    """
    __tablename__ = 'plans_formation'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False, index=True)
    parametres = db.Column(db.Text, nullable=True)      # JSON
    actions = db.Column(db.Text, nullable=True)         # JSON
    source = db.Column(db.String(10), nullable=True)    # AI | LOCAL
    auteur_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'role_id', name='uq_plan_user_role'),
    )


class EntityRoleAccess(db.Model):
    """Rôle autorisé sur une carto commune.

    On ouvre l'accès à des RÔLES, jamais à des comptes : quelqu'un qui reçoit le
    rôle demain accède à la carto sans qu'on ait à y revenir. Aucune ligne pour
    une entité partagée = ouverte à tous les comptes de la page Comptes.
    """
    __tablename__ = 'entity_role_access'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=False, index=True)
    # Le rôle vient de la carto elle-même (roles.entity_id == entity_id).
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('entity_id', 'role_id', name='uq_entity_role_access'),
    )


class EntityUserAccess(db.Model):
    """Carto confiée à un compte NOMMÉMENT.

    C'est l'autre moitié de `EntityRoleAccess`, et elle répond à une autre
    question. Un RÔLE ouvre la carto à qui le tiendra demain — ce qu'on veut
    d'une carto en service. Un COMPTE nommé l'ouvre à cette personne et à
    personne d'autre : ce qu'il faut pour confier la création d'une carte à
    un champion précis.

    ⚠️ Elle ouvre la carto que l'entité soit COMMUNE ou NON. Pendant la
    création, la carto n'est pas encore commune : le grain de l'accès ne peut
    donc pas dépendre de `is_shared`.

    ⚠️⚠️ Et une ligne ici RESTREINT la carto. Sans cela, « commune sans
    aucun rôle coché » veut dire « ouverte à tous » : confier une carto à un
    champion nommé et la voir s'ouvrir à toute l'entreprise serait l'exact
    contraire de ce qu'on demande.
    """
    __tablename__ = 'entity_user_access'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'),
                          nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                        nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # ⚠️ La consigne du coordinateur a-t-elle été lue par CE compte ?
    # NULL = pas encore : la fenêtre s'ouvre à la première visite de la carte,
    # et c'est tout ce qui distingue « on vient de me la confier » de « je la
    # dessine depuis trois jours ». Le marqueur vit ICI, par paire, parce que
    # deux champions peuvent recevoir la même carte à deux moments.
    consigne_vue_le = db.Column(db.DateTime, nullable=True)
    # ⚠️ La VALIDATION de la carte a-t-elle été annoncée à CE compte ?
    # NULL = pas encore. Sans ce marqueur, une carte validée n'a plus de
    # bandeau du tout (`etat()` : `actif` est faux sur 'valide') et le champion
    # qui l'a dessinée ne l'apprend NULLE PART — la section étant repliée par
    # défaut une fois la carte soumise, il n'y a rien à regarder.
    # ⚠️⚠️ NULLABLE et sans défaut : une instance qui prend ce code ne bouge
    # pas d'un pixel tant que personne n'a validé quoi que ce soit, donc il n'y
    # a AUCUNE reprise à jouer — contrairement à `carto_etat`, dont le défaut
    # aurait remis toutes les cartos en création.
    validation_vue_le = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        db.UniqueConstraint('entity_id', 'user_id', name='uq_entity_user_access'),
    )


class EntityStatusAccess(db.Model):
    """Palier autorisé sur une carto commune (user, champion, coordinateur,
    admin). Sans réglage, `Entity.statuts_regles` vaut faux et ce sont le
    coordinateur et l'administrateur qui l'ouvrent."""
    __tablename__ = 'entity_status_access'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=False, index=True)
    statut = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('entity_id', 'statut', name='uq_entity_status_access'),
    )


class ImportRecord(db.Model):
    """Ce qu'un import a ajouté à une carto — daté, signé, et détaillé.

    Une carto se remplit par petits bouts : un classeur de rôles un jour, les
    tâches d'un atelier le lendemain, un fichier client le mois suivant. Sans
    trace, la seule question qui compte — « d'où vient cette tâche, et qui l'a
    mise là ? » — n'a aucune réponse : les données importées ne se distinguent
    plus de celles saisies à la main.

    Une ligne par (dépôt, carto, nature) : un même dépôt visant trois cartos en
    écrit trois, réunies par `lot` — c'est ce qui permet de dire « le même
    fichier a servi ailleurs ».

    ⚠️ `detail` porte les LIBELLÉS ajoutés, pas des identifiants : ce qui est
    consulté ici doit rester lisible même si l'objet a été renommé ou supprimé
    depuis. Un historique qui renvoie des lignes vides ne sert à rien.
    """
    __tablename__ = 'import_records'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'),
                          nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    #: Réunit les lignes d'un même dépôt (plusieurs cartos, plusieurs natures).
    lot = db.Column(db.String(40), index=True)
    #: roles | outils | taches | users
    nature = db.Column(db.String(20), nullable=False)
    fichier = db.Column(db.String(255))
    feuille = db.Column(db.String(160))
    ajoutes = db.Column(db.Integer, default=0, nullable=False)
    detail = db.Column(db.Text)


class CartoChangeRequest(db.Model):
    """Modification proposée sur une carto commune, en attente d'examen.

    Un compte ordinaire ne peut pas écrire directement sur une carto commune :
    il en dépose une version, qu'un champion ou un administrateur applique ou
    refuse. Appliquée, elle vaut pour tous ceux qui ont accès à la carto —
    c'est la même ligne d'entité, il n'y a rien à propager.

    Le diagramme est recopié ici : la proposition doit rester examinable même si
    la carto de référence bouge entre-temps. `base_diagram` retient ce que
    l'auteur avait sous les yeux, pour montrer ce qu'il a changé.
    """
    __tablename__ = 'carto_change_requests'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=False, index=True)
    author_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)

    title = db.Column(db.String(200), nullable=True)
    message = db.Column(db.Text, nullable=True)
    diagram = db.Column(db.Text, nullable=False)
    base_diagram = db.Column(db.Text, nullable=True)

    status = db.Column(db.String(20), nullable=False, default='pending')  # pending|approved|rejected
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    review_comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    # Quand l'AUTEUR a pris connaissance de la décision (et du message qui
    # l'accompagne). NULL sur une proposition tranchée = à lui annoncer.
    # ⚠️ Sans elle, le message du valideur était enregistré et lu par
    # personne : aucun écran ne le montrait à celui à qui il était adressé.
    author_seen_at = db.Column(db.DateTime, nullable=True)

    entity = db.relationship('Entity', foreign_keys=[entity_id])
    author = db.relationship('User', foreign_keys=[author_id])
    reviewer = db.relationship('User', foreign_keys=[reviewer_id])



class ActivityChangeRequest(db.Model):
    """Modification proposée sur les DONNÉES d'une carto commune.

    Le pendant de `CartoChangeRequest` pour l'autre moitié : tâches, outils,
    compétences, savoirs, HSC et contraintes d'une activité. Un champion ne
    peut pas les écrire directement sur une carto commune — il dépose, un
    coordinateur applique ou refuse, et ce qui est appliqué vaut pour tout le
    monde.

    ⚠️ **Des GESTES, pas un instantané.** Une carto est un diagramme dont on
    recopie l'état ; une fiche d'activité n'a pas d'état global — la page fait
    des appels CRUD atomiques et il n'existe aucun brouillon. `actions` porte
    donc la suite des requêtes telles qu'elles ont été faites (chemin, méthode,
    corps), rejouées dans l'ordre à l'application.

    ⚠️ **Un brouillon par (auteur, carto)** : `status='draft'` tant que le
    champion accumule, `pending` une fois envoyé. Une proposition par clic
    demanderait au coordinateur six décisions pour un seul travail.
    """
    __tablename__ = 'activity_change_requests'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'),
                          nullable=False, index=True)
    # L'activité visée quand la proposition n'en touche qu'une — sinon NULL.
    # ⚠️ Un OUTIL n'appartient à aucune activité (c'est le catalogue de la
    # carto) : lui en inventer une ferait paraître le geste sous une fiche qui
    # ne le porte pas.
    activity_id = db.Column(db.Integer, nullable=True, index=True)
    author_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                          nullable=False, index=True)

    title = db.Column(db.String(200), nullable=True)
    message = db.Column(db.Text, nullable=True)
    actions = db.Column(db.Text, nullable=False, default='[]')

    # draft | pending | approved | rejected
    status = db.Column(db.String(20), nullable=False, default='draft')
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    review_comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime, nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    author_seen_at = db.Column(db.DateTime, nullable=True)

    entity = db.relationship('Entity', foreign_keys=[entity_id])
    author = db.relationship('User', foreign_keys=[author_id])
    reviewer = db.relationship('User', foreign_keys=[reviewer_id])


class EntityShareOffer(db.Model):
    """Proposition de partage d'entité en attente de réponse.

    Un administrateur dépose directement sa copie chez le destinataire ; tout
    autre compte ne peut que PROPOSER. Le contenu de la carto est recopié ici
    au moment de l'envoi : le destinataire reçoit ce qui lui a été proposé,
    même si l'expéditeur modifie ou supprime son entité entre-temps.
    """
    __tablename__ = 'entity_share_offers'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    from_user_id = db.Column(db.Integer, nullable=False, index=True)
    to_user_id = db.Column(db.Integer, nullable=False, index=True)
    source_entity_id = db.Column(db.Integer, nullable=True)

    entity_name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    vsdx_filename = db.Column(db.String(255), nullable=True)
    svg_filename = db.Column(db.String(255), nullable=True)
    svg_content = db.Column(db.Text, nullable=True)
    optiqcarto_data = db.Column(db.Text, nullable=True)

    status = db.Column(db.String(20), nullable=False, default='pending')
    # pending|accepted|declined (proposition) — delivered|acknowledged (dépôt d'autorité)
    deposit_kind = db.Column(db.String(20), nullable=True)  # copy|replace
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    responded_at = db.Column(db.DateTime, nullable=True)
    created_entity_id = db.Column(db.Integer, nullable=True)


# -------------------------------------------------------------------
# SQLAlchemy event listeners — journal d'activité automatique
# -------------------------------------------------------------------
import json as _json
from sqlalchemy import event, inspect as _sa_inspect
from sqlalchemy import text as _sql_text


def _log_recent(connection, event_type, icon, label, entity_id=None, detail=None):
    """Insère un événement récent via la connexion active (dans la même transaction)."""
    try:
        # Récupérer l'utilisateur depuis la session Flask (disponible dans le contexte de requête)
        user_id = None
        try:
            from flask import session as _fs
            user_id = _fs.get('user_id')
        except Exception:
            pass

        detail_str = _json.dumps(detail, ensure_ascii=False) if detail else None
        connection.execute(
            _sql_text(
                "INSERT INTO recent_events "
                "(event_type, icon, label, entity_id, created_at, detail, user_id) "
                "VALUES (:et, :icon, :label, :eid, :ts, :detail, :uid)"
            ),
            {"et": event_type, "icon": icon, "label": label,
             "eid": entity_id, "ts": datetime.utcnow(),
             "detail": detail_str, "uid": user_id}
        )
    except Exception:
        pass  # Table absente ou colonne manquante — ignoré silencieusement


def _capture_changes(target, fields):
    """Retourne la liste des champs modifiés avec avant/après via l'historique SQLAlchemy."""
    try:
        state = _sa_inspect(target)
        changes = []
        for field, label in fields.items():
            hist = state.attrs[field].history
            if hist.deleted:
                before = str(hist.deleted[0] or "—")
                after  = str(hist.added[0] if hist.added else getattr(target, field, "—") or "—")
                if before != after:
                    changes.append({"field": label, "before": before, "after": after})
        return changes
    except Exception:
        return []


# ── Activities ────────────────────────────────────────────────────
@event.listens_for(Activities, 'after_insert')
def _on_activity_insert(mapper, connection, target):
    detail = {"name": target.name, "description": target.description or ""}
    _log_recent(connection, 'activity_created', 'fa-solid fa-diagram-project',
                f'{_event_label("event.activity_created")} : {target.name}', target.entity_id, detail=detail)


@event.listens_for(Activities, 'before_update')
def _before_activity_update(mapper, connection, target):
    target._prev_changes = _capture_changes(target, {"name": "name", "description": "description"})


@event.listens_for(Activities, 'after_update')
def _on_activity_update(mapper, connection, target):
    changes = getattr(target, '_prev_changes', None) or []
    detail = {"name": target.name, "changes": changes} if changes else {"name": target.name}
    _log_recent(connection, 'activity_updated', 'fa-solid fa-pen-to-square',
                f'{_event_label("event.activity_updated")} : {target.name}', target.entity_id, detail=detail)


# ── Tasks ─────────────────────────────────────────────────────────
@event.listens_for(Task, 'after_insert')
def _on_task_insert(mapper, connection, target):
    detail = {"name": target.name, "description": target.description or ""}
    _log_recent(connection, 'task_created', 'fa-solid fa-list-check',
                f'{_event_label("event.task_created")} : {target.name}', detail=detail)


@event.listens_for(Task, 'before_update')
def _before_task_update(mapper, connection, target):
    target._prev_changes = _capture_changes(target, {"name": "name", "description": "description"})


@event.listens_for(Task, 'after_update')
def _on_task_update(mapper, connection, target):
    changes = getattr(target, '_prev_changes', None) or []
    detail = {"name": target.name, "changes": changes} if changes else {"name": target.name}
    _log_recent(connection, 'task_updated', 'fa-solid fa-pen-to-square',
                f'{_event_label("event.task_updated")} : {target.name}', detail=detail)


# ── Roles ─────────────────────────────────────────────────────────
@event.listens_for(Role, 'after_insert')
def _on_role_insert(mapper, connection, target):
    detail = {"name": target.name, "mission": target.onboarding_plan or ""}
    _log_recent(connection, 'role_created', 'fa-solid fa-user-tie',
                f'{_event_label("event.role_created")} : {target.name}', target.entity_id, detail=detail)


@event.listens_for(Role, 'before_update')
def _before_role_update(mapper, connection, target):
    target._prev_changes = _capture_changes(target, {"name": "name", "onboarding_plan": "mission"})


@event.listens_for(Role, 'after_update')
def _on_role_update(mapper, connection, target):
    changes = getattr(target, '_prev_changes', None) or []
    detail = {"name": target.name, "changes": changes} if changes else {"name": target.name}
    _log_recent(connection, 'role_updated', 'fa-solid fa-pen-to-square',
                f'{_event_label("event.role_updated")} : {target.name}', target.entity_id, detail=detail)


# ── Tools ──────────────────────────────────────────────────────────
@event.listens_for(Tool, 'after_insert')
def _on_tool_insert(mapper, connection, target):
    detail = {"name": target.name, "description": target.description or ""}
    _log_recent(connection, 'tool_created', 'fa-solid fa-toolbox',
                f'{_event_label("event.tool_created")} : {target.name}', target.entity_id, detail=detail)


@event.listens_for(Tool, 'before_update')
def _before_tool_update(mapper, connection, target):
    target._prev_changes = _capture_changes(target, {"name": "name", "description": "description"})


@event.listens_for(Tool, 'after_update')
def _on_tool_update(mapper, connection, target):
    changes = getattr(target, '_prev_changes', None) or []
    detail = {"name": target.name, "changes": changes} if changes else {"name": target.name}
    _log_recent(connection, 'tool_updated', 'fa-solid fa-pen-to-square',
                f'{_event_label("event.tool_updated")} : {target.name}', target.entity_id, detail=detail)


# ── Suppressions ──────────────────────────────────────────────────
@event.listens_for(Activities, 'after_delete')
def _on_activity_delete(mapper, connection, target):
    detail = {"name": target.name, "description": target.description or ""}
    _log_recent(connection, 'activity_deleted', 'fa-solid fa-trash',
                f'{_event_label("event.activity_deleted")} : {target.name}', target.entity_id, detail=detail)


@event.listens_for(Task, 'after_delete')
def _on_task_delete(mapper, connection, target):
    detail = {"name": target.name}
    _log_recent(connection, 'task_deleted', 'fa-solid fa-trash',
                f'{_event_label("event.task_deleted")} : {target.name}', detail=detail)


@event.listens_for(Role, 'after_delete')
def _on_role_delete(mapper, connection, target):
    detail = {"name": target.name}
    _log_recent(connection, 'role_deleted', 'fa-solid fa-trash',
                f'{_event_label("event.role_deleted")} : {target.name}', target.entity_id, detail=detail)


@event.listens_for(Tool, 'after_delete')
def _on_tool_delete(mapper, connection, target):
    detail = {"name": target.name, "description": target.description or ""}
    _log_recent(connection, 'tool_deleted', 'fa-solid fa-trash',
                f'{_event_label("event.tool_deleted")} : {target.name}', target.entity_id, detail=detail)

class CrossCartoLiaison(db.Model):
    """Liaison officialisée entre une activité hachurée (extco) et son original."""
    __tablename__ = 'cross_carto_liaisons'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    extco_entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=False)
    extco_activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)
    origin_entity_id = db.Column(db.Integer, db.ForeignKey('entities.id'), nullable=False)
    origin_activity_id = db.Column(db.Integer, db.ForeignKey('activities.id'), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    display_label = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class UsageEvent(db.Model):
    """Télémétrie OptiqPulse : une ligne par page vue (GET HTML) ou action
    (POST/PUT/PATCH/DELETE). Jamais affiché dans l'app — lu uniquement par le
    service externe OptiqPulse (pulse/) branché sur la base Neon de l'instance.
    Pas de FK sur users : la télémétrie survit à la suppression d'un compte."""
    __tablename__ = 'usage_events'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ts = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    user_id = db.Column(db.Integer, nullable=True, index=True)
    session_key = db.Column(db.String(32), nullable=True)
    kind = db.Column(db.String(10), nullable=False, default='view')  # view | action
    method = db.Column(db.String(8), nullable=False, default='GET')
    path = db.Column(db.String(300), nullable=False)
    endpoint = db.Column(db.String(120), nullable=True)
    status = db.Column(db.SmallInteger, nullable=True)
    duration_ms = db.Column(db.Integer, nullable=True)


class UsageBeat(db.Model):
    """Battement de présence (~60 s, onglet visible) envoyé par pulse.js.
    Source du « connectés maintenant », des pics de fréquentation et du temps
    passé par page (delta entre battements consécutifs, plafonné côté Pulse)."""
    __tablename__ = 'usage_beats'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ts = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    session_key = db.Column(db.String(32), nullable=True)
    path = db.Column(db.String(300), nullable=True)


class AppSetting(db.Model):
    """Réglages d'instance modifiables à chaud (page Paramètres, section admin).
    Clés utilisées : 'openai_api_key'. Priorité sur les variables d'environnement."""
    __tablename__ = 'app_settings'

    key = db.Column(db.String(64), primary_key=True)
    value = db.Column(db.Text, nullable=True)


class WelcomeSeen(db.Model):
    """La fenêtre de bienvenue déjà vue par ce compte, et pour QUELLES nouveautés.

    ⚠️ Cette ligne existe parce que le navigateur ne suffisait pas. La garde
    vivait en `localStorage` : mesuré, elle lâche dès que le stockage est
    refusé (la fenêtre revient alors dans CHAQUE nouvel onglet, sans fin) et
    elle ne traverse pas un second poste. Le fait « déjà vue » appartient au
    COMPTE, pas au navigateur — il se mémorise donc ici.

    `signature` est l'identité des nouveautés lues, pas leur texte : voir
    `Code/bienvenue.py`, qui la calcule sur les champs NON traduits.
    """
    __tablename__ = 'welcome_seen'

    user_id = db.Column(db.Integer, primary_key=True)
    signature = db.Column(db.Text, nullable=True)
    seen_at = db.Column(db.DateTime, default=datetime.utcnow)


class PasswordReset(db.Model):
    """Une demande de réinitialisation de mot de passe. UNE ligne par demande,
    que l'adresse corresponde à un compte ou non.

    Elle porte trois choses à la fois : la limitation de débit (compter les
    demandes récentes), l'usage unique du lien (`utilise_le`), et la trace
    d'audit — « qui a demandé une réinitialisation, quand, l'a-t-il utilisée ».

    ⚠️ **Rien d'exploitable n'est stocké ici.** Ni l'adresse saisie, ni le
    jeton, ni l'adresse IP : seulement leurs empreintes. Une lecture de la
    base ne doit pas rendre un lien de réinitialisation utilisable, ni la
    liste des adresses que quelqu'un a essayées.

    ⚠️ `user_id` n'est **pas** une clé étrangère, comme `usage_events` et
    `usage_beats` : PostgreSQL applique les FK et SQLite non, donc une FK ici
    ferait échouer la suppression d'un compte en production sans qu'aucun test
    ne puisse le voir.
    """
    __tablename__ = 'password_resets'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, nullable=True, index=True)
    email_hash = db.Column(db.String(64), nullable=False, index=True)
    jeton_hash = db.Column(db.String(64), nullable=True, index=True)
    ip_hash = db.Column(db.String(64), nullable=True)
    cree_le = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    expire_le = db.Column(db.DateTime, nullable=True)
    utilise_le = db.Column(db.DateTime, nullable=True)
