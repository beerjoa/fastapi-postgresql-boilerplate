from jose import JWTError, jwt
from pydantic import ValidationError

from app.schemas.token import TokenUser

ALGORITHM = "HS256"


def get_user_from_token(token: str, secret_key: str) -> str:
    try:
        decoded_user = jwt.decode(token, secret_key, algorithms=ALGORITHM)
        return TokenUser(**decoded_user)

    except JWTError as decode_error:
        raise ValueError("unable to decode") from decode_error
    except ValidationError as validation_error:
        raise ValueError("invalid token") from validation_error
