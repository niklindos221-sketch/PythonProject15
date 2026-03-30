import sqlite3
import pandas as pd


DB_PATH = "store.db"
EXCEL_PATH = "Tovar.xlsx"


def get_or_create(cursor, table, name):
    row = cursor.execute(f"SELECT Id FROM {table} WHERE Name = ?", (name,)).fetchone()
    if row:
        return row[0]

    cursor.execute(f"INSERT INTO {table}(Name) VALUES (?)", (name,))
    return cursor.lastrowid


def import_excel():
    df = pd.read_excel(EXCEL_PATH)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    for _, row in df.iterrows():
        name = row["Наименование товара"]
        description = row["Описание товара"]
        price = float(row["Цена"])
        quantity = int(row["Кол-во на складе"])
        discount = int(row["Действующая скидка"])

        category_id = get_or_create(cursor, "Categories", row["Категория товара"])
        manufacturer_id = get_or_create(cursor, "Manufacturers", row["Производитель"])
        supplier_id = get_or_create(cursor, "Suppliers", row["Поставщик"])
        unit_id = get_or_create(cursor, "Units", row["Единица измерения"])
        ImagePath = row["Фото"]

        cursor.execute(
            """
            INSERT INTO Products(
                Name, CategoryId, Description, ManufacturerId,
                SupplierId, Price, UnitId, QuantityInStock,
                DiscountPercent, ImagePath
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                name,
                category_id,
                description,
                manufacturer_id,
                supplier_id,
                price,
                unit_id,
                quantity,
                discount,
                ImagePath,  # фото пока не загружаем
            ),
        )

    conn.commit()
    conn.close()

    print("Импорт завершён!")


if __name__ == "__main__":
    import_excel()
