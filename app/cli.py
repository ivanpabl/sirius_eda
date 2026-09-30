"""
Консольные команды администрирования.

Первого администратора нельзя создать через API (регистрация всегда даёт
роль student), поэтому он создаётся из консоли на сервере:

    python -m app.cli create-user admin@sirius.ru --role admin
    python -m app.cli set-password student@sirius.ru

Команда переиспользует тот же UserService, что и HTTP-роутер: бизнес-правила
(уникальность email, bcrypt-хеширование, допустимые роли) не дублируются.
"""
import argparse
import getpass
import sys

from app.core.entities import Role
from app.core.exceptions import DomainError
from app.database import SessionLocal
from app.modules.users.repository import SqlAlchemyUserRepository
from app.modules.users.service import UserService


def read_password() -> str | None:
    """Пароль читается без эха и не попадает в историю shell."""
    password = getpass.getpass("Пароль: ")
    if not 8 <= len(password.encode()) <= 72:
        print("Пароль: от 8 символов и не длиннее 72 байт", file=sys.stderr)
        return None
    if password != getpass.getpass("Повторите пароль: "):
        print("Пароли не совпадают", file=sys.stderr)
        return None
    return password


def run(action) -> int:
    with SessionLocal() as db:
        service = UserService(SqlAlchemyUserRepository(db))
        try:
            user = action(service)
        except DomainError as e:
            print(e.message, file=sys.stderr)
            return 1
    print(f"Готово: id={user.id} email={user.email} role={user.role}")
    return 0


def create_user(email: str, role: str, phone: str | None) -> int:
    password = read_password()
    if password is None:
        return 1
    return run(lambda service: service.create_user(email, password, role, phone))


def set_password(email: str) -> int:
    password = read_password()
    if password is None:
        return 1
    return run(lambda service: service.set_password(email, password))


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-user", help="создать пользователя с ролью")
    create.add_argument("email")
    create.add_argument("--role", choices=Role.ALL, default=Role.STUDENT)
    create.add_argument("--phone")

    set_pwd = commands.add_parser("set-password", help="задать пароль пользователю")
    set_pwd.add_argument("email")

    args = parser.parse_args()
    if args.command == "create-user":
        return create_user(args.email, args.role, args.phone)
    return set_password(args.email)


if __name__ == "__main__":
    sys.exit(main())
