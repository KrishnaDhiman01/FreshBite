from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_mysqldb import MySQL
import MySQLdb.cursors
from functools import wraps

app = Flask(__name__)

app.secret_key = 'your_super_secret_key_here_a_much_longer_and_random_string'

app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'krishna'
app.config['MYSQL_PASSWORD'] = '@krishna123'
app.config['MYSQL_DB'] = 'project_db'

mysql = MySQL(app)

def get_star_rating(rating):
    full_stars = int(rating)
    half_star = 1 if (rating - full_stars) >= 0.5 else 0
    empty_stars = 5 - full_stars - half_star
    return '⭐' * full_stars + '🌟' * half_star + '☆' * empty_stars

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/menu')
def menu():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    cursor.execute("SELECT id, name FROM categories ORDER BY name")
    categories = cursor.fetchall()

    selected_category_id = request.args.get('category', type=int)
    
    min_calories = request.args.get('min_calories', type=int)
    max_calories = request.args.get('max_calories', type=int)
    
    query = """
        SELECT mi.*, c.name AS category_name 
        FROM menu_items mi
        JOIN categories c ON mi.category_id = c.id
        WHERE 1=1
    """
    params = []

    if selected_category_id:
        query += " AND mi.category_id = %s"
        params.append(selected_category_id)
    
    if min_calories is not None:
        query += " AND mi.calories >= %s"
        params.append(min_calories)
    
    if max_calories is not None:
        query += " AND mi.calories <= %s"
        params.append(max_calories)

    query += " ORDER BY mi.name"

    cursor.execute(query, tuple(params))
    
    menu_items = cursor.fetchall()

    for item in menu_items:
        item['star_rating'] = get_star_rating(item['rating'])

    return render_template('menu.html', 
                           menu_items=menu_items, 
                           categories=categories, 
                           selected_category_id=selected_category_id,
                           min_calories=min_calories, 
                           max_calories=max_calories)

@app.route('/login', methods=['GET', 'POST'])
def login():
    msg = ''
    if request.method == 'POST' and 'username' in request.form and 'password' in request.form:
        username = request.form['username']
        password = request.form['password']

        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cursor.execute('SELECT * FROM users WHERE username = %s AND password = %s', (username, password,))
        user = cursor.fetchone()

        if user:
            session['loggedin'] = True
            session['id'] = user['id']
            session['username'] = user['username']
            session['is_admin'] = user['is_admin']
            flash('Logged in successfully!', 'success')
            return redirect(url_for('dashboard'))
        else:
            msg = 'Incorrect username or password!'
            flash(msg, 'error')
    return render_template('login.html', msg=msg)

@app.route('/logout')
def logout():
    session.pop('loggedin', None)
    session.pop('id', None)
    session.pop('username', None)
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    msg = ''
    if request.method == 'POST' and 'username' in request.form and 'password' in request.form and 'email' in request.form:
        username = request.form['username']
        password = request.form['password']
        email = request.form['email']

        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cursor.execute('SELECT * FROM users WHERE username = %s', (username,))
        account = cursor.fetchone()

        if account:
            msg = 'Account already exists!'
            flash(msg, 'error')
        elif not username or not password or not email:
            msg = 'Please fill out all fields!'
            flash(msg, 'error')
        else:
            try:
                cursor.execute('INSERT INTO users (username, password, email) VALUES (%s, %s, %s)', (username, password, email,))
                mysql.connection.commit()
                msg = 'You have successfully registered!'
                flash(msg, 'success')
                return redirect(url_for('login'))
            except MySQLdb.IntegrityError:
                msg = 'Email already registered or username taken.'
                flash(msg, 'error')
    elif request.method == 'POST':
        msg = 'Please fill out all fields!'
        flash(msg, 'error')
    return render_template('register.html', msg=msg)

@app.route('/dashboard')
def dashboard():
    if 'loggedin' not in session:
        flash('Please log in to view your dashboard.', 'info')
        return redirect(url_for('login'))

    user_id = session['id']
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    cursor.execute("""
        SELECT o.id AS order_id, o.total_amount, o.status, o.created_at,
               mi.name AS item_name, oi.quantity, oi.price_at_order, mi.image_url
        FROM orders o
        JOIN order_items oi ON o.id = oi.order_id
        JOIN menu_items mi ON oi.menu_item_id = mi.id
        WHERE o.user_id = %s
        ORDER BY o.created_at DESC, o.id DESC
    """, (user_id,))
    
    raw_orders = cursor.fetchall()
    
    orders_dict = {}
    for row in raw_orders:
        order_id = row['order_id']
        if order_id not in orders_dict:
            orders_dict[order_id] = {
                'id': order_id,
                'total_amount': row['total_amount'],
                'status': row['status'],
                'created_at': row['created_at'],
                'items_list': []
            }
        orders_dict[order_id]['items_list'].append({
            'name': row['item_name'],
            'quantity': row['quantity'],
            'price_at_order': row['price_at_order'],
            'image_url': row['image_url']
        })
    
    user_orders = list(orders_dict.values())

    return render_template('dashboard.html', username=session['username'], orders=user_orders)

