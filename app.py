from flask import Flask, render_template, request, redirect, url_for, session, jsonify, make_response
import sqlite3, hashlib
from datetime import datetime, date

app = Flask(__name__)
app.secret_key = 'safelife_2024_secret'
DB = 'safelife.db'

# ════════════════════════════════════════════
#  DATABASE
# ════════════════════════════════════════════
def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                streak INTEGER DEFAULT 0,
                last_login TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS health_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                age INTEGER, height REAL, weight REAL,
                sleep REAL, water REAL, steps INTEGER, stress TEXT,
                bmi REAL, score INTEGER, risk TEXT, health_age INTEGER,
                meal_plan TEXT, created_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS symptoms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                symptoms TEXT, diagnosis TEXT, severity TEXT, created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS medicines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT, dosage TEXT, time TEXT, created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS daily_tracker (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                water_cups INTEGER DEFAULT 0,
                steps_log INTEGER DEFAULT 0,
                log_date TEXT,
                UNIQUE(user_id, log_date)
            );
        ''')

# ════════════════════════════════════════════
#  HEALTH ENGINE
# ════════════════════════════════════════════
def calculate_health(age, height, weight, sleep, water, steps, stress):
    bmi = round(weight / ((height / 100) ** 2), 1)
    score = 100
    if bmi < 18.5:             score -= 20
    elif 18.5 <= bmi <= 24.9:  score -= 0
    elif 25 <= bmi <= 29.9:    score -= 10
    else:                      score -= 25
    if sleep >= 7:             score -= 0
    elif 6 <= sleep < 7:       score -= 10
    elif 5 <= sleep < 6:       score -= 20
    else:                      score -= 30
    if water >= 2.5:           score -= 0
    elif 2 <= water < 2.5:     score -= 5
    elif 1.5 <= water < 2:     score -= 15
    else:                      score -= 25
    if steps >= 10000:         score -= 0
    elif 7000 <= steps < 10000: score -= 5
    elif 5000 <= steps < 7000:  score -= 12
    else:                      score -= 20
    if stress == 'Low':        score -= 0
    elif stress == 'Medium':   score -= 10
    else:                      score -= 20
    if age > 60:               score -= 5
    score = max(0, min(100, score))
    if score >= 90:    health_age = age - 5
    elif score >= 75:  health_age = age - 2
    elif score >= 60:  health_age = age
    elif score >= 45:  health_age = age + 3
    else:              health_age = age + 7
    health_age = max(1, health_age)
    if score >= 75:    risk = 'Low'
    elif score >= 50:  risk = 'Medium'
    else:              risk = 'High'
    alerts = []
    if sleep < 7:        alerts.append('Low sleep – aim for 7–9 hours nightly.')
    if water < 2:        alerts.append('Low water intake – drink at least 2L daily.')
    if steps < 5000:     alerts.append('Low activity – target 10,000 steps/day.')
    if stress == 'High': alerts.append('High stress detected – try meditation.')
    if bmi >= 30:        alerts.append('High BMI – consult a nutritionist.')
    if bmi < 18.5:       alerts.append('Underweight – increase calorie intake.')
    suggestions = []
    if sleep < 7:       suggestions.append('Set a fixed sleep schedule. Avoid screens 1hr before bed.')
    if water < 2.5:     suggestions.append('Carry a 1L bottle. Set hourly reminders to drink water.')
    if steps < 7000:    suggestions.append('Walk 10 min every hour. Take stairs instead of lift.')
    if stress != 'Low': suggestions.append('Practice 10 min deep breathing every morning.')
    if 18.5 <= bmi <= 24.9: suggestions.append('Excellent BMI! Maintain your current lifestyle.')
    if bmi >= 25:      meal_plan = 'weightloss'
    elif bmi < 18.5:   meal_plan = 'weightgain'
    elif score >= 75:  meal_plan = 'maintenance'
    else:              meal_plan = 'balanced'
    return bmi, score, risk, health_age, alerts, suggestions, meal_plan

# ════════════════════════════════════════════
#  SYMPTOM ENGINE
# ════════════════════════════════════════════
SYMPTOM_DB = {
    frozenset(['fever','cough','fatigue']):               ('Common Cold / Flu',        'Rest, fluids, paracetamol. See doctor if fever persists > 3 days.','medium'),
    frozenset(['fever','headache','body pain']):          ('Viral Infection',           'Rest and hydration. Consult doctor if severe.','medium'),
    frozenset(['chest pain','shortness of breath']):      ('Possible Cardiac Issue',    '🚨 SEEK EMERGENCY CARE IMMEDIATELY. Call 108.','critical'),
    frozenset(['headache','nausea','dizziness']):         ('Migraine / Low BP',         'Rest in dark room. Stay hydrated. See a doctor.','low'),
    frozenset(['stomach pain','nausea','vomiting']):      ('Gastritis / Food Poisoning','Light diet, ORS fluids. Doctor if prolonged.','medium'),
    frozenset(['joint pain','swelling']):                 ('Possible Arthritis',        'Anti-inflammatory, physiotherapy. See orthopedic.','medium'),
    frozenset(['frequent urination','fatigue','thirst']): ('Possible Diabetes',         'Check blood sugar immediately. See endocrinologist.','high'),
    frozenset(['blurred vision','headache']):             ('Eye Strain / Hypertension', 'Eye checkup needed. Monitor blood pressure.','medium'),
    frozenset(['fatigue','pale skin','dizziness']):       ('Possible Anemia',           'Iron-rich diet. Blood test recommended.','medium'),
    frozenset(['back pain','stiffness']):                 ('Muscle Strain / Disc Issue','Rest, hot compress. Orthopedic if persists.','low'),
    frozenset(['skin rash','itching']):                   ('Allergic Reaction',         'Antihistamine. See dermatologist if spreading.','low'),
    frozenset(['cough','chest pain','shortness of breath']): ('Respiratory Issue',      'See pulmonologist. Avoid dust/smoke.','high'),
}

def check_symptoms(selected):
    selected_set = frozenset(s.lower() for s in selected)
    best_match, best_score = None, 0
    for sset, result in SYMPTOM_DB.items():
        overlap = len(sset & selected_set)
        if overlap > best_score:
            best_score = overlap
            best_match = result
    if best_match and best_score >= 1:
        return best_match
    return ('General Discomfort', 'Monitor symptoms. See a physician if it persists.', 'low')

# ════════════════════════════════════════════
#  AI CHAT ENGINE
# ════════════════════════════════════════════
CHAT = {
    'bmi':            '📊 BMI = weight(kg) / height(m)². Normal: 18.5–24.9. Above 25 = overweight. Above 30 = obese.',
    'sleep':          '😴 Adults need 7–9 hours. Poor sleep raises cortisol, weakens immunity, and causes weight gain.',
    'water':          '💧 Drink 2–2.5 litres daily. Dehydration causes fatigue, headaches, and kidney stones.',
    'stress':         '🧘 Chronic stress damages heart, brain, immunity. Try 10 min meditation daily.',
    'steps':          '🚶 10,000 steps/day reduces heart disease risk by 30% and boosts mood naturally.',
    'diet':           '🥗 Eat 50% vegetables, 25% whole grains, 25% protein. Avoid processed sugar and fried food.',
    'heart':          '❤️ For heart: omega-3 foods, 150 min exercise/week, no smoking, manage blood pressure.',
    'diabetes':       '🩸 Manage with low-GI foods, regular exercise, blood glucose monitoring.',
    'blood pressure': '🩺 Normal = 120/80 mmHg. Reduce salt, exercise daily, avoid alcohol.',
    'vitamin':        '💊 Vitamin D from sunlight, B12 for energy, Iron for blood, C for immunity.',
    'exercise':       '🏋️ 150 min moderate + 2 days strength training per week = optimal health.',
    'protein':        '🥚 Need 0.8g per kg body weight. Sources: eggs, chicken, lentils, paneer, tofu.',
    'mental':         '🧠 Mental health = physical health. Talk to someone, sleep well, exercise daily.',
    'weight':         '⚖️ Safe loss = 0.5–1 kg/week via calorie deficit. Crash diets cause muscle loss.',
    'fever':          '🌡️ Normal = 36.1–37.2°C. Fever above 38°C = infection. Rest, fluids, see doctor.',
    'immunity':       '🛡️ Boost with Vitamin C, zinc, quality sleep, exercise, stress management.',
    'cholesterol':    '🫀 LDL under 100mg/dL. Reduce with oats, nuts, fish, olive oil. Avoid trans fats.',
    'calcium':        '🦴 Need 1000mg/day. Sources: milk, yogurt, cheese, sesame seeds, kale.',
    'default':        '🤖 Ask me about: BMI, sleep, water, stress, heart, diabetes, diet, exercise, vitamins, and more!'
}

@app.route('/chat', methods=['POST'])
def chat():
    msg = request.json.get('message', '').lower()
    for key, resp in CHAT.items():
        if key in msg:
            return jsonify({'reply': resp})
    return jsonify({'reply': CHAT['default']})

# ════════════════════════════════════════════
#  STREAK SYSTEM
# ════════════════════════════════════════════
def update_streak(user_id):
    today = date.today().isoformat()
    with get_db() as db:
        user = db.execute('SELECT streak, last_login FROM users WHERE id=?', (user_id,)).fetchone()
        streak = user['streak'] or 0
        last = user['last_login']
        if last != today:
            from datetime import timedelta
            yesterday = (date.today() - timedelta(days=1)).isoformat()
            streak = streak + 1 if last == yesterday else 1
            db.execute('UPDATE users SET streak=?, last_login=? WHERE id=?', (streak, today, user_id))
    return streak

# ════════════════════════════════════════════
#  AUTH
# ════════════════════════════════════════════
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name  = request.form['name'].strip()
        email = request.form['email'].strip().lower()
        pwd   = hashlib.sha256(request.form['password'].encode()).hexdigest()
        try:
            with get_db() as db:
                db.execute('INSERT INTO users (name,email,password,streak,last_login,created_at) VALUES (?,?,?,0,?,?)',
                           (name, email, pwd, date.today().isoformat(), datetime.now().strftime('%Y-%m-%d')))
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            return render_template('register.html', error='Email already registered.')
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        pwd   = hashlib.sha256(request.form['password'].encode()).hexdigest()
        with get_db() as db:
            user = db.execute('SELECT * FROM users WHERE email=? AND password=?', (email, pwd)).fetchone()
        if user:
            session['user_id']   = user['id']
            session['user_name'] = user['name']
            session['streak']    = update_streak(user['id'])
            return redirect(url_for('dashboard'))
        return render_template('login.html', error='Invalid email or password.')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ════════════════════════════════════════════
#  DASHBOARD
# ════════════════════════════════════════════
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session: return redirect(url_for('login'))
    with get_db() as db:
        latest  = db.execute('SELECT * FROM health_data WHERE user_id=? ORDER BY id DESC LIMIT 1', (session['user_id'],)).fetchone()
        history = db.execute('SELECT score, bmi, created_at FROM health_data WHERE user_id=? ORDER BY id ASC LIMIT 10', (session['user_id'],)).fetchall()
        meds    = db.execute('SELECT * FROM medicines WHERE user_id=? ORDER BY time LIMIT 4', (session['user_id'],)).fetchall()
        today   = date.today().isoformat()
        tracker = db.execute('SELECT * FROM daily_tracker WHERE user_id=? AND log_date=?', (session['user_id'], today)).fetchone()
    return render_template('dashboard.html', data=latest, history=[dict(h) for h in history], meds=meds, tracker=tracker, streak=session.get('streak', 0))

# ════════════════════════════════════════════
#  HEALTH FORM + ANALYZE
# ════════════════════════════════════════════
@app.route('/health_form')
def health_form():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('health_form.html')

@app.route('/analyze', methods=['POST'])
def analyze():
    if 'user_id' not in session: return redirect(url_for('login'))
    age    = int(request.form['age'])
    height = float(request.form['height'])
    weight = float(request.form['weight'])
    sleep  = float(request.form['sleep'])
    water  = float(request.form['water'])
    steps  = int(request.form['steps'])
    stress = request.form['stress']
    bmi, score, risk, health_age, alerts, suggestions, meal_plan = calculate_health(age, height, weight, sleep, water, steps, stress)
    with get_db() as db:
        db.execute('''INSERT INTO health_data
            (user_id,age,height,weight,sleep,water,steps,stress,bmi,score,risk,health_age,meal_plan,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (session['user_id'], age, height, weight, sleep, water, steps, stress,
             bmi, score, risk, health_age, meal_plan, datetime.now().strftime('%Y-%m-%d %H:%M')))
    return render_template('result.html', age=age, height=height, weight=weight,
        sleep=sleep, water=water, steps=steps, stress=stress,
        bmi=bmi, score=score, risk=risk, health_age=health_age,
        alerts=alerts, suggestions=suggestions, meal_plan=meal_plan)

