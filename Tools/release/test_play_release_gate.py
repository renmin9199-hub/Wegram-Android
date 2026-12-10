import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree as ET

from verify_aab import (ANDROID, PACKAGE, PLAY_BLOCKED_PERMISSIONS, PLAY_PACKAGE, SIGNER,
                        checked_play_network_security, confirm_component_isolation, confirm_play_firebase,
                        confirm_play_manifest, verify)


class PlayReleaseGateTests(unittest.TestCase):
    def play_manifest(self):
        root = ET.Element('manifest', {'package': PLAY_PACKAGE})
        application = ET.SubElement(root, 'application', {
            ANDROID + 'largeHeap': 'false',
            ANDROID + 'networkSecurityConfig': '@xml/wegram_play_network_security_config',
            ANDROID + 'usesCleartextTraffic': 'false',
        })
        maps = ET.SubElement(application, 'meta-data', {
            ANDROID + 'name': 'com.google.android.maps.v2.API_KEY',
            ANDROID + 'value': 'fixture-map-value',
        })
        return root, application, maps

    def test_overlay_removes_the_permissions_and_service_checked_in_artifacts(self):
        repo = Path(__file__).resolve().parents[2]
        overlay = ET.parse(repo / 'TMessagesProj_App/src/playRelease/AndroidManifest.xml').getroot()
        tools_node = '{http://schemas.android.com/tools}node'
        removed = {node.get(ANDROID + 'name') for node in overlay.findall('uses-permission')
                   if node.get(tools_node) == 'remove'}
        self.assertEqual(removed, PLAY_BLOCKED_PERMISSIONS)
        service = overlay.find('./application/service')
        self.assertEqual(service.get(tools_node), 'remove')
        self.assertEqual(service.get(ANDROID + 'name'), 'org.telegram.messenger.NotificationsService')
        self.assertEqual(overlay.find('./application/meta-data').get(ANDROID + 'value'), '${wegramMapsKey}')
        overlay_app = overlay.find('application')
        for attribute in ('largeHeap', 'usesCleartextTraffic'):
            self.assertEqual(overlay_app.get(ANDROID + attribute), 'false')
        name = overlay_app.get(ANDROID + 'networkSecurityConfig').split('/')[-1]
        config = ET.parse(repo / f'TMessagesProj_App/src/playRelease/res/xml/{name}.xml').getroot()
        self.assertEqual(config.tag, 'network-security-config')
        self.assertEqual([child.tag for child in config], ['base-config'])
        self.assertEqual(config[0].get('cleartextTrafficPermitted'), 'false')
        query = overlay.find('./queries/intent')
        self.assertEqual(query.get(tools_node), 'remove')
        self.assertEqual(query.find('data').get(ANDROID + 'scheme'), 'ton')

    def test_play_rejects_ton_app_discovery(self):
        root, _, _ = self.play_manifest()
        query = ET.SubElement(ET.SubElement(root, 'queries'), 'intent')
        ET.SubElement(query, 'data', {ANDROID + 'scheme': 'ton'})
        with self.assertRaisesRegex(ValueError, 'TON wallet app discovery'):
            confirm_play_manifest(root, base=False)
        root.set('package', PACKAGE)
        confirm_play_manifest(root, base=False)

    def test_play_manifest_rejects_excluded_permission_and_push_service(self):
        root, application, _ = self.play_manifest()
        confirm_play_manifest(root, base=True)
        permission = ET.SubElement(root, 'uses-permission-sdk-23', {
            ANDROID + 'name': 'android.permission.REQUEST_INSTALL_PACKAGES',
        })
        with self.assertRaisesRegex(ValueError, 'excluded permissions'):
            confirm_play_manifest(root, base=False)
        root.remove(permission)
        ET.SubElement(application, 'service', {ANDROID + 'name': '.NotificationsService'})
        with self.assertRaisesRegex(ValueError, 'legacy push service'):
            confirm_play_manifest(root, base=True)
        root.set('package', PACKAGE)
        confirm_play_manifest(root, base=True)

    def test_play_only_validates_resolved_maps_in_base_apk(self):
        root, application, maps = self.play_manifest()
        maps.set(ANDROID + 'value', '${wegramMapsKey}')
        with self.assertRaisesRegex(ValueError, 'resolved Maps API key'):
            confirm_play_manifest(root, base=True)
        application.remove(maps)
        confirm_play_manifest(root, base=False)

    def test_play_manifest_requires_restricted_heap_and_cleartext(self):
        for attribute in ('largeHeap', 'usesCleartextTraffic', 'networkSecurityConfig'):
            with self.subTest(attribute=attribute):
                root, application, _ = self.play_manifest()
                del application.attrib[ANDROID + attribute]
                with self.assertRaisesRegex(ValueError, 'Google Play manifest'):
                    confirm_play_manifest(root, base=True)
                root.set('package', PACKAGE)
                confirm_play_manifest(root, base=True)

    def test_play_rejects_cleartext_exceptions_in_packaged_resource(self):
        root, _, _ = self.play_manifest()
        filename = 'res/xml/wegram_play_network_security_config.xml'
        dump = ('    resource 0x7f120001 xml/wegram_play_network_security_config\n'
                f'        () (file) {filename} type=XML\n')
        tag = 'network-security-config'
        secure_config = '<base-config cleartextTrafficPermitted="false" />'
        for config in (secure_config, secure_config.replace('false', 'true'),
                       secure_config + '<domain-config cleartextTrafficPermitted="true" />'):
            with self.subTest(config=config):
                with patch('verify_aab.apk_xml', return_value=ET.fromstring(f'<{tag}>{config}</{tag}>')):
                    if config == secure_config:
                        self.assertEqual(checked_play_network_security(None, None, root, dump), [filename])
                    else:
                        with self.assertRaisesRegex(ValueError, 'does not deny all cleartext'):
                            checked_play_network_security(None, None, root, dump)

    def test_play_does_not_reuse_the_website_provider_authority(self):
        root, application, _ = self.play_manifest()
        ET.SubElement(application, 'provider', {ANDROID + 'authorities': PACKAGE + '.firebaseinitprovider'})
        with self.assertRaisesRegex(ValueError, 'website Beta provider authority'):
            confirm_play_manifest(root, base=True)

    def test_play_only_validates_packaged_firebase_resources(self):
        resources = ('    resource 0x7f120003 string/google_app_id\n        () "1:123:android:decaf"\n'
                     '    resource 0x7f120004 string/gcm_defaultSenderId\n        () "123"\n')
        confirm_play_firebase(resources, PLAY_PACKAGE)
        with self.assertRaisesRegex(ValueError, 'gcm_defaultSenderId'):
            confirm_play_firebase(resources.replace('"123"', '"unconfigured"'), PLAY_PACKAGE)
        confirm_play_firebase('', PACKAGE)

    def test_play_requires_explicit_signers_and_rejects_website_upgrade_baseline(self):
        args = SimpleNamespace(expected_package=PLAY_PACKAGE, expected_bundle_signer=None,
                               expected_apk_signer=None, build_tools=Path('.'), prior_apk=Path('website-beta.apk'))
        with self.assertRaisesRegex(ValueError, 'Specify both'):
            verify(args, {})
        args.expected_bundle_signer = SIGNER
        args.expected_apk_signer = 'a' * 64
        with self.assertRaisesRegex(ValueError, 'different package'):
            verify(args, {})

    def test_website_mode_keeps_existing_default_signers(self):
        args = SimpleNamespace(expected_package=PACKAGE, expected_bundle_signer=None, expected_apk_signer=None,
                               allow_local_test_signer=False, build_tools=Path('.'), prior_apk=None)
        with self.assertRaisesRegex(ValueError, 'previous public APK'):
            verify(args, {})
        self.assertEqual((args.expected_bundle_signer, args.expected_apk_signer), (SIGNER, SIGNER))

    def test_manifest_compatibility_mode_is_not_a_substitute_for_alignment(self):
        root, application, _ = self.play_manifest()
        for disabled in ('disabled', '64', '0x40'):
            application.set(ANDROID + 'pageSizeCompat', disabled)
            confirm_component_isolation(root)
        for enabled in ('enabled', 'true', '32', '0x20'):
            application.set(ANDROID + 'pageSizeCompat', enabled)
            with self.assertRaisesRegex(ValueError, 'compatibility mode'):
                confirm_component_isolation(root)


if __name__ == '__main__':
    unittest.main()
