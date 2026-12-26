import os
import json
from collections import Counter
from flask import Flask, render_template, request, redirect, url_for, session, flash, Response, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from database import get_db, init_db
from ai_engine import extract_resume_text, analyze_resume
from reports import generate_csv_report, generate_pdf_report
from mailer import send_status_email

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "smarthire-secret-key")

UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {"pdf", "docx"}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

init_db()

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        role = request.form["role"]

        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), role),
            )
            db.commit()
            flash("Account created! Please log in.", "success")
            return redirect(url_for("login"))
        except Exception:
            flash("That email is already registered.", "danger")
        finally:
            db.close()
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        db.close()

        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["role"] = user["role"]
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")

@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    if session["role"] == "recruiter":
        jobs = db.execute(
            "SELECT * FROM jobs WHERE recruiter_id = ? ORDER BY created_at DESC",
            (session["user_id"],)
        ).fetchall()
        apps_by_job = {}
        all_scores = []
        skill_counter = Counter()

        for job in jobs:
            apps = db.execute("""
                SELECT a.*, u.name AS applicant_name, u.email AS applicant_email
                FROM applications a
                JOIN users u ON a.applicant_id = u.id
                WHERE a.job_id = ?
                ORDER BY a.match_score DESC
            """, (job["id"],)).fetchall()
            apps_by_job[job["id"]] = apps

            for s in job["required_skills"].split(","):
                if s.strip():
                    skill_counter[s.strip().title()] += len(apps)
            for app_row in apps:
                all_scores.append(app_row["match_score"])

        analytics = {
            "total_jobs": len(jobs),
            "total_apps": len(all_scores),
            "avg_score": round(sum(all_scores) / len(all_scores), 1) if all_scores else 0,
            "top_skills": ", ".join([k for k, _ in skill_counter.most_common(3)]) or "N/A",
        }
        db.close()
        return render_template("recruiter_dashboard.html", jobs=jobs, apps_by_job=apps_by_job, analytics=analytics)
    else:
        open_jobs = db.execute("SELECT * FROM jobs WHERE status = 'open' ORDER BY created_at DESC").fetchall()
        my_apps = db.execute("""
            SELECT a.*, j.title AS job_title
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            WHERE a.applicant_id = ?
            ORDER BY a.created_at DESC
        """, (session["user_id"],)).fetchall()
        db.close()
        return render_template("applicant_dashboard.html", open_jobs=open_jobs, my_apps=my_apps)

@app.route("/post_job", methods=["POST"])
def post_job():
    if session.get("role") != "recruiter":
        return redirect(url_for("login"))
    db = get_db()
    db.execute(
        "INSERT INTO jobs (recruiter_id, title, description, required_skills, min_experience) VALUES (?, ?, ?, ?, ?)",
        (
            session["user_id"],
            request.form["title"].strip(),
            request.form["description"].strip(),
            request.form["required_skills"].strip(),
            int(request.form.get("min_experience", 0)),
        ),
    )
    db.commit()
    db.close()
    flash("Job published successfully!", "success")
    return redirect(url_for("dashboard"))

@app.route("/delete_job/<int:job_id>", methods=["POST"])
def delete_job(job_id):
    if session.get("role") != "recruiter":
        return redirect(url_for("login"))
    db = get_db()
    db.execute("DELETE FROM applications WHERE job_id = ?", (job_id,))
    db.execute("DELETE FROM jobs WHERE id = ? AND recruiter_id = ?", (job_id, session["user_id"]))
    db.commit()
    db.close()
    flash("Job deleted.", "success")
    return redirect(url_for("dashboard"))

