"""Install a pinned, checksum-verified Caddy release in this project only."""
import hashlib
from pathlib import Path
import platform
import subprocess
import tarfile

VERSION = "2.10.2"
def install():
    folder = Path('.run/caddy')
    folder.mkdir(exist_ok=True)
    binary = folder/'caddy'
    if binary.exists():
        return
    system = {'Linux':'linux','Darwin':'mac'}[platform.system()]
    arch = {'aarch64':'arm64','arm64':'arm64','x86_64':'amd64'}[platform.machine()]
    name = f'caddy_{VERSION}_{system}_{arch}.tar.gz'
    sums = f'caddy_{VERSION}_checksums.txt'
    for asset in [name,sums]:
        subprocess.run(['curl','-fsSL','--retry','2',f'https://github.com/caddyserver/caddy/releases/download/v{VERSION}/{asset}','-o',folder/asset],check=True)
    digest = hashlib.sha512((folder/name).read_bytes()).hexdigest()
    if not any(line.split()==[digest,name] for line in (folder/sums).read_text().splitlines()):
        raise RuntimeError("Caddy 校验失败")
    with tarfile.open(folder/name) as archive:
        part = binary.with_suffix('.part')
        part.write_bytes(archive.extractfile('caddy').read())
        part.chmod(0o755)
        part.replace(binary)

if __name__=='__main__':
    install()
