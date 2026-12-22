# Code/routes/changelog.py
import subprocess
import os
import json
import time
from datetime import datetime

from Code.translations import t
from flask import Blueprint, jsonify, session
from Code.ai_key import get_openai_key
from Code.prompts import get_prompt

changelog_bp = Blueprint('changelog', __name__)

_changelog_cache = {}

def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def _curated_file():
    return os.path.join(_repo_root(), 'static', 'changelog_user.json')

def _get_latest_commit_hash():
    try:
        r = subprocess.run(
            ['git', 'rev-parse', 'HEAD'],
            capture_output=True, text=True, timeout=5,
            cwd=_repo_root()
        )
        return r.stdout.strip() if r.returncode == 0 else 'unknown'
    except Exception:
        return 'unknown'

def _get_recent_commits(n=30):
    try:
        r = subprocess.run(
            ['git', 'log', '--no-merges', f'-{n}', '--format=%s'],
            capture_output=True, text=True, timeout=10,
            cwd=_repo_root()
        )
        if r.returncode != 0:
            return []
        return [line.strip() for line in r.stdout.strip().split('\n') if line.strip()]
    except Exception:
        return []

def _read_curated():
    """Lit changelog_user.json s'il existe. Retourne None sinon."""
    path = _curated_file()
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            items = json.load(f)
        if isinstance(items, list) and items:
            return {"items": [_curated_lang(it) for it in items]}
    except Exception:
        pass
    return None

def _lang():
    """Langue de la session ; 'fr' hors contexte de requete."""
    try:
        return session.get('lang', 'fr')
    except RuntimeError:
        return 'fr'


def _curated_lang(item):
    """Sert title_en/desc_en quand la session est en anglais."""
    if _lang() != 'en':
        return item
    sortie = dict(item)
    for champ in ('title', 'desc'):
        if item.get(champ + '_en'):
            sortie[champ] = item[champ + '_en']
    return sortie


def _fallback_changelog():
    # Les deux langues, comme le fichier curé : c'est le dernier recours, et il
    # s'affiche dans la fenêtre de bienvenue de CHAQUE page.
    return {"items": [
        {"icon": "fa-solid fa-sparkles", "title": "Nouvelles fonctionnalités", "desc": "Plusieurs améliorations ont été apportées pour simplifier votre quotidien.",
         "title_en": "New features", "desc_en": "Several improvements have been made to simplify your day-to-day work."},
        {"icon": "fa-solid fa-rocket", "title": "Expérience améliorée", "desc": "La navigation et les interactions ont été optimisées pour une meilleure fluidité.",
         "title_en": "Smoother experience", "desc_en": "Navigation and interactions have been streamlined."},
        {"icon": "fa-solid fa-shield-halved", "title": "Fiabilité renforcée", "desc": "Corrections diverses pour garantir la stabilité et la sécurité de vos données.",
         "title_en": "Stronger reliability", "desc_en": "Various fixes to keep your data stable and secure."}
    ]}


def _servir(data):
    """Rend la langue du LECTEUR à partir d'items qui portent les deux.

    ⚠️ La traduction se fait à la LECTURE, jamais avant la mise en cache : le
    cache est indexé par empreinte de commit et relu par des comptes de langues
    différentes — la langue du premier lecteur gèlerait celle de tous les
    suivants pendant une heure."""
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return data
    sortie = dict(data)
    sortie["items"] = [_curated_lang(it) for it in items]
    return sortie

def _generate_with_openai(commits):
    api_key = get_openai_key()
    system_prompt = get_prompt("changelog.system")
    if not api_key or system_prompt is None:
        return None
    try:
        from Code.ai_client import make_ai_client
        client, _ai_model, _err = make_ai_client()
        commits_text = '\n'.join(f'- {c}' for c in commits)
        response = client.chat.completions.create(
            model=os.getenv('OPENAI_CHATBOT_MODEL') or _ai_model,
            messages=[
                {
                    'role': 'system',
                    'content': system_prompt
                },
                {
                    'role': 'user',
                    'content': f"Commits récents :\n{commits_text}\n\nGénère le changelog utilisateur."
                }
            ],
            temperature=0.3,
            max_tokens=700
        )
        raw = response.choices[0].message.content.strip()
        if raw.startswith('```'):
            raw = raw.split('\n', 1)[1]
            raw = raw.rsplit('```', 1)[0]
        return json.loads(raw)
    except Exception as e:
        print(f"[CHANGELOG] Erreur OpenAI : {e}")
        return None


