from flask import Flask, request, jsonify
from contextlib import closing
import psycopg2
import os

app = Flask(__name__, static_folder="static")

def get_db():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "excuses_db"),
        user=os.getenv("DB_USER", "excuses_user"),
        password=os.environ["DB_PASSWORD"]
    )

def init_db():
    with closing(get_db()) as conn, conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS projects (
                    id SERIAL PRIMARY KEY,
                    name TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT NOW()
                )
            """)

@app.route("/")
def index():
    return app.send_static_file("index.html")

@app.route("/api/projects", methods=["GET", "POST"])
def projects():
    with closing(get_db()) as conn, conn:
        with conn.cursor() as cur:
            if request.method == "POST":
                data = request.get_json()
                name = data.get("name", "").strip()
                reason = data.get("reason", "").strip()
                status = data.get("status", "").strip()

                if not all([name, reason, status]):
                    return jsonify({"error": "Заполните все поля"}), 400

                cur.execute("""
                    INSERT INTO projects (name, reason, status)
                    VALUES (%s, %s, %s)
                """, (name, reason, status))

                return jsonify({"status": "saved"}), 201

            cur.execute("""
                SELECT id, name, reason, status
                FROM projects ORDER BY id DESC
            """)

            return jsonify([
                {
                    "id": row[0],
                    "name": row[1],
                    "reason": row[2],
                    "status": row[3]
                }
                for row in cur.fetchall()
            ])

@app.after_request
def identify_backend(response):
    response.headers["X-Backend"] = os.getenv(
        "INSTANCE_ID", "backend-1"
    )
    return response

if __name__ == "__main__":
    init_db()
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000"))
    )

