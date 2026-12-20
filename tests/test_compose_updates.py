"""Exercise Make and the partial-update wrapper with a recording Docker stub."""
import json
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fake_compose(tmp_path):
    fake = tmp_path / 'docker'
    log = tmp_path / 'calls.jsonl'
    fake.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ['CALLS'], 'a') as f:
    f.write(json.dumps({'args': args, 'orphans': os.getenv('COMPOSE_REMOVE_ORPHANS'),
                        'video': os.getenv('VIDEO_ENABLED')}) + '\\n')
if 'ps' in args:
    if args[-1] == 'motion-api' and os.getenv('API_RUNNING') == '1': print('api-id')
    if args[-1] == 'video-to-vrma' and os.getenv('CAPTURE_RUNNING') == '1': print('capture-id')
if 'exec' in args:
    print(os.getenv('PREVIOUS_VIDEO', '0'))
''')
    fake.chmod(0o755)
    env = dict(os.environ, PATH=str(tmp_path) + ':' + os.environ['PATH'], CALLS=str(log),
               API_RUNNING='1', CAPTURE_RUNNING='1', PREVIOUS_VIDEO='1', COMPOSE_REMOVE_ORPHANS='true')
    env.pop('VIDEO_ENABLED', None)
    env.pop('MAKEFLAGS', None)
    return env, log


def run(fake_compose, target, *, cwd=ROOT, **changes):
    env, log = fake_compose
    env.update(changes)
    # Override only submodule prerequisites: no real git checkout/network required.
    overrides = 'voice-module capture-module capture-config modules: ; @true\n'
    # The last rule overrides recipe; all other target logic is real.
    cmd = ['make', '-f', 'Makefile', '-f', '-', target, 'GPU=1']
    # Avoid real submodule operations in the individual-backend targets too.
    fake_git = log.parent / 'git'
    fake_git.write_text('#!/bin/sh\nexit 0\n')
    fake_git.chmod(0o755)
    subprocess.run(cmd, input=overrides, text=True, cwd=cwd, env=env,
                   check=True, capture_output=True)
    return [json.loads(line) for line in log.read_text().splitlines()]


def assert_partial(calls, targets):
    for call in calls:
        assert call['orphans'] == 'false'
        args = call['args']
        assert all(p in args for p in ('generation', 'recognition', 'capture', 'compose.gpu.yaml'))
    ups = [c for c in calls if 'up' in c['args']]
    assert len(ups) == 1
    args = ups[0]['args']
    assert args[args.index('up') + 1:] == ['-d', '--build', '--no-deps', *targets]
    return ups[0]


def test_api_only_keeps_capture_and_siblings(fake_compose):
    calls = run(fake_compose, 'up-api')
    assert assert_partial(calls, ['motion-api'])['video'] == '1'


def test_api_explicit_video_disable(fake_compose):
    calls = run(fake_compose, 'up-api', VIDEO_ENABLED='0')
    assert assert_partial(calls, ['motion-api'])['video'] == '0'
    assert not any('exec' in c['args'] for c in calls)


def test_api_does_not_enable_unused_capture(fake_compose):
    calls = run(fake_compose, 'up-api', CAPTURE_RUNNING='0')
    assert assert_partial(calls, ['motion-api'])['video'] is None


@pytest.mark.parametrize('target,service', [('up-generation', 'text-to-vrma'), ('up-recognition', 'vrma-to-text')])
@pytest.mark.parametrize('running', ['0', '1'])
def test_individual_backend(fake_compose, target, service, running):
    calls = run(fake_compose, target, API_RUNNING=running)
    assert_partial(calls, [service] if running == '1' else ['motion-api', service])


def test_capture_updates_only_api_and_capture(fake_compose):
    calls = run(fake_compose, 'up-capture')
    assert assert_partial(calls, ['motion-api', 'video-to-vrma'])['video'] == '1'


def test_full_update_keeps_profiles(fake_compose):
    calls = run(fake_compose, 'up-all')
    assert len(calls) == 1
    call = calls[0]
    assert call['orphans'] == 'false'
    assert call['video'] == '1'
    assert all(p in call['args'] for p in ('generation', 'recognition', 'capture'))
    assert call['args'][-3:] == ['up', '-d', '--build']


def test_symlink_uses_physical_project_directory(fake_compose, tmp_path):
    alias = tmp_path / 'alias'
    alias.symlink_to(ROOT, target_is_directory=True)
    calls = run(fake_compose, 'up-api', cwd=alias)
    for call in calls:
        args = call['args']
        assert args[args.index('--project-directory') + 1] == str(ROOT)


def test_default_project_name_is_independent_of_checkout():
    import yaml
    assert yaml.safe_load((ROOT/'compose.yaml').read_text())['name']=='vrm-motion-engine'


@pytest.mark.parametrize('target', ['up-recognition', 'up-all', 'up-api'])
def test_default_model_dir_on_startup(fake_compose, tmp_path, target):
    import shutil
    checkout = tmp_path / 'checkout'
    checkout.mkdir()
    shutil.copyfile(ROOT / 'Makefile', checkout / 'Makefile')
    (checkout / 'tools').mkdir()
    shutil.copyfile(ROOT / 'tools/compose-up-service.sh',
                    checkout / 'tools/compose-up-service.sh')
    # Reused configuration without running make init.
    (checkout / '.env').write_text('VRMA_MODEL_DIR=./models\n')
    assert not (checkout / 'models').exists()
    run(fake_compose, target, cwd=checkout)
    assert (checkout / 'models').is_dir() == (target != 'up-api')
    if target != 'up-api':
        # Preparing an existing model directory never overwrites its contents.
        marker = checkout / 'models' / 'keep'
        marker.write_text('existing model')
        run(fake_compose, target, cwd=checkout)
        assert marker.read_text() == 'existing model'


def test_config_resolves_once_and_propagates_errors(tmp_path):
    fake = tmp_path / 'docker'
    log = tmp_path / 'config.log'
    fake.write_text('''#!/usr/bin/env python3
import os, sys
with open(os.environ['CALLS'], 'a') as f:
    f.write('config\\n')
print(os.environ['CONFIG_JSON'])
sys.exit(int(os.environ.get('CONFIG_EXIT', '0')))
''')
    fake.chmod(0o755)
    env = dict(os.environ, PATH=str(tmp_path) + ':' + os.environ['PATH'],
               CALLS=str(log), CONFIG_JSON=json.dumps({'services': {'motion-api': {
                   'environment': {'VOICE_ENABLED': '0', 'VIDEO_ENABLED': '0',
                                   'MOTION_API_KEY': 'never-print-this-key'}}}}))
    env.pop('MAKEFLAGS', None)
    def config(**changes):
        return subprocess.run(['make', 'config'], cwd=ROOT, env={**env, **changes},
                              text=True, capture_output=True)
    result = config()
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == ['config']
    assert 'Voice-to-VRMA: disabled' in result.stdout
    assert 'Video-to-VRMA: disabled' in result.stdout
    assert 'never-print-this-key' not in result.stdout + result.stderr
    result = config(CONFIG_EXIT='1')
    assert result.returncode != 0
    assert 'Voice-to-VRMA:' not in result.stdout
    assert 'never-print-this-key' not in result.stdout + result.stderr
    result = config(CONFIG_JSON='{}')
    assert result.returncode != 0
    assert 'Video-to-VRMA:' not in result.stdout
