import sqlite3
import pandas as pd
from pathlib import Path
import sys

DB_PATH = Path(__file__).resolve().parent / "store.db"

ROLE_MAPPING = {
    "Администратор": "Администратор",
    "Менеджер": "Менеджер",
    "Авторизированный клиент": "Клиент",
}


def split_full_name(full_name):
    if not full_name or pd.isna(full_name):
        return "", "", ""
    parts = full_name.strip().split()
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    elif len(parts) == 2:
        return parts[0], parts[1], ""
    else:
        print(f"Некорректное ФИО: {full_name}")
        return "", "", ""


def get_role_id(conn, role_name):
    cur = conn.execute("SELECT Id FROM Roles WHERE Name = ?", (role_name,))
    row = cur.fetchone()
    if row:
        return row[0]
    else:
        raise ValueError(f"Роль '{role_name}' не найдена в таблице Roles")


def import_users(excel_path, sheet_name=0):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    try:
        df = pd.read_excel(excel_path, sheet_name=sheet_name, dtype=str)
    except Exception as e:
        print(f"Ошибка чтения файла {excel_path}: {e}")
        sys.exit(1)

    required_cols = ["Роль сотрудника", "ФИО", "Логин", "Пароль"]
    for col in required_cols:
        if col not in df.columns:
            print(f"В файле отсутствует обязательный столбец '{col}'")
            sys.exit(1)

    df = df.dropna(subset=["Логин", "Роль сотрудника"])

    inserted = 0
    skipped = 0

    for idx, row in df.iterrows():
        role_excel = str(row["Роль сотрудника"]).strip()
        login = str(row["Логин"]).strip()
        password = str(row["Пароль"]).strip() if not pd.isna(row["Пароль"]) else ""
        full_name = str(row["ФИО"]).strip() if not pd.isna(row["ФИО"]) else ""

        if role_excel not in ROLE_MAPPING:
            print(f"Строка {idx + 2}: неизвестная роль '{role_excel}', пропущена")
            skipped += 1
            continue

        role_db = ROLE_MAPPING[role_excel]
        try:
            role_id = get_role_id(conn, role_db)
        except ValueError as e:
            print(f"Строка {idx + 2}: {e}, пропущена")
            skipped += 1
            continue

        last_name, first_name, middle_name = split_full_name(full_name)

        cur = conn.execute("SELECT Id FROM Users WHERE Login = ?", (login,))
        if cur.fetchone():
            print(
                f"Строка {idx + 2}: пользователь с логином '{login}' уже существует, пропущен"
            )
            skipped += 1
            continue

        try:
            conn.execute(
                """
                INSERT INTO Users (LastName, FirstName, MiddleName, Login, Password, RoleId)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (last_name, first_name, middle_name, login, password, role_id),
            )
            conn.commit()
            inserted += 1
            print(f"Добавлен пользователь: {login} ({last_name} {first_name})")
        except sqlite3.IntegrityError as e:
            print(f"Строка {idx + 2}: ошибка вставки {e}, пропущена")
            skipped += 1
            conn.rollback()

    conn.close()
    print(f"\nИмпорт завершён. Добавлено: {inserted}, пропущено: {skipped}")


if __name__ == "__main__":
    # Если передан аргумент – используем его, иначе ищем user_import.xlsx в папке скрипта
    if len(sys.argv) > 1:
        excel_path = sys.argv[1]
    else:
        default_file = Path(__file__).resolve().parent / "user_import.xlsx"
        if default_file.exists():
            excel_path = default_file
        else:
            print(
                "Файл user_import.xlsx не найден в текущей папке. Укажите путь к файлу как аргумент."
            )
            sys.exit(1)
    import_users(excel_path)