@app.route('/submit_review/<int:item_id>', methods=['POST'])
def submit_review(item_id):
    if 'loggedin' not in session:
        flash('Please log in to submit a review.', 'info')
        return redirect(url_for('login'))

    user_id = session['id']
    rating = request.form.get('rating', type=int)
    comment = request.form.get('comment')

    if not (1 <= rating <= 5):
        flash('Please provide a rating between 1 and 5.', 'error')
        return redirect(url_for('menu')) # Redirect back to menu or item detail page

    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Check if the user has already reviewed this item
    cursor.execute('SELECT id FROM reviews WHERE user_id = %s AND menu_item_id = %s', (user_id, item_id))
    existing_review = cursor.fetchone()

    if existing_review:
        # Update existing review
        cursor.execute('UPDATE reviews SET rating = %s, comment = %s, created_at = CURRENT_TIMESTAMP WHERE id = %s', (rating, comment, existing_review['id']))
        flash('Your review has been updated!', 'success')
    else:
        # Insert new review
        cursor.execute('INSERT INTO reviews (user_id, menu_item_id, rating, comment) VALUES (%s, %s, %s, %s)',
                       (user_id, item_id, rating, comment))
        flash('Thank you for your review!', 'success')
    
    mysql.connection.commit()

    # After submitting, update the item's average rating in menu_items table
    cursor.execute("""
        UPDATE menu_items mi
        SET rating = (SELECT AVG(r.rating) FROM reviews r WHERE r.menu_item_id = mi.id)
        WHERE mi.id = %s
    """, (item_id,))
    mysql.connection.commit()

    return redirect(url_for('menu'))

@app.route('/item_details/<int:item_id>')
def item_details(item_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
        SELECT mi.*, c.name AS category_name FROM menu_items mi
        JOIN categories c ON mi.category_id = c.id
        WHERE mi.id = %s
    """, (item_id,))
    item = cursor.fetchone()

    if not item:
        flash('Item not found.', 'error')
        return redirect(url_for('menu'))

    item['star_rating'] = get_star_rating(item['rating'])

    # Fetch reviews for this item
    cursor.execute("""
        SELECT r.rating, r.comment, r.created_at, u.username 
        FROM reviews r
        JOIN users u ON r.user_id = u.id
        WHERE r.menu_item_id = %s
        ORDER BY r.created_at DESC
    """, (item_id,))
    reviews = cursor.fetchall()

    user_has_reviewed = False
    user_review = None
    if 'loggedin' in session:
        cursor.execute('SELECT rating, comment FROM reviews WHERE user_id = %s AND menu_item_id = %s', (session['id'], item_id))
        user_review = cursor.fetchone()
        if user_review:
            user_has_reviewed = True

    return render_template('item_details.html', item=item, reviews=reviews, get_star_rating=get_star_rating, 
                           user_has_reviewed=user_has_reviewed, user_review=user_review)

# Admin required decorator
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('loggedin') or not session.get('is_admin'):
            flash('Admin access required!', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/admin')
@admin_required
def admin_panel():
    return render_template('admin_panel.html')

@app.route('/admin/users')
@admin_required
def admin_view_users():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute('SELECT id, username, email, created_at FROM users ORDER BY created_at DESC')
    users = cursor.fetchall()
    return render_template('admin_users.html', users=users)

@app.route('/admin/orders')
@admin_required
def admin_view_orders():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
        SELECT 
            o.id AS order_id, 
            u.username, 
            o.total_amount, 
            o.status, 
            o.created_at,
            GROUP_CONCAT(mi.name, ' (x', oi.quantity, ')' SEPARATOR '<br>') AS items_summary
        FROM orders o
        JOIN users u ON o.user_id = u.id
        JOIN order_items oi ON o.id = oi.order_id
        JOIN menu_items mi ON oi.menu_item_id = mi.id
        GROUP BY o.id, u.username, o.total_amount, o.status, o.created_at
        ORDER BY o.created_at DESC
    """)
    orders = cursor.fetchall()
    return render_template('admin_orders.html', orders=orders)

# ... (existing imports) ...

@app.before_request
def initialize_cart():
    if 'cart' not in session:
        session['cart'] = [] # cart will be a list of dictionaries, e.g., [{'item_id': 1, 'name': 'Pizza', 'price': 10.00, 'quantity': 2}]

