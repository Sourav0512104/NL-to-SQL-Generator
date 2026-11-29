"""
Generate 3 realistic SQLite sample databases for Phase-1 benchmarking and demo:
  1. ecommerce.db   (customers, products, orders, order_items, reviews, categories)
  2. university.db  (departments, professors, courses, students, enrollments, teaching_assignments)
  3. music.db       (artists, albums, songs, playlists, playlist_songs, user_listening_history)
"""

from __future__ import annotations

import os
import random
import sqlite3
from datetime import datetime, timedelta
from typing import Optional


def _random_date(rng: random.Random, start_year: int = 2023, end_year: int = 2024) -> str:
    start = datetime(start_year, 1, 1)
    end = datetime(end_year, 12, 31)
    delta = (end - start).days
    dt = start + timedelta(days=rng.randint(0, delta))
    return dt.strftime("%Y-%m-%d")


def create_ecommerce_db(db_path: str, seed: int = 42) -> str:
    """Create and populate ecommerce.db."""
    rng = random.Random(seed)
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON;")

    cur.executescript(
        """
        CREATE TABLE categories (
            category_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            parent_category_id INTEGER,
            description TEXT,
            FOREIGN KEY (parent_category_id) REFERENCES categories(category_id)
        );

        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            city TEXT NOT NULL,
            country TEXT NOT NULL,
            created_at TEXT NOT NULL,
            membership_level TEXT NOT NULL
        );

        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            stock_quantity INTEGER NOT NULL,
            description TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            order_date TEXT NOT NULL,
            status TEXT NOT NULL,
            total_amount REAL NOT NULL,
            shipping_address TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE order_items (
            item_id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            discount REAL NOT NULL DEFAULT 0.0,
            FOREIGN KEY (order_id) REFERENCES orders(order_id),
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        );

        CREATE TABLE reviews (
            review_id INTEGER PRIMARY KEY,
            product_id INTEGER NOT NULL,
            customer_id INTEGER NOT NULL,
            rating INTEGER NOT NULL,
            review_text TEXT,
            review_date TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(product_id),
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );
        """
    )

    categories_data = [
        (1, "Electronics", None, "Consumer electronics and gadgets"),
        (2, "Audio", 1, "Headphones, speakers, and sound gear"),
        (3, "Computers", 1, "Laptops, monitors, and peripherals"),
        (4, "Home & Kitchen", None, "Appliances and home essentials"),
        (5, "Apparel", None, "Clothing, footwear, and accessories"),
        (6, "Sports & Outdoors", None, "Fitness equipment and outdoor gear"),
        (7, "Books", None, "Print and digital books"),
        (8, "Gaming", 1, "Consoles, controllers, and PC gaming accessories"),
        (9, "Office Supplies", None, "Desks, chairs, and stationery"),
        (10, "Smart Home", 1, "Connected home automation devices"),
    ]
    cur.executemany("INSERT INTO categories VALUES (?, ?, ?, ?);", categories_data)

    first_names = [
        "Alice", "Bob", "Carol", "David", "Emma", "Frank", "Grace", "Henry",
        "Ivy", "Jack", "Kate", "Liam", "Maya", "Noah", "Olivia", "Paul",
        "Quinn", "Rachel", "Sam", "Tara", "Uma", "Victor", "Wendy", "Xavier",
        "Yara", "Zack", "Nadia", "Omar", "Priya", "Lucas", "Sophia", "Ethan",
    ]
    last_names = [
        "Johnson", "Smith", "Williams", "Brown", "Jones", "Garcia", "Miller",
        "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez", "Wilson",
        "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Lee", "Patel",
    ]
    cities_countries = [
        ("New York", "USA"), ("San Francisco", "USA"), ("Austin", "USA"),
        ("Chicago", "USA"), ("Seattle", "USA"), ("London", "UK"),
        ("Manchester", "UK"), ("Toronto", "Canada"), ("Vancouver", "Canada"),
        ("Berlin", "Germany"), ("Munich", "Germany"), ("Tokyo", "Japan"),
        ("Bengaluru", "India"), ("Mumbai", "India"), ("Sydney", "Australia"),
    ]
    memberships = ["bronze", "silver", "gold", "platinum"]

    customers_data = []
    for cid in range(1, 36):
        fn = first_names[(cid - 1) % len(first_names)]
        ln = last_names[(cid * 3) % len(last_names)]
        city, country = cities_countries[cid % len(cities_countries)]
        customers_data.append((
            cid,
            f"{fn} {ln}",
            f"{fn.lower()}.{ln.lower()}{cid}@example.com",
            city,
            country,
            _random_date(rng, 2022, 2023),
            rng.choices(memberships, weights=[4, 3, 2, 1])[0],
        ))
    cur.executemany("INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?, ?);", customers_data)

    product_specs = [
        ("Wireless Noise-Canceling Headphones", "Audio", 249.99),
        ("Bluetooth Portable Speaker", "Audio", 89.50),
        ("Studio Condenser Microphone", "Audio", 139.00),
        ("True Wireless Earbuds Pro", "Audio", 179.99),
        ("Soundbar Home Theater", "Audio", 329.00),
        ("Ultrabook 14-inch Laptop", "Computers", 1199.00),
        ("Mechanical Gaming Keyboard", "Computers", 129.99),
        ("Ergonomic Wireless Mouse", "Computers", 59.99),
        ("27-inch 4K IPS Monitor", "Computers", 449.00),
        ("USB-C Docking Station", "Computers", 149.50),
        ("NVMe 1TB SSD Drive", "Computers", 99.00),
        ("Webcam 1080p HD", "Computers", 69.99),
        ("Espresso Coffee Machine", "Home & Kitchen", 299.00),
        ("Air Fryer Digital 5L", "Home & Kitchen", 119.99),
        ("Stainless Steel Kettle", "Home & Kitchen", 45.00),
        ("Robotic Vacuum Cleaner", "Home & Kitchen", 399.00),
        ("Ceramic Chef Knife Set", "Home & Kitchen", 84.99),
        ("Smart LED Desk Lamp", "Smart Home", 49.99),
        ("Smart Wi-Fi Thermostat", "Smart Home", 169.00),
        ("Video Doorbell Camera", "Smart Home", 149.00),
        ("Smart Power Strip", "Smart Home", 34.99),
        ("Smart Door Lock", "Smart Home", 219.00),
        ("Running Shoes Pro", "Apparel", 135.00),
        ("Waterproof Rain Jacket", "Apparel", 110.00),
        ("Merino Wool Sweater", "Apparel", 88.00),
        ("Cotton Chino Pants", "Apparel", 64.50),
        ("Polarized Sunglasses", "Apparel", 75.00),
        ("Yoga Mat Non-Slip", "Sports & Outdoors", 39.99),
        ("Adjustable Dumbbell Set", "Sports & Outdoors", 259.00),
        ("Insulated Hiking Backpack", "Sports & Outdoors", 115.00),
        ("Carbon Trekking Poles", "Sports & Outdoors", 79.00),
        ("Camping Tent 2-Person", "Sports & Outdoors", 189.00),
        ("Designing Data-Intensive Apps", "Books", 48.00),
        ("Deep Learning Foundations", "Books", 65.00),
        ("Clean Software Architecture", "Books", 42.00),
        ("SQL Performance Explained", "Books", 38.50),
        ("Introduction to Algorithms", "Books", 79.99),
        ("Wireless Pro Game Controller", "Gaming", 69.99),
        ("VR Headset 128GB", "Gaming", 399.00),
        ("RGB Gaming Mousepad", "Gaming", 29.99),
        ("Gaming Headset Surround", "Gaming", 109.00),
        ("Racing Wheel Pedals", "Gaming", 279.00),
        ("Standing Desk Converter", "Office Supplies", 189.00),
        ("Ergonomic Mesh Office Chair", "Office Supplies", 349.00),
        ("Dual Monitor Arm", "Office Supplies", 74.99),
        ("Hardcover Dot Notebook", "Office Supplies", 18.50),
        ("Fountain Pen Gift Set", "Office Supplies", 54.00),
        ("4K Action Camera", "Electronics", 289.00),
        ("10000mAh Fast Power Bank", "Electronics", 39.99),
        ("E-Reader Paperwhite", "Electronics", 149.99),
        ("Portable Projector Mini", "Electronics", 229.00),
        ("Digital Drawing Tablet", "Electronics", 159.00),
    ]

    products_data = []
    for pid, (pname, cat, price) in enumerate(product_specs, start=1):
        products_data.append((
            pid,
            pname,
            cat,
            price,
            rng.randint(5, 250),
            f"High-quality {pname.lower()} in the {cat} category.",
            _random_date(rng, 2022, 2023),
        ))
    cur.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?, ?, ?);", products_data)

    statuses = ["delivered", "shipped", "processing", "cancelled", "returned"]
    orders_data = []
    order_items_data = []
    item_id = 1
    for oid in range(1, 111):
        cid = rng.randint(1, 35)
        odate = _random_date(rng, 2023, 2024)
        status = rng.choices(statuses, weights=[60, 15, 10, 10, 5])[0]
        city, country = cities_countries[cid % len(cities_countries)]
        shipping_addr = f"{rng.randint(100, 999)} Main St, {city}, {country}"

        num_items = rng.randint(1, 4)
        chosen_pids = rng.sample(range(1, len(products_data) + 1), num_items)
        order_total = 0.0
        for pid in chosen_pids:
            qty = rng.randint(1, 4)
            unit_price = products_data[pid - 1][3]
            discount = rng.choice([0.0, 0.0, 0.0, 0.05, 0.10, 0.15])
            line_total = round(qty * unit_price * (1.0 - discount), 2)
            order_total += line_total
            order_items_data.append((item_id, oid, pid, qty, unit_price, discount))
            item_id += 1

        orders_data.append((oid, cid, odate, status, round(order_total, 2), shipping_addr))

    cur.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?);", orders_data)
    cur.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?, ?);", order_items_data)

    review_snippets = [
        (5, "Excellent build quality and works exactly as advertised!"),
        (5, "Best purchase I made this year. Highly recommended."),
        (4, "Very solid product, minor packaging issue but works great."),
        (4, "Good value for the price, fast delivery."),
        (3, "Decent overall, though battery life could be better."),
        (2, "Below expectations, felt somewhat flimsy."),
        (1, "Stopped working after two weeks, had to return."),
    ]
    reviews_data = []
    for rid in range(1, 71):
        pid = rng.randint(1, len(products_data))
        cid = rng.randint(1, 35)
        rating, text = rng.choice(review_snippets)
        reviews_data.append((rid, pid, cid, rating, text, _random_date(rng, 2023, 2024)))
    cur.executemany("INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?);", reviews_data)

    conn.commit()
    conn.close()
    return db_path


