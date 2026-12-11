import os
from argon2 import PasswordHasher
from sqlalchemy.orm import Session

from app.config import DATABASE_PATH
from app.models import (
    Address,
    AuditLog,
    Category,
    Order,
    OrderItem,
    Payment,
    Product,
    ProductImage,
    User,
    Wishlist,
)
from database.db import Base, SessionLocal, engine

ph = PasswordHasher()


def hash_password(password: str) -> str:
    return ph.hash(password)


def seed_data(db: Session) -> None:
    if db.query(Category).count() > 0:
        return

    categories = [
        Category(name="Electric Sedans", slug="sedan", description="Aerodynamic luxury and long-range electric sedans."),
        Category(name="Electric SUVs", slug="suv", description="Spacious all-wheel-drive family and adventure SUVs."),
        Category(name="Performance & Hyper EVs", slug="performance", description="Track-ready dual & tri-motor electric coupes."),
        Category(name="Trucks & Charging", slug="trucks-charging", description="Electric utility pickups and home/network charging."),
    ]
    db.add_all(categories)
    db.flush()

    cat_map = {c.slug: c.id for c in categories}

    products_data = [
        {
            "category": "sedan",
            "name": "Tesla Model S Plaid",
            "slug": "tesla-model-s-plaid",
            "brand": "Tesla",
            "model_year": 2026,
            "price": 99990.0,
            "range_km": 560,
            "battery_kwh": 100.0,
            "charging_time": "22 min (10-80% Supercharger)",
            "horsepower": 1020,
            "top_speed_kmh": 322,
            "seats": 5,
            "charging_system": "NACS 250kW Supercharger",
            "stock": 12,
            "is_featured": True,
            "description": "Tri-motor all-wheel-drive flagship electric sedan delivering 0-100 km/h in 2.1 seconds with torque vectoring and panoramic glass roof.",
            "images": [
                "/static/images/tesla-model-s.jpg",
                "/static/images/tesla-model-s-front.jpg",
                "/static/images/tesla-model-s-profile.jpg",
            ],
        },
        {
            "category": "suv",
            "name": "Rivian R1S Dual Standard",
            "slug": "rivian-r1s-dual-standard",
            "brand": "Rivian",
            "model_year": 2026,
            "price": 76990.0,
            "range_km": 435,
            "battery_kwh": 92.5,
            "charging_time": "30 min (10-80% DC)",
            "horsepower": 533,
            "top_speed_kmh": 200,
            "seats": 7,
            "charging_system": "CCS1 / NACS 220kW Fast Charge",
            "stock": 15,
            "is_featured": True,
            "description": "Three-row all-electric adventure SUV featuring adaptive air suspension, generous cargo capacity, and off-road capability.",
            "images": [
                "/static/images/rivian-r1s.jpg",
                "/static/images/rivian-r1s-front.jpg",
                "/static/images/rivian-r1s-profile.jpg",
            ],
        },
        {
            "category": "performance",
            "name": "Porsche Taycan",
            "slug": "porsche-taycan",
            "brand": "Porsche",
            "model_year": 2026,
            "price": 99400.0,
            "range_km": 590,
            "battery_kwh": 89.0,
            "charging_time": "18 min (10-80% 800V DC)",
            "horsepower": 402,
            "top_speed_kmh": 230,
            "seats": 4,
            "charging_system": "800V CCS1 / J1772 up to 320kW",
            "stock": 8,
            "is_featured": True,
            "description": "Precision-engineered German electric sports sedan with 800-volt battery architecture and active Porsche chassis dynamics.",
            "images": [
                "/static/images/porsche-taycan.jpg",
                "/static/images/porsche-taycan-front.jpg",
                "/static/images/porsche-taycan-profile.jpg",
            ],
        },
        {
            "category": "trucks-charging",
            "name": "Tesla Cybertruck AWD",
            "slug": "tesla-cybertruck-awd",
            "brand": "Tesla",
            "model_year": 2025,
            "price": 79990.0,
            "range_km": 523,
            "battery_kwh": 123.0,
            "charging_time": "27 min (10-80% V4 Supercharger)",
            "horsepower": 600,
            "top_speed_kmh": 180,
            "seats": 5,
            "charging_system": "800V NACS V4 up to 325kW",
            "stock": 14,
            "is_featured": True,
            "description": "Ultra-hard stainless-steel exoskeleton electric pickup with steer-by-wire, four-wheel steering, and 11,000 lbs towing capacity.",
            "images": [
                "/static/images/tesla-cybertruck.jpg",
                "/static/images/tesla-cybertruck-front.jpg",
                "/static/images/tesla-cybertruck-profile.jpg",
            ],
        },
        {
            "category": "sedan",
            "name": "Tesla Model 3 RWD",
            "slug": "tesla-model-3-rwd",
            "brand": "Tesla",
            "model_year": 2026,
            "price": 38630.0,
            "range_km": 438,
            "battery_kwh": 60.0,
            "charging_time": "25 min (10-80% Supercharger)",
            "horsepower": 271,
            "top_speed_kmh": 201,
            "seats": 5,
            "charging_system": "NACS Supercharger 170kW",
            "stock": 24,
            "is_featured": True,
            "description": "Refined Highland-generation compact electric sedan featuring acoustic glass, ambient cabin lighting, and class-leading efficiency.",
            "images": [
                "/static/images/tesla-model-3.jpg",
                "/static/images/tesla-model-3-front.jpg",
                "/static/images/tesla-model-3-profile.jpg",
            ],
        },
        {
            "category": "sedan",
            "name": "Hyundai IONIQ 6 SE Long Range",
            "slug": "hyundai-ioniq-6-se",
            "brand": "Hyundai",
            "model_year": 2025,
            "price": 42700.0,
            "range_km": 550,
            "battery_kwh": 77.4,
            "charging_time": "18 min (10-80% 350kW DC)",
            "horsepower": 225,
            "top_speed_kmh": 185,
            "seats": 5,
            "charging_system": "800V E-GMP CCS / V2L",
            "stock": 18,
            "is_featured": False,
            "description": "Aerodynamic electric streamliner (0.21 Cd) built on the 800V E-GMP platform with ultra-rapid charging and Vehicle-to-Load power.",
            "images": [
                "/static/images/hyundai-ioniq-6.jpg",
                "/static/images/hyundai-ioniq-6-front.jpg",
                "/static/images/hyundai-ioniq-6-profile.jpg",
            ],
        },
        {
            "category": "suv",
            "name": "Kia EV6 GT",
            "slug": "kia-ev6-gt",
            "brand": "Kia",
            "model_year": 2025,
            "price": 61600.0,
            "range_km": 350,
            "battery_kwh": 77.4,
            "charging_time": "18 min (10-80% 350kW DC)",
            "horsepower": 576,
            "top_speed_kmh": 260,
            "seats": 5,
            "charging_system": "800V E-GMP Ultra-Fast DC",
            "stock": 11,
            "is_featured": True,
            "description": "High-performance dual-motor electric crossover featuring electronic limited-slip differential, drift mode, and neon GT sport seats.",
            "images": [
                "/static/images/kia-ev6.jpg",
                "/static/images/kia-ev6-front.jpg",
                "/static/images/kia-ev6-profile.jpg",
            ],
        },
        {
            "category": "trucks-charging",
            "name": "Tesla Wall Connector (Gen 3)",
            "slug": "tesla-wall-connector-gen3",
            "brand": "Tesla Energy",
            "model_year": 2026,
            "price": 450.0,
            "range_km": 0,
            "battery_kwh": 11.5,
            "charging_time": "Up to 71 km/hr AC Charge",
            "horsepower": 0,
            "top_speed_kmh": 0,
            "seats": 0,
            "charging_system": "NACS 48A Wi-Fi Home Charger",
            "stock": 500,
            "is_featured": False,
            "description": "Official 48A Wi-Fi connected home wall charger with automatic power-sharing and tempered glass faceplate.",
            "images": ["/static/images/wallbox-pro.svg"],
        },
        {
            "category": "trucks-charging",
            "name": "Supercharging Credit Pack",
            "slug": "supercharging-credit-pack",
            "brand": "EV MOTORS Energy",
            "model_year": 2026,
            "price": 1000.0,
            "range_km": 0,
            "battery_kwh": 100.0,
            "charging_time": "Instant Activation",
            "horsepower": 0,
            "top_speed_kmh": 0,
            "seats": 0,
            "charging_system": "EV MOTORS Rapid Network",
            "stock": 999999,
            "is_featured": False,
            "description": "Prepaid fast-charging fleet credit bundle redeemable across all NACS and CCS 350kW rapid stations.",
            "images": ["/static/images/supercharge-pack.svg"],
        },
    ]

    created_products = []
    for item in products_data:
        p = Product(
            category_id=cat_map[item["category"]],
            name=item["name"],
            slug=item["slug"],
            brand=item["brand"],
            model_year=item["model_year"],
            price=item["price"],
            range_km=item["range_km"],
            battery_kwh=item["battery_kwh"],
            charging_time=item["charging_time"],
            horsepower=item["horsepower"],
            top_speed_kmh=item["top_speed_kmh"],
            seats=item["seats"],
            charging_system=item["charging_system"],
            stock=item["stock"],
            is_featured=item["is_featured"],
            description=item["description"],
        )
        db.add(p)
        db.flush()
        for idx, img_url in enumerate(item["images"]):
            db.add(
                ProductImage(
                    product_id=p.id,
                    image_url=img_url,
                    alt_text=f"{p.name} view {idx + 1}",
                    is_primary=(idx == 0),
                )
            )
        created_products.append(p)

    admin_user = User(
        username="admin",
        email="admin@evmotors.local",
        password_hash=hash_password("Admin@2026!"),
        full_name="System Administrator",
        phone="+1-555-0100",
        role="admin",
        mfa_enabled=True,
        mfa_code="774411",
    )
    dealer_user = User(
        username="dealer_mfa",
        email="dealer@evmotors-partner.com",
        password_hash=hash_password("Dealer@2026!"),
        full_name="Senior Fleet Dealer",
        phone="+1-555-0144",
        role="customer",
        mfa_enabled=True,
        mfa_code="482910",
    )
    customer_user = User(
        username="yusef",
        email="yusef@example.com",
        password_hash=hash_password("Customer@2026!"),
        full_name="Yusef Al-Mansoor",
        phone="+1-555-0199",
        role="customer",
        mfa_enabled=False,
    )
    db.add_all([admin_user, dealer_user, customer_user])
    db.flush()

    addr = Address(
        user_id=customer_user.id,
        label="Primary Residence",
        full_name="Yusef Al-Mansoor",
        street="742 Clean Tech Boulevard",
        city="Austin",
        country="USA",
        postal_code="78701",
        phone="+1-555-0199",
        is_default=True,
    )
    db.add(addr)
    db.flush()

    sample_order = Order(
        order_number="EVM-2026-1001",
        user_id=customer_user.id,
        address_id=addr.id,
        subtotal=38630.0,
        shipping_fee=450.0,
        tax_amount=1931.5,
        discount_amount=0.0,
        total_amount=41011.5,
        status="confirmed",
    )
    db.add(sample_order)
    db.flush()

    db.add(
        OrderItem(
            order_id=sample_order.id,
            product_id=created_products[4].id,
            product_name=created_products[4].name,
            unit_price=38630.0,
            quantity=1,
            line_total=38630.0,
        )
    )
    db.add(
        Payment(
            order_id=sample_order.id,
            user_id=customer_user.id,
            method="mock_card",
            amount=41011.5,
            status="paid",
            transaction_ref="TXN-MOCK-1001",
        )
    )
    db.add(Wishlist(user_id=customer_user.id, product_id=created_products[0].id))
    db.add(
        AuditLog(
            user_id=admin_user.id,
            action="system_seed",
            resource="database",
            details="Initialized EV MOTORS hardened dataset.",
            ip_address="127.0.0.1",
            severity="info",
        )
    )
    db.commit()


def ensure_db_ready() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    needs_upgrade = False
    try:
        legacy = db.query(Product).filter(Product.slug == "volt-s1-performance").first()
        single_img = (
            db.query(ProductImage)
            .filter(ProductImage.image_url == "/static/images/tesla-model-s.jpg")
            .count()
            > 0
            and db.query(ProductImage)
            .filter(ProductImage.image_url == "/static/images/tesla-model-s-front.jpg")
            .count()
            == 0
        )
        if legacy or single_img:
            needs_upgrade = True
        else:
            seed_data(db)
    finally:
        db.close()
    if needs_upgrade:
        reset_database()


def reset_database() -> None:
    engine.dispose()
    if os.path.exists(DATABASE_PATH):
        os.remove(DATABASE_PATH)
    ensure_db_ready()


if __name__ == "__main__":
    reset_database()
    print(f"Secure database reset and seeded at {DATABASE_PATH}")
