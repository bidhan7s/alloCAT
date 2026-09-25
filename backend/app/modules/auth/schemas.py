"""Public response shapes; never expose the stored password hash."""

from pydantic import BaseModel, Field

from app.modules.users.models import User


class RegistrationBody(BaseModel):
    """OpenAPI request shape; validation.py implements the exact error contract."""

    name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=254)
    password: str = Field(min_length=15, max_length=128)


class LoginBody(BaseModel):
    """OpenAPI request shape; validation.py implements the exact error contract."""

    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)


class PublicUser(BaseModel):
    id: str
    name: str
    email: str
    role: str


class LoginResponse(BaseModel):
    accessToken: str
    tokenType: str
    expiresIn: int


def public_user(user: User) -> PublicUser:
    return PublicUser(id=str(user.id), name=user.name, email=user.email, role=user.role)
