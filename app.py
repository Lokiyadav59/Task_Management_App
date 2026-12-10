import os
import sqlite3
from datetime import date

from flask import Flask, render_template, request, redirect, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "taskflow_secret_key_123"
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "users.db")


def get_db():
    conn = sqlite3.connect(DATABASE, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def create_table():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task TEXT NOT NULL,
            completed INTEGER DEFAULT 0
        )
    """)

    columns = conn.execute("PRAGMA table_info(tasks)").fetchall()
    column_names = [column["name"] for column in columns]

    if "priority" not in column_names:
        conn.execute("""
            ALTER TABLE tasks
            ADD COLUMN priority TEXT DEFAULT 'Medium'
        """)

    if "due_date" not in column_names:
        conn.execute("""
            ALTER TABLE tasks
            ADD COLUMN due_date TEXT
        """)

    conn.commit()
    conn.close()


@app.route('/')
def home():
    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']

        hashed_password = generate_password_hash(password)
        conn = get_db()

        try:
            conn.execute("""
                INSERT INTO users (username, email, password)
                VALUES (?, ?, ?)
            """, (username, email, hashed_password))

            conn.commit()
            flash("Registration successful! Please login.")
            return redirect('/')

        except sqlite3.IntegrityError:
            flash("Email already registered!")

        finally:
            conn.close()

    return render_template('register.html')


@app.route('/login', methods=['POST'])
def login():
    email = request.form['email']
    password = request.form['password']

    conn = get_db()
    user = conn.execute("""
        SELECT * FROM users WHERE email = ?
    """, (email,)).fetchone()
    conn.close()

    if user and check_password_hash(user['password'], password):
        session['user_id'] = user['id']
        session['username'] = user['username']
        return redirect('/dashboard')

    flash("Invalid email or password")
    return redirect('/')


@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect('/')

    search = request.args.get('search', '').strip()
    priority = request.args.get('priority', '').strip()
    status = request.args.get('status', '').strip()

    conn = get_db()

    query = "SELECT * FROM tasks WHERE user_id = ?"
    params = [session['user_id']]

    if search:
        query += " AND task LIKE ?"
        params.append('%' + search + '%')

    if priority in ['High', 'Medium', 'Low']:
        query += " AND priority = ?"
        params.append(priority)

    if status == 'completed':
        query += " AND completed = 1"
    elif status == 'pending':
        query += " AND completed = 0"

    query += " ORDER BY id DESC"

    tasks = conn.execute(query, params).fetchall()

    all_tasks = conn.execute("""
        SELECT * FROM tasks WHERE user_id = ?
    """, (session['user_id'],)).fetchall()

    conn.close()

    total = len(all_tasks)
    completed = sum(1 for task in all_tasks if task['completed'])
    pending = total - completed
    progress = round((completed / total) * 100) if total else 0

    today = date.today().isoformat()

    overdue = sum(
        1 for task in all_tasks
        if task['due_date']
        and task['due_date'] < today
        and not task['completed']
    )

    return render_template(
        'dashboard.html',
        username=session['username'],
        tasks=tasks,
        total=total,
        completed=completed,
        pending=pending,
        progress=progress,
        overdue=overdue,
        search=search,
        selected_priority=priority,
        selected_status=status,
        today=today
    )


@app.route('/add_task', methods=['POST'])
def add_task():
    if 'user_id' not in session:
        return redirect('/')

    task = request.form.get('task', '').strip()
    priority = request.form.get('priority', 'Medium')
    due_date = request.form.get('due_date', '').strip()

    if priority not in ['High', 'Medium', 'Low']:
        priority = 'Medium'

    if task:
        conn = get_db()

        conn.execute("""
            INSERT INTO tasks (user_id, task, priority, due_date)
            VALUES (?, ?, ?, ?)
        """, (
            session['user_id'],
            task,
            priority,
            due_date or None
        ))

        conn.commit()
        conn.close()
        flash("Task added successfully!")

    return redirect('/dashboard')


@app.route('/edit_task/<int:task_id>', methods=['GET', 'POST'])
def edit_task(task_id):
    if 'user_id' not in session:
        return redirect('/')

    conn = get_db()

    task = conn.execute("""
        SELECT * FROM tasks
        WHERE id = ? AND user_id = ?
    """, (task_id, session['user_id'])).fetchone()

    if task is None:
        conn.close()
        return redirect('/dashboard')

    if request.method == 'POST':
        new_task = request.form.get('task', '').strip()
        new_priority = request.form.get('priority', 'Medium')
        due_date = request.form.get('due_date', '').strip()

        if new_priority not in ['High', 'Medium', 'Low']:
            new_priority = 'Medium'

        if new_task:
            conn.execute("""
                UPDATE tasks
                SET task = ?, priority = ?, due_date = ?
                WHERE id = ? AND user_id = ?
            """, (
                new_task,
                new_priority,
                due_date or None,
                task_id,
                session['user_id']
            ))

            conn.commit()
            conn.close()

            flash("Task updated successfully!")
            return redirect('/dashboard')

        flash("Task cannot be empty!")

    conn.close()
    return render_template('edit_task.html', task=task)


@app.route('/complete_task/<int:task_id>')
def complete_task(task_id):
    if 'user_id' not in session:
        return redirect('/')

    conn = get_db()

    conn.execute("""
        UPDATE tasks
        SET completed = 1
        WHERE id = ? AND user_id = ?
    """, (task_id, session['user_id']))

    conn.commit()
    conn.close()

    return redirect('/dashboard')


@app.route('/delete_task/<int:task_id>')
def delete_task(task_id):
    if 'user_id' not in session:
        return redirect('/')

    conn = get_db()

    conn.execute("""
        DELETE FROM tasks
        WHERE id = ? AND user_id = ?
    """, (task_id, session['user_id']))

    conn.commit()
    conn.close()

    flash("Task deleted successfully!")
    return redirect('/dashboard')


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return redirect('/')

    conn = get_db()

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()

        if username and email:
            try:
                conn.execute("""
                    UPDATE users
                    SET username = ?, email = ?
                    WHERE id = ?
                """, (username, email, session['user_id']))

                conn.commit()
                session['username'] = username

                flash("Profile updated successfully!")
                conn.close()
                return redirect('/profile')

            except sqlite3.IntegrityError:
                flash("This email is already registered!")

    user = conn.execute("""
        SELECT * FROM users WHERE id = ?
    """, (session['user_id'],)).fetchone()

    conn.close()
    return render_template('profile.html', user=user)


@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


# Create database tables when the application starts
create_table()


if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5001))

    app.run(
        host='0.0.0.0',
        port=port,
        debug=False
    )