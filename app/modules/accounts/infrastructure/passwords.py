from app.modules.accounts.domain.model import Credential
from app.modules.accounts.infrastructure import security


class LegacyPasswordHasher:
    def hash(self, plain: str) -> Credential:
        salt = security.generate_salt()
        return Credential(salt=salt, digest=security.get_password_hash(salt + plain))

    def verify(self, plain: str, credential: Credential) -> bool:
        if credential.digest is None:
            return False
        return security.verify_password(credential.salt + plain, credential.digest)
