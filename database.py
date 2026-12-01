import sqlite3
import os
from datetime import datetime, timedelta

if os.environ.get('VERCEL'):
    DB_PATH = '/tmp/clinic.db'
else:
    DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'clinic.db')

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # 1. Doctors Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            degree TEXT NOT NULL,
            specialization TEXT NOT NULL,
            experience_years INTEGER NOT NULL DEFAULT 5,
            consultation_fee REAL NOT NULL DEFAULT 500.0,
            opd_timings TEXT NOT NULL DEFAULT '10:00 AM - 02:00 PM, 05:00 PM - 08:00 PM',
            available_days TEXT NOT NULL DEFAULT 'Mon,Tue,Wed,Thu,Fri,Sat',
            room_number TEXT DEFAULT 'Room 1',
            avatar_url TEXT DEFAULT '',
            keywords TEXT DEFAULT '',
            status TEXT DEFAULT 'active'
        )
    ''')

    # 2. Patients Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uhid TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            age INTEGER,
            gender TEXT,
            blood_group TEXT,
            address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 3. Appointments Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_number INTEGER NOT NULL,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            appointment_date DATE NOT NULL,
            slot_time TEXT NOT NULL,
            total_fee REAL NOT NULL,
            advance_paid REAL NOT NULL,
            balance_due REAL NOT NULL,
            payment_status TEXT NOT NULL DEFAULT 'ADVANCE_PAID',
            valid_until DATE NOT NULL,
            status TEXT NOT NULL DEFAULT 'CONFIRMED',
            chief_complaint TEXT,
            symptoms TEXT,
            diagnosis TEXT,
            bp TEXT,
            pulse TEXT,
            weight REAL,
            temperature REAL,
            reschedule_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id)
        )
    ''')

    # 4. Prescriptions Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS prescriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            appointment_id INTEGER NOT NULL,
            doctor_notes TEXT,
            tests_recommended TEXT,
            follow_up_date DATE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (appointment_id) REFERENCES appointments(id)
        )
    ''')

    # 5. Prescription Medicines Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS prescription_medicines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            prescription_id INTEGER NOT NULL,
            medicine_name TEXT NOT NULL,
            dosage TEXT NOT NULL,
            frequency TEXT NOT NULL,
            timing TEXT NOT NULL,
            duration_days INTEGER NOT NULL DEFAULT 5,
            FOREIGN KEY (prescription_id) REFERENCES prescriptions(id)
        )
    ''')

    # 6. Invoices Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_number TEXT UNIQUE NOT NULL,
            appointment_id INTEGER NOT NULL,
            total_amount REAL NOT NULL,
            advance_deducted REAL NOT NULL,
            balance_paid REAL NOT NULL,
            payment_mode TEXT NOT NULL DEFAULT 'Cash',
            paid_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (appointment_id) REFERENCES appointments(id)
        )
    ''')

    # 7. WhatsApp Messages Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS whatsapp_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            appointment_id INTEGER,
            phone TEXT NOT NULL,
            sender TEXT NOT NULL DEFAULT 'BOT',
            message_type TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (appointment_id) REFERENCES appointments(id)
        )
    ''')

    # 8. Pharmacy / Medicines Inventory Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pharmacy_inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Tablet', -- Tablet, Syrup, Injection, Ointment, Drops
            batch_no TEXT NOT NULL,
            stock_quantity INTEGER NOT NULL DEFAULT 100,
            unit_price REAL NOT NULL DEFAULT 10.0,
            expiry_date DATE NOT NULL,
            reorder_level INTEGER NOT NULL DEFAULT 20,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 9. Patient Lab Reports & File Uploads Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS patient_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            appointment_id INTEGER,
            title TEXT NOT NULL,
            report_type TEXT NOT NULL DEFAULT 'Blood Test', -- Blood Test, X-Ray, MRI, USG, Prescription Scan
            file_url TEXT NOT NULL,
            notes TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        )
    ''')

    # 10. Users Table (Roles: admin, doctor, receptionist, pharmacist)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL, -- admin, doctor, receptionist, pharmacist
            doctor_id INTEGER,
            name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Safe Schema Migrations for existing database
    try:
        cursor.execute("ALTER TABLE doctors ADD COLUMN room_number TEXT DEFAULT 'Room 1'")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE doctors ADD COLUMN keywords TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE appointments ADD COLUMN reschedule_count INTEGER DEFAULT 0")
    except Exception:
        pass

    # Ensure doctors have assigned room numbers
    cursor.execute("UPDATE doctors SET room_number = 'Room 1' WHERE id = 1 AND (room_number IS NULL OR room_number = '')")
    cursor.execute("UPDATE doctors SET room_number = 'Room 2' WHERE id = 2 AND (room_number IS NULL OR room_number = '')")
    cursor.execute("UPDATE doctors SET room_number = 'Room 3' WHERE id = 3 AND (room_number IS NULL OR room_number = '')")
    cursor.execute("UPDATE doctors SET room_number = 'Room 4' WHERE id = 4 AND (room_number IS NULL OR room_number = '')")

    conn.commit()

    # Seed Default Doctors if empty (fixes Vercel cold-start empty DB)
    cursor.execute('SELECT COUNT(*) as cnt FROM doctors')
    if cursor.fetchone()['cnt'] == 0:
        sample_doctors = [
            ('Dr. Rajesh Sharma', 'MBBS, MD (General Medicine)', 'General Physician', 12, 500.0, '10:00 AM - 02:00 PM, 05:00 PM - 08:00 PM', 'Mon,Tue,Wed,Thu,Fri,Sat', 'Room 1', 'https://images.unsplash.com/photo-1622253692010-333f2da6031d?w=300&h=300&fit=crop&crop=face', 'fever cough cold headache weakness flu viral stomach pain', 'active'),
            ('Dr. Priya Mehta', 'MBBS, MS (Gynecology)', 'Gynecologist & Obstetrician', 9, 700.0, '11:00 AM - 03:00 PM, 06:00 PM - 09:00 PM', 'Mon,Tue,Wed,Thu,Fri', 'Room 2', 'https://images.unsplash.com/photo-1594824813587-630e28d84428?w=300&h=300&fit=crop&crop=face', 'pregnancy periods pcos menstrual pain women health delivery', 'active'),
            ('Dr. Vikram Malhotra', 'MBBS, MD, DM (Cardiology)', 'Senior Cardiologist', 16, 1000.0, '09:00 AM - 01:00 PM', 'Mon,Wed,Fri,Sat', 'Room 3', 'https://images.unsplash.com/photo-1537368910025-700350fe46c7?w=300&h=300&fit=crop&crop=face', 'chest pain heart palpitations breath high cholesterol cardiac', 'active'),
            ('Dr. Anjali Sen', 'BDS, MDS (Orthodontics)', 'Dental Specialist', 7, 400.0, '10:00 AM - 01:00 PM, 04:00 PM - 07:30 PM', 'Tue,Wed,Thu,Fri,Sat,Sun', 'Room 4', 'https://images.unsplash.com/photo-1559839734-2b71ea197ec2?w=300&h=300&fit=crop&crop=face', 'tooth pain cavity bleeding gums dental braces rct teeth', 'active')
        ]
        cursor.executemany('''
            INSERT INTO doctors (name, degree, specialization, experience_years, consultation_fee, opd_timings, available_days, room_number, avatar_url, keywords, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', sample_doctors)
        conn.commit()

    # Seed Default Users if empty
    cursor.execute('SELECT COUNT(*) as cnt FROM users')
    if cursor.fetchone()['cnt'] == 0:
        sample_users = [
            ('admin', 'admin123', 'admin', None, 'Clinic Administrator'),
            ('reception', 'recep123', 'receptionist', None, 'Front Desk Receptionist'),
            ('dr_rajesh', 'doc123', 'doctor', 1, 'Dr. Rajesh Sharma'),
            ('dr_priya', 'doc123', 'doctor', 2, 'Dr. Priya Mehta'),
            ('pharmacy', 'pharma123', 'pharmacist', None, 'Chief Pharmacist')
        ]
        cursor.executemany('''
            INSERT INTO users (username, password, role, doctor_id, name)
            VALUES (?, ?, ?, ?, ?)
        ''', sample_users)
        conn.commit()

    # Seed Pharmacy Medicines if empty
    cursor.execute('SELECT COUNT(*) as cnt FROM pharmacy_inventory')
    if cursor.fetchone()['cnt'] == 0:
        sample_medicines = [
            ('Tab Paracetamol 650mg (Dolo)', 'Tablet', 'BTH-801', 450, 2.50, '2027-12-31', 50),
            ('Tab Azithromycin 500mg (Azithral)', 'Tablet', 'BTH-802', 120, 22.00, '2027-08-30', 30),
            ('Tab Pantoprazole 40mg (Pan-40)', 'Tablet', 'BTH-803', 300, 9.50, '2028-01-15', 40),
            ('Syrup Ascoril-D (Cough Syrup)', 'Syrup', 'BTH-804', 18, 115.00, '2027-06-20', 25), # Low stock
            ('Tab Telmisartan 40mg (Telma)', 'Tablet', 'BTH-805', 210, 8.00, '2027-11-10', 30),
            ('Tab Montelukast + Levocetirizine', 'Tablet', 'BTH-806', 180, 14.00, '2028-03-31', 30),
            ('Tab Amoxicillin + Clavulanic Acid (Augmentin 625)', 'Tablet', 'BTH-807', 90, 28.00, '2027-09-15', 25),
            ('Calcium + Vitamin D3 Tablets (Shelcal 500)', 'Tablet', 'BTH-808', 250, 7.50, '2028-05-30', 40),
            ('Diclofenac Sodium Gel (Volini)', 'Ointment', 'BTH-809', 15, 95.00, '2027-04-10', 20) # Low stock
        ]
        cursor.executemany('''
            INSERT INTO pharmacy_inventory (name, category, batch_no, stock_quantity, unit_price, expiry_date, reorder_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', sample_medicines)
        conn.commit()

    # Seed Sample Report if empty
    cursor.execute('SELECT COUNT(*) as cnt FROM patient_reports')
    if cursor.fetchone()['cnt'] == 0:
        cursor.execute('''
            INSERT INTO patient_reports (patient_id, appointment_id, title, report_type, file_url, notes)
            VALUES (1, 1, 'Complete Blood Count (CBC) & Lipid Profile', 'Blood Test', 'https://images.unsplash.com/photo-1579154204601-01588f351e67?w=800&fit=crop', 'Hemoglobin 13.8 g/dL, Cholesterol normal, WBC within limits.')
        ''')
        cursor.execute('''
            INSERT INTO patient_reports (patient_id, appointment_id, title, report_type, file_url, notes)
            VALUES (1, 1, 'Chest X-Ray PA View', 'X-Ray', 'https://images.unsplash.com/photo-1516549655169-df83a0774514?w=800&fit=crop', 'Bilateral lung fields clear, no focal consolidation.')
        ''')
        conn.commit()

    conn.close()

if __name__ == '__main__':
    init_db()
    print("Database updated with Pharmacy, Reports, and Users tables successfully!")