@app.route('/whatif', methods=['POST'])
def whatif():
    d = request.json
    _, score, risk, health_age, _, _, _ = calculate_health(
        int(d['age']), float(d['height']), float(d['weight']),
        float(d['sleep']), float(d['water']), int(d['steps']), d['stress'])
    return jsonify({'score': score, 'risk': risk, 'health_age': health_age})

# ════════════════════════════════════════════
#  SYMPTOM CHECKER
# ════════════════════════════════════════════
@app.route('/symptom', methods=['GET', 'POST'])
def symptom():
    if 'user_id' not in session: return redirect(url_for('login'))
    if request.method == 'POST':
        selected = request.form.getlist('symptoms')
        diagnosis, advice, severity = check_symptoms(selected)
        with get_db() as db:
            db.execute('INSERT INTO symptoms (user_id,symptoms,diagnosis,severity,created_at) VALUES (?,?,?,?,?)',
                       (session['user_id'], ','.join(selected), diagnosis, severity, datetime.now().strftime('%Y-%m-%d %H:%M')))
        return render_template('symptom.html', result=True,
            selected=selected, diagnosis=diagnosis, advice=advice, severity=severity)
    return render_template('symptom.html', result=False)

# ════════════════════════════════════════════
#  MEAL PLANNER
# ════════════════════════════════════════════
@app.route('/meal')
def meal():
    if 'user_id' not in session: return redirect(url_for('login'))
    with get_db() as db:
        latest = db.execute('SELECT * FROM health_data WHERE user_id=? ORDER BY id DESC LIMIT 1', (session['user_id'],)).fetchone()
    meal_type = latest['meal_plan'] if latest else 'balanced'
    return render_template('meal.html', meal_type=meal_type, data=latest)

