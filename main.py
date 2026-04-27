from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime
from PIL import Image
import os, uuid, json

app = Flask(__name__)
app.config['SECRET_KEY'] = 'nexus-secret-key-2025'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///nexus.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = ''

# ─── Models ───────────────────────────────────────────────────────────────────

followers = db.Table('followers',
    db.Column('follower_id', db.Integer, db.ForeignKey('user.id')),
    db.Column('followed_id', db.Integer, db.ForeignKey('user.id'))
)

post_likes = db.Table('post_likes',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id')),
    db.Column('post_id', db.Integer, db.ForeignKey('post.id'))
)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False)
    display_name = db.Column(db.String(60), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256))
    bio = db.Column(db.String(300), default='')
    avatar = db.Column(db.String(200), default='default.jpg')
    cover = db.Column(db.String(200), default='')
    website = db.Column(db.String(200), default='')
    location = db.Column(db.String(100), default='')
    verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    posts = db.relationship('Post', backref='author', lazy='dynamic', cascade='all, delete-orphan')
    comments = db.relationship('Comment', backref='author', lazy='dynamic', cascade='all, delete-orphan')
    notifications = db.relationship('Notification', foreign_keys='Notification.recipient_id', backref='recipient', lazy='dynamic', cascade='all, delete-orphan')
    stories = db.relationship('Story', backref='author', lazy='dynamic', cascade='all, delete-orphan')
    followed = db.relationship('User', secondary=followers,
        primaryjoin=(followers.c.follower_id == id),
        secondaryjoin=(followers.c.followed_id == id),
        backref=db.backref('followers_list', lazy='dynamic'), lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def follow(self, user):
        if not self.is_following(user):
            self.followed.append(user)

    def unfollow(self, user):
        if self.is_following(user):
            self.followed.remove(user)

    def is_following(self, user):
        return self.followed.filter(followers.c.followed_id == user.id).count() > 0

    def feed_posts(self):
        followed_posts = Post.query.join(followers, (followers.c.followed_id == Post.user_id)).filter(followers.c.follower_id == self.id)
        own_posts = Post.query.filter_by(user_id=self.id)
        return followed_posts.union(own_posts).order_by(Post.created_at.desc())

    @property
    def follower_count(self):
        return self.followers_list.count()

    @property
    def following_count(self):
        return self.followed.count()

    @property
    def post_count(self):
        return self.posts.count()

    @property
    def unread_notifications(self):
        return self.notifications.filter_by(read=False).count()

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.String(2000), nullable=False)
    image = db.Column(db.String(200), default='')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    comments = db.relationship('Comment', backref='post', lazy='dynamic', cascade='all, delete-orphan')
    liked_by = db.relationship('User', secondary=post_likes, backref=db.backref('liked_posts', lazy='dynamic'))

    @property
    def like_count(self):
        return len(self.liked_by)

    @property
    def comment_count(self):
        return self.comments.count()

    def is_liked_by(self, user):
        return user in self.liked_by

    def time_ago(self):
        diff = datetime.utcnow() - self.created_at
        if diff.seconds < 60: return f'{diff.seconds}s'
        if diff.seconds < 3600: return f'{diff.seconds//60}m'
        if diff.days == 0: return f'{diff.seconds//3600}h'
        if diff.days < 7: return f'{diff.days}d'
        return self.created_at.strftime('%b %d')

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.String(500), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def time_ago(self):
        diff = datetime.utcnow() - self.created_at
        if diff.seconds < 60: return f'{diff.seconds}s'
        if diff.seconds < 3600: return f'{diff.seconds//60}m'
        if diff.days == 0: return f'{diff.seconds//3600}h'
        return f'{diff.days}d'

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    type = db.Column(db.String(30))  # like, comment, follow
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=True)
    read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sender = db.relationship('User', foreign_keys=[sender_id])
    post = db.relationship('Post', foreign_keys=[post_id])

    def time_ago(self):
        diff = datetime.utcnow() - self.created_at
        if diff.seconds < 60: return f'{diff.seconds}s'
        if diff.seconds < 3600: return f'{diff.seconds//60}m'
        if diff.days == 0: return f'{diff.seconds//3600}h'
        return f'{diff.days}d'

