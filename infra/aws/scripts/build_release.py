#!/usr/bin/env python3
"""Build code-only Ubuntu ARM64/Python 3.12 artifact from an explicit committed revision.

No data/, config/, reports/, credentials, Git metadata, or working-tree files enter it.
Runs locally, never calls AWS. Third-party wheels are hash-locked in the artifact.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

PATHS = ('src', 'pyproject.toml', 'infra/aws/scripts', 'infra/aws/systemd', 'infra/aws/nftables',
         'sql/postgresql/bootstrap.sql', 'sql/postgresql/owner_workflows.sql', 'sql/postgresql/vector_extension.sql',
         'sql/postgresql/embedding_access.sql', 'sql/postgresql/chat_readonly.sql',
         'sql/postgresql/agent_roles.sql','sql/postgresql/agent_access.sql',
         'sql/postgresql/agent_evidence_roles.sql',
         'sql/postgresql/lead_deadline_access.sql','sql/postgresql/posting_deadline_access.sql',
         'sql/postgresql/calendar_selection_access.sql','sql/postgresql/discovery_access.sql',
         'sql/postgresql/directory_discovery_access.sql','sql/postgresql/discovery_fidelity_access.sql',
         'sql/postgresql/calendar_deadlines.sql','infra/aws/integrations')


def build(repo, commit, output, *, ontology=False):
    if output.resolve().is_relative_to(repo.resolve()):
        raise ValueError('Keep release artifacts outside the source checkout')
    if output.exists():
        raise ValueError('Output exists; use a new private artifact path')
    resolved = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', '--verify', commit+'^{commit}'], text=True).strip()
    if resolved != commit:
        raise ValueError('Use a full frozen commit SHA')
    with tempfile.TemporaryDirectory(prefix='jobwatch-release-') as temporary:
        root = Path(temporary)
        # Extract only regular whitelisted code objects. Ignore directories; reject links.
        raw = subprocess.check_output(['git', '-C', str(repo), 'archive', resolved, *PATHS])
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            for member in archive:
                if member.isdir():
                    continue
                target = root / member.name
                if not member.isfile() or not target.resolve().is_relative_to(root.resolve()):
                    raise ValueError('Unexpected archive member')
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.extractfile(member).read())
        wheels = root / 'wheels'
        wheels.mkdir()
        epoch = subprocess.check_output(['git', '-C', str(repo), 'show', '-s', '--format=%ct', resolved], text=True).strip()
        subprocess.run(['uv', 'build', '--wheel', '--out-dir', str(wheels), str(root)], check=True,
                       env={**os.environ, 'SOURCE_DATE_EPOCH': epoch}, stdout=subprocess.DEVNULL)
        download = ['uv', 'run', '--no-project', '--with', 'pip', 'python', '-m', 'pip', 'download',
                    '--only-binary=:all:', '--platform', 'manylinux2014_aarch64', '--python-version', '312',
                    '--implementation', 'cp', '--abi', 'cp312', '--dest', str(wheels)]
        if ontology:
            lock = root / 'ontology-arm64.lock'
            lock.write_bytes(subprocess.check_output(
                ['git', '-C', str(repo), 'show', resolved + ':requirements/ontology-arm64.lock']))
            download.extend(['--platform', 'manylinux_2_28_aarch64', '--require-hashes', '-r', str(lock)])
        else:
            download.extend(['psycopg[binary]==3.2.13', 'typing_extensions==4.15.0'])
        subprocess.run(download, check=True, stdout=subprocess.DEVNULL)
        requirements = []
        for wheel in sorted(wheels.glob('*.whl')):
            # Wheel names escape distribution hyphens with underscores.
            name, version = wheel.name.split('-')[:2]
            requirements.append(f'{name}=={version} --hash=sha256:{hashlib.sha256(wheel.read_bytes()).hexdigest()}')
        if ontology:
            pinned = {line for line in lock.read_text().splitlines() if line and not line.startswith('#')}
            if len(requirements) != len(pinned) + 1 or not pinned.issubset(requirements):
                raise ValueError('Incomplete or unexpected ontology wheel inventory')
        (root/'requirements.lock').write_text('\n'.join(requirements)+'\n')
        # Delete build directories/metadata, retain only the explicitly shipped code and wheels.
        for path in list(root.iterdir()):
            if path.name not in ('src','pyproject.toml','infra','sql','wheels','requirements.lock'):
                shutil.rmtree(path) if path.is_dir() else path.unlink()
        manifest = {'source_commit': resolved, 'python': '3.12', 'architecture': 'aarch64',
                    'files': {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted(root.rglob('*')) if p.is_file()}}
        if ontology:
            manifest['profile'] = 'ontology-v0.1'
        (root/'MANIFEST.json').write_text(json.dumps(manifest, sort_keys=True, indent=2)+'\n')
        output.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'wb') as stream, tarfile.open(fileobj=stream, mode='w:gz') as archive:
            for path in sorted(root.rglob('*')):
                if path.is_file():
                    archive.add(path, arcname=str(path.relative_to(root)), recursive=False)
    return {'source_commit': resolved, 'sha256': hashlib.sha256(output.read_bytes()).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ontology', action='store_true', help='Include the reviewed acquisition and analysis wheelhouse')
    args = parser.parse_args()
    print(json.dumps(build(args.repo, args.commit, args.output, ontology=args.ontology), sort_keys=True))