# ════════════════════════════════════════════
#  SLEEP ANALYZER
# ════════════════════════════════════════════
@app.route('/sleep')
def sleep():
    if 'user_id' not in session: return redirect(url_for('login'))
    with get_db() as db:
        latest = db.execute('SELECT * FROM health_data WHERE user_id=? ORDER BY id DESC LIMIT 1', (session['user_id'],)).fetchone()
    return render_template('sleep.html', data=latest)

# ════════════════════════════════════════════
#  MEDICINE REMINDER
# ════════════════════════════════════════════
@app.route('/medicine', methods=['GET', 'POST'])
def medicine():
    if 'user_id' not in session: return redirect(url_for('login'))
    if request.method == 'POST':
        with get_db() as db:
            db.execute('INSERT INTO medicines (user_id,name,dosage,time,created_at) VALUES (?,?,?,?,?)',
                       (session['user_id'], request.form['name'], request.form['dosage'],
                        request.form['time'], datetime.now().strftime('%Y-%m-%d')))
        return redirect(url_for('medicine'))
    with get_db() as db:
        meds = db.execute('SELECT * FROM medicines WHERE user_id=? ORDER BY time', (session['user_id'],)).fetchall()
    return render_template('medicine.html', meds=meds)

@app.route('/medicine/delete/<int:mid>')
def delete_medicine(mid):
    if 'user_id' not in session: return redirect(url_for('login'))
    with get_db() as db:
        db.execute('DELETE FROM medicines WHERE id=? AND user_id=?', (mid, session['user_id']))
    return redirect(url_for('medicine'))

