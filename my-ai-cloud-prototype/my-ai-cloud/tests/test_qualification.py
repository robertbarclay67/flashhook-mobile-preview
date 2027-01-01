"""Installed-version metadata never grants execution."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import discovery
import qualification as q

class QualificationTests(unittest.TestCase):
    def test_debian_evidence_for_arm64_only_installed(self):
        sample = ('ffmpeg:arm64\t7:7.1.2-2\tii \n'
                  'libreoffice-core\t24.2.0\trc \nsecret\t1.2\tii \n')
        self.assertEqual(q.parse_rows(sample,'dpkg',{'ffmpeg','libreoffice'}),
                         {'ffmpeg':dict(version='7:7.1.2-2',source='dpkg')})

    def test_rpm_evidence_for_bc250(self):
        sample = ('ffmpeg-free\t7.1.2-3.fc45\n'
                  'ollama-base\t0.24.0-4.fc45\nlibreoffice-core\t26.8.1-2.fc45\n')
        evidence = q.parse_rows(sample,'rpm',{'ffmpeg','ollama','libreoffice'})
        self.assertEqual(evidence['ffmpeg']['version'],'7.1.2-3.fc45')
        self.assertEqual(evidence['ollama']['source'],'rpm')
        self.assertEqual(len(evidence),3)

    def test_ambiguous_or_untrusted_metadata_is_not_reported(self):
        self.assertEqual(q.parse_rows('ffmpeg\t7.1\nffmpeg-free\t7.2\n','rpm',{'ffmpeg'}),{})
        for version in ('C:/private','1.2<script>','1.2\nsecret','1.2 '+('a'*90),None):
            self.assertIsNone(q.sanitize_evidence(dict(version=version,source='rpm')))
        self.assertIsNone(q.sanitize_evidence(dict(version='1.2',source='arbitrary')))
        self.assertEqual(q.parse_rows('x'*66000,'rpm',{'ffmpeg'}),{})

    def test_fixed_native_package_query_only(self):
        with patch.object(q,'sys',SimpleNamespace(platform='linux')), \
             patch.object(q,'os',SimpleNamespace(name='posix',environ={})), \
             patch.object(q,'Path',return_value=SimpleNamespace(is_file=lambda:True)), \
             patch.object(q.subprocess,'run',return_value=SimpleNamespace(stdout='ffmpeg\t7.1\tii \n')) as run:
            evidence = q.installed_versions({'ffmpeg',';dangerous','https://example.org'})
        self.assertEqual(evidence,{'ffmpeg':dict(source='dpkg',version='7.1')})
        args, kwargs=run.call_args
        self.assertEqual(args[0][0],'/usr/bin/dpkg-query')
        self.assertEqual(args[0][-2:],['ffmpeg','ffmpeg-free'])
        self.assertNotIn('shell',kwargs)
        self.assertEqual(kwargs['timeout'],4)

    def test_windows_registration_versions_and_presence(self):
        registry=Mock(HKEY_LOCAL_MACHINE=1,HKEY_CURRENT_USER=2,KEY_WOW64_64KEY=4,KEY_WOW64_32KEY=8,KEY_READ=16)
        root,entry=Mock(),Mock()
        root.__enter__=Mock(return_value=root);root.__exit__=Mock(return_value=False)
        entry.__enter__=Mock(return_value=entry);entry.__exit__=Mock(return_value=False)
        registry.OpenKey.side_effect=lambda base,*args: entry if base is root else root
        registry.QueryInfoKey.return_value=(1,0,0)
        registry.EnumKey.return_value='fixture'
        registry.QueryValueEx.side_effect=lambda key,name: ('Blender 4.5' if name=='DisplayName' else '4.5.2',0)
        ev={}
        with patch.dict('sys.modules',winreg=registry):
            self.assertEqual(discovery._windows_installed(ev),{'blender'})
        self.assertEqual(ev,{'blender':dict(version='4.5.2',source='windows-registry')})

    def test_private_bounded_evidence_does_not_add_compatibility_or_grants(self):
        raw=discovery.fixture('laptop')
        raw['tools']['blender']=dict(detected=True,compatible=True,available=True,shared=True,
              versionEvidence=dict(version='4.5.2',source='windows-registry',path='private'))
        raw['tools']['ffmpeg']=dict(detected=False,versionEvidence=dict(version='7.1',source='rpm'))
        result=discovery.describe(raw,['blender'],['blender'])['tools']
        self.assertEqual(result['blender'], dict(detected=True,compatible=False,shared=False,available=False,
               versionEvidence=dict(version='4.5.2',source='windows-registry')))
        self.assertNotIn('versionEvidence',result['ffmpeg'])
