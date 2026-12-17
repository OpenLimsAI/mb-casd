"""Synthetic regression for DCR signin tag isolation against an empty tmpfs database."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import time

from candidate_image import resolve_candidate
import fixture_runtime as r

HERE = Path(__file__).resolve().parent
CONTROLLER = r'''
import base64, hashlib, json, secrets, time
from pathlib import Path
import httpx
from jose import jwt

f = json.loads(Path('/runtime/fixture.json').read_text())
base = f['base']
origin = 'http://localhost:19081'
org = 'mdm-dcr-tags-synthetic'
rows = []

def case(name, passed, **fields):
    rows.append({'case': name, 'passed': bool(passed), 'kind': 'real-http-not-browser',
                 'time_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), **fields})
    Path('/runtime/results.json').write_text(json.dumps(rows, indent=2))

def client():
    return httpx.Client(base_url=base, headers={'Host': 'localhost:19081'},
                        trust_env=False, timeout=10, follow_redirects=False)

def oauth_params(app):
    verifier = secrets.token_urlsafe(48)
    nonce = secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    p = {'clientId': app, 'responseType': 'code', 'redirectUri': f['callbacks'][app],
         'scope': 'openid profile', 'state': secrets.token_urlsafe(24), 'nonce': nonce,
         'code_challenge': challenge, 'code_challenge_method': 'S256'}
    return p, verifier, nonce, challenge

def attempt_login(user_key, app, *, session=None, quick=False):
    c = session or client()
    p, verifier, nonce, challenge = oauth_params(app)
    c.get('/login/oauth/authorize', params={'client_id': app, 'redirect_uri': p['redirectUri'],
          'response_type': 'code', **{k: v for k, v in p.items() if k not in ('clientId', 'redirectUri', 'responseType')}})
    if quick:
        body = {'type': 'code', 'application': app, 'organization': org, 'language': 'zh'}
    else:
        body = {'type': 'code', 'application': app, 'organization': org,
                'signinMethod': 'Password', 'username': 'e2e.' + user_key, 'password': f['users'][user_key]}
    b = c.post('/api/login', params=p, json=body).json()
    if isinstance(b.get('data'), dict) and b['data'].get('required') is True:
        b = c.post('/api/grant-consent', json={'application': 'admin/' + app, 'clientId': app,
            'grantedScopes': ['openid', 'profile'], 'scope': p['scope'], 'signinMethod': 'Password',
            'responseType': 'code', 'redirectUri': p['redirectUri'], 'state': p['state'],
            'nonce': nonce, 'challenge': challenge}).json()
    if b.get('status') != 'ok' or not isinstance(b.get('data'), str):
        return c, False, b
    tokens = c.post('/api/login/oauth/access_token', data={'grant_type': 'authorization_code',
        'client_id': app, 'client_secret': f['clients'][app], 'redirect_uri': p['redirectUri'],
        'code': b['data'], 'code_verifier': verifier}).json()
    jwks = c.get('/.well-known/jwks').json()
    claims = jwt.decode(tokens['id_token'], jwks, algorithms=['RS256'], audience=app,
                        issuer=origin, access_token=tokens['access_token'])
    ok = secrets.compare_digest(claims['nonce'], nonce) and claims.get('name') == 'e2e.' + user_key
    return c, ok, tokens

c_empty, ok_empty, _ = attempt_login('empty', 'mdm-dcr-only')
case('dcr_only_allows_empty_user_tag', ok_empty)

c_staff, ok_staff, _ = attempt_login('staff', 'mdm-dcr-only')
case('dcr_only_allows_staff_user_tag', ok_staff)

_, ok_staff_quick, _ = attempt_login('staff', 'mdm-dcr-only', session=c_staff, quick=True)
case('dcr_only_allows_staff_sso_quick_signin', ok_staff_quick)

_, ok_vip_restricted, _ = attempt_login('vip', 'mdm-dcr-vip')
case('dcr_with_business_tag_allows_matching_user', ok_vip_restricted)

_, ok_empty_restricted, res_empty_restricted = attempt_login('empty', 'mdm-dcr-vip')
case('dcr_with_business_tag_rejects_empty_user_tag',
     (not ok_empty_restricted) and res_empty_restricted.get('status') == 'error')

_, ok_staff_restricted, res_staff_restricted = attempt_login('staff', 'mdm-dcr-vip')
case('dcr_with_business_tag_rejects_nonmatching_staff_tag',
     (not ok_staff_restricted) and res_staff_restricted.get('status') == 'error')

with client() as c:
    probe_admin = c.get('/api/get-users', params={'owner': org,
        'clientId': 'mdm-dcr-only', 'clientSecret': f['clients']['mdm-dcr-only']})
    denied = probe_admin.status_code >= 400 or probe_admin.json().get('status') == 'error'
case('dcr_client_still_lacks_org_admin_api_privilege', denied, http=probe_admin.status_code)

print(json.dumps(rows))
assert all(x['passed'] for x in rows), 'DCR signin tag regression failed'
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', default='mb-casd-v4:local')
    parser.add_argument('--tools-image', default='mb-casd-iam-v4-tools:local')
    parser.add_argument('--run-tag', required=True)
    args = parser.parse_args()
    assert re.fullmatch('[a-z0-9-]{1,8}', args.run_tag)
    assert args.tools_image == 'mb-casd-iam-v4-tools:local' or re.fullmatch(r'sha256:[0-9a-f]{64}', args.tools_image)
    image = resolve_candidate(args.image)
    r.TOOLS_IMAGE = args.tools_image
    output = HERE / '.runs' / ('dcr-tags-' + args.run_tag)
    output.parent.mkdir(exist_ok=True)
    r.RUN = 'mdm-e2e-dcrtags-' + args.run_tag
    r.LABEL = 'mdm.test.run=' + r.RUN
    r.OUT = output
    r.STATE = {'run': r.RUN, 'containers': {}, 'network': None, 'pending': None}
    assert not r.OUT.exists(), 'Never overwrite a prior run'
    r.OUT.mkdir()
    r.save()
    pw = r.new_secret()
    try:
        r.docker('network', 'create', '--internal', '--label', r.LABEL, r.RUN + '-net')
        r.start('pg18', r.PG18, '--tmpfs', '/var/lib/postgresql:rw',
                '-e', 'POSTGRES_USER=cmab_app', '-e', 'POSTGRES_PASSWORD=' + pw)
        for _ in range(60):
            if r.docker('exec', r.RUN + '-pg18', 'pg_isready', '-h', '127.0.0.1', '-U', 'cmab_app', allow_failure=True).returncode == 0:
                break
            time.sleep(0.3)
        else:
            raise RuntimeError('New pg18 unavailable')
        r.create_db('pg18', 'dcr_tags_synthetic')
        r.tool('pm-tools', r.TOOLS_IMAGE, r.TOOLS_ROOT, {'APP_SECRET': r.new_secret()})
        clients = {'mdm-dcr-only': r.new_secret(), 'mdm-dcr-vip': r.new_secret()}
        callbacks = {
            'mdm-dcr-only': 'http://localhost:19090/mdm/api/v1/auth/oidc/callback',
            'mdm-dcr-vip': 'http://localhost:19090/mdm/api/v1/auth/oidc/vip-callback',
        }
        users = {'empty': r.new_secret(), 'staff': r.new_secret(), 'vip': r.new_secret()}
        user_tags = {'empty': '', 'staff': 'staff', 'vip': 'staff,vip'}
        apps = [
            {
                'owner': 'admin', 'name': name, 'organization': 'mdm-dcr-tags-synthetic',
                'displayName': 'Synthetic ' + name, 'cert': 'synthetic-cert',
                'homepageUrl': 'http://localhost:19090/mdm', 'enablePassword': True,
                'enableSignUp': False, 'clientId': name, 'clientSecret': secret,
                'tags': ['dcr'] if name == 'mdm-dcr-only' else ['dcr', 'vip'],
                'grantTypes': ['authorization_code'],
                'redirectUris': [callbacks[name], 'http://localhost:19090/mdm/login'],
                'tokenFormat': 'JWT', 'tokenFields': [], 'expireInHours': 1,
                'cookieExpireInHours': 1, 'enableSigninSession': True,
                'enableAutoSignin': True,
                'signinMethods': [{'name': 'Password', 'displayName': 'Password', 'rule': 'All'}],
            }
            for name, secret in clients.items()
        ]
        initial = {
            'organizations': [{'owner': 'admin', 'name': 'mdm-dcr-tags-synthetic',
                               'displayName': 'Synthetic DCR Tag Isolation',
                               'passwordType': 'bcrypt', 'languages': ['en', 'zh'],
                               'isProfilePublic': False}],
            'applications': apps,
            'users': [
                {'owner': 'mdm-dcr-tags-synthetic', 'name': 'e2e.' + key, 'id': 'synthetic-' + key,
                 'type': 'normal-user', 'password': secret, 'displayName': 'Synthetic ' + key,
                 'tag': user_tags[key], 'isAdmin': False, 'signupApplication': 'mdm-dcr-only'}
                for key, secret in users.items()
            ],
            'certs': [{'owner': 'admin', 'name': 'synthetic-cert', 'scope': 'JWT', 'type': 'x509',
                       'cryptoAlgorithm': 'RS256', 'bitSize': 2048, 'expireInYears': 1}],
        }
        r.iam('idp', image, 'dcr_tags_synthetic', pw, initial)
        fixture = {'base': 'http://' + r.RUN + '-idp:8000', 'clients': clients,
                   'callbacks': callbacks, 'users': users}
        r.docker('exec', '-i', r.RUN + '-pm-tools', 'sh', '-c', 'umask 077; cat > /runtime/fixture.json',
                 data=json.dumps(fixture).encode())
        output = r.docker('exec', '-i', r.RUN + '-pm-tools', 'python', '-', data=CONTROLLER.encode(), timeout=100)
        rows = json.loads(output)
        (r.OUT / 'protocol-results.json').write_text(json.dumps(rows, indent=2))
        (r.OUT / 'test-inputs.json').write_text(json.dumps({
            'image': image,
            'controller_sha256': hashlib.sha256(CONTROLLER.encode()).hexdigest(),
            'browser_test': False,
        }, indent=2))
        r.emit('protocol_complete', passed=sum(x['passed'] for x in rows), cases=len(rows), real_browser=False)
    finally:
        if r.STATE['pending'] is None and r.RUN + '-pm-tools' in r.STATE['containers']:
            res = r.docker('exec', r.RUN + '-pm-tools', 'cat', '/runtime/results.json', allow_failure=True)
            if res.returncode == 0:
                (r.OUT / 'protocol-results.json').write_text(json.dumps(json.loads(res.stdout), indent=2))
        r.cleanup()


if __name__ == '__main__':
    main()
