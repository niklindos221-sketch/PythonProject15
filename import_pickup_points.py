import sqlite3
import pandas as pd

DB_PATH = "store.db"
EXCEL_PATH = "Пункты выдачи_import.xlsx"


def import_pickup_points():
    df = pd.read_excel(EXCEL_PATH, header=None)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    for _, row in df.iterrows():
        raw = str(row[0])

        # делим по первой запятой
        parts = raw.split(",", 1)

        if len(parts) < 2:
            continue

        code = parts[0].strip()
        address = parts[1].strip()

        cursor.execute(
            """
            INSERT INTO PickupPoints(Code, Address)
            VALUES (?, ?)
        """,
            (code, address),
        )

    conn.commit()
    conn.close()

    print("Пункты выдачи импортированы!")


if __name__ == "__main__":
    import_pickup_points()