@app.route("/apply/<int:job_id>", methods=["POST"])
def apply(job_id):
    if session.get("role") != "applicant":
        return redirect(url_for("login"))

    file = request.files.get("resume")
    if not file or file.filename == "" or not allowed_file(file.filename):
        flash("Please upload a valid .pdf or .docx resume.", "danger")
        return redirect(url_for("dashboard"))

    filename = secure_filename(f"user{session['user_id']}_job{job_id}_{file.filename}")
    save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file.save(save_path)

    db = get_db()
    job = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        db.close()
        flash("Job not found.", "danger")
        return redirect(url_for("dashboard"))

    resume_text = extract_resume_text(save_path)
    ai_result = analyze_resume(
        resume_text,
        job["title"],
        job["description"],
        job["required_skills"],
        job["min_experience"],
    )

    db.execute("""
        INSERT INTO applications (job_id, applicant_id, resume_path, parsed_json, match_score, strengths, missing_skills, resume_tips, interview_questions)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        job_id,
        session["user_id"],
        save_path,
        json.dumps(ai_result),
        int(ai_result.get("match_score", 0)),
        str(ai_result.get("strengths", "")),
        str(ai_result.get("missing_skills", "")),
        str(ai_result.get("resume_tips", "")),
        str(ai_result.get("interview_questions", "")),
    ))
    db.commit()

    applicant = db.execute("SELECT name, email FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    if applicant:
        send_status_email(applicant["email"], applicant["name"], job["title"], "received", ai_result.get("match_score", 0))

    db.close()

    flash(f"Resume analyzed! Your match score is {ai_result.get('match_score', 0)}/100.", "success")
    return redirect(url_for("dashboard"))

@app.route("/update_status/<int:app_id>/<status>", methods=["POST"])
def update_status(app_id, status):
    if session.get("role") != "recruiter" or status not in ("shortlisted", "hold", "rejected"):
        return redirect(url_for("login"))
    db = get_db()
    db.execute("UPDATE applications SET status = ? WHERE id = ?", (status, app_id))
    db.commit()

    info = db.execute("""
        SELECT u.name, u.email, j.title
        FROM applications a
        JOIN users u ON a.applicant_id = u.id
        JOIN jobs j ON a.job_id = j.id
        WHERE a.id = ?
    """, (app_id,)).fetchone()
    if info:
        send_status_email(info["email"], info["name"], info["title"], status)

    db.close()
    flash(f"Candidate marked as {status.upper()}.", "success")
    return redirect(url_for("dashboard"))

@app.route("/export/csv/<int:job_id>")
def export_csv(job_id):
    if session.get("role") != "recruiter":
        return redirect(url_for("login"))
    db = get_db()
    job = db.execute("SELECT * FROM jobs WHERE id = ? AND recruiter_id = ?", (job_id, session["user_id"])).fetchone()
    apps = db.execute("""
        SELECT a.*, u.name AS applicant_name, u.email AS applicant_email
        FROM applications a JOIN users u ON a.applicant_id = u.id
        WHERE a.job_id = ? ORDER BY a.match_score DESC
    """, (job_id,)).fetchall()
    db.close()

    csv_data = generate_csv_report(job, apps)
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment;filename=shortlist_job_{job_id}.csv"},
    )

@app.route("/export/pdf/<int:job_id>")
def export_pdf(job_id):
    if session.get("role") != "recruiter":
        return redirect(url_for("login"))
    db = get_db()
    job = db.execute("SELECT * FROM jobs WHERE id = ? AND recruiter_id = ?", (job_id, session["user_id"])).fetchone()
    apps = db.execute("""
        SELECT a.*, u.name AS applicant_name, u.email AS applicant_email
        FROM applications a JOIN users u ON a.applicant_id = u.id
        WHERE a.job_id = ? ORDER BY a.match_score DESC
    """, (job_id,)).fetchall()
    db.close()

    pdf_buffer = generate_pdf_report(job, apps)
    return send_file(pdf_buffer, as_attachment=True, download_name=f"shortlist_job_{job_id}.pdf", mimetype="application/pdf")
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

if __name__ == "__main__":
    app.run(debug=True)
