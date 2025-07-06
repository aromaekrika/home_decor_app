import os
import sys
from datetime import datetime
from decimal import Decimal

from flask import (
    Flask, render_template, redirect, url_for,
    request, flash, session, abort
)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, TextAreaField, DecimalField, SubmitField
from wtforms.validators import DataRequired, Length, Email, NumberRange
from flask_wtf.file import FileField, FileAllowed
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# -------------------------------------------------
# App Config
# -------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["SECRET_KEY"] = "change-this-secret-key"  # ← change in production
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "site.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# uploads: users can add images from their system
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

db = SQLAlchemy(app)

# -------------------------------------------------
# Models
# -------------------------------------------------
class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    image_url = db.Column(db.String(255), nullable=True)  # e.g. /static/uploads/sofa.jpg
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Product {self.name} ₦{self.price}>"

class ContactMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<ContactMessage from {self.name}>"

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

# -------------------------------------------------
# Forms
# -------------------------------------------------
class LoginForm(FlaskForm):
    username = StringField("Username", validators=[DataRequired(), Length(min=3, max=64)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=4, max=128)])
    submit = SubmitField("Login")

class ContactForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=120)])
    message = TextAreaField("Message", validators=[DataRequired(), Length(min=10)])
    submit = SubmitField("Send Message")

class ProductForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(min=2, max=120)])
    description = TextAreaField("Description", validators=[DataRequired(), Length(min=10)])
    price = DecimalField("Price (₦)", validators=[DataRequired(), NumberRange(min=0)], places=2, rounding=None)
    image_file = FileField("Upload Image",
                           validators=[FileAllowed(["jpg", "jpeg", "png", "gif", "webp"], "Images only!")])
    submit = SubmitField("Save Product")

# -------------------------------------------------
# Helpers
# -------------------------------------------------
def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to access admin.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def save_image(file_storage):
    """Save uploaded image to static/uploads and return web path."""
    if not file_storage:
        return None
    filename = secure_filename(file_storage.filename)
    if not filename:
        return None
    # Avoid overwrites by prefixing timestamp
    root, ext = os.path.splitext(filename)
    filename = f"{root}_{int(datetime.utcnow().timestamp())}{ext}"
    path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file_storage.save(path)
    return f"/static/uploads/{filename}"

# -------------------------------------------------
# Routes – Public
# -------------------------------------------------
@app.route("/")
def home():
    featured = Product.query.order_by(Product.created_at.desc()).limit(6).all()
    return render_template("home.html", products=featured)

@app.route("/shop")
def shop():
    products = Product.query.order_by(Product.created_at.desc()).all()
    return render_template("shop.html", products=products)

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/contact", methods=["GET", "POST"])
def contact():
    form = ContactForm()
    if form.validate_on_submit():
        msg = ContactMessage(name=form.name.data,
                             email=form.email.data,
                             message=form.message.data)
        db.session.add(msg)
        db.session.commit()
        flash("Thanks! Your message has been received.", "success")
        return redirect(url_for("contact"))
    return render_template("contact.html", form=form)

# -------------------------------------------------
# Auth
# -------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("admin"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data.strip()).first()
        if user and user.check_password(form.password.data):
            session["user_id"] = user.id
            session["username"] = user.username
            flash("Logged in successfully.", "success")
            return redirect(url_for("admin"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html", form=form)

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))

# -------------------------------------------------
# Admin + CRUD
# -------------------------------------------------
@app.route("/admin")
@login_required
def admin():
    products = Product.query.order_by(Product.created_at.desc()).all()
    return render_template("admin.html", view="list", products=products)

@app.route("/admin/product/new", methods=["GET", "POST"])
@login_required
def product_new():
    form = ProductForm()
    if form.validate_on_submit():
        image_path = save_image(form.image_file.data)
        product = Product(
            name=form.name.data.strip(),
            description=form.description.data.strip(),
            price=Decimal(str(form.price.data)),
            image_url=image_path
        )
        db.session.add(product)
        db.session.commit()
        flash("Product created.", "success")
        return redirect(url_for("admin"))
    return render_template("admin.html", view="form", form=form, mode="new")

@app.route("/admin/product/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def product_edit(pid):
    product = Product.query.get_or_404(pid)
    form = ProductForm(obj=product)
    if form.validate_on_submit():
        product.name = form.name.data.strip()
        product.description = form.description.data.strip()
        product.price = Decimal(str(form.price.data))
        if form.image_file.data:
            # optional: keep old image file; delete if you prefer
            new_path = save_image(form.image_file.data)
            if new_path:
                product.image_url = new_path
        db.session.commit()
        flash("Product updated.", "success")
        return redirect(url_for("admin"))
    return render_template("admin.html", view="form", form=form, mode="edit", product=product)

@app.route("/admin/product/<int:pid>/delete", methods=["POST"])
@login_required
def product_delete(pid):
    product = Product.query.get_or_404(pid)
    db.session.delete(product)
    db.session.commit()
    flash("Product deleted.", "info")
    return redirect(url_for("admin"))

# -------------------------------------------------
# Error Handlers
# -------------------------------------------------
@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404

@app.errorhandler(500)
def server_error(e):
    # Optionally: log e
    return render_template("500.html"), 500

# -------------------------------------------------
# Utilities – DB init/seed from CLI
# -------------------------------------------------
def init_db(create_admin=True, username="admin", password="admin123"):
    """Create tables and a default admin user if not exists."""
    db.create_all()
    if create_admin:
        user = User.query.filter_by(username=username).first()
        if not user:
            user = User(username=username)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
    print("Database initialized.")

if __name__ == "__main__":
    # optional CLI: python app.py setup
    if len(sys.argv) > 1 and sys.argv[1].lower() == "setup":
        with app.app_context():
            init_db(create_admin=True)
        sys.exit(0)
    app.run(debug=True)
