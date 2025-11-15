from flask import Flask, render_template, request, redirect, url_for, flash, session, g
import sqlite3
import os
from datetime import datetime
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import uuid
from markupsafe import Markup

BASE_DIR = os.path.dirname(__file__)
DB_PATH = os.path.join(BASE_DIR, 'blog.db')
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db_connection()
    # Posts table with optional image column and author_id
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            image TEXT,
            author_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(author_id) REFERENCES users(id) ON DELETE CASCADE
        );
        '''
    )
    # If an existing posts table lacks the 'image' column, add it
    info = conn.execute("PRAGMA table_info(posts);").fetchall()
    if info:
        col_names = [r['name'] for r in info]
        if 'image' not in col_names:
            conn.execute('ALTER TABLE posts ADD COLUMN image TEXT')
        if 'author_id' not in col_names:
            conn.execute('ALTER TABLE posts ADD COLUMN author_id INTEGER')
    # Users table for simple auth
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        '''
    )
    # Comments table
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            author TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
        );
        '''
    )
    conn.commit()
    conn.close()


def create_app():
    app = Flask(__name__, template_folder='templates', static_folder='static')
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret')

    # Initialize the database at app creation (compatible with Flask 3)
    init_db()

    app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

    # Jinja filter: convert newlines to <br>
    def nl2br_filter(value):
        if value is None:
            return ''
        # value might already be Markup; ensure we return safe HTML
        return Markup(str(value).replace('\n', '<br>\n'))

    app.jinja_env.filters['nl2br'] = nl2br_filter

    # User loader for current request
    @app.before_request
    def load_logged_in_user():
        user_id = session.get('user_id')
        g.user = None
        if user_id is not None:
            conn = get_db_connection()
            g.user = conn.execute('SELECT id, username FROM users WHERE id = ?', (user_id,)).fetchone()
            conn.close()

    def login_required(view):
        @wraps(view)
        def wrapped_view(**kwargs):
            if g.user is None:
                flash('You must be logged in to access this page.', 'warning')
                return redirect(url_for('login'))
            return view(**kwargs)
        return wrapped_view

    @app.route('/')
    def index():
        conn = get_db_connection()
        posts = conn.execute('SELECT id, title, body, image, author_id, created_at FROM posts ORDER BY datetime(created_at) DESC').fetchall()
        conn.close()
        return render_template('index.html', posts=posts)

    @app.route('/post/<int:post_id>')
    def post(post_id):
        conn = get_db_connection()
        p = conn.execute('SELECT id, title, body, image, author_id, created_at FROM posts WHERE id = ?', (post_id,)).fetchone()
        comments = conn.execute('SELECT id, author, body, created_at FROM comments WHERE post_id = ? ORDER BY datetime(created_at) DESC', (post_id,)).fetchall()
        conn.close()
        if p is None:
            flash('Post not found.', 'warning')
            return redirect(url_for('index'))
        return render_template('post.html', post=p, comments=comments)

    @app.route('/create', methods=['GET', 'POST'])
    @login_required
    def create():
        if request.method == 'POST':
            title = request.form.get('title', '').strip()
            body = request.form.get('body', '').strip()
            image_filename = None
            file = request.files.get('image')
            if file and file.filename != '' and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                # make filename unique
                unique_name = f"{uuid.uuid4().hex}_{filename}"
                dest = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
                file.save(dest)
                image_filename = unique_name
            if not title:
                flash('Title is required.', 'danger')
                return render_template('create.html', title=title, body=body)
            conn = get_db_connection()
            conn.execute('INSERT INTO posts (title, body, image, author_id, created_at) VALUES (?, ?, ?, ?, ?)',
                         (title, body, image_filename, g.user['id'], datetime.utcnow().isoformat()))
            conn.commit()
            conn.close()
            flash('Post created.', 'success')
            return redirect(url_for('index'))
        return render_template('create.html')

    @app.route('/post/<int:post_id>/comment', methods=['POST'])
    @login_required
    def add_comment(post_id):
        body = request.form.get('body', '').strip()
        if not body:
            flash('Comment cannot be empty.', 'danger')
            return redirect(url_for('post', post_id=post_id))
        author = g.user['username'] if g.user else 'Anonymous'
        conn = get_db_connection()
        conn.execute('INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)',
                     (post_id, author, body, datetime.utcnow().isoformat()))
        conn.commit()
        conn.close()
        flash('Comment added.', 'success')
        return redirect(url_for('post', post_id=post_id))

    def _remove_upload(filename):
        if not filename:
            return
        path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass

    @app.route('/post/<int:post_id>/edit', methods=['GET', 'POST'])
    @login_required
    def edit_post(post_id):
        conn = get_db_connection()
        p = conn.execute('SELECT id, title, body, image, author_id FROM posts WHERE id = ?', (post_id,)).fetchone()
        if p is None:
            conn.close()
            flash('Post not found.', 'warning')
            return redirect(url_for('index'))
        # Check ownership
        if p['author_id'] != g.user['id']:
            conn.close()
            flash('You can only edit your own posts.', 'danger')
            return redirect(url_for('post', post_id=post_id))
        if request.method == 'POST':
            title = request.form.get('title', '').strip()
            body = request.form.get('body', '').strip()
            file = request.files.get('image')
            image_filename = p['image']
            if file and file.filename != '' and allowed_file(file.filename):
                # save new and remove old
                filename = secure_filename(file.filename)
                unique_name = f"{uuid.uuid4().hex}_{filename}"
                dest = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
                file.save(dest)
                # remove old
                _remove_upload(image_filename)
                image_filename = unique_name

            conn.execute('UPDATE posts SET title = ?, body = ?, image = ? WHERE id = ?',
                         (title or p['title'], body or p['body'], image_filename, post_id))
            conn.commit()
            conn.close()
            flash('Post updated.', 'success')
            return redirect(url_for('post', post_id=post_id))

        conn.close()
        return render_template('edit.html', post=p)

    @app.route('/post/<int:post_id>/delete', methods=['POST'])
    @login_required
    def delete_post(post_id):
        conn = get_db_connection()
        p = conn.execute('SELECT id, image, author_id FROM posts WHERE id = ?', (post_id,)).fetchone()
        if p is None:
            conn.close()
            flash('Post not found.', 'warning')
            return redirect(url_for('index'))
        # Check ownership
        if p['author_id'] != g.user['id']:
            conn.close()
            flash('You can only delete your own posts.', 'danger')
            return redirect(url_for('post', post_id=post_id))
        # remove image file if present
        _remove_upload(p['image'])
        conn.execute('DELETE FROM posts WHERE id = ?', (post_id,))
        conn.commit()
        conn.close()
        flash('Post deleted.', 'info')
        return redirect(url_for('index'))

    @app.route('/search')
    def search():
        q = request.args.get('q', '').strip()
        conn = get_db_connection()
        if q == '':
            posts = conn.execute('SELECT id, title, body, image, created_at FROM posts ORDER BY datetime(created_at) DESC').fetchall()
        else:
            pattern = f"%{q}%"
            posts = conn.execute('SELECT id, title, body, image, created_at FROM posts WHERE title LIKE ? OR body LIKE ? ORDER BY datetime(created_at) DESC', (pattern, pattern)).fetchall()
        conn.close()
        return render_template('index.html', posts=posts, q=q)

    @app.route('/register', methods=['GET', 'POST'])
    def register():
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            if not username or not password:
                flash('Username and password required.', 'danger')
                return render_template('register.html')
            conn = get_db_connection()
            existing = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
            if existing:
                conn.close()
                flash('Username already taken.', 'warning')
                return render_template('register.html')
            pw_hash = generate_password_hash(password)
            conn.execute('INSERT INTO users (username, password_hash) VALUES (?, ?)', (username, pw_hash))
            conn.commit()
            conn.close()
            flash('Registration complete. Please log in.', 'success')
            return redirect(url_for('login'))
        return render_template('register.html')

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            conn = get_db_connection()
            user = conn.execute('SELECT id, username, password_hash FROM users WHERE username = ?', (username,)).fetchone()
            conn.close()
            if user is None or not check_password_hash(user['password_hash'], password):
                flash('Invalid credentials.', 'danger')
                return render_template('login.html')
            session.clear()
            session['user_id'] = user['id']
            session['username'] = user['username']
            flash('Logged in successfully.', 'success')
            return redirect(url_for('index'))
        return render_template('login.html')

    @app.route('/logout')
    def logout():
        session.clear()
        flash('Logged out.', 'info')
        return redirect(url_for('index'))

    return app


if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
