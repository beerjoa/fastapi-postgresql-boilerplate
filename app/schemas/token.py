from pydantic import BaseModel


class TokenUser(BaseModel):
    id: int
    username: str
    email: str