def create_university_db(db_path: str, seed: int = 43) -> str:
    """Create and populate university.db."""
    rng = random.Random(seed)
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON;")

    cur.executescript(
        """
        CREATE TABLE departments (
            dept_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            building TEXT NOT NULL,
            budget REAL NOT NULL,
            head_name TEXT NOT NULL
        );

        CREATE TABLE professors (
            prof_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            dept_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            salary REAL NOT NULL,
            hire_date TEXT NOT NULL,
            FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
        );

        CREATE TABLE courses (
            course_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            dept_id INTEGER NOT NULL,
            credits INTEGER NOT NULL,
            level TEXT NOT NULL,
            description TEXT,
            FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
        );

        CREATE TABLE students (
            student_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            major_dept_id INTEGER NOT NULL,
            gpa REAL NOT NULL,
            enrollment_year INTEGER NOT NULL,
            email TEXT NOT NULL UNIQUE,
            FOREIGN KEY (major_dept_id) REFERENCES departments(dept_id)
        );

        CREATE TABLE enrollments (
            enrollment_id INTEGER PRIMARY KEY,
            student_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL,
            semester TEXT NOT NULL,
            year INTEGER NOT NULL,
            grade TEXT,
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            FOREIGN KEY (course_id) REFERENCES courses(course_id)
        );

        CREATE TABLE teaching_assignments (
            assignment_id INTEGER PRIMARY KEY,
            prof_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL,
            semester TEXT NOT NULL,
            year INTEGER NOT NULL,
            FOREIGN KEY (prof_id) REFERENCES professors(prof_id),
            FOREIGN KEY (course_id) REFERENCES courses(course_id)
        );
        """
    )

    departments_data = [
        (1, "Computer Science", "Turing Hall", 4200000.0, "Dr. Alan Foster"),
        (2, "Mathematics", "Euler Building", 2100000.0, "Dr. Clara Chen"),
        (3, "Physics", "Newton Labs", 3500000.0, "Dr. Robert Patel"),
        (4, "Electrical Engineering", "Maxwell Center", 3900000.0, "Dr. Linda Park"),
        (5, "Economics", "Smith Pavilion", 1850000.0, "Dr. Marcus Reed"),
        (6, "Biology", "Darwin Hall", 3100000.0, "Dr. Hannah Kim"),
        (7, "History", "Humanities West", 1200000.0, "Dr. Edward Vance"),
        (8, "Psychology", "Pavlov Center", 1650000.0, "Dr. Sophia Morales"),
    ]
    cur.executemany("INSERT INTO departments VALUES (?, ?, ?, ?, ?);", departments_data)

    prof_first = ["Alan", "Clara", "Robert", "Linda", "Marcus", "Hannah", "Edward", "Sophia",
                  "James", "Priya", "Daniel", "Elena", "Kevin", "Meera", "Thomas", "Laura"]
    prof_last = ["Foster", "Chen", "Patel", "Park", "Reed", "Kim", "Vance", "Morales",
                 "Brooks", "Nair", "Gomez", "Kowalski", "White", "Sharma", "Bennett", "Adams"]
    titles = ["Assistant Professor", "Associate Professor", "Professor", "Distinguished Professor"]

    professors_data = []
    for pid in range(1, 27):
        dept_id = ((pid - 1) % 8) + 1
        title = rng.choices(titles, weights=[3, 3, 3, 1])[0]
        base_salary = {"Assistant Professor": 92000, "Associate Professor": 118000,
                       "Professor": 148000, "Distinguished Professor": 185000}[title]
        salary = round(base_salary + rng.uniform(-8000, 18000), 2)
        fn = prof_first[(pid - 1) % len(prof_first)]
        ln = prof_last[(pid * 3) % len(prof_last)]
        professors_data.append((
            pid, f"Dr. {fn} {ln}", dept_id, title, salary, _random_date(rng, 2005, 2022)
        ))
    cur.executemany("INSERT INTO professors VALUES (?, ?, ?, ?, ?, ?);", professors_data)

    course_templates = [
        (1, "Introduction to Programming", 4, "undergraduate"),
        (1, "Data Structures and Algorithms", 4, "undergraduate"),
        (1, "Database Management Systems", 3, "undergraduate"),
        (1, "Natural Language Processing", 3, "graduate"),
        (1, "Machine Learning", 4, "graduate"),
        (1, "Operating Systems", 4, "undergraduate"),
        (2, "Linear Algebra", 4, "undergraduate"),
        (2, "Probability and Statistics", 3, "undergraduate"),
        (2, "Real Analysis", 4, "undergraduate"),
        (2, "Convex Optimization", 3, "graduate"),
        (2, "Abstract Algebra", 3, "undergraduate"),
        (3, "Classical Mechanics", 4, "undergraduate"),
        (3, "Quantum Mechanics", 4, "undergraduate"),
        (3, "Thermodynamics", 3, "undergraduate"),
        (3, "Condensed Matter Physics", 3, "graduate"),
        (3, "Astrophysics", 3, "undergraduate"),
        (4, "Digital Logic Design", 4, "undergraduate"),
        (4, "Signals and Systems", 4, "undergraduate"),
        (4, "VLSI Circuit Design", 3, "graduate"),
        (4, "Embedded Systems", 3, "undergraduate"),
        (4, "Control Theory", 3, "graduate"),
        (5, "Microeconomics", 3, "undergraduate"),
        (5, "Macroeconomics", 3, "undergraduate"),
        (5, "Econometrics", 4, "graduate"),
        (5, "International Trade", 3, "undergraduate"),
        (5, "Behavioral Economics", 3, "undergraduate"),
        (6, "Cell Biology", 4, "undergraduate"),
        (6, "Genetics", 4, "undergraduate"),
        (6, "Molecular Neurobiology", 3, "graduate"),
        (6, "Ecology and Evolution", 3, "undergraduate"),
        (6, "Bioinformatics", 3, "graduate"),
        (7, "World History Since 1500", 3, "undergraduate"),
        (7, "Modern European History", 3, "undergraduate"),
        (7, "History of Science", 3, "undergraduate"),
        (7, "Historiography Seminar", 3, "graduate"),
        (8, "Cognitive Psychology", 3, "undergraduate"),
        (8, "Social Psychology", 3, "undergraduate"),
        (8, "Research Methods in Psychology", 4, "undergraduate"),
        (8, "Developmental Neuroscience", 3, "graduate"),
        (8, "Clinical Assessment", 3, "graduate"),
    ]
    courses_data = []
    for cid, (dept_id, cname, credits, level) in enumerate(course_templates, start=1):
        courses_data.append((
            cid, cname, dept_id, credits, level, f"{level.capitalize()} course covering {cname.lower()}."
        ))
    cur.executemany("INSERT INTO courses VALUES (?, ?, ?, ?, ?, ?);", courses_data)

    stu_first = ["Aarav", "Bella", "Caleb", "Diana", "Ethan", "Fiona", "Gabriel", "Hazel",
                 "Isaac", "Julia", "Kieran", "Luna", "Mason", "Nora", "Owen", "Penelope",
                 "Rohan", "Sienna", "Theo", "Violet"]
    stu_last = ["Miller", "Kapoor", "Nguyen", "Okafor", "Rossi", "Sato", "Turner", "Vargas",
                "Walker", "Zhang", "Ali", "Bauer", "Cruz", "Diaz", "Evans", "Fischer"]

    students_data = []
    for sid in range(1, 85):
        fn = stu_first[(sid - 1) % len(stu_first)]
        ln = stu_last[(sid * 5) % len(stu_last)]
        dept_id = rng.choices(range(1, 9), weights=[4, 2, 2, 3, 2, 2, 1, 2])[0]
        gpa = round(min(4.0, max(2.0, rng.gauss(3.25, 0.45))), 2)
        year = rng.choice([2021, 2022, 2023, 2024])
        students_data.append((
            sid, f"{fn} {ln}", dept_id, gpa, year, f"{fn.lower()}.{ln.lower()}{sid}@univ.edu"
        ))
    cur.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?, ?);", students_data)

    grades = ["A", "A-", "B+", "B", "B-", "C+", "C", "D"]
    semesters = [("Fall", 2023), ("Spring", 2024), ("Fall", 2024)]
    enrollments_data = []
    eid = 1
    seen_pairs = set()
    for _ in range(260):
        sid = rng.randint(1, 84)
        cid = rng.randint(1, len(courses_data))
        sem, yr = rng.choice(semesters)
        key = (sid, cid, sem, yr)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        grade = rng.choices(grades, weights=[22, 18, 18, 16, 10, 8, 5, 3])[0]
        enrollments_data.append((eid, sid, cid, sem, yr, grade))
        eid += 1
    cur.executemany("INSERT INTO enrollments VALUES (?, ?, ?, ?, ?, ?);", enrollments_data)

    teach_data = []
    aid = 1
    for cid, (dept_id, _, _, _) in enumerate(course_templates, start=1):
        dept_profs = [p[0] for p in professors_data if p[2] == dept_id]
        prof_id = rng.choice(dept_profs)
        sem, yr = rng.choice(semesters)
        teach_data.append((aid, prof_id, cid, sem, yr))
        aid += 1
    cur.executemany("INSERT INTO teaching_assignments VALUES (?, ?, ?, ?, ?);", teach_data)

    conn.commit()
    conn.close()
    return db_path


