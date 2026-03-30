from __future__ import annotations

import sqlite3
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
from pathlib import Path
from uuid import uuid4

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from PIL import Image, ImageDraw, ImageOps
from werkzeug.datastructures import FileStorage

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "store.db"
STATIC_DIR = BASE_DIR / "static"
ASSETS_DIR = STATIC_DIR / "assets"
PRODUCTS_DIR = ASSETS_DIR / "products"
PLACEHOLDER_REL = "assets/picture.png"
ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_IMAGE_SIZE = (300, 200)

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key-in-production"
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024


def ensure_assets() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)

    placeholder = ASSETS_DIR / "picture.png"
    if not placeholder.exists():
        image = Image.new("RGB", MAX_IMAGE_SIZE, "#f2f2f2")
        draw = ImageDraw.Draw(image)
        draw.rectangle(
            (4, 4, MAX_IMAGE_SIZE[0] - 5, MAX_IMAGE_SIZE[1] - 5),
            outline="#b0b0b0",
            width=2,
        )
        draw.text((90, 90), "No image", fill="#666666")
        image.save(placeholder)


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc: BaseException | None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def table_count(conn: sqlite3.Connection, table_name: str) -> int:
    row = conn.execute(f"SELECT COUNT(1) AS cnt FROM {table_name};").fetchone()
    return int(row["cnt"]) if row else 0


def clear_product_form_lock() -> None:
    session.pop("product_form_lock", None)
    session.pop("product_form_lock_id", None)


def lock_product_form(mode: str, product_id: int | None = None) -> None:
    session["product_form_lock"] = mode
    if product_id is not None:
        session["product_form_lock_id"] = int(product_id)
    else:
        session.pop("product_form_lock_id", None)


def product_form_is_locked_for(product_id: int | None, mode: str) -> bool:
    locked_mode = session.get("product_form_lock")
    locked_id = session.get("product_form_lock_id")

    if locked_mode is None:
        return False

    if mode == "create":
        return True

    if locked_mode == "create":
        return True

    if product_id is None:
        return True

    return locked_id is not None and int(locked_id) != int(product_id)


