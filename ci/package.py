"""Stage, validate and zip only the installed Blender device application."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import shutil
import stat
import sys
import subprocess as sp
import zipfile

from macho import check, inspect, parts, MAGIC
from prepare_testflight import prepare
from inventory import MODULES, framework_markers, replacements
from native import exports, validate_module


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(buf)
    return digest.hexdigest()


def required(path):
    check(path.is_file() and path.stat().st_size > 0, f'Missing {path}')
    with path.open('rb') as f:
        check(not f.read(80).startswith(b'version https://git-lfs.github.com/spec/'), f'LFS pointer {path}')


def check_paths(root):
    for p in root.rglob('*'):
        if p.is_symlink():
            check(not os.path.isabs(os.readlink(p)) and root in p.resolve(strict=True).parents,
                  f'Unsafe symlink {p}')


def installed(manifest, stage):
    apps = set()
    for line in manifest.read_text().splitlines():
        p = Path(line)
        for parent in p.parents:
            if parent.name == 'Blender.app':
                apps.add(parent.resolve())
    check(apps == {(stage/'Blender.app').resolve()}, f'Unexpected installed app paths: {apps}')
    app = apps.pop()
    check(stage.resolve() in app.parents, 'Outside install prefix')
    check_paths(app)
    return app


def icon_and_notices(app, src, lib, runtime):
    plist = app/'Info.plist'
    info = plistlib.loads(plist.read_bytes())
    original = app/'Assets/blender_icon.icns'
    required(original)
    icons = []
    for edge in (76, 152, 167):
        name = f'Blender-{edge}.png'
        sp.run(['sips', '-s', 'format', 'png', '-z', str(edge), str(edge), original,
                '--out', app/name], check=True)
        icons.append(name)
    info.pop('CFBundleIconFile', None)
    icon_record = {'CFBundlePrimaryIcon': {'CFBundleIconFiles': icons}}
    info['CFBundleIcons~ipad'] = info['CFBundleIcons'] = icon_record
    plist.write_bytes(plistlib.dumps(info))
    notices = app/'Assets/text'
    required(notices/'license/license.md')
    for file in ('COPYING', 'AUTHORS', 'doc/license/GPL-license.txt', 'doc/license/GPL3-license.txt'):
        shutil.copy2(src/file, notices)
    for file in runtime.glob('*LICENSE*.txt'):
        shutil.copy2(file, notices/('runtime-'+file.name))
    for file in lib.rglob('*'):
        if file.is_file() and file.name.lower().startswith(('license', 'copying', 'notice')):
            dst = notices/'dependencies'/file.relative_to(lib)
            dst.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, dst)
    (notices/'Build.txt').write_text(
        'Unofficial Blender M5 build. Blender Foundation does not distribute this port.\n'
        'Build scripts and modifications\nhttps://github.com/sonya2play1-spec/Blender-M5/tree/'
        + os.environ['GITHUB_SHA'] + '\n' + (Path(os.environ['LOG'])/'dependencies.txt').read_text())


def pencil_settings(bundle):
    info = plistlib.loads((bundle/'Root.plist').read_bytes())
    toggles = {s['Key']: s for s in info['PreferenceSpecifiers'] if 'Key' in s}
    for key in ('M5PencilWithoutPressure', 'M5DisableFingerBrush'):
        spec = toggles[key]
        check(spec['Type'] == 'PSToggleSwitchSpecifier' and spec['DefaultValue'] is False,
              f'Invalid Pencil setting {key}')
    for lang in ('en', 'ru'):
        required(bundle/(lang+'.lproj')/'Root.strings')


def audio_imports(executable):
    symbols = set(sp.check_output(['xcrun', 'nm', '-uj', executable], text=True).splitlines())
    needed = {'_CMAudioClockCreate', '_CMTimebaseCreateWithSourceClock', '_AudioOutputUnitStart',
              '_OBJC_CLASS_$_AVAudioSession'}
    check(needed <= symbols, f'Missing device audio imports: {sorted(needed - symbols)}')
    check(not any(s.startswith('_CAClock') for s in symbols), 'Desktop CAClock in device executable')
    print(executable.name, 'imports', *sorted(needed))


def resources(app, minimum):
    info = plistlib.loads((app/'Info.plist').read_bytes())
    for key, value in {'CFBundleExecutable':'Blender', 'CFBundlePackageType':'APPL',
                       'CFBundleIdentifier':'org.sonya2play1.blender-m5',
                       'CFBundleShortVersionString':'5.1.2', 'CFBundleSupportedPlatforms':['iPhoneOS']}.items():
        check(info.get(key) == value, f'Invalid {key}: {info.get(key)}')
    check(re.fullmatch(r'\d+(\.\d+){0,2}', info['CFBundleVersion']), 'Invalid bundle version')
    check(parts(info['MinimumOSVersion']) == minimum and 2 in info['UIDeviceFamily'], 'OS or device family')
    check(isinstance(info['UILaunchScreen'], dict), 'Missing launch screen')
    scene = info['UIApplicationSceneManifest']['UISceneConfigurations']['UIWindowSceneSessionRoleApplication'][0]
    check(scene['UISceneDelegateClassName'] == 'IOSSceneDelegate', 'Missing iPad scene delegate')
    for icon in info['CFBundleIcons~ipad']['CFBundlePrimaryIcon']['CFBundleIconFiles']:
        required(app/icon)
    version = app/'Assets/5.1'
    pencil_settings(app/'Settings.bundle')
    check('wm.m5_pencil_test' in (version/'scripts/startup/bl_ui/space_topbar.py').read_text(),
          'Pencil test operator missing from the installed application')
    audio_imports(app/'Blender')
    for name in ('scripts/modules/bpy/__init__.py',
                 'scripts/startup/bl_app_templates_system/2D_Animation/startup.blend',
                 'datafiles/assets/brushes/essentials_brushes-gp_draw.blend',
                 'datafiles/assets/brushes/essentials_brushes-mesh_sculpt.blend',
                 'datafiles/locale/ru/LC_MESSAGES/blender.mo',
                 'datafiles/colormanagement/config.ocio', 'python/lib/python3.13/os.py',
                 'python/lib/python3.13/ssl.py', 'python/lib/python3.13/encodings/__init__.py',
                 'python/lib/python3.13/site-packages/numpy/__init__.py',
                 'python/lib/python3.13/site-packages/certifi-2025.4.26.dist-info/licenses/LICENSE'):
        required(version/name)
    pem = version/'python/lib/python3.13/site-packages/certifi/cacert.pem'
    check(sha(pem) == '2b7b1026f18a297e2148189ca0cbe7d3e7f9efc36f7231ccc2820a404feb5596', 'Wrong CA bundle')
    markers = framework_markers(version)
    for module in MODULES:
        marker = version/'python/lib/python3.13/site-packages/numpy'/(module+'.fwork')
        name = 'numpy.'+module.replace('/', '.')
        expected = f'Frameworks/{name}.framework/{name}'
        check(marker in markers and marker.read_text().strip() == expected, f'Wrong framework for {module}')
        binary = (app/marker.read_text().strip()).resolve(strict=True)
        check(app/'Frameworks' in binary.parents, f'Bad module {marker}')
        print(validate_module(binary, os.environ['IOS_MIN'], module, exports, packaged=True))
        check(binary.with_name(binary.name+'.origin').read_text().strip() == str(marker.relative_to(app)),
              'Invalid framework back-reference')
    required(app/'Frameworks/OpenImageDenoise_device_metal.framework/OpenImageDenoise_device_metal')


def audit_app(app, minimum):
    check_paths(app)
    exe = app/'Blender'
    check(os.access(exe, os.X_OK), 'Blender lost executable permissions')
    codes = {exe: 2}
    for fw in (app/'Frameworks').iterdir():
        check(fw.is_dir() and fw.suffix == '.framework' and not fw.is_symlink(), f'Unexpected {fw}')
        metadata = plistlib.loads((fw/'Info.plist').read_bytes())
        check(metadata['CFBundleExecutable'] == fw.stem and metadata['CFBundlePackageType'] == 'FMWK',
              f'Bad framework {fw}')
        binary = fw/fw.stem
        required(binary)
        binary.chmod(0o755)
        codes[binary] = 6
    check(len(codes) > 20, 'No runtime frameworks')
    for path in app.rglob('*'):
        if not path.is_file() or path in codes:
            continue
        check(path.suffix.lower() not in ('.a', '.o', '.dylib', '.so', '.mobileprovision',
              '.p12', '.key', '.entitlements') and path.name != 'embedded.mobileprovision',
              f'Unexpected build or signing material {path}')
        with path.open('rb') as file:
            head = file.read(64)
        check(head[:4] not in (MAGIC, b'\xca\xfe\xba\xbe', b'\xca\xfe\xba\xbf', b'\xce\xfa\xed\xfe',
                               b'\x7fELF') and not head.startswith(b'version https://git-lfs.'),
              f'Unexpected executable or LFS pointer {path}')
    for binary, kind in codes.items():
        meta = inspect(binary.read_bytes(), binary, minimum, (kind,))
        # Only private, fully resolved framework names remain. Old build paths are unnecessary.
        for rpath in set(meta['rpaths']):
            if rpath == '@executable_path/Frameworks':
                continue
            check(rpath.startswith(('/opt/', '/Users/runner/', '/private/var/', '@loader_path',
                                   '@executable_path/../lib', '/var/folders/')), f'Unexpected rpath {rpath}')
            sp.run(['xcrun', 'install_name_tool', '-delete_rpath', rpath, binary], check=True)
        # Drop stale linker-generated ad-hoc signatures before an independent owner signs the app.
        signed = sp.run(['codesign', '-d', binary], capture_output=True, text=True)
        if signed.returncode == 0:
            check('TeamIdentifier=' not in signed.stderr or 'TeamIdentifier=not set' in signed.stderr,
                  f'Unexpected signed input {binary}')
            sp.run(['codesign', '--remove-signature', binary], check=True)
        meta = inspect(binary.read_bytes(), binary, minimum, (kind,))
        if kind == 2:
            check(meta['min'] == minimum and '@executable_path/Frameworks' in meta['rpaths'], 'Bad executable')
        else:
            check(meta['id'] == ['@rpath/'+str(binary.relative_to(app/'Frameworks'))], f'Bad ID {binary}')
        check(set(meta['rpaths']) <= {'@executable_path/Frameworks'}, f'Unresolved rpath {binary}')
        for dep in meta['libraries']:
            if dep.startswith(('/usr/lib/', '/System/Library/Frameworks/')) and '..' not in PurePosixPath(dep).parts:
                continue
            check(dep.startswith('@rpath/') and (app/'Frameworks'/dep[7:]) in codes, f'{binary}: unresolved {dep}')
        print(binary.relative_to(app), meta)
    return len(codes)


def zip_check(archive, app):
    with zipfile.ZipFile(archive) as z:
        names = set()
        for item in z.infolist():
            name = PurePosixPath(item.filename)
            check(not name.is_absolute() and '..' not in name.parts and '\\' not in item.filename
                  and name.parts[:2] == ('Payload','Blender.app') and item.filename not in names,
                  f'Invalid archive entry {name}')
            names.add(item.filename)
            if stat.S_ISLNK(item.external_attr >> 16):
                target = z.read(item).decode()
                check(not os.path.isabs(target) and app in (app.parent.parent/name.parent/target).resolve(strict=True).parents,
                      f'Bad archived symlink {name}')
        check(z.getinfo('Payload/Blender.app/Blender').external_attr >> 16 & 0o111, 'ZIP lost execute bit')
        check(z.testzip() is None, 'CRC error')


def preflight(src, lib):
    ios = src/'release/ios/Blender.app'
    pencil_settings(ios/'Settings.bundle')
    for name in ('Info.plist', 'PkgInfo', 'Main.storyboard', 'Assets/blender_icon.icns'):
        required(ios/name)
    info = plistlib.loads((ios/'Info.plist').read_bytes())
    check(info['CFBundleExecutable'] == 'Blender' and
          info['CFBundleIdentifier'] == 'org.sonya2play1.blender-m5', 'Bundle metadata drift')
    check(info['UIFileSharingEnabled'] and 'UILaunchScreen' in info, 'Files or launch screen missing')
    for name in ('COPYING', 'AUTHORS', 'doc/license/GPL-license.txt', 'doc/license/GPL3-license.txt',
                 'release/license/license.md', 'locale/po/ru.po', 'release/datafiles/startup.blend',
                 'release/datafiles/colormanagement/config.ocio', 'scripts/modules/bpy/__init__.py',
                 'assets/brushes/essentials_brushes-gp_draw.blend',
                 'assets/brushes/essentials_brushes-mesh_sculpt.blend'):
        required(src/name)
    for template in ('2D_Animation', 'Sculpting', 'Storyboarding', 'VFX', 'Video_Editing'):
        required(src/'scripts/startup/bl_app_templates_system'/template/'startup.blend')
    required(lib/'python/lib/libpython3.13.dylib')
    for name in ('os.py', 'ssl.py', 'encodings/__init__.py', 'site-packages/numpy/__init__.py',
                 'site-packages/certifi-2025.4.26.dist-info/licenses/LICENSE'):
        required(lib/'python/lib/python3.13'/name)
    check(all(shutil.which(x) for x in ('codesign', 'sips', 'zip', 'unzip', 'xcrun')), 'Packaging tools missing')
    for name in ('install_name_tool', 'nm', 'otool', 'vtool', 'lipo'):
        sp.run(['xcrun', '--find', name], check=True)
    print('Bundle source resources and Apple packaging tools present.')


def main():
    d = Path(os.environ['RUNNER_TEMP'])
    log = Path(os.environ['LOG'])
    runtime = d/'runtime'
    source = installed(log/'install_manifest.txt', d/'stage')
    target = d/'unsigned/Payload/Blender.app'
    output = d/'output'
    output.mkdir()
    prepare(source, target, replacements(runtime))
    icon_and_notices(target, Path(os.environ['BL']), Path(os.environ['LIB']), runtime)
    minimum = parts(os.environ['IOS_MIN'])
    resources(target, minimum)
    count = audit_app(target, minimum)
    ipa = output/'Blender-M5.ipa'
    sp.run(['/usr/bin/zip', '-q', '-r', '-y', ipa, 'Payload/Blender.app'], cwd=target.parent.parent, check=True)
    sp.run(['unzip', '-tq', ipa], check=True)
    zip_check(ipa, target)
    (output/'SHA256.txt').write_text(f'{sha(ipa)}  {ipa.name}\n')
    for doc in ['BUILD.md', 'FEATURES.md', 'TEST-IPAD.md', 'STATUS.md', 'SOURCES.md']:
        shutil.copy2(doc, output)
    for doc in ['source-commit.txt', 'workflow-commit.txt', 'patches.txt', 'dependencies.txt',
                'features.txt', 'environment.txt', 'compiled-from.txt', 'packaging.txt']:
        shutil.copy2(log/doc, output)
    sp.run(['git', 'archive', '--format=zip', '-o', output/'build-sources.zip', 'HEAD'], check=True)
    (output/'CI.txt').write_text(f'Unsigned IPA, static checks only. {count} device binaries.\n'
        f'https://github.com/{os.environ["GITHUB_REPOSITORY"]}/actions/runs/{os.environ["GITHUB_RUN_ID"]}\n'
        'Installation, launch, Pencil, audio, codecs and rendering need an iPad test.\n')
    print((output/'SHA256.txt').read_text())


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'audio-imports':
        audio_imports(Path(sys.argv[2]))
    elif sys.argv[1:] == ['preflight']:
        preflight(Path(os.environ['BL']), Path(os.environ['LIB']))
    else:
        check(len(sys.argv) == 1, 'Unknown packaging operation')
        main()
