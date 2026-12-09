from app.core import security
from app.modules.accounts.domain.model import Credential


class LegacyPasswordHasher:
    def verify(self, plain: str, credential: Credential) -> bool:
        if credential.digest is None:
            return False
        return security.verify_password(credential.salt + plain, credential.digest)