# ════════════════════════════════════════════
#  DAILY TRACKER
# ════════════════════════════════════════════
@app.route('/tracker', methods=['GET', 'POST'])
def tracker():
    if 'user_id' not in session: return redirect(url_for('login'))
    today = date.today().isoformat()
    if request.method == 'POST':
        wc = int(request.form.get('water_cups', 0))
        sl = int(request.form.get('steps_log', 0))
        with get_db() as db:
            db.execute('''INSERT INTO daily_tracker (user_id,water_cups,steps_log,log_date)
                VALUES (?,?,?,?) ON CONFLICT(user_id,log_date)
                DO UPDATE SET water_cups=?, steps_log=?''',
                (session['user_id'], wc, sl, today, wc, sl))
        return redirect(url_for('tracker'))
    with get_db() as db:
        today_log = db.execute('SELECT * FROM daily_tracker WHERE user_id=? AND log_date=?', (session['user_id'], today)).fetchone()
        history   = db.execute('SELECT * FROM daily_tracker WHERE user_id=? ORDER BY log_date DESC LIMIT 7', (session['user_id'],)).fetchall()
    return render_template('tracker.html', today_log=today_log, history=history, today=today)

# ════════════════════════════════════════════
#  REPORTS
# ════════════════════════════════════════════
@app.route('/reports')
def reports():
    if 'user_id' not in session: return redirect(url_for('login'))
    with get_db() as db:
        rows = db.execute('SELECT * FROM health_data WHERE user_id=? ORDER BY id DESC', (session['user_id'],)).fetchall()
    return render_template('reports.html', history=[dict(r) for r in rows])

