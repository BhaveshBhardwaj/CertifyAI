"""Print a new value for SECRET_KEY."""

from cryptography.fernet import Fernet

print(Fernet.generate_key().decode())
