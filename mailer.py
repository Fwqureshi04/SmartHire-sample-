import os
import smtplib
from email.message import EmailMessage

def send_status_email(to_email, candidate_name, job_title, status, score=None):
    gmail_user = os.getenv("GMAIL_USER")
    gmail_pass = os.getenv("GMAIL_APP_PASSWORD")

    if not gmail_user or not gmail_pass or "paste_your" in gmail_pass or "your_email" in gmail_user:
        print(f"[Email Skipped - No Gmail credentials] To: {to_email} | Status: {status}")
        return False

    msg = EmailMessage()
    msg["From"] = gmail_user
    msg["To"] = to_email

    if status == "received":
        msg["Subject"] = f"SmartHire: Application Received for {job_title}"
        body = (
            f"Hi {candidate_name},\n\n"
            f"Your resume for '{job_title}' has been received and analyzed by SmartHire AI.\n"
            f"Your initial match score is {score}/100.\n\n"
            f"Log in to your SmartHire Applicant Dashboard to view tailored resume improvement tips.\n\n"
            f"Best regards,\nSmartHire Team"
        )
    else:
        msg["Subject"] = f"SmartHire: Application Update for {job_title}"
        body = (
            f"Hi {candidate_name},\n\n"
            f"Your application status for '{job_title}' has been updated to: {status.upper()}.\n\n"
            f"Log in to your SmartHire Applicant Dashboard for full details.\n\n"
            f"Best regards,\nSmartHire Team"
        )

    msg.set_content(body)

    try:
        with smtplib.SMTP_SSL("https://gmail.com", 465, timeout=10) as smtp:
            smtp.login(gmail_user, gmail_pass)
            smtp.send_message(msg)
        return True
    except Exception as e:
        print("Gmail SMTP Error:", e)
        return False
