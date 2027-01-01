"""Exercise the phone document through the same loopback server as classic."""

import unittest

import test_cloud
import test_private_pin


class PhoneRoutes(unittest.TestCase):
    request = test_cloud.HTTPTests.request
    setUp = test_cloud.HTTPTests.setUp
    tearDown = test_cloud.HTTPTests.tearDown

    def test_phone_assets_and_private_boundary(self):
        self.assertEqual(self.request('/')[2], self.request('/phone.html')[2])
        self.assertIn(b'id="phone"', self.request('/')[2])
        status, headers, director = self.request('/director.html')
        self.assertEqual(status, 200)
        self.assertIn(b'AI Director', director)
        self.assertIn(b'href="/#settings"', director)
        self.assertIn("script-src 'self'", headers['Content-Security-Policy'])
        self.assertEqual(self.request('/director.html', headers={'Host': 'wrong.test'})[0], 403)
        for file, mime in [('phone.html', 'text/html'), ('phone.js', 'text/javascript'),
                           ('phone.css', 'text/css'), ('phone-tug.svg', 'image/svg+xml')]:
            with self.subTest(file=file):
                status, headers, body = self.request('/' + file)
                self.assertEqual(status, 200)
                self.assertTrue(headers['Content-Type'].startswith(mime))
                self.assertIn("script-src 'self'", headers['Content-Security-Policy'])
                self.assertNotIn(b'test-cloud-passphrase', body)
                self.assertNotIn(b'fixture-secret', body)
                self.assertEqual(self.request('/' + file, headers={'Host': 'wrong.test'})[0], 403)
        document = self.request('/phone.html')[2]
        self.assertIn(b'Session passphrase', document)
        self.assertNotIn(b'inputmode="numeric"', document)
        self.assertEqual(self.request('/api/cloud/snapshot', {})[0], 401)
        self.assertEqual(self.request('/phone.html?token=test')[0], 400)


class PhonePIN(unittest.TestCase):
    request = test_cloud.HTTPTests.request
    setUp = test_private_pin.PrivatePIN.setUp
    tearDown = test_cloud.HTTPTests.tearDown

    def test_phone_template_uses_host_auth_mode(self):
        document = self.request('/')[2]
        self.assertEqual(document, self.request('/phone.html')[2])
        self.assertIn(b'4-digit PIN', self.request('/director.html')[2])
        self.assertIn(b'4-digit PIN', document)
        self.assertIn(b'inputmode="numeric"', document)
        self.assertIn(b'maxlength="4"', document)
        self.assertNotIn(b'0123', document)
        self.assertNotIn(b'Session passphrase', document)
