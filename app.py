from flask import Flask, render_template, request, jsonify, redirect, url_for, session, flash
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, init_db
from datetime import datetime, timedelta, date
import random
import os

app = Flask(__name__)
app.secret_key = 'aequlvion-clinic-secret-key-2026'

# Ensure database tables and initial records exist
try:
    init_db()
except Exception as e:
    print(f"Database init notice: {e}")

# ----- Role-Based Access Decorator ----- #
def login_required(*allowed_roles):
    """Decorator to restrict route access to logged-in users with specific roles."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = session.get('user')
            if not user:
                flash("Please log in or sign up with your credentials to access this portal.", "warning")
                return redirect(url_for('login', next=request.path))
            if allowed_roles and user.get('role') not in allowed_roles and user.get('role') != 'admin':
                flash(f"Access denied. Required role: {', '.join(allowed_roles)}.", "danger")
                return redirect(url_for('login', next=request.path))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# Real UPI Configuration (Ankit Shaw)
CLINIC_UPI_ID = "ankitshaw9932@okicici"
CLINIC_PAYEE_NAME = "Ankit Shaw"
CLINIC_QR_IMAGE = "/static/images/ankit_qr.jpg"

@app.context_processor
def inject_global_settings():
    return {
        'CLINIC_UPI_ID': CLINIC_UPI_ID,
        'CLINIC_PAYEE_NAME': CLINIC_PAYEE_NAME,
        'CLINIC_QR_IMAGE': CLINIC_QR_IMAGE,
        'current_user': session.get('user'),
        'today_date': date.today().strftime('%Y-%m-%d')
    }

def send_whatsapp_notification(phone, message_type, content, appointment_id=None, sender='BOT'):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO whatsapp_messages (appointment_id, phone, sender, message_type, content)
        VALUES (?, ?, ?, ?, ?)
    ''', (appointment_id, phone, sender, message_type, content))
    conn.commit()
    conn.close()

def check_expired_appointments():
    conn = get_db()
    cursor = conn.cursor()
    today_str = date.today().strftime('%Y-%m-%d')
    cursor.execute('''
        UPDATE appointments
        SET status = 'EXPIRED', payment_status = 'REFUND_EXPIRED'
        WHERE valid_until < ? AND status IN ('CONFIRMED')
    ''', (today_str,))
    conn.commit()
    conn.close()

# ----------------- AUTHENTICATION & LOGIN ----------------- #

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
        user = cursor.fetchone()
        conn.close()

        # Check password with hash or fallback to plaintext for seeded accounts
        valid_password = False
        if user:
            stored_pass = user['password']
            if stored_pass.startswith('scrypt:') or stored_pass.startswith('pbkdf2:'):
                valid_password = check_password_hash(stored_pass, password)
            else:
                valid_password = (stored_pass == password)

        if user and valid_password:
            session['user'] = {
                'id': user['id'],
                'username': user['username'],
                'role': user['role'],
                'name': user['name'],
                'doctor_id': user['doctor_id']
            }
            next_url = request.args.get('next')
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            if user['role'] == 'doctor' and user['doctor_id']:
                return redirect(url_for('doctor_desk', doctor_id=user['doctor_id']))
            elif user['role'] == 'receptionist':
                return redirect(url_for('reception_desk'))
            elif user['role'] == 'pharmacist':
                return redirect(url_for('pharmacy_portal'))
            return redirect(url_for('admin_panel'))
        return render_template('login.html', error='Invalid Username or Password')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("You have been signed out successfully. Please sign in to continue.", "info")
    return redirect(url_for('login'))

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, specialization FROM doctors WHERE status = 'active'")
    doctors = cursor.fetchall()

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        role = request.form.get('role', 'receptionist')
        doctor_id = request.form.get('doctor_id') or None

        if not name or not username or not password:
            conn.close()
            return render_template('signup.html', error='All fields are required', doctors=doctors)

        # Check existing username
        cursor.execute("SELECT id FROM users WHERE username = ?", (username,))
        existing = cursor.fetchone()
        if existing:
            conn.close()
            return render_template('signup.html', error=f'Username "{username}" is already taken. Please choose another.', doctors=doctors)

        # Secure password hashing with werkzeug.security
        hashed_password = generate_password_hash(password)

        # Insert new user
        cursor.execute('''
            INSERT INTO users (username, password, role, doctor_id, name)
            VALUES (?, ?, ?, ?, ?)
        ''', (username, hashed_password, role, doctor_id, name))
        new_id = cursor.lastrowid
        conn.commit()
        conn.close()

        # Automatically log the user in
        session['user'] = {
            'id': new_id,
            'username': username,
            'role': role,
            'name': name,
            'doctor_id': doctor_id
        }

        if role == 'doctor' and doctor_id:
            return redirect(url_for('doctor_desk', doctor_id=doctor_id))
        elif role == 'doctor':
            return redirect(url_for('doctor_home'))
        elif role == 'receptionist':
            return redirect(url_for('reception_desk'))
        elif role == 'pharmacist':
            return redirect(url_for('pharmacy_portal'))
        return redirect(url_for('admin_panel'))

    conn.close()
    return render_template('signup.html', doctors=doctors)

# ----------------- HOME & PATIENT BOOKING ----------------- #

@app.route('/')
def home():
    check_expired_appointments()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM doctors WHERE status = 'active' ORDER BY id ASC")
    doctors = cursor.fetchall()
    conn.close()
    return render_template('index.html', doctors=doctors)

@app.route('/api/doctors/search')
def api_search_doctors():
    query = request.args.get('q', '').strip().lower()
    conn = get_db()
    cursor = conn.cursor()

    if not query:
        cursor.execute("SELECT * FROM doctors WHERE status = 'active'")
        doctors = [dict(d) for d in cursor.fetchall()]
        conn.close()
        return jsonify({'doctors': doctors})

    cursor.execute('''
        SELECT * FROM doctors 
        WHERE status = 'active' 
          AND (LOWER(name) LIKE ? OR LOWER(specialization) LIKE ? OR LOWER(keywords) LIKE ? OR LOWER(degree) LIKE ?)
    ''', (f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%"))
    doctors = [dict(d) for d in cursor.fetchall()]
    conn.close()

    for doc in doctors:
        match_reason = "Specialist Match"
        if query in doc['keywords'].lower():
            match_reason = f"Recommended for '{query}' symptoms"
        elif query in doc['specialization'].lower():
            match_reason = f"Specialist in {doc['specialization']}"
        doc['match_reason'] = match_reason

    return jsonify({'doctors': doctors, 'query': query})

@app.route('/book')
def book_page():
    doctor_id = request.args.get('doctor_id', type=int)
    symptom = request.args.get('symptom', '').strip()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM doctors WHERE status = 'active' ORDER BY id ASC")
    doctors = cursor.fetchall()
    conn.close()
    today_str = date.today().strftime('%Y-%m-%d')
    return render_template('book.html', doctors=doctors, selected_doctor_id=doctor_id, symptom=symptom, today_str=today_str)

@app.route('/api/book', methods=['POST'])
def api_book_appointment():
    data = request.form if request.form else request.get_json()
    if not data:
        return jsonify({'success': False, 'message': 'Invalid form data'}), 400

    doctor_id = int(data.get('doctor_id'))
    name = data.get('name', '').strip()
    phone = data.get('phone', '').strip()
    age = int(data.get('age', 0)) if data.get('age') else None
    gender = data.get('gender', 'Other')
    blood_group = data.get('blood_group', '')
    address = data.get('address', '')
    appointment_date = data.get('appointment_date')
    slot_time = data.get('slot_time', '10:00 AM')
    chief_complaint = data.get('chief_complaint', '')

    if not name or not phone or not doctor_id or not appointment_date:
        return jsonify({'success': False, 'message': 'All required fields must be filled'}), 400

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,))
    doctor = cursor.fetchone()
    if not doctor:
        conn.close()
        return jsonify({'success': False, 'message': 'Doctor not found'}), 404

    consultation_fee = float(doctor['consultation_fee'])
    advance_paid = round(consultation_fee * 0.10, 2)
    balance_due = round(consultation_fee * 0.90, 2)

    cursor.execute("SELECT * FROM patients WHERE phone = ?", (phone,))
    patient = cursor.fetchone()
    if patient:
        patient_id = patient['id']
        uhid = patient['uhid']
    else:
        uhid = f"UHID-{random.randint(1000, 9999)}"
        cursor.execute('''
            INSERT INTO patients (uhid, name, phone, age, gender, blood_group, address)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (uhid, name, phone, age, gender, blood_group, address))
        patient_id = cursor.lastrowid

    cursor.execute('''
        SELECT COUNT(*) as count FROM appointments 
        WHERE doctor_id = ? AND appointment_date = ?
    ''', (doctor_id, appointment_date))
    token_number = cursor.fetchone()['count'] + 1

    booking_dt = datetime.strptime(appointment_date, '%Y-%m-%d')
    valid_until = (booking_dt + timedelta(days=7)).strftime('%Y-%m-%d')

    cursor.execute('''
        INSERT INTO appointments (
            token_number, patient_id, doctor_id, appointment_date, slot_time,
            total_fee, advance_paid, balance_due, payment_status, valid_until,
            status, chief_complaint
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ADVANCE_PAID', ?, 'CONFIRMED', ?)
    ''', (
        token_number, patient_id, doctor_id, appointment_date, slot_time,
        consultation_fee, advance_paid, balance_due, valid_until, chief_complaint
    ))
    appointment_id = cursor.lastrowid
    conn.commit()
    conn.close()

    wa_msg = (
        f"🏥 *AEQULVION CLINIC - APPOINTMENT CONFIRMED*\n"
        f"Namaste *{name}*, aapka OPD consultation slot book ho chuka hai!\n\n"
        f"🎫 *Token Number:* #{token_number:02d}\n"
        f"👨‍⚕️ *Doctor:* {doctor['name']} ({doctor['specialization']})\n"
        f"📅 *Date & Slot:* {appointment_date} at {slot_time}\n"
        f"💳 *10% Advance Paid:* ₹{advance_paid:.2f} (Online Confirmed ✅)\n"
        f"💵 *Balance to Pay at Clinic:* ₹{balance_due:.2f}\n\n"
        f"🛡️ *7-Day Reschedule Guarantee Active:*\n"
        f"Agar aap kisi wajah se {appointment_date} ko nahi aa pate, toh aapka yeh ₹{advance_paid:.2f} advance *{valid_until}* tak valid rahega.\n\n"
        f"👉 *Digital Pass Link:* http://127.0.0.1:5000/booking/{appointment_id}\n"
        f"👉 *Self Reschedule Portal:* http://127.0.0.1:5000/reschedule-portal?phone={phone}\n"
        f"Ya fir WhatsApp chat me *'RESCHEDULE'* likhein."
    )
    send_whatsapp_notification(phone, 'BOOKING_CONFIRMATION', wa_msg, appointment_id=appointment_id)

    return jsonify({
        'success': True,
        'appointment_id': appointment_id,
        'token_number': token_number,
        'redirect_url': f'/booking/{appointment_id}',
        'phone': phone
    })

@app.route('/booking/<int:appointment_id>')
def booking_success(appointment_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, p.uhid, p.age, p.gender,
               d.name as doctor_name, d.specialization, d.degree
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (appointment_id,))
    appointment = cursor.fetchone()
    conn.close()

    if not appointment:
        return "Appointment not found", 404

    valid_dt = datetime.strptime(appointment['valid_until'], '%Y-%m-%d').date()
    days_left = max(0, (valid_dt - date.today()).days)

    return render_template('booking_success.html', appt=appointment, days_left=days_left)

# ----------------- 📺 WAITING ROOM TV / OPD LIVE DISPLAY ----------------- #

@app.route('/tv')
@app.route('/tv/')
@app.route('/opd-display')
@app.route('/opd-display/')
def opd_display_tv():
    today_str = date.today().strftime('%Y-%m-%d')
    conn = get_db()
    cursor = conn.cursor()

    # Active consultation (Currently inside doctor room)
    cursor.execute('''
        SELECT a.*, p.name as patient_name, d.name as doctor_name, d.specialization, d.room_number
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.appointment_date = ? AND a.status = 'IN_CONSULTATION'
        ORDER BY a.token_number ASC LIMIT 1
    ''', (today_str,))
    current_serving = cursor.fetchone()

    # Next queue (Waiting in clinic)
    cursor.execute('''
        SELECT a.*, p.name as patient_name, d.name as doctor_name, d.specialization, d.room_number
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.appointment_date = ? AND a.status = 'ARRIVED'
        ORDER BY a.token_number ASC LIMIT 8
    ''', (today_str,))
    waiting_queue = cursor.fetchall()

    # Doctor rooms status
    cursor.execute('''
        SELECT d.*, 
            (SELECT COUNT(*) FROM appointments a WHERE a.doctor_id = d.id AND a.appointment_date = ? AND a.status IN ('ARRIVED', 'IN_CONSULTATION')) as active_count
        FROM doctors d WHERE d.status = 'active'
    ''', (today_str,))
    doctors_status = cursor.fetchall()

    conn.close()

    return render_template('opd_tv.html', 
        current_serving=current_serving, 
        waiting_queue=waiting_queue, 
        doctors_status=doctors_status, 
        today_str=today_str,
        now_time=datetime.now().strftime('%I:%M %p')
    )

@app.route('/api/tv/status')
def api_tv_status():
    today_str = date.today().strftime('%Y-%m-%d')
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.id, a.token_number, a.status, p.name as patient_name, d.name as doctor_name, d.room_number
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.appointment_date = ? AND a.status = 'IN_CONSULTATION'
        ORDER BY a.token_number ASC LIMIT 1
    ''', (today_str,))
    current = cursor.fetchone()

    cursor.execute('''
        SELECT a.id, a.token_number, a.status, p.name as patient_name, d.name as doctor_name, d.room_number
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.appointment_date = ? AND a.status = 'ARRIVED'
        ORDER BY a.token_number ASC LIMIT 25
    ''', (today_str,))
    waiting = [dict(w) for w in cursor.fetchall()]
    conn.close()

    return jsonify({
        'current': dict(current) if current else None,
        'waiting': waiting,
        'time': datetime.now().strftime('%I:%M:%S %p')
    })

# ----------------- 💊 PHARMACY & INVENTORY MANAGEMENT ----------------- #

@app.route('/pharmacy')
@app.route('/pharmacy/')
@login_required('pharmacist', 'admin')
def pharmacy_portal():
    search = request.args.get('q', '').strip()
    category = request.args.get('category', '').strip()

    conn = get_db()
    cursor = conn.cursor()
    query = "SELECT * FROM pharmacy_inventory WHERE 1=1"
    params = []
    if search:
        query += " AND (name LIKE ? OR batch_no LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    if category:
        query += " AND category = ?"
        params.append(category)

    query += " ORDER BY name ASC"
    cursor.execute(query, tuple(params))
    medicines = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) as low_stock FROM pharmacy_inventory WHERE stock_quantity <= reorder_level")
    low_stock_count = cursor.fetchone()['low_stock']

    cursor.execute("SELECT COUNT(*) as total_items FROM pharmacy_inventory")
    total_items = cursor.fetchone()['total_items']

    conn.close()
    return render_template('pharmacy.html', 
        medicines=medicines, 
        low_stock_count=low_stock_count, 
        total_items=total_items, 
        search=search, 
        category=category
    )

@app.route('/api/pharmacy/add', methods=['POST'])
def api_pharmacy_add():
    data = request.form
    name = data.get('name')
    category = data.get('category', 'Tablet')
    batch_no = data.get('batch_no', f"BTH-{random.randint(100, 999)}")
    stock = int(data.get('stock_quantity', 100))
    price = float(data.get('unit_price', 10.0))
    expiry = data.get('expiry_date', '2028-12-31')
    reorder = int(data.get('reorder_level', 20))

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO pharmacy_inventory (name, category, batch_no, stock_quantity, unit_price, expiry_date, reorder_level)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (name, category, batch_no, stock, price, expiry, reorder))
    conn.commit()
    conn.close()

    return redirect(url_for('pharmacy_portal'))

@app.route('/api/pharmacy/dispense', methods=['POST'])
def api_pharmacy_dispense():
    data = request.get_json() or {}
    items = data.get('items', [])
    patient_name = data.get('patient_name', 'Walk-in Customer')
    total_amount = 0.0

    conn = get_db()
    cursor = conn.cursor()
    for item in items:
        med_id = item.get('id')
        qty = int(item.get('qty', 1))
        cursor.execute("SELECT stock_quantity, unit_price FROM pharmacy_inventory WHERE id = ?", (med_id,))
        med = cursor.fetchone()
        if med and med['stock_quantity'] >= qty:
            new_stock = med['stock_quantity'] - qty
            cursor.execute("UPDATE pharmacy_inventory SET stock_quantity = ? WHERE id = ?", (new_stock, med_id))
            total_amount += med['unit_price'] * qty

    conn.commit()
    conn.close()

    return jsonify({'success': True, 'total_amount': total_amount, 'message': 'Medicine dispensed & stock updated!'})

@app.route('/api/pharmacy/edit/<int:med_id>', methods=['POST'])
@login_required('pharmacist', 'admin')
def api_pharmacy_edit(med_id):
    data = request.form
    name = data.get('name')
    category = data.get('category', 'Tablet')
    batch_no = data.get('batch_no')
    stock = int(data.get('stock_quantity', 100))
    price = float(data.get('unit_price', 10.0))
    expiry = data.get('expiry_date', '2028-12-31')
    reorder = int(data.get('reorder_level', 20))

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE pharmacy_inventory 
        SET name = ?, category = ?, batch_no = ?, stock_quantity = ?, unit_price = ?, expiry_date = ?, reorder_level = ?
        WHERE id = ?
    ''', (name, category, batch_no, stock, price, expiry, reorder, med_id))
    conn.commit()
    conn.close()
    return redirect(url_for('pharmacy_portal'))

@app.route('/api/pharmacy/delete/<int:med_id>', methods=['POST'])
@login_required('pharmacist', 'admin')
def api_pharmacy_delete(med_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM pharmacy_inventory WHERE id = ?", (med_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('pharmacy_portal'))

@app.route('/api/appointments/prescription')
def api_get_appointment_prescription():
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify({'prescription': None, 'medicines': []})

    conn = get_db()
    cursor = conn.cursor()

    # Find appointment by ID or patient name or phone
    cursor.execute('''
        SELECT a.id as appointment_id, a.appointment_date, p.name as patient_name, p.phone as patient_phone,
               d.name as doctor_name, pr.id as prescription_id, pr.doctor_notes
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        JOIN prescriptions pr ON pr.appointment_id = a.id
        WHERE CAST(a.id AS TEXT) = ? OR p.name LIKE ? OR p.phone LIKE ?
        ORDER BY a.id DESC LIMIT 1
    ''', (query, f"%{query}%", f"%{query}%"))
    appt = cursor.fetchone()

    if not appt:
        conn.close()
        return jsonify({'prescription': None, 'medicines': []})

    # Fetch prescription medicines
    cursor.execute('''
        SELECT pm.* 
        FROM prescription_medicines pm 
        WHERE pm.prescription_id = ?
    ''', (appt['prescription_id'],))
    rx_meds = cursor.fetchall()

    # Fetch all inventory medicines to find best match and unit price
    cursor.execute("SELECT id, name, unit_price, stock_quantity FROM pharmacy_inventory")
    inventory = cursor.fetchall()

    medicines_data = []
    for m in rx_meds:
        med_name = m['medicine_name']
        inv_match = None
        # Match inventory by substring
        for inv in inventory:
            if inv['name'].lower() in med_name.lower() or med_name.lower() in inv['name'].lower():
                inv_match = inv
                break
        
        # Calculate quantity based on duration and frequency (default e.g. 10 tabs)
        duration = m['duration_days'] or 5
        qty = max(1, duration * 2)

        medicines_data.append({
            'name': med_name,
            'dosage': m['dosage'],
            'frequency': m['frequency'],
            'timing': m['timing'],
            'days': duration,
            'quantity': qty,
            'inventory_id': inv_match['id'] if inv_match else (inventory[0]['id'] if inventory else 1),
            'unit_price': inv_match['unit_price'] if inv_match else 10.0,
            'stock': inv_match['stock_quantity'] if inv_match else 0
        })

    conn.close()
    return jsonify({
        'appointment_id': appt['appointment_id'],
        'patient_name': appt['patient_name'],
        'doctor_name': appt['doctor_name'],
        'date': appt['appointment_date'],
        'prescription': {
            'id': appt['prescription_id'],
            'notes': appt['doctor_notes']
        },
        'medicines': medicines_data
    })

# ----------------- 📁 PATIENT LAB REPORTS & HISTORY ----------------- #

@app.route('/patient/<int:patient_id>/reports')
def patient_reports_view(patient_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM patients WHERE id = ?", (patient_id,))
    patient = cursor.fetchone()
    if not patient:
        conn.close()
        return "Patient not found", 404

    cursor.execute("SELECT * FROM patient_reports WHERE patient_id = ? ORDER BY id DESC", (patient_id,))
    reports = cursor.fetchall()

    cursor.execute('''
        SELECT a.*, d.name as doctor_name 
        FROM appointments a 
        JOIN doctors d ON a.doctor_id = d.id 
        WHERE a.patient_id = ? ORDER BY a.appointment_date DESC
    ''', (patient_id,))
    visits = cursor.fetchall()

    conn.close()
    return render_template('patient_reports.html', patient=patient, reports=reports, visits=visits)

@app.route('/api/patient/<int:patient_id>/reports/add', methods=['POST'])
def api_add_patient_report(patient_id):
    data = request.form
    title = data.get('title')
    report_type = data.get('report_type', 'Blood Test')
    file_url = data.get('file_url', 'https://images.unsplash.com/photo-1579154204601-01588f351e67?w=800&fit=crop')
    notes = data.get('notes', '')

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO patient_reports (patient_id, title, report_type, file_url, notes)
        VALUES (?, ?, ?, ?, ?)
    ''', (patient_id, title, report_type, file_url, notes))
    conn.commit()
    conn.close()

    return redirect(url_for('patient_reports_view', patient_id=patient_id))

# ----------------- 📊 FINANCIAL SETTLEMENT & CASHIER CLOSING ----------------- #

@app.route('/admin/finance')
@login_required('admin')
def finance_settlement_view():
    selected_date = request.args.get('date', date.today().strftime('%Y-%m-%d'))
    conn = get_db()
    cursor = conn.cursor()

    # Today's collections
    cursor.execute('''
        SELECT 
            SUM(CASE WHEN payment_mode = 'Cash' THEN balance_paid ELSE 0 END) as cash_collected,
            SUM(CASE WHEN payment_mode = 'UPI' THEN balance_paid ELSE 0 END) as upi_collected,
            SUM(CASE WHEN payment_mode = 'Card' THEN balance_paid ELSE 0 END) as card_collected,
            SUM(balance_paid) as total_counter_balance,
            SUM(advance_deducted) as total_advance_adjusted
        FROM invoices WHERE DATE(paid_at) = ?
    ''', (selected_date,))
    summary = cursor.fetchone()

    # Invoices list for selected date
    cursor.execute('''
        SELECT i.*, p.name as patient_name, d.name as doctor_name
        FROM invoices i
        JOIN appointments a ON i.appointment_id = a.id
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE DATE(i.paid_at) = ?
        ORDER BY i.id DESC
    ''', (selected_date,))
    invoices = cursor.fetchall()

    conn.close()
    return render_template('finance_settlement.html', 
        summary=summary, 
        invoices=invoices, 
        selected_date=selected_date
    )

# ----------------- 7-DAY RESCHEDULE SELF-SERVICE ----------------- #

@app.route('/reschedule-portal')
def reschedule_portal():
    phone = request.args.get('phone', '').strip()
    token = request.args.get('token', '').strip()
    appointment = None
    days_left = 0

    if phone or token:
        conn = get_db()
        cursor = conn.cursor()
        today_str = date.today().strftime('%Y-%m-%d')
        query = '''
            SELECT a.*, p.name as patient_name, p.phone as patient_phone, p.uhid,
                   d.name as doctor_name, d.specialization
            FROM appointments a
            JOIN patients p ON a.patient_id = p.id
            JOIN doctors d ON a.doctor_id = d.id
            WHERE a.status IN ('CONFIRMED', 'ARRIVED') AND a.valid_until >= ?
        '''
        params = [today_str]
        if phone:
            query += " AND p.phone = ?"
            params.append(phone)
        elif token:
            query += " AND (a.id = ? OR a.token_number = ?)"
            params.extend([token, token])

        query += " ORDER BY a.id DESC LIMIT 1"
        cursor.execute(query, tuple(params))
        appointment = cursor.fetchone()
        conn.close()

        if appointment:
            valid_dt = datetime.strptime(appointment['valid_until'], '%Y-%m-%d').date()
            days_left = max(0, (valid_dt - date.today()).days)

    return render_template('reschedule_portal.html', appt=appointment, phone=phone, token=token, days_left=days_left)

@app.route('/api/reschedule-self', methods=['POST'])
def api_reschedule_self():
    data = request.form if request.form else request.get_json() or {}
    appointment_id = int(data.get('appointment_id'))
    new_date = data.get('new_date')
    new_time = data.get('new_time', '11:00 AM')

    if not new_date or not appointment_id:
        return jsonify({'success': False, 'message': 'Missing appointment ID or new date'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, d.name as doctor_name, d.specialization
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (appointment_id,))
    appt = cursor.fetchone()

    if not appt:
        conn.close()
        return jsonify({'success': False, 'message': 'Appointment not found'}), 404

    valid_until = datetime.strptime(appt['valid_until'], '%Y-%m-%d').date()
    new_dt = datetime.strptime(new_date, '%Y-%m-%d').date()
    if new_dt > valid_until:
        conn.close()
        return jsonify({'success': False, 'message': f'Date exceeds 7-day validity limit ({valid_until})'}), 400

    cursor.execute("SELECT COUNT(*) as count FROM appointments WHERE doctor_id = ? AND appointment_date = ?", (appt['doctor_id'], new_date))
    new_token = cursor.fetchone()['count'] + 1

    cursor.execute('''
        UPDATE appointments 
        SET appointment_date = ?, slot_time = ?, token_number = ?, status = 'CONFIRMED',
            reschedule_count = reschedule_count + 1
        WHERE id = ?
    ''', (new_date, new_time, new_token, appointment_id))
    conn.commit()
    conn.close()

    wa_msg = (
        f"🔄 *AEQULVION CLINIC - SLOT RESCHEDULED*\n"
        f"Namaste *{appt['patient_name']}*, aapka appointment 7-Day Guarantee ke tahat successfully reschedule ho gaya hai!\n\n"
        f"🎫 *New Token Number:* #{new_token:02d}\n"
        f"👨‍⚕️ *Doctor:* {appt['doctor_name']} ({appt['specialization']})\n"
        f"📅 *New Date & Slot:* {new_date} at {new_time}\n"
        f"💰 *Advance Carried Forward:* ₹{appt['advance_paid']:.2f} (Zero Extra Charge ✅)\n"
        f"💵 *Balance to Pay at Clinic:* ₹{appt['balance_due']:.2f}\n"
        f"⏳ *Valid Till:* {appt['valid_until']}\n\n"
        f"👉 *New Pass Link:* http://127.0.0.1:5000/booking/{appointment_id}\n\n"
        f"📲 Aequlvion Clinic ke sath aapka slot secure hai. Koi bhi sawaal ke liye WhatsApp karen!"
    )
    send_whatsapp_notification(appt['patient_phone'], 'RESCHEDULE_CONFIRMATION', wa_msg, appointment_id=appointment_id)

    return jsonify({
        'success': True,
        'message': f'✅ Slot successfully rescheduled to {new_date}! Token #{new_token} assigned.',
        'new_token': new_token,
        'patient_phone': appt['patient_phone'],
        'patient_name': appt['patient_name'],
        'doctor_name': appt['doctor_name'],
        'new_date': new_date,
        'new_time': new_time,
        'whatsapp_msg': wa_msg,
        'redirect_url': f'/booking/{appointment_id}'
    })

# ----------------- WHATSAPP SIMULATOR & BOT API ----------------- #

@app.route('/api/whatsapp/messages')
def api_get_whatsapp_messages():
    phone = request.args.get('phone', '').strip()
    conn = get_db()
    cursor = conn.cursor()
    if phone:
        cursor.execute("SELECT * FROM whatsapp_messages WHERE phone = ? ORDER BY id ASC", (phone,))
    else:
        cursor.execute("SELECT * FROM whatsapp_messages ORDER BY id DESC LIMIT 50")
    messages = [dict(m) for m in cursor.fetchall()]
    conn.close()
    return jsonify({'messages': messages})

@app.route('/api/whatsapp/bot-reply', methods=['POST'])
def api_whatsapp_bot_reply():
    data = request.get_json() or {}
    phone = data.get('phone', '').strip()
    text = data.get('text', '').strip()

    if not phone or not text:
        return jsonify({'success': False, 'message': 'Phone and text required'}), 400

    send_whatsapp_notification(phone, 'BOT_QUERY', text, sender='PATIENT')

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, d.name as doctor_name, d.specialization
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE p.phone = ?
        ORDER BY a.id DESC LIMIT 1
    ''', (phone,))
    appt = cursor.fetchone()
    conn.close()

    text_lower = text.lower()
    bot_reply = ""

    if "reschedule" in text_lower or "date" in text_lower or "change" in text_lower:
        if appt:
            valid_dt = datetime.strptime(appt['valid_until'], '%Y-%m-%d').date()
            days_left = max(0, (valid_dt - date.today()).days)
            bot_reply = (
                f"🤖 *Aequlvion WhatsApp Bot*\n"
                f"Aapka current Token #{appt['token_number']} ({appt['doctor_name']}) ke liye hai.\n"
                f"Aapka 10% advance (₹{appt['advance_paid']:.0f}) *{appt['valid_until']}* tak valid hai ({days_left} days left).\n\n"
                f"Apna slot turant change karne ke liye niche link par click kijiye:\n"
                f"👉 http://127.0.0.1:5000/reschedule-portal?phone={phone}"
            )
        else:
            bot_reply = "Aapka koi active appointment nahi mila. Naya slot book karne ke liye visit karein: http://127.0.0.1:5000/book"
    elif "prescription" in text_lower or "rx" in text_lower or "dawa" in text_lower or "medicine" in text_lower:
        if appt:
            bot_reply = f"📋 Aapka prescription link: http://127.0.0.1:5000/prescription/{appt['id']}"
        else:
            bot_reply = "Koi prescription record nahi mila."
    elif "status" in text_lower or "token" in text_lower:
        if appt:
            bot_reply = (
                f"🎫 *Token Status:* #{appt['token_number']}\n"
                f"Doctor: {appt['doctor_name']}\n"
                f"Date: {appt['appointment_date']} ({appt['slot_time']})\n"
                f"Status: {appt['status']}\n"
                f"Pass: http://127.0.0.1:5000/booking/{appt['id']}"
            )
        else:
            bot_reply = "Aapka koi active appointment nahi mila."
    else:
        bot_reply = (
            f"👋 Namaste! Main Aequlvion Clinic ka Automated WhatsApp Assistant hoon.\n\n"
            f"Aap ye command likh sakte hain:\n"
            f"• *RESCHEDULE* - 7-day guarantee ke sath date badlein\n"
            f"• *STATUS* - Apne token aur queue ka live status janein\n"
            f"• *PRESCRIPTION* - Apna digital Rx PDF download karein\n"
            f"• *HELP* - Reception counter se baat karein"
        )

    send_whatsapp_notification(phone, 'BOT_REPLY', bot_reply, appointment_id=appt['id'] if appt else None, sender='BOT')

    return jsonify({'success': True, 'reply': bot_reply})

# ----------------- RECEPTION & BILLING DESK ----------------- #

@app.route('/reception')
@app.route('/reception/')
@login_required('receptionist', 'admin')
def reception_desk():
    check_expired_appointments()
    search_query = request.args.get('q', '').strip()
    selected_date = request.args.get('date', date.today().strftime('%Y-%m-%d'))

    conn = get_db()
    cursor = conn.cursor()

    if search_query:
        cursor.execute('''
            SELECT a.*, p.name as patient_name, p.phone as patient_phone, p.uhid,
                   d.name as doctor_name, d.specialization
            FROM appointments a
            JOIN patients p ON a.patient_id = p.id
            JOIN doctors d ON a.doctor_id = d.id
            WHERE p.phone LIKE ? OR p.name LIKE ? OR p.uhid LIKE ? OR CAST(a.token_number AS TEXT) = ?
            ORDER BY a.appointment_date DESC, a.token_number ASC
        ''', (f"%{search_query}%", f"%{search_query}%", f"%{search_query}%", search_query))
    else:
        cursor.execute('''
            SELECT a.*, p.name as patient_name, p.phone as patient_phone, p.uhid,
                   d.name as doctor_name, d.specialization
            FROM appointments a
            JOIN patients p ON a.patient_id = p.id
            JOIN doctors d ON a.doctor_id = d.id
            WHERE a.appointment_date = ?
            ORDER BY a.token_number ASC
        ''', (selected_date,))
    
    appointments = cursor.fetchall()

    cursor.execute("SELECT id, name, specialization FROM doctors WHERE status = 'active'")
    doctors = cursor.fetchall()
    conn.close()

    return render_template(
        'reception.html', 
        appointments=appointments, 
        selected_date=selected_date, 
        search_query=search_query,
        doctors=doctors,
        today_date=date.today().strftime('%Y-%m-%d')
    )

@app.route('/api/reception/checkin/<int:appointment_id>', methods=['POST'])
def api_reception_checkin(appointment_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE appointments SET status = 'ARRIVED' WHERE id = ?", (appointment_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Patient marked as Arrived and pushed to Live Waiting Room TV!'})

@app.route('/api/reception/collect-payment/<int:appointment_id>', methods=['POST'])
def api_collect_payment(appointment_id):
    data = request.form if request.form else request.get_json() or {}
    payment_mode = data.get('payment_mode', 'Cash')

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, d.name as doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (appointment_id,))
    appt = cursor.fetchone()
    if not appt:
        conn.close()
        return jsonify({'success': False, 'message': 'Appointment not found'}), 404

    inv_num = f"INV-{datetime.now().strftime('%Y%m%d')}-{random.randint(100, 999)}"
    cursor.execute('''
        INSERT INTO invoices (invoice_number, appointment_id, total_amount, advance_deducted, balance_paid, payment_mode)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (inv_num, appointment_id, appt['total_fee'], appt['advance_paid'], appt['balance_due'], payment_mode))
    invoice_id = cursor.lastrowid

    cursor.execute("UPDATE appointments SET payment_status = 'FULLY_PAID', balance_due = 0 WHERE id = ?", (appointment_id,))
    conn.commit()
    conn.close()

    wa_msg = (
        f"🧾 *AEQULVION CLINIC - PAYMENT RECEIPT*\n"
        f"Namaste *{appt['patient_name']}*, aapka remaining 90% balance receive ho gaya hai.\n\n"
        f"📄 *Invoice Number:* {inv_num}\n"
        f"💰 *Total Fee:* ₹{appt['total_fee']:.2f}\n"
        f"✅ *10% Advance Paid:* ₹{appt['advance_paid']:.2f}\n"
        f"💵 *Counter Balance Paid ({payment_mode}):* ₹{appt['balance_due']:.2f}\n"
        f"🎉 *Due Balance:* ₹0.00 (Fully Paid)\n\n"
        f"👉 *Download Tax Invoice:* http://127.0.0.1:5000/invoice/{appointment_id}"
    )
    send_whatsapp_notification(appt['patient_phone'], 'PAYMENT_RECEIPT', wa_msg, appointment_id=appointment_id)

    return jsonify({'success': True, 'invoice_id': invoice_id, 'invoice_number': inv_num})

@app.route('/api/reception/reschedule/<int:appointment_id>', methods=['POST'])
def api_reschedule(appointment_id):
    data = request.form if request.form else request.get_json() or {}
    new_date = data.get('new_date')
    new_time = data.get('new_time', '11:00 AM')

    if not new_date:
        return jsonify({'success': False, 'message': 'New date is required'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, d.name as doctor_name, d.specialization
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (appointment_id,))
    appt = cursor.fetchone()
    if not appt:
        conn.close()
        return jsonify({'success': False, 'message': 'Appointment not found'}), 404

    valid_until = datetime.strptime(appt['valid_until'], '%Y-%m-%d').date()
    new_dt = datetime.strptime(new_date, '%Y-%m-%d').date()
    if new_dt > valid_until:
        conn.close()
        return jsonify({'success': False, 'message': f'Date exceeds 7-day validity limit ({valid_until})'}), 400

    cursor.execute("SELECT COUNT(*) as count FROM appointments WHERE doctor_id = ? AND appointment_date = ?", (appt['doctor_id'], new_date))
    new_token = cursor.fetchone()['count'] + 1

    cursor.execute('''
        UPDATE appointments 
        SET appointment_date = ?, slot_time = ?, token_number = ?, status = 'CONFIRMED',
            reschedule_count = reschedule_count + 1
        WHERE id = ?
    ''', (new_date, new_time, new_token, appointment_id))
    conn.commit()
    conn.close()

    wa_msg = (
        f"🔄 *AEQULVION CLINIC - SLOT RESCHEDULED*\n"
        f"Namaste *{appt['patient_name']}*, aapka appointment Reception counter se reschedule kar diya gaya hai!\n\n"
        f"🎫 *New Token Number:* #{new_token:02d}\n"
        f"👨‍⚕️ *Doctor:* {appt['doctor_name']} ({appt['specialization']})\n"
        f"📅 *New Date & Slot:* {new_date} at {new_time}\n"
        f"💰 *Advance Carried Forward:* ₹{appt['advance_paid']:.2f} (Zero Extra Charge ✅)\n"
        f"💵 *Balance Due at Clinic:* ₹{appt['balance_due']:.2f}\n"
        f"👉 *New Pass Link:* http://127.0.0.1:5000/booking/{appointment_id}\n\n"
        f"📲 Koi sawaal? WhatsApp pe humse baat karein!"
    )
    send_whatsapp_notification(appt['patient_phone'], 'RESCHEDULE_CONFIRMATION', wa_msg, appointment_id=appointment_id)

    return jsonify({
        'success': True,
        'message': f'✅ Appointment rescheduled to {new_date} with Token #{new_token}',
        'patient_phone': appt['patient_phone'],
        'whatsapp_sent': True
    })

# ----------------- DOCTOR PORTAL & EMR ----------------- #

@app.route('/doctor')
@app.route('/doctor/')
@app.route('/doctor-desk')
@app.route('/doctor-desk/')
@login_required('doctor', 'admin')
def doctor_home():
    user = session.get('user')
    if user and user.get('doctor_id'):
        return redirect(url_for('doctor_desk', doctor_id=user['doctor_id']))
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM doctors WHERE status = 'active' ORDER BY id ASC")
    doctors = cursor.fetchall()
    conn.close()
    if doctors:
        return redirect(url_for('doctor_desk', doctor_id=doctors[0]['id']))
    return redirect(url_for('doctor_desk', doctor_id=1))

@app.route('/doctor/<int:doctor_id>')
@app.route('/doctor/<int:doctor_id>/')
@login_required('doctor', 'admin')
def doctor_desk(doctor_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,))
    doctor = cursor.fetchone()
    if not doctor:
        # Fallback to first active doctor instead of returning 404
        cursor.execute("SELECT * FROM doctors WHERE status = 'active' ORDER BY id ASC LIMIT 1")
        doctor = cursor.fetchone()

    if not doctor:
        conn.close()
        return redirect(url_for('home'))

    today_str = date.today().strftime('%Y-%m-%d')
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, p.uhid, p.age, p.gender, p.blood_group
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        WHERE a.doctor_id = ? AND a.appointment_date = ?
        ORDER BY 
            CASE a.status
                WHEN 'IN_CONSULTATION' THEN 1
                WHEN 'ARRIVED' THEN 2
                WHEN 'CONFIRMED' THEN 3
                WHEN 'COMPLETED' THEN 4
                ELSE 5
            END,
            a.token_number ASC
    ''', (doctor['id'], today_str))
    queue = cursor.fetchall()

    cursor.execute("SELECT * FROM doctors WHERE status = 'active' ORDER BY id ASC")
    all_doctors = cursor.fetchall()
    conn.close()

    return render_template('doctor_desk.html', doctor=doctor, queue=queue, all_doctors=all_doctors, today_str=today_str)

@app.route('/api/doctor/start-consultation/<int:appointment_id>', methods=['POST'])
def api_start_consultation(appointment_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE appointments SET status = 'IN_CONSULTATION' WHERE id = ?", (appointment_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Consultation started and announced on Waiting Room TV!'})

@app.route('/api/doctor/save-consultation/<int:appointment_id>', methods=['POST'])
def api_save_consultation(appointment_id):
    data = request.get_json() or {}
    bp = data.get('bp', '')
    pulse = data.get('pulse', '')
    weight = data.get('weight')
    temp = data.get('temp')
    symptoms = data.get('symptoms', '')
    diagnosis = data.get('diagnosis', '')
    notes = data.get('notes', '')
    tests = data.get('tests', '')
    follow_up = data.get('follow_up')
    medicines = data.get('medicines', [])

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        UPDATE appointments 
        SET bp = ?, pulse = ?, weight = ?, temperature = ?, symptoms = ?, diagnosis = ?, status = 'COMPLETED'
        WHERE id = ?
    ''', (bp, pulse, weight, temp, symptoms, diagnosis, appointment_id))

    cursor.execute('''
        INSERT INTO prescriptions (appointment_id, doctor_notes, tests_recommended, follow_up_date)
        VALUES (?, ?, ?, ?)
    ''', (appointment_id, notes, tests, follow_up))
    presc_id = cursor.lastrowid

    for med in medicines:
        if med.get('name'):
            cursor.execute('''
                INSERT INTO prescription_medicines (prescription_id, medicine_name, dosage, frequency, timing, duration_days)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (
                presc_id, 
                med.get('name'), 
                med.get('dosage', '1 Tab'), 
                med.get('frequency', '1-0-1'), 
                med.get('timing', 'After Food'), 
                int(med.get('duration', 5))
            ))

    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, d.name as doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (appointment_id,))
    appt = cursor.fetchone()

    conn.commit()
    conn.close()

    if appt:
        wa_msg = (
            f"📋 *AEQULVION CLINIC - DIGITAL PRESCRIPTION READY*\n"
            f"Namaste *{appt['patient_name']}*, {appt['doctor_name']} ke sath aapka consultation complete ho gaya hai.\n\n"
            f"🩺 *Diagnosis:* {diagnosis or 'General Health Checkup'}\n"
            f"💊 *Medicines Prescribed:* {len(medicines)} medicines\n"
            f"📥 *Download Prescription PDF:* http://127.0.0.1:5000/prescription/{appointment_id}\n"
            f"🧾 *Download Billing Receipt:* http://127.0.0.1:5000/invoice/{appointment_id}\n\n"
            f"Take care & get well soon! Team Aequlvion."
        )
        send_whatsapp_notification(appt['patient_phone'], 'PRESCRIPTION_READY', wa_msg, appointment_id=appointment_id)

    return jsonify({
        'success': True, 
        'message': 'Prescription saved & WhatsApp sent to patient!',
        'prescription_url': f'/prescription/{appointment_id}'
    })

# ----------------- PRINTABLE PRESCRIPTION & INVOICE ----------------- #

@app.route('/prescription/<int:appointment_id>')
def view_prescription(appointment_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, p.uhid, p.age, p.gender, p.blood_group, p.address,
               d.name as doctor_name, d.specialization, d.degree, d.opd_timings
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (appointment_id,))
    appt = cursor.fetchone()

    if not appt:
        conn.close()
        return "Prescription not found", 404

    cursor.execute("SELECT * FROM prescriptions WHERE appointment_id = ? ORDER BY id DESC LIMIT 1", (appointment_id,))
    prescription = cursor.fetchone()

    medicines = []
    if prescription:
        cursor.execute("SELECT * FROM prescription_medicines WHERE prescription_id = ?", (prescription['id'],))
        medicines = cursor.fetchall()

    conn.close()
    return render_template('prescription_print.html', appt=appt, prescription=prescription, medicines=medicines)

@app.route('/invoice/<int:appointment_id>')
def view_invoice(appointment_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT i.*, a.token_number, a.appointment_date, a.slot_time,
               p.name as patient_name, p.phone as patient_phone, p.uhid,
               d.name as doctor_name, d.specialization
        FROM invoices i
        JOIN appointments a ON i.appointment_id = a.id
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE i.appointment_id = ?
    ''', (appointment_id,))
    invoice = cursor.fetchone()
    conn.close()

    if not invoice:
        return "Invoice not found or not yet generated", 404

    return render_template('invoice_print.html', inv=invoice)

# ----------------- ADMIN DASHBOARD ----------------- #

@app.route('/admin')
@app.route('/admin/')
@login_required('admin')
def admin_panel():
    check_expired_appointments()
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM doctors ORDER BY id ASC")
    doctors = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) as total_appts FROM appointments")
    total_appts = cursor.fetchone()['total_appts']

    cursor.execute("SELECT SUM(advance_paid) as total_advance FROM appointments")
    total_advance = cursor.fetchone()['total_advance'] or 0.0

    cursor.execute("SELECT SUM(balance_paid) as total_counter FROM invoices")
    total_counter = cursor.fetchone()['total_counter'] or 0.0

    cursor.execute("SELECT COUNT(*) as expired_count FROM appointments WHERE status = 'EXPIRED'")
    expired_count = cursor.fetchone()['expired_count']

    conn.close()
    return render_template(
        'admin_doctors.html', 
        doctors=doctors,
        total_appts=total_appts,
        total_advance=total_advance,
        total_counter=total_counter,
        expired_count=expired_count
    )

@app.route('/api/admin/doctors', methods=['POST'])
def api_add_doctor():
    data = request.form
    name = data.get('name')
    degree = data.get('degree')
    specialization = data.get('specialization')
    experience_years = int(data.get('experience_years', 5))
    fee = float(data.get('consultation_fee', 500.0))
    opd_timings = data.get('opd_timings', '10:00 AM - 02:00 PM')
    available_days = data.get('available_days', 'Mon,Tue,Wed,Thu,Fri,Sat')
    room_number = data.get('room_number', 'Room 1')
    avatar_url = data.get('avatar_url', '')
    keywords = data.get('keywords', '')

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO doctors (name, degree, specialization, experience_years, consultation_fee, opd_timings, available_days, room_number, avatar_url, keywords)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (name, degree, specialization, experience_years, fee, opd_timings, available_days, room_number, avatar_url, keywords))
    conn.commit()
    conn.close()

    return redirect(url_for('admin_panel'))

@app.route('/admin/analytics')
@app.route('/admin/analytics/')
@login_required('admin')
def admin_analytics():
    return render_template('admin_analytics.html')

# ---- ANALYTICS API ----
@app.route('/api/analytics/revenue')
def api_revenue_analytics():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT DATE(paid_at) as day, SUM(total_amount) as total,
               SUM(CASE WHEN payment_mode='Cash' THEN balance_paid ELSE 0 END) as cash,
               SUM(CASE WHEN payment_mode='UPI' THEN balance_paid ELSE 0 END) as upi,
               SUM(CASE WHEN payment_mode='Card' THEN balance_paid ELSE 0 END) as card,
               COUNT(*) as count
        FROM invoices WHERE DATE(paid_at) >= DATE('now', '-30 days')
        GROUP BY DATE(paid_at) ORDER BY day ASC
    ''')
    daily = [dict(r) for r in cursor.fetchall()]
    cursor.execute('''
        SELECT d.name as doctor_name, d.specialization,
               COUNT(i.id) as total_consults, SUM(i.total_amount) as total_revenue,
               SUM(i.balance_paid) as counter_collected
        FROM invoices i JOIN appointments a ON i.appointment_id = a.id
        JOIN doctors d ON a.doctor_id = d.id
        GROUP BY d.id ORDER BY total_revenue DESC
    ''')
    by_doctor = [dict(r) for r in cursor.fetchall()]
    cursor.execute('''
        SELECT SUM(total_amount) as grand_total,
               SUM(CASE WHEN payment_mode='Cash' THEN balance_paid ELSE 0 END) as total_cash,
               SUM(CASE WHEN payment_mode='UPI' THEN balance_paid ELSE 0 END) as total_upi,
               SUM(CASE WHEN payment_mode='Card' THEN balance_paid ELSE 0 END) as total_card,
               COUNT(*) as total_invoices
        FROM invoices WHERE DATE(paid_at) >= DATE('now', '-30 days')
    ''')
    totals = dict(cursor.fetchone())
    cursor.execute('SELECT SUM(advance_paid) as total_advance, COUNT(*) as total_bookings FROM appointments')
    advance = dict(cursor.fetchone())
    cursor.execute("SELECT COUNT(*) as pending_count, SUM(balance_due) as pending_amount FROM appointments WHERE payment_status='ADVANCE_PAID' AND status NOT IN ('EXPIRED','CANCELLED')")
    pending = dict(cursor.fetchone())
    conn.close()
    return jsonify({'daily': daily, 'by_doctor': by_doctor, 'totals': totals, 'advance': advance, 'pending': pending})

@app.route('/api/analytics/patients')
def api_patient_analytics():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as total FROM patients")
    total_patients = cursor.fetchone()['total']
    today_str = date.today().strftime('%Y-%m-%d')
    cursor.execute("SELECT COUNT(*) as today FROM appointments WHERE appointment_date = ?", (today_str,))
    today_appointments = cursor.fetchone()['today']
    cursor.execute("SELECT COUNT(*) as arrived FROM appointments WHERE appointment_date = ? AND status IN ('ARRIVED','IN_CONSULTATION','COMPLETED')", (today_str,))
    today_arrived = cursor.fetchone()['arrived']
    cursor.execute("SELECT COUNT(*) as expired FROM appointments WHERE status='EXPIRED'")
    expired = cursor.fetchone()['expired']
    conn.close()
    return jsonify({'total_patients': total_patients, 'today_appointments': today_appointments, 'today_arrived': today_arrived, 'expired_bookings': expired})

# ---- PATIENT SEARCH API ----
@app.route('/api/patients/search')
def api_search_patients():
    q = request.args.get('q', '').strip()
    if not q or len(q) < 2:
        return jsonify({'patients': []})
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT p.*, (SELECT COUNT(*) FROM appointments a WHERE a.patient_id = p.id) as total_visits
        FROM patients p WHERE p.name LIKE ? OR p.phone LIKE ? OR p.uhid LIKE ?
        ORDER BY p.id DESC LIMIT 10
    ''', (f'%{q}%', f'%{q}%', f'%{q}%'))
    patients = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return jsonify({'patients': patients})

# ---- WHATSAPP REMINDER SCHEDULER ----
@app.route('/api/whatsapp/schedule-reminder', methods=['POST'])
def api_schedule_wa_reminder():
    data = request.get_json() or {}
    appointment_id = data.get('appointment_id')
    reminder_type = data.get('type', '2HR')
    if not appointment_id:
        return jsonify({'success': False}), 400
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone, d.name as doctor_name, d.specialization
        FROM appointments a JOIN patients p ON a.patient_id=p.id JOIN doctors d ON a.doctor_id=d.id
        WHERE a.id=?
    ''', (appointment_id,))
    appt = cursor.fetchone()
    if not appt:
        conn.close()
        return jsonify({'success': False}), 404
    if reminder_type == '2HR':
        msg = (f"⏰ *AEQULVION CLINIC - 2 GHANTE BAAD APPOINTMENT*\n"
               f"Namaste *{appt['patient_name']}*! Aapka OPD slot aaj *{appt['slot_time']}* ko hai.\n"
               f"Doctor: {appt['doctor_name']} | Token: #{appt['token_number']}\n"
               f"Samay par pahunche, dhanyavaad! 🏥")
    else:
        msg = (f"💊 *AEQULVION CLINIC - FOLLOW-UP REMINDER*\n"
               f"Namaste *{appt['patient_name']}*! Aapke consultation ko 5 din ho gaye.\n"
               f"Agar koi takleef ho ya medicines khatam ho rahi hon, please follow-up book karein:\n"
               f"👉 http://127.0.0.1:5000/book?symptom=follow+up")
    send_whatsapp_notification(appt['phone'], f'REMINDER_{reminder_type}', msg, appointment_id=appointment_id)
    conn.close()
    return jsonify({'success': True, 'message': 'Reminder scheduled! Real WA needs Twilio/Meta API key.'})

# ---- ADMIN: Manage Staff Users ----
@app.route('/admin/users')
@login_required('admin')
def admin_users():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT u.*, d.name as doctor_name FROM users u LEFT JOIN doctors d ON u.doctor_id=d.id ORDER BY u.id")
    users = cursor.fetchall()
    cursor.execute("SELECT * FROM doctors WHERE status='active'")
    doctors = cursor.fetchall()
    conn.close()
    return render_template('admin_users.html', users=users, doctors=doctors)

@app.route('/api/admin/users', methods=['POST'])
@login_required('admin')
def api_add_user():
    data = request.form
    username = data.get('username', '').strip()
    password = data.get('password', '').strip()
    role = data.get('role', 'receptionist')
    doctor_id = data.get('doctor_id') or None
    name = data.get('name', '').strip()
    if not username or not password or not name:
        return redirect(url_for('admin_users'))
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO users (username,password,role,doctor_id,name) VALUES (?,?,?,?,?)",
                       (username, password, role, doctor_id, name))
        conn.commit()
    except Exception:
        pass
    conn.close()
    return redirect(url_for('admin_users'))

@app.route('/api/admin/users/delete/<int:user_id>', methods=['POST'])
@login_required('admin')
def api_delete_user(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('admin_users'))

# ---- APPOINTMENT CANCELLATION & NOTIFICATION ----
@app.route('/api/appointment/cancel/<int:appointment_id>', methods=['POST'])
def api_cancel_appointment(appointment_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.*, p.name as patient_name, p.phone as patient_phone, d.name as doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.id = ?
    ''', (appointment_id,))
    appt = cursor.fetchone()
    if not appt:
        conn.close()
        return jsonify({'success': False, 'message': 'Appointment not found'}), 404

    cursor.execute("UPDATE appointments SET status = 'CANCELLED' WHERE id = ?", (appointment_id,))
    conn.commit()

    wa_msg = (
        f"❌ *AEQULVION CLINIC - APPOINTMENT CANCELLED*\n"
        f"Namaste *{appt['patient_name']}*, aapka Token #{appt['token_number']} ({appt['doctor_name']}) cancel kar diya gaya hai.\n\n"
        f"🛡️ *7-Day Slot Protection:* Aapka advance ₹{appt['advance_paid']:.2f} *{appt['valid_until']}* tak valid hai.\n"
        f"Aap kisi bhi din naya slot book/reschedule kar sakte hain bina kisi extra charge ke:\n"
        f"👉 http://127.0.0.1:5000/reschedule-portal?phone={appt['patient_phone']}"
    )
    send_whatsapp_notification(appt['patient_phone'], 'APPOINTMENT_CANCELLED', wa_msg, appointment_id=appointment_id)
    conn.close()
    return jsonify({'success': True, 'message': 'Appointment cancelled and WhatsApp notification sent.'})

# ---- AUTOMATED BACKGROUND REMINDER RUNNER ----
@app.route('/api/whatsapp/auto-reminders', methods=['GET', 'POST'])
def api_auto_whatsapp_reminders():
    today_str = date.today().strftime('%Y-%m-%d')
    five_days_ago_str = (date.today() - timedelta(days=5)).strftime('%Y-%m-%d')
    
    conn = get_db()
    cursor = conn.cursor()

    # 1. Today's appointments for 2HR reminder
    cursor.execute('''
        SELECT a.id, a.slot_time, a.token_number, p.name as patient_name, p.phone, d.name as doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.appointment_date = ? AND a.status IN ('CONFIRMED')
    ''', (today_str,))
    today_appts = cursor.fetchall()
    reminders_2hr_sent = 0
    for appt in today_appts:
        msg = (
            f"⏰ *AEQULVION CLINIC - 2-HOUR APPOINTMENT REMINDER*\n"
            f"Namaste *{appt['patient_name']}*, aapka OPD consultation slot aaj *{appt['slot_time']}* ko hai.\n\n"
            f"👨‍⚕️ *Doctor:* {appt['doctor_name']}\n"
            f"🎫 *Token Number:* #{appt['token_number']:02d}\n"
            f"📍 *Clinic Address:* 14/2 Health Avenue, Lucknow, UP\n"
            f"Kripya 15 minute pehle reception counter par report karein."
        )
        send_whatsapp_notification(appt['phone'], 'REMINDER_2HR', msg, appointment_id=appt['id'])
        reminders_2hr_sent += 1

    # 2. 5-days past completed consultations for Follow-up reminder
    cursor.execute('''
        SELECT a.id, p.name as patient_name, p.phone, d.name as doctor_name
        FROM appointments a
        JOIN patients p ON a.patient_id = p.id
        JOIN doctors d ON a.doctor_id = d.id
        WHERE a.appointment_date = ? AND a.status = 'COMPLETED'
    ''', (five_days_ago_str,))
    past_appts = cursor.fetchall()
    followups_sent = 0
    for appt in past_appts:
        msg = (
            f"💊 *AEQULVION CLINIC - 5-DAY HEALTH FOLLOW-UP*\n"
            f"Namaste *{appt['patient_name']}*, ummeed hai aapki tabiyat ab behtar hogi.\n\n"
            f"Agar medicines review karni ho ya Dr. {appt['doctor_name']} se follow-up consultation lena ho, toh online slot book karein:\n"
            f"👉 http://127.0.0.1:5000/book\n\n"
            f"Swasth rahein, khush rahein! Team Aequlvion."
        )
        send_whatsapp_notification(appt['phone'], 'REMINDER_5DAY_FOLLOWUP', msg, appointment_id=appt['id'])
        followups_sent += 1

    conn.close()
    return jsonify({
        'success': True,
        'reminders_2hr_dispatched': reminders_2hr_sent,
        'followups_dispatched': followups_sent,
        'timestamp': datetime.now().isoformat()
    })

# ---- DOCTOR: Mark complete ----
@app.route('/api/doctor/complete/<int:appointment_id>', methods=['POST'])
@login_required('doctor', 'admin')
def api_complete_consultation(appointment_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE appointments SET status='COMPLETED' WHERE id=?", (appointment_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

if __name__ == '__main__':
    init_db()
    print("Starting Aequlvion Clinic Management System on http://0.0.0.0:5000 (Accessible from Phone & PC) ...")
    app.run(debug=True, host='0.0.0.0', port=5000)