def create_music_db(db_path: str, seed: int = 44) -> str:
    """Create and populate music.db."""
    rng = random.Random(seed)
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON;")

    cur.executescript(
        """
        CREATE TABLE artists (
            artist_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            genre TEXT NOT NULL,
            country TEXT NOT NULL,
            formed_year INTEGER NOT NULL,
            monthly_listeners INTEGER NOT NULL
        );

        CREATE TABLE albums (
            album_id INTEGER PRIMARY KEY,
            artist_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            release_date TEXT NOT NULL,
            genre TEXT NOT NULL,
            total_tracks INTEGER NOT NULL,
            FOREIGN KEY (artist_id) REFERENCES artists(artist_id)
        );

        CREATE TABLE songs (
            song_id INTEGER PRIMARY KEY,
            album_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            duration_seconds INTEGER NOT NULL,
            track_number INTEGER NOT NULL,
            plays INTEGER NOT NULL,
            FOREIGN KEY (album_id) REFERENCES albums(album_id)
        );

        CREATE TABLE playlists (
            playlist_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            creator_name TEXT NOT NULL,
            created_date TEXT NOT NULL,
            is_public INTEGER NOT NULL
        );

        CREATE TABLE playlist_songs (
            id INTEGER PRIMARY KEY,
            playlist_id INTEGER NOT NULL,
            song_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            added_date TEXT NOT NULL,
            FOREIGN KEY (playlist_id) REFERENCES playlists(playlist_id),
            FOREIGN KEY (song_id) REFERENCES songs(song_id)
        );

        CREATE TABLE user_listening_history (
            id INTEGER PRIMARY KEY,
            user_name TEXT NOT NULL,
            song_id INTEGER NOT NULL,
            listened_at TEXT NOT NULL,
            completed INTEGER NOT NULL,
            FOREIGN KEY (song_id) REFERENCES songs(song_id)
        );
        """
    )

    artists_spec = [
        ("Aurora Echo", "Indie Pop", "Norway", 2016, 4800000),
        ("Midnight Circuits", "Electronic", "Germany", 2014, 7200000),
        ("Velvet Horizon", "Alternative Rock", "UK", 2011, 9500000),
        ("Saffron Beats", "Lo-Fi Hip Hop", "India", 2019, 3100000),
        ("Solaris Collective", "Jazz Fusion", "USA", 2012, 1800000),
        ("Neon Mirage", "Synthwave", "Canada", 2017, 5400000),
        ("Kestrel Choir", "Folk", "Ireland", 2015, 2200000),
        ("Crimson Tideway", "Hard Rock", "Australia", 2009, 6300000),
        ("Paper Lanterns", "Dream Pop", "Japan", 2018, 4100000),
        ("Brass & Steel", "Soul", "USA", 2013, 2900000),
        ("Tundra Static", "Ambient", "Iceland", 2015, 1600000),
        ("Rio Pulse", "Bossa Nova", "Brazil", 2010, 3700000),
        ("Silver Cassette", "Pop Rock", "USA", 2016, 8400000),
        ("Echoes of Kyoto", "Electronic", "Japan", 2020, 2600000),
        ("Desert Nomad", "World", "Morocco", 2014, 1450000),
        ("The Copper Strings", "Bluegrass", "USA", 2011, 1200000),
        ("Prismatica", "Dance Pop", "Sweden", 2018, 11200000),
        ("Glass Harbor", "Indie Rock", "Canada", 2017, 3300000),
        ("Monsoon Groove", "Funk", "India", 2019, 2100000),
        ("Lunar Symphony", "Classical Crossover", "Austria", 2013, 2750000),
    ]
    artists_data = [(i, *spec) for i, spec in enumerate(artists_spec, start=1)]
    cur.executemany("INSERT INTO artists VALUES (?, ?, ?, ?, ?, ?);", artists_data)

    album_adjectives = ["Golden", "Silent", "Electric", "Midnight", "Distant", "Endless", "Broken", "Velvet", "Solar", "Hidden"]
    album_nouns = ["Echoes", "Skies", "Waves", "Cities", "Dreams", "Signals", "Roads", "Hours", "Memories", "Shadows"]
    song_words_1 = ["Dancing", "Fading", "Running", "Floating", "Chasing", "Falling", "Burning", "Waking", "Drifting", "Shining"]
    song_words_2 = ["Lights", "Stars", "Rain", "Fire", "Ocean", "Glass", "Time", "Horizon", "River", "Voice"]

    albums_data = []
    songs_data = []
    album_id = 1
    song_id = 1
    for artist_id, _, genre, _, formed, _ in artists_data:
        for a_idx in range(2):
            title = f"{album_adjectives[(artist_id + a_idx * 3) % len(album_adjectives)]} {album_nouns[(artist_id * 2 + a_idx) % len(album_nouns)]}"
            rel_year = max(formed + 1, 2018 + a_idx * 2)
            rel_date = _random_date(rng, min(rel_year, 2024), 2024)
            num_tracks = 4
            albums_data.append((album_id, artist_id, title, rel_date, genre, num_tracks))
            for t in range(1, num_tracks + 1):
                stitle = f"{song_words_1[(song_id + t) % len(song_words_1)]} {song_words_2[(song_id * 3 + t) % len(song_words_2)]}"
                if t == 1:
                    stitle += " (Intro)"
                duration = rng.randint(155, 340)
                plays = rng.randint(25000, 4500000)
                songs_data.append((song_id, album_id, stitle, duration, t, plays))
                song_id += 1
            album_id += 1

    cur.executemany("INSERT INTO albums VALUES (?, ?, ?, ?, ?, ?);", albums_data)
    cur.executemany("INSERT INTO songs VALUES (?, ?, ?, ?, ?, ?);", songs_data)

    playlist_names = [
        ("Late Night Coding", "alex_dev", 1),
        ("Morning Run Boost", "maya_fit", 1),
        ("Rainy Day Coffee", "liam_k", 1),
        ("Deep Focus Instrumental", "sarah_m", 1),
        ("Road Trip Anthems", "chris_r", 1),
        ("Weekend Chill", "nina_p", 1),
        ("Indie Gems 2024", "alex_dev", 1),
        ("Synthwave Drive", "omar_z", 1),
        ("Jazz Lounge", "elena_v", 0),
        ("Workout Power", "maya_fit", 1),
        ("Study Session", "rohan_s", 0),
        ("Sunset Acoustics", "claire_b", 1),
        ("Electronic Pulse", "omar_z", 1),
        ("Sunday Morning", "nina_p", 1),
        ("Favorites Vault", "liam_k", 0),
    ]
    playlists_data = [
        (pid, name, creator, _random_date(rng, 2023, 2024), is_pub)
        for pid, (name, creator, is_pub) in enumerate(playlist_names, start=1)
    ]
    cur.executemany("INSERT INTO playlists VALUES (?, ?, ?, ?, ?);", playlists_data)

    ps_data = []
    ps_id = 1
    for pid in range(1, len(playlists_data) + 1):
        chosen = rng.sample(range(1, len(songs_data) + 1), 15)
        for pos, sid in enumerate(chosen, start=1):
            ps_data.append((ps_id, pid, sid, pos, _random_date(rng, 2023, 2024)))
            ps_id += 1
    cur.executemany("INSERT INTO playlist_songs VALUES (?, ?, ?, ?, ?);", ps_data)

    users = ["alex_dev", "maya_fit", "liam_k", "sarah_m", "chris_r", "nina_p", "omar_z", "rohan_s"]
    history_data = []
    for hid in range(1, 251):
        user = rng.choice(users)
        sid = rng.randint(1, len(songs_data))
        dt = _random_date(rng, 2024, 2024) + f" {rng.randint(0,23):02d}:{rng.randint(0,59):02d}:00"
        completed = rng.choices([1, 0], weights=[8, 2])[0]
        history_data.append((hid, user, sid, dt, completed))
    cur.executemany("INSERT INTO user_listening_history VALUES (?, ?, ?, ?, ?);", history_data)

    conn.commit()
    conn.close()
    return db_path


def create_all_databases(db_dir: Optional[str] = None) -> dict:
    """Create all 3 sample databases in db_dir."""
    if db_dir is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        db_dir = os.path.join(root, "data", "databases")

    os.makedirs(db_dir, exist_ok=True)
    paths = {
        "ecommerce": create_ecommerce_db(os.path.join(db_dir, "ecommerce.db")),
        "university": create_university_db(os.path.join(db_dir, "university.db")),
        "music": create_music_db(os.path.join(db_dir, "music.db")),
    }
    return paths


if __name__ == "__main__":
    created = create_all_databases()
    for name, path in created.items():
        print(f"Created {name}: {path}")
