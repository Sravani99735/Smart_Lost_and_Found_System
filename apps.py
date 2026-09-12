from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import os
from werkzeug.utils import secure_filename
from difflib import SequenceMatcher
from datetime import datetime

app = Flask(__name__)
app.secret_key = "lost-found-hackathon"

# ---------------- CONFIG ----------------

UPLOAD_FOLDER = "static/uploads"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ---------------- DATABASE ----------------

def get_db():
    conn = sqlite3.connect("database.db")
    conn.row_factory = sqlite3.Row
    return conn


def init_db():

    conn = get_db()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS lost (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item TEXT NOT NULL,
            category TEXT NOT NULL,
            location TEXT NOT NULL,
            date TEXT NOT NULL,
            status TEXT DEFAULT 'Not Found',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS found (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item TEXT NOT NULL,
            category TEXT NOT NULL,
            location TEXT NOT NULL,
            date TEXT NOT NULL,
            image TEXT,
            status TEXT DEFAULT 'Available',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


init_db()


# ---------------- HELPERS ----------------

def clean_text(text):
    return " ".join(text.lower().strip().split())


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def similarity(a, b):
    return SequenceMatcher(
        None,
        clean_text(a),
        clean_text(b)
    ).ratio()


# ---------------- MATCHING ----------------

def find_best_match(lost_id):

    conn = get_db()
    lost = conn.execute(
        "SELECT * FROM lost WHERE id=?",
        (lost_id,)
    ).fetchone()

    if not lost:
        conn.close()
        return None

    found_items = conn.execute("""
        SELECT *
        FROM found
        WHERE status='Available'
        AND category=?
    """, (lost["category"],)).fetchall()

    best = None
    best_score = 0

    for found in found_items:

        category_score = 1

        location_score = similarity(
            lost["location"],
            found["location"]
        )

        item_score = similarity(
            lost["item"],
            found["item"]
        )

        # Date similarity
        try:
            d1 = datetime.strptime(lost["date"], "%Y-%m-%d")
            d2 = datetime.strptime(found["date"], "%Y-%m-%d")

            difference = abs((d1 - d2).days)

            if difference == 0:
                date_score = 1
            elif difference <= 2:
                date_score = 0.8
            elif difference <= 7:
                date_score = 0.5
            else:
                date_score = 0.2

        except:
            date_score = 0.5

        # Final score
        score = (
            category_score * 40 +
            location_score * 30 +
            item_score * 20 +
            date_score * 10
        )

        if score > best_score:
            best_score = score
            best = found

    conn.close()

    # Only accept reliable matches
    if best and best_score >= 65:
        return best, round(best_score)

    return None


# ---------------- HOME ----------------

@app.route("/")
def home():

    conn = get_db()

    lost_count = conn.execute(
        "SELECT COUNT(*) FROM lost WHERE status='Not Found'"
    ).fetchone()[0]

    found_count = conn.execute(
        "SELECT COUNT(*) FROM found WHERE status='Available'"
    ).fetchone()[0]

    matched_count = conn.execute(
        "SELECT COUNT(*) FROM lost WHERE status='Matched'"
    ).fetchone()[0]

    returned_count = conn.execute(
        "SELECT COUNT(*) FROM lost WHERE status='Returned'"
    ).fetchone()[0]

    conn.close()

    return render_template(
        "index.html",
        lost_count=lost_count,
        found_count=found_count,
        matched_count=matched_count,
        returned_count=returned_count
    )


# ---------------- LOST ITEM ----------------

@app.route("/lost", methods=["GET", "POST"])
def lost():

    if request.method == "POST":

        item = request.form.get("item", "").strip()
        category = request.form.get("category", "").strip()
        location = request.form.get("location", "").strip()
        date = request.form.get("date", "").strip()

        if not item or not category or not location or not date:
            flash("Please fill all required fields.")
            return redirect(url_for("lost"))

        conn = get_db()

        c = conn.cursor()

        c.execute("""
            INSERT INTO lost
            (item, category, location, date)
            VALUES (?, ?, ?, ?)
        """, (
            item,
            category,
            location,
            date
        ))

        lost_id = c.lastrowid

        conn.commit()
        conn.close()

        # Automatically check existing found items
        match = find_best_match(lost_id)

        if match:

            found_item, score = match

            conn = get_db()

            conn.execute("""
                UPDATE lost
                SET status='Matched'
                WHERE id=?
            """, (lost_id,))

            conn.execute("""
                UPDATE found
                SET status='Matched'
                WHERE id=?
            """, (found_item["id"],))

            conn.commit()
            conn.close()

            flash(
                f"🎯 Possible match found! Match score: {score}%"
            )

        else:
            flash("✅ Lost item reported successfully.")

        return redirect(url_for("home"))

    return render_template("lost.html")


# ---------------- FOUND ITEM ----------------

@app.route("/found", methods=["GET", "POST"])
def found():

    if request.method == "POST":

        item = request.form.get("item", "").strip()
        category = request.form.get("category", "").strip()
        location = request.form.get("location", "").strip()
        date = request.form.get("date", "").strip()

        if not item or not category or not location or not date:
            flash("Please fill all required fields.")
            return redirect(url_for("found"))

        # Optional image
        image = request.files.get("image")

        filename = None

        if image and image.filename:

            if allowed_file(image.filename):

                filename = secure_filename(image.filename)

                # Prevent filename conflicts
                base, ext = os.path.splitext(filename)
                filename = f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{base}{ext}"

                image.save(
                    os.path.join(
                        app.config["UPLOAD_FOLDER"],
                        filename
                    )
                )

            else:
                flash("Invalid image format.")
                return redirect(url_for("found"))

        conn = get_db()

        c = conn.cursor()

        c.execute("""
            INSERT INTO found
            (item, category, location, date, image)
            VALUES (?, ?, ?, ?, ?)
        """, (
            item,
            category,
            location,
            date,
            filename
        ))

        found_id = c.lastrowid

        conn.commit()
        conn.close()

        # Check existing lost items
        conn = get_db()

        lost_items = conn.execute("""
            SELECT *
            FROM lost
            WHERE status='Not Found'
            AND category=?
        """, (category,)).fetchall()

        conn.close()

        best_lost = None
        best_score = 0

        for lost_item in lost_items:

            location_score = similarity(
                lost_item["location"],
                location
            )

            item_score = similarity(
                lost_item["item"],
                item
            )

            try:

                d1 = datetime.strptime(
                    lost_item["date"],
                    "%Y-%m-%d"
                )

                d2 = datetime.strptime(
                    date,
                    "%Y-%m-%d"
                )

                difference = abs((d1 - d2).days)

                if difference == 0:
                    date_score = 1
                elif difference <= 2:
                    date_score = 0.8
                elif difference <= 7:
                    date_score = 0.5
                else:
                    date_score = 0.2

            except:
                date_score = 0.5

            score = (
                40 +
                location_score * 30 +
                item_score * 20 +
                date_score * 10
            )

            if score > best_score:
                best_score = score
                best_lost = lost_item

        if best_lost and best_score >= 65:

            conn = get_db()

            conn.execute("""
                UPDATE lost
                SET status='Matched'
                WHERE id=?
            """, (best_lost["id"],))

            conn.execute("""
                UPDATE found
                SET status='Matched'
                WHERE id=?
            """, (found_id,))

            conn.commit()
            conn.close()

            flash(
                f"🎯 Automatic match found! Match score: {round(best_score)}%"
            )

        else:
            flash("✅ Found item reported successfully.")

        return redirect(url_for("home"))

    return render_template("found.html")


# ---------------- MATCHES ----------------

@app.route("/matches")
def matches():

    conn = get_db()

    rows = conn.execute("""
        SELECT
            l.id AS lost_id,
            f.id AS found_id,
            l.item AS lost_item,
            l.category AS category,
            l.location AS lost_location,
            l.date AS lost_date,
            f.item AS found_item,
            f.location AS found_location,
            f.date AS found_date,
            f.image AS image
        FROM lost l
        JOIN found f
        ON l.category = f.category
        WHERE l.status='Matched'
        AND f.status='Matched'
    """).fetchall()

    conn.close()

    return render_template(
        "matches.html",
        rows=rows
    )


# ---------------- RETURN ITEM ----------------

@app.route("/return/<int:lost_id>/<int:found_id>")
def return_item(lost_id, found_id):

    conn = get_db()

    conn.execute("""
        UPDATE lost
        SET status='Returned'
        WHERE id=?
    """, (lost_id,))

    conn.execute("""
        UPDATE found
        SET status='Returned'
        WHERE id=?
    """, (found_id,))

    conn.commit()
    conn.close()

    flash("✅ Item marked as returned successfully.")

    return redirect(url_for("matches"))


# ---------------- DELETE LOST ----------------

@app.route("/delete/lost/<int:item_id>")
def delete_lost(item_id):

    conn = get_db()

    conn.execute(
        "DELETE FROM lost WHERE id=?",
        (item_id,)
    )

    conn.commit()
    conn.close()

    flash("🗑️ Lost item deleted.")

    return redirect(url_for("home"))


# ---------------- DELETE FOUND ----------------

@app.route("/delete/found/<int:item_id>")
def delete_found(item_id):

    conn = get_db()

    row = conn.execute(
        "SELECT image FROM found WHERE id=?",
        (item_id,)
    ).fetchone()

    if row and row["image"]:

        image_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            row["image"]
        )

        if os.path.exists(image_path):
            os.remove(image_path)

    conn.execute(
        "DELETE FROM found WHERE id=?",
        (item_id,)
    )

    conn.commit()
    conn.close()

    flash("🗑️ Found item deleted.")

    return redirect(url_for("home"))


# ---------------- RUN ----------------

if __name__ == "__main__":
    app.run(debug=True)