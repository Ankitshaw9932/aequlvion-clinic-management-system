# 🏥 Aequlvion Clinic Management System

A complete, production-ready Clinic & Hospital Management Platform built with Flask + SQLite.

## 🚀 Features
- **Smart OPD Booking** — 10% advance slot lock with 7-day reschedule guarantee
- **Live TV Display** — Waiting room token screen with voice announcements  
- **Role-Based Access** — Admin, Doctor, Receptionist, Pharmacist dashboards
- **EMR (Doctor Desk)** — Digital prescriptions, vitals, diagnosis notes
- **WhatsApp Bot** — Automated booking confirmations & reminders
- **Pharmacy Module** — Medicine inventory, low-stock alerts, dispense tracking
- **Patient Records** — Lab reports, visit history, medical records
- **Financial Analytics** — Revenue charts, day-end settlement, doctor-wise reports
- **Mobile Responsive** — Fully responsive for phones, tablets, and desktops

## 🛠️ Tech Stack
- **Backend:** Python 3.x + Flask 3.x
- **Database:** SQLite (via SQLAlchemy-lite/raw sqlite3)
- **Frontend:** Tailwind CSS + Chart.js + FontAwesome 6
- **Payments:** UPI QR (Ankit Shaw — ankitshaw9932@okicici)
- **Notifications:** WhatsApp API deep links + Bot simulator

## ⚡ Quick Start
```bash
pip install flask
python database.py    # Initialize DB + seed data
python app.py         # Start server at http://127.0.0.1:5000
```

## 🔑 Default Login Credentials
| Role | Username | Password |
|------|----------|----------|
| Admin | admin | admin123 |
| Reception | reception | recep123 |
| Doctor (Rajesh) | dr_rajesh | doc123 |
| Doctor (Priya) | dr_priya | doc123 |
| Pharmacy | pharmacy | pharma123 |

## 📁 Project Structure
```
├── app.py              # Flask routes & API endpoints
├── database.py         # SQLite schema + seed data
├── templates/          # Jinja2 HTML templates (16+ pages)
├── static/images/      # QR code & static assets
├── run.bat            # Windows quick-start script
└── README.md
```

## 🏗️ Architecture
- Multi-role login with session-based auth
- 10% advance → 7-day valid token → Reception check-in → Doctor desk → Prescription → Invoice
- WhatsApp bot simulator on every page
- Real-time OPD TV display with browser Speech Synthesis