# ════════════════════════════════════════════
#  PDF DOWNLOAD
# ════════════════════════════════════════════
@app.route('/download_report')
def download_report():
    if 'user_id' not in session: return redirect(url_for('login'))
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        import io
        with get_db() as db:
            latest = db.execute('SELECT * FROM health_data WHERE user_id=? ORDER BY id DESC LIMIT 1', (session['user_id'],)).fetchone()
            user   = db.execute('SELECT * FROM users WHERE id=?', (session['user_id'],)).fetchone()
        buffer = io.BytesIO()
        doc    = SimpleDocTemplate(buffer, pagesize=A4)
        styles = getSampleStyleSheet()
        story  = []
        story.append(Paragraph("SafeLife AI – Health Report",
            ParagraphStyle('t', parent=styles['Title'], fontSize=22, textColor=colors.HexColor('#050f24'))))
        story.append(Spacer(1, 10))
        story.append(Paragraph(f"Patient: {user['name']}  |  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}", styles['Normal']))
        story.append(Spacer(1, 20))
        if latest:
            data = [
                ['Metric', 'Value', 'Status'],
                ['Health Score', f"{latest['score']}/100", 'Good' if latest['score'] >= 75 else 'Average' if latest['score'] >= 50 else 'Poor'],
                ['Risk Level',   latest['risk'],            latest['risk']],
                ['BMI',          str(latest['bmi']),        'Normal' if 18.5 <= latest['bmi'] <= 24.9 else 'Check'],
                ['Health Age',   str(latest['health_age']), f"Real Age: {latest['age']}"],
                ['Sleep',        f"{latest['sleep']} hrs",  'Good' if latest['sleep'] >= 7 else 'Low'],
                ['Water',        f"{latest['water']} L",    'Good' if latest['water'] >= 2.5 else 'Low'],
                ['Steps',        f"{latest['steps']:,}",    'Good' if latest['steps'] >= 10000 else 'Low'],
                ['Stress',       latest['stress'],          latest['stress']],
            ]
            t = Table(data, colWidths=[180, 130, 130])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#050f24')),
                ('TEXTCOLOR',  (0,0), (-1,0), colors.white),
                ('FONTSIZE',   (0,0), (-1,-1), 11),
                ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.HexColor('#f0f4ff'), colors.white]),
                ('GRID',       (0,0), (-1,-1), 0.5, colors.HexColor('#cccccc')),
                ('PADDING',    (0,0), (-1,-1), 8),
            ]))
            story.append(t)
        story.append(Spacer(1, 20))
        story.append(Paragraph("This report is for informational purposes only. Consult a qualified doctor for medical advice.", styles['Normal']))
        doc.build(story)
        buffer.seek(0)
        resp = make_response(buffer.read())
        resp.headers['Content-Type']        = 'application/pdf'
        resp.headers['Content-Disposition'] = f'attachment; filename=safelife_{session["user_name"]}.pdf'
        return resp
    except ImportError:
        return "<h2 style='font-family:sans-serif;padding:40px;'>Run: <code>pip install reportlab</code> then try again.<br><br><a href='/reports'>Back</a></h2>"

