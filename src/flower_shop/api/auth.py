"""Аутентификация: регистрация клиента, вход (выдача JWT) и текущий пользователь."""

from typing import Annotated

from fastapi import APIRouter, Depends

from flower_shop.api.deps import CurrentActor, container
from flower_shop.api.dto import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from flower_shop.service.auth import AuthService, Registration

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


def auth(c=Depends(container)) -> AuthService:
    return c.auth


Auth = Annotated[AuthService, Depends(auth)]


@router.post("/register", response_model=UserResponse, status_code=201, operation_id="registerCustomer")
def register(body: RegisterRequest, service: Auth) -> UserResponse:
    user = service.register(
        Registration(email=body.email, password=body.password, full_name=body.full_name, phone=body.phone)
    )
    return UserResponse.from_domain(user)


@router.post("/login", response_model=TokenResponse, operation_id="login")
def login(body: LoginRequest, service: Auth) -> TokenResponse:
    issued = service.login(body.email, body.password)
    return TokenResponse(
        access_token=issued.access_token, expires_in=issued.expires_in, user=UserResponse.from_domain(issued.user)
    )


@router.get("/me", response_model=UserResponse, operation_id="getCurrentUser")
def me(actor: CurrentActor, service: Auth) -> UserResponse:
    return UserResponse.from_domain(service.me(actor))
