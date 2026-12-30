#!/usr/bin/python3
"""Offline policy tests. Never refresh APT or execute transaction code."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as Obj
import tempfile
import subprocess
import unittest

spec = importlib.util.spec_from_file_location('policy', Path(__file__).parents[1] / 'lib/apt_policy.py')
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)
OFFICIAL = dict(trusted=True, origin='Debian', codename='trixie', label='Debian', site='deb.debian.org')


class PolicyTests(unittest.TestCase):
    def record(self, **changes):
        return dict(name='root:amd64', origins=[dict(OFFICIAL)], **changes)

    def test_official_and_security(self):
        policy.validate_plan([self.record()])
        for suite in policy.SUITES:
            self.assertTrue(policy.trusted_origin(dict(OFFICIAL, codename=suite)))

    def test_third_party_mixed_unsigned_missing_origin(self):
        for field, value in [('origin', 'Vendor'), ('codename', 'bookworm'),
                             ('codename', 'sid'), ('trusted', False), ('label', 'Vendor'), ('site', 'vendor.example')]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                policy.validate_plan([dict(name='dependency', origins=[dict(OFFICIAL, **{field: value})])])
        with self.assertRaises(ValueError):
            policy.validate_plan([dict(name='unknown', origins=[])])

    def test_removals_and_downgrades(self):
        for flag in ('remove', 'downgrade'):
            with self.assertRaises(ValueError):
                policy.validate_plan([self.record(**{flag: True})])

    def test_optional_docker_tools_are_never_implicit(self):
        for name in policy.FORBIDDEN_PACKAGES:
            with self.subTest(name=name), self.assertRaises(ValueError):
                policy.validate_plan([dict(name=name+':amd64', origins=[dict(OFFICIAL)])])

    def test_missing_keys_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(FileNotFoundError):
            policy.official_keys(Path(directory))

    def test_unsafe_keys_and_absent_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in policy.KEY_NAMES:
                key = Path(directory) / f'debian-archive-{name}.pgp'
                key.write_bytes(b'fixture')
                key.chmod(0o666)
            with self.assertRaises(ValueError):
                policy.official_keys(Path(directory))
        with self.assertRaises(ValueError):
            policy.validate_plan([])

    def test_isolated_config(self):
        config = policy.configuration(Path('/tmp/fixture'))
        for field in ('sourceparts', 'preferencesparts', 'trustedparts', 'parts'):
            self.assertIn(f'{field} "/tmp/fixture/empty"', config)
        self.assertIn('AllowUnauthenticated "false"', config)
        self.assertIn('Check-Valid-Until "true"', config)
        self.assertNotIn('/etc/apt', config)

    def test_apt_configuration_is_loaded_before_host_parts(self):
        # apt-config only reads configuration; no index refresh or package action.
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / 'empty').mkdir()
            (work / 'apt.conf').write_text(policy.configuration(work))
            environment = dict(PATH='/usr/bin:/bin', APT_CONFIG=str(work / 'apt.conf'))
            result = subprocess.run(['/usr/bin/apt-config', 'dump'], env=environment,
                                    capture_output=True, text=True, check=True)
            self.assertIn(f'Dir::Etc::sourceparts "{work}/empty";', result.stdout)
            self.assertIn(f'Dir::Etc::main "/dev/null";', result.stdout)
            self.assertIn(f'Dir::State "{work}/state";', result.stdout)
            self.assertIn('Dir::State::status "/var/lib/dpkg/status";', result.stdout)
            self.assertIn('Dir::State::extended_states "/var/lib/apt/extended_states";', result.stdout)
            self.assertNotIn('DPkg::Post-Invoke::', result.stdout)
            self.assertNotIn('APT::Update::Post-Invoke::', result.stdout)

    def test_dependency_closure_uses_actual_provider(self):
        def package(name, origin):
            p = Obj(fullname=name, marked_delete=False, installed=None, is_installed=False,
                    marked_install=True, marked_upgrade=False, marked_reinstall=False, marked_downgrade=False)
            v = Obj(package=p, version='1', origins=[Obj(**origin)], get_dependencies=lambda *args: [])
            p.candidate = v
            p.mark_install = lambda **kwargs: None
            return p
        root = package('root', OFFICIAL)
        dependency = package('dependency', dict(OFFICIAL, origin='Vendor'))
        group = Obj(rawtype='Depends', or_dependencies=[Obj(target_versions=[dependency.candidate])])
        root.candidate.get_dependencies = lambda *args: [group]

        class Cache(dict):
            broken_count = 0
            def get_changes(self):
                return [self['root'], self['dependency']]
        cache = Cache(root=root, dependency=dependency)
        apt_pkg = Obj(version_compare=lambda a, b: (a > b) - (a < b))
        with self.assertRaisesRegex(ValueError, 'dependency'):
            policy.resolve(cache, ['root'], apt_pkg)
        dependency.candidate.origins = [Obj(**OFFICIAL)]
        self.assertEqual(len(policy.resolve(cache, ['root'], apt_pkg)), 2)
        # Unchanged dependencies must also be proven, not just marked installs.
        dependency.marked_install = False
        dependency.installed = dependency.candidate
        cache.get_changes = lambda: [root]
        dependency.candidate.origins = [Obj(**dict(OFFICIAL, trusted=False))]
        with self.assertRaisesRegex(ValueError, 'dependency'):
            policy.resolve(cache, ['root'], apt_pkg)


if __name__ == '__main__':
    unittest.main()