# ════════════════════════════════════════════
#  BREATHING EXERCISE
# ════════════════════════════════════════════
@app.route('/breathing')
def breathing():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('breathing.html')

# ════════════════════════════════════════════
#  BODY TYPE ANALYZER
# ════════════════════════════════════════════
@app.route('/bodytype')
def bodytype():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('bodytype.html')

# ════════════════════════════════════════════
#  GAMIFICATION / ACHIEVEMENTS
# ════════════════════════════════════════════
@app.route('/gamification')
def gamification():
    if 'user_id' not in session: return redirect(url_for('login'))
    with get_db() as db:
        data   = db.execute('SELECT * FROM health_data WHERE user_id=? ORDER BY id DESC LIMIT 1', (session['user_id'],)).fetchone()
        checks = db.execute('SELECT COUNT(*) FROM health_data WHERE user_id=?', (session['user_id'],)).fetchone()[0]
        best   = db.execute('SELECT MAX(score) FROM health_data WHERE user_id=?', (session['user_id'],)).fetchone()[0] or 0
    badges_earned = sum([
        session.get('streak', 0) >= 3,
        session.get('streak', 0) >= 7,
        session.get('streak', 0) >= 30,
        checks >= 1,
        checks >= 10,
        (data['score'] >= 90  if data else False),
        (data['score'] >= 75  if data else False),
        (data['water'] >= 2.5 if data else False),
        (data['sleep'] >= 8   if data else False),
        (data['steps'] >= 10000 if data else False),
        (data['stress'] == 'Low' if data else False),
        (18.5 <= data['bmi'] <= 24.9 if data else False),
    ])
    return render_template('gamification.html', data=data, checks=checks, best=best, badges_earned=badges_earned)

# ════════════════════════════════════════════
#  CIRCADIAN RHYTHM TRACKER
# ════════════════════════════════════════════
@app.route('/circadian')
def circadian():
    if 'user_id' not in session: return redirect(url_for('login'))
    with get_db() as db:
        data = db.execute('SELECT * FROM health_data WHERE user_id=? ORDER BY id DESC LIMIT 1', (session['user_id'],)).fetchone()
    return render_template('circadian.html', data=data)

# ════════════════════════════════════════════
#  7-DAY HEALTH CHALLENGE
# ════════════════════════════════════════════
@app.route('/challenge')
def challenge():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('challenge.html')

# ════════════════════════════════════════════
#  AI REPORT ANALYZER
# ════════════════════════════════════════════
@app.route('/report_analyzer')
def report_analyzer():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('report_analyzer.html')

# ════════════════════════════════════════════
#  WOMEN HEALTH CENTER
# ════════════════════════════════════════════
@app.route('/women_health')
def women_health():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('women_health.html')

# ════════════════════════════════════════════
#  GENETIC RISK ANALYZER
# ════════════════════════════════════════════
@app.route('/genetic_risk')
def genetic_risk():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('genetic_risk.html')

@app.route('/mood')
def mood():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('mood_detector.html')

@app.route('/calories')
def calories():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('calorie_scanner.html')


# ════════════════════════════════════════════
#  AI DOCTOR CONSULTATION
# ════════════════════════════════════════════
@app.route('/ai_doctor')
def ai_doctor():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('ai_doctor.html')

@app.route('/doctor_booking')
def doctor_booking():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('doctor_booking.html')

# ════════════════════════════════════════════
#  SERVICES
# ════════════════════════════════════════════
@app.route('/assistant')
def assistant():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('assistant.html')

@app.route('/doctors')
def doctors():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('doctors.html')

@app.route('/emergency')
def emergency():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('emergency.html')

# ════════════════════════════════════════════
#  RUN
# ════════════════════════════════════════════
if __name__ == '__main__':
    init_db()
    print("\n" + "="*55)
    print("  ✅  SafeLife AI is running!")
    print("  🌐  Open: http://127.0.0.1:5000")
    print("  🛑  Press CTRL+C to stop")
    print("="*55 + "\n")
    app.run(debug=True)
