"""Generate an offline PBKDF2 password hash for Streamlit reviewer authentication."""
import getpass
import hashlib
import secrets

password = getpass.getpass('Choose a strong reviewer password: ')
confirmation = getpass.getpass('Confirm reviewer password: ')
if password != confirmation or len(password) < 14:
    raise SystemExit('Passwords must match and contain at least 14 characters')
salt = secrets.token_bytes(24)
rounds = 600_000
digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, rounds)
print(f'pbkdf2_sha256${rounds}${salt.hex()}${digest.hex()}')
