from flask import Flask, render_template, redirect, url_for, flash, request, abort
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField, SelectField
from wtforms.validators import DataRequired, Length, EqualTo
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3

app = Flask(__name__)
app.secret_key = 'dave123'

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

DATABASE = 'quiz.db'

# --- User Class ---
class User(UserMixin):
    def __init__(self, id_, username, role):
        self.id = id_
        self.username = username
        self.role = role

# --- Database connection ---
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    if user:
        return User(user['id'], user['username'], user['role'])
    return None

# --- Forms ---
class RegistrationForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=25)])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    confirm = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])
    role = SelectField('Role', choices=[('student', 'Student'), ('teacher', 'Teacher'), ('admin', 'Admin')], validators=[DataRequired()])
    submit = SubmitField('Register')

class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

# --- Initialize DB ---
def init_db():
    conn = get_db_connection()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER NOT NULL,
            question_text TEXT NOT NULL,
            option_a TEXT NOT NULL,
            option_b TEXT NOT NULL,
            option_c TEXT NOT NULL,
            option_d TEXT NOT NULL,
            correct_option TEXT NOT NULL,
            created_by INTEGER,
            FOREIGN KEY(subject_id) REFERENCES subjects(id),
            FOREIGN KEY(created_by) REFERENCES users(id)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS quiz_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            subject_id INTEGER NOT NULL,
            score INTEGER NOT NULL,
            taken_on TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(student_id) REFERENCES users(id),
            FOREIGN KEY(subject_id) REFERENCES subjects(id)
        )
    ''')
    # Insert default subjects
    subjects = ['Math', 'Physics', 'Biology', 'Chemistry', 'Computer Science']
    for subj in subjects:
        conn.execute('INSERT OR IGNORE INTO subjects (name) VALUES (?)', (subj,))
    conn.commit()
    conn.close()

# --- Routes ---
@app.route('/')
def home():
    return render_template('home.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    form = RegistrationForm()
    if form.validate_on_submit():
        username = form.username.data
        password = generate_password_hash(form.password.data)
        role = form.role.data
        conn = get_db_connection()
        try:
            conn.execute('INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)',
                         (username, password, role))
            conn.commit()
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Username already exists.', 'danger')
        finally:
            conn.close()
    return render_template('register.html', form=form)

@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        username = form.username.data
        password = form.password.data
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        conn.close()
        if user and check_password_hash(user['password_hash'], password):
            login_user(User(user['id'], user['username'], user['role']))
            flash('Logged in successfully!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'danger')
    return render_template('login.html', form=form)

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', user=current_user)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('home'))

# --- Teacher/Admin creates questions ---
@app.route('/create_question', methods=['GET', 'POST'])
@login_required
def create_question():
    if current_user.role not in ['teacher', 'admin']:
        abort(403)
    conn = get_db_connection()
    subjects = conn.execute('SELECT * FROM subjects').fetchall()
    if request.method == 'POST':
        subject_id = request.form.get('subject')
        question_text = request.form.get('question_text')
        option_a = request.form.get('option_a')
        option_b = request.form.get('option_b')
        option_c = request.form.get('option_c')
        option_d = request.form.get('option_d')
        correct_option = request.form.get('correct_option')
        if not all([subject_id, question_text, option_a, option_b, option_c, option_d, correct_option]):
            flash('Please fill all fields.', 'danger')
        else:
            conn.execute('''
                INSERT INTO questions (subject_id, question_text, option_a, option_b, option_c, option_d, correct_option, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (subject_id, question_text, option_a, option_b, option_c, option_d, correct_option, current_user.id))
            conn.commit()
            flash('Question added successfully!', 'success')
            return redirect(url_for('create_question'))
    conn.close()
    return render_template('create_question.html', subjects=subjects)

# --- Student quizzes ---
@app.route('/quizzes')
@login_required
def quizzes():
    if current_user.role != 'student':
        flash('Only students can take quizzes.', 'warning')
        return redirect(url_for('dashboard'))
    conn = get_db_connection()
    subjects = conn.execute('SELECT * FROM subjects').fetchall()
    conn.close()
    return render_template('quizzes.html', subjects=subjects)

@app.route('/quiz/<int:subject_id>', methods=['GET', 'POST'])
@login_required
def take_quiz(subject_id):
    if current_user.role != 'student':
        flash('Only students can take quizzes.', 'warning')
        return redirect(url_for('dashboard'))
    conn = get_db_connection()
    subject = conn.execute('SELECT * FROM subjects WHERE id = ?', (subject_id,)).fetchone()
    questions = conn.execute('SELECT * FROM questions WHERE subject_id = ?', (subject_id,)).fetchall()
    if request.method == 'POST':
        score = sum(1 for q in questions if request.form.get(str(q['id'])) == q['correct_option'])
        conn.execute('INSERT INTO quiz_attempts (student_id, subject_id, score) VALUES (?, ?, ?)',
                     (current_user.id, subject_id, score))
        conn.commit()
        conn.close()
        flash(f'You scored {score} out of {len(questions)}', 'info')
        return redirect(url_for('dashboard'))
    conn.close()
    return render_template('take_quiz.html', subject=subject, questions=questions)

@app.route('/quiz_results')
@login_required
def quiz_results():
    if current_user.role != 'student':
        flash('Only students can view quiz results.', 'warning')
        return redirect(url_for('dashboard'))
    conn = get_db_connection()
    results = conn.execute('''
        SELECT qa.id, s.name AS subject_name, qa.score, COUNT(q.id) AS total_questions, qa.taken_on
        FROM quiz_attempts qa
        JOIN subjects s ON qa.subject_id = s.id
        JOIN questions q ON q.subject_id = s.id
        WHERE qa.student_id = ?
        GROUP BY qa.id
        ORDER BY qa.taken_on DESC
    ''', (current_user.id,)).fetchall()
    conn.close()
    return render_template('quiz_results.html', results=results)

# --- Run App ---
if __name__ == '__main__':
    init_db()
    app.run(debug=True)