def _format_relative_time(dt):
    """Retourne une chaîne de type 'il y a 2h' à partir d'un datetime UTC."""
    if not dt:
        return ""
    diff = datetime.utcnow() - dt
    seconds = diff.total_seconds()
    if seconds < 60:
        return t('event.just_now')
    elif seconds < 3600:
        minutes = int(seconds / 60)
        return t('event.min_ago') % minutes
    elif seconds < 86400:
        hours = int(seconds / 3600)
        return t('event.hours_ago') % hours
    else:
        days = int(seconds / 86400)
        return t('event.days_ago') % days


_EVENT_KINDS = {
    'created': 'event.kind_add',
    'updated': 'event.kind_update',
    'deleted': 'event.kind_delete',
    'linked':  'event.kind_link',
}


def _event_kind(event_type):
    for suffixe, cle in _EVENT_KINDS.items():
        if (event_type or '').endswith(suffixe):
            return t(cle)
    return t('event.kind_other')


_EVENT_COLORS = {
    'created': 'green',
    'updated': 'orange',
    'deleted': 'red',
    'linked':  'blue',
}


def _event_color(event_type):
    for suffix, color in _EVENT_COLORS.items():
        if event_type.endswith(suffix):
            return color
    return 'gray'


def _format_date(dt):
    if not dt:
        return ""
    mois = {'fr': ['jan.', 'fév.', 'mars', 'avr.', 'mai', 'juin',
                   'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'],
            'en': ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                   'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']}
    libelle = mois.get(_lang(), mois['fr'])
    return f"{dt.day} {libelle[dt.month - 1]} {t('event.date_at')} {dt.strftime('%H:%M')}"


# ⚠️ Le journal était écrit dans la langue de la personne qui AGISSAIT : un
# anglophone lisait « Rôle créé : Qualité » parce qu'un francophone avait créé
# le rôle. Le libellé stocké reste (il sert de repli pour un type inconnu), mais
# on le REBÂTIT à la lecture : type d'événement → catalogue, dans la langue de
# celui qui lit, plus le nom de l'objet.
_CHAMPS = {"nom": "event.field_name", "name": "event.field_name",
           "description": "event.field_description",
           "mission": "event.field_mission", "onboarding_plan": "event.field_mission"}


def _nom_champ(champ, lang):
    cle = _CHAMPS.get(str(champ or "").strip().lower())
    return t(cle, lang) if cle else champ


def _libelle_evenement(ev, detail, lang):
    cle = "event." + (ev.event_type or "")
    prefixe = t(cle, lang)
    if prefixe == cle:                       # type inconnu du catalogue
        return ev.label
    detail = detail if isinstance(detail, dict) else {}
    nom = detail.get("name") or detail.get("tool")
    if not nom:
        # les anciens « modifié » ne gardaient pas le nom : il est dans le libellé
        for sep in (" : ", ": "):
            if sep in (ev.label or ""):
                nom = ev.label.split(sep, 1)[1]
                break
    if not nom:
        return prefixe
    return f"{prefixe}{' : ' if lang == 'fr' else ': '}{nom}"


