from pydantic import BaseModel

class Token(BaseModel):
    access_token: str
    token_type: str
# Token schema: what login and register return, the JWT access token
# and its type ("bearer").