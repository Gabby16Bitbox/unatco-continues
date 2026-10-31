import base64
import copy
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

HERE=Path(__file__).resolve().parent
PACKAGE=HERE.parent if (HERE.parent/'install_portable.py').exists() else HERE.parent/'staged'
sys.path.insert(0,str(PACKAGE))
SOURCE=Path(os.environ.get('UC_INSTALLER_SOURCE_ROOT',HERE.parents[1]))
import install_portable as installer
spec=importlib.util.spec_from_file_location('original_mappatch',str(SOURCE/'tools/mappatch.py'))
mappatch=importlib.util.module_from_spec(spec);spec.loader.exec_module(mappatch)

class PortableTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=HERE)
        self.root=Path(self.temp.name)
        self.payload=self.root/'payload';self.payload.mkdir()
        self.game=self.root/'Gáme with spaces';self.system=self.game/'system';self.system.mkdir(parents=True)
        self.maps=self.game/'maps';self.maps.mkdir()
        (self.system/'deusex.exe').write_bytes(b'not executable, test fixture')
        self.ini=b'[Engine.Engine]\r\nInput=Extension.InputExt\r\n[Core.System]\r\nPaths=..\\System\\*.u\r\nPaths=..\\Maps\\*.dx\r\n'
        self.user=b'[Engine.Input]\r\nAliases[0]=(Command="Fire",Alias=Fire)\r\nAliases[1]=(Command="",Alias=None)\r\nAliases[2]=(Command="",Alias=None)\r\nAliases[3]=(Command="",Alias=None)\r\nhome=\r\n[Other]\r\nKeep=1\r\n'
        self.cfg=self.system
        self.write_config(self.cfg)
        self.source=b'a'*64+b'base map data'*32
        (self.maps/'TESTMAP.DX').write_bytes(self.source)
        self.expected=b'modified header'+self.source+b'new end'
        pf=self.payload/'TestMap.ucpatch';pf.write_bytes(mappatch.make(self.expected,[('TestMap.dx',self.source)]))
        core=self.payload/'UnatcoContinues.u';core.write_bytes(b'fixture package')
        self.manifest={'schema':1,'version':'0.1.1','target':'vanilla','packages':[{'name':core.name,'source':core.name,'sha256':installer.sha(core.read_bytes())}],
                       'patches':[{'name':'TestMap.dx','source':pf.name,'sha256':installer.sha(pf.read_bytes())}]}
        self.write_manifest()
        self.closed=patch.object(installer,'running_game',return_value=False);self.closed.start()
    def tearDown(self):
        self.closed.stop();self.temp.cleanup()
    def write_manifest(self):
        (self.payload/'manifest.json').write_text(json.dumps(self.manifest),'utf-8')
    def write_config(self,directory):
        directory.mkdir(parents=True,exist_ok=True)
        (directory/'DeusEx.ini').write_bytes(self.ini)
        (directory/'User.ini').write_bytes(self.user)
    def install(self,**kwargs):
        installer.install(self.payload,self.game,config_dir=self.cfg,**kwargs)
    def test_install_original_and_uninstall_byte_exact(self):
        self.install()
        self.assertEqual((self.game/'UnatcoMaps/TestMap.dx').read_bytes(),self.expected)
        self.assertEqual((self.maps/'TESTMAP.DX').read_bytes(),self.source)
        ini=(self.cfg/'DeusEx.ini').read_text()
        self.assertIn('Paths=..\\UnatcoMaps\\*.dx',ini);self.assertIn('Paths=..\\UnatcoMaps\\*.u',ini)
        user=(self.cfg/'User.ini').read_text()
        self.assertIn('[Extension.InputExt]',user)
        self.assertIn('Home=exec unatco.txt',user)
        self.assertIn('exec unatcostart.txt',user)
        self.assertIn('summon UnatcoContinues.UCCampaign',(self.system/'unatcostart.txt').read_text())
        installer.uninstall(self.game,'vanilla')
        self.assertEqual((self.cfg/'DeusEx.ini').read_bytes(),self.ini)
        self.assertEqual((self.cfg/'User.ini').read_bytes(),self.user)
        self.assertFalse((self.game/'UnatcoMaps/TestMap.dx').exists())
    def test_documents_profile_and_actual_casing(self):
        self.cfg=self.root/'prefix/drive_c/users/steamuser/My Documents/Deus Ex/system'
        self.write_config(self.cfg)
        (self.system/'DeusExe.u').write_bytes(b'fixture')
        with patch.object(installer,'documents',return_value=[]):
            self.assertEqual(installer.config_candidates(self.game,'vanilla',self.root/'prefix')[0],self.cfg)
        self.install()
        self.assertEqual((self.system/'DeusEx.ini').read_bytes(),self.ini)
        self.assertIn(b'UnatcoMaps',(self.cfg/'DeusEx.ini').read_bytes())
    def test_partial_search_path_repaired(self):
        (self.cfg/'DeusEx.ini').write_bytes(self.ini.replace(b'[Core.System]\r\n',b'[Core.System]\r\nPaths=..\\UnatcoMaps\\*.dx\r\n'))
        self.install()
        self.assertIn(b'Paths=..\\UnatcoMaps\\*.u',(self.cfg/'DeusEx.ini').read_bytes())
    def test_custom_home_and_controls_preserved(self):
        self.user=self.user.replace(b'home=\r\n',b'home=CenterView\r\n')
        self.write_config(self.cfg);self.install()
        text=(self.cfg/'User.ini').read_text()
        self.assertEqual(text.count('home=CenterView'),2)
        self.assertIn('Aliases[0]=(Command="Fire",Alias=Fire)',text)
    def test_idempotent_reinstall_and_restoration(self):
        self.install();before=(self.cfg/'User.ini').read_bytes()
        self.install();self.assertEqual(before,(self.cfg/'User.ini').read_bytes())
        installer.uninstall(self.game,'vanilla')
        self.assertEqual((self.cfg/'User.ini').read_bytes(),self.user)
    def test_edited_config_and_map_preserved_on_uninstall(self):
        self.install()
        ini=self.cfg/'DeusEx.ini';ini.write_bytes(ini.read_bytes()+b'[User.Edits]\r\nBrightness=0.7\r\n')
        user=self.cfg/'User.ini';user.write_bytes(user.read_bytes()+b'[User.Edits]\r\nSensitivity=4\r\n')
        mapfile=self.game/'UnatcoMaps/TestMap.dx';mapfile.write_bytes(b'user edited map')
        installer.uninstall(self.game,'vanilla')
        self.assertIn(b'Brightness=0.7',ini.read_bytes());self.assertNotIn(b'UnatcoMaps',ini.read_bytes())
        self.assertIn(b'Sensitivity=4',user.read_bytes());self.assertNotIn(b'exec unatco',user.read_bytes())
        self.assertEqual(mapfile.read_bytes(),b'user edited map')
    def test_wrong_original_fails_before_changes(self):
        (self.maps/'TESTMAP.DX').write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'differs'):self.install()
        self.assertFalse((self.game/'UnatcoMaps').exists())
        self.assertEqual((self.cfg/'User.ini').read_bytes(),self.user)
    def test_bad_payload_hash_before_changes(self):
        (self.payload/'UnatcoContinues.u').write_bytes(b'damaged')
        with self.assertRaisesRegex(ValueError,'verification'):self.install()
        self.assertFalse((self.game/'UnatcoMaps').exists())
    def test_check_is_read_only(self):
        self.install(check=True)
        self.assertFalse((self.game/'UnatcoMaps').exists())
    def test_running_game_refused(self):
        with patch.object(installer,'running_game',return_value=True):
            with self.assertRaisesRegex(ValueError,'Close'):self.install()
        self.assertFalse((self.game/'UnatcoMaps').exists())
    def test_transaction_rolls_back_and_unlocks(self):
        original=installer.atomic;failed=False
        def failing(path,data):
            nonlocal failed
            if path.name=='User.ini' and not failed:
                failed=True;raise OSError('injected disk failure')
            original(path,data)
        with patch.object(installer,'atomic',side_effect=failing):
            with self.assertRaisesRegex(OSError,'injected'):self.install()
        self.assertEqual((self.cfg/'DeusEx.ini').read_bytes(),self.ini)
        self.assertFalse((self.system/'unatcostart.txt').exists())
        self.assertFalse((self.game/'UnatcoMaps/.installer.lock').exists())
        self.assertFalse((self.game/'UnatcoMaps/TestMap.dx').exists())
        self.install()
    def test_edited_map_blocks_reinstall_before_writes(self):
        self.install();mapfile=self.game/'UnatcoMaps/TestMap.dx';mapfile.write_bytes(b'user work')
        with self.assertRaisesRegex(ValueError,'edited'):self.install()
        self.assertFalse((self.game/'UnatcoMaps/.installer.lock').exists())
        self.assertEqual(mapfile.read_bytes(),b'user work')
    def test_patch_names_cannot_escape(self):
        patchfile=mappatch.make(b'result',[('../escape.dx',self.source)])
        with self.assertRaisesRegex(ValueError,'Invalid file name'):installer.patch_map(patchfile,self.maps)
    def test_manifest_paths_cannot_escape(self):
        self.manifest['packages'][0]['source']='../UnatcoContinues.u';self.write_manifest()
        with self.assertRaises(ValueError):self.install()
    def test_legacy_encoding_preserved(self):
        self.ini+=b'[French]\r\nName=Fran\xe7ois\r\n';self.write_config(self.cfg)
        self.install();self.assertIn(b'Fran\xe7ois',(self.cfg/'DeusEx.ini').read_bytes())
        installer.uninstall(self.game,'vanilla');self.assertEqual((self.cfg/'DeusEx.ini').read_bytes(),self.ini)
    def test_revision_launch_paths_and_restore(self):
        self.manifest['target']='revision';self.write_manifest()
        (self.system/'deusex.exe').rename(self.system/'Revision.exe')
        (self.cfg/'DeusEx.ini').rename(self.cfg/'Revision.ini')
        (self.cfg/'User.ini').rename(self.cfg/'RevisionUser.ini')
        self.install()
        text=(self.cfg/'Revision.ini').read_text()
        self.assertIn('[RevisionInternal.LaunchSystem]',text)
        self.assertEqual(text.count('Paths=..\\UnatcoMaps\\*.u'),2)
        installer.uninstall(self.game,'revision')
        self.assertEqual((self.cfg/'Revision.ini').read_bytes(),self.ini)
        self.assertEqual((self.cfg/'RevisionUser.ini').read_bytes(),self.user)
    def test_existing_command_restored(self):
        command=self.system/'unatco.txt';command.write_bytes(b'user script')
        self.install();installer.uninstall(self.game,'vanilla')
        self.assertEqual(command.read_bytes(),b'user script')

if __name__=='__main__':unittest.main()
