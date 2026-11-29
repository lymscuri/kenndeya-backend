"""
Tests du référentiel des numéros d'urgence par pays (apps/firstaid/emergency.py).

Invariant : sans paramètre `country`, les réponses sont celles d'avant (GN, 442), aux trois
champs ajoutés près (emergency_contacts, country, country_resolved).
"""

import json
import re

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from .emergency import DEFAULT_COUNTRY, EMERGENCY_CONTACTS, get_emergency, normalize_country
from .schema import ISOLATED_NUMBERS_RE, has_hardcoded_number
from .tests import _ClassifyMixin, _TmpProtocols, _replace_once, MAIN, REAL, STEP_EN, STEP_FR


class ReferentialTests(SimpleTestCase):
    """Fonctions pures : résolution et localisation."""

    def test_default_is_gn_442_not_resolved(self):
        data = get_emergency(None, 'fr')
        self.assertEqual(data['country'], 'GN')
        self.assertEqual(data['emergency_number'], '442')
        self.assertEqual(data['emergency_number'], str(settings.EMERGENCY_NUMBER))
        self.assertFalse(data['country_resolved'])
        self.assertEqual(DEFAULT_COUNTRY, 'GN')

    def test_gn_four_contacts_resolved(self):
        data = get_emergency('GN', 'fr')
        self.assertTrue(data['country_resolved'])
        self.assertEqual(data['emergency_number'], '442')
        self.assertEqual([c['number'] for c in data['emergency_contacts']], ['442', '18', '117', '115'])
        self.assertEqual([c['kind'] for c in data['emergency_contacts']],
                         ['emergency', 'fire_rescue', 'police', 'health_alert'])
        self.assertFalse(data['emergency_contacts'][0]['verified'])          # 442 : non confirmé
        self.assertTrue(all(c['verified'] for c in data['emergency_contacts'][1:]))
        self.assertTrue(all(c['source'] for c in data['emergency_contacts']))

    def test_et_907_unverified(self):
        data = get_emergency('ET', 'en')
        self.assertTrue(data['country_resolved'])
        self.assertEqual(data['country'], 'ET')
        self.assertEqual(data['emergency_number'], '907')
        self.assertEqual([c['number'] for c in data['emergency_contacts']], ['907', '939', '991'])
        self.assertTrue(all(c['verified'] is False for c in data['emergency_contacts']))

    def test_unknown_or_malformed_country_falls_back_to_gn(self):
        for value in ('xx', 'FR', '18', '', None, 'GNN', 'G', 12, ['GN'], ' et ', 'gn'):
            data = get_emergency(normalize_country(value), 'fr')
            if value in (' et ', 'gn'):            # normalisation : espaces et casse
                self.assertTrue(data['country_resolved'], value)
                continue
            self.assertEqual(data['country'], 'GN', value)
            self.assertEqual(data['emergency_number'], '442', value)
            self.assertFalse(data['country_resolved'], value)

    def test_labels_single_language(self):
        for country in EMERGENCY_CONTACTS:
            fr = get_emergency(country, 'fr')
            en = get_emergency(country, 'en')
            for c in fr['emergency_contacts'] + en['emergency_contacts']:
                self.assertIsInstance(c['label'], str)             # jamais un dict {fr, en}
            fr_labels = [c['label'] for c in fr['emergency_contacts']]
            en_labels = [c['label'] for c in en['emergency_contacts']]
            ref = EMERGENCY_CONTACTS[country]['contacts']
            self.assertEqual(fr_labels, [c['label']['fr'] for c in ref])
            self.assertEqual(en_labels, [c['label']['en'] for c in ref])
        with self.assertRaises(ValueError):
            get_emergency('GN', 'de')

    @override_settings(EMERGENCY_NUMBER='443')
    def test_env_emergency_number_overrides_gn_primary(self):
        data = get_emergency(None, 'fr')
        self.assertEqual(data['emergency_number'], '443')
        self.assertEqual(data['emergency_contacts'][0]['number'], '443')      # le contact « emergency » suit
        self.assertEqual(data['emergency_contacts'][1]['number'], '18')
        self.assertEqual(get_emergency('ET', 'fr')['emergency_number'], '907')   # ET non touché
        self.assertEqual(EMERGENCY_CONTACTS['GN']['primary'], '442')           # le défaut du code ne bouge pas