@changelog_bp.route('/api/recent-activity', methods=['GET'])
def get_recent_activity():
    """Retourne les 20 derniers événements depuis recent_events."""
    try:
        import json as _j
        from Code.models.models import RecentEvent, User

        events = (RecentEvent.query
                  .order_by(RecentEvent.created_at.desc())
                  .limit(20)
                  .all())

        # Cache user names
        user_cache = {}
        for ev in events:
            if ev.user_id and ev.user_id not in user_cache:
                u = User.query.get(ev.user_id)
                user_cache[ev.user_id] = (f"{u.first_name} {u.last_name}" if u else None)

        lang = _lang()
        items = []
        for ev in events:
            detail = None
            if ev.detail:
                try:
                    detail = _j.loads(ev.detail)
                except Exception:
                    pass
            if isinstance(detail, dict):
                for ch in detail.get("changes") or []:
                    if isinstance(ch, dict):
                        ch["field"] = _nom_champ(ch.get("field"), lang)
            items.append({
                "icon":        ev.icon,
                "label":       _libelle_evenement(ev, detail, lang),
                "type":        ev.event_type,
                "event_label": _event_kind(ev.event_type),
                "color":       _event_color(ev.event_type),
                "time":        _format_relative_time(ev.created_at),
                "date":        _format_date(ev.created_at),
                "user":        user_cache.get(ev.user_id),
                "detail":      detail,
            })

        return jsonify({"ok": True, "items": items, "empty": len(items) == 0})

    except Exception as e:
        return jsonify({"ok": False, "items": [], "error": str(e)})


@changelog_bp.route('/api/bienvenue/vue', methods=['POST'])
def bienvenue_vue():
    """« J'ai vu la fenêtre de bienvenue » — mémorisé sur le COMPTE.

    ⚠️ La signature n'est PAS reprise du navigateur : on écrit celle que le
    serveur calcule. Sinon n'importe quel appel pourrait faire taire la fenêtre
    pour des nouveautés que la personne n'a jamais vues — ou, à l'inverse,
    écrire une signature inventée qui la ferait revenir indéfiniment.
    """
    from Code.bienvenue import marquer_vue, signature_nouveautes
    from Code.permissions import current_user

    if current_user() is None:
        return jsonify({"ok": False, "error": "Non connecté"}), 401
    signature = signature_nouveautes()
    return jsonify({"ok": bool(marquer_vue(signature=signature)),
                    "signature": signature})


@changelog_bp.route('/api/bienvenue/profil', methods=['GET'])
def bienvenue_profil():
    """Vos rôles, vos niveaux et vos rendez-vous — pour la fenêtre d'accueil.

    ⚠️⚠️ Une route à part, et c'est la règle de `Code/bienvenue.py` : tout ce
    que la fenêtre rend se paie à CHAQUE page, puisque le gabarit la rend même
    fermée. `profil()` fait une dizaine de requêtes ; elle n'est donc appelée
    qu'à l'OUVERTURE, et la fenêtre s'affiche sans l'attendre.

    ⚠️ En GET, et sur SOI : il n'y a pas de `user_id` à passer. La fenêtre
    parle de la personne qui la lit, et rien d'autre.
    """
    from Code.bienvenue import profil
    from Code.permissions import current_user

    if current_user() is None:
        return jsonify({"ok": False, "error": "Non connecté"}), 401
    try:
        d = profil()
    except Exception as e:  # noqa: BLE001 — jamais bloquant pour la fenêtre
        return jsonify({"ok": False, "error": str(e)}), 200
    return jsonify(d or {"ok": False}), 200


@changelog_bp.route('/api/changelog', methods=['GET'])
def get_changelog():
    global _changelog_cache

    # 1. Lire le fichier curated en priorité absolue
    curated = _read_curated()
    if curated:
        return jsonify({'ok': True, **curated})

    # 2. Sinon : génération via OpenAI + cache
    commit_hash = _get_latest_commit_hash()
    cached = _changelog_cache.get(commit_hash)
    if cached and time.time() - cached['ts'] < 3600:
        return jsonify({'ok': True, **_servir(cached['data'])})

    commits = _get_recent_commits(30)
    data = (_generate_with_openai(commits) if commits else None) or _fallback_changelog()

    _changelog_cache = {commit_hash: {'ts': time.time(), 'data': data}}
    return jsonify({'ok': True, **_servir(data)})
