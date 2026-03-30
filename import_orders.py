import sqlite3
import pandas as pd
from pathlib import Path

# Путь к базе данных
DB_PATH = Path(__file__).resolve().parent / "store.db"


def parse_articles(article_str):
    """Разбирает строку артикулов в список кортежей (article_code, quantity)."""
    if not article_str or pd.isna(article_str):
        return []
    parts = [p.strip() for p in article_str.split(",") if p.strip()]
    if len(parts) % 2 != 0:
        print(f"Нечётное количество элементов в строке: {article_str}")
        return []
    items = []
    for i in range(0, len(parts), 2):
        code = parts[i]
        try:
            qty = int(parts[i + 1])
        except ValueError:
            print(f"Неверное количество для {code}: {parts[i+1]}")
            continue
        items.append((code, qty))
    return items


def get_or_create_product(conn, article_code):
    """Возвращает id товара по артикулу, создаёт товар при необходимости."""
    # Ищем товар по полю Name (в качестве артикула используем имя)
    # В текущей схеме нет отдельного поля "артикул", поэтому будем искать по имени.
    # Если артикул совпадает с именем товара, то подойдёт.
    cur = conn.execute("SELECT Id FROM Products WHERE Name = ?", (article_code,))
    row = cur.fetchone()
    if row:
        return row[0]

    # Создаём новый товар с минимальными данными
    # Получаем идентификаторы справочников (категория, производитель и т.д.)
    # Если справочники пусты, вставляем базовые записи.
    # Для простоты берём первые попавшиеся или создаём.
    cat_id = get_or_create_default(conn, "Categories", "Прочее")
    man_id = get_or_create_default(conn, "Manufacturers", "Неизвестный производитель")
    sup_id = get_or_create_default(conn, "Suppliers", "Неизвестный поставщик")
    unit_id = get_or_create_default(conn, "Units", "шт.")

    conn.execute(
        """
        INSERT INTO Products (Name, CategoryId, Description, ManufacturerId, SupplierId, Price, UnitId, QuantityInStock, DiscountPercent, ImagePath)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
        (article_code, cat_id, "", man_id, sup_id, 0.0, unit_id, 0, 0, None),
    )
    conn.commit()
    new_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    print(f"Создан новый товар: {article_code} (id={new_id})")
    return new_id


def get_or_create_default(conn, table_name, name):
    """Возвращает id записи из справочника по имени, создаёт её при отсутствии."""
    cur = conn.execute(f"SELECT Id FROM {table_name} WHERE Name = ?", (name,))
    row = cur.fetchone()
    if row:
        return row[0]
    conn.execute(f"INSERT INTO {table_name} (Name) VALUES (?)", (name,))
    conn.commit()
    new_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    return new_id


def get_or_create_pickup_point(conn, code):
    """Возвращает id пункта выдачи по коду, создаёт его при отсутствии."""
    # Считаем, что code — это число из столбца "Адрес пункта выдачи".
    # Будем использовать это число как Id. Если записи с таким Id нет, создаём.
    cur = conn.execute("SELECT Id FROM PickupPoints WHERE Id = ?", (code,))
    if cur.fetchone():
        return code
    # Создаём с пустым адресом (можно позже заполнить)
    conn.execute(
        "INSERT INTO PickupPoints (Id, Code, Address) VALUES (?, ?, ?)",
        (code, str(code), "Адрес не указан"),
    )
    conn.commit()
    print(f"Создан пункт выдачи с Id={code}")
    return code


def import_excel(file_path):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    # Чтение Excel
    df = pd.read_excel(file_path, sheet_name="Лист1")
    # Удаляем строки с полностью пустыми данными
    df = df.dropna(how="all")

    for idx, row in df.iterrows():
        order_number = row.get("Номер заказа")
        article_str = row.get("Артикул заказа")
        order_date_str = row.get("Дата заказа")
        pickup_point_id = row.get("Адрес пункта выдачи")
        customer_name = row.get("ФИО авторизированного клиента")

        # Пропускаем строки с отсутствием обязательных данных
        if pd.isna(order_number) or pd.isna(customer_name):
            print(f"Строка {idx+2}: пропущена (нет номера заказа или клиента)")
            continue

        # Преобразование даты заказа
        try:
            if isinstance(order_date_str, pd.Timestamp):
                order_date = order_date_str.strftime("%Y-%m-%d %H:%M:%S")
            else:
                # Пытаемся распарсить строку
                dt = pd.to_datetime(order_date_str, errors="coerce")
                if pd.isna(dt):
                    print(
                        f"Строка {idx+2}: неверный формат даты '{order_date_str}', пропускаем"
                    )
                    continue
                order_date = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            print(
                f"Строка {idx+2}: ошибка при разборе даты '{order_date_str}', пропускаем"
            )
            continue

        # Обработка пункта выдачи
        if pd.isna(pickup_point_id):
            pickup_point_id = None
        else:
            try:
                pickup_point_id = int(pickup_point_id)
            except ValueError:
                print(
                    f"Строка {idx+2}: неверный формат пункта выдачи '{pickup_point_id}', пропускаем"
                )
                continue

        # Вставляем заказ (пока без привязки к пункту выдачи, т.к. в Orders его нет)
        # Если нужно сохранять пункт выдачи, можно добавить поле в таблицу Orders,
        # но сейчас просто пропускаем.
        cur = conn.execute(
            """
            INSERT INTO Orders (OrderDate, CustomerName)
            VALUES (?, ?)
        """,
            (order_date, customer_name),
        )
        conn.commit()
        order_id = cur.lastrowid
        print(f"Добавлен заказ #{order_id} для {customer_name}")

        # Разбор артикулов
        items = parse_articles(article_str)
        if not items:
            print(f"Строка {idx+2}: нет товаров в заказе")
            continue

        for article_code, quantity in items:
            product_id = get_or_create_product(conn, article_code)
            # Получаем цену товара (текущую или 0)
            price_row = conn.execute(
                "SELECT Price FROM Products WHERE Id = ?", (product_id,)
            ).fetchone()
            price_at_sale = price_row[0] if price_row else 0.0

            conn.execute(
                """
                INSERT INTO OrderItems (OrderId, ProductId, Quantity, PriceAtSale)
                VALUES (?, ?, ?, ?)
            """,
                (order_id, product_id, quantity, price_at_sale),
            )
            conn.commit()
            print(
                f"  - товар {article_code} (id={product_id}), кол-во {quantity}, цена {price_at_sale}"
            )

    conn.close()
    print("Импорт завершён")


if __name__ == "__main__":
    # Путь к файлу Excel
    excel_file = Path(__file__).resolve().parent / "Заказ_import.xlsx"
    if not excel_file.exists():
        print(f"Файл {excel_file} не найден!")
    else:
        import_excel(excel_file)
