"""Хэширование паролей bcrypt: адаптивная стоимость и случайная соль внутри хэша."""

import bcrypt

DEFAULT_ROUNDS = 12  # 2^12 итераций: ~0,2 с на проверку, перебор утекшей базы дорог


class BcryptPasswordHasher:
    def __init__(self, rounds: int = DEFAULT_ROUNDS) -> None:
        self._rounds = rounds

    def hash(self, password: str) -> str:
        # gensalt() создает новую соль для каждого пароля; соль и стоимость хранятся в самом хэше.
        return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(self._rounds)).decode("ascii")

    def verify(self, password: str, password_hash: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
        except ValueError:
            # Не bcrypt-хэш (например, '!' у демо-клиента) или пароль длиннее 72 байт.
            return False