# Add item to cart
@app.route('/add_to_cart/<int:item_id>')
def add_to_cart(item_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute('SELECT id, name, price, image_url FROM menu_items WHERE id = %s', (item_id,))
    item = cursor.fetchone()

    if item:
        cart_item = next((i for i in session['cart'] if i['id'] == item_id), None)
        if cart_item:
            cart_item['quantity'] += 1
            flash(f"'{item['name']}' quantity updated in cart!", 'info')
        else:
            session['cart'].append({'id': item['id'], 'name': item['name'], 'price': float(item['price']), 'quantity': 1, 'image_url': item['image_url']})
            flash(f"'{item['name']}' added to cart!", 'success')
        session.modified = True # Important for nested changes in session dictionaries/lists
    else:
        flash('Item not found!', 'error')
    return redirect(url_for('menu'))

# View cart
@app.route('/cart')
def view_cart():
    cart_items = session.get('cart', [])
    cart_total = sum(item['price'] * item['quantity'] for item in cart_items)
    return render_template('cart.html', cart_items=cart_items, cart_total=cart_total)

# Update cart item quantity
@app.route('/update_cart/<int:item_id>', methods=['POST'])
def update_cart(item_id):
    quantity = request.form.get('quantity', type=int)
    if quantity is None or quantity < 0:
        flash('Invalid quantity.', 'error')
        return redirect(url_for('view_cart'))

    cart = session.get('cart', [])
    cart_item = next((i for i in cart if i['id'] == item_id), None)

    if cart_item:
        if quantity == 0:
            cart.remove(cart_item)
            flash(f"Item removed from cart.", 'info')
        else:
            cart_item['quantity'] = quantity
            flash(f"Cart quantity updated.", 'success')
        session['cart'] = cart # Reassign to trigger session modification
        session.modified = True
    else:
        flash('Item not found in cart.', 'error')
    return redirect(url_for('view_cart'))


# Checkout
@app.route('/checkout')
def checkout():
    if 'loggedin' not in session:
        flash('Please log in to complete your order.', 'info')
        return redirect(url_for('login'))

    user_id = session['id']
    cart_items = session.get('cart', [])

    if not cart_items:
        flash('Your cart is empty!', 'error')
        return redirect(url_for('menu'))

    cart_total = sum(item['price'] * item['quantity'] for item in cart_items)
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    try:
        mysql.connection.begin()

        # Create the order
        cursor.execute('INSERT INTO orders (user_id, total_amount, status) VALUES (%s, %s, %s)',
                       (user_id, cart_total, 'Completed'))
        order_id = cursor.lastrowid

        # Add order items
        for item in cart_items:
            cursor.execute('INSERT INTO order_items (order_id, menu_item_id, quantity, price_at_order) VALUES (%s, %s, %s, %s)',
                           (order_id, item['id'], item['quantity'], item['price']))
        
        mysql.connection.commit()
        session['cart'] = [] # Clear cart after successful order
        session.modified = True
        flash(f"Your order (ID: {order_id}) has been placed successfully!", 'success')
        # You might want to redirect to an order confirmation page with order details
        return redirect(url_for('order_success_page', order_id=order_id)) # New route for detailed success
    except Exception as e:
        mysql.connection.rollback()
        flash(f"An error occurred while placing your order: {str(e)}", 'error')
        return redirect(url_for('view_cart'))

@app.route('/order_success/<int:order_id>')
def order_success_page(order_id):
    if 'loggedin' not in session:
        flash('Please log in to view order details.', 'info')
        return redirect(url_for('login'))

    user_id = session['id']
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    cursor.execute("""
        SELECT o.id, o.total_amount, o.created_at, o.status,
               mi.name, oi.quantity, oi.price_at_order, mi.image_url
        FROM orders o
        JOIN order_items oi ON o.id = oi.order_id
        JOIN menu_items mi ON oi.menu_item_id = mi.id
        WHERE o.id = %s AND o.user_id = %s
    """, (order_id, user_id))
    order_details_raw = cursor.fetchall()

    if not order_details_raw:
        flash('Order not found or you do not have permission to view it.', 'error')
        return redirect(url_for('dashboard'))

    # Reconstruct order details for template
    order_details = {
        'id': order_details_raw[0]['id'],
        'total_amount': order_details_raw[0]['total_amount'],
        'created_at': order_details_raw[0]['created_at'],
        'status': order_details_raw[0]['status'],
        'items_list': []
    }
    for row in order_details_raw:
        order_details['items_list'].append({
            'name': row['name'],
            'quantity': row['quantity'],
            'price_at_order': row['price_at_order'],
            'image_url': row['image_url']
        })
    
    return render_template('order_success_detailed.html', order=order_details)

# Order item route: now just adds to cart and redirects (single definition)
@app.route('/order_item/<int:item_id>')
def order_item(item_id):
    # This route now adds to cart and redirects (single definition)
    flash("The 'Order Now' button now adds items to your cart. Please proceed to checkout from your cart.", 'info')
    return redirect(url_for('add_to_cart', item_id=item_id))



@app.route('/suggest_healthy/<int:item_id>')
def suggest_healthy(item_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    cursor.execute('SELECT * FROM menu_items WHERE id = %s', (item_id,))
    current_item = cursor.fetchone()

    suggestions = []
    if current_item:
        cursor.execute("""
            SELECT mi.*, c.name AS category_name FROM menu_items mi
            JOIN categories c ON mi.category_id = c.id
            WHERE mi.is_healthy = TRUE 
              AND mi.category_id = %s
              AND mi.calories < %s
              AND mi.id != %s
            ORDER BY mi.rating DESC, mi.calories ASC
            LIMIT 3
        """, (current_item['category_id'], current_item['calories'], current_item['id']))
        suggestions = cursor.fetchall()
        
        if not suggestions:
             cursor.execute("""
                SELECT mi.*, c.name AS category_name FROM menu_items mi
                JOIN categories c ON mi.category_id = c.id
                WHERE mi.is_healthy = TRUE 
                  AND mi.calories < %s
                  AND mi.id != %s
                ORDER BY mi.rating DESC, mi.calories ASC
                LIMIT 3
            """, (current_item['calories'], current_item['id']))
             suggestions = cursor.fetchall()

        for item in suggestions:
            item['star_rating'] = get_star_rating(item['rating'])
            
    return render_template('healthy_suggestions.html', current_item=current_item, suggestions=suggestions, get_star_rating=get_star_rating)


@app.route('/admin/reports')
@admin_required
def admin_reports():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    cursor.execute("""
        SELECT 
            SUM(o.total_amount) AS total_revenue,
            COUNT(DISTINCT o.id) AS total_orders,
            COUNT(DISTINCT o.user_id) AS total_customers
        FROM orders o
    """)
    overall_sales = cursor.fetchone()

    cursor.execute("""
        SELECT 
            mi.name, 
            mi.image_url,
            SUM(oi.quantity) AS total_quantity_sold,
            SUM(oi.quantity * oi.price_at_order) AS item_revenue
        FROM order_items oi
        JOIN menu_items mi ON oi.menu_item_id = mi.id
        GROUP BY mi.id, mi.name, mi.image_url
        ORDER BY total_quantity_sold DESC
        LIMIT 10
    """)
    top_selling_items = cursor.fetchall()

    cursor.execute("""
        SELECT 
            mi.name, 
            mi.image_url,
            c.name AS category_name,
            mi.calories,
            SUM(oi.quantity) AS total_servings_ordered,
            SUM(oi.quantity * mi.calories) AS total_calories_consumed_from_item,
            AVG(mi.rating) AS average_item_rating
        FROM order_items oi
        JOIN menu_items mi ON oi.menu_item_id = mi.id
        LEFT JOIN categories c ON mi.category_id = c.id
        GROUP BY mi.id, mi.name, mi.image_url, c.name, mi.calories
        ORDER BY total_calories_consumed_from_item DESC
        LIMIT 10
    """)
    top_calorie_items = cursor.fetchall()

    cursor.execute("""
        SELECT 
            SUM(CASE WHEN mi.is_healthy = TRUE THEN oi.quantity ELSE 0 END) AS healthy_servings,
            SUM(CASE WHEN mi.is_healthy = FALSE THEN oi.quantity ELSE 0 END) AS indulgent_servings,
            SUM(oi.quantity) AS total_servings
        FROM order_items oi
        JOIN menu_items mi ON oi.menu_item_id = mi.id
    """)
    health_trend = cursor.fetchone()
    
    if health_trend and health_trend['total_servings'] > 0:
        health_trend['healthy_percentage'] = (health_trend['healthy_servings'] / health_trend['total_servings']) * 100
        health_trend['indulgent_percentage'] = (health_trend['indulgent_servings'] / health_trend['total_servings']) * 100
    else:
        health_trend = {'healthy_servings': 0, 'indulgent_servings': 0, 'total_servings': 0, 'healthy_percentage': 0, 'indulgent_percentage': 0}


    return render_template('admin_reports.html',
                           overall_sales=overall_sales,
                           top_selling_items=top_selling_items,
                           top_calorie_items=top_calorie_items,
                           health_trend=health_trend)

if __name__ == '__main__':
    app.run(debug=True)