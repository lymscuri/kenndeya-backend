"""
Référentiel des numéros d'urgence par pays.

Règles :
- La valeur servie SANS paramètre `country` est inchangée : primary de GN, c'est-à-dire
  settings.EMERGENCY_NUMBER (défaut historique « 442 »). Si la variable d'environnement
  EMERGENCY_NUMBER est définie, elle remplace le primary de GN (et le contact du même numéro) ;
  le défaut dans le code reste « 442 ».
- `country` vient du paramètre de requête (GET) ou du champ JSON (POST), normalisé en deux
  lettres majuscules ; accepté seulement s'il vaut ^[A-Z]{2}$ ET figure dans le référentiel,
  sinon retour au pays par défaut avec `country_resolved: False`.
- Les libellés passent par la même logique que `Protocol.localized(lang)` : la réponse est
  entièrement en fr ou entièrement en en, jamais mélangée.
- `verified: False` signale un numéro non confirmé auprès d'une source officielle ; `source`
  trace la provenance pour le relecteur. Voir DECISIONS.md « Numéros d'urgence par pays ».
"""

from __future__ import annotations

import re
from typing import Any

from django.conf import settings

from .schema import LANGS

DEFAULT_COUNTRY = 'GN'
DEFAULT_PRIMARY = '442'            # défaut historique Kendeya, repris par settings.EMERGENCY_NUMBER
COUNTRY_RE = re.compile(r'^[A-Z]{2}$')

EMERGENCY_CONTACTS: dict[str, dict[str, Any]] = {
    'GN': {
        'primary': DEFAULT_PRIMARY,
        'contacts': [
            {'number': '442', 'kind': 'emergency',
             'label': {'fr': "Numéro d'urgence", 'en': 'Emergency number'},
             'verified': False,
             'source': "valeur historique Kendeya — à confirmer auprès de l'ARPT / Protection civile avant production"},
            {'number': '18', 'kind': 'fire_rescue',
             'label': {'fr': 'Protection civile / Sapeurs-pompiers', 'en': 'Civil protection / Fire & rescue'},
             'verified': True, 'source': 'Protection civile de Guinée, 2024'},
            {'number': '117', 'kind': 'police',
             'label': {'fr': 'Police', 'en': 'Police'},
             'verified': True, 'source': 'OSAC 2024'},
            {'number': '115', 'kind': 'health_alert',
             'label': {'fr': 'Ligne santé ANSS (alertes sanitaires)', 'en': 'ANSS health alert line'},
             'verified': True, 'source': 'ANSS'},
        ],
    },
    'ET': {
        'primary': '907',
        'contacts': [
            {'number': '907', 'kind': 'ambulance',
             'label': {'fr': 'Ambulance', 'en': 'Ambulance'},
             'verified': False, 'source': 'à confirmer'},
            {'number': '939', 'kind': 'fire_rescue',
             'label': {'fr': 'Pompiers', 'en': 'Fire brigade'},
             'verified': False, 'source': 'à confirmer'},
            {'number': '991', 'kind': 'police',
             'label': {'fr': 'Police', 'en': 'Police'},
             'verified': False, 'source': 'à confirmer'},
        ],
    },
}


def normalize_country(value: Any) -> str | None:
    """Code ISO2 connu du référentiel, ou None (absent, mal formé, inconnu)."""
    if not isinstance(value, str):
        return None
    code = value.strip().upper()
    if not COUNTRY_RE.match(code) or code not in EMERGENCY_CONTACTS:
        return None
    return code


def resolve_country(request) -> str | None:
    """
    Pays demandé : paramètre de requête `country` (GET) ou champ `country` du corps JSON (POST).
    Retourne le code validé, ou None quand il faut retomber sur DEFAULT_COUNTRY
    (get_emergency(None) rend alors `country_resolved: False`).
    """
    value = request.query_params.get('country')
    if value is None and request.method not in ('GET', 'HEAD'):
        body = getattr(request, 'data', None)
        if isinstance(body, dict):
            value = body.get('country')
    return normalize_country(value)


def primary_number(country: str) -> str:
    """Numéro principal du pays ; pour GN, settings.EMERGENCY_NUMBER (comportement historique)."""
    entry = EMERGENCY_CONTACTS[country]
    if country == DEFAULT_COUNTRY:
        return str(getattr(settings, 'EMERGENCY_NUMBER', DEFAULT_PRIMARY) or DEFAULT_PRIMARY)
    return str(entry['primary'])


def get_emergency(country: str | None, lang: str) -> dict[str, Any]:
    """
    {country, emergency_number, emergency_contacts, country_resolved} dans UNE seule langue.
    `country` None ou inconnu → DEFAULT_COUNTRY et country_resolved False.
    """
    if lang not in LANGS:
        raise ValueError(f"langue non supportée : {lang!r} (attendu 'fr' ou 'en')")
    resolved = country in EMERGENCY_CONTACTS
    code = country if resolved else DEFAULT_COUNTRY
    entry = EMERGENCY_CONTACTS[code]
    primary = primary_number(code)
    contacts = []
    for c in entry['contacts']:
        number = str(c['number'])
        if number == str(entry['primary']):
            number = primary                      # suit l'éventuelle surcharge EMERGENCY_NUMBER
        contacts.append({
            'number': number,
            'kind': c['kind'],
            'label': c['label'][lang],
            'verified': bool(c['verified']),
            'source': c['source'],
        })
    return {
        'country': code,
        'emergency_number': primary,
        'emergency_contacts': contacts,
        'country_resolved': resolved,
    }


def fill_emergency_number(value: Any, number: str, placeholder: str) -> Any:
    """Remplace récursivement le placeholder {emergency_number} dans une vue localisée."""
    if isinstance(value, str):
        return value.replace(placeholder, number) if placeholder in value else value
    if isinstance(value, dict):
        return {k: fill_emergency_number(v, number, placeholder) for k, v in value.items()}
    if isinstance(value, list):
        return [fill_emergency_number(v, number, placeholder) for v in value]
    return value
