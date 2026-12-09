"""Preserve audited vendor rules when upstream introduces a same-name fleet."""
import json
from pathlib import Path
import tempfile
import unittest

from converters import ieee_vendors


class VendorFallbackTest(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.cache / 'oui.csv').write_text(
            'Assignment,Organization Name\nAABBCC,Example Devices\n'
            'DDEEFF,Example Devices\n', encoding='utf-8')
        self.config = self.cache / 'vendors.json'
        self.vendor = {
            'id': 'fleet-local', 'name': 'Example', 'org_patterns': ['^example devices$'],
            'name_globs': ['Example*'], 'augment_if_present': True,
        }

    def convert(self, *fleets):
        self.config.write_text(json.dumps([self.vendor]), encoding='utf-8')
        return ieee_vendors.convert(self.cache, self.config, {'fleets': list(fleets)})

    def test_existing_fleet_gets_only_missing_wifi_rules(self):
        new, augmented, _ = self.convert({
            'id': 'fleet-upstream', 'name': 'EXAMPLE', 'matchAny': True,
            'rules': [
                {'kind': 'OUI', 'text': 'aa:bb:cc', 'radio': 'WIFI'},
                {'kind': 'OUI', 'text': 'dd:ee:ff', 'radio': 'BLE'},
                {'kind': 'NAME_GLOB', 'text': 'EXAMPLE*', 'radio': 'BLE'},
            ],
        })
        self.assertFalse(new)
        self.assertEqual(
            [(r['kind'], r['text'], r['radio']) for r in augmented['fleet-upstream']],
            [('NAME_GLOB', 'Example*', 'WIFI'), ('OUI', 'DD:EE:FF', 'WIFI')],
        )

    def test_no_upstream_and_restrictive_upstream_keep_local_fallback(self):
        for fleets in [(), ({'id': 'fleet-upstream', 'name': 'Example',
                            'matchAny': False},)]:
            with self.subTest(fleets=fleets):
                new, augmented, _ = self.convert(*fleets)
                self.assertEqual([f['id'] for f in new], ['fleet-local'])
                self.assertFalse(augmented)

    def test_unspecified_vendor_keeps_existing_skip_behavior(self):
        self.vendor.pop('augment_if_present')
        new, augmented, stats = self.convert({'id': 'fleet-upstream', 'name': 'Example'})
        self.assertFalse(new)
        self.assertFalse(augmented)
        self.assertEqual(stats['skipped_existing_fleet'], ['Example'])


if __name__ == '__main__':
    unittest.main()