class HardcodedNumberRuleTests(SimpleTestCase):
    """schema.py : 18 / 907 / 939 / 991 interdits seulement comme numéro isolé."""

    def test_isolated_numbers_rejected(self):
        for text in ('Appelez le 18 maintenant.', 'call 18', 'appelez 18', 'Composez 18.', 'Call 907 now',
                     'Dial 991 immediately', 'Appelez-le au 18', 'Le 939', 'Call 112', 'Le 442'):
            self.assertTrue(has_hardcoded_number(text), text)

    def test_ages_and_durations_allowed(self):
        for text in ('Il a 18 ans.', '18 months', 'aged 18 or older', '18 compressions', 'Entre 18 et 20',
                     '18-second timer on 30-compression series', '(15 to 18 s)', '18 %', 'A-t-il 18 ans ?',
                     '9071', 'Appelez le {emergency_number}.'):
            self.assertFalse(has_hardcoded_number(text), text)
        self.assertIsNone(ISOLATED_NUMBERS_RE.search('18 ans'))

    def test_real_protocols_still_valid(self):
        from .loader import load_protocols
        self.assertEqual(sorted(load_protocols(REAL)), ['cardiac_arrest', 'severe_bleeding', 'unconscious_breathing'])

    def test_protocol_with_isolated_18_rejected(self):
        from .loader import load_protocols
        from .schema import ProtocolValidationError
        with _TmpProtocols() as d:
            _replace_once(d / MAIN, STEP_FR, '          fr: Appelez le 18 maintenant.\n')
            with self.assertRaises(ProtocolValidationError) as cm:
                load_protocols(d)
            self.assertIn("numéro d'urgence écrit en dur", str(cm.exception))
        with _TmpProtocols() as d:
            _replace_once(d / MAIN, STEP_EN, '          en: Wait 18 seconds, then check.\n')
            load_protocols(d)                                   # « 18 seconds » : autorisé


