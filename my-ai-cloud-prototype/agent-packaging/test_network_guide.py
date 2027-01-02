"""No live Tailscale invocation in onboarding preflight tests."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import onboard

class NetworkGuideTests(unittest.TestCase):
    def test_connected_never_changes_network(self):
        with patch.object(onboard,'tailscale_state',return_value='connected'), \
             patch.object(onboard.subprocess,'run') as run,patch('builtins.input') as prompt:
            self.assertTrue(onboard.guide_network())
            run.assert_not_called();prompt.assert_not_called()

    def test_missing_client_can_stop_without_install(self):
        with patch.object(onboard,'sys',SimpleNamespace(platform='linux')), \
             patch.object(onboard,'tailscale_state',return_value='not-installed'), \
             patch.object(onboard.subprocess,'run') as run,patch('builtins.input',return_value='n'):
            self.assertFalse(onboard.guide_network());run.assert_not_called()

    def test_sign_in_only_after_explicit_consent(self):
        with patch.object(onboard,'tailscale_state',side_effect=['sign-in-required','connected']), \
             patch.object(onboard,'tailscale_executable',return_value='/fixed/tailscale'), \
             patch.object(onboard.subprocess,'run') as run,patch('builtins.input',side_effect=['y','y']):
            self.assertTrue(onboard.guide_network())
            run.assert_called_once_with(['/fixed/tailscale','up','--timeout=120s'],check=False,shell=False,timeout=130)
        with patch.object(onboard,'tailscale_state',return_value='stopped'), \
             patch.object(onboard.subprocess,'run') as run,patch('builtins.input',side_effect=['n','n']):
            self.assertFalse(onboard.guide_network());run.assert_not_called()

    def test_readonly_status_does_not_expose_credentials(self):
        with patch.object(onboard,'tailscale_executable',return_value='/fixed/tailscale'), \
             patch.object(onboard.subprocess,'run') as run:
            for state,expected in [('NeedsLogin','sign-in-required'),('NeedsMachineAuth','approval-required'),('Stopped','stopped'),('Running','connected')]:
                data={'BackendState':state,'Self':{'Online':True},'AuthURL':'https://secret.example'}
                run.return_value=SimpleNamespace(returncode=0,stdout=json.dumps(data).encode())
                self.assertEqual(onboard.tailscale_state(),expected)
            self.assertEqual(run.call_args.args[0],['/fixed/tailscale','status','--json','--peers=false'])