def init_db() -> None:
    ensure_assets()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS Roles(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                Name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS Users(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                LastName TEXT NOT NULL,
                FirstName TEXT NOT NULL,
                MiddleName TEXT NOT NULL,
                Login TEXT NOT NULL UNIQUE,
                Password TEXT NOT NULL,
                RoleId INTEGER NOT NULL,
                FOREIGN KEY(RoleId) REFERENCES Roles(Id)
            );
            CREATE TABLE IF NOT EXISTS PickupPoints(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                Code TEXT NOT NULL,
                Address TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS Categories(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                Name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS Manufacturers(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                Name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS Suppliers(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                Name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS Units(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                Name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS Products(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                Name TEXT NOT NULL,
                CategoryId INTEGER NOT NULL,
                Description TEXT NOT NULL,
                ManufacturerId INTEGER NOT NULL,
                SupplierId INTEGER NOT NULL,
                Price REAL NOT NULL,
                UnitId INTEGER NOT NULL,
                QuantityInStock INTEGER NOT NULL,
                DiscountPercent INTEGER NOT NULL,
                ImagePath TEXT,
                FOREIGN KEY(CategoryId) REFERENCES Categories(Id),
                FOREIGN KEY(ManufacturerId) REFERENCES Manufacturers(Id),
                FOREIGN KEY(SupplierId) REFERENCES Suppliers(Id),
                FOREIGN KEY(UnitId) REFERENCES Units(Id)
            );

            CREATE TABLE IF NOT EXISTS Orders(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                OrderDate TEXT NOT NULL,
                CustomerName TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS OrderItems(
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                OrderId INTEGER NOT NULL,
                ProductId INTEGER NOT NULL,
                Quantity INTEGER NOT NULL,
                PriceAtSale REAL NOT NULL,
                FOREIGN KEY(OrderId) REFERENCES Orders(Id) ON DELETE CASCADE,
                FOREIGN KEY(ProductId) REFERENCES Products(Id) ON DELETE RESTRICT
            );
            """)

        if table_count(conn, "Roles") == 0:
            conn.executemany(
                "INSERT INTO Roles(Name) VALUES (?);",
                [("Гость",), ("Клиент",), ("Менеджер",), ("Администратор",)],
            )

        if table_count(conn, "Users") == 0:
            conn.executemany(
                """
                INSERT INTO Users(LastName, FirstName, MiddleName, Login, Password, RoleId)
                VALUES (?, ?, ?, ?, ?, (SELECT Id FROM Roles WHERE Name = ?));
                """,
                [
                    ("Иванов", "Иван", "Иванович", "client", "1234", "Клиент"),
                    ("Петров", "Пётр", "Петрович", "manager", "1234", "Менеджер"),
                    ("Сидоров", "Сидор", "Сидорович", "admin", "1234", "Администратор"),
                ],
            )

        if table_count(conn, "Categories") == 0:
            conn.executemany(
                "INSERT INTO Categories(Name) VALUES (?);",
                [
                    ("Бытовая техника",),
                    ("Электроника",),
                    ("Офисная техника",),
                    ("Мебель",),
                    ("Канцелярия",),
                ],
            )

        if table_count(conn, "Manufacturers") == 0:
            conn.executemany(
                "INSERT INTO Manufacturers(Name) VALUES (?);",
                [
                    ("AstraTech",),
                    ("NordHome",),
                    ("OfficePro",),
                    ("GreenLine",),
                    ("SoftWareLab",),
                ],
            )

        if table_count(conn, "Suppliers") == 0:
            conn.executemany(
                "INSERT INTO Suppliers(Name) VALUES (?);",
                [
                    ("Склад Север",),
                    ("Поставки Центр",),
                    ("Мега Логистика",),
                    ("ТоварПлюс",),
                ],
            )

        if table_count(conn, "Units") == 0:
            conn.executemany(
                "INSERT INTO Units(Name) VALUES (?);",
                [("шт.",), ("уп.",), ("компл.",)],
            )

        if table_count(conn, "Products") == 0:
            conn.executescript("""
                INSERT INTO Products(Name, CategoryId, Description, ManufacturerId, SupplierId, Price, UnitId, QuantityInStock, DiscountPercent, ImagePath)
                VALUES
                ('Кофемашина Aroma Pro', (SELECT Id FROM Categories WHERE Name='Бытовая техника'), 'Автоматическая кофемашина для дома и офиса с функцией автопромывки.', (SELECT Id FROM Manufacturers WHERE Name='AstraTech'), (SELECT Id FROM Suppliers WHERE Name='Склад Север'), 32990, (SELECT Id FROM Units WHERE Name='шт.'), 12, 20, 'assets/products/coffee.png'),

                ('Пылесос Cyclone 1200', (SELECT Id FROM Categories WHERE Name='Бытовая техника'), 'Мощный пылесос для сухой уборки с циклонным фильтром.', (SELECT Id FROM Manufacturers WHERE Name='NordHome'), (SELECT Id FROM Suppliers WHERE Name='Поставки Центр'), 15490, (SELECT Id FROM Units WHERE Name='шт.'), 0, 5, NULL),

                ('Чайник EcoHeat', (SELECT Id FROM Categories WHERE Name='Бытовая техника'), 'Электрический чайник с защитой от перегрева и автоотключением.', (SELECT Id FROM Manufacturers WHERE Name='NordHome'), (SELECT Id FROM Suppliers WHERE Name='ТоварПлюс'), 2990, (SELECT Id FROM Units WHERE Name='шт.'), 7, 0, 'assets/products/kettle.png'),

                ('Ноутбук OfficeBook 14', (SELECT Id FROM Categories WHERE Name='Электроника'), 'Универсальный ноутбук для офисных задач и дистанционной работы.', (SELECT Id FROM Manufacturers WHERE Name='SoftWareLab'), (SELECT Id FROM Suppliers WHERE Name='Мега Логистика'), 59990, (SELECT Id FROM Units WHERE Name='шт.'), 3, 10, 'assets/products/laptop.png'),

                ('Беспроводная мышь M1', (SELECT Id FROM Categories WHERE Name='Электроника'), 'Компактная беспроводная мышь с тихими кнопками.', (SELECT Id FROM Manufacturers WHERE Name='SoftWareLab'), (SELECT Id FROM Suppliers WHERE Name='Склад Север'), 1290, (SELECT Id FROM Units WHERE Name='шт.'), 45, 18, NULL),

                ('Принтер LaserJet X', (SELECT Id FROM Categories WHERE Name='Офисная техника'), 'Лазерный принтер для печати документов с высокой скоростью.', (SELECT Id FROM Manufacturers WHERE Name='OfficePro'), (SELECT Id FROM Suppliers WHERE Name='Поставки Центр'), 18990, (SELECT Id FROM Units WHERE Name='шт.'), 2, 16, 'assets/products/printer.png'),

                ('Наушники SoundWave', (SELECT Id FROM Categories WHERE Name='Электроника'), 'Наушники с мягкими амбушюрами и широким диапазоном частот.', (SELECT Id FROM Manufacturers WHERE Name='AstraTech'), (SELECT Id FROM Suppliers WHERE Name='Мега Логистика'), 5490, (SELECT Id FROM Units WHERE Name='шт.'), 0, 25, 'assets/products/headphones.png'),

                ('Монитор ViewMax 27', (SELECT Id FROM Categories WHERE Name='Электроника'), '27-дюймовый монитор с IPS-матрицей и тонкими рамками.', (SELECT Id FROM Manufacturers WHERE Name='OfficePro'), (SELECT Id FROM Suppliers WHERE Name='Склад Север'), 24990, (SELECT Id FROM Units WHERE Name='шт.'), 8, 12, 'assets/products/monitor.png'),

                ('Кресло Comfort Chair', (SELECT Id FROM Categories WHERE Name='Мебель'), 'Офисное кресло с регулируемой спинкой и подлокотниками.', (SELECT Id FROM Manufacturers WHERE Name='GreenLine'), (SELECT Id FROM Suppliers WHERE Name='ТоварПлюс'), 14990, (SELECT Id FROM Units WHERE Name='шт.'), 14, 0, NULL),

                ('Стеллаж OfficeRack', (SELECT Id FROM Categories WHERE Name='Мебель'), 'Металлический стеллаж для хранения документов и коробок.', (SELECT Id FROM Manufacturers WHERE Name='GreenLine'), (SELECT Id FROM Suppliers WHERE Name='Поставки Центр'), 8990, (SELECT Id FROM Units WHERE Name='шт.'), 0, 22, NULL);
                """)

        if table_count(conn, "Orders") == 0 and table_count(conn, "Products") > 0:
            conn.execute(
                "INSERT INTO Orders(OrderDate, CustomerName) VALUES (datetime('now'), ?);",
                ("Демонстрационный заказ",),
            )
            order_id = conn.execute(
                "SELECT Id FROM Orders ORDER BY Id DESC LIMIT 1;"
            ).fetchone()["Id"]
            conn.execute(
                """
                INSERT INTO OrderItems(OrderId, ProductId, Quantity, PriceAtSale)
                VALUES (?, ?, ?, ?);
                """,
                (order_id, 1, 1, 32990.0),
            )

        conn.commit()
    finally:
        conn.close()


def current_user() -> dict[str, str] | None:
    if "display_name" not in session:
        return None
    return {
        "display_name": session.get("display_name", "Гость"),
        "role_name": session.get("role_name", "Гость"),
        "login": session.get("login", ""),
        "auth_type": session.get("auth_type", "guest"),
    }


@app.before_request
def inject_user() -> None:
    g.user = current_user()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Сначала войдите в систему или выберите режим гостя.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Сначала войдите в систему.", "warning")
            return redirect(url_for("login"))
        if g.user["role_name"] != "Администратор":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def fetch_user(login: str, password: str) -> dict | None:
    db = get_db()
    row = db.execute(
        """
        SELECT
            u.Id,
            u.LastName,
            u.FirstName,
            u.MiddleName,
            u.Login,
            r.Name AS RoleName
        FROM Users u
        INNER JOIN Roles r ON r.Id = u.RoleId
        WHERE u.Login = ? AND u.Password = ?;
        """,
        (login, password),
    ).fetchone()
    return dict(row) if row else None


def get_lookup_data() -> dict[str, list[sqlite3.Row]]:
    db = get_db()
    return {
        "categories": db.execute(
            "SELECT Id, Name FROM Categories ORDER BY Name;"
        ).fetchall(),
        "manufacturers": db.execute(
            "SELECT Id, Name FROM Manufacturers ORDER BY Name;"
        ).fetchall(),
        "suppliers": db.execute(
            "SELECT Id, Name FROM Suppliers ORDER BY Name;"
        ).fetchall(),
        "units": db.execute("SELECT Id, Name FROM Units ORDER BY Name;").fetchall(),
    }


def product_image_url(image_path: str | None) -> str:
    if image_path:
        full = BASE_DIR / "static" / image_path
        if full.exists():
            return url_for("static", filename=image_path)
    return url_for("static", filename=PLACEHOLDER_REL)


def fetch_products(
    query: str | None = None, sort: str | None = None, supplier_id: int | None = None
) -> list[dict]:
    db = get_db()
    rows = db.execute("""
        SELECT
            p.Id,
            p.Name,
            c.Name AS CategoryName,
            p.Description,
            m.Name AS ManufacturerName,
            s.Id AS SupplierId,
            s.Name AS SupplierName,
            p.Price,
            u.Name AS UnitName,
            p.QuantityInStock,
            p.DiscountPercent,
            p.ImagePath
        FROM Products p
        INNER JOIN Categories c ON c.Id = p.CategoryId
        INNER JOIN Manufacturers m ON m.Id = p.ManufacturerId
        INNER JOIN Suppliers s ON s.Id = p.SupplierId
        INNER JOIN Units u ON u.Id = p.UnitId
        ORDER BY p.Id;
        """).fetchall()

    products: list[dict] = []
    search_query = query.lower().strip() if query else ""
    for row in rows:
        searchable = " ".join(
            [
                str(row["Name"]),
                str(row["CategoryName"]),
                str(row["Description"]),
                str(row["ManufacturerName"]),
                str(row["SupplierName"]),
                str(row["UnitName"]),
            ]
        ).lower()

        if search_query and search_query not in searchable:
            continue

        row_supplier_id = int(row["SupplierId"])
        if supplier_id is not None and row_supplier_id != supplier_id:
            continue

        price = Decimal(str(row["Price"])).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        discount_percent = int(row["DiscountPercent"])
        quantity_in_stock = int(row["QuantityInStock"])
        final_price = (price * Decimal(100 - discount_percent) / Decimal(100)).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

        products.append(
            {
                "id": int(row["Id"]),
                "name": str(row["Name"]),
                "category_name": str(row["CategoryName"]),
                "description": str(row["Description"]),
                "manufacturer_name": str(row["ManufacturerName"]),
                "supplier_id": row_supplier_id,
                "supplier_name": str(row["SupplierName"]),
                "price": price,
                "price_text": f"{price:,.2f} ₽".replace(",", " "),
                "final_price": final_price,
                "final_price_text": f"{final_price:,.2f} ₽".replace(",", " "),
                "unit_name": str(row["UnitName"]),
                "quantity_in_stock": quantity_in_stock,
                "stock_text": str(quantity_in_stock),
                "discount_percent": discount_percent,
                "discount_text": (
                    f"{discount_percent}%" if discount_percent > 0 else "—"
                ),
                "has_discount": discount_percent > 0,
                "is_high_discount": discount_percent > 15,
                "is_out_of_stock": quantity_in_stock <= 0,
                "image_url": product_image_url(row["ImagePath"]),
            }
        )

    if sort == "asc":
        products.sort(
            key=lambda item: (item["quantity_in_stock"], item["name"].lower())
        )
    elif sort == "desc":
        products.sort(
            key=lambda item: (item["quantity_in_stock"], item["name"].lower()),
            reverse=True,
        )

    return products


def fetch_product_by_id(product_id: int) -> dict | None:
    db = get_db()
    row = db.execute(
        """
        SELECT
            p.*,
            c.Name AS CategoryName,
            m.Name AS ManufacturerName,
            s.Name AS SupplierName,
            u.Name AS UnitName
        FROM Products p
        INNER JOIN Categories c ON c.Id = p.CategoryId
        INNER JOIN Manufacturers m ON m.Id = p.ManufacturerId
        INNER JOIN Suppliers s ON s.Id = p.SupplierId
        INNER JOIN Units u ON u.Id = p.UnitId
        WHERE p.Id = ?;
        """,
        (product_id,),
    ).fetchone()

    if row is None:
        return None

    return {
        "Id": int(row["Id"]),
        "Name": row["Name"],
        "CategoryId": int(row["CategoryId"]),
        "Description": row["Description"],
        "ManufacturerId": int(row["ManufacturerId"]),
        "SupplierId": int(row["SupplierId"]),
        "Price": Decimal(str(row["Price"])).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        ),
        "UnitId": int(row["UnitId"]),
        "QuantityInStock": int(row["QuantityInStock"]),
        "DiscountPercent": int(row["DiscountPercent"]),
        "ImagePath": row["ImagePath"],
        "CategoryName": row["CategoryName"],
        "ManufacturerName": row["ManufacturerName"],
        "SupplierName": row["SupplierName"],
        "UnitName": row["UnitName"],
    }


def validate_product_form(data) -> dict[str, object]:
    errors: list[str] = []

    name = data.get("name", "").strip()
    description = data.get("description", "").strip()

    if not name:
        errors.append("Заполните наименование товара.")
    if not description:
        errors.append("Заполните описание товара.")

    def parse_int_field(
        field: str,
        label: str,
        min_value: int | None = None,
        max_value: int | None = None,
    ) -> int | None:
        raw = data.get(field, "").strip()
        if raw == "":
            errors.append(f"Поле «{label}» обязательно для заполнения.")
            return None
        try:
            value = int(raw)
        except ValueError:
            errors.append(f"Поле «{label}» должно содержать целое число.")
            return None
        if min_value is not None and value < min_value:
            errors.append(f"Поле «{label}» не может быть меньше {min_value}.")
        if max_value is not None and value > max_value:
            errors.append(f"Поле «{label}» не может быть больше {max_value}.")
        return value

    def parse_decimal_field(
        field: str, label: str, min_value: Decimal | None = None
    ) -> Decimal | None:
        raw = data.get(field, "").strip().replace(",", ".")
        if raw == "":
            errors.append(f"Поле «{label}» обязательно для заполнения.")
            return None
        try:
            value = Decimal(raw).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except (InvalidOperation, ValueError):
            errors.append(
                f"Поле «{label}» должно быть числом. Используйте точку или запятую для сотых."
            )
            return None
        if min_value is not None and value < min_value:
            errors.append(f"Поле «{label}» не может быть отрицательным.")
        return value

    cleaned = {
        "name": name,
        "description": description,
        "category_id": parse_int_field("category_id", "Категория"),
        "manufacturer_id": parse_int_field("manufacturer_id", "Производитель"),
        "supplier_id": parse_int_field("supplier_id", "Поставщик"),
        "unit_id": parse_int_field("unit_id", "Единица измерения"),
        "quantity_in_stock": parse_int_field(
            "quantity_in_stock", "Количество на складе", min_value=0
        ),
        "discount_percent": parse_int_field(
            "discount_percent", "Действующая скидка", min_value=0, max_value=100
        ),
        "price": parse_decimal_field("price", "Цена", min_value=Decimal("0.00")),
    }

    return {"cleaned": cleaned, "errors": errors}


def save_uploaded_image(
    uploaded_file: FileStorage, old_image_path: str | None = None
) -> str:
    suffix = Path(uploaded_file.filename.lower()).suffix
    if suffix not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            "Разрешены только изображения форматов PNG, JPG, JPEG или WEBP."
        )

    try:
        uploaded_file.stream.seek(0)
        with Image.open(uploaded_file.stream) as img:
            img = img.convert("RGB")
            fitted = ImageOps.fit(img, MAX_IMAGE_SIZE, method=Image.Resampling.LANCZOS)
            filename = f"{uuid4().hex}.png"
            full_path = PRODUCTS_DIR / filename
            fitted.save(full_path, format="PNG")
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            "Не удалось обработать загруженное изображение. Проверьте, что файл действительно является картинкой."
        ) from exc

    if old_image_path and old_image_path != PLACEHOLDER_REL:
        old_full = BASE_DIR / "static" / old_image_path
        if old_full.exists():
            old_full.unlink()

    return f"assets/products/{filename}"


def delete_image_file(image_path: str | None) -> None:
    if image_path and image_path != PLACEHOLDER_REL:
        full = BASE_DIR / "static" / image_path
        if full.exists():
            full.unlink()


@app.errorhandler(403)
def forbidden(_exc):
    return (
        render_template(
            "error.html",
            title="Запрещено",
            error_title="Доступ запрещён",
            error_icon="⛔",
            error_text="У вас недостаточно прав для выполнения этого действия. Для работы с добавлением, редактированием и удалением товаров войдите под учётной записью администратора.",
            back_url=url_for("dashboard") if g.user else url_for("login"),
        ),
        403,
    )


@app.errorhandler(404)
def not_found(_exc):
    return (
        render_template(
            "error.html",
            title="Страница не найдена",
            error_title="Страница не найдена",
            error_icon="ℹ️",
            error_text="Запрошенная страница отсутствует. Проверьте адрес или вернитесь назад в каталог.",
            back_url=url_for("dashboard") if g.user else url_for("login"),
        ),
        404,
    )


@app.errorhandler(413)
def too_large(_exc):
    return (
        render_template(
            "error.html",
            title="Файл слишком большой",
            error_title="Файл слишком большой",
            error_icon="⚠️",
            error_text="Загруженное изображение превышает допустимый размер. Выберите файл меньшего объёма и попробуйте ещё раз.",
            back_url=url_for("dashboard"),
        ),
        413,
    )


@app.errorhandler(500)
def internal_error(_exc):
    return (
        render_template(
            "error.html",
            title="Ошибка сервера",
            error_title="Внутренняя ошибка",
            error_icon="⚠️",
            error_text="Произошла непредвиденная ошибка на стороне приложения. Повторите действие ещё раз. Если ошибка повторяется, проверьте данные формы и журнал ошибок.",
            back_url=url_for("dashboard") if g.user else url_for("login"),
        ),
        500,
    )


@app.route("/")
def index():
    if g.user is None:
        return redirect(url_for("login"))
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if "guest_login" in request.form:
            session.clear()
            session["auth_type"] = "guest"
            session["display_name"] = "Гость"
            session["role_name"] = "Гость"
            session["login"] = ""
            flash("Вы вошли в систему в режиме гостя.", "info")
            return redirect(url_for("dashboard"))

        login_value = request.form.get("login", "").strip()
        password_value = request.form.get("password", "")

        if not login_value or not password_value:
            flash("Введите логин и пароль. Без этих данных вход невозможен.", "warning")
            return redirect(url_for("login"))

        user = fetch_user(login_value, password_value)
        if user is None:
            flash(
                "Неверный логин или пароль. Проверьте раскладку, регистр символов и повторите попытку.",
                "danger",
            )
            return redirect(url_for("login"))

        session.clear()
        session["auth_type"] = "user"
        session["display_name"] = (
            f'{user["LastName"]} {user["FirstName"]} {user["MiddleName"]}'.strip()
        )
        session["role_name"] = user["RoleName"]
        session["login"] = user["Login"]
        session["user_id"] = user["Id"]
        flash(f"Добро пожаловать, {session['display_name']}!", "success")
        return redirect(url_for("dashboard"))

    return render_template("login.html", title="Вход в систему", user=g.user)


@app.route("/dashboard")
@login_required
def dashboard():
    clear_product_form_lock()

    search_query = request.args.get("q", "").strip()
    sort = request.args.get("sort", "").strip()
    supplier_raw = request.args.get("supplier", "").strip()

    supplier_id = None
    if supplier_raw.isdigit():
        supplier_id = int(supplier_raw)

    role_name = g.user["role_name"]

    db = get_db()
    products = fetch_products(
        query=search_query if search_query else None,
        sort=sort if sort in {"asc", "desc"} else None,
        supplier_id=supplier_id,
    )
    suppliers = db.execute("SELECT Id, Name FROM Suppliers ORDER BY Name;").fetchall()

    role_ui = {
        "Гость": {
            "title": "Просмотр каталога",
            "description": "Гостевой режим позволяет просматривать товары без авторизации.",
        },
        "Клиент": {
            "title": "Покупательский интерфейс",
            "description": "Просмотр каталога, оформление заказа и история покупок.",
        },
        "Менеджер": {
            "title": "Работа с ассортиментом",
            "description": "Контроль остатков, скидок и подготовка товаров к продаже.",
        },
        "Администратор": {
            "title": "Полный доступ",
            "description": "Настройка справочников, пользователей, товаров и параметров системы.",
        },
    }.get(
        role_name,
        {
            "title": "Просмотр каталога",
            "description": "Доступен просмотр товаров и поиск по каталогу.",
        },
    )

    return render_template(
        "dashboard.html",
        title="Главная",
        user=g.user,
        role_name=role_name,
        role_ui=role_ui,
        products=products,
        search_query=search_query,
        sort=sort,
        suppliers=suppliers,
        selected_supplier_id=supplier_id,
        show_controls=role_name in {"Менеджер", "Администратор"},
        can_manage=role_name == "Администратор",
    )


@app.route("/action/<action_name>")
@login_required
def action_page(action_name: str):
    role_name = g.user["role_name"]
    messages = {
        "info": "На этом этапе реализован просмотр каталога и базовые действия навигации.",
        "orders": "Раздел истории заказов будет добавлен на следующем этапе.",
        "order": "Оформление заказа будет добавлено на следующем этапе.",
        "stock": "Редактирование остатков будет добавлено на следующем этапе.",
        "request": "Формирование заявки будет добавлено на следующем этапе.",
        "users": "Управление пользователями будет добавлено на следующем этапе.",
        "settings": "Настройки системы будут добавлены на следующем этапе.",
    }
    message = messages.get(action_name, "Функция будет добавлена на следующем этапе.")
    return render_template(
        "action.html",
        title="Действие",
        user=g.user,
        role_name=role_name,
        action_name=action_name,
        message=message,
    )


@app.route("/product/new", methods=["GET", "POST"])
@login_required
@admin_required
def create_product():
    if request.method == "GET":
        if product_form_is_locked_for(None, "create"):
            flash(
                "У вас уже открыта форма добавления или редактирования товара. Завершите текущее окно перед открытием нового.",
                "warning",
            )
            return redirect(url_for("dashboard"))
        lock_product_form("create")

    db = get_db()
    lookups = get_lookup_data()

    if request.method == "POST":
        result = validate_product_form(request.form)
        cleaned = result["cleaned"]
        errors = result["errors"]

        if errors:
            for error in errors:
                flash(error, "danger")
            form_values = {
                "Id": None,
                "Name": cleaned["name"],
                "CategoryId": cleaned["category_id"],
                "Description": cleaned["description"],
                "ManufacturerId": cleaned["manufacturer_id"],
                "SupplierId": cleaned["supplier_id"],
                "Price": (
                    cleaned["price"]
                    if cleaned["price"] is not None
                    else Decimal("0.00")
                ),
                "UnitId": cleaned["unit_id"],
                "QuantityInStock": (
                    cleaned["quantity_in_stock"]
                    if cleaned["quantity_in_stock"] is not None
                    else 0
                ),
                "DiscountPercent": (
                    cleaned["discount_percent"]
                    if cleaned["discount_percent"] is not None
                    else 0
                ),
                "ImagePath": PLACEHOLDER_REL,
            }
            return render_template(
                "product_form.html",
                title="Добавление товара",
                user=g.user,
                mode="create",
                product=form_values,
                lookups=lookups,
                product_id_display=None,
            )

        image_path = PLACEHOLDER_REL
        uploaded_file = request.files.get("image")
        if uploaded_file and uploaded_file.filename:
            try:
                image_path = save_uploaded_image(uploaded_file)
            except ValueError as exc:
                flash(str(exc), "danger")
                form_values = {
                    "Id": None,
                    "Name": cleaned["name"],
                    "CategoryId": cleaned["category_id"],
                    "Description": cleaned["description"],
                    "ManufacturerId": cleaned["manufacturer_id"],
                    "SupplierId": cleaned["supplier_id"],
                    "Price": (
                        cleaned["price"]
                        if cleaned["price"] is not None
                        else Decimal("0.00")
                    ),
                    "UnitId": cleaned["unit_id"],
                    "QuantityInStock": (
                        cleaned["quantity_in_stock"]
                        if cleaned["quantity_in_stock"] is not None
                        else 0
                    ),
                    "DiscountPercent": (
                        cleaned["discount_percent"]
                        if cleaned["discount_percent"] is not None
                        else 0
                    ),
                    "ImagePath": PLACEHOLDER_REL,
                }
                return render_template(
                    "product_form.html",
                    title="Добавление товара",
                    user=g.user,
                    mode="create",
                    product=form_values,
                    lookups=lookups,
                    product_id_display=None,
                )

        db.execute(
            """
            INSERT INTO Products(
                Name, CategoryId, Description, ManufacturerId, SupplierId,
                Price, UnitId, QuantityInStock, DiscountPercent, ImagePath
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                cleaned["name"],
                cleaned["category_id"],
                cleaned["description"],
                cleaned["manufacturer_id"],
                cleaned["supplier_id"],
                float(cleaned["price"]),
                cleaned["unit_id"],
                cleaned["quantity_in_stock"],
                cleaned["discount_percent"],
                image_path,
            ),
        )
        db.commit()
        clear_product_form_lock()
        flash("Товар успешно добавлен. Список товаров обновлён.", "success")
        return redirect(url_for("dashboard"))

    next_id_row = db.execute(
        "SELECT COALESCE(MAX(Id), 0) + 1 AS next_id FROM Products;"
    ).fetchone()
    product_id_display = int(next_id_row["next_id"]) if next_id_row else 1

    empty_product = {
        "Id": None,
        "Name": "",
        "CategoryId": lookups["categories"][0]["Id"] if lookups["categories"] else None,
        "Description": "",
        "ManufacturerId": (
            lookups["manufacturers"][0]["Id"] if lookups["manufacturers"] else None
        ),
        "SupplierId": lookups["suppliers"][0]["Id"] if lookups["suppliers"] else None,
        "Price": Decimal("0.00"),
        "UnitId": lookups["units"][0]["Id"] if lookups["units"] else None,
        "QuantityInStock": 0,
        "DiscountPercent": 0,
        "ImagePath": PLACEHOLDER_REL,
    }

    return render_template(
        "product_form.html",
        title="Добавление товара",
        user=g.user,
        mode="create",
        product=empty_product,
        lookups=lookups,
        product_id_display=product_id_display,
    )


@app.route("/product/<int:product_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_product(product_id: int):
    if request.method == "GET":
        if product_form_is_locked_for(product_id, "edit"):
            flash(
                "У вас уже открыта другая форма товара. Сначала завершите текущее редактирование.",
                "warning",
            )
            return redirect(url_for("dashboard"))
        lock_product_form("edit", product_id)

    db = get_db()
    existing = fetch_product_by_id(product_id)
    if existing is None:
        clear_product_form_lock()
        flash(
            "Товар не найден. Возможно, он был удалён или ID указан неверно.", "danger"
        )
        return redirect(url_for("dashboard"))

    lookups = get_lookup_data()

    if request.method == "POST":
        old_image_path = existing["ImagePath"]
        result = validate_product_form(request.form)
        cleaned = result["cleaned"]
        errors = result["errors"]

        if errors:
            for error in errors:
                flash(error, "danger")
            form_values = {
                "Id": existing["Id"],
                "Name": cleaned["name"] or existing["Name"],
                "CategoryId": (
                    cleaned["category_id"]
                    if cleaned["category_id"] is not None
                    else existing["CategoryId"]
                ),
                "Description": cleaned["description"] or existing["Description"],
                "ManufacturerId": (
                    cleaned["manufacturer_id"]
                    if cleaned["manufacturer_id"] is not None
                    else existing["ManufacturerId"]
                ),
                "SupplierId": (
                    cleaned["supplier_id"]
                    if cleaned["supplier_id"] is not None
                    else existing["SupplierId"]
                ),
                "Price": (
                    cleaned["price"]
                    if cleaned["price"] is not None
                    else existing["Price"]
                ),
                "UnitId": (
                    cleaned["unit_id"]
                    if cleaned["unit_id"] is not None
                    else existing["UnitId"]
                ),
                "QuantityInStock": (
                    cleaned["quantity_in_stock"]
                    if cleaned["quantity_in_stock"] is not None
                    else existing["QuantityInStock"]
                ),
                "DiscountPercent": (
                    cleaned["discount_percent"]
                    if cleaned["discount_percent"] is not None
                    else existing["DiscountPercent"]
                ),
                "ImagePath": old_image_path or PLACEHOLDER_REL,
            }
            return render_template(
                "product_form.html",
                title="Редактирование товара",
                user=g.user,
                mode="edit",
                product=form_values,
                lookups=lookups,
                product_id_display=existing["Id"],
            )

        image_path = old_image_path or PLACEHOLDER_REL
        uploaded_file = request.files.get("image")
        if uploaded_file and uploaded_file.filename:
            try:
                image_path = save_uploaded_image(uploaded_file, old_image_path)
            except ValueError as exc:
                flash(str(exc), "danger")
                form_values = {
                    "Id": existing["Id"],
                    "Name": cleaned["name"] or existing["Name"],
                    "CategoryId": (
                        cleaned["category_id"]
                        if cleaned["category_id"] is not None
                        else existing["CategoryId"]
                    ),
                    "Description": cleaned["description"] or existing["Description"],
                    "ManufacturerId": (
                        cleaned["manufacturer_id"]
                        if cleaned["manufacturer_id"] is not None
                        else existing["ManufacturerId"]
                    ),
                    "SupplierId": (
                        cleaned["supplier_id"]
                        if cleaned["supplier_id"] is not None
                        else existing["SupplierId"]
                    ),
                    "Price": (
                        cleaned["price"]
                        if cleaned["price"] is not None
                        else existing["Price"]
                    ),
                    "UnitId": (
                        cleaned["unit_id"]
                        if cleaned["unit_id"] is not None
                        else existing["UnitId"]
                    ),
                    "QuantityInStock": (
                        cleaned["quantity_in_stock"]
                        if cleaned["quantity_in_stock"] is not None
                        else existing["QuantityInStock"]
                    ),
                    "DiscountPercent": (
                        cleaned["discount_percent"]
                        if cleaned["discount_percent"] is not None
                        else existing["DiscountPercent"]
                    ),
                    "ImagePath": old_image_path or PLACEHOLDER_REL,
                }
                return render_template(
                    "product_form.html",
                    title="Редактирование товара",
                    user=g.user,
                    mode="edit",
                    product=form_values,
                    lookups=lookups,
                    product_id_display=existing["Id"],
                )

        db.execute(
            """
            UPDATE Products
            SET Name = ?, CategoryId = ?, Description = ?, ManufacturerId = ?, SupplierId = ?,
                Price = ?, UnitId = ?, QuantityInStock = ?, DiscountPercent = ?, ImagePath = ?
            WHERE Id = ?;
            """,
            (
                cleaned["name"],
                cleaned["category_id"],
                cleaned["description"],
                cleaned["manufacturer_id"],
                cleaned["supplier_id"],
                float(cleaned["price"]),
                cleaned["unit_id"],
                cleaned["quantity_in_stock"],
                cleaned["discount_percent"],
                image_path,
                product_id,
            ),
        )
        db.commit()
        clear_product_form_lock()
        flash("Товар успешно обновлён. Список товаров обновлён.", "success")
        return redirect(url_for("dashboard"))

    return render_template(
        "product_form.html",
        title="Редактирование товара",
        user=g.user,
        mode="edit",
        product=existing,
        lookups=lookups,
        product_id_display=existing["Id"],
    )


@app.route("/product/cancel")
@login_required
def cancel_product_form():
    clear_product_form_lock()
    flash("Редактирование или добавление товара отменено.", "info")
    return redirect(url_for("dashboard"))


@app.route("/product/<int:product_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_product(product_id: int):
    db = get_db()
    existing = fetch_product_by_id(product_id)
    if existing is None:
        flash("Товар уже отсутствует в базе данных.", "warning")
        return redirect(url_for("dashboard"))

    try:
        db.execute("DELETE FROM Products WHERE Id = ?;", (product_id,))
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        flash(
            "Удаление невозможно: товар участвует как минимум в одном заказе. Сначала удалите или скорректируйте связанные записи заказа, после чего повторите удаление.",
            "danger",
        )
        return redirect(url_for("dashboard"))

    delete_image_file(existing["ImagePath"])
    flash("Товар удалён. Список товаров обновлён.", "success")
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    clear_product_form_lock()
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
