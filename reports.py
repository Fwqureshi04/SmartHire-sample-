import csv
import io
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

def generate_csv_report(job, applications):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Rank", "Applicant Name", "Email", "Match Score", "Status", "Strengths", "Missing Skills"])

    for idx, app in enumerate(applications, start=1):
        writer.writerow([
            idx,
            app["applicant_name"],
            app["applicant_email"],
            f"{app['match_score']}/100",
            app["status"].upper(),
            app["strengths"],
            app["missing_skills"],
        ])

    output.seek(0)
    return output.getvalue()

def generate_pdf_report(job, applications):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    y = height - 50

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(50, y, f"SmartHire Candidate Shortlist Report: {job['title']}")
    y -= 22

    pdf.setFont("Helvetica", 10)
    pdf.drawString(50, y, f"Required Skills: {job['required_skills']} | Min Experience: {job['min_experience']} yrs")
    y -= 25

    pdf.line(50, y, width - 50, y)
    y -= 20

    if not applications:
        pdf.drawString(50, y, "No applicants have applied for this position yet.")
    else:
        for idx, app in enumerate(applications, start=1):
            if y < 120:
                pdf.showPage()
                y = height - 50

            pdf.setFont("Helvetica-Bold", 12)
            pdf.drawString(50, y, f"#{idx} {app['applicant_name']} ({app['applicant_email']}) - Score: {app['match_score']}/100 [{app['status'].upper()}]")
            y -= 16

            pdf.setFont("Helvetica", 10)
            strengths_text = f"Strengths: {app['strengths']}"[:95]
            missing_text = f"Missing Skills: {app['missing_skills']}"[:95]
            pdf.drawString(65, y, strengths_text)
            y -= 14
            pdf.drawString(65, y, missing_text)
            y -= 22

    pdf.save()
    buffer.seek(0)
    return buffer