class Story(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    image = db.Column(db.String(200))
    caption = db.Column(db.String(200), default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime)

@login_manager.user_loader
def load_user(id):
    return User.query.get(int(id))

# ─── Helpers ──────────────────────────────────────────────────────────────────

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_image(file, size=(800, 800)):
    filename = str(uuid.uuid4()) + '.jpg'
    path = os.path.join(app.root_path, app.config['UPLOAD_FOLDER'], filename)
    img = Image.open(file)
    img.thumbnail(size, Image.LANCZOS)
    if img.mode in ('RGBA', 'P'): img = img.convert('RGB')
    img.save(path, 'JPEG', quality=85)
    return filename

def send_notification(sender, recipient, ntype, post=None):
    if sender.id == recipient.id: return
    n = Notification(recipient_id=recipient.id, sender_id=sender.id, type=ntype,
                     post_id=post.id if post else None)
    db.session.add(n)

# ─── Routes ───────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('feed'))
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('feed'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        display_name = request.form.get('display_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        if not all([username, display_name, email, password]):
            flash('All fields are required.', 'error')
            return render_template('auth.html', mode='register')
        if len(username) < 3 or len(username) > 30:
            flash('Username must be 3–30 characters.', 'error')
            return render_template('auth.html', mode='register')
        if User.query.filter_by(username=username).first():
            flash('Username already taken.', 'error')
            return render_template('auth.html', mode='register')
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'error')
            return render_template('auth.html', mode='register')
        user = User(username=username, display_name=display_name, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash('Welcome to Nexus!', 'success')
        return redirect(url_for('feed'))
    return render_template('auth.html', mode='register')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('feed'))
    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter((User.username == identifier.lower()) | (User.email == identifier.lower())).first()
        if user and user.check_password(password):
            login_user(user, remember=request.form.get('remember'))
            return redirect(request.args.get('next') or url_for('feed'))
        flash('Invalid credentials.', 'error')
    return render_template('auth.html', mode='login')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/feed')
@login_required
def feed():
    posts = current_user.feed_posts().all()
    suggestions = User.query.filter(User.id != current_user.id).filter(
        ~User.id.in_([u.id for u in current_user.followed.all()])
    ).order_by(db.func.random()).limit(5).all()
    stories = []
    for followed in current_user.followed.all():
        s = followed.stories.order_by(Story.created_at.desc()).first()
        if s: stories.append(s)
    return render_template('feed.html', posts=posts, suggestions=suggestions, stories=stories)

@app.route('/post/create', methods=['POST'])
@login_required
def create_post():
    content = request.form.get('content', '').strip()
    if not content and 'image' not in request.files:
        flash('Post cannot be empty.', 'error')
        return redirect(url_for('feed'))
    image_filename = ''
    if 'image' in request.files:
        file = request.files['image']
        if file and file.filename and allowed_file(file.filename):
            image_filename = save_image(file)
    post = Post(content=content, image=image_filename, user_id=current_user.id)
    db.session.add(post)
    db.session.commit()
    return redirect(url_for('feed'))

@app.route('/post/<int:post_id>')
@login_required
def post_detail(post_id):
    post = Post.query.get_or_404(post_id)
    comments = post.comments.order_by(Comment.created_at.asc()).all()
    return render_template('post_detail.html', post=post, comments=comments)

@app.route('/post/<int:post_id>/delete', methods=['POST'])
@login_required
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)
    if post.user_id != current_user.id:
        abort(403)
    db.session.delete(post)
    db.session.commit()
    flash('Post deleted.', 'success')
    return redirect(url_for('feed'))

@app.route('/post/<int:post_id>/like', methods=['POST'])
@login_required
def like_post(post_id):
    post = Post.query.get_or_404(post_id)
    if post.is_liked_by(current_user):
        post.liked_by.remove(current_user)
        liked = False
    else:
        post.liked_by.append(current_user)
        send_notification(current_user, post.author, 'like', post)
        liked = True
    db.session.commit()
    return jsonify({'liked': liked, 'count': post.like_count})

@app.route('/post/<int:post_id>/comment', methods=['POST'])
@login_required
def add_comment(post_id):
    post = Post.query.get_or_404(post_id)
    content = request.form.get('content', '').strip()
    if not content:
        return jsonify({'error': 'Comment cannot be empty'}), 400
    comment = Comment(content=content, user_id=current_user.id, post_id=post_id)
    db.session.add(comment)
    send_notification(current_user, post.author, 'comment', post)
    db.session.commit()
    return jsonify({
        'id': comment.id,
        'content': comment.content,
        'username': current_user.username,
        'display_name': current_user.display_name,
        'avatar': current_user.avatar,
        'time_ago': comment.time_ago()
    })

@app.route('/user/<username>')
@login_required
def profile(username):
    user = User.query.filter_by(username=username).first_or_404()
    posts = user.posts.order_by(Post.created_at.desc()).all()
    is_following = current_user.is_following(user)
    return render_template('profile.html', user=user, posts=posts, is_following=is_following)

@app.route('/user/<username>/follow', methods=['POST'])
@login_required
def follow(username):
    user = User.query.filter_by(username=username).first_or_404()
    if user == current_user:
        return jsonify({'error': 'Cannot follow yourself'}), 400
    if current_user.is_following(user):
        current_user.unfollow(user)
        following = False
    else:
        current_user.follow(user)
        send_notification(current_user, user, 'follow')
        following = True
    db.session.commit()
    return jsonify({'following': following, 'followers': user.follower_count})

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        current_user.display_name = request.form.get('display_name', '').strip() or current_user.display_name
        current_user.bio = request.form.get('bio', '').strip()[:300]
        current_user.website = request.form.get('website', '').strip()
        current_user.location = request.form.get('location', '').strip()
        if 'avatar' in request.files:
            file = request.files['avatar']
            if file and file.filename and allowed_file(file.filename):
                current_user.avatar = save_image(file, size=(400, 400))
        if 'cover' in request.files:
            file = request.files['cover']
            if file and file.filename and allowed_file(file.filename):
                current_user.cover = save_image(file, size=(1200, 400))
        if request.form.get('new_password'):
            if not current_user.check_password(request.form.get('current_password', '')):
                flash('Current password incorrect.', 'error')
                return render_template('settings.html')
            current_user.set_password(request.form.get('new_password'))
        db.session.commit()
        flash('Profile updated!', 'success')
        return redirect(url_for('profile', username=current_user.username))
    return render_template('settings.html')

@app.route('/notifications')
@login_required
def notifications():
    notifs = current_user.notifications.order_by(Notification.created_at.desc()).limit(50).all()
    current_user.notifications.filter_by(read=False).update({'read': True})
    db.session.commit()
    return render_template('notifications.html', notifications=notifs)

@app.route('/notifications/count')
@login_required
def notification_count():
    return jsonify({'count': current_user.unread_notifications})

@app.route('/explore')
@login_required
def explore():
    query = request.args.get('q', '').strip()
    if query:
        users = User.query.filter(
            (User.username.ilike(f'%{query}%')) | (User.display_name.ilike(f'%{query}%'))
        ).filter(User.id != current_user.id).limit(20).all()
        posts = Post.query.filter(Post.content.ilike(f'%{query}%')).order_by(Post.created_at.desc()).limit(20).all()
    else:
        users = User.query.filter(User.id != current_user.id).order_by(db.func.random()).limit(12).all()
        posts = Post.query.order_by(Post.created_at.desc()).limit(30).all()
    return render_template('explore.html', users=users, posts=posts, query=query)

@app.route('/story/create', methods=['POST'])
@login_required
def create_story():
    from datetime import timedelta
    if 'image' not in request.files:
        flash('Image required for story.', 'error')
        return redirect(url_for('feed'))
    file = request.files['image']
    if file and file.filename and allowed_file(file.filename):
        filename = save_image(file, size=(600, 1000))
        story = Story(user_id=current_user.id, image=filename,
                      caption=request.form.get('caption', ''),
                      expires_at=datetime.utcnow() + timedelta(hours=24))
        db.session.add(story)
        db.session.commit()
    return redirect(url_for('feed'))

@app.context_processor
def inject_globals():
    if current_user.is_authenticated:
        return {'notif_count': current_user.unread_notifications}
    return {'notif_count': 0}

# ─── Init ─────────────────────────────────────────────────────────────────────

def seed_demo():
    if User.query.count() > 0:
        return
    users_data = [
        ('alex', 'Alex Rivera', 'alex@nexus.io', 'Bio of Alex — designer & dreamer.', True),
        ('maya', 'Maya Chen', 'maya@nexus.io', 'Photographer | Traveler | Coffee addict ☕', True),
        ('jordan', 'Jordan Blake', 'jordan@nexus.io', 'Software engineer. Building cool things.', False),
        ('sam', 'Sam Torres', 'sam@nexus.io', 'Artist. Writer. Explorer.', False),
        ('kai', 'Kai Nakamura', 'kai@nexus.io', 'Music producer 🎵 | Based in Tokyo', True),
    ]
    users = []
    for uname, dname, email, bio, verified in users_data:
        u = User(username=uname, display_name=dname, email=email, bio=bio, verified=verified)
        u.set_password('password123')
        db.session.add(u)
        users.append(u)
    db.session.commit()

    posts_data = [
        (0, "Just shipped a brand new design system for our product. 3 months of work, hundreds of components, and it's finally live. The attention to detail makes all the difference. ✨"),
        (1, "Golden hour in Kyoto was absolutely surreal. Sometimes you just have to put the camera down and breathe it all in. 🌅"),
        (2, "Hot take: The best code is the code you delete. Spent today removing 2000 lines of legacy spaghetti. The codebase breathes again."),
        (3, "New piece finished. Mixed media on canvas. This one took 6 weeks. Not sure if I love it or hate it yet — probably both."),
        (4, "Finished the new EP at 3am. There's something magical about that hour when the whole world is quiet and it's just you and the music. 🎹"),
        (0, "Typography is 95% of design. Change my mind."),
        (1, "Explored a hidden waterfall today that took 4 hours of hiking to reach. Worth every step. 🏔️"),
        (2, "Been learning Rust for 3 months. My brain hurts but I finally understand why people love it so much."),
    ]
    for uid, content in posts_data:
        p = Post(content=content, user_id=users[uid].id)
        db.session.add(p)
    db.session.commit()

    for i, u in enumerate(users):
        for j, v in enumerate(users):
            if i != j and (i + j) % 2 == 0:
                u.follow(v)
    db.session.commit()

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        os.makedirs(os.path.join(app.root_path, app.config['UPLOAD_FOLDER']), exist_ok=True)
        seed_demo()
    app.run(debug=True, port=15028)