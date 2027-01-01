#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $EUID == 0 ]] || { echo 'Run as sudo from a trusted terminal'; exit 1; }
python3.11 - <<'PY'
import os, pathlib, secrets, tempfile
p=pathlib.Path('/etc/mr-anuragonline.env')
new=secrets.token_urlsafe(24)
values={'ACCESS_PASSWORD':new,'SESSION_SECRET':secrets.token_urlsafe(48)}
lines=[line for line in p.read_text().splitlines() if line.split('=',1)[0] not in values]
lines.extend(f'{key}={value}' for key,value in values.items())
fd,name=tempfile.mkstemp(dir=p.parent,prefix='.mr-anuragonline-')
with os.fdopen(fd,'w') as f:
    f.write('\n'.join(lines)+'\n')
os.chmod(name,0o600)
os.replace(name,p)
print('New access password (store securely):',new)
PY
systemctl restart mr-anuragonline
echo 'Old sessions are now invalid after the service restarts.'