@override_settings(FIRSTAID_ALLOW_DRAFTS=True)
class EmergencyApiTests(_ClassifyMixin, SimpleTestCase):
    """Endpoints : meta/, protocols/:id/, classify/ avec et sans `country`."""

    META = '/api/v1/firstaid/meta/'
    DETAIL = '/api/v1/firstaid/protocols/unconscious_breathing/'
    NEW_KEYS = {'emergency_contacts', 'country', 'country_resolved'}

    def test_meta_without_country_unchanged_plus_three_fields(self):
        r = self.client.get(self.META, {'lang': 'fr'})
        self.assertEqual(r.status_code, 200)
        data = r.json()['data']
        self.assertEqual(data['emergency_number'], '442')
        self.assertEqual(data['country'], 'GN')
        self.assertFalse(data['country_resolved'])
        self.assertEqual(set(data), {'emergency_number', 'languages', 'protocol_count', 'lang'} | self.NEW_KEYS)
        self.assertEqual(len(data['emergency_contacts']), 4)

    def test_meta_country_gn_and_et(self):
        gn = self.client.get(self.META, {'lang': 'fr', 'country': 'GN'}).json()['data']
        self.assertEqual((gn['emergency_number'], gn['country'], gn['country_resolved']), ('442', 'GN', True))
        self.assertEqual(len(gn['emergency_contacts']), 4)
        et = self.client.get(self.META, {'lang': 'fr', 'country': 'ET'}).json()['data']
        self.assertEqual((et['emergency_number'], et['country'], et['country_resolved']), ('907', 'ET', True))
        self.assertTrue(all(c['verified'] is False for c in et['emergency_contacts']))
        for bad in ('xx', 'FR', '18'):
            d = self.client.get(self.META, {'lang': 'fr', 'country': bad}).json()['data']
            self.assertEqual((d['emergency_number'], d['country'], d['country_resolved']), ('442', 'GN', False), bad)

    def test_meta_etag_differs_between_gn_and_et(self):
        none_ = self.client.get(self.META, {'lang': 'fr'})
        gn = self.client.get(self.META, {'lang': 'fr', 'country': 'GN'})
        et = self.client.get(self.META, {'lang': 'fr', 'country': 'ET'})
        self.assertNotEqual(none_['ETag'], gn['ETag'])          # country_resolved diffère → ETag différent
        self.assertNotEqual(gn['ETag'], et['ETag'])
        again = self.client.get(self.META, {'lang': 'fr', 'country': 'ET'}, HTTP_IF_NONE_MATCH=gn['ETag'])
        self.assertEqual(again.status_code, 200)                # l'ETag GN ne vaut pas pour ET
        # idem pour le détail d'un protocole
        d_gn = self.client.get(self.DETAIL, {'lang': 'fr', 'country': 'GN'})
        d_et = self.client.get(self.DETAIL, {'lang': 'fr', 'country': 'ET'})
        self.assertNotEqual(d_gn['ETag'], d_et['ETag'])

    def test_labels_all_fr_or_all_en(self):
        fr_words = re.compile(r"Numéro d'urgence|Protection civile|Ligne santé|Pompiers|Ambulance")
        for country in ('GN', 'ET'):
            fr = self.client.get(self.META, {'lang': 'fr', 'country': country}).json()['data']
            en = self.client.get(self.META, {'lang': 'en', 'country': country}).json()['data']
            ref = EMERGENCY_CONTACTS[country]['contacts']
            self.assertEqual([c['label'] for c in fr['emergency_contacts']], [c['label']['fr'] for c in ref])
            self.assertEqual([c['label'] for c in en['emergency_contacts']], [c['label']['en'] for c in ref])
            raw_en = json.dumps(en['emergency_contacts'], ensure_ascii=False)
            self.assertNotIn('Sapeurs', raw_en)
            self.assertNotIn('Fire', json.dumps([c['label'] for c in fr['emergency_contacts']]))
            self.assertTrue(fr_words.search(json.dumps([c['label'] for c in fr['emergency_contacts']], ensure_ascii=False)))

    def test_detail_exposes_fields_and_placeholder_resolved_per_country(self):
        base = self.client.get(self.DETAIL, {'lang': 'fr'}).json()['data']
        self.assertEqual(base['emergency_number'], '442')
        self.assertEqual(base['country'], 'GN')
        self.assertFalse(base['country_resolved'])
        self.assertTrue(self.NEW_KEYS <= set(base))
        with _TmpProtocols() as d:
            _replace_once(d / MAIN, STEP_FR, '          fr: Appelez le {emergency_number} maintenant.\n')
            _replace_once(d / MAIN, STEP_EN, '          en: Call {emergency_number} now.\n')
            from .loader import registry
            registry.load(d)
            et = self.client.get(self.DETAIL, {'lang': 'fr', 'country': 'ET'})
            self.assertEqual(et.status_code, 200)
            raw = json.dumps(et.json()['data']['action_blocks'], ensure_ascii=False)
            self.assertIn('Appelez le 907 maintenant.', raw)
            self.assertNotIn('442', raw)
            self.assertNotIn('{emergency_number}', raw)
            gn = self.client.get(self.DETAIL, {'lang': 'en'})
            self.assertIn('Call 442 now.', json.dumps(gn.json()['data']['action_blocks']))

    def test_classify_reads_country_from_body(self):
        out = ['{"scenario": "unconscious_breathing", "confidence": 0.9}']
        d = self.classify('il ne répond pas mais il respire', outputs=list(out)).json()['data']
        self.assertEqual((d['emergency_number'], d['country'], d['country_resolved']), ('442', 'GN', False))
        d = self.classify('il ne répond pas mais il respire', outputs=list(out), country='ET').json()['data']
        self.assertEqual((d['emergency_number'], d['country'], d['country_resolved']), ('907', 'ET', True))
        self.assertEqual(len(d['emergency_contacts']), 3)
        d = self.classify('il ne répond pas mais il respire', outputs=list(out), country='zz').json()['data']
        self.assertEqual((d['emergency_number'], d['country_resolved']), ('442', False))

    @override_settings(EMERGENCY_NUMBER='443')
    def test_env_override_reaches_meta(self):
        data = self.client.get(self.META, {'lang': 'fr'}).json()['data']
        self.assertEqual(data['emergency_number'], '443')
        self.assertEqual(data['emergency_contacts'][0]['number'], '443')
