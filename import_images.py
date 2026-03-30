import sqlite3
import pandas as pd
from pathlib import Path
import shutil

DB_PATH = Path(__file__).resolve().parent / "store.db"
STATIC_PRODUCTS_DIR = Path(__file__).resolve().parent / "static" / "assets" / "products"


def ensure_products_dir():
    STATIC_PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)


def copy_image(src_path, dst_name=None):
    """Копирует изображение в папку static/assets/products/"""
    ensure_products_dir()
    if dst_name is None:
        dst_name = src_path.name
    dst = STATIC_PRODUCTS_DIR / dst_name
    shutil.copy2(src_path, dst)
    return f"assets/products/{dst_name}"


def import_images_from_excel(
    excel_path,
    id_column="Id",
    name_column="Name",
    image_column="ImagePath",
    image_folder=None,
):
    """
    Обновляет поле ImagePath в таблице Products.
    - id_column: название столбца с Id товара (если есть)
    - name_column: название столбца с названием товара (используется, если нет Id)
    - image_column: название столбца с путём/именем файла
    - image_folder: папка, где лежат исходные изображения (если не указана, то считается, что пути относительные)
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")

    try:
        df = pd.read_excel(excel_path, dtype=str)
    except Exception as e:
        print(f"Ошибка чтения файла: {e}")
        return

    required = (
        [id_column, name_column, image_column]
        if id_column
        else [name_column, image_column]
    )
    for col in required:
        if col not in df.columns:
            print(f"В файле отсутствует столбец '{col}'")
            return

    updated = 0
    skipped = 0

    for idx, row in df.iterrows():
        # Определяем товар
        if id_column and pd.notna(row[id_column]):
            try:
                product_id = int(row[id_column])
            except ValueError:
                print(f"Строка {idx + 2}: неверный Id '{row[id_column]}', пропущена")
                skipped += 1
                continue
            product = conn.execute(
                "SELECT Id, Name FROM Products WHERE Id = ?", (product_id,)
            ).fetchone()
        else:
            # Поиск по названию
            name = str(row[name_column]).strip() if pd.notna(row[name_column]) else ""
            if not name:
                print(f"Строка {idx + 2}: пустое название, пропущена")
                skipped += 1
                continue
            product = conn.execute(
                "SELECT Id, Name FROM Products WHERE Name = ?", (name,)
            ).fetchone()
            if not product:
                print(f"Строка {idx + 2}: товар с названием '{name}' не найден")
                skipped += 1
                continue
            product_id = product["Id"]

        if product is None:
            print(f"Строка {idx + 2}: товар не найден, пропущена")
            skipped += 1
            continue

        # Получаем путь к изображению
        image_value = (
            str(row[image_column]).strip() if pd.notna(row[image_column]) else ""
        )
        if not image_value:
            print(f"Строка {idx + 2}: пустой путь к изображению, пропущена")
            skipped += 1
            continue

        # Если указан image_folder, копируем файл
        if image_folder:
            src = Path(image_folder) / image_value
            if src.exists():
                # Копируем и получаем относительный путь
                rel_path = copy_image(src)
                print(f"Строка {idx + 2}: скопирован файл {src.name} в {rel_path}")
            else:
                print(f"Строка {idx + 2}: файл {src} не найден, пропущена")
                skipped += 1
                continue
        else:
            # Предполагаем, что image_value уже является корректным относительным путём от static
            rel_path = image_value

        # Обновляем запись
        conn.execute(
            "UPDATE Products SET ImagePath = ? WHERE Id = ?", (rel_path, product_id)
        )
        conn.commit()
        updated += 1
        print(
            f"Обновлён товар '{product['Name']}' (id={product_id}): ImagePath = {rel_path}"
        )

    conn.close()
    print(f"\nГотово. Обновлено: {updated}, пропущено: {skipped}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(
            "Использование: python import_images.py путь_к_Tovar.xlsx [папка_с_изображениями]"
        )
        sys.exit(1)
    excel_path = sys.argv[1]
    image_folder = sys.argv[2] if len(sys.argv) > 2 else None
    import_images_from_excel(
        excel_path,
        id_column="Id",
        name_column="Name",
        image_column="ImagePath",
        image_folder=image_folder,
    )
