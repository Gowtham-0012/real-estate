"""Promote an existing EstateIQ account through an authorized local operator."""
from argparse import ArgumentParser

from backend.accounts import connection, email_address


def promote(email):
    with connection() as (database, marker):
        result = database.execute(f"UPDATE accounts SET role='admin' WHERE email={marker}", (email_address(email),))
        if result.rowcount != 1:
            raise SystemExit("Register the account first.")
    print("Administrator role assigned to the existing account.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("email")
    promote(parser.parse_args().email)

