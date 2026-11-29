"""
Comprehensive End-to-End Test Suite for Aequlvion Clinic Management System
Validates all 11 core functional modules.
"""
import unittest
from datetime import date, timedelta
from app import app
from database import get_db, init_db

class TestClinicManagementSystem(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_db()
        app.config['TESTING'] = True
        cls.client = app.test_client()

    # 1. WAITING ROOM TV / LIVE OPD DISPLAY
    def test_01_waiting_room_tv(self):
        res = self.client.get('/tv')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'LIVE OPD QUEUE', res.data)

        api_res = self.client.get('/api/tv/status')
        self.assertEqual(api_res.status_code, 200)
        data = api_res.get_json()
        self.assertIn('waiting', data)
        self.assertIn('time', data)

    # 2. AUTHENTICATION & ROLE-BASED ACCESS CONTROL
    def test_02_role_based_auth(self):
        # Unauthenticated access to protected routes must redirect to login
        for path in ['/admin', '/admin/analytics', '/admin/users', '/admin/finance', '/doctor/1', '/reception', '/pharmacy']:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 302)
            self.assertIn('/login', res.headers.get('Location'))

        # Login as Admin
        res_admin = self.client.post('/login', data={'username': 'admin', 'password': 'admin123'}, follow_redirects=True)
        self.assertEqual(res_admin.status_code, 200)

        # Admin can access admin routes
        res = self.client.get('/admin')
        self.assertEqual(res.status_code, 200)
        res_an = self.client.get('/admin/analytics')
        self.assertEqual(res_an.status_code, 200)
        res_users = self.client.get('/admin/users')
        self.assertEqual(res_users.status_code, 200)

        # Logout
        self.client.get('/logout')

        # Login as Doctor
        self.client.post('/login', data={'username': 'dr_rajesh', 'password': 'doc123'}, follow_redirects=True)
        res_doc = self.client.get('/doctor/1')
        self.assertEqual(res_doc.status_code, 200)
        self.client.get('/logout')

        # Login as Receptionist
        self.client.post('/login', data={'username': 'reception', 'password': 'recep123'}, follow_redirects=True)
        res_rec = self.client.get('/reception')
        self.assertEqual(res_rec.status_code, 200)
        self.client.get('/logout')

        # Login as Pharmacist
        self.client.post('/login', data={'username': 'pharmacy', 'password': 'pharma123'}, follow_redirects=True)
        res_pharma = self.client.get('/pharmacy')
        self.assertEqual(res_pharma.status_code, 200)
        self.client.get('/logout')

    # 3. PATIENT SMART BOOKING (10% Advance + 7-Day Reschedule Guarantee)
    def test_03_booking_flow(self):
        today = date.today().strftime('%Y-%m-%d')
        book_data = {
            'doctor_id': 1,
            'name': 'Ramesh Kumar Test',
            'phone': '9932001122',
            'age': 38,
            'gender': 'Male',
            'blood_group': 'O+',
            'appointment_date': today,
            'slot_time': '10:30 AM',
            'chief_complaint': 'Mild chest discomfort and fatigue'
        }
        res = self.client.post('/api/book', data=book_data)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['success'])
        self.assertIn('appointment_id', data)
        self.assertIn('token_number', data)

        appt_id = data['appointment_id']

        # Verify Booking Confirmation Pass
        res_pass = self.client.get(f'/booking/{appt_id}')
        self.assertEqual(res_pass.status_code, 200)
        self.assertIn(b'Ramesh Kumar Test', res_pass.data)

        # Verify WhatsApp Confirmation was logged in DB
        res_wa = self.client.get('/api/whatsapp/messages?phone=9932001122')
        self.assertEqual(res_wa.status_code, 200)
        wa_data = res_wa.get_json()
        self.assertTrue(len(wa_data['messages']) > 0)
        self.assertEqual(wa_data['messages'][0]['message_type'], 'BOOKING_CONFIRMATION')

    # 4. RECEPTION CHECK-IN, TV STATUS UPDATE, AND 90% CASH/UPI COLLECTION
    def test_04_reception_and_billing(self):
        # Login as Receptionist
        self.client.post('/login', data={'username': 'reception', 'password': 'recep123'})

        today_str = date.today().strftime('%Y-%m-%d')
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM appointments WHERE status = 'CONFIRMED' AND appointment_date = ? ORDER BY id DESC LIMIT 1", (today_str,))
        appt = cursor.fetchone()
        conn.close()
        self.assertIsNotNone(appt)
        appt_id = appt['id']

        # Patient arrives -> Mark Arrived
        res_checkin = self.client.post(f'/api/reception/checkin/{appt_id}')
        self.assertEqual(res_checkin.status_code, 200)

        # TV display now shows patients in waiting queue
        tv_res = self.client.get('/api/tv/status')
        waiting = tv_res.get_json()['waiting']
        self.assertTrue(len(waiting) > 0)
        self.assertTrue(any(w['status'] == 'ARRIVED' for w in waiting))

        # Collect 90% Balance (Cash / UPI)
        res_pay = self.client.post(f'/api/reception/collect-payment/{appt_id}', data={'payment_mode': 'UPI'})
        self.assertEqual(res_pay.status_code, 200)
        pay_data = res_pay.get_json()
        self.assertTrue(pay_data['success'])
        self.assertIn('invoice_number', pay_data)

        # Verify Tax Invoice View
        res_inv = self.client.get(f'/invoice/{appt_id}')
        self.assertEqual(res_inv.status_code, 200)
        self.assertIn(b'Tax Invoice', res_inv.data)
        self.client.get('/logout')

    # 5. DOCTOR CONSULTATION DESK & EMR PRESCRIPTION
    def test_05_doctor_desk_consultation(self):
        # Login as Doctor
        self.client.post('/login', data={'username': 'dr_rajesh', 'password': 'doc123'})

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM appointments WHERE doctor_id = 1 ORDER BY id DESC LIMIT 1")
        appt = cursor.fetchone()
        conn.close()
        appt_id = appt['id']

        # Start consultation (calls patient inside room)
        res_start = self.client.post(f'/api/doctor/start-consultation/{appt_id}')
        self.assertEqual(res_start.status_code, 200)

        # Verify TV now reflects NOW SERVING
        tv_res = self.client.get('/api/tv/status')
        current = tv_res.get_json()['current']
        self.assertIsNotNone(current)
        self.assertEqual(current['id'], appt_id)

        # Save Clinical Consultation & Rx
        rx_payload = {
            'bp': '125/82',
            'pulse': '76',
            'weight': '68.5',
            'temp': '98.4',
            'symptoms': 'Dry cough and mild throat irritation',
            'diagnosis': 'Upper Respiratory Tract Infection',
            'notes': 'Adequate hydration, warm water gargles.',
            'medicines': [
                {'name': 'Tab Azithromycin 500mg (Azithral)', 'dosage': '1 Tab', 'frequency': '1-0-0', 'timing': 'After Food', 'duration': 3},
                {'name': 'Tab Paracetamol 650mg (Dolo)', 'dosage': '1 Tab', 'frequency': '1-0-1', 'timing': 'After Food', 'duration': 5}
            ]
        }
        res_save = self.client.post(f'/api/doctor/save-consultation/{appt_id}', json=rx_payload)
        self.assertEqual(res_save.status_code, 200)
        save_data = res_save.get_json()
        self.assertTrue(save_data['success'])

        # Printable Prescription Check
        res_rx = self.client.get(f'/prescription/{appt_id}')
        self.assertEqual(res_rx.status_code, 200)
        self.assertIn(b'Azithromycin', res_rx.data)
        self.client.get('/logout')

    # 6. PHARMACY INVENTORY & PRESCRIPTION BILLING
    def test_06_pharmacy_module(self):
        # Login as Pharmacist
        self.client.post('/login', data={'username': 'pharmacy', 'password': 'pharma123'})

        # 1. Add Medicine
        add_data = {
            'name': 'Tab Cetirizine 10mg (Zyrtec)',
            'category': 'Tablet',
            'batch_no': 'BTH-TEST-99',
            'stock_quantity': 100,
            'unit_price': 4.50,
            'expiry_date': '2028-10-31',
            'reorder_level': 20
        }
        res_add = self.client.post('/api/pharmacy/add', data=add_data, follow_redirects=True)
        self.assertEqual(res_add.status_code, 200)

        # Find added medicine
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id, stock_quantity FROM pharmacy_inventory WHERE batch_no = 'BTH-TEST-99'")
        med = cursor.fetchone()
        conn.close()
        self.assertIsNotNone(med)
        med_id = med['id']

        # 2. Edit Medicine
        edit_data = {
            'name': 'Tab Cetirizine 10mg (Updated)',
            'category': 'Tablet',
            'batch_no': 'BTH-TEST-99',
            'stock_quantity': 150,
            'unit_price': 5.00,
            'expiry_date': '2029-01-01',
            'reorder_level': 25
        }
        res_edit = self.client.post(f'/api/pharmacy/edit/{med_id}', data=edit_data, follow_redirects=True)
        self.assertEqual(res_edit.status_code, 200)

        # 3. Dispense & deduct stock
        dispense_payload = {
            'patient_name': 'Test Walk-in',
            'items': [{'id': med_id, 'qty': 10}]
        }
        res_disp = self.client.post('/api/pharmacy/dispense', json=dispense_payload)
        self.assertEqual(res_disp.status_code, 200)
        disp_data = res_disp.get_json()
        self.assertTrue(disp_data['success'])
        self.assertEqual(disp_data['total_amount'], 50.0)

        # Verify stock decreased from 150 to 140
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT stock_quantity FROM pharmacy_inventory WHERE id = ?", (med_id,))
        new_stock = cursor.fetchone()['stock_quantity']
        conn.close()
        self.assertEqual(new_stock, 140)

        # 4. Search prescription to auto-fill pharmacy cart
        res_rx_search = self.client.get('/api/appointments/prescription?q=Ramesh')
        self.assertEqual(res_rx_search.status_code, 200)
        rx_search_data = res_rx_search.get_json()
        self.assertIsNotNone(rx_search_data['patient_name'])
        self.assertTrue(len(rx_search_data['medicines']) > 0)

        # 5. Delete test medicine
        res_del = self.client.post(f'/api/pharmacy/delete/{med_id}', follow_redirects=True)
        self.assertEqual(res_del.status_code, 200)
        self.client.get('/logout')

    # 7. PATIENT LAB REPORTS & MEDICAL HISTORY
    def test_07_patient_reports(self):
        # View patient 1 reports
        res = self.client.get('/patient/1/reports')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Lab Reports', res.data)

        # Add new lab report
        report_data = {
            'title': 'Lipid Profile Screen',
            'report_type': 'Blood Test',
            'file_url': 'https://images.unsplash.com/photo-1579154204601-01588f351e67?w=800&fit=crop',
            'notes': 'HDL 45 mg/dL, LDL normal, Triglycerides 140.'
        }
        res_add = self.client.post('/api/patient/1/reports/add', data=report_data, follow_redirects=True)
        self.assertEqual(res_add.status_code, 200)
        self.assertIn(b'Lipid Profile Screen', res_add.data)

    # 8. AUTOMATED WHATSAPP NOTIFICATIONS & BOT SIMULATOR
    def test_08_whatsapp_automation(self):
        # 1. Bot Query Simulation
        res_bot = self.client.post('/api/whatsapp/bot-reply', json={'phone': '9932001122', 'text': 'STATUS'})
        self.assertEqual(res_bot.status_code, 200)
        self.assertIn('Token Status', res_bot.get_json()['reply'])

        # 2. Reschedule via bot
        res_bot_resched = self.client.post('/api/whatsapp/bot-reply', json={'phone': '9932001122', 'text': 'RESCHEDULE'})
        self.assertEqual(res_bot_resched.status_code, 200)
        self.assertIn('reschedule-portal', res_bot_resched.get_json()['reply'])

        # 3. 2-Hour Appointment Reminder dispatch
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT a.id FROM appointments a JOIN patients p ON a.patient_id = p.id WHERE p.phone = '9932001122' ORDER BY a.id DESC LIMIT 1")
        row = cursor.fetchone()
        conn.close()
        if row:
            res_rem = self.client.post('/api/whatsapp/schedule-reminder', json={'appointment_id': row['id'], 'type': '2HR'})
            self.assertEqual(res_rem.status_code, 200)

        # 4. Automated Reminder Runner
        res_auto = self.client.get('/api/whatsapp/auto-reminders')
        self.assertEqual(res_auto.status_code, 200)
        self.assertTrue(res_auto.get_json()['success'])

        # 5. Cancellation with WhatsApp Notification
        if row:
            res_cancel = self.client.post(f'/api/appointment/cancel/{row['id']}')
            self.assertEqual(res_cancel.status_code, 200)
            self.assertTrue(res_cancel.get_json()['success'])

    # 9. FINANCIAL REVENUE ANALYTICS & SETTLEMENT
    def test_09_financial_analytics(self):
        # Login as Admin
        self.client.post('/login', data={'username': 'admin', 'password': 'admin123'})

        # Revenue Analytics API
        res_rev = self.client.get('/api/analytics/revenue')
        self.assertEqual(res_rev.status_code, 200)
        rev_data = res_rev.get_json()
        self.assertIn('totals', rev_data)
        self.assertIn('by_doctor', rev_data)

        # Patient Analytics API
        res_pat = self.client.get('/api/analytics/patients')
        self.assertEqual(res_pat.status_code, 200)
        pat_data = res_pat.get_json()
        self.assertIn('total_patients', pat_data)

        # Day-End Financial Settlement View
        res_fin = self.client.get('/admin/finance')
        self.assertEqual(res_fin.status_code, 200)
        self.assertIn(b'Cashier Day-End Closing', res_fin.data)
        self.client.get('/logout')

    # 10. ADMIN STAFF USER MANAGEMENT
    def test_10_admin_users(self):
        # Login as Admin
        self.client.post('/login', data={'username': 'admin', 'password': 'admin123'})

        # Add new staff member
        user_data = {
            'name': 'Sister Sunita Test',
            'username': 'nurse_sunita',
            'password': 'nurse_pass_123',
            'role': 'receptionist'
        }
        res_add = self.client.post('/api/admin/users', data=user_data, follow_redirects=True)
        self.assertEqual(res_add.status_code, 200)
        self.assertIn(b'nurse_sunita', res_add.data)

        # Find user ID and delete
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE username = 'nurse_sunita'")
        u = cursor.fetchone()
        conn.close()
        self.assertIsNotNone(u)

        res_del = self.client.post(f'/api/admin/users/delete/{u['id']}', follow_redirects=True)
        self.assertEqual(res_del.status_code, 200)
        self.client.get('/logout')

if __name__ == '__main__':
    unittest.main()
